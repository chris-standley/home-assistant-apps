"""The one line between the guests' page and the rest of the app.

The two run as separate processes joined by a private pair of sockets. The
guests' page may ask exactly two questions, `view` and `ask`, and everything it
sends is checked here as if it came from the guest directly.
"""

from __future__ import annotations

import itertools
import json
import logging
import socket
import threading
from concurrent.futures import Future, ThreadPoolExecutor

log = logging.getLogger(__name__)

SIZE = 8192
WORKERS = 8
WAITING = 32
CALLS = {
    "view": {"mac": str, "ip": str},
    "ask": {"mac": str, "ip": str, "name": (str, type(None)), "choice": str, "device": str, "child": bool},
}


class Unavailable(RuntimeError):
    pass


def answer_calls(sock: socket.socket, service) -> None:
    """The keyholder's end. Returns when the guests' page has gone."""
    pool = ThreadPoolExecutor(WORKERS)
    slots = threading.Semaphore(WAITING)
    sending = threading.Lock()

    def reply(number: int, body: dict) -> None:
        with sending:
            sock.sendall(json.dumps({"id": number, **body}).encode())

    def run(number: int, call: str, args: dict) -> None:
        try:
            reply(number, {"ok": getattr(service, f"guest_{call}")(**args)})
        except OSError:
            pass
        except Exception:  # noqa: BLE001 - details go to the log, not to guests
            log.exception("A guest's %s failed", call)
            reply(number, {"failed": True})
        finally:
            slots.release()

    while True:
        raw = sock.recv(SIZE)
        if not raw:
            return
        try:
            msg = json.loads(raw)
            number, call, args = msg["id"], msg["call"], msg["args"]
            wanted = CALLS[call]
            if type(number) is not int or args.keys() != wanted.keys():
                raise ValueError("wrong arguments")
            for key, kind in wanted.items():
                if not isinstance(args[key], kind) or (isinstance(args[key], bool) and kind is not bool):
                    raise ValueError(f"wrong type for {key}")
                if isinstance(args[key], str) and len(args[key]) > 200:
                    raise ValueError(f"{key} is too long")
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as err:
            log.warning("Ignored a malformed message from the guests' page: %r", err)
            continue
        if slots.acquire(blocking=False):
            pool.submit(run, number, call, args)
        else:
            reply(number, {"failed": True})


class Caller:
    """The guests' page's end."""

    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.numbers = itertools.count(1)
        self.waiting: dict[int, Future] = {}
        self.lock = threading.Lock()

    def listen(self) -> None:
        """Hand out answers. Returns when the other process has gone."""
        while raw := self.sock.recv(SIZE):
            msg = json.loads(raw)
            with self.lock:
                future = self.waiting.pop(msg["id"], None)
            if future:
                future.set_result(msg)

    def _call(self, call: str, **args) -> dict:
        number, future = next(self.numbers), Future()
        with self.lock:
            self.waiting[number] = future
            self.sock.sendall(json.dumps({"id": number, "call": call, "args": args}).encode())
        try:
            msg = future.result(timeout=45)
        except TimeoutError:
            raise Unavailable from None
        finally:
            with self.lock:
                self.waiting.pop(number, None)
        if "ok" not in msg:
            raise Unavailable
        return msg["ok"]

    def guest_view(self, mac: str, ip: str) -> dict:
        return self._call("view", mac=mac, ip=ip)

    def guest_ask(self, mac: str, ip: str, name: str | None, choice: str, device: str, child: bool) -> dict:
        return self._call("ask", mac=mac, ip=ip, name=name, choice=choice, device=device, child=child)
