"""Gesture filtering, kept free of MediaPipe so it can be unit-tested."""

from __future__ import annotations

NO_GESTURE = "None"  # MediaPipe's label for "hand visible, no known gesture"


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
