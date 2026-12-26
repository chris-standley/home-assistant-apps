"""Entry point. This process holds the keys; the guests' page runs in another."""

from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import sys
import threading
from pathlib import Path

from .durations import DEFAULT
from .homeassistant import Entities, HomeAssistant
from .http import Server
from .rpc import answer_calls
from .sandbox import USER
from .service import Service
from .store import Store
from .unifi import UniFi
from .web import HomeHandler

log = logging.getLogger("guest_wifi")


def start_portal(service: Service, network: str, port: int = 8080) -> tuple[subprocess.Popen, socket.socket]:
    """Start the guests' page as a user with no rights and an empty environment."""
    ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    portal = subprocess.Popen(
        [sys.executable, "-m", "guest_wifi.portal", str(theirs.fileno())],
        env={"PYTHONPATH": str(Path(__file__).parent.parent), "PYTHONDONTWRITEBYTECODE": "1"},
        cwd="/",
        stdin=subprocess.DEVNULL,
        pass_fds=[theirs.fileno()],
        user=USER,
        group=USER,
        extra_groups=[],
    )
    theirs.close()
    ours.sendall(json.dumps({"network": network, "port": port}).encode())
    return portal, ours


def main() -> None:
    with open(os.environ.get("OPTIONS_PATH", "/data/options.json"), encoding="utf-8") as f:
        opts = json.load(f)
    logging.basicConfig(
        level=getattr(logging, str(opts.get("log_level", "info")).upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
    )
    # The API key and guests' names live here, out of the guest page's reach.
    os.umask(0o077)
    os.chmod(os.path.dirname(os.environ.get("OPTIONS_PATH", "/data/options.json")) or ".", 0o700)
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
        opts.get("durations") or DEFAULT,
        int(opts.get("away_after_minutes", 10)),
        int(opts.get("furthest_days", 30)),
    )
    home = Server(("0.0.0.0", 8099), type("Handler", (HomeHandler,), {"service": service}))
    for target, args in ((home.serve_forever, ()), (service.run, ()), (ha.listen, (service.answer,))):
        threading.Thread(target=target, args=args, daemon=True).start()
    portal, line = start_portal(service, opts.get("network_name") or "Guest WiFi")
    try:
        answer_calls(line, service)
    except OSError:
        pass
    portal.kill()
    log.error("The guests' page stopped, so the app is stopping too; Home Assistant's watchdog will restart it")
    logging.shutdown()
    os._exit(1)


if __name__ == "__main__":
    main()
