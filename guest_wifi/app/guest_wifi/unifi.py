"""The official UniFi Network API: finding guests' devices and letting them on."""

from __future__ import annotations

import logging
import threading

import requests
import urllib3

log = logging.getLogger(__name__)


class UniFiError(RuntimeError):
    pass


class UniFi:
    def __init__(self, url: str, api_key: str, site: str = "", verify_tls: bool = False, timeout: float = 10):
        self.base = url.rstrip("/") + "/proxy/network/integration/v1"
        self.site = site.strip()
        self.verify = verify_tls
        self.headers = {"X-API-KEY": api_key, "Accept": "application/json"}
        self.timeout = timeout
        self._site_id: str | None = None
        self._lock = threading.Lock()
        if not verify_tls:
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    def _call(self, method: str, path: str, **kwargs) -> dict:
        try:
            resp = requests.request(
                method, self.base + path, headers=self.headers, verify=self.verify, timeout=self.timeout, **kwargs
            )
        except requests.RequestException as err:
            raise UniFiError(f"Couldn't reach UniFi: {err}") from err
        if resp.status_code in (401, 403):
            raise UniFiError("UniFi refused the API key")
        if resp.status_code >= 400:
            raise UniFiError(f"UniFi returned HTTP {resp.status_code}: {resp.text[:200]}")
        try:
            return resp.json() if resp.content else {}
        except ValueError as err:
            raise UniFiError("UniFi's answer wasn't JSON; check the console address") from err

    def _pages(self, path: str, params: dict | None = None) -> list[dict]:
        rows: list[dict] = []
        while True:
            page = self._call("GET", path, params={**(params or {}), "offset": len(rows), "limit": 200})
            data = page.get("data") or []
            rows += data
            if not data or len(rows) >= page.get("totalCount", 0):
                return rows

    def site_id(self) -> str:
        with self._lock:
            if self._site_id is None:
                sites = self._pages("/sites")
                if self.site:
                    want = self.site.casefold()
                    sites = [
                        s
                        for s in sites
                        if want in (str(s.get(k, "")).casefold() for k in ("id", "name", "internalReference"))
                    ]
                if not sites:
                    raise UniFiError(f"No UniFi site called {self.site!r}" if self.site else "UniFi listed no sites")
                self._site_id = sites[0]["id"]
            return self._site_id

    def clients(self) -> list[dict]:
        """Everything connected now."""
        return self._pages(f"/sites/{self.site_id()}/clients")

    def client(self, client_id: str) -> dict:
        return self._call("GET", f"/sites/{self.site_id()}/clients/{client_id}")

    def find(self, mac: str) -> dict | None:
        """The connected device with this MAC address."""
        rows = self._pages(f"/sites/{self.site_id()}/clients", {"filter": f"macAddress.eq('{mac}')"})
        return next((c for c in rows if str(c.get("macAddress", "")).lower() == mac), None)

    def authorize(self, client_id: str, minutes: int) -> None:
        self._action(client_id, {"action": "AUTHORIZE_GUEST_ACCESS", "timeLimitMinutes": minutes})

    def unauthorize(self, client_id: str) -> None:
        self._action(client_id, {"action": "UNAUTHORIZE_GUEST_ACCESS"})

    def _action(self, client_id: str, body: dict) -> None:
        self._call("POST", f"/sites/{self.site_id()}/clients/{client_id}/actions", json=body)


def access(client: dict) -> dict:
    return client.get("access") or {}


def is_guest(client: dict) -> bool:
    return access(client).get("type") == "GUEST"
