"""Reference answers for the lab: which fingers are extended.

The lab server uses this to check student claims, so it is NOT part of the
student kit (students write their own version in task 3). The dashboard has a
JavaScript copy of the same rules for its live finger count.

Rules, rotation independent (they work for a hand pointing up, down or sideways):
- task 3 counts index..pinky (0-4); the thumb is a separate bonus, because its
  half-folded position is ambiguous even for a person.
- index..pinky: extended when the tip is farther from the wrist than the PIP
  joint. Measured on the sample images: extended >= 1.24x, folded <= 0.84x.
- thumb: extended when its tip is farther from the pinky knuckle (17) than its
  IP joint is; a thumb folded over the palm points toward the pinky side.
"""

from __future__ import annotations

from .hand import FINGERS, JOINTS, WRIST, Hand

FINGER_RATIO = 1.0
THUMB_RATIO = 1.0


def is_up(hand: Hand, finger: str) -> bool:
    if finger == "thumb":
        _, _, ip, tip = JOINTS["thumb"]
        return hand.distance(tip, 17) > hand.distance(ip, 17) * THUMB_RATIO
    _, pip, _, tip = JOINTS[finger]
    return hand.distance(WRIST, tip) > hand.distance(WRIST, pip) * FINGER_RATIO


def fingers_up(hand: Hand) -> list[str]:
    return [finger for finger in FINGERS if is_up(hand, finger)]


def count(hand: Hand) -> int:
    """Extended fingers without the thumb, 0-4: what task 3 asks for."""
    return len([finger for finger in fingers_up(hand) if finger != "thumb"])
