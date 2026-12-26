"""The hosts' page, shown inside Home Assistant."""

from __future__ import annotations

import time
from datetime import datetime
from html import escape as e

from .devices import with_article
from .http import Base
from .look import HOME_ASSISTANT, page
from .service import Service
from .text import clean_mac
from .unifi import UniFiError

INGRESS = "172.30.32.2"


def when(stamp: str) -> str:
    """UniFi's UTC time, in local time (Home Assistant sets the app's time zone)."""
    try:
        return datetime.fromisoformat(stamp).astimezone().strftime("%a %d %b at %H:%M")
    except ValueError:
        return stamp


class HostHandler(Base):
    """Shown inside Home Assistant, which has already checked who is signed in."""

    service: Service
    allowed = {INGRESS}

    def _outsider(self) -> bool:
        if self.client_address[0] in self.allowed:
            return False
        self._send(403, page("Not allowed", "<h1>Open this from Home Assistant</h1>", HOME_ASSISTANT))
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
                f'<div class="row"><strong>{e(r["name"])}</strong> would like {e(svc.label(r["minutes"]))} on {e(with_article(r["kind"]))}<br>'
                + button("Approve", do="approve", token=r["token"])
                + button("Deny", True, do="deny", token=r["token"])
                + "</div>"
            )
        if not pending:
            out.append('<p class="soft">Nobody is waiting.</p>')
        out.append("<h2>Here now</h2>")
        here = svc.guests_here()
        for p in here:
            ends = f'Access ends {e(when(p["expires"]))}' if p["expires"] else "No end time"
            count = ", ".join(p["kinds"]) or ("1 device" if p["devices"] == 1 else f'{p["devices"]} devices')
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
        return page("Guest WiFi", "".join(out), HOME_ASSISTANT, wide=True)
