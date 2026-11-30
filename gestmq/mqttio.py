"""MQTT 5 connection shared by all GestMQ services.

Each service gets a stable client id (``gestmq-<name>``), a retained
``gestmq/<name>/status`` that reads ``online`` while it runs, a Last Will that
flips it to ``offline`` if the service dies, and automatic reconnects.
"""

from __future__ import annotations

import logging
import signal
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.properties import Properties

from . import protocol
from .config import BrokerSettings

log = logging.getLogger(__name__)

MessageCallback = Callable[[mqtt.Client, object, mqtt.MQTTMessage], None]


def setup_logging() -> None:
    # journald adds timestamps, so the format leaves them out
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


def stop_event() -> threading.Event:
    """Event set on SIGTERM (systemctl stop) or SIGINT (Ctrl-C)."""
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    return stop


def publish_properties(**values: object) -> Properties:
    """MQTT 5 PUBLISH properties, e.g. MessageExpiryInterval=5."""
    props = Properties(PacketTypes.PUBLISH)
    for name, value in values.items():
        setattr(props, name, value)
    return props


@dataclass(frozen=True)
class Outgoing:
    """A message to publish; protocol logic returns these, Service.send() publishes them."""

    topic: str
    payload: bytes
    qos: int
    retain: bool = False
    properties: Properties | None = None


class Service:
    """One MQTT connection named after a GestMQ client."""

    def __init__(
        self,
        name: str,
        broker: BrokerSettings,
        *,
        session_expiry_s: int = 0,
        on_connected: Callable[[], None] | None = None,
    ) -> None:
        self.name = name
        self.broker = broker
        self.session_expiry_s = session_expiry_s
        self.on_connected = on_connected
        self.connected = threading.Event()
        self._subscriptions: list[tuple[str, int]] = []

        self.client = mqtt.Client(
            CallbackAPIVersion.VERSION2,
            client_id=f"gestmq-{name}",
            protocol=mqtt.MQTTv5,
        )
        self.client.will_set(
            protocol.status_topic(name), b"offline", qos=protocol.QOS_STATUS, retain=True
        )
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect

    def subscribe(self, topic: str, qos: int, callback: MessageCallback) -> None:
        """Register before start(); subscriptions are renewed on every reconnect."""
        self._subscriptions.append((topic, qos))
        self.client.message_callback_add(topic, callback)

    def start(self) -> None:
        """Connect in the background; retries until the broker answers."""
        properties = None
        clean_start = True
        if self.session_expiry_s:
            # persistent session: the broker queues QoS 1 messages during short outages
            properties = Properties(PacketTypes.CONNECT)
            properties.SessionExpiryInterval = self.session_expiry_s
            clean_start = False
        self.client.connect_async(
            self.broker.host,
            self.broker.port,
            self.broker.keepalive,
            clean_start=clean_start,
            properties=properties,
        )
        self.client.loop_start()

    def publish(
        self,
        topic: str,
        payload: bytes,
        qos: int,
        retain: bool = False,
        properties: Properties | None = None,
    ) -> mqtt.MQTTMessageInfo:
        return self.client.publish(topic, payload, qos=qos, retain=retain, properties=properties)

    def send(self, outgoing: Iterable[Outgoing]) -> None:
        for out in outgoing:
            self.publish(out.topic, out.payload, out.qos, out.retain, out.properties)

    def stop(self) -> None:
        """Clean shutdown: mark offline (a clean disconnect does not fire the Will)."""
        info = self.publish(
            protocol.status_topic(self.name), b"offline", protocol.QOS_STATUS, retain=True
        )
        try:
            info.wait_for_publish(timeout=2)
        except (RuntimeError, ValueError):
            pass  # not connected; the broker already published the Will or never saw us
        self.client.disconnect()
        self.client.loop_stop()

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            log.error("broker %s:%s refused connection: %s", self.broker.host, self.broker.port, reason_code)
            return
        log.info(
            "connected to %s:%s as gestmq-%s (session present: %s)",
            self.broker.host,
            self.broker.port,
            self.name,
            flags.session_present,
        )
        client.publish(
            protocol.status_topic(self.name), b"online", qos=protocol.QOS_STATUS, retain=True
        )
        if self._subscriptions:
            client.subscribe(self._subscriptions)
        self.connected.set()
        if self.on_connected:
            self.on_connected()

    def _on_disconnect(self, client, userdata, flags, reason_code, properties) -> None:
        self.connected.clear()
        log.warning("disconnected from broker (%s), reconnecting", reason_code)
