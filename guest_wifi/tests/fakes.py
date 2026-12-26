"""Stand-ins for the UniFi console and for Home Assistant, over real HTTP."""

import base64
import hashlib
import json
import re
import struct
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

API = "/proxy/network/integration/v1"
FILTERS = "/proxy/network/v2/api/site/default/content-filtering"


def serve(handler, **attrs):
    server = ThreadingHTTPServer(("127.0.0.1", 0), type("H", (handler,), attrs))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}"


class _Json(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        return json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or "{}")


class FakeUniFi:
    def __init__(self):
        self.clients, self.actions, self.down = {}, [], False
        self.filters, self.policies, self.no_filters, self.writes = {}, {}, False, []
        fake = self

        class H(_Json):
            def do_GET(self):
                url = urlparse(self.path)
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                if fake.down:
                    return self.reply({}, 503)
                if self.headers.get("X-API-KEY") != "key":
                    return self.reply({}, 401)
                path = url.path.removeprefix(API)
                if url.path == FILTERS:
                    return self.reply(list(fake.filters.values()), 403 if fake.no_filters else 200)
                lists = {
                    "/sites/s1/firewall/zones": [{"id": f"z-{n}", "name": n} for n in ("Internal", "External", "Hotspot")],
                    "/sites/s1/firewall/policies": [{"id": "theirs", "name": "Block something"}, *fake.policies.values()],
                    "/dpi/categories": [{"id": 3, "name": "Business"}, {"id": 11, "name": "Tunneling and proxy services"}],
                }
                if path in lists:
                    off = int(q["offset"])
                    return self.reply({"totalCount": len(lists[path]), "data": lists[path][off:]})
                if path == "/sites":
                    return self.reply({"totalCount": 1, "data": [{"id": "s1", "name": "Default", "internalReference": "default"}]})
                if path == "/sites/s1/clients":
                    rows = list(fake.clients.values())
                    if m := re.fullmatch(r"macAddress\.eq\('(.*)'\)", q.get("filter", "")):
                        rows = [c for c in rows if c["macAddress"] == m[1]]
                    off = int(q["offset"])
                    # The list only says who is a guest; the detail says who is approved.
                    data = [{**c, "access": {"type": c["access"]["type"]}} for c in rows[off : off + 2]]
                    return self.reply({"totalCount": len(rows), "data": data})
                c = fake.clients.get(path.rsplit("/", 1)[-1])
                return self.reply(c or {}, 200 if c else 404)

            def do_POST(self):
                if FILTERS in self.path or "/firewall/policies" in self.path:
                    return self.save("POST")
                cid, body = self.path.split("/")[-2], self.body()
                fake.actions.append((cid, body))
                on = body["action"] == "AUTHORIZE_GUEST_ACCESS"
                acc = fake.clients[cid]["access"]
                acc["authorized"] = on
                acc.pop("authorization", None)
                if on:
                    acc["authorization"] = {"expiresAt": "2026-12-27T18:00:00Z"}
                self.reply({})

            def do_PUT(self):
                self.save("PUT")

            def do_DELETE(self):
                self.save("DELETE")

            def save(self, method):
                if fake.no_filters and FILTERS in self.path:
                    return self.reply({}, 403)
                shelf, key = (fake.filters, "_id") if FILTERS in self.path else (fake.policies, "id")
                fake.writes.append(method)
                ref = self.path.rsplit("/", 1)[-1]
                if method == "DELETE":
                    del shelf[ref]
                    return self.reply({})
                if method == "POST":
                    ref = f"n{len(fake.writes)}"
                body = self.body()
                shelf[ref] = {**body, key: ref, "index": 10000}
                self.reply(shelf[ref])

        self.server, self.url = serve(H)

    def join(self, mac, ip="127.0.0.1", kind="GUEST"):
        cid = "c" + mac.replace(":", "")
        self.clients[cid] = {"id": cid, "macAddress": mac, "ipAddress": ip, "name": "phone", "access": {"type": kind, "authorized": False}}
        return cid


class FakeHA:
    """Collects notifications, and plays button taps over a real WebSocket."""

    def __init__(self):
        self.sent, self.taps, self.subscribed = [], [], threading.Event()
        fake = self

        class H(_Json):
            protocol_version = "HTTP/1.1"

            def do_POST(self):
                fake.sent.append((self.path.rsplit("/", 1)[-1], self.body()))
                self.reply([])

            def do_GET(self):
                key = self.headers["Sec-WebSocket-Key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
                self.send_response(101)
                self.send_header("Upgrade", "websocket")
                self.send_header("Connection", "Upgrade")
                self.send_header("Sec-WebSocket-Accept", base64.b64encode(hashlib.sha1(key.encode()).digest()).decode())
                self.end_headers()
                self.close_connection = True
                self.out({"type": "auth_required"})
                assert self.read()["access_token"] == "tok"
                self.out({"type": "auth_ok"})
                assert self.read()["event_type"] == "mobile_app_notification_action"
                self.out({"id": 1, "type": "result", "success": True})
                fake.subscribed.set()
                while True:
                    while fake.taps:
                        self.out({"id": 1, "type": "event", "event": {"data": {"action": fake.taps.pop(0)}}})
                    time.sleep(0.02)

            def out(self, data):
                raw = json.dumps(data).encode()
                size = bytes([len(raw)]) if len(raw) < 126 else b"\x7e" + struct.pack(">H", len(raw))
                self.wfile.write(b"\x81" + size + raw)
                self.wfile.flush()

            def read(self):
                n = self.rfile.read(2)[1] & 127
                if n == 126:
                    n = struct.unpack(">H", self.rfile.read(2))[0]
                mask = self.rfile.read(4)
                return json.loads(bytes(b ^ mask[i % 4] for i, b in enumerate(self.rfile.read(n))))

        self.server, self.url = serve(H)
