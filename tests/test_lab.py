"""Hand geometry, reference finger counting and the lab server's judging logic."""

import json
from pathlib import Path

import pytest

from gestmq import protocol, reference
from gestmq.hand import DigitReader, Hand
from gestmq.lab import DIGIT_SAMPLES, Lab, LabConfig, fingers_pl, load_scores, save_scores

SAMPLES = Path(__file__).resolve().parents[1] / "lab" / "kit" / "probki"
CONFIG = LabConfig.from_dict(json.loads((Path(__file__).resolve().parents[1] / "deploy" / "lab.json").read_text()))


def sample(name: str) -> dict:
    return json.loads((SAMPLES / f"{name}.jsonl").read_text().splitlines()[0])


@pytest.mark.parametrize("name, count", [
    ("Thumb_Up", 0), ("Thumb_Down", 0), ("Pointing_Up", 1), ("Victory", 2),
    ("3_palce", 3), ("4_palce", 4), ("5_palcow", 4),
])
def test_reference_counts_fingers_on_recorded_samples(name, count):
    """Samples are real camera frames: most frames give the expected count, and every
    frame's label matches the current rules (the students' offline test relies on it)."""
    counts = []
    for line in (SAMPLES / f"{name}.jsonl").read_text().splitlines():
        frame = json.loads(line)
        hand = Hand.from_message(frame)
        counts.append(reference.count(hand))
        assert counts[-1] == frame["label"]["count"]
        assert reference.is_up(hand, "thumb") == frame["label"]["thumb"]
    assert max(set(counts), key=counts.count) == count


def test_hand_geometry_uses_pixels():
    points = [[0.0, 0.0, 0.0]] * 21
    points = [list(p) for p in points]
    points[9] = [0.0, 0.5, 0.0]  # half the height below the wrist
    hand = Hand(points, width=640, height=480)
    assert hand.distance(0, 9) == pytest.approx(240)
    assert hand.palm_size() == pytest.approx(240)
    assert Hand.from_message({"lm": None}) is None


def test_fingers_pl():
    assert [fingers_pl(n) for n in (1, 2, 4, 5, 12, 22)] == [
        "1 palec", "2 palce", "4 palce", "5 palców", "12 palców", "22 palce"]


def feed(lab: Lab, name: str, frame: int, mono_ns: int = 0, run: str = "cam") -> None:
    lab.on_hand(dict(sample(name), run=run, frame=frame, mono_ns=mono_ns))


def claim(seq: int, task: str, frame: int | None = None, **fields) -> dict:
    msg = {"v": 1, "src": "g3", "run": "r1", "seq": seq, "id": f"g3-r1-{seq}", "task": task}
    if frame is not None:
        msg.update(frame_run="cam", frame=frame)
    msg.update(fields)
    return msg


def verdict(outgoing) -> dict:
    return protocol.decode(outgoing.payload)


S = 1_000_000_000  # nanoseconds in a second


def test_correct_builtin_claim_scores_answers_and_blinks_led():
    lab = Lab(CONFIG, "s1")
    feed(lab, "Victory", frame=7, mono_ns=1_000_000)
    out = lab.on_claim("g3", claim(1, "builtin", 7, gesture="Victory"), "gestmq/g3/result", b"g3-r1-1",
                       now_ns=81_000_000)
    answer, scores, led = out
    assert answer.topic == "gestmq/g3/result"
    assert answer.properties.CorrelationData == b"g3-r1-1"
    v = verdict(answer)
    assert v["ok"] and v["points"] == 2 and v["total"] == 2 and v["latency_ms"] == 80.0
    assert scores.topic == protocol.LAB_SCORES and scores.retain
    assert verdict(scores)["scores"]["g3"]["done"]["builtin"]
    assert led.topic == "gestmq/led/cmd" and verdict(led)["led"] == 2 and verdict(led)["part"] == 0


def test_wrong_gesture_and_wrong_frame_are_explained():
    lab = Lab(CONFIG, "s1")
    feed(lab, "Thumb_Up", frame=1)
    not_ours = verdict(lab.on_claim("g3", claim(1, "builtin", 1, gesture="Thumb_Up"), None, None, 0)[0])
    assert not not_ours["ok"] and "nie wasz gest" in not_ours["reason"]
    camera_disagrees = verdict(lab.on_claim("g3", claim(2, "builtin", 1, gesture="Victory"), None, None, 0)[0])
    assert not camera_disagrees["ok"] and "kamera widziała Thumb_Up" in camera_disagrees["reason"]
    unknown = verdict(lab.on_claim("g3", claim(3, "builtin", 99, gesture="Victory"), None, None, 0)[0])
    assert not unknown["ok"] and "nie zna tej klatki" in unknown["reason"]
    assert lab.scores["g3"].wrong == 2  # the unknown frame is not the group's fault


def test_fingers_claim_is_checked_without_the_thumb():
    lab = Lab(CONFIG, "s1")
    feed(lab, "3_palce", frame=1)
    feed(lab, "5_palcow", frame=2)
    ok = verdict(lab.on_claim("g3", claim(1, "fingers", 1, count=3), None, None, 0)[0])
    assert ok["ok"] and ok["points"] == 3
    miscount = verdict(lab.on_claim("g3", claim(2, "fingers", 2, count=3), None, None, 3 * S)[0])
    assert not miscount["ok"] and "serwer policzył 4 palce bez kciuka" in miscount["reason"]
    # an open hand is four fingers, so the thumb does not spoil the task of g4
    assert verdict(lab.on_claim("g4", claim(3, "fingers", 2, count=4), None, None, 3 * S)[0])["ok"]


def test_thumb_bonus_needs_a_folded_and_a_straight_thumb():
    lab = Lab(CONFIG, "s1")
    feed(lab, "4_palce", frame=1)  # thumb folded
    feed(lab, "5_palcow", frame=2)
    ok = verdict(lab.on_claim("g1", claim(1, "thumb", 2, folded_run="cam", folded_frame=1), None, None, 0)[0])
    assert ok["ok"] and ok["points"] == 2
    always_true = verdict(lab.on_claim("g2", claim(2, "thumb", 1, folded_run="cam", folded_frame=1), None, None, 0)[0])
    assert not always_true["ok"] and "kciuk był schowany" in always_true["reason"]
    missed = verdict(lab.on_claim("g2", claim(3, "thumb", 2, folded_run="cam", folded_frame=2), None, None, 0)[0])
    assert not missed["ok"] and "nie zauważyła kciuka" in missed["reason"]


def led_command(seq: int, group: str = "g2", **fields) -> dict:
    return {"v": 1, "src": group, "run": "r1", "seq": seq, "id": f"{group}-r1-{seq}", "action": "blink", "led": 1, **fields}


def test_group_blinking_its_own_leds_scores_task_1():
    lab = Lab(CONFIG, "s1")
    answer, scores = lab.on_led(led_command(1), 0)  # no blink from the server: the group has just done it
    assert answer.topic == "gestmq/g2/result" and verdict(answer)["ok"] and verdict(answer)["points"] == 1
    assert verdict(scores)["scores"]["g2"]["done"]["led"]
    assert "nie wasze diody" in verdict(lab.on_led(led_command(2, led=0), 0)[0])["reason"]
    assert "nie znają polecenia" in verdict(lab.on_led(led_command(3, action="mrugnij"), 0)[0])["reason"]
    # the server hears its own commands on the same topic and must not answer them
    feed(lab, "Victory", frame=1)
    own = lab.on_claim("g3", claim(1, "builtin", 1, gesture="Victory"), None, None, 0)[-1]
    assert own.topic == "gestmq/led/cmd" and lab.on_led(verdict(own), 0) == []


def test_every_task_pays_once_and_leds_do_not_blink_all_the_time():
    lab = Lab(CONFIG, "s1")
    feed(lab, "Victory", frame=1)
    first = lab.on_claim("g3", claim(1, "builtin", 1, gesture="Victory"), None, None, 0)
    soon = lab.on_claim("g3", claim(2, "builtin", 1, gesture="Victory"), None, None, 1 * S)
    later = lab.on_claim("g3", claim(3, "builtin", 1, gesture="Victory"), None, None, 3 * S)
    assert [verdict(out[0])["points"] for out in (first, soon, later)] == [2, 0, 0]
    assert verdict(later[0])["ok"] and "już macie" in verdict(later[0])["reason"]
    assert [len(out) for out in (first, soon, later)] == [3, 2, 3]  # the third one blinks again
    assert lab.scores["g3"].points == 2


def test_hello_pays_nothing_and_tells_the_tasks():
    lab = Lab(CONFIG, "s1")
    [answer] = lab.on_claim("g3", claim(1, "hello", show={"text": "Hej"}), None, None, 0)
    v = verdict(answer)
    assert v["ok"] and v["points"] == 0 and v["show"] == {"text": "Hej"}
    assert "Victory" in v["reason"] and "3 palce" in v["reason"]


def test_duplicate_message_gets_same_answer_and_scores_once():
    lab = Lab(CONFIG, "s1")
    first, again = lab.on_led(led_command(1), 0), lab.on_led(led_command(1), 0)
    strip_ts = lambda out: {k: v for k, v in verdict(out).items() if k != "ts"}  # noqa: E731
    assert len(again) == 1 and strip_ts(again[0]) == strip_ts(first[0])
    assert lab.scores["g2"].points == 1


def test_presenter_is_answered_but_not_on_the_board():
    lab = Lab(CONFIG, "s1")
    v = verdict(lab.on_led(led_command(1, "g0", led=None), 0)[0])
    assert v["ok"] and v["points"] == 1
    assert "g0" not in lab.public_scores()
    assert verdict(lab.info_message([], 8080, []))["demo"]["id"] == "g0"


def test_unknown_group_and_reset():
    lab = Lab(CONFIG, "s1")
    [answer] = lab.on_claim("g9", claim(1, "hello"), None, None, 0)
    assert answer.topic == "gestmq/g9/result" and not verdict(answer)["ok"]
    lab.on_led(led_command(2), 0)
    [scores] = lab.reset()
    assert verdict(scores)["scores"]["g2"]["points"] == 0


# --- the safe ---------------------------------------------------------------


def test_digit_reader_ignores_single_wrong_frames_and_short_transitions():
    reader, step = DigitReader(), S // 10  # 10 frames per second
    shown = [None] * 3 + [3] * 5 + [2] + [3] * 6 + [2, 2, 1] + [1] * 10 + [0] * 12 + [1] * 12 + [4] * 12
    digits = [reader.feed(count, n * step) for n, count in enumerate(shown)]
    # one frame with 2 fingers does not stop the 3; two frames with 2 on the way to 1 are no digit;
    # a fist is no digit and the same digit again does not count
    assert [d for d in digits if d is not None] == [3, 1, 4]


def show_pin(lab: Lab, pin: list[int], start_ns: int) -> int:
    """Feeds the recorded hands of these digits, 10 frames per second; returns the time after the last frame."""
    now = start_ns
    for digit in pin:
        for _ in range(12):
            now += S // 10
            feed(lab, DIGIT_SAMPLES[digit], frame=now, mono_ns=now)
    return now


def pin_message(seq: int, pin, group: str = "g1") -> dict:
    return {"v": 1, "src": group, "run": "r1", "seq": seq, "id": f"{group}-{seq}", "pin": pin}


def test_safe_opens_with_the_pin_from_the_camera():
    lab = Lab(CONFIG, "s1")
    assert "wyłączony" in verdict(lab.on_pin("g1", pin_message(1, [3, 1, 4, 2]), 1, 0)[0])["reason"]
    [state] = lab.switch_safe(True, 0)
    assert state.topic == protocol.LAB_SAFE and state.retain and verdict(state)["on"]
    now = show_pin(lab, [3, 1], 0)
    assert verdict(lab.safe_message())["read"] == 2 and verdict(lab.safe_message())["pin"] is None
    assert "za wcześnie" in verdict(lab.on_pin("g1", pin_message(2, [3, 1, 4, 2]), 1, now)[0])["reason"]
    now = show_pin(lab, [4, 2], now)
    assert verdict(lab.safe_message())["pin"] == [3, 1, 4, 2]

    def reason(seq, pin, qos=1):
        return verdict(lab.on_pin("g1", pin_message(seq, pin), qos, now)[0])["reason"]

    assert "zły PIN 3 1 4 1" in reason(3, [3, 1, 4, 1])
    assert "ma być listą" in reason(4, "3142")
    assert "przyszło 3" in reason(5, [3, 1, 4])
    assert "qos=1" in reason(6, [3, 1, 4, 2], qos=0)
    answer, _, state, led = lab.on_pin("g1", pin_message(7, [3, 1, 4, 2]), 1, now)
    assert verdict(answer)["ok"] and verdict(answer)["points"] == 4
    assert [o["group"] for o in verdict(state)["opened"]] == ["g1"]
    assert "part" not in verdict(led) and verdict(led)["times"] == 8  # both LEDs of the group
    assert verdict(lab.on_pin("g1", pin_message(8, [3, 1, 4, 2]), 1, now)[0])["points"] == 0


def test_next_round_starts_by_itself_and_pays_one_point():
    lab = Lab(CONFIG, "s1")
    lab.switch_safe(True, 0)
    now = show_pin(lab, [3, 1, 4, 2], 0)
    lab.on_pin("g1", pin_message(1, [3, 1, 4, 2]), 1, now)
    assert lab.tick(now + 3 * S) == []
    [state] = lab.tick(now + 8 * S)
    assert verdict(state)["round"] == 2 and verdict(state)["read"] == 0 and verdict(state)["opened"] == []
    later = show_pin(lab, [2, 4, 1, 3], now + 8 * S)
    assert verdict(lab.on_pin("g1", pin_message(2, [2, 4, 1, 3]), 1, later)[0])["points"] == 1
    assert lab.scores["g1"].points == 5


def test_half_shown_pin_starts_over_but_an_idle_round_waits():
    lab = Lab(CONFIG, "s1")
    lab.switch_safe(True, 0)
    assert lab.tick(300 * S) == []
    now = show_pin(lab, [3], 300 * S)
    assert lab.tick(now + 10 * S) == []
    assert verdict(lab.tick(now + 25 * S)[0])["round"] == 2


def test_info_lists_groups_and_tasks():
    info = verdict(Lab(CONFIG, "s1").info_message(["192.168.1.50"], 8080, ["Victory"], 2))
    assert info["leds_per_group"] == 2
    assert info["addresses"] == ["192.168.1.50"]
    assert [g["id"] for g in info["groups"]] == ["g1", "g2", "g3", "g4"]
    assert info["groups"][2]["builtin"] == "Victory" and info["groups"][2]["fingers"] == 3


def test_scores_survive_a_restart(tmp_path):
    path = tmp_path / "scores.json"
    lab = Lab(CONFIG, "s1")
    feed(lab, "3_palce", frame=1)
    lab.on_led(led_command(1, "g3", led=2), 0)
    lab.on_claim("g3", claim(2, "fingers", 1, count=3), None, None, 0)
    save_scores(path, lab.public_scores())

    restarted = Lab(CONFIG, "s2")
    restarted.restore(load_scores(path))
    assert restarted.public_scores() == lab.public_scores()
    assert restarted.scores["g3"].points == 4 and restarted.scores["g3"].done["fingers"]
    # the point for the LEDs is not given again after the restart
    again = verdict(restarted.on_led(led_command(1, "g3", led=2, run="r2"), 0)[0])
    assert again["ok"] and again["points"] == 0


def test_saved_scores_of_unknown_groups_are_ignored():
    lab = Lab(CONFIG, "s1")
    lab.restore({"g9": {"points": 5, "ok": 1, "wrong": 0, "done": {}}})
    assert list(lab.public_scores()) == ["g1", "g2", "g3", "g4"]


@pytest.mark.parametrize("content", ["", "{", "[]", '{"scores": {"g1": {"points": 1}}}', '{"scores": {"g1": 3}}'])
def test_damaged_score_file_means_a_fresh_start(tmp_path, content):
    path = tmp_path / "scores.json"
    path.write_text(content)
    assert load_scores(path) == {}
    assert load_scores(tmp_path / "missing.json") == {}
