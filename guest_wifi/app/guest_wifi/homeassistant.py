"""Home Assistant: approval notifications out, button taps back in, and entities.

Notifications use the notify actions of the Companion apps. Taps arrive as
`mobile_app_notification_action` events over the WebSocket API. Entities are
created through MQTT discovery, so they have unique IDs and survive restarts.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from typing import Callable

import paho.mqtt.client as mqtt
import requests
import websocket

log = logging.getLogger(__name__)

SUPERVISOR = os.environ.get("SUPERVISOR_URL", "http://supervisor")
PREFIX = "GUEST_WIFI_"


class HomeAssistant:
    def __init__(self, notify: list[str], token: str | None = None, base: str = SUPERVISOR):
        self.token = token if token is not None else os.environ.get("SUPERVISOR_TOKEN", "")
        self.base = base
        self.notify = [n.strip().removeprefix("notify.") for n in notify if n.strip()]
        self.headers = {"Authorization": f"Bearer {self.token}"}

    def _send(self, service: str, payload: dict) -> bool:
        try:
            resp = requests.post(
                f"{self.base}/core/api/services/notify/{service}", json=payload, headers=self.headers, timeout=20
            )
            resp.raise_for_status()
            return True
        except requests.RequestException as err:
            log.error("Couldn't notify notify.%s: %s", service, err)
            return False

    def _send_all(self, payload: dict) -> int:
        return sum(self._send(s, payload) for s in self.notify)

    def ask(self, request: dict, message: str) -> int:
        """Send the approval notification. Returns how many phones took it."""
        token = request["token"]
        approvals = [("FULL", "Approve"), ("CHILD", "Approve as child's device")]
        if request["child"]:
            approvals = [("CHILD", "Approve with child restrictions"), ("FULL", "Approve without restrictions")]
        return self._send_all(
            {
                "title": "Guest WiFi request",
                "message": message,
                "data": {
                    "tag": f"guest-wifi-{token}",
                    "group": "guest-wifi",
                    "push": {"interruption-level": "time-sensitive"},
                    "ttl": 0,
                    "priority": "high",
                    "actions": [
                        # A guest holding a locked phone can't approve themselves.
                        *({"action": f"{PREFIX}{word}_{token}", "title": title, "authenticationRequired": True}
                          for word, title in approvals),
                        {"action": f"{PREFIX}DENY_{token}", "title": "Deny", "destructive": True},
                    ],
                },
            }
        )

    def clear(self, token: str) -> None:
        """Take the notification off every phone once someone has answered."""
        self._send_all({"message": "clear_notification", "data": {"tag": f"guest-wifi-{token}"}})

    def tell(self, message: str) -> None:
        self._send_all({"title": "Guest WiFi", "message": message, "data": {"group": "guest-wifi"}})

    # -- taps -----------------------------------------------------------------

    def listen(self, on_answer: Callable[[str, str], None]) -> None:
        """Run for ever, calling on_answer(token, answer) for each tap."""
        delay = 5
        while True:
            try:
                for action in self._actions():
                    delay = 5
                    for word in ("FULL", "CHILD", "DENY"):
                        if action.startswith(f"{PREFIX}{word}_"):
                            on_answer(action[len(f"{PREFIX}{word}_") :], word.lower())
            except Exception as err:  # noqa: BLE001 - keep listening whatever happens
                log.warning("Lost Home Assistant's event stream (%s); retrying in %d s", err, delay)
            time.sleep(delay)
            delay = min(delay * 2, 60)

    def _actions(self):
        ws = websocket.create_connection(
            self.base.replace("http", "ws", 1) + "/core/websocket", timeout=45, header=self.headers
        )
        try:
            json.loads(ws.recv())  # auth_required
            ws.send(json.dumps({"type": "auth", "access_token": self.token}))
            if json.loads(ws.recv()).get("type") != "auth_ok":
                raise RuntimeError("Home Assistant refused the connection")
            ws.send(
                json.dumps({"id": 1, "type": "subscribe_events", "event_type": "mobile_app_notification_action"})
            )
            number, waiting = 1, False
            while True:
                try:
                    msg = json.loads(ws.recv())
                except websocket.WebSocketTimeoutException:
                    if waiting:
                        raise RuntimeError("no answer to a ping") from None
                    number += 1
                    ws.send(json.dumps({"id": number, "type": "ping"}))
                    waiting = True
                    continue
                waiting = False
                if msg.get("type") == "result" and msg.get("id") == 1:
                    if not msg.get("success"):
                        raise RuntimeError(f"couldn't subscribe: {msg.get('error')}")
                    log.info("Listening for approvals from Home Assistant")
                elif msg.get("type") == "event":
                    yield str(((msg.get("event") or {}).get("data") or {}).get("action") or "")
        finally:
            ws.close()


class Entities:
    """The Guest WiFi device in Home Assistant."""

    TOPIC = "guest_wifi"

    def __init__(self, client: mqtt.Client | None = None):
        self.client = client
        self.last: str | None = None
        self._lock = threading.Lock()

    @classmethod
    def from_supervisor(cls, ha: HomeAssistant) -> "Entities":
        try:
            resp = requests.get(f"{ha.base}/services/mqtt", headers=ha.headers, timeout=20)
            resp.raise_for_status()
            info = resp.json()["data"]
        except (requests.RequestException, KeyError, ValueError) as err:
            log.error("No MQTT broker found, so there will be no entities: %s", err)
            return cls()
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="guest_wifi")
        client.username_pw_set(info.get("username"), info.get("password"))
        if info.get("ssl"):
            client.tls_set()
        self = cls(client)
        client.will_set(f"{cls.TOPIC}/status", "offline", retain=True)
        client.on_connect = self._connected
        client.connect_async(info["host"], int(info["port"]))
        client.loop_start()
        return self

    def _connected(self, client, _userdata, _flags, reason, _properties) -> None:
        if reason.is_failure:
            log.error("MQTT broker refused the connection: %s", reason)
            return
        for topic, config in self.discovery().items():
            client.publish(topic, json.dumps(config), retain=True)
        client.publish(f"{self.TOPIC}/status", "online", retain=True)
        with self._lock:
            if self.last:
                client.publish(f"{self.TOPIC}/state", self.last, retain=True)
        log.info("Guest WiFi entities published to Home Assistant")

    def discovery(self) -> dict[str, dict]:
        def entity(kind: str, key: str, **extra) -> tuple[str, dict]:
            return f"homeassistant/{kind}/guest_wifi/{key}/config", {
                "unique_id": f"guest_wifi_{key}",
                "default_entity_id": f"{kind}.guest_wifi_{key}",
                "state_topic": f"{self.TOPIC}/state",
                "availability_topic": f"{self.TOPIC}/status",
                "device": {"identifiers": ["guest_wifi"], "name": "Guest WiFi", "manufacturer": "Guest WiFi app"},
                **extra,
            }

        return dict(
            [
                entity(
                    "sensor",
                    "guests",
                    name="Guests",
                    icon="mdi:account-group",
                    value_template="{{ value_json.count }}",
                    json_attributes_topic=f"{self.TOPIC}/state",
                    json_attributes_template="{{ {'names': value_json.names, 'guests': value_json.guests} | tojson }}",
                    state_class="measurement",
                ),
                entity(
                    "sensor",
                    "guest_names",
                    name="Guest names",
                    icon="mdi:card-account-details-outline",
                    value_template="{{ (value_json.names | join(', '))[:250] or 'None' }}",
                ),
                entity(
                    "binary_sensor",
                    "guests_connected",
                    name="Guests connected",
                    device_class="connectivity",
                    value_template="{{ 'ON' if value_json.count > 0 else 'OFF' }}",
                ),
                entity(
                    "sensor",
                    "pending_requests",
                    name="Pending requests",
                    icon="mdi:account-clock",
                    value_template="{{ value_json.pending }}",
                ),
            ]
        )

    def publish(self, guests: list[dict], pending: int) -> None:
        body = json.dumps(
            {"count": len(guests), "names": [g["name"] for g in guests], "guests": guests, "pending": pending},
            ensure_ascii=False,
        )
        with self._lock:
            if body == self.last:
                return
            self.last = body
            if self.client and self.client.is_connected():
                self.client.publish(f"{self.TOPIC}/state", body, retain=True)
