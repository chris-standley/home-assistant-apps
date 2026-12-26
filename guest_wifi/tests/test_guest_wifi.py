import json
import socket
import threading
import time
from datetime import datetime

import pytest
import requests
from fakes import FakeHA, FakeUniFi

from guest_wifi.homeassistant import Entities, HomeAssistant
from guest_wifi.durations import DEFAULT, Durations, parse_option
from guest_wifi.service import Service
from guest_wifi.devices import KINDS, from_browser, refine, with_article
from guest_wifi.http import Server
from guest_wifi.portal import MAX_PER_GUEST, REQUESTS_PER_MINUTE, GuestHandler, GuestServer
from guest_wifi.rpc import Caller, Unavailable, answer_calls
from guest_wifi.store import Refused, Store
from guest_wifi.text import clean_mac, clean_name
from guest_wifi.unifi import UniFi, UniFiError
from guest_wifi.web import HomeHandler, when

IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148"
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
        ours, self.line = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        threading.Thread(target=answer_calls, args=(ours, self.svc), daemon=True).start()
        self.desk = Caller(self.line)
        threading.Thread(target=self.desk.listen, daemon=True).start()
        self.guest = self.start(GuestServer, GuestHandler, desk=self.desk, network="Our WiFi")
        self.home = self.start(Server, HomeHandler, service=self.svc, allowed={"127.0.0.1"})

    def start(self, server, handler, **attrs):
        s = server(("127.0.0.1", 0), type("H", (handler,), attrs))
        threading.Thread(target=s.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{s.server_port}"

    def see(self, mac, extra=""):
        return requests.get(f"{self.guest}/guest/s/default/?id={mac}&ap=x&ssid=G&url=http://captive.apple.com{extra}").text

    def ask(self, mac, name="Alice", choice="for:180", **extra):
        data = {"id": mac, "choice": choice, **extra, **({"name": name} if name is not None else {})}
        return requests.post(f"{self.guest}/guest/ask", data=data, headers={"User-Agent": IPHONE}).text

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
    assert note["message"] == "Alice would like WiFi for 3 hours on an iPhone. First visit."

    w.ha.taps.append(note["data"]["actions"][0]["action"])
    wait(lambda: "You're connected" in w.see(A))
    assert w.unifi.actions == [(cid, {"action": "AUTHORIZE_GUEST_ACCESS", "timeLimitMinutes": 180})]
    wait(lambda: w.entities.last and '"names": ["Alice"]' in w.entities.last)
    cleared = [s for s, p in w.ha.sent if p["message"] == "clear_notification"]
    assert cleared == ["mobile_app_a", "mobile_app_b"]


def test_returning_guest_only_picks_a_duration_but_still_needs_approval(w):
    cid = w.unifi.join(A)
    w.ask(A)
    w.svc.answer(w.token(), "full")
    w.unifi.clients[cid]["access"] = {"type": "GUEST", "authorized": False}
    w.clock.now += 86400
    text = w.see(A)
    assert "Welcome back, Alice" in text and "Your name" not in text
    w.ask(A, name=None, choice="for:1440")
    assert w.ha.sent[-1][1]["message"] == "Alice would like WiFi for 1 day on an iPhone. Has been before."
    assert len(w.unifi.actions) == 1
    assert "Your name" in w.see(A, "&rename=1") or "Waiting" in w.see(A)


def test_name_is_not_shown_to_someone_typing_another_devices_address(w):
    w.unifi.join(A)
    w.ask(A)
    w.svc.answer(w.token(), "full")
    w.clock.now += 86400
    w.unifi.join(A, ip="10.9.9.9")
    assert "Alice" not in w.see(A)
    assert "enter your name" in w.ask(A, name=None)


def test_deny_blocks_for_a_while(w):
    w.unifi.join(A)
    w.ask(A)
    w.svc.answer(w.token(), "deny")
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
    assert w.svc.answer(token, "deny") is True
    assert w.svc.answer(token, "full") is False
    assert not w.unifi.actions


def test_asking_twice_notifies_once_and_unanswered_requests_lapse(w):
    w.unifi.join(A)
    w.ask(A)
    w.ask(A)
    assert len(w.ha.sent) == 2  # one per phone
    token = w.token()
    w.clock.now += 1801
    assert "wasn&#x27;t answered" in w.see(A)
    assert w.svc.answer(token, "full") is False and not w.unifi.actions


def test_devices_not_on_the_guest_wifi_cannot_ask(w):
    w.unifi.join(B, kind="DEFAULT")
    for mac in (A, B):
        assert "see your device" in w.ask(mac)
    assert not w.ha.sent


def test_bad_input(w):
    w.unifi.join(A)
    assert "choose how long" in w.ask(A, choice="for:99999")
    assert "choose how long" in w.ask(A, choice="for:²")
    assert "enter your name" in w.ask(A, name="<>")
    assert requests.post(f"{w.guest}/guest/ask", data={"id": "x"}).status_code == 400
    assert requests.post(f"{w.guest}/guest/ask", data=b"a" * 9000).status_code == 400
    assert not w.ha.sent


def test_unifi_failing_at_approval_tells_the_household(w):
    w.unifi.join(A)
    w.ask(A)
    w.unifi.clients.clear()
    w.svc.answer(w.token(), "full")
    assert "Couldn't let Alice on" in w.ha.sent[-1][1]["message"]
    w.unifi.join(A)
    assert "ask again" in w.see(A)


def test_who_is_here(w):
    ids = {}
    for mac, name in ((A, "Alice"), (B, "alice"), (C, "Bob")):
        ids[mac] = w.unifi.join(mac)
        w.ask(mac, name)
        w.svc.answer(w.token(), "full")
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


def test_household_page(w):
    w.unifi.join(A)
    w.ask(A)
    assert "Alice" in requests.get(w.home).text
    requests.post(w.home + "/", data={"do": "full", "token": w.token()})
    assert w.unifi.actions[-1][1]["action"] == "AUTHORIZE_GUEST_ACCESS"
    requests.post(w.home + "/", data={"do": "disconnect", "macs": A})
    assert w.unifi.actions[-1][1]["action"] == "UNAUTHORIZE_GUEST_ACCESS"
    assert "Welcome back" in w.see(A)
    gid = next(iter(w.svc.store.guests))
    requests.post(w.home + "/", data={"do": "forget", "guest": gid})
    assert not w.svc.store.guests and not w.svc.store.devices


def test_household_page_is_closed_to_everyone_else(w):
    assert HomeHandler.allowed == {"172.30.32.2"}
    url = w.start(Server, HomeHandler, service=w.svc)
    assert requests.get(url).status_code == 403
    assert requests.post(url, data={"do": "full"}).status_code == 403
    assert requests.post(w.guest + "/", data={"do": "full", "id": A}).status_code == 400


def test_memory_survives_a_restart(w):
    w.unifi.join(A)
    w.ask(A)
    again = Store(w.path, w.clock)
    assert again.pending()[0]["name"] == "Alice"


def test_too_many_requests(tmp_path):
    s = Store(tmp_path / "g.json")
    for i in range(10):
        s.ask(f"aa:bb:cc:00:01:{i:02x}", "X", "for:60")
    with pytest.raises(Refused):
        s.ask(A, "X", "for:60")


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
    assert parse_option("3 hours") == ("3 hours", 180)
    assert parse_option("1 week")[1] == 10080
    for bad in ("soon", "0 days", "3"):
        with pytest.raises(ValueError):
            parse_option(bad)
    assert clean_mac("AA-BB-CC-00-00-01") == A
    assert clean_mac("zz") is None
    kinds = {t.split("/")[1] for t in Entities().discovery()}
    assert kinds == {"sensor", "binary_sensor"}


def test_device_types():
    mac = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15"
    assert from_browser(IPHONE) == "iphone"
    assert from_browser("Mozilla/5.0 (Linux; Android 14; SM-S911B) Chrome/130") == "samsung"
    assert from_browser("Mozilla/5.0 (Linux; Android 10; K) Chrome/130") == "android"
    assert from_browser("Mozilla/5.0 (Windows NT 10.0; Win64; x64)") == "windows"
    assert from_browser("<script>") == "unknown"
    assert refine(from_browser(mac), "Victorias-MacBook-Pro") == "mac_laptop"
    assert refine(from_browser(mac), "Sam's iPad") == "ipad"
    assert refine(from_browser(mac), "") == "mac_or_ipad"
    assert refine("android", "Pixel-9") == "pixel"
    assert refine("iphone", "MacBook") == "iphone"
    assert with_article("ipad") == "an iPad" and with_article("mac_laptop") == "a Mac laptop"
    assert with_article("unknown") == "an unrecognised device"


def test_device_type_reaches_home_assistant(w):
    w.unifi.join(A)
    w.ask(A)
    assert "on an iPhone" in requests.get(w.home).text
    w.svc.answer(w.token(), "full")
    assert json.loads(w.entities.last)["guests"][0]["device_types"] == ["iPhone"]


def test_keyholder_ignores_anything_unexpected_from_the_guest_page(w):
    w.unifi.join(A)
    good = {"mac": A, "ip": "1.1.1.1", "name": "Al", "choice": "for:180", "device": "iphone", "child": False}
    for bad in (
        b"nonsense", b"[]", b"[" * 5000,
        json.dumps({"id": 1, "call": "answer", "args": {"token": "x", "answer": "full"}}).encode(),
        json.dumps({"id": 1, "call": "ask", "args": {**good, "extra": 1}}).encode(),
        json.dumps({"id": 1, "call": "ask", "args": {**good, "choice": 180}}).encode(),
        json.dumps({"id": 1, "call": "ask", "args": {**good, "child": 1}}).encode(),
        json.dumps({"id": 1, "call": "ask", "args": {**good, "name": "x" * 500}}).encode(),
    ):
        w.line.send(bad)
    # Well formed, but not something the page would ever send:
    assert w.desk.guest_ask(A, "", "Al", "for:1000000", "iphone", False)["error"]
    assert w.desk.guest_ask("../sites", "", "Al", "for:180", "iphone", False)["error"]
    assert not w.ha.sent
    assert w.desk.guest_ask(A, "", "[Al](http://x)", "for:180", "made up", False)["error"] == ""
    assert w.ha.sent[0][1]["message"] == "Alhttpx would like WiFi for 3 hours on an unrecognised device. First visit."


def test_one_guest_cannot_hog_the_page(w):
    port = int(w.guest.rsplit(":", 1)[1])
    idle = [socket.create_connection(("127.0.0.1", port)) for _ in range(MAX_PER_GUEST)]
    time.sleep(0.2)
    with pytest.raises(requests.ConnectionError):
        requests.get(w.guest + "/health", timeout=5)
    for s in idle:
        s.close()
    wait(lambda: _ok(w.guest))
    for _ in range(REQUESTS_PER_MINUTE + 5):
        _ok(w.guest)
    assert not _ok(w.guest)


def _ok(url):
    try:
        return requests.get(url + "/health", timeout=5).ok
    except requests.ConnectionError:
        return False


def test_every_kind_has_a_label():
    assert all(with_article(k) for k in KINDS)


def test_end_times_are_local(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/London")
    time.tzset()
    assert when("2027-07-01T17:00:00Z") == "Thu 01 Jul at 18:00"
    assert when("odd") == "odd"
    monkeypatch.undo()
    time.tzset()


@pytest.fixture
def london(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/London")
    time.tzset()
    yield lambda text: datetime.fromisoformat(text).timestamp()
    monkeypatch.undo()
    time.tzset()


@pytest.mark.parametrize(
    "now,labels",
    [
        # Saturday: Monday comes before Friday
        ("2026-12-26T22:25", ["End of today/Sat 26 Dec", "End of tomorrow/Sun 27 Dec", "Until Monday/Mon 28 Dec", "Until Friday/Fri 1 Jan"]),
        ("2026-12-29T09:00", ["End of today/Tue 29 Dec", "End of tomorrow/Wed 30 Dec", "Until Friday/Fri 1 Jan", "Until Monday/Mon 4 Jan"]),
        # Thursday and Friday: Friday is already there under a clearer name
        ("2026-12-31T09:00", ["End of today/Thu 31 Dec", "End of tomorrow/Fri 1 Jan", "Until Monday/Mon 4 Jan"]),
        ("2027-01-01T09:00", ["End of today/Fri 1 Jan", "End of tomorrow/Sat 2 Jan", "Until Monday/Mon 4 Jan"]),
        # Nearly midnight: today isn't worth offering
        ("2026-12-26T23:50", ["End of tomorrow/Sun 27 Dec", "Until Monday/Mon 28 Dec", "Until Friday/Fri 1 Jan"]),
    ],
)
def test_days_on_offer(london, now, labels):
    offer = Durations(DEFAULT, 30).offer(london(now))
    assert [f"{c['label']}/{c['note']}" for c in offer["choices"]] == labels
    assert len(offer["dates"]) == (30 if now.endswith("23:50") else 31)


def test_days_run_to_local_midnight(london):
    d = Durations(DEFAULT, 30)
    assert d.minutes("until:2026-12-26", london("2026-12-26T22:25")) == 95
    assert d.minutes("until:2027-03-28", london("2027-03-28T00:00")) == 23 * 60  # clocks go forward
    assert d.minutes("until:2026-12-26", london("2026-12-27T00:00")) == 0
    now = london("2026-12-26T22:25")
    assert d.describe("until:2026-12-26", now) == "until the end of today"
    assert d.describe("until:2026-12-27", now) == "until the end of tomorrow"
    assert d.describe("until:2027-01-01", now) == "until the end of Fri 1 Jan"
    for bad in ("until:2026-12-25", "until:2027-03-01", "until:nonsense", "until:", "for:180", "date", "", "until:2026-12-26x"):
        assert not d.accepts(bad, now)


def test_asking_for_a_date(w, london):
    w.svc.durations = Durations(DEFAULT, 30)
    w.clock.now = london("2026-12-26T22:25")
    w.unifi.join(A)
    text = w.see(A)
    assert "Choose date" in text and '<option value="2027-01-05">Tue 5 Jan</option>' in text
    w.ask(A, choice="date", date="2027-01-05")
    assert w.ha.sent[0][1]["message"] == "Alice would like WiFi until the end of Tue 5 Jan on an iPhone. First visit."
    w.clock.now += 600
    w.svc.answer(w.token(), "full")
    assert w.unifi.actions[0][1]["timeLimitMinutes"] == 10 * 1440 + 85  # counted from the approval
    assert "until the end of Tue 5 Jan" in w.see(A)


def test_approving_after_midnight_does_not_give_extra_time(w, london):
    w.svc.durations = Durations(DEFAULT, 30)
    w.clock.now = london("2026-12-26T23:40")
    w.unifi.join(A)
    w.ask(A, choice="until:2026-12-26")
    w.clock.now += 1260
    w.svc.answer(w.token(), "full")
    assert not w.unifi.actions and "already passed" in w.ha.sent[-1][1]["message"]
    # A page left open since yesterday is refused, not reinterpreted.
    assert "choose how long" in w.ask(A, choice="until:2026-12-26")


def test_largest_offer_fits_in_one_message():
    offer = Durations([*DEFAULT, "tuesday", "wednesday", "thursday", "saturday", "sunday", "3 hours"], 60).offer(time.time())
    assert len(json.dumps(offer)) < 7000


def test_page_when_nothing_answers(w, monkeypatch):
    def fail(*args):
        raise Unavailable

    monkeypatch.setattr(w.desk, "guest_view", fail)
    assert "responding" in w.see(A)


def titles(w, i=0):
    return [a["title"] for a in w.ha.sent[i][1]["data"]["actions"]]


def restricted(w):
    """The devices UniFi would restrict, checking every rule agrees."""
    lists = [f["client_macs"] for f in w.unifi.filters.values()]
    lists += [p["source"]["trafficFilter"]["macAddressFilter"]["macAddresses"] for p in w.unifi.policies.values()]
    assert len(lists) in (0, 5) and all(x == lists[0] for x in lists)
    return lists[0] if lists else []


def test_child_asks_and_is_restricted_before_getting_on(w):
    w.unifi.join(A)
    assert "This is a child&#x27;s device" in w.see(A) or "This is a child's device" in w.see(A)
    w.ask(A, child="1")
    assert w.ha.sent[0][1]["message"].endswith("First visit. They said it's a child's device.")
    assert titles(w) == ["Approve with child restrictions", "Approve without restrictions", "Deny"]
    w.svc.answer(w.token(), "child")
    assert restricted(w) == [A] and len(w.unifi.actions) == 1
    f = next(iter(w.unifi.filters.values()))
    assert f["categories"] == ["FAMILY"] and "YOUTUBE" in f["safe_search"] and "mask.icloud.com" in f["block_list"]
    assert json.loads(w.entities.last)["guests"][0]["child_restrictions"] is True


def test_we_can_restrict_a_device_they_did_not_mention(w):
    w.unifi.join(A)
    w.ask(A)
    assert titles(w) == ["Approve", "Approve as child's device", "Deny"]
    w.svc.answer(w.token(), "child")
    assert restricted(w) == [A]


def test_grown_ups_never_touch_the_filters(w):
    w.unifi.join(A)
    w.ask(A)
    w.svc.answer(w.token(), "full")
    assert w.unifi.writes == []


def test_no_restrictions_means_no_access(w):
    w.unifi.no_filters = True
    w.unifi.join(A)
    w.ask(A, child="1")
    w.svc.answer(w.token(), "child")
    assert not w.unifi.actions and not w.svc.store.children
    assert "Couldn't let Alice on" in w.ha.sent[-1][1]["message"]


def test_child_restrictions_are_remembered_and_removable(w):
    cid = w.unifi.join(A)
    w.unifi.join(B)
    for mac, name in ((A, "Sam"), (B, "Jo")):
        w.ask(mac, name, child="1")
        w.svc.answer(w.token(), "child")
    assert restricted(w) == [A, B]
    w.unifi.clients[cid]["access"] = {"type": "GUEST", "authorized": False}
    w.clock.now += 86400
    assert 'name="child" value="1" checked' in w.see(A)
    w.ask(A, name=None)  # unticked this time
    assert "had child restrictions last time" in w.ha.sent[-1][1]["message"]
    w.svc.answer(w.token(), "full")
    assert restricted(w) == [B]
    requests.post(w.home + "/", data={"do": "restrict", "macs": A})
    assert restricted(w) == [A, B]
    for gid in list(w.svc.store.guests):
        requests.post(w.home + "/", data={"do": "forget", "guest": gid})
    assert restricted(w) == [] and not w.unifi.policies and not w.svc.store.children


def test_changes_made_in_unifi_are_put_back(w):
    w.unifi.join(A)
    w.ask(A, child="1")
    w.svc.answer(w.token(), "child")
    done = len(w.unifi.writes)
    w.svc.check_restrictions()
    assert len(w.unifi.writes) == done  # nothing to do
    w.unifi.filters.clear()
    next(iter(w.unifi.policies.values()))["enabled"] = False
    w.svc.check_restrictions()
    assert restricted(w) == [A] and all(p["enabled"] for p in w.unifi.policies.values())


def test_wording(w):
    w.unifi.join(A)
    seen = w.see(A) + w.ask(A)
    w.svc.answer(w.token(), "deny")
    seen += w.see(A)
    assert "logged and may be monitored for security" in seen
    assert "host" not in seen.lower()


def test_we_are_told_once_if_restrictions_stop_working(w):
    w.unifi.no_filters = True
    w.svc.check_and_warn()
    assert w.svc.failed_checks == 0  # no children's devices, so nothing to check
    w.unifi.no_filters = False
    w.unifi.join(A)
    w.ask(A, child="1")
    w.svc.answer(w.token(), "child")
    before = len(w.ha.sent)
    w.unifi.no_filters = True
    for _ in range(9):
        w.svc.check_and_warn()
    assert len(w.ha.sent) == before
    for _ in range(5):
        w.svc.check_and_warn()
    assert len(w.ha.sent) == before + 2  # one per phone
    assert "may not be working" in w.ha.sent[-1][1]["message"]
    w.unifi.no_filters = False
    w.svc.check_and_warn()
    w.svc.check_and_warn()
    assert len(w.ha.sent) == before + 4 and "working again" in w.ha.sent[-1][1]["message"]
