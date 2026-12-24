"""Lab server: checks what the student groups send and keeps the score.

Each group's program (lab/kit) watches the hand stream and publishes:

    gestmq/<group>/claim   "in frame 1234 I see our gesture" (tasks 2, 3 and the thumb)
    gestmq/led/cmd         task 1: the group blinks its own LEDs; the LED client and this
                           server both get the message, which is what a broker is for
    gestmq/<group>/pin     task 4: the PIN read from the fingers shown to the camera

Claims name the frame, so the server looks it up in its own copy of the stream
and checks it with the reference rules (gestmq/reference.py). Every answer goes
to the response topic (default ``gestmq/<group>/result``):

    {"id", "group", "task", "ok", "reason", "points", "total", "latency_ms", "show"}

``latency_ms`` is camera frame -> group's program -> server, all measured on
the Pi's monotonic clock. A correct answer blinks the group's LEDs and updates
the retained scoreboard ``gestmq/lab/scores``. The retained ``gestmq/lab/info``
tells the dashboard and the groups the server's addresses and every group's
tasks. A message delivered twice (QoS 1) gets the same answer again and scores once.

Tasks: ``led``, ``builtin`` (a MediaPipe gesture, e.g. Thumb_Up), ``fingers``
(the group's number of straight fingers without the thumb), ``thumb`` (bonus)
and ``safe``. Each one pays once, so the score does not depend on whose gesture
was shown to the camera more often; only every further opened safe adds a point.
``hello`` (connected) pays nothing, the answer carries the group's tasks.

The safe (task 4): while it is on, rounds follow each other. In a round someone
shows four digits with 1-4 fingers, neighbours different; the server reads them
from the hand stream with the same DigitReader as the groups and accepts a PIN
equal to its own reading. ``gestmq/lab/safe`` (retained) announces the round.

The presenter's own program is the ``demo`` group of the config (g0): it is
answered like the others but has no tile, no points on the board and no LED of
its own, so its commands blink all of them.

The dashboard can reset the score, switch the safe and replay recorded samples
into the hand stream (``gestmq/lab/control``), the plan B without a camera.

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
import random
import socket
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import protocol, reference
from .config import BrokerSettings, env
from .hand import FINGER_NAMES_PL, DigitReader, Hand
from .mqttio import Outgoing, Service, publish_properties, setup_logging, stop_event

log = logging.getLogger("gestmq.lab")

TASKS = ("led", "builtin", "fingers", "thumb", "safe")
CLAIMS = ("hello", "builtin", "fingers", "thumb")  # what comes on the claim topic
DEFAULT_POINTS = {"led": 1, "builtin": 2, "fingers": 3, "thumb": 2, "safe": 4, "safe_again": 1}
# with two LEDs per group (GESTMQ_LED_PER_GROUP=2): task 2 blinks the first, task 3 the second,
# the others both. With one LED per group the LED client maps every part onto it.
LED_PART = {"builtin": 0, "fingers": 1}
LED_ACTIONS = ("on", "off", "toggle", "blink")
PIN_LENGTH = 4
SAFE_PAUSE_S = 6  # from the last digit of a PIN to the next round
SAFE_STALL_S = 20  # a PIN left half-shown for this long starts over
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
    fingers: int  # task 3: number of straight fingers, the thumb not counted
    led: int | None  # index of the group's LED channel; None (demo group): all of them

    def public(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "color": self.color,
                "builtin": self.builtin, "fingers": self.fingers, "led": self.led}

    @classmethod
    def from_dict(cls, g: dict[str, Any], led: int | None) -> Group:
        return cls(g["id"], g.get("name", g["id"]), g.get("color", "#888888"), g["builtin"], int(g["fingers"]), led)


@dataclass(frozen=True)
class LabConfig:
    groups: dict[str, Group]
    cooldown_s: float = 2.0  # a group's LEDs blink for the same task at most this often
    points: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_POINTS))
    demo: Group | None = None  # the presenter's program

    @property
    def everyone(self) -> dict[str, Group]:
        return {**self.groups, **({self.demo.id: self.demo} if self.demo else {})}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LabConfig:
        groups = {g["id"]: Group.from_dict(g, i) for i, g in enumerate(data["groups"])}
        demo = data.get("demo")
        return cls(groups, float(data.get("cooldown_s", 2.0)),
                   {**DEFAULT_POINTS, **data.get("points", {})}, Group.from_dict(demo, None) if demo else None)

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
    fingers: tuple[str, ...]  # the straight ones, the thumb included

    @property
    def count(self) -> int:
        return len([f for f in self.fingers if f != "thumb"])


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


class Safe:
    """The rounds of task 4: reads the PIN shown to the camera and checks the groups' PINs."""

    def __init__(self) -> None:
        self.on = False
        self.round = 0
        self._clear(0)

    def _clear(self, now_ns: int) -> None:
        self.reader = DigitReader()
        self.pin: list[int] = []
        self.changed_ns = now_ns  # when the round started or its last digit was read
        self.opened: list[dict[str, Any]] = []

    @property
    def complete(self) -> bool:
        return len(self.pin) == PIN_LENGTH

    def next_round(self, now_ns: int) -> None:
        self.round += 1
        self._clear(now_ns)

    def switch(self, on: bool, now_ns: int) -> None:
        self.on = on
        if on:
            self.next_round(now_ns)

    def feed(self, count: int | None, mono_ns: int) -> bool:
        """A frame of the hand stream; True when it completed a digit."""
        if not self.on or self.complete:
            return False
        digit = self.reader.feed(count, mono_ns)
        if digit is None:
            return False
        self.pin.append(digit)
        self.changed_ns = mono_ns
        return True

    def tick(self, now_ns: int) -> bool:
        """True when a new round has just started."""
        waited = (now_ns - self.changed_ns) / 1e9
        if self.on and self.pin and waited >= (SAFE_PAUSE_S if self.complete else SAFE_STALL_S):
            self.next_round(now_ns)
            return True
        return False

    def check(self, pin: Any, qos: int) -> str | None:
        """None when the PIN opens the safe, otherwise the reason (for the students)."""
        if not self.on:
            return "sejf jest teraz wyłączony, poczekajcie na rundę"
        if not isinstance(pin, list) or not all(isinstance(d, int) for d in pin):
            return "PIN ma być listą cyfr, np. [3, 1, 4, 2]; wyślijcie cyfry"
        if len(pin) != PIN_LENGTH:
            return f"PIN ma {PIN_LENGTH} cyfry, a przyszło {len(pin)}"
        if qos == 0:
            return "PIN przyszedł z QoS 0, taka wiadomość może zginąć po drodze; ustawcie qos=1"
        if not self.complete:
            return f"za wcześnie: kamera pokazała dopiero {len(self.pin)} z {PIN_LENGTH} cyfr"
        if pin != self.pin:
            return f"zły PIN {' '.join(map(str, pin))}, serwer odczytał {' '.join(map(str, self.pin))}"
        return None

    def public(self) -> dict[str, Any]:
        # the PIN only when it is complete: before that the groups have to read it themselves
        return {"on": self.on, "round": self.round, "length": PIN_LENGTH, "read": len(self.pin),
                "pin": self.pin if self.complete else None, "opened": self.opened}


class Lab:
    """Lab protocol logic without network I/O: handlers return what to publish."""

    def __init__(self, config: LabConfig, run: str) -> None:
        self.config = config
        self.run = run
        self.frames = protocol.Recent(FRAME_BUFFER)
        self.answers = protocol.Recent()  # message key -> verdict, to answer duplicates alike
        self.scores = {gid: Score() for gid in config.everyone}
        self.safe = Safe()
        self.last_blink: dict[tuple[str, str], int] = {}
        self._led_cmds = 0

    # --- hand stream ---------------------------------------------------------

    def on_hand(self, msg: dict[str, Any]) -> list[Outgoing]:
        mono_ns = msg.get("mono_ns")
        if not isinstance(mono_ns, int):
            return []
        hand = Hand.from_message(msg)
        if hand is None:
            frame, count = Frame(mono_ns, None, ()), None
        else:
            frame = Frame(mono_ns, hand.gesture, tuple(reference.fingers_up(hand)))
            count = frame.count
        self.frames.put((msg.get("run"), msg.get("frame")), frame)
        if self.safe.feed(count, mono_ns):
            log.info("safe round %d: digits %s", self.safe.round, self.safe.pin)
            return [self.safe_message()]
        return []

    # --- messages from the groups ----------------------------------------------

    def on_claim(self, group_id: str, msg: dict[str, Any], response_topic: str | None,
                 correlation: bytes | None, now_ns: int) -> list[Outgoing]:
        return self._respond(group_id, msg, msg.get("task"), now_ns, response_topic, correlation)

    def on_led(self, msg: dict[str, Any], now_ns: int) -> list[Outgoing]:
        """A command on gestmq/led/cmd; the ones not sent by a group (this server's own) are ignored."""
        group_id = msg.get("src")
        if group_id not in self.config.everyone:
            return []
        return self._respond(group_id, msg, "led", now_ns)

    def on_pin(self, group_id: str, msg: dict[str, Any], qos: int, now_ns: int) -> list[Outgoing]:
        return self._respond(group_id, dict(msg, qos=qos), "safe", now_ns)

    def tick(self, now_ns: int) -> list[Outgoing]:
        return [self.safe_message()] if self.safe.tick(now_ns) else []

    def switch_safe(self, on: bool, now_ns: int) -> list[Outgoing]:
        self.safe.switch(on, now_ns)
        log.info("safe %s", f"on, round {self.safe.round}" if on else "off")
        return [self.safe_message()]

    def _respond(self, group_id: str, msg: dict[str, Any], task: Any, now_ns: int,
                 response_topic: str | None = None, correlation: bytes | None = None) -> list[Outgoing]:
        key = (group_id, msg.get("run"), msg.get("seq")) if msg.get("seq") is not None else None
        verdict = self.answers.get(key) if key else None
        if verdict is not None:
            log.info("duplicate message %s, answering again", key)
            return [self._answer(group_id, verdict, response_topic, correlation)]

        verdict = self.judge(group_id, task, msg, now_ns)
        if key:
            self.answers.put(key, verdict)
        log.info("%s %s: ok=%s points=%s (%s)", group_id, task, verdict["ok"], verdict["points"], verdict["reason"])
        out = [self._answer(group_id, verdict, response_topic, correlation)]
        group = self.config.everyone.get(group_id)
        if group is not None and task in TASKS:
            out.append(self.scores_message())
            if verdict["ok"]:
                if task == "safe":
                    out.append(self.safe_message())
                out += self._blink(group, task, now_ns)
        return out

    def judge(self, group_id: str, task: Any, msg: dict[str, Any], now_ns: int) -> dict[str, Any]:
        verdict: dict[str, Any] = {
            "id": msg.get("id"), "group": group_id, "task": task, "ok": False, "reason": "",
            "points": 0, "total": None, "latency_ms": None, "show": msg.get("show"),
        }
        group = self.config.everyone.get(group_id)
        if group is None:
            verdict["reason"] = f"nieznana grupa {group_id!r}, są: {', '.join(self.config.groups)}"
            return verdict
        score = self.scores[group.id]
        verdict["total"] = score.points
        if task == "hello":
            verdict["ok"] = True
            verdict["reason"] = f"witajcie! wasz gest: {group.builtin}, wasza liczba: {fingers_pl(group.fingers)}"
            return verdict

        if task == "led":
            reason = self._check_led(group, msg)
        elif task == "safe":
            reason = self.safe.check(msg.get("pin"), msg.get("qos", 1))
            verdict["latency_ms"] = round((now_ns - self.safe.changed_ns) / 1e6, 1) if reason is None else None
        elif task in CLAIMS:
            frame = self.frames.get((msg.get("frame_run"), msg.get("frame")))
            if frame is None:
                # not the group's fault (stale or lost frame), so not counted as wrong
                verdict["reason"] = "serwer nie zna tej klatki (za stara albo zgubiona), spróbujcie jeszcze raz"
                return verdict
            verdict["latency_ms"] = round((now_ns - frame.mono_ns) / 1e6, 1)
            reason = self._check_frame(group, task, msg, frame)
        else:
            verdict["reason"] = f"nieznane zadanie {task!r}, są: {', '.join(CLAIMS)}"
            return verdict

        if reason is not None:
            score.wrong += 1
            verdict["reason"] = reason
            return verdict
        verdict["ok"] = True
        verdict["points"], verdict["reason"] = self._award(group, task, now_ns)
        verdict["total"] = score.points
        return verdict

    def _award(self, group: Group, task: str, now_ns: int) -> tuple[int, str]:
        """Points and the text of a correct answer: every task pays once, further safes pay a little."""
        score, points = self.scores[group.id], self.config.points
        first = not score.done[task]
        score.done[task] = True
        score.ok += 1
        if task == "safe":
            if any(o["group"] == group.id for o in self.safe.opened):
                return 0, "ten sejf już otworzyliście, poczekajcie na następną rundę"
            self.safe.opened.append({"group": group.id, "ms": round((now_ns - self.safe.changed_ns) / 1e6)})
            earned, text = points["safe" if first else "safe_again"], "sejf otwarty!"
        else:
            earned, text = (points[task], "OK") if first else (0, "OK (punkty za to zadanie już macie)")
        score.points += earned
        return earned, text

    @staticmethod
    def _check_led(group: Group, msg: dict[str, Any]) -> str | None:
        if msg.get("action") not in LED_ACTIONS:
            return f"diody nie znają polecenia {msg.get('action')!r}, znają: {', '.join(LED_ACTIONS)}"
        if msg.get("led") != group.led:
            return "to nie wasze diody: zostawcie w wiadomości lab.led"
        return None

    def _check_frame(self, group: Group, task: str, msg: dict[str, Any], frame: Frame) -> str | None:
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
        if task == "thumb":
            before = self.frames.get((msg.get("folded_run"), msg.get("folded_frame")))
            if before is None:
                return "serwer nie zna klatki ze schowanym kciukiem, pokażcie jeszcze raz: schowany, potem wystawiony"
            if before.gesture is None or "thumb" in before.fingers:
                return "wasza funkcja nie zauważyła kciuka: był wystawiony, a oddała False"
            if "thumb" not in frame.fingers:
                return "wasza funkcja widzi kciuk, a serwer nie: kciuk był schowany"
            return None
        claimed = msg.get("count")
        if claimed != group.fingers:
            return f"zgłosiliście {fingers_pl(claimed)}, a wasze zadanie to {fingers_pl(group.fingers)}"
        if frame.count != group.fingers:
            seen = ", ".join(FINGER_NAMES_PL[f] for f in frame.fingers if f != "thumb") or "żadnego"
            return f"serwer policzył {fingers_pl(frame.count)} bez kciuka ({seen})"
        return None

    def _answer(self, group_id: str, verdict: dict[str, Any], response_topic: str | None,
                correlation: bytes | None) -> Outgoing:
        properties = publish_properties(CorrelationData=correlation) if correlation else None
        return Outgoing(response_topic or protocol.result_topic(group_id),
                        protocol.encode("lab", **verdict), protocol.QOS_EVENT, properties=properties)

    def _blink(self, group: Group, task: str, now_ns: int) -> list[Outgoing]:
        """The group's LEDs answer a correct claim, also a repeated one, but not all the time."""
        last = self.last_blink.get((group.id, task))
        if task == "led" or (last is not None and now_ns - last < self.config.cooldown_s * 1e9):
            return []  # in task 1 the group's own message has just blinked them
        self.last_blink[(group.id, task)] = now_ns
        self._led_cmds += 1
        cmd_id = f"lab-{self.run}-{self._led_cmds}"
        fields: dict[str, Any] = {} if group.led is None else {"led": group.led}
        if task in LED_PART and group.led is not None:
            fields["part"] = LED_PART[task]
        payload = protocol.encode("lab", id=cmd_id, action="blink", times=8 if task == "safe" else 3, **fields)
        properties = publish_properties(
            MessageExpiryInterval=protocol.COMMAND_EXPIRY_S,
            ResponseTopic=protocol.ack_topic("lab"),
            CorrelationData=cmd_id.encode(),
        )
        return [Outgoing(protocol.cmd_topic("led"), payload, protocol.QOS_EVENT, properties=properties)]

    # --- retained state ------------------------------------------------------

    def public_scores(self) -> dict[str, Any]:
        return {gid: self.scores[gid].public() for gid in self.config.groups}

    def restore(self, saved: dict[str, Any]) -> None:
        """Takes over saved scores; groups that are not in the config are ignored."""
        self.scores.update({gid: Score.from_public(s) for gid, s in saved.items() if gid in self.scores})

    def scores_message(self) -> Outgoing:
        return Outgoing(protocol.LAB_SCORES, protocol.encode("lab", scores=self.public_scores()),
                        protocol.QOS_STATUS, retain=True)

    def safe_message(self) -> Outgoing:
        return Outgoing(protocol.LAB_SAFE, protocol.encode("lab", **self.safe.public()),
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
            demo=self.config.demo.public() if self.config.demo else None,
            points=self.config.points,
            samples=samples,
            leds_per_group=leds_per_group,  # the dashboard draws the same LEDs as the board
        )
        return Outgoing(protocol.LAB_INFO, payload, protocol.QOS_STATUS, retain=True)

    def reset(self) -> list[Outgoing]:
        self.scores = {gid: Score() for gid in self.config.everyone}
        self.last_blink.clear()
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


DIGIT_SAMPLES = {1: "Pointing_Up", 2: "Victory", 3: "3_palce", 4: "4_palce"}


def random_pin_samples() -> list[str]:
    """Samples showing a random PIN, neighbouring digits different."""
    pin: list[int] = []
    while len(pin) < PIN_LENGTH:
        pin.append(random.choice([d for d in DIGIT_SAMPLES if d != (pin[-1] if pin else None)]))
    return [DIGIT_SAMPLES[d] for d in pin]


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
            service.send([lab.scores_message(), lab.safe_message()])

    def on_hand(client, userdata, message) -> None:
        msg = protocol.decode(message.payload)
        if msg:
            with lock:
                out = lab.on_hand(msg)
            service.send(out)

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

    def on_pin(client, userdata, message) -> None:
        msg = protocol.decode(message.payload)
        if msg is not None:
            with lock:
                out = lab.on_pin(message.topic.split("/")[1], msg, message.qos, time.monotonic_ns())
            service.send(out)

    def on_led(client, userdata, message) -> None:
        msg = protocol.decode(message.payload)
        if msg is not None:
            with lock:
                out = lab.on_led(msg, time.monotonic_ns())
            service.send(out)

    def replay(name: str) -> None:
        """Plays recorded samples into the hand stream, as if the camera saw them; PIN: four digits."""
        try:
            names = random_pin_samples() if name == "PIN" else [name]
            frames = [frame for n in names for frame in load_sample(samples_dir, n)]
        except (OSError, ValueError) as exc:
            log.warning("replay %s: %s", name, exc)
            state["replaying"] = False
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
        elif action == "safe":
            with lock:
                out = lab.switch_safe(bool(msg.get("on")), time.monotonic_ns())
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
    service.subscribe(protocol.ALL_PINS, protocol.QOS_EVENT, on_pin)
    service.subscribe(protocol.cmd_topic("led"), protocol.QOS_EVENT, on_led)
    service.subscribe(protocol.LAB_CONTROL, protocol.QOS_EVENT, on_control)
    service.start()
    next_info = time.monotonic() + INFO_REFRESH_S
    stopping = False
    while not stopping:
        stopping = stop.wait(SAVE_CHECK_S)
        # written here and not in on_claim: a slow SD card must not delay the answers
        with lock:
            scores = lab.public_scores()
            out = lab.tick(time.monotonic_ns())
        service.send(out)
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
