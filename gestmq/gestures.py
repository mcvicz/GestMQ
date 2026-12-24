"""Gesture filtering, kept free of MediaPipe so it can be unit-tested."""

from __future__ import annotations

from .hand import Hand
from .reference import is_up

NO_GESTURE = "None"  # MediaPipe's label for "hand visible, no known gesture"

THUMB_CLEAR = 0.25  # how far the thumb must stick out past the fist, in palm lengths


def thumb_gesture(hand: Hand) -> str | None:
    """Thumb_Up or Thumb_Down read from the 21 points, else None.

    A second opinion for frames where MediaPipe finds the hand but names no
    gesture. With the 320x240 USB camera in a dim room it missed 16 of 23
    frames of a held thumb up, although the points were right. The rule: four
    fingers folded, the thumb steep and clearly past the rest of the hand.
    """
    if any(is_up(hand, finger) for finger in ("index", "middle", "ring", "pinky")):
        return None
    points = [hand.point(i) for i in range(21)]
    (base_x, base_y), (tip_x, tip_y) = points[2], points[4]
    if abs(tip_y - base_y) < abs(tip_x - base_x):
        return None
    clear = THUMB_CLEAR * hand.palm_size()
    fist = [y for _, y in points[5:]]
    if min(fist) - tip_y > clear:
        return "Thumb_Up"
    if tip_y - max(fist) > clear:
        return "Thumb_Down"
    return None


class Debouncer:
    """Turns per-frame labels into single gesture events.

    A gesture fires once when the same label has been seen for
    ``stable_frames`` frames in a row, and not again while it is held. After a
    fire, nothing fires for ``cooldown_s`` seconds.
    """

    def __init__(self, stable_frames: int = 5, cooldown_s: float = 1.0) -> None:
        self.stable_frames = stable_frames
        self.cooldown_s = cooldown_s
        self._label = NO_GESTURE
        self._count = 0
        self._last_fire = float("-inf")

    def update(self, label: str, now_s: float) -> str | None:
        """Feed one frame's label; returns the gesture when it fires."""
        if label == self._label:
            self._count += 1
        else:
            self._label, self._count = label, 1
        if (
            label != NO_GESTURE
            and self._count == self.stable_frames
            and now_s - self._last_fire >= self.cooldown_s
        ):
            self._last_fire = now_s
            return label
        return None
