"""What the two web servers share."""

from __future__ import annotations

import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

log = logging.getLogger(__name__)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        log.debug("Connection from %s failed", client_address[0], exc_info=True)


class Base(BaseHTTPRequestHandler):
    server_version = "GuestWiFi"
    sys_version = ""
    timeout = 20  # drop connections that go quiet

    def log_message(self, fmt: str, *args) -> None:
        log.debug("%s %s", self.address_string(), fmt % args)

    def _send(
        self,
        status: int,
        body: bytes = b"",
        location: str = "",
        kind: str = "text/html; charset=utf-8",
        cache: str = "no-store",
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; font-src 'self'")
        self.send_header("X-Content-Type-Options", "nosniff")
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
        try:
            return {k: v[0] for k, v in parse_qs(text, max_num_fields=20).items()}
        except ValueError:
            return {}

    def do_HEAD(self) -> None:
        self.do_GET()
