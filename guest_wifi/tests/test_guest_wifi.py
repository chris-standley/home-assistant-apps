import threading
import time

import pytest
import requests
from fakes import FakeHA, FakeUniFi

from guest_wifi.homeassistant import Entities, HomeAssistant
from guest_wifi.service import Service, parse_duration
from guest_wifi.store import Refused, Store, clean_mac, clean_name
from guest_wifi.unifi import UniFi, UniFiError
from guest_wifi.web import GuestHandler, HostHandler, make_server

A, B, C = "aa:bb:cc:00:00:01", "aa:bb:cc:00:00:02", "aa:bb:cc:00:00:03"


class Clock:
    now = 1_800_000_000.0

    def __call__(self):
        return self.now


class World:
    def __init__(self, tmp_path):
        self.unifi, self.ha, self.clock = FakeUniFi(), FakeHA(), Clock()
        self.path = tmp_path / "guests.json"
        self.api = HomeAssistant(["notify.mobile_app_a", "mobile_app_b"], token="tok", base=self.ha.url)
        self.entities = Entities()
        self.svc = Service(
            Store(self.path, self.clock), UniFi(self.unifi.url, "key"), self.api, self.entities,
            ["3 hours", "1 day"], 10, sleep=lambda s: None,
        )
        self.guest = self._start(GuestHandler)
        self.host = self._start(HostHandler, allowed={"127.0.0.1"})

    def _start(self, handler, **attrs):
        server = make_server(handler, self.svc, 0, "Our WiFi", "127.0.0.1", **attrs)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{server.server_port}"

    def see(self, mac, extra=""):
        return requests.get(f"{self.guest}/guest/s/default/?id={mac}&ap=x&ssid=G&url=http://captive.apple.com{extra}").text

    def ask(self, mac, name="Alice", minutes="180"):
        data = {"id": mac, "minutes": minutes, **({"name": name} if name is not None else {})}
        return requests.post(f"{self.guest}/guest/ask", data=data).text

    def token(self):
        return self.svc.store.pending()[0]["token"]


@pytest.fixture
def w(tmp_path):
    return World(tmp_path)


def wait(check):
    for _ in range(200):
        if check():
            return
        time.sleep(0.02)
    raise AssertionError("timed out")


def test_whole_visit_with_a_tap_on_the_phone(w):
    cid = w.unifi.join(A)
    threading.Thread(target=w.api.listen, args=(w.svc.answer,), daemon=True).start()
    assert w.ha.subscribed.wait(5)

    assert "Your name" in w.see(A)
    assert "Waiting for approval" in w.ask(A)
    assert not w.unifi.actions  # nothing happens before approval
    assert [s for s, _ in w.ha.sent] == ["mobile_app_a", "mobile_app_b"]
    note = w.ha.sent[0][1]
    assert note["message"] == "Alice would like WiFi for 3 hours. First visit."

    w.ha.taps.append(note["data"]["actions"][0]["action"])
    wait(lambda: "You're connected" in w.see(A))
    assert w.unifi.actions == [(cid, {"action": "AUTHORIZE_GUEST_ACCESS", "timeLimitMinutes": 180})]
    wait(lambda: w.entities.last and '"names": ["Alice"]' in w.entities.last)
    cleared = [s for s, p in w.ha.sent if p["message"] == "clear_notification"]
    assert cleared == ["mobile_app_a", "mobile_app_b"]


def test_returning_guest_only_picks_a_duration_but_still_needs_approval(w):
    cid = w.unifi.join(A)
    w.ask(A)
    w.svc.answer(w.token(), True)
    w.unifi.clients[cid]["access"] = {"type": "GUEST", "authorized": False}
    w.clock.now += 86400
    text = w.see(A)
    assert "Welcome back, Alice" in text and "Your name" not in text
    w.ask(A, name=None, minutes="1440")
    assert w.ha.sent[-1][1]["message"] == "Alice would like WiFi for 1 day. Has been before."
    assert len(w.unifi.actions) == 1
    assert "Your name" in w.see(A, "&rename=1") or "Waiting" in w.see(A)


def test_name_is_not_shown_to_someone_typing_another_devices_address(w):
    w.unifi.join(A)
    w.ask(A)
    w.svc.answer(w.token(), True)
    w.clock.now += 86400
    w.unifi.join(A, ip="10.9.9.9")
    assert "Alice" not in w.see(A)
    assert "enter your name" in w.ask(A, name=None)


def test_deny_blocks_for_a_while(w):
    w.unifi.join(A)
    w.ask(A)
    w.svc.answer(w.token(), False)
    assert "approved" in w.see(A) and not w.unifi.actions
    w.ask(A)
    assert not w.svc.store.pending()
    assert not w.svc.store.guests  # refused names aren't kept
    w.clock.now += 601
    assert "Your name" in w.see(A)


def test_only_the_first_answer_counts(w):
    w.unifi.join(A)
    w.ask(A)
    token = w.token()
    assert w.svc.answer(token, False) is True
    assert w.svc.answer(token, True) is False
    assert not w.unifi.actions


def test_asking_twice_notifies_once_and_unanswered_requests_lapse(w):
    w.unifi.join(A)
    w.ask(A)
    w.ask(A)
    assert len(w.ha.sent) == 2  # one per phone
    token = w.token()
    w.clock.now += 1801
    assert "wasn&#x27;t answered" in w.see(A)
    assert w.svc.answer(token, True) is False and not w.unifi.actions


def test_devices_not_on_the_guest_wifi_cannot_ask(w):
    w.unifi.join(B, kind="DEFAULT")
    for mac in (A, B):
        assert "see your device" in w.ask(mac)
    assert not w.ha.sent


def test_bad_input(w):
    w.unifi.join(A)
    assert "choose how long" in w.ask(A, minutes="99999")
    assert "choose how long" in w.ask(A, minutes="²")
    assert "enter your name" in w.ask(A, name="<>")
    assert requests.post(f"{w.guest}/guest/ask", data={"id": "x"}).status_code == 400
    assert requests.post(f"{w.guest}/guest/ask", data=b"a" * 9000).status_code == 400
    assert not w.ha.sent


def test_unifi_failing_at_approval_tells_the_hosts(w):
    w.unifi.join(A)
    w.ask(A)
    w.unifi.clients.clear()
    w.svc.answer(w.token(), True)
    assert "Couldn't let Alice on" in w.ha.sent[-1][1]["message"]
    w.unifi.join(A)
    assert "ask again" in w.see(A)


def test_who_is_here(w):
    ids = {}
    for mac, name in ((A, "Alice"), (B, "alice"), (C, "Bob")):
        ids[mac] = w.unifi.join(mac)
        w.ask(mac, name)
        w.svc.answer(w.token(), True)
    here = w.svc.guests_here()
    assert [(p["name"], p["devices"]) for p in here] == [("Alice", 2), ("Bob", 1)]

    del w.unifi.clients[ids[C]]  # Bob's phone sleeps
    w.clock.now += 300
    w.svc.poll()
    assert len(w.svc.guests_here()) == 2
    w.clock.now += 400  # and he has gone
    w.svc.poll()
    assert [p["name"] for p in w.svc.guests_here()] == ["Alice"]

    w.unifi.down = True  # an outage isn't everyone leaving
    w.clock.now += 5000
    w.svc.poll()
    assert [p["name"] for p in w.svc.guests_here()] == ["Alice"] and w.svc.poll_error
    w.unifi.down = False

    for mac in (A, B):  # their time runs out while still in range
        w.unifi.clients[ids[mac]]["access"] = {"type": "GUEST", "authorized": False}
    w.svc.poll()
    assert w.svc.guests_here() == []


def test_hosts_page(w):
    w.unifi.join(A)
    w.ask(A)
    assert "Alice" in requests.get(w.host).text
    requests.post(w.host + "/", data={"do": "approve", "token": w.token()})
    assert w.unifi.actions[-1][1]["action"] == "AUTHORIZE_GUEST_ACCESS"
    requests.post(w.host + "/", data={"do": "disconnect", "macs": A})
    assert w.unifi.actions[-1][1]["action"] == "UNAUTHORIZE_GUEST_ACCESS"
    assert "Welcome back" in w.see(A)
    gid = next(iter(w.svc.store.guests))
    requests.post(w.host + "/", data={"do": "forget", "guest": gid})
    assert not w.svc.store.guests and not w.svc.store.devices


def test_hosts_page_is_closed_to_everyone_else(w):
    assert HostHandler.allowed == {"172.30.32.2"}
    url = w._start(HostHandler)
    assert requests.get(url).status_code == 403
    assert requests.post(url, data={"do": "approve"}).status_code == 403
    assert requests.post(w.guest + "/", data={"do": "approve", "id": A}).status_code == 400


def test_memory_survives_a_restart(w):
    w.unifi.join(A)
    w.ask(A)
    again = Store(w.path, w.clock)
    assert again.pending()[0]["name"] == "Alice"


def test_too_many_requests(tmp_path):
    s = Store(tmp_path / "g.json")
    for i in range(10):
        s.ask(f"aa:bb:cc:00:01:{i:02x}", "X", 60)
    with pytest.raises(Refused):
        s.ask(A, "X", 60)


def test_wrong_key(w):
    with pytest.raises(UniFiError, match="API key"):
        UniFi(w.unifi.url, "nope").clients()


@pytest.mark.parametrize(
    "typed,kept",
    [("  Zoë  O'Neil-Smith ", "Zoë O'Neil-Smith"), ("J. Smith", "J. Smith"), ("李雷", "李雷"),
     ("[x](http://evil.com)", "xhttpevilcom"), ("<b>Al</b>", "bAlb"), ("**", ""), ("123", ""), ("a" * 90, "a" * 40)],
)
def test_names(typed, kept):
    assert clean_name(typed) == kept


def test_small_things():
    assert parse_duration("3 hours") == ("3 hours", 180)
    assert parse_duration("1 week")[1] == 10080
    for bad in ("soon", "0 days", "3"):
        with pytest.raises(ValueError):
            parse_duration(bad)
    assert clean_mac("AA-BB-CC-00-00-01") == A
    assert clean_mac("zz") is None
    kinds = {t.split("/")[1] for t in Entities().discovery()}
    assert kinds == {"sensor", "binary_sensor"}
