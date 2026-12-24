"""The thumb rule on hands recorded from a real camera (the samples of the student kit)."""

import json
from pathlib import Path

import pytest

from gestmq.gestures import thumb_gesture
from gestmq.hand import Hand

SAMPLES = Path(__file__).resolve().parents[1] / "lab" / "kit" / "probki"


@pytest.mark.parametrize("path", sorted(SAMPLES.glob("*.jsonl")), ids=lambda p: p.stem)
def test_only_thumbs_are_thumbs(path):
    expected = path.stem if path.stem.startswith("Thumb") else None
    hands = [Hand.from_message(json.loads(line)) for line in path.read_text().splitlines()]
    assert {thumb_gesture(hand) for hand in hands} == {expected}


def test_a_thumb_pointing_sideways_is_neither():
    line = (SAMPLES / "Thumb_Up.jsonl").read_text().splitlines()[0]
    hand = Hand.from_message(json.loads(line))
    hand.raw = [(y, x) for x, y, *_ in hand.raw]  # turned by 90 degrees
    hand.width, hand.height = hand.height, hand.width
    assert thumb_gesture(hand) is None
