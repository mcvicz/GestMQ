"""LED client: channels of one or two LEDs per group, task LEDs, bad commands."""

from __future__ import annotations

from gestmq.clients.led import Leds, channels_of

MODULE = [5, 6, 13, 19, 26, 12, 16, 20]  # 8-LED module, two per group


def lit(leds: Leds) -> str:
    return "".join("#" if on else "." for on in leds.state)


def test_one_led_per_group_is_the_default():
    leds = Leds([5, 6, 13, 19], mock=True)
    assert leds.channels == [[0], [1], [2], [3]]
    assert leds.apply({"action": "on", "led": 2}) == (True, None)
    assert lit(leds) == "..#."


def test_two_leds_per_group_split_the_module_in_order():
    assert channels_of(MODULE, 2) == [[0, 1], [2, 3], [4, 5], [6, 7]]
    leds = Leds(MODULE, mock=True, per_group=2)
    assert leds.apply({"action": "on", "led": 1}) == (True, None)
    assert lit(leds) == "..##...."
    assert leds.apply({"action": "toggle"}) == (True, None)  # no channel: every LED
    assert lit(leds) == "##..####"


def test_part_picks_the_task_led_and_wraps_with_one_led_per_group():
    pair = Leds(MODULE, mock=True, per_group=2)
    pair.apply({"action": "on", "led": 3, "part": 1})
    assert lit(pair) == ".......#"
    single = Leds([5, 6, 13, 19], mock=True)
    assert single.apply({"action": "on", "led": 0, "part": 1}) == (True, None)  # task 3 LED = the only LED
    assert lit(single) == "#..."


def test_leftover_pins_are_ignored_and_bad_commands_are_refused():
    leds = Leds([5, 6, 13], mock=True, per_group=2)
    assert leds.channels == [[0, 1]]
    ok, error = leds.apply({"action": "on", "led": 1})
    assert not ok and "no LED 1" in error
    ok, error = leds.apply({"action": "dance", "led": 0})
    assert not ok and "unknown action" in error
    ok, error = leds.apply({"action": "on", "led": "x"})
    assert not ok


def test_self_test_lights_every_pin_once_and_ends_dark():
    leds = Leds(MODULE, mock=True, per_group=2)
    leds.self_test()
    assert lit(leds) == "........"
