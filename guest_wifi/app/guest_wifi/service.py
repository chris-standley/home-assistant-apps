"""The rules: who may ask, what an approval does, and who is here now."""

from __future__ import annotations

import logging
import threading
import time

from .children import Restrictions
from .devices import KINDS, refine, with_article
from .durations import Durations
from .homeassistant import Entities, HomeAssistant
from .store import Refused, Store
from .text import clean_mac, clean_name
from .unifi import UniFi, UniFiError, access, is_guest

log = logging.getLogger(__name__)

WARN_AFTER = 10  # failed checks in a row, 30 seconds apart


class Service:
    def __init__(
        self,
        store: Store,
        unifi: UniFi,
        ha: HomeAssistant,
        entities: Entities,
        durations: list[str],
        away_after_minutes: int = 10,
        furthest_days: int = 30,
        sleep=time.sleep,
    ):
        self.store = store
        self.unifi = unifi
        self.ha = ha
        self.entities = entities
        self.durations = Durations(durations, furthest_days)
        self.away_after = away_after_minutes * 60
        self.sleep = sleep
        self.restrictions = Restrictions(unifi)
        self._restricting = threading.Lock()
        self.failed_checks = 0
        self.here: dict[str, dict] = {}  # MAC address -> what we last saw
        self.poll_error: str | None = None
        self._poll_lock = threading.Lock()

    def describe(self, request: dict) -> str:
        """'for 3 hours' or 'until the end of tomorrow'"""
        return self.durations.describe(request["choice"], self.store.clock())

    # -- the guest's side -------------------------------------------------------

    def find_device(self, mac: str, tries: int = 1) -> dict | None:
        """The guest's device in UniFi, which can take a few seconds to list it."""
        for left in range(tries - 1, -1, -1):
            client = self.unifi.find(mac)
            if client and is_guest(client):
                return client
            if left:
                self.sleep(2)
        return None

    def recognise(self, mac: str, ip: str) -> dict | None:
        """The guest this device belongs to, if it's really that device asking.

        The MAC address comes from the page's URL, which anyone could type, so
        a name is only shown when the visitor has the IP address UniFi gave it.
        """
        guest = self.store.guest_for(mac)
        if not guest:
            return None
        client = self.find_device(mac, tries=3)
        if not client:
            return None
        if client.get("ipAddress") != ip:
            log.warning(
                "%s asked from %s but UniFi lists it at %s, so it's treated as a new visitor",
                mac, ip, client.get("ipAddress"),
            )
            return None
        return guest

    def guest_view(self, mac: str, ip: str) -> dict:
        """What the guests' page should show this device."""
        mac = clean_mac(mac) or ""
        request = self.store.request_for(mac)
        status = request["status"] if request else "ask"
        if status in ("pending", "approving"):
            return {"status": "waiting"}
        if status == "denied":
            return {"status": "denied"}
        try:
            if status == "approved":
                if self._still_on(mac):
                    return {"status": "connected", "duration": self.describe(request)}
                status = "ask"
            guest = self.recognise(mac, ip)
        except UniFiError as err:
            log.error("%s", err)
            guest = None
        child = bool(guest) and mac in self.store.children
        return {"status": status, "guest": guest["name"] if guest else None, "child": child, **self.durations.offer(self.store.clock())}

    def _still_on(self, mac: str) -> bool:
        """An approval can be ended early, and then the guest may ask again."""
        client = self.unifi.find(mac)
        return client is None or access(self.unifi.client(client["id"])).get("authorized", True)

    def guest_ask(self, mac: str, ip: str, name: str | None, choice: str, device: str, child: bool) -> dict:
        """Take a request. Trusts nothing: a name of None means "you know me"."""
        try:
            mac = clean_mac(mac) or ""
            if name is None:
                guest = self.recognise(mac, ip)
                name = guest["name"] if guest else ""
            self.ask(mac, clean_name(name), choice, device if device in KINDS else "unknown", child)
        except Refused as err:
            return {"error": str(err)}
        except UniFiError as err:
            log.error("%s", err)
            return {"error": "The WiFi isn't responding. Please try again shortly."}
        return {"error": ""}

    def ask(self, mac: str, name: str, choice: str, kind: str = "unknown", child: bool = False) -> dict:
        if not self.durations.accepts(choice, self.store.clock()):
            raise Refused("Please choose how long you'd like access for.")
        if not name:
            raise Refused("Please enter your name.")
        client = self.find_device(mac, tries=4)
        if not client:
            raise Refused("We can't see your device on the guest WiFi yet. Please wait a moment and try again.")
        kind = refine(kind, str(client.get("name") or client.get("hostname") or ""))
        known = self.store.guest_for(mac)
        request, new = self.store.ask(mac, name, choice, kind, child)
        if new:
            if known and known["name"].casefold() == name.casefold():
                note = "Has been before."
            elif known:
                note = f"This device was {known['name']}'s last time."
            elif self.store.is_known_name(name):
                note = "Known name, but on a new device."
            else:
                note = "First visit."
            if child:
                note += " They said it's a child's device."
            elif mac in self.store.children:
                note += " It had child restrictions last time, but they didn't say it's a child's device."
            sent = self.ha.ask(
                request, f"{name} would like WiFi {self.describe(request)} on {with_article(kind)}. {note}"
            )
            log.info("%s (%s) asked for access %s; %d phone(s) notified", name, mac, self.describe(request), sent)
            self.publish()
        return request

    # -- the household's side ----------------------------------------------------

    def answer(self, token: str, answer: str) -> bool:
        """Act on "full", "child" or "deny". False if it's too late to answer."""
        approved = answer in ("full", "child")
        request = self.store.move(token, "pending", "approving" if approved else "denied")
        if not request:
            log.info("Ignored an answer to a request that is no longer waiting")
            return False
        self.ha.clear(token)
        if not approved:
            log.info("%s was refused", request["name"])
            self.publish()
            return True
        try:
            minutes = self.durations.minutes(request["choice"], self.store.clock())
            if minutes < 1:
                raise UniFiError("the time they asked for has already passed")
            client = self.find_device(request["mac"], tries=3)
            if not client:
                raise UniFiError("their device has left the WiFi")
            # Restrictions go on before access does. If they can't, nobody gets on.
            self.restrict(request["mac"], answer == "child")
            self.unifi.authorize(client["id"], minutes)
        except UniFiError as err:
            log.error("Couldn't let %s on: %s", request["name"], err)
            self.store.move(token, "approving", "lapsed")
            self.ha.tell(f"Couldn't let {request['name']} on: {err}. They can ask again.")
            self.publish()
            return True
        self.store.move(token, "approving", "approved")
        self.store.remember(request["mac"], request["name"], request["kind"])
        log.info("%s is on %s%s", request["name"], self.describe(request), " with child restrictions" if answer == "child" else "")
        self.poll()
        return True

    def restrict(self, mac: str, child: bool) -> None:
        """Put child restrictions on a device, or take them off."""
        with self._restricting:
            wanted = self.store.children | {mac} if child else self.store.children - {mac}
            if child or wanted != self.store.children:
                self.restrictions.apply(sorted(wanted))
                self.store.set_child(mac, child)

    def check_restrictions(self) -> None:
        """Put back anything that was changed or deleted in UniFi."""
        with self._restricting:
            if self.store.children:
                self.restrictions.apply(sorted(self.store.children))

    def check_and_warn(self) -> None:
        """Check the restrictions, and tell the household if they can't be kept on.

        A few failures in a row are normal while UniFi restarts, so it waits for
        about five minutes of them, then says so once.
        """
        try:
            self.check_restrictions()
        except Exception as err:  # noqa: BLE001 - whatever went wrong, it matters
            self.failed_checks += 1
            log.error("Couldn't check the child restrictions: %s", err)
            if self.failed_checks == WARN_AFTER:
                self.ha.tell(
                    f"Child restrictions may not be working: {err}. "
                    "Children's devices that are already on could be unfiltered."
                )
        else:
            if self.failed_checks >= WARN_AFTER:
                self.ha.tell("Child restrictions are working again.")
            self.failed_checks = 0

    def disconnect(self, mac: str) -> None:
        client = self.unifi.find(mac)
        if client:
            self.unifi.unauthorize(client["id"])
        self.here.pop(mac, None)
        self.publish()

    def forget(self, gid: str) -> None:
        macs = [m for m, g in self.store.devices.items() if g == gid]
        for mac in macs:
            self.disconnect(mac)  # before any restrictions come off
            self.restrict(mac, False)
        self.store.forget(gid)
        self.publish()

    # -- who is here ------------------------------------------------------------

    def poll(self) -> None:
        with self._poll_lock:
            now = self.store.clock()
            try:
                seen = self._approved_guests()
                self.poll_error = None
            except UniFiError as err:
                if str(err) != self.poll_error:
                    log.error("%s", err)
                self.poll_error = str(err)
                return  # keep the last list rather than say everyone left
            for mac, row in seen.items():
                since = self.here.get(mac, {}).get("since", now)
                self.here[mac] = {**row, "since": since, "seen": now}
            for mac, row in list(self.here.items()):
                # Sleeping phones drop off the WiFi for a while, so wait a bit.
                if mac not in seen and (row.get("ended") or now - row["seen"] >= self.away_after):
                    del self.here[mac]
        self.publish()

    def _approved_guests(self) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for c in self.unifi.clients():
            mac = str(c.get("macAddress", "")).lower()
            if not mac or not is_guest(c):
                continue
            if "authorized" not in access(c) or (access(c)["authorized"] and "authorization" not in access(c)):
                c = {**c, **self.unifi.client(c["id"])}
            if not access(c).get("authorized"):
                if mac in self.here:  # their time ran out
                    self.here[mac]["ended"] = True
                continue
            out[mac] = {
                "label": c.get("name") or c.get("hostname") or mac,
                "expires": (access(c).get("authorization") or {}).get("expiresAt"),
            }
        return out

    def guests_here(self) -> list[dict]:
        """One row per person, however many devices they have."""
        people: dict[str, dict] = {}
        for mac, row in list(self.here.items()):
            guest = self.store.guest_for(mac)
            key = guest["name"] if guest else f"Unnamed device ({row['label']})"
            p = people.setdefault(key, {"name": key, "devices": 0, "since": row["since"], "expires": None, "macs": [], "kinds": [], "child": False})
            p["devices"] += 1
            p["macs"].append(mac)
            p["child"] = p["child"] or mac in self.store.children
            if mac in self.store.kinds:
                p["kinds"].append(KINDS[self.store.kinds[mac]])
            p["since"] = min(p["since"], row["since"])
            p["expires"] = max(filter(None, [p["expires"], row["expires"]]), default=None)
        return sorted(people.values(), key=lambda p: p["name"].casefold())

    def publish(self) -> None:
        rows = [
            {
                "name": p["name"],
                "devices": p["devices"],
                "device_types": p["kinds"],
                "child_restrictions": p["child"],
                "since": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(p["since"])),
                "access_ends": p["expires"],
            }
            for p in self.guests_here()
        ]
        self.entities.publish(rows, len(self.store.pending()))

    def run(self, seconds: int = 30) -> None:
        turn = 0
        while True:
            if turn % 20 == 0 or self.failed_checks:
                self.check_and_warn()
            turn += 1
            try:
                self.poll()
            except Exception:  # noqa: BLE001 - one bad answer mustn't stop the updates
                log.exception("Checking who is connected failed")
            time.sleep(seconds)
