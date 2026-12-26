"""The guests' page, run as its own locked-down process.

It holds no keys, can't read the app's data, and can't open connections. All it
can do is answer guests and pass their requests through rpc.py. The page is
plain HTML with no scripts, because the sign-in windows phones open are
cut-down browsers.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import sys
import threading
import time
from collections import Counter
from html import escape as e
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from .devices import from_browser
from .http import Base, Server
from .look import mark, page
from .rpc import Caller, Unavailable
from .sandbox import lock_down
from .text import NAME_LENGTH, clean_mac

log = logging.getLogger("guest_wifi.portal")

FONT = (Path(__file__).parent / "nunito.woff2").read_bytes()
MAX_CONNECTIONS = 40
MAX_PER_GUEST = 6
REQUESTS_PER_MINUTE = 60  # the waiting page uses about 15
DEADLINE = 60
NOTICE = "Activity on this network is logged and may be monitored for security."


class GuestServer(Server):
    """Limits how much of the machine guests can use."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.open: Counter[str] = Counter()
        self.recent: Counter[str] = Counter()
        self.minute = 0
        self.lock = threading.Lock()

    def verify_request(self, request, client_address) -> bool:
        ip = client_address[0]
        with self.lock:
            minute = int(time.monotonic() // 60)
            if minute != self.minute:
                self.minute = minute
                self.recent.clear()
            self.recent[ip] += 1
            if (
                self.recent[ip] > REQUESTS_PER_MINUTE
                or self.open[ip] >= MAX_PER_GUEST
                or self.open.total() >= MAX_CONNECTIONS
            ):
                return False
            self.open[ip] += 1
            return True

    def process_request_thread(self, request, client_address) -> None:
        def cut_off() -> None:
            try:
                request.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        timer = threading.Timer(DEADLINE, cut_off)
        timer.daemon = True
        timer.start()
        try:
            super().process_request_thread(request, client_address)
        finally:
            timer.cancel()
            with self.lock:
                self.open[client_address[0]] -= 1
                if not self.open[client_address[0]]:
                    del self.open[client_address[0]]


class GuestHandler(Base):
    desk: Caller  # or anything with guest_view and guest_ask
    network = "Guest WiFi"

    def do_GET(self) -> None:
        url = urlparse(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/health":
            return self._send(200, b"ok")
        if url.path == "/guest/nunito.woff2":
            return self._send(200, FONT, kind="font/woff2", cache="public, max-age=604800")
        if url.path != "/" and not url.path.startswith("/guest/"):
            return self._send(404, page("Not found", "<h1>Page not found</h1>"))
        mac = clean_mac(query.get("id", ""))
        if not mac:
            return self._send(
                200,
                page(
                    self.network,
                    f"{mark('wifi')}<h1>{e(self.network)}</h1><p>Join the guest WiFi and this page will open by itself.</p>",
                ),
            )
        self._show(mac, new_name="rename" in query)

    def do_POST(self) -> None:
        form = self._form()
        mac = clean_mac(form.get("id", ""))
        if urlparse(self.path).path != "/guest/ask" or not mac:
            return self._send(
                400,
                page("Sorry", f"{mark('no')}<h1>Something went wrong</h1><p>Please rejoin the WiFi and try again.</p>"),
            )
        name = form["name"][:100] if "name" in form else None
        choice = form.get("choice", "")[:40]
        if choice == "date":
            choice = f"until:{form.get('date', '')[:10]}"
        device = from_browser(self.headers.get("User-Agent", ""))
        try:
            error = self.desk.guest_ask(mac, self.client_address[0], name, choice, device, "child" in form)["error"]
        except Unavailable:
            error = "The WiFi isn't responding. Please try again shortly."
        if error:
            return self._show(mac, error, name or "", new_name=name is not None, child="child" in form)
        self._send(303, location=f"/guest/?id={quote(mac)}")

    def _show(self, mac: str, error: str = "", typed: str = "", new_name: bool = False, child: bool = False) -> None:
        try:
            seen = self.desk.guest_view(mac, self.client_address[0])
        except Unavailable:
            seen = {"status": "ask", "guest": None, "child": False, "choices": [], "dates": []}
            error = error or "The WiFi isn't responding. Please try again shortly."
        status = seen["status"]
        if status == "waiting":
            return self._send(
                200,
                page(
                    "Waiting for approval",
                    f"{mark('wait')}<h1>Waiting for approval</h1><p>We've got your request. "
                    "Keep this page open and you'll be connected as soon as we approve it.</p>"
                    f'<p class="soft">This page updates by itself. <a href="/guest/?id={quote(mac)}">Check now</a></p>',
                    refresh=f"4;url=/guest/?id={quote(mac)}",
                ),
            )
        if status == "connected":
            return self._send(
                200,
                page(
                    "You're connected",
                    f"{mark('yes')}<h1>You're connected</h1><p>You have WiFi {e(seen['duration'])}. You can close this page.</p>",
                ),
            )
        if status == "denied":
            return self._send(
                200,
                page(
                    "Not approved",
                    f"{mark('no')}<h1>Your request wasn't approved</h1><p>Please come and speak to us.</p>",
                ),
            )
        if status == "lapsed" and not error:
            error = "Your last request wasn't answered. You can ask again."
        guest = None if new_name else seen["guest"]
        problem = f'<p class="err" role="alert">{e(error)}</p>' if error else ""
        if guest:
            head = (
                f"<h1>Welcome back, {e(guest)}</h1>"
                f'<p class="soft">Not {e(guest)}? <a href="/guest/?id={quote(mac)}&amp;rename=1">Change the name</a></p>'
            )
            who = note = ""
        else:
            head = f"<h1>{e(self.network)}</h1><p>Tell us who you are and we'll let you on.</p>"
            who = (
                '<label class="f" for="name">Your name</label>'
                f'<input type="text" id="name" name="name" required maxlength="{NAME_LENGTH}" autocomplete="name" '
                f'autocapitalize="words" value="{e(typed)}">'
            )
            note = '<p class="soft">We keep your name so we recognise this device next time.</p>'
        if not seen["choices"] and not seen["dates"]:
            again = f'<p><a href="/guest/?id={quote(mac)}">Try again</a></p>'
            return self._send(200, page(self.network, f"{mark('no')}<h1>{e(self.network)}</h1>{problem}{again}"))
        choices = [*seen["choices"], *([{"value": "date", "label": "Choose date", "note": ""}] if seen["dates"] else [])]
        ticked = " checked" if child or seen["child"] else ""
        options = "".join(
            f'<label class="opt"><input type="radio" name="choice" value="{e(c["value"])}" required{" checked" if i == 0 else ""}>'
            f'<span>{e(c["label"])}{"<small>" + e(c["note"]) + "</small>" if c["note"] else ""}</span></label>'
            for i, c in enumerate(choices)
        )
        dates = ""
        if seen["dates"]:
            # A plain list: date pickers aren't dependable in sign-in windows.
            days = "".join(f'<option value="{e(d["value"])}">{e(d["label"])}</option>' for d in seen["dates"])
            dates = f'<div class="dates"><label class="f" for="date">Until the end of</label><select id="date" name="date">{days}</select></div>'
        self._send(
            200,
            page(
                self.network,
                f'{mark("wifi")}{head}{problem}<form class="ask card" method="post" action="/guest/ask">'
                f'<input type="hidden" name="id" value="{e(mac)}">{who}'
                f'<fieldset><legend>How long would you like?</legend><div class="opts">{options}</div>{dates}</fieldset>'
                f'<label class="tick"><input type="checkbox" name="child" value="1"{ticked}>'
                "<span>This is a child's device<small>Blocks adult sites and VPNs</small></span></label>"
                f"<button>Ask for access</button></form><p class=\"soft notice\">{NOTICE}</p>{note}",
            ),
        )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)
    sock = socket.socket(fileno=int(sys.argv[1]))
    setup = json.loads(sock.recv(8192))
    desk = Caller(sock)
    handler = type(
        "Handler", (GuestHandler,), {"desk": desk, "network": setup["network"]}
    )
    server = GuestServer(("0.0.0.0", setup["port"]), handler)
    lock_down()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log.info("The guests' page is ready and locked down")
    desk.listen()
    os._exit(0)  # the rest of the app has stopped


if __name__ == "__main__":
    main()
