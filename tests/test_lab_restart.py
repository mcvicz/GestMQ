"""The lab server keeps the scoreboard when it is killed, checked through a real Mosquitto."""

import json
import threading
import time

import paho.mqtt.client as mqtt
import pytest
from conftest import MOSQUITTO, spawn
from paho.mqtt.enums import CallbackAPIVersion

from gestmq import protocol

pytestmark = pytest.mark.skipif(MOSQUITTO is None, reason="mosquitto not installed")


def test_killed_lab_server_comes_back_with_the_scores(broker, tmp_path, monkeypatch):
    state = tmp_path / "scores.json"
    monkeypatch.setenv("GESTMQ_LAB_CONFIG", "deploy/lab.json")
    monkeypatch.setenv("GESTMQ_LAB_STATE", str(state))
    done, changed = {}, threading.Condition()

    def on_message(client, userdata, m):
        with changed:
            done.update({g: s["done"]["led"] for g, s in json.loads(m.payload)["scores"].items()})
            changed.notify_all()

    def wait_done(expected):
        with changed:
            return changed.wait_for(lambda: done.get("g2") is expected, 10)

    observer = mqtt.Client(CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv5)
    observer.on_message = on_message
    observer.connect("127.0.0.1", broker)
    observer.subscribe(protocol.LAB_SCORES, 1)
    observer.loop_start()
    lab = spawn("gestmq.lab", broker)
    try:
        assert wait_done(False)
        observer.publish(protocol.cmd_topic("led"),
                         protocol.encode("g2", run="r1", seq=1, id="g2-r1-1", action="blink", led=1), qos=1)
        assert wait_done(True)
        deadline = time.time() + 5  # the server saves within about a second
        while not state.exists() and time.time() < deadline:
            time.sleep(0.05)
        lab.kill()  # no clean shutdown, like a power cut
        lab.wait(5)
        with changed:
            done.clear()
        lab = spawn("gestmq.lab", broker)
        assert wait_done(True), done

        observer.publish(protocol.LAB_CONTROL, protocol.encode("test", action="reset"), qos=1)
        assert wait_done(False)
    finally:
        lab.terminate()
        lab.wait(5)
        observer.loop_stop()
    assert json.loads(state.read_text())["scores"]["g2"]["done"]["led"] is False  # the reset is saved too
