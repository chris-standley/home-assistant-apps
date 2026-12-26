"""Entry point: read the app's options and start everything."""

from __future__ import annotations

import json
import logging
import os
import sys
import threading

from .homeassistant import Entities, HomeAssistant
from .service import Service
from .store import Store
from .unifi import UniFi
from .web import GuestHandler, HostHandler, make_server

log = logging.getLogger("guest_wifi")


def main() -> None:
    with open(os.environ.get("OPTIONS_PATH", "/data/options.json"), encoding="utf-8") as f:
        opts = json.load(f)
    logging.basicConfig(
        level=getattr(logging, str(opts.get("log_level", "info")).upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
    )
    logging.getLogger("urllib3").setLevel(logging.WARNING)

    if not opts.get("unifi_api_key"):
        log.warning("No UniFi API key yet: add one on this app's Configuration tab")
    ha = HomeAssistant(opts.get("notify") or [])
    if not ha.notify:
        log.warning("No phones to notify: requests can only be approved on this app's page")
    service = Service(
        Store(os.environ.get("STORE_PATH", "/data/guests.json")),
        UniFi(
            opts.get("unifi_url", ""),
            opts.get("unifi_api_key") or "",
            opts.get("unifi_site") or "",
            bool(opts.get("verify_tls")),
        ),
        ha,
        Entities.from_supervisor(ha),
        opts.get("durations") or ["3 hours", "1 day", "3 days", "1 week"],
        int(opts.get("away_after_minutes", 10)),
    )
    host = make_server(HostHandler, service, 8099)
    for target, args in ((host.serve_forever, ()), (service.run, ()), (ha.listen, (service.answer,))):
        threading.Thread(target=target, args=args, daemon=True).start()
    log.info("Ready")
    make_server(GuestHandler, service, 8080, opts.get("network_name") or "Guest WiFi").serve_forever()


if __name__ == "__main__":
    main()
