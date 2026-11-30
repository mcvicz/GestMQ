"""End to end through a real Mosquitto: fake gesture -> mapper -> laptop (dry run) -> ack.

Skipped when no mosquitto binary is installed.
"""

import json
import threading
import time

import paho.mqtt.client as mqtt
import pytest
from conftest import MOSQUITTO, spawn
from paho.mqtt.enums import CallbackAPIVersion

from gestmq import protocol

pytestmark = pytest.mark.skipif(MOSQUITTO is None, reason="mosquitto not installed")


def test_gesture_reaches_laptop_and_ack_returns(broker):
    port = broker
    received: dict[str, list] = {"telemetry": [], "status": {}}
    got_telemetry = threading.Event()

    def on_message(client, userdata, message):
        if message.topic == protocol.MAPPER_TELEMETRY:
            received["telemetry"].append(json.loads(message.payload))
            got_telemetry.set()
        elif message.topic.endswith("/status"):
            received["status"][message.topic] = message.payload.decode()

    observer = mqtt.Client(CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv5)
    observer.on_message = on_message
    observer.connect("127.0.0.1", port)
    observer.subscribe([(protocol.MAPPER_TELEMETRY, 0), ("gestmq/+/status", 1)])
    observer.loop_start()

    mapper = spawn("gestmq.mapper", port)
    laptop = spawn("gestmq.clients.laptop", port, "--host", "127.0.0.1", "--port", str(port), "--dry-run")
    try:
        deadline = time.time() + 10
        while time.time() < deadline and len(received["status"]) < 2:
            time.sleep(0.1)
        assert received["status"].get("gestmq/mapper/status") == "online"
        assert received["status"].get("gestmq/laptop/status") == "online"

        fake = spawn("gestmq.tools.fake_detector", port, "--host", "127.0.0.1",
                     "--port", str(port), "--gestures", "Thumb_Up", "--count", "1", "--interval", "0.1")
        assert fake.wait(15) == 0, fake.stdout.read()
        assert got_telemetry.wait(10), "no latency telemetry from the mapper"
        stats = received["telemetry"][0]
        assert stats["ok"] is True
        assert stats["action"] == "next_slide"
        assert stats["cmd_rtt_ms"] >= 0
        assert stats["frame_to_ack_ms"] >= stats["cmd_rtt_ms"]
    finally:
        for proc in (mapper, laptop):
            proc.terminate()
            proc.wait(5)
        observer.loop_stop()

    # a clean stop publishes "offline" (retained) instead of relying on the Last Will
    check = mqtt.Client(CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv5)
    statuses = {}
    check.on_message = lambda c, u, m: statuses.__setitem__(m.topic, m.payload.decode())
    check.connect("127.0.0.1", port)
    check.subscribe("gestmq/+/status", 1)
    check.loop_start()
    time.sleep(0.5)
    check.loop_stop()
    assert statuses.get("gestmq/mapper/status") == "offline"
    assert statuses.get("gestmq/laptop/status") == "offline"


def test_last_will_marks_killed_service_offline(broker):
    port = broker
    mapper = spawn("gestmq.mapper", port)
    statuses = {}
    observer = mqtt.Client(CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv5)
    observer.on_message = lambda c, u, m: statuses.__setitem__(m.topic, m.payload.decode())
    observer.connect("127.0.0.1", port)
    observer.subscribe("gestmq/mapper/status", 1)
    observer.loop_start()
    try:
        deadline = time.time() + 10
        while time.time() < deadline and statuses.get("gestmq/mapper/status") != "online":
            time.sleep(0.1)
        assert statuses.get("gestmq/mapper/status") == "online"
        mapper.kill()  # SIGKILL: no clean disconnect, the broker must send the Will
        mapper.wait(5)
        deadline = time.time() + 20  # keepalive 10 s -> Will within about 15 s
        while time.time() < deadline and statuses.get("gestmq/mapper/status") != "offline":
            time.sleep(0.2)
        assert statuses.get("gestmq/mapper/status") == "offline"
    finally:
        observer.loop_stop()
