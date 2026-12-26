"""Restrictions for children's devices, enforced by UniFi rather than this app.

The app keeps one content filter and a few firewall policies in UniFi that
apply only to children's devices, and changes which devices they list:

- the filter's Family setting, which looks names up through UniFi's own filtered
  DNS, with Safe Search on;
- firewall policies that stop those devices using any other DNS service, plain or
  encrypted, and block the usual VPN ports and UniFi's VPN and proxy category.

They are found by name, so they mustn't be renamed in UniFi.
"""

from __future__ import annotations

import logging
import threading

from .unifi import UniFi, UniFiError

log = logging.getLogger(__name__)

NAME = "Guest WiFi app: children's devices"

# 53 and 853 are DNS; the rest are IPsec, OpenVPN, L2TP, PPTP, Tailscale, WireGuard.
OTHER_DNS = [53, 853]
VPN = [500, 4500, 1194, 1701, 1723, 41641, 51820]

# Public DNS services, which apps can reach on the ordinary web port.
DNS_SERVERS = [
    "1.1.1.1", "1.0.0.1", "1.1.1.2", "1.0.0.2", "1.1.1.3", "1.0.0.3",
    "8.8.8.8", "8.8.4.4", "9.9.9.9", "149.112.112.112",
    "208.67.222.222", "208.67.220.220", "94.140.14.14", "94.140.15.15",
]  # fmt: skip
# The same services by name, and Apple's Private Relay, which hides browsing.
BLOCKED_NAMES = [
    "mask.icloud.com", "mask-h2.icloud.com", "use-application-dns.net",
    "dns.google", "cloudflare-dns.com", "one.one.one.one", "dns.quad9.net",
    "doh.opendns.com", "dns.adguard-dns.com", "dns.nextdns.io", "doh.dns.sb",
]  # fmt: skip


def same(actual, wanted) -> bool:
    """Whether UniFi's copy already says what we want, ignoring order and extras."""
    if isinstance(wanted, dict):
        return isinstance(actual, dict) and all(same(actual.get(k), v) for k, v in wanted.items())
    if isinstance(wanted, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(wanted)
            and all(any(same(a, w) for a in actual) for w in wanted)
        )
    if isinstance(wanted, str):
        return isinstance(actual, str) and actual.casefold() == wanted.casefold()
    return actual == wanted


class Restrictions:
    def __init__(self, unifi: UniFi):
        self.unifi = unifi
        self._lock = threading.Lock()

    def apply(self, macs: list[str]) -> None:
        """Make UniFi restrict exactly these devices. Raises UniFiError if it can't.

        Safe to repeat: it only changes what is missing or different.
        """
        macs = sorted(set(macs))
        with self._lock:
            self._filter(macs)
            self._firewall(macs)

    def _filter(self, macs: list[str]) -> None:
        found = [f for f in self.unifi.filters() if f.get("name") == NAME]
        if not macs:
            for f in found:
                self.unifi.delete_filter(f["_id"])
            return
        wanted = {
            "name": NAME,
            "enabled": True,
            "client_macs": macs,
            "network_ids": [],
            "categories": ["FAMILY"],
            "allow_list": [],
            "block_list": BLOCKED_NAMES,
            "safe_search": ["GOOGLE", "BING", "YOUTUBE"],
            "schedule": {"mode": "ALWAYS"},
        }
        if not found:
            self.unifi.create_filter(wanted)
        elif not same(found[0], wanted):
            self.unifi.update_filter(found[0]["_id"], {**wanted, "_id": found[0]["_id"]})

    def _policies(self, macs: list[str]) -> list[dict]:
        zones = {z["name"].casefold(): z["id"] for z in self.unifi.zones()}
        try:
            guests, internet, home = zones["hotspot"], zones["external"], zones["internal"]
        except KeyError as err:
            raise UniFiError(f"UniFi has no {err} firewall zone") from err

        def block(what: str, zone: str, match: dict | None) -> dict:
            return {
                "enabled": True,
                "name": f"{NAME}, {what}",
                "description": "Managed by the Guest WiFi app. Don't rename.",
                "action": {"type": "BLOCK"},
                "source": {
                    "zoneId": guests,
                    "trafficFilter": {"type": "MAC_ADDRESS", "macAddressFilter": {"macAddresses": macs}},
                },
                "destination": {"zoneId": zone, "trafficFilter": match},
                "ipProtocolScope": {
                    "ipVersion": "IPV4_AND_IPV6",
                    "protocolFilter": {"type": "PRESET", "preset": {"name": "TCP_UDP"}},
                },
                "loggingEnabled": False,
            }

        def ports(numbers: list[int]) -> dict:
            items = [{"type": "PORT_NUMBER", "value": n} for n in numbers]
            return {"type": "PORT", "portFilter": {"type": "PORTS", "matchOpposite": False, "items": items}}

        servers = {
            "type": "IP_ADDRESS",
            "ipAddressFilter": {
                "type": "IP_ADDRESSES",
                "matchOpposite": False,
                "items": [{"type": "IP_ADDRESS", "value": ip} for ip in DNS_SERVERS],
            },
        }
        out = [
            block("VPNs and other DNS", internet, ports(OTHER_DNS + VPN)),
            block("DNS inside the home", home, ports(OTHER_DNS)),
            block("public DNS services", internet, servers),
        ]
        out[2]["ipProtocolScope"]["ipVersion"] = "IPV4"
        tunnels = [c["id"] for c in self.unifi.app_categories() if "tunnel" in c["name"].casefold()]
        if tunnels:
            category = {"type": "APPLICATION_CATEGORY", "applicationCategoryFilter": {"applicationCategoryIds": tunnels}}
            apps = block("VPN and proxy apps", internet, category)
            del apps["ipProtocolScope"]["protocolFilter"]
            out.append(apps)
        else:
            log.warning("UniFi lists no VPN and proxy category, so only VPN ports and names are blocked")
        return out

    def _firewall(self, macs: list[str]) -> None:
        found = {p["name"]: p for p in self.unifi.policies() if p.get("name", "").startswith(NAME + ",")}
        if not macs:
            for p in found.values():
                self.unifi.delete_policy(p["id"])
            return
        for wanted in self._policies(macs):
            current = found.get(wanted["name"])
            if current is None:
                self.unifi.create_policy(wanted)
            elif not same(current, wanted):
                self.unifi.update_policy(current["id"], wanted)
