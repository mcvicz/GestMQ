"""Gesture filtering, kept free of MediaPipe so it can be unit-tested."""

from __future__ import annotations

from collections import deque

from .hand import Hand
from .reference import count, is_up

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


SWIPE_LEFT, SWIPE_RIGHT = "Swipe_Left", "Swipe_Right"
OPEN_PALM = "Open_Palm"


class SwipeDetector:
    """An open hand moved sideways: Swipe_Left or Swipe_Right, as the person in front of the camera sees it.

    Works on the hand points of successive frames, so it copes with the 8-10
    frames per second of a USB camera in a normal room: half a second of
    movement is four or five frames. The hand has to be in the picture for a
    moment before it moves, otherwise raising it into the frame from the side
    would count. The way back after a swipe is not a swipe in the other direction.
    """

    WINDOW_S = 0.8  # the whole movement fits in this time
    TRAVEL = 1.6  # palm lengths to the side
    TRAVEL_FRAME = 0.35  # or this part of the picture, for a hand close to the camera
    SETTLE_S = 0.25  # the hand is visible this long before a movement counts
    GAP_S = 0.4  # a fast hand is blurred and may be lost for a frame or two
    PAUSE_S = 0.8  # between two swipes in the same direction
    WAY_BACK_S = 1.8  # the opposite direction is ignored this long
    MOVING = 0.8  # palm lengths per second
    # MediaPipe sometimes follows a tiny "hand" in the background and then jumps
    # to the real one, which looks like a very fast movement
    MIN_PALM = 0.08  # of the picture's width
    SAME_HAND = 1.8  # the palm does not change its size more than this on the way

    def __init__(self) -> None:
        self._path: deque[tuple[float, float, float, float, bool]] = deque()  # time, x, y, palm size, open
        self._since = self._last_seen = float("-inf")
        self._fired: str | None = None
        self._fired_s = float("-inf")

    def feed(self, hand: Hand | None, now_s: float) -> str | None:
        if hand is None:
            if now_s - self._last_seen > self.GAP_S:
                self._path.clear()
            return None
        if now_s - self._last_seen > self.GAP_S:
            self._path.clear()
            self._since = now_s
        self._last_seen = now_s
        if now_s - self._since < self.SETTLE_S:
            return None
        palm = [hand.point(i) for i in (0, 5, 9, 13, 17)]
        x, y = (sum(axis) / len(palm) for axis in zip(*palm))
        self._path.append((now_s, x, y, hand.palm_size(), count(hand) >= 3))
        while now_s - self._path[0][0] > self.WINDOW_S:
            self._path.popleft()
        direction = self._direction(hand.width)
        if direction is None:
            return None
        self._path.clear()
        since_last = now_s - self._fired_s
        if since_last < (self.PAUSE_S if direction == self._fired else self.WAY_BACK_S):
            return None
        self._fired, self._fired_s = direction, now_s
        return direction

    def _direction(self, width: int) -> str | None:
        path = list(self._path)
        if len(path) < 3 or sum(is_open for *_, is_open in path) < 0.6 * len(path):
            return None
        sizes = sorted(p[3] for p in path)
        size = sizes[len(path) // 2]
        if sizes[0] < self.MIN_PALM * width or sizes[-1] > self.SAME_HAND * sizes[0]:
            return None
        needed = min(self.TRAVEL * size, self.TRAVEL_FRAME * width)
        _, end_x, end_y, _, _ = path[-1]
        for n, (_, x, y, _, _) in enumerate(path[:-2]):
            dx, dy = end_x - x, end_y - y
            if abs(dx) < needed or abs(dx) < 2 * abs(dy):
                continue
            steps = [b[1] - a[1] for a, b in zip(path[n:], path[n + 1:])]
            if sum(abs(s) for s in steps) <= 1.25 * abs(dx):  # one movement, not waving
                return SWIPE_LEFT if dx < 0 else SWIPE_RIGHT
        return None

    @property
    def moving(self) -> bool:
        """The hand moves right now, so its pose is on the way to somewhere."""
        if len(self._path) < 2:
            return False
        (t0, x0, y0, size, _), (t1, x1, y1, _, _) = self._path[-2], self._path[-1]
        return ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5 > self.MOVING * size * (t1 - t0)


class GestureEvents:
    """What the detector reports as events: held gestures (Debouncer) and swipes.

    An open palm is also how a swipe begins and ends, so on its own it counts
    only when it is held still for a moment, and not right after a swipe.
    """

    PALM_HOLD_S = 0.6

    def __init__(self, stable_frames: int = 5, cooldown_s: float = 1.0) -> None:
        self.held = Debouncer(stable_frames, cooldown_s)
        self.swipes = SwipeDetector()
        self._after_swipe = False
        self._palm_since: float | None = None

    def update(self, label: str, hand: Hand | None, now_s: float) -> str | None:
        """Feed one frame; returns the gesture or swipe when it fires."""
        swipe = self.swipes.feed(hand, now_s)
        if swipe:
            self._after_swipe, self._palm_since = True, None
            self.held.update(NO_GESTURE, now_s)
            return swipe
        if hand is None or label not in (NO_GESTURE, OPEN_PALM):
            self._after_swipe = False
        if label != OPEN_PALM or self.swipes.moving:
            self._palm_since = None
        elif self._palm_since is None:
            self._palm_since = now_s
        if label == OPEN_PALM and (self._after_swipe or self._palm_since is None
                                   or now_s - self._palm_since < self.PALM_HOLD_S):
            label = NO_GESTURE
        return self.held.update(label, now_s)
