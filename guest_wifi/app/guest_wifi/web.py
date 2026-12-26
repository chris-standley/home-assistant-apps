"""Two web servers: the guests' page, and the hosts' page in Home Assistant.

They are separate ports so that nothing for hosts is reachable from the guest
network. The guests' page is plain HTML with no scripts, because the sign-in
windows phones open are cut-down browsers.
"""

from __future__ import annotations

import html
import logging
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

from .service import Service
from .store import NAME_LENGTH, Refused, clean_mac, clean_name
from .unifi import UniFiError

log = logging.getLogger(__name__)

INGRESS = "172.30.32.2"
e = html.escape

CSS = """
:root{color-scheme:light dark;--bg:#f3f5f4;--card:#fff;--ink:#16211d;--soft:#5b6a64;--line:#cfd8d4;--go:#176b4d;--on:#fff}
@media(prefers-color-scheme:dark){:root{--bg:#101614;--card:#1a2320;--ink:#e9f0ed;--soft:#9fb0a9;--line:#35443e;--go:#5fcf9f;--on:#0c1a14}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.5 system-ui,-apple-system,sans-serif}
main{max-width:460px;margin:0 auto;padding:32px 20px}
h1{font-size:28px;line-height:1.2;margin:0 0 8px}h2{font-size:18px;margin:32px 0 8px}
p{margin:0 0 16px}.soft{color:var(--soft);font-size:15px}
label.f,legend{display:block;font-weight:600;margin:0 0 8px;padding:0}
input[type=text]{width:100%;font:inherit;padding:12px;border:1px solid var(--line);border-radius:10px;background:var(--card);color:var(--ink);margin-bottom:24px}
fieldset{border:0;padding:0;margin:0 0 24px}
.opt{display:flex;gap:12px;align-items:center;padding:12px;border:1px solid var(--line);border-radius:10px;background:var(--card);margin-bottom:8px}
.opt input{width:20px;height:20px;accent-color:var(--go);margin:0}
button{font:inherit;font-weight:600;border:0;border-radius:10px;padding:13px 18px;background:var(--go);color:var(--on);cursor:pointer}
form.ask button{width:100%}
button.quiet{background:none;color:var(--ink);border:1px solid var(--line)}
a{color:var(--go)}.err{border-left:4px solid #c0392b;padding:8px 12px;background:var(--card)}
.row{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px;margin-bottom:8px}
.row form{display:inline-block;margin:10px 8px 0 0}
"""


def page(title: str, body: str, refresh: str = "") -> bytes:
    meta = f'<meta http-equiv="refresh" content="{e(refresh)}">' if refresh else ""
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(title)}</title>'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">{meta}<style>{CSS}</style></head>'
        f"<body><main>{body}</main></body></html>"
    ).encode()


class Base(BaseHTTPRequestHandler):
    service: Service
    network: str
    server_version = "GuestWiFi"
    sys_version = ""
    timeout = 20  # drop connections that go quiet

    def log_message(self, fmt: str, *args) -> None:
        log.debug("%s %s", self.address_string(), fmt % args)

    def _send(self, status: int, body: bytes = b"", location: str = "") -> None:
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
        self.send_header("Referrer-Policy", "no-referrer")
        if location:
            self.send_header("Location", location)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _form(self) -> dict[str, str]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return {}
        if not 0 < length <= 4096:
            return {}
        text = self.rfile.read(length).decode("utf-8", "replace")
        return {k: v[0] for k, v in parse_qs(text).items()}

    def do_HEAD(self) -> None:
        self.do_GET()


class GuestHandler(Base):
    def do_GET(self) -> None:
        url = urlparse(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/health":
            return self._send(200, b"ok")
        if url.path != "/" and not url.path.startswith("/guest/"):
            return self._send(404, page("Not found", "<h1>Page not found</h1>"))
        mac = clean_mac(query.get("id", ""))
        if not mac:
            return self._send(
                200,
                page(self.network, f"<h1>{e(self.network)}</h1><p>Join the guest WiFi and this page will open by itself.</p>"),
            )
        self._show(mac, new_name="rename" in query)

    def do_POST(self) -> None:
        form = self._form()
        mac = clean_mac(form.get("id", ""))
        if urlparse(self.path).path != "/guest/ask" or not mac:
            return self._send(400, page("Sorry", "<h1>Something went wrong</h1><p>Please rejoin the WiFi and try again.</p>"))
        name = clean_name(form.get("name", ""))
        try:
            if "name" not in form:
                guest = self.service.recognise(mac, self.client_address[0])
                name = guest["name"] if guest else ""
            minutes = int(form["minutes"]) if form.get("minutes", "").isascii() and form.get("minutes", "").isdigit() else 0
            self.service.ask(mac, name, minutes)
        except Refused as err:
            return self._show(mac, error=str(err), typed=name, new_name="name" in form)
        except UniFiError as err:
            log.error("%s", err)
            return self._show(mac, error="The WiFi isn't responding. Please try again shortly.", typed=name, new_name="name" in form)
        self._send(303, location=f"/guest/?id={quote(mac)}")

    def _show(self, mac: str, error: str = "", typed: str = "", new_name: bool = False) -> None:
        request = self.service.store.request_for(mac)
        status = request["status"] if request else ""
        again = f"4;url=/guest/?id={quote(mac)}"
        if status in ("pending", "approving"):
            return self._send(
                200,
                page(
                    "Waiting for approval",
                    "<h1>Waiting for approval</h1><p>We've sent your request to your host's phone. "
                    "Keep this page open and you'll be connected as soon as they say yes.</p>"
                    f'<p class="soft">This page updates by itself. <a href="/guest/?id={quote(mac)}">Check now</a></p>',
                    again,
                ),
            )
        if status == "approved" and self._still_on(mac):
            return self._send(
                200,
                page(
                    "You're connected",
                    f"<h1>You're connected</h1><p>You have WiFi for {e(self.service.label(request['minutes']))}. "
                    "You can close this page.</p>",
                ),
            )
        if status == "denied":
            return self._send(
                200, page("Not approved", "<h1>Your request wasn't approved</h1><p>Please speak to your host.</p>")
            )
        if status == "lapsed" and not error:
            error = "Your last request wasn't answered. You can ask again."
        self._ask_page(mac, error, typed, new_name)

    def _still_on(self, mac: str) -> bool:
        """An approval can be ended early, and then the guest may ask again."""
        try:
            client = self.service.unifi.find(mac)
            if not client:
                return True
            return self.service.unifi.client(client["id"]).get("access", {}).get("authorized", True)
        except UniFiError:
            return True

    def _ask_page(self, mac: str, error: str, typed: str, new_name: bool) -> None:
        guest = None
        if not new_name:
            try:
                guest = self.service.recognise(mac, self.client_address[0])
            except UniFiError as err:
                log.error("%s", err)
        if guest:
            head = (
                f"<h1>Welcome back, {e(guest['name'])}</h1>"
                f'<p class="soft">Not {e(guest["name"])}? <a href="/guest/?id={quote(mac)}&amp;rename=1">Change the name</a></p>'
            )
            who = ""
        else:
            head = f"<h1>{e(self.network)}</h1><p>Tell us who you are and your host will let you on.</p>"
            who = (
                '<label class="f" for="name">Your name</label>'
                f'<input type="text" id="name" name="name" required maxlength="{NAME_LENGTH}" autocomplete="name" '
                f'autocapitalize="words" value="{e(typed)}">'
            )
        options = "".join(
            f'<label class="opt"><input type="radio" name="minutes" value="{m}" required{" checked" if i == 0 else ""}>{e(text)}</label>'
            for i, (text, m) in enumerate(self.service.durations)
        )
        note = "" if guest else '<p class="soft" style="margin-top:16px">We keep your name so we recognise this device next time.</p>'
        problem = f'<p class="err" role="alert">{e(error)}</p>' if error else ""
        self._send(
            200,
            page(
                self.network,
                f'{head}{problem}<form class="ask" method="post" action="/guest/ask">'
                f'<input type="hidden" name="id" value="{e(mac)}">{who}'
                f"<fieldset><legend>How long would you like access for?</legend>{options}</fieldset>"
                f"<button>Ask for access</button></form>{note}",
            ),
        )


class HostHandler(Base):
    """Shown inside Home Assistant, which has already checked who is signed in."""

    allowed = {INGRESS}

    def _outsider(self) -> bool:
        if self.client_address[0] in self.allowed:
            return False
        self._send(403, page("Not allowed", "<h1>Open this from Home Assistant</h1>"))
        return True

    def do_GET(self) -> None:
        if not self._outsider():
            self._send(200, self._home())

    def do_POST(self) -> None:
        if self._outsider():
            return
        form = self._form()
        what = form.get("do", "")
        error = ""
        try:
            if what in ("approve", "deny"):
                if not self.service.answer(form.get("token", ""), what == "approve"):
                    error = "That request had already been answered."
            elif what == "disconnect":
                for mac in filter(None, map(clean_mac, form.get("macs", "").split(","))):
                    self.service.disconnect(mac)
            elif what == "forget":
                self.service.forget(form.get("guest", ""))
        except UniFiError as err:
            error = str(err)
        self._send(200, self._home(error))

    def _home(self, error: str = "") -> bytes:
        svc = self.service

        def button(text: str, quiet: bool = False, **fields: str) -> str:
            hidden = "".join(f'<input type="hidden" name="{k}" value="{e(v)}">' for k, v in fields.items())
            return f'<form method="post" action="./">{hidden}<button{" class=quiet" if quiet else ""}>{e(text)}</button></form>'

        def day(stamp: float) -> str:
            return time.strftime("%d %b %Y", time.localtime(stamp))

        error = error or svc.poll_error or ""
        out = ["<h1>Guest WiFi</h1>", f'<p class="err" role="alert">{e(error)}</p>' if error else ""]
        pending = svc.store.pending()
        out.append("<h2>Waiting for approval</h2>")
        for r in pending:
            out.append(
                f'<div class="row"><strong>{e(r["name"])}</strong> would like {e(svc.label(r["minutes"]))}<br>'
                + button("Approve", do="approve", token=r["token"])
                + button("Deny", True, do="deny", token=r["token"])
                + "</div>"
            )
        if not pending:
            out.append('<p class="soft">Nobody is waiting.</p>')
        out.append("<h2>Here now</h2>")
        here = svc.guests_here()
        for p in here:
            ends = f'Access ends {e(p["expires"][:16].replace("T", " "))} UTC' if p["expires"] else "No end time"
            count = "1 device" if p["devices"] == 1 else f'{p["devices"]} devices'
            out.append(
                f'<div class="row"><strong>{e(p["name"])}</strong><br><span class="soft">{count}. {ends}</span><br>'
                + button("Disconnect", True, do="disconnect", macs=",".join(p["macs"]))
                + "</div>"
            )
        if not here:
            out.append('<p class="soft">No guests are connected.</p>')
        out.append("<h2>Everyone who has visited</h2>")
        with svc.store.lock:
            people = sorted(svc.store.guests.items(), key=lambda g: -g[1]["last_visit"])
        for gid, g in people:
            out.append(
                f'<div class="row"><strong>{e(g["name"])}</strong><br><span class="soft">First visit {day(g["first_visit"])}, '
                f'last approved {day(g["last_visit"])}</span><br>' + button("Forget", True, do="forget", guest=gid) + "</div>"
            )
        if not people:
            out.append('<p class="soft">Nobody yet.</p>')
        return page("Guest WiFi", "".join(out))


def make_server(handler: type[Base], service: Service, port: int, network: str = "Guest WiFi", host: str = "0.0.0.0", **attrs):
    bound = type(handler.__name__, (handler,), {"service": service, "network": network, **attrs})
    server = ThreadingHTTPServer((host, port), bound)
    server.daemon_threads = True
    return server
