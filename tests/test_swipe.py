"""Swipes read from the hand points: real open-palm frames moved across the picture."""

import json
from pathlib import Path

import pytest

from gestmq.gestures import GestureEvents
from gestmq.hand import Hand

SAMPLES = Path(__file__).resolve().parents[1] / "lab" / "kit" / "probki"


def frames(name: str) -> list[dict]:
    return [json.loads(line) for line in (SAMPLES / f"{name}.jsonl").read_text().splitlines()]


def play(positions: list[float | None], name: str = "Open_Palm", fps: float = 8, scale=lambda n: 1.0) -> list[str]:
    """Events for a hand whose middle is at these places (0 left, 1 right) in successive frames."""
    events, out = GestureEvents(), []
    frame = frames(name)[-1]  # one pose, so only the movement changes
    middle_x = sum(p[0] for p in frame["lm"]) / 21
    middle_y = sum(p[1] for p in frame["lm"]) / 21
    for n, place in enumerate(positions):
        hand, label = None, "None"
        if place is not None:
            moved = [[(x - middle_x) * scale(n) + place, (y - middle_y) * scale(n) + 0.5, z] for x, y, z in frame["lm"]]
            hand, label = Hand.from_message({**frame, "lm": moved}), frame["gesture"]
        out.append(events.update(label, hand, n / fps))
    return [event for event in out if event]


STILL_RIGHT, STILL_LEFT = [0.75] * 4, [0.25] * 4


@pytest.mark.parametrize("fps", [8, 15])
def test_open_hand_moved_sideways_is_a_swipe(fps):
    left = [0.75, 0.65, 0.5, 0.35, 0.25]
    assert play(STILL_RIGHT + left, fps=fps)[:1] == ["Swipe_Left"]
    assert play(STILL_LEFT + left[::-1], fps=fps)[:1] == ["Swipe_Right"]
    # a blurred hand is lost for a frame in the middle of the movement
    assert play(STILL_RIGHT + [0.75, 0.6, None, 0.35, 0.25], fps=fps)[:1] == ["Swipe_Left"]


def test_way_back_and_the_hand_left_in_the_picture_are_not_events():
    there, back = [0.75, 0.6, 0.45, 0.3, 0.25], [0.25, 0.35, 0.5, 0.65, 0.75]
    assert play(STILL_RIGHT + there + back + there) == ["Swipe_Left", "Swipe_Left"]
    assert play(STILL_RIGHT + there + [0.25] * 30) == ["Swipe_Left"]  # no Open_Palm, so no pause of the film


def test_what_is_not_a_swipe():
    assert play([0.75, 0.6, 0.45, 0.3, 0.25]) == []  # the hand only comes into the picture
    assert play(STILL_RIGHT + [0.72, 0.7, 0.68, 0.66]) == []  # too short
    assert play(STILL_RIGHT + [0.75, 0.6, 0.45, 0.3, 0.25], name="Closed_Fist") == ["Closed_Fist"]
    waving = [0.45, 0.6, 0.45, 0.6] * 4
    assert "Swipe_Left" not in play([0.5] * 4 + waving) and "Swipe_Right" not in play([0.5] * 4 + waving)
    # MediaPipe jumps from a tiny "hand" in the background to the real one (recorded on 24.12)
    assert play([0.1] * 6 + [None] + [0.65] * 4, scale=lambda n: 0.15 if n < 6 else 1.0) == []


def test_open_palm_counts_only_when_held_still():
    assert play([0.5] * 7) == []
    assert play([0.5] * 14) == ["Open_Palm"]
