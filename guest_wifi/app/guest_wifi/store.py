"""What the app remembers: guests, their devices, and requests for access.

Kept in one JSON file under /data, so it survives restarts and is backed up
with the app.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
import unicodedata
from pathlib import Path

PENDING_SECONDS = 30 * 60  # unanswered requests lapse; the guest can ask again
DENIED_SECONDS = 10 * 60  # a refused device can't ask again for this long
MAX_PENDING = 10
NAME_LENGTH = 40

_MAC = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")


def clean_mac(value: str) -> str | None:
    mac = (value or "").strip().lower().replace("-", ":")
    return mac if _MAC.match(mac) else None


def clean_name(value: str) -> str:
    """Reduce typed text to a plain name.

    Names end up in notifications and on dashboards, where Markdown and links
    would be live, so only letters, digits, spaces, hyphens, apostrophes and
    full stops after initials are kept.
    """
    out = []
    for ch in unicodedata.normalize("NFC", value or ""):
        kind = unicodedata.category(ch)
        if kind[0] in "LM" or kind == "Nd" or ch in "'’-.":
            out.append(ch)
        elif kind == "Zs" or ch in "\t\r\n":
            out.append(" ")
    text = re.sub(r"\.(?=\S)", "", "".join(out))
    text = re.sub(r"\s+", " ", text).strip(" -.'’")
    text = text[:NAME_LENGTH].strip()
    return text if any(unicodedata.category(c)[0] == "L" for c in text) else ""


class Refused(Exception):
    """The request can't be taken; the message is shown to the guest."""


class Store:
    def __init__(self, path: str | Path, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        self.lock = threading.RLock()
        self.guests: dict[str, dict] = {}
        self.devices: dict[str, str] = {}  # MAC address -> guest id
        self.requests: dict[str, dict] = {}  # token -> request
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        self.guests = data.get("guests", {})
        self.devices = data.get("devices", {})
        self.requests = data.get("requests", {})

    def save(self) -> None:
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(
                    {"guests": self.guests, "devices": self.devices, "requests": self.requests},
                    ensure_ascii=False,
                    indent=1,
                ),
                encoding="utf-8",
            )
            os.replace(tmp, self.path)

    # -- guests ---------------------------------------------------------------

    def guest_for(self, mac: str) -> dict | None:
        with self.lock:
            return self.guests.get(self.devices.get(mac, ""))

    def is_known_name(self, name: str) -> bool:
        with self.lock:
            return self._guest_id(name) is not None

    def _guest_id(self, name: str) -> str | None:
        key = name.casefold()
        return next((g for g, v in self.guests.items() if v["name"].casefold() == key), None)

    def remember(self, mac: str, name: str) -> None:
        """Tie a device to a guest. Someone's second device joins the same guest."""
        now = self.clock()
        with self.lock:
            gid = self._guest_id(name)
            if gid is None:
                gid = secrets.token_hex(6)
                self.guests[gid] = {"name": name, "first_visit": now}
            self.guests[gid]["last_visit"] = now
            old = self.devices.get(mac)
            self.devices[mac] = gid
            if old and old != gid and old not in self.devices.values():
                self.guests.pop(old, None)  # the device was renamed
            self.save()

    def forget(self, gid: str) -> list[str]:
        """Remove a guest. Returns the devices they had."""
        with self.lock:
            macs = [m for m, g in self.devices.items() if g == gid]
            for mac in macs:
                del self.devices[mac]
            self.guests.pop(gid, None)
            self.requests = {t: r for t, r in self.requests.items() if r["mac"] not in macs}
            self.save()
            return macs

    # -- requests -------------------------------------------------------------

    def _tidy(self) -> None:
        now = self.clock()
        for token, r in list(self.requests.items()):
            age = now - r["changed"]
            if r["status"] in ("pending", "approving") and age > PENDING_SECONDS:
                r["status"], r["changed"] = "lapsed", now
            elif r["status"] == "denied" and age > DENIED_SECONDS:
                del self.requests[token]
            elif r["status"] in ("lapsed", "approved") and age > DENIED_SECONDS:
                del self.requests[token]

    def request_for(self, mac: str) -> dict | None:
        with self.lock:
            self._tidy()
            return next((dict(r) for r in self.requests.values() if r["mac"] == mac), None)

    def pending(self) -> list[dict]:
        with self.lock:
            self._tidy()
            rows = [dict(r) for r in self.requests.values() if r["status"] == "pending"]
            return sorted(rows, key=lambda r: r["changed"])

    def ask(self, mac: str, name: str, minutes: int) -> tuple[dict, bool]:
        """Record a request. Returns it, and whether it is new."""
        with self.lock:
            current = self.request_for(mac)
            if current and current["status"] in ("pending", "approving"):
                return current, False
            if current and current["status"] == "denied":
                raise Refused("Your request wasn't approved. Please speak to your host.")
            if len(self.pending()) >= MAX_PENDING:
                raise Refused("Too many people are asking at once. Please try again in a few minutes.")
            self.requests = {t: r for t, r in self.requests.items() if r["mac"] != mac}
            token = secrets.token_urlsafe(12)
            self.requests[token] = {
                "token": token,
                "mac": mac,
                "name": name,
                "minutes": minutes,
                "status": "pending",
                "changed": self.clock(),
            }
            self.save()
            return dict(self.requests[token]), True

    def move(self, token: str, wanted: str, status: str) -> dict | None:
        """Change a request's status if it is still `wanted`; None if it isn't.

        Two phones can answer at once; only the first gets the request back.
        """
        with self.lock:
            self._tidy()
            r = self.requests.get(token)
            if not r or r["status"] != wanted:
                return None
            r["status"], r["changed"] = status, self.clock()
            self.save()
            return dict(r)
