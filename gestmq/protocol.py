"""GestMQ wire protocol, version 1.

Topics follow ``gestmq/<client>/<kind>``. Every payload is a UTF-8 JSON object
with at least:

    v     schema version (1)
    ts    sender wall clock, epoch milliseconds. Informational only: offline
          the Pi has no NTP, so latency is never computed from ``ts``.
    src   sender name

Events also carry ``run`` (random id chosen at process start) and ``seq``
(counter within that run), so ``(src, run, seq)`` names an event uniquely even
across restarts. Gesture events carry ``mono_ns``, the frame capture time on
the detector's monotonic clock; the mapper runs on the same host and uses it to
measure frame-to-ack latency. Commands carry ``id`` and every ack repeats it.

QoS 1 delivers at least once, so receivers drop duplicates by those keys
instead of paying for QoS 2's four-packet handshake.

The hand stream (``gestmq/detector/hand``, QoS 0, up to ~15 messages/s) carries
the 21 landmarks of every processed frame plus ``run`` and ``frame``; a lost
frame is replaced by the next one. Lab groups refer to a frame by
``(frame_run, frame)`` when they claim a gesture, and the lab server checks the
claim against its own copy of that frame.
"""

from __future__ import annotations

import json
import logging
import secrets
import time
from collections import OrderedDict
from typing import Any

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1
ROOT = "gestmq"

QOS_EVENT = 1  # gestures, commands, acks
QOS_STATUS = 1  # retained online/offline, also used for the Last Will
QOS_TELEMETRY = 0  # periodic samples; a lost one is replaced by the next
QOS_STREAM = 0  # hand landmarks: frequent, only the newest frame matters

COMMAND_EXPIRY_S = 5  # MQTT 5 Message Expiry: a stale "next slide" is useless
ACK_TIMEOUT_S = 10  # mapper forgets commands that were never acknowledged


def topic(client: str, kind: str) -> str:
    return f"{ROOT}/{client}/{kind}"


GESTURE = topic("detector", "gesture")
HAND = topic("detector", "hand")
DETECTOR_TELEMETRY = topic("detector", "telemetry")
# The small camera picture for the projector, JPEG bytes. Outside gestmq/ on purpose: the groups
# and everybody else on gestmq/# get JSON only. Sent only while a page keeps asking for it.
CAMERA_VIEW = "camera/view"
CAMERA_VIEWER = "camera/viewer"  # any message = "somebody is looking", good for VIEWER_TTL_S
VIEWER_TTL_S = 6
MAPPER_MODE = topic("mapper", "mode")
MAPPER_CONTROL = topic("mapper", "control")  # {"mode": "..."} from the dashboard
MAPPER_TELEMETRY = topic("mapper", "telemetry")
ALL_ACKS = topic("+", "ack")

LAB_INFO = topic("lab", "info")  # retained: server addresses, groups and their tasks
LAB_SCORES = topic("lab", "scores")  # retained: every group's tasks and best race
LAB_SAFE = topic("lab", "safe")  # retained: the round of task 4, or the race
LAB_CONTROL = topic("lab", "control")  # {"action": "reset" | "replay" | "safe" | "race", ...} from the dashboard
ALL_CLAIMS = topic("+", "claim")
ALL_PINS = topic("+", "pin")  # task 4: the groups' PINs


def status_topic(client: str) -> str:
    return topic(client, "status")


def cmd_topic(device: str) -> str:
    return topic(device, "cmd")


def ack_topic(device: str) -> str:
    return topic(device, "ack")


def claim_topic(group: str) -> str:
    return topic(group, "claim")


def result_topic(group: str) -> str:
    return topic(group, "result")


def new_run_id() -> str:
    return secrets.token_hex(3)


def encode(src: str, **fields: Any) -> bytes:
    message = {"v": SCHEMA_VERSION, "ts": time.time_ns() // 1_000_000, "src": src}
    message.update(fields)
    return json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode()


def decode(payload: bytes) -> dict[str, Any] | None:
    """Parsed message, or None (logged) when it is not a v1 GestMQ message."""
    try:
        message = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError):
        log.warning("dropping non-JSON payload: %r", payload[:80])
        return None
    if not isinstance(message, dict) or message.get("v") != SCHEMA_VERSION:
        log.warning("dropping message with unknown schema: %r", payload[:80])
        return None
    return message


class Recent:
    """Bounded memory of recently seen keys, oldest forgotten first."""

    def __init__(self, size: int = 512) -> None:
        self._size = size
        self._items: OrderedDict[Any, Any] = OrderedDict()

    def __contains__(self, key: Any) -> bool:
        return key in self._items

    def get(self, key: Any, default: Any = None) -> Any:
        return self._items.get(key, default)

    def put(self, key: Any, value: Any = True) -> None:
        self._items[key] = value
        self._items.move_to_end(key)
        while len(self._items) > self._size:
            self._items.popitem(last=False)
