"""End to end through a real Mosquitto: fake gesture -> mapper -> laptop (dry run) -> ack.

Skipped when no mosquitto binary is installed.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import paho.mqtt.client as mqtt
import pytest
from paho.mqtt.enums import CallbackAPIVersion

from gestmq import protocol

MOSQUITTO = shutil.which("mosquitto") or next(
    (p for p in ("/opt/homebrew/opt/mosquitto/sbin/mosquitto", "/usr/sbin/mosquitto") if Path(p).exists()),
    None,
)
pytestmark = pytest.mark.skipif(MOSQUITTO is None, reason="mosquitto not installed")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def broker(tmp_path):
    port = free_port()
    conf = tmp_path / "mosquitto.conf"
    conf.write_text(f"listener {port} 127.0.0.1\nallow_anonymous true\n")
    proc = subprocess.Popen([MOSQUITTO, "-c", str(conf)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.time() + 5
    while time.time() < deadline:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                break
        time.sleep(0.05)
    yield port
    proc.terminate()
    proc.wait(5)


def spawn(module, port, *args):
    env = dict(os.environ, GESTMQ_BROKER_HOST="127.0.0.1", GESTMQ_BROKER_PORT=str(port))
    return subprocess.Popen([sys.executable, "-m", module, *args], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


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
