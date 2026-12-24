from gestmq import protocol
from gestmq.mapper import MODE_SWITCH, Mapper

MODES = {
    "slides": {"Thumb_Up": ("laptop", "next_slide")},
    "lights": {"Thumb_Up": ("led", "on")},
}


def gesture(seq, name="Thumb_Up", mono_ns=1_000):
    return {"v": 1, "src": "detector", "run": "r1", "seq": seq, "gesture": name, "mono_ns": mono_ns}


def test_gesture_becomes_command_with_mqtt5_properties():
    mapper = Mapper("m1", MODES)
    [out] = mapper.on_gesture(gesture(1), now_ns=2_000)
    assert out.topic == "gestmq/laptop/cmd"
    assert out.qos == protocol.QOS_EVENT
    msg = protocol.decode(out.payload)
    assert msg["action"] == "next_slide"
    assert msg["id"] == "m1-1"
    assert msg["cause"] == "r1-1"
    assert out.properties.MessageExpiryInterval == protocol.COMMAND_EXPIRY_S
    assert out.properties.ResponseTopic == "gestmq/laptop/ack"
    assert out.properties.CorrelationData == b"m1-1"


def test_duplicate_gesture_is_dropped():
    mapper = Mapper("m1", MODES)
    assert mapper.on_gesture(gesture(1), 0)
    assert mapper.on_gesture(gesture(1), 0) == []
    assert len(mapper.pending) == 1


def test_same_seq_from_a_new_run_is_not_a_duplicate():
    mapper = Mapper("m1", MODES)
    mapper.on_gesture(gesture(1), 0)
    restarted = dict(gesture(1), run="r2")
    assert mapper.on_gesture(restarted, 0)


def test_unmapped_gesture_is_ignored():
    assert Mapper("m1", MODES).on_gesture(gesture(1, "Victory"), 0) == []


def test_ack_reports_latency_once():
    mapper = Mapper("m1", MODES)
    mapper.on_gesture(gesture(1, mono_ns=1_000_000), now_ns=11_000_000)
    ack = {"v": 1, "src": "laptop", "id": "m1-1", "ok": True}
    [out] = mapper.on_ack(ack, None, now_ns=31_000_000)
    assert out.topic == protocol.MAPPER_TELEMETRY
    stats = protocol.decode(out.payload)
    assert stats["cmd_rtt_ms"] == 20.0
    assert stats["frame_to_ack_ms"] == 30.0
    assert stats["ok"] is True
    assert mapper.on_ack(ack, None, now_ns=40_000_000) == []  # duplicate ack


def test_ack_matched_by_correlation_data_when_id_missing():
    mapper = Mapper("m1", MODES)
    mapper.on_gesture(gesture(1), 0)
    assert mapper.on_ack({"v": 1, "src": "esp32", "ok": True}, b"m1-1", 5)


def test_mode_switch_publishes_retained_mode():
    mapper = Mapper("m1", MODES)
    [out] = mapper.on_gesture(gesture(1, MODE_SWITCH), 0)
    assert out.topic == protocol.MAPPER_MODE and out.retain
    assert protocol.decode(out.payload)["mode"] == "lights"
    [cmd] = mapper.on_gesture(gesture(2), 0)
    assert cmd.topic == "gestmq/led/cmd"


def test_unacknowledged_commands_expire():
    mapper = Mapper("m1", MODES)
    mapper.on_gesture(gesture(1), now_ns=0)
    assert mapper.expire(now_ns=1_000_000_000) == []
    assert mapper.expire(now_ns=(protocol.ACK_TIMEOUT_S + 1) * 1_000_000_000) == ["m1-1"]
    assert mapper.pending == {}


def test_default_modes_cycle_slides_and_media_but_not_lab():
    from gestmq.mapper import MODES as REAL_MODES

    mapper = Mapper("m1", REAL_MODES)
    assert mapper.mode == "slides"
    [out] = mapper.on_gesture(gesture(1, MODE_SWITCH), 0)
    assert protocol.decode(out.payload)["mode"] == "media"
    [cmd] = mapper.on_gesture(gesture(2, "Open_Palm"), 0)
    assert protocol.decode(cmd.payload)["action"] == "play_pause"
    [out] = mapper.on_gesture(gesture(3, MODE_SWITCH), 0)
    assert protocol.decode(out.payload)["mode"] == "slides"


def test_lab_mode_is_quiet_and_only_left_from_control():
    from gestmq.mapper import MODES as REAL_MODES

    mapper = Mapper("m1", REAL_MODES)
    [out] = mapper.set_mode("lab")
    assert out.retain and protocol.decode(out.payload)["mode"] == "lab"
    assert mapper.on_gesture(gesture(1, "Thumb_Up"), 0) == []
    assert mapper.on_gesture(gesture(2, MODE_SWITCH), 0) == []  # a student's ILoveYou changes nothing
    assert mapper.set_mode("nonsense") == []
    mapper.set_mode("slides")
    [cmd] = mapper.on_gesture(gesture(3, "Thumb_Up"), 0)
    assert cmd.topic == "gestmq/laptop/cmd"


def test_swipes_turn_slides_and_change_the_volume():
    mapper = Mapper("m1")
    actions = {}
    for seq, name in enumerate(["Swipe_Left", "Swipe_Right"]):
        for mode in ("slides", "media", "lab"):
            mapper.set_mode(mode)
            out = mapper.on_gesture(gesture(f"{seq}-{mode}", name), 0)
            actions[mode, name] = protocol.decode(out[0].payload)["action"] if out else None
    assert actions == {
        ("slides", "Swipe_Left"): "next_slide", ("slides", "Swipe_Right"): "prev_slide",
        ("media", "Swipe_Left"): "volume_up", ("media", "Swipe_Right"): "volume_down",
        ("lab", "Swipe_Left"): None, ("lab", "Swipe_Right"): None,
    }
