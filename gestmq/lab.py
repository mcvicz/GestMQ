"""Lab server: checks the student groups' gesture claims and keeps the score.

Each group's program (lab/kit) watches the hand stream and, when it sees its
gesture, publishes a claim on ``gestmq/<group>/claim`` (QoS 1, with MQTT 5
Response Topic and Correlation Data) naming the frame it saw the gesture in.
The server looks that frame up in its own copy of the stream, checks the claim
with the reference rules (gestmq/reference.py) and answers on the response
topic (default ``gestmq/<group>/result``):

    {"id", "group", "task", "ok", "reason", "points", "total", "latency_ms", "show"}

``latency_ms`` is camera frame -> group's program -> server, all measured on
the Pi's monotonic clock. A correct claim blinks the group's LED and updates
the retained scoreboard ``gestmq/lab/scores``. The retained ``gestmq/lab/info``
tells the dashboard and the groups the server's addresses and every group's
tasks. A claim delivered twice (QoS 1) gets the same answer again and scores once.

Tasks: ``hello`` (connected, 1st point), ``builtin`` (a MediaPipe gesture,
e.g. Thumb_Up) and ``fingers`` (the group's number of extended fingers,
computed by the group's own code from the 21 landmarks).

The dashboard can reset the score and replay recorded samples into the hand
stream (``gestmq/lab/control``), which is also the plan B without a camera.

The scoreboard is written to GESTMQ_LAB_STATE (on the Pi
/var/lib/gestmq-lab/scores.json) within a second of a change and read back at
start, so a restart of the service or of the Pi in the middle of a class does
not take the groups' points away. Only the reset button clears it.

    python -m gestmq.lab
"""

from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import protocol, reference
from .config import BrokerSettings, env
from .hand import FINGER_NAMES_PL, Hand
from .mqttio import Outgoing, Service, publish_properties, setup_logging, stop_event

log = logging.getLogger("gestmq.lab")

TASKS = ("hello", "builtin", "fingers")
DEFAULT_POINTS = {"hello": 1, "builtin": 1, "fingers": 2}
# with two LEDs per group (GESTMQ_LED_PER_GROUP=2): task 2 blinks the first, task 3 the second;
# hello (no part) blinks both. With one LED per group the LED client maps every part onto it.
LED_PART = {"builtin": 0, "fingers": 1}
FRAME_BUFFER = 900  # about 60 s of the hand stream at 15 frames/s
INFO_REFRESH_S = 30  # addresses can change (DHCP), the info is re-checked this often
SAVE_CHECK_S = 1  # changed scores reach the disk within this time
REPLAY_HZ = 15  # like the camera stream; GESTMQ_REPLAY_HZ overrides it (tests)


def fingers_pl(n: int | None) -> str:
    """1 palec, 2 palce, 5 palców."""
    if n is None:
        return "? palców"
    if n == 1:
        return "1 palec"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return f"{n} palce"
    return f"{n} palców"


@dataclass(frozen=True)
class Group:
    id: str
    name: str
    color: str
    builtin: str  # task 2: MediaPipe gesture name
    fingers: int  # task 3: number of extended fingers
    led: int  # index of the group's LED

    def public(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "color": self.color,
                "builtin": self.builtin, "fingers": self.fingers, "led": self.led}


@dataclass(frozen=True)
class LabConfig:
    groups: dict[str, Group]
    cooldown_s: float = 2.0
    points: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_POINTS))

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LabConfig:
        groups = {}
        for i, g in enumerate(data["groups"]):
            groups[g["id"]] = Group(g["id"], g.get("name", g["id"]), g.get("color", "#888888"),
                                    g["builtin"], int(g["fingers"]), i)
        return cls(groups, float(data.get("cooldown_s", 2.0)),
                   {**DEFAULT_POINTS, **data.get("points", {})})

    @classmethod
    def load(cls, path: Path) -> LabConfig:
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))


def config_path() -> Path:
    for candidate in (env("LAB_CONFIG", ""), "/etc/gestmq/lab.json", "deploy/lab.json"):
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    raise SystemExit("lab config not found (GESTMQ_LAB_CONFIG, /etc/gestmq/lab.json, deploy/lab.json)")


@dataclass(frozen=True)
class Frame:
    """What the server saw in one frame of the hand stream."""

    mono_ns: int
    gesture: str | None  # None: no hand in the frame
    fingers: tuple[str, ...]


@dataclass
class Score:
    points: int = 0
    ok: int = 0
    wrong: int = 0
    done: dict[str, bool] = field(default_factory=lambda: {t: False for t in TASKS})

    def public(self) -> dict[str, Any]:
        return {"points": self.points, "ok": self.ok, "wrong": self.wrong, "done": dict(self.done)}

    @classmethod
    def from_public(cls, data: dict[str, Any]) -> Score:
        done = data.get("done", {})
        return cls(int(data["points"]), int(data["ok"]), int(data["wrong"]),
                   {t: bool(done.get(t, False)) for t in TASKS})


class Lab:
    """Lab protocol logic without network I/O: handlers return what to publish."""

    def __init__(self, config: LabConfig, run: str) -> None:
        self.config = config
        self.run = run
        self.frames = protocol.Recent(FRAME_BUFFER)
        self.answers = protocol.Recent()  # claim key -> verdict, to answer duplicates alike
        self.scores = {gid: Score() for gid in config.groups}
        self.last_point: dict[tuple[str, str], int] = {}
        self._led_cmds = 0

    # --- hand stream ---------------------------------------------------------

    def on_hand(self, msg: dict[str, Any]) -> None:
        mono_ns = msg.get("mono_ns")
        if not isinstance(mono_ns, int):
            return
        hand = Hand.from_message(msg)
        if hand is None:
            frame = Frame(mono_ns, None, ())
        else:
            frame = Frame(mono_ns, hand.gesture, tuple(reference.fingers_up(hand)))
        self.frames.put((msg.get("run"), msg.get("frame")), frame)

    # --- claims --------------------------------------------------------------

    def on_claim(
        self,
        group_id: str,
        msg: dict[str, Any],
        response_topic: str | None,
        correlation: bytes | None,
        now_ns: int,
    ) -> list[Outgoing]:
        key = (group_id, msg.get("run"), msg.get("seq"))
        verdict = self.answers.get(key)
        if verdict is not None:
            log.info("duplicate claim %s, answering again", key)
            return [self._answer(group_id, verdict, response_topic, correlation)]

        verdict = self.judge(group_id, msg, now_ns)
        self.answers.put(key, verdict)
        log.info("%s %s: ok=%s points=%s (%s)", group_id, verdict["task"], verdict["ok"],
                 verdict["points"], verdict["reason"])
        out = [self._answer(group_id, verdict, response_topic, correlation)]
        if group_id in self.config.groups:
            out.append(self.scores_message())
            if verdict["ok"] and verdict["points"]:
                out.append(self._led_blink(self.config.groups[group_id], LED_PART.get(verdict["task"])))
        return out

    def judge(self, group_id: str, msg: dict[str, Any], now_ns: int) -> dict[str, Any]:
        task = msg.get("task")
        verdict: dict[str, Any] = {
            "id": msg.get("id"), "group": group_id, "task": task, "ok": False, "reason": "",
            "points": 0, "total": None, "latency_ms": None, "show": msg.get("show"),
        }
        group = self.config.groups.get(group_id)
        if group is None:
            verdict["reason"] = f"nieznana grupa {group_id!r}, są: {', '.join(self.config.groups)}"
            return verdict
        score = self.scores[group.id]
        verdict["total"] = score.points

        if task == "hello":
            verdict["ok"] = True
            reason = f"witajcie! zadanie 2: {group.builtin}, zadanie 3: {fingers_pl(group.fingers)}"
        elif task in ("builtin", "fingers"):
            frame = self.frames.get((msg.get("frame_run"), msg.get("frame")))
            if frame is None:
                # not the group's fault (stale or lost frame), so not counted as wrong
                verdict["reason"] = "serwer nie zna tej klatki (za stara albo zgubiona), spróbujcie jeszcze raz"
                return verdict
            verdict["latency_ms"] = round((now_ns - frame.mono_ns) / 1e6, 1)
            reason = self._check(group, task, msg, frame)
            verdict["ok"] = reason is None
            if reason is not None:
                score.wrong += 1
                verdict["reason"] = reason
                return verdict
            reason = "OK"
        else:
            verdict["reason"] = f"nieznane zadanie {task!r}, są: {', '.join(TASKS)}"
            return verdict

        score.ok += 1
        if task == "hello" and score.done["hello"]:
            reason += " (punkt za powitanie już był)"
        else:
            last = self.last_point.get((group.id, task))
            wait_ns = int(self.config.cooldown_s * 1e9)
            if last is not None and now_ns - last < wait_ns:
                reason += f" (kolejny punkt za {(wait_ns - (now_ns - last)) / 1e9:.1f} s)"
            else:
                verdict["points"] = self.config.points.get(task, 1)
                score.points += verdict["points"]
                self.last_point[(group.id, task)] = now_ns
        score.done[task] = True
        verdict["reason"] = reason
        verdict["total"] = score.points
        return verdict

    @staticmethod
    def _check(group: Group, task: str, msg: dict[str, Any], frame: Frame) -> str | None:
        """None when the claim is right, otherwise the reason (for the students)."""
        if frame.gesture is None:
            return "w tej klatce kamera nie widziała dłoni"
        if task == "builtin":
            claimed = msg.get("gesture")
            if claimed != group.builtin:
                return f"to nie wasz gest: zgłosiliście {claimed}, wasz to {group.builtin}"
            if frame.gesture != group.builtin:
                return f"kamera widziała {frame.gesture}, nie {group.builtin}"
            return None
        claimed = msg.get("count")
        if claimed != group.fingers:
            return f"zgłosiliście {fingers_pl(claimed)}, a wasze zadanie to {fingers_pl(group.fingers)}"
        if len(frame.fingers) != group.fingers:
            seen = ", ".join(FINGER_NAMES_PL[f] for f in frame.fingers) or "żadnego"
            return f"serwer policzył {fingers_pl(len(frame.fingers))} ({seen})"
        return None

    def _answer(self, group_id: str, verdict: dict[str, Any], response_topic: str | None,
                correlation: bytes | None) -> Outgoing:
        properties = publish_properties(CorrelationData=correlation) if correlation else None
        return Outgoing(response_topic or protocol.result_topic(group_id),
                        protocol.encode("lab", **verdict), protocol.QOS_EVENT, properties=properties)

    def _led_blink(self, group: Group, part: int | None = None) -> Outgoing:
        self._led_cmds += 1
        cmd_id = f"lab-{self.run}-{self._led_cmds}"
        fields = {} if part is None else {"part": part}
        payload = protocol.encode("lab", id=cmd_id, action="blink", led=group.led, times=3, **fields)
        properties = publish_properties(
            MessageExpiryInterval=protocol.COMMAND_EXPIRY_S,
            ResponseTopic=protocol.ack_topic("lab"),
            CorrelationData=cmd_id.encode(),
        )
        return Outgoing(protocol.cmd_topic("led"), payload, protocol.QOS_EVENT, properties=properties)

    # --- retained state ------------------------------------------------------

    def public_scores(self) -> dict[str, Any]:
        return {gid: s.public() for gid, s in self.scores.items()}

    def restore(self, saved: dict[str, Any]) -> None:
        """Takes over saved scores; groups that are not in the config are ignored."""
        self.scores.update({gid: Score.from_public(s) for gid, s in saved.items() if gid in self.scores})

    def scores_message(self) -> Outgoing:
        return Outgoing(protocol.LAB_SCORES, protocol.encode("lab", scores=self.public_scores()),
                        protocol.QOS_STATUS, retain=True)

    def info_message(self, addresses: list[str], http_port: int, samples: list[str],
                     leds_per_group: int = 1) -> Outgoing:
        payload = protocol.encode(
            "lab",
            addresses=addresses,
            mqtt_port=1883,
            http_port=http_port,
            kit="/kit/",
            groups=[g.public() for g in self.config.groups.values()],
            points=self.config.points,
            cooldown_s=self.config.cooldown_s,
            samples=samples,
            leds_per_group=leds_per_group,  # the dashboard draws the same LEDs as the board
        )
        return Outgoing(protocol.LAB_INFO, payload, protocol.QOS_STATUS, retain=True)

    def reset(self) -> list[Outgoing]:
        self.scores = {gid: Score() for gid in self.config.groups}
        self.last_point.clear()
        log.info("scores reset")
        return [self.scores_message()]


def load_scores(path: Path) -> dict[str, Any]:
    """Scores saved by save_scores; {} when there are none or the file is damaged."""
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))["scores"]
        return {gid: Score.from_public(s).public() for gid, s in saved.items()}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        log.warning("saved scores %s not usable (%r), starting from zero", path, exc)
        return {}


def save_scores(path: Path, scores: dict[str, Any]) -> None:
    """Replaces the file in one step: a power cut leaves the old or the new version, never half of one."""
    part = path.with_suffix(".part")
    with part.open("w", encoding="utf-8") as f:
        json.dump({"scores": scores}, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(part, path)


def local_addresses() -> list[str]:
    """IPv4 addresses of this host, the ones the groups should connect to."""
    try:
        out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=2).stdout
        addresses = [a for a in out.split() if ":" not in a]
    except (OSError, subprocess.SubprocessError):
        addresses = []
    if not addresses:  # not Linux: ask the routing table, no packet is sent
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            try:
                s.connect(("10.255.255.255", 1))
                addresses = [s.getsockname()[0]]
            except OSError:
                addresses = ["127.0.0.1"]
    return addresses


def sample_names(samples_dir: Path) -> list[str]:
    return sorted(p.stem for p in samples_dir.glob("*.jsonl"))


def load_sample(samples_dir: Path, name: str) -> list[dict[str, Any]]:
    path = samples_dir / f"{Path(name).name}.jsonl"  # no directory tricks from the control topic
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> int:
    setup_logging()
    stop = stop_event()
    config = config_path()
    lab = Lab(LabConfig.load(config), protocol.new_run_id())
    log.info("lab config %s: groups %s", config, ", ".join(lab.config.groups))
    state_file = Path(env("LAB_STATE", "")) if env("LAB_STATE", "") else None  # empty: memory only
    if state_file is not None:
        lab.restore(load_scores(state_file))
        log.info("scores from %s: %s", state_file,
                 ", ".join(f"{gid} {s.points}" for gid, s in lab.scores.items()))
    saved = lab.public_scores()
    samples_dir = Path(env("SAMPLES", "lab/kit/probki"))
    http_port = int(env("HTTP_PORT", "8080"))
    replay_hz = float(env("REPLAY_HZ", str(REPLAY_HZ)))
    lock = threading.Lock()  # paho callbacks run on its network thread
    state: dict[str, Any] = {"addresses": None, "replaying": False}

    def publish_info(force: bool = False) -> None:
        addresses = local_addresses()
        if force or addresses != state["addresses"]:
            state["addresses"] = addresses
            log.info("server addresses: %s", ", ".join(addresses))
            service.send([lab.info_message(addresses, http_port, sample_names(samples_dir),
                                           max(1, int(env("LED_PER_GROUP", "1"))))])

    def on_connected() -> None:
        with lock:
            publish_info(force=True)
            service.send([lab.scores_message()])

    def on_hand(client, userdata, message) -> None:
        msg = protocol.decode(message.payload)
        if msg:
            with lock:
                lab.on_hand(msg)

    def on_claim(client, userdata, message) -> None:
        msg = protocol.decode(message.payload)
        if msg is None:
            return
        group_id = message.topic.split("/")[1]
        response_topic = getattr(message.properties, "ResponseTopic", None)
        correlation = getattr(message.properties, "CorrelationData", None)
        with lock:
            out = lab.on_claim(group_id, msg, response_topic, correlation, time.monotonic_ns())
        service.send(out)

    def replay(name: str) -> None:
        """Plays a recorded sample into the hand stream, as if the camera saw it."""
        try:
            frames = load_sample(samples_dir, name)
        except (OSError, ValueError) as exc:
            log.warning("replay %s: %s", name, exc)
            return
        run = "replay-" + protocol.new_run_id()
        log.info("replaying %s (%d frames) as %s", name, len(frames), run)
        try:
            for n, sample in enumerate(frames, start=1):
                if stop.is_set():
                    break
                fields = {k: sample.get(k) for k in ("w", "h", "hand", "gesture", "score", "lm")}
                payload = protocol.encode("replay", run=run, frame=n, mono_ns=time.monotonic_ns(), **fields)
                service.publish(protocol.HAND, payload, protocol.QOS_STREAM)
                time.sleep(1 / replay_hz)
            payload = protocol.encode("replay", run=run, frame=len(frames) + 1,
                                      mono_ns=time.monotonic_ns(), lm=None)
            service.publish(protocol.HAND, payload, protocol.QOS_STREAM)
        finally:
            state["replaying"] = False

    def on_control(client, userdata, message) -> None:
        msg = protocol.decode(message.payload)
        if msg is None:
            return
        action = msg.get("action")
        if action == "reset":
            with lock:
                out = lab.reset()
            service.send(out)
        elif action == "replay":
            with lock:
                if state["replaying"]:
                    log.info("a replay is already running")
                    return
                state["replaying"] = True
            threading.Thread(target=replay, args=(str(msg.get("sample", "")),), daemon=True).start()
        else:
            log.warning("unknown control action %r", action)

    service = Service("lab", BrokerSettings.from_env(), on_connected=on_connected)
    service.subscribe(protocol.HAND, protocol.QOS_STREAM, on_hand)
    service.subscribe(protocol.ALL_CLAIMS, protocol.QOS_EVENT, on_claim)
    service.subscribe(protocol.LAB_CONTROL, protocol.QOS_EVENT, on_control)
    service.start()
    next_info = time.monotonic() + INFO_REFRESH_S
    stopping = False
    while not stopping:
        stopping = stop.wait(SAVE_CHECK_S)
        # written here and not in on_claim: a slow SD card must not delay the answers
        with lock:
            scores = lab.public_scores()
        if state_file is not None and scores != saved:
            saved = scores  # after a failed write the next change tries again
            try:
                save_scores(state_file, scores)
            except OSError as exc:
                log.warning("scores not saved to %s: %s", state_file, exc)
        if time.monotonic() >= next_info and not stopping:
            next_info = time.monotonic() + INFO_REFRESH_S
            if service.connected.is_set():
                with lock:
                    publish_info()
    service.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
