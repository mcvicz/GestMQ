"""Lab end to end through a real Mosquitto.

The lab server replays recorded hands into the stream; four groups run the
reference solution from the built kit, with the macOS/Linux system Python when
there is one (proving the kit needs nothing installed); the server judges their
claims, keeps the score and blinks the LEDs (mock LED client).
"""

import json
import os
import signal
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import paho.mqtt.client as mqtt
import pytest
from conftest import MOSQUITTO, spawn
from paho.mqtt.enums import CallbackAPIVersion

from gestmq import protocol
from gestmq.tools import build_kit

pytestmark = pytest.mark.skipif(MOSQUITTO is None, reason="mosquitto not installed")

ROOT = Path(__file__).resolve().parents[1]
GROUPS = ["g1", "g2", "g3", "g4"]


def kit_python() -> str:
    """System Python 3.9+ without our packages if available, else this interpreter."""
    for candidate in ("/usr/bin/python3",):
        if Path(candidate).exists():
            out = subprocess.run([candidate, "-c", "import sys; print(sys.version_info >= (3, 9))"],
                                 capture_output=True, text=True)
            if out.stdout.strip() == "True":
                return candidate
    return sys.executable


def wait_for(predicate, timeout, step=0.1):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(step)
    return predicate()


def test_four_groups_score_through_the_lab_server(broker, tmp_path):
    port = broker
    build_kit.main([str(tmp_path / "out")])
    with zipfile.ZipFile(tmp_path / "out" / "gestlab.zip") as z:
        z.extractall(tmp_path)
    kit = tmp_path / "gestlab"

    state = {"status": {}, "scores": None, "leds": set(), "results": [], "safe": {}}
    lock = threading.Lock()

    def on_message(client, userdata, m):
        with lock:
            if m.topic.endswith("/status"):
                state["status"][m.topic.split("/")[1]] = m.payload.decode()
            elif m.topic == protocol.LAB_SCORES:
                state["scores"] = json.loads(m.payload)["scores"]
            elif m.topic == "gestmq/led/cmd":
                state["leds"].add(json.loads(m.payload)["led"])
            elif m.topic == protocol.LAB_SAFE:
                state["safe"] = json.loads(m.payload)
            elif m.topic.endswith("/result"):
                state["results"].append(json.loads(m.payload))

    observer = mqtt.Client(CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv5)
    observer.on_message = on_message
    observer.connect("127.0.0.1", port)
    observer.subscribe([("gestmq/+/status", 1), (protocol.LAB_SCORES, 1), ("gestmq/led/cmd", 1),
                        (protocol.LAB_SAFE, 1),
                        ("gestmq/+/result", 1)])
    observer.loop_start()

    os.environ.update(GESTMQ_LAB_CONFIG=str(ROOT / "deploy" / "lab.json"),
                      GESTMQ_SAMPLES=str(ROOT / "lab" / "kit" / "probki"), GESTMQ_REPLAY_HZ="20")
    services = [spawn("gestmq.lab", port), spawn("gestmq.clients.led", port, "--host", "127.0.0.1",
                                                  "--port", str(port), "--mock")]
    python = kit_python()
    env = dict(os.environ, GESTMQ_KIT=str(kit), GESTMQ_PORT=str(port))
    groups = [subprocess.Popen([python, "-I", str(ROOT / "lab" / "rozwiazanie" / "main.py"), g, "127.0.0.1"],
                               env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
              for g in GROUPS]
    try:
        assert wait_for(lambda: all(state["status"].get(n) == "online" for n in GROUPS + ["lab", "led"]), 15), \
            state["status"]
        assert wait_for(lambda: state["scores"] and all(state["scores"][g]["done"]["led"] for g in GROUPS), 10)

        def control(**fields):
            observer.publish(protocol.LAB_CONTROL, protocol.encode("test", **fields), qos=1)

        for name in ["Open_Palm", "Closed_Fist", "Victory", "Pointing_Up", "3_palce", "4_palce", "5_palcow"]:
            control(action="replay", sample=name)
            time.sleep(1.2)  # 20 frames at 20/s, then the claims and answers
        # the safe: four digits, everybody reads the PIN from the same frames
        control(action="safe", on=True)
        control(action="replay", sample="PIN")
        assert wait_for(lambda: len(state["safe"].get("opened", [])) == 4, 15), state["safe"]

        def all_done():
            scores = state["scores"] or {}
            return all(all(scores.get(g, {}).get("done", {}).values()) for g in GROUPS)

        assert wait_for(all_done, 10), json.dumps(state["scores"], indent=1)
        with lock:
            assert all(state["scores"][g]["wrong"] == 0 for g in GROUPS), state["results"]
            # a finished task is not reported again: led, gesture, fingers, thumb and safe, once each
            assert [state["scores"][g]["ok"] for g in GROUPS] == [5] * 4, state["results"]
            assert state["leds"] == {0, 1, 2, 3}
            latencies = [r["latency_ms"] for r in state["results"] if r.get("latency_ms") is not None]
        assert latencies and max(latencies) < 1000

        # the final: only the program of the group at the camera sends the sequence
        control(action="race", group="g3")
        assert wait_for(lambda: state["safe"].get("phase") == "go", 5), state["safe"]
        control(action="replay", sample="PIN")
        assert wait_for(lambda: state["safe"].get("phase") == "done", 15), state["safe"]
        assert wait_for(lambda: state["scores"]["g3"]["best_ms"] == state["safe"]["ms"], 3)
        assert [state["scores"][g]["tries"] for g in GROUPS] == [0, 0, 1, 0]
        assert all(state["scores"][g]["wrong"] == 0 for g in GROUPS), state["results"][-4:]
        # a cleared board: the running programs report the tasks again
        control(action="reset")
        assert wait_for(lambda: not state["scores"]["g3"]["done"]["builtin"], 3)
        time.sleep(1)  # the last digit is read before its recording ends, and only one plays at a time
        control(action="replay", sample="Victory")
        assert wait_for(lambda: state["scores"]["g3"]["done"]["builtin"], 5), state["scores"]

        # Ctrl+C in a group's program: clean "offline", no waiting for the Last Will
        groups[0].send_signal(signal.SIGINT)
        groups[0].wait(5)
        assert wait_for(lambda: state["status"].get("g1") == "offline", 3)
    finally:
        for proc in groups + services:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(5)
        observer.loop_stop()
        for var in ("GESTMQ_LAB_CONFIG", "GESTMQ_SAMPLES", "GESTMQ_REPLAY_HZ"):
            os.environ.pop(var, None)
