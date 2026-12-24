"""Hand geometry, reference finger counting and the lab server's judging logic."""

import json
from pathlib import Path

import pytest

from gestmq import protocol, reference
from gestmq.hand import Hand
from gestmq.lab import Lab, LabConfig, fingers_pl, load_scores, save_scores

SAMPLES = Path(__file__).resolve().parents[1] / "lab" / "kit" / "probki"
CONFIG = LabConfig.from_dict(json.loads((Path(__file__).resolve().parents[1] / "deploy" / "lab.json").read_text()))


def sample(name: str) -> dict:
    return json.loads((SAMPLES / f"{name}.jsonl").read_text().splitlines()[0])


@pytest.mark.parametrize("name, count", [
    ("Thumb_Up", 1), ("Thumb_Down", 1), ("Pointing_Up", 1), ("Victory", 2),
    ("3_palce", 3), ("4_palce", 4), ("5_palcow", 5),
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


def test_correct_builtin_claim_scores_answers_and_blinks_led():
    lab = Lab(CONFIG, "s1")
    feed(lab, "Victory", frame=7, mono_ns=1_000_000)
    out = lab.on_claim("g3", claim(1, "builtin", 7, gesture="Victory"), "gestmq/g3/result", b"g3-r1-1",
                       now_ns=81_000_000)
    answer, scores, led = out
    assert answer.topic == "gestmq/g3/result"
    assert answer.properties.CorrelationData == b"g3-r1-1"
    v = verdict(answer)
    assert v["ok"] and v["points"] == 1 and v["total"] == 1 and v["latency_ms"] == 80.0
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


def test_fingers_claim_checked_with_reference_count():
    lab = Lab(CONFIG, "s1")
    feed(lab, "3_palce", frame=1)
    feed(lab, "4_palce", frame=2)
    ok = verdict(lab.on_claim("g3", claim(1, "fingers", 1, count=3), None, None, 0)[0])
    assert ok["ok"] and ok["points"] == 2
    miscount = verdict(lab.on_claim("g3", claim(2, "fingers", 2, count=3), None, None, 3_000_000_000)[0])
    assert not miscount["ok"] and "serwer policzył 4 palce" in miscount["reason"]


def test_duplicate_claim_gets_same_answer_and_scores_once():
    lab = Lab(CONFIG, "s1")
    first = lab.on_claim("g3", claim(1, "hello"), None, None, 0)
    again = lab.on_claim("g3", claim(1, "hello"), None, None, 0)
    strip_ts = lambda out: {k: v for k, v in verdict(out).items() if k != "ts"}  # noqa: E731
    assert len(again) == 1 and strip_ts(again[0]) == strip_ts(first[0])
    assert lab.scores["g3"].points == 1


def test_cooldown_and_single_hello_point():
    lab = Lab(CONFIG, "s1")
    feed(lab, "Victory", frame=1)
    assert verdict(lab.on_claim("g3", claim(1, "builtin", 1, gesture="Victory"), None, None, 0)[0])["points"] == 1
    soon = verdict(lab.on_claim("g3", claim(2, "builtin", 1, gesture="Victory"), None, None, 1_000_000_000)[0])
    assert soon["ok"] and soon["points"] == 0 and "kolejny punkt" in soon["reason"]
    later = lab.on_claim("g3", claim(3, "builtin", 1, gesture="Victory"), None, None, 2_500_000_000)
    assert verdict(later[0])["points"] == 1
    lab.on_claim("g3", claim(4, "hello"), None, None, 0)
    second_hello = verdict(lab.on_claim("g3", claim(5, "hello"), None, None, 0)[0])
    assert second_hello["ok"] and second_hello["points"] == 0
    assert lab.scores["g3"].points == 3


def test_unknown_group_and_reset():
    lab = Lab(CONFIG, "s1")
    [answer] = lab.on_claim("g9", claim(1, "hello"), None, None, 0)
    assert answer.topic == "gestmq/g9/result" and not verdict(answer)["ok"]
    lab.on_claim("g3", claim(2, "hello"), None, None, 0)
    [scores] = lab.reset()
    assert verdict(scores)["scores"]["g3"]["points"] == 0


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
    lab.on_claim("g3", claim(1, "hello"), None, None, 0)
    lab.on_claim("g3", claim(2, "fingers", 1, count=3), None, None, 0)
    save_scores(path, lab.public_scores())

    restarted = Lab(CONFIG, "s2")
    restarted.restore(load_scores(path))
    assert restarted.public_scores() == lab.public_scores()
    assert restarted.scores["g3"].points == 3 and restarted.scores["g3"].done["fingers"]
    # the welcome point is not given again after the restart
    again = verdict(restarted.on_claim("g3", dict(claim(1, "hello"), run="r2"), None, None, 0)[0])
    assert again["ok"] and again["points"] == 0


def test_saved_scores_of_unknown_groups_are_ignored():
    lab = Lab(CONFIG, "s1")
    lab.restore({"g9": {"points": 5, "ok": 1, "wrong": 0, "done": {}}})
    assert list(lab.scores) == ["g1", "g2", "g3", "g4"]


@pytest.mark.parametrize("content", ["", "{", "[]", '{"scores": {"g1": {"points": 1}}}', '{"scores": {"g1": 3}}'])
def test_damaged_score_file_means_a_fresh_start(tmp_path, content):
    path = tmp_path / "scores.json"
    path.write_text(content)
    assert load_scores(path) == {}
    assert load_scores(tmp_path / "missing.json") == {}
