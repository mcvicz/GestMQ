import json

from gestmq import protocol
from gestmq.gestures import NO_GESTURE, Debouncer


def test_encode_decode_roundtrip():
    payload = protocol.encode("detector", run="abc123", seq=7, gesture="Thumb_Up")
    msg = protocol.decode(payload)
    assert msg["v"] == protocol.SCHEMA_VERSION
    assert msg["src"] == "detector"
    assert msg["seq"] == 7
    assert isinstance(msg["ts"], int)


def test_decode_rejects_garbage_and_other_versions():
    assert protocol.decode(b"not json") is None
    assert protocol.decode(b"\xff\xfe") is None
    assert protocol.decode(b"[1, 2]") is None
    assert protocol.decode(json.dumps({"v": 2, "src": "x"}).encode()) is None


def test_payload_is_compact():
    payload = protocol.encode(
        "detector", run="abc123", seq=1842, gesture="Thumb_Up", hand="Right",
        score=0.91, mono_ns=123456789012345,
    )
    assert len(payload) < 200


def test_topics():
    assert protocol.GESTURE == "gestmq/detector/gesture"
    assert protocol.cmd_topic("laptop") == "gestmq/laptop/cmd"
    assert protocol.ack_topic("laptop") == "gestmq/laptop/ack"
    assert protocol.status_topic("mapper") == "gestmq/mapper/status"


def test_recent_forgets_oldest():
    recent = protocol.Recent(size=2)
    recent.put("a")
    recent.put("b")
    recent.put("c")
    assert "a" not in recent
    assert "b" in recent and "c" in recent


def test_debouncer_fires_once_after_stable_frames():
    d = Debouncer(stable_frames=3, cooldown_s=0)
    fired = [d.update("Thumb_Up", t / 30) for t in range(10)]
    assert fired.count("Thumb_Up") == 1
    assert fired[2] == "Thumb_Up"


def test_debouncer_needs_consecutive_frames():
    d = Debouncer(stable_frames=3, cooldown_s=0)
    labels = ["Thumb_Up", "Thumb_Up", NO_GESTURE, "Thumb_Up", "Thumb_Up"]
    assert [d.update(label, i) for i, label in enumerate(labels)] == [None] * 5


def test_debouncer_never_fires_no_gesture():
    d = Debouncer(stable_frames=2, cooldown_s=0)
    assert all(d.update(NO_GESTURE, i) is None for i in range(10))


def test_debouncer_cooldown():
    d = Debouncer(stable_frames=1, cooldown_s=1.0)
    assert d.update("Thumb_Up", 0.0) == "Thumb_Up"
    assert d.update("Thumb_Down", 0.5) is None  # inside the cooldown
    assert d.update("Thumb_Up", 2.0) == "Thumb_Up"
