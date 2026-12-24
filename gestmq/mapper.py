"""Gesture-to-command mapping, ack tracking and latency measurement.

Subscribes to ``gestmq/detector/gesture`` and publishes ``gestmq/<device>/cmd``
with QoS 1 plus MQTT 5 properties: Message Expiry (a stale command is dropped
by the broker), Response Topic and Correlation Data (where and how to answer).
Acks come back on ``gestmq/<device>/ack``; for each one the mapper publishes
the command round trip and the frame-to-ack time on ``gestmq/mapper/telemetry``.

Modes: ``slides`` (lecture), ``media`` (demo) and ``lab``, in which the mapper
stays quiet because the student groups' programs react to the hand stream.
The mode switch gesture cycles slides and media; the dashboard sets any mode
through ``gestmq/mapper/control``.

    python -m gestmq.mapper
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Any

from . import protocol
from .config import BrokerSettings
from .mqttio import Outgoing, Service, publish_properties, setup_logging, stop_event

log = logging.getLogger("gestmq.mapper")

# mode -> gesture -> (device, action)
MODES: dict[str, dict[str, tuple[str, str]]] = {
    "slides": {
        "Swipe_Left": ("laptop", "next_slide"),
        "Swipe_Right": ("laptop", "prev_slide"),
        "Thumb_Up": ("laptop", "next_slide"),  # the thumbs stay as a spare for a slow camera
        "Thumb_Down": ("laptop", "prev_slide"),
        "Open_Palm": ("led", "toggle"),
        "Closed_Fist": ("led", "off"),
    },
    "media": {
        "Open_Palm": ("laptop", "play_pause"),
        "Swipe_Left": ("laptop", "volume_up"),  # left is "more", like the next slide
        "Swipe_Right": ("laptop", "volume_down"),
        "Thumb_Up": ("laptop", "volume_up"),
        "Thumb_Down": ("laptop", "volume_down"),
        "Closed_Fist": ("led", "off"),
    },
    "lab": {},
}
MODE_SWITCH = "ILoveYou"  # cycles through the modes, except the quiet ones
QUIET_MODES = {"lab"}  # entered only from the dashboard; the switch gesture is ignored there


@dataclass(frozen=True)
class Pending:
    device: str
    action: str
    sent_ns: int
    frame_ns: int | None


class Mapper:
    """Protocol logic without network I/O: each handler returns what to publish."""

    def __init__(self, run: str, modes: dict[str, dict[str, tuple[str, str]]] = MODES) -> None:
        self.run = run
        self.modes = modes
        self.cycle = [m for m in modes if m not in QUIET_MODES]
        self.mode = next(iter(modes))
        self.pending: dict[str, Pending] = {}
        self._seen = protocol.Recent()
        self._count = 0

    def mode_message(self) -> Outgoing:
        payload = protocol.encode("mapper", mode=self.mode, gestures=sorted(self.modes[self.mode]))
        return Outgoing(protocol.MAPPER_MODE, payload, protocol.QOS_STATUS, retain=True)

    def set_mode(self, mode: str) -> list[Outgoing]:
        if mode not in self.modes:
            log.warning("unknown mode %r ignored", mode)
            return []
        self.mode = mode
        log.info("mode -> %s (set from control topic)", mode)
        return [self.mode_message()]

    def on_gesture(self, msg: dict[str, Any], now_ns: int) -> list[Outgoing]:
        key = (msg.get("src"), msg.get("run"), msg.get("seq"))
        if key in self._seen:
            log.info("duplicate gesture %s dropped", key)
            return []
        self._seen.put(key)

        gesture = msg.get("gesture")
        if gesture == MODE_SWITCH:
            if self.mode not in self.cycle:
                return []
            self.mode = self.cycle[(self.cycle.index(self.mode) + 1) % len(self.cycle)]
            log.info("mode -> %s", self.mode)
            return [self.mode_message()]

        target = self.modes[self.mode].get(gesture)
        if target is None:
            return []
        device, action = target
        self._count += 1
        cmd_id = f"{self.run}-{self._count}"
        self.pending[cmd_id] = Pending(device, action, now_ns, msg.get("mono_ns"))
        payload = protocol.encode(
            "mapper",
            id=cmd_id,
            action=action,
            gesture=gesture,
            cause=f"{msg.get('run')}-{msg.get('seq')}",
        )
        properties = publish_properties(
            MessageExpiryInterval=protocol.COMMAND_EXPIRY_S,
            ResponseTopic=protocol.ack_topic(device),
            CorrelationData=cmd_id.encode(),
        )
        log.info("%s -> %s %s (%s)", gesture, device, action, cmd_id)
        return [Outgoing(protocol.cmd_topic(device), payload, protocol.QOS_EVENT, properties=properties)]

    def on_ack(self, msg: dict[str, Any], correlation: bytes | None, now_ns: int) -> list[Outgoing]:
        cmd_id = msg.get("id") or (correlation.decode() if correlation else None)
        pending = self.pending.pop(cmd_id, None)
        if pending is None:
            log.info("ack for unknown or already acknowledged command %s", cmd_id)
            return []
        cmd_rtt_ms = round((now_ns - pending.sent_ns) / 1e6, 1)
        frame_to_ack_ms = (
            round((now_ns - pending.frame_ns) / 1e6, 1) if pending.frame_ns else None
        )
        log.info(
            "ack %s from %s ok=%s: command round trip %.1f ms, frame to ack %s ms",
            cmd_id, pending.device, msg.get("ok"), cmd_rtt_ms, frame_to_ack_ms,
        )
        payload = protocol.encode(
            "mapper",
            id=cmd_id,
            device=pending.device,
            action=pending.action,
            ok=msg.get("ok"),
            cmd_rtt_ms=cmd_rtt_ms,
            frame_to_ack_ms=frame_to_ack_ms,
        )
        return [Outgoing(protocol.MAPPER_TELEMETRY, payload, protocol.QOS_TELEMETRY)]

    def expire(self, now_ns: int) -> list[str]:
        """Forget commands without an ack after ACK_TIMEOUT_S; returns their ids."""
        limit = protocol.ACK_TIMEOUT_S * 1_000_000_000
        stale = [cid for cid, p in self.pending.items() if now_ns - p.sent_ns > limit]
        for cid in stale:
            p = self.pending.pop(cid)
            log.warning("no ack for %s (%s %s)", cid, p.device, p.action)
        return stale


def main() -> int:
    setup_logging()
    stop = stop_event()
    mapper = Mapper(protocol.new_run_id())
    lock = threading.Lock()  # paho callbacks run on its network thread

    def send(outgoing: list[Outgoing]) -> None:
        service.send(outgoing)

    def on_connected() -> None:
        with lock:
            send([mapper.mode_message()])

    def on_control(client, userdata, message) -> None:
        msg = protocol.decode(message.payload)
        if msg and "mode" in msg:
            with lock:
                send(mapper.set_mode(str(msg["mode"])))

    def on_gesture(client, userdata, message) -> None:
        msg = protocol.decode(message.payload)
        if msg:
            with lock:
                send(mapper.on_gesture(msg, time.monotonic_ns()))

    def on_ack(client, userdata, message) -> None:
        msg = protocol.decode(message.payload)
        if msg:
            correlation = getattr(message.properties, "CorrelationData", None)
            with lock:
                send(mapper.on_ack(msg, correlation, time.monotonic_ns()))

    service = Service("mapper", BrokerSettings.from_env(), on_connected=on_connected)
    service.subscribe(protocol.GESTURE, protocol.QOS_EVENT, on_gesture)
    service.subscribe(protocol.ALL_ACKS, protocol.QOS_EVENT, on_ack)
    service.subscribe(protocol.MAPPER_CONTROL, protocol.QOS_EVENT, on_control)
    service.start()
    while not stop.wait(1.0):
        with lock:
            mapper.expire(time.monotonic_ns())
    service.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
