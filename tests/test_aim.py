"""Camera aiming window: hints and the frame stream between the Pi and the laptop."""

import io

import cv2
import numpy as np
import pytest

pytest.importorskip("mediapipe")

from gestmq.tools import aim  # noqa: E402

GRAY = np.full((240, 320, 3), 120, np.uint8)


def hand(top=0.2, bottom=0.8, left=0.4, right=0.6):
    return [[left, top, 0.0], [right, bottom, 0.0]] + [[0.5, 0.5, 0.0]] * 19


def test_a_good_picture_has_no_hints():
    assert aim.hints(GRAY, hand(), 30) == []


@pytest.mark.parametrize(("lm", "word"), [
    (hand(top=0.5, bottom=1.0), "za nisko"),
    (hand(top=0.0, bottom=0.6), "za wysoko"),
    (hand(left=0.0), "bocznej"),
    (hand(top=0.4, bottom=0.6), "bliżej"),
    (None, "Nie widzę"),
])
def test_hand_position_hints(lm, word):
    found = aim.hints(GRAY, lm, 30)
    assert len(found) == 1 and word in found[0]


def test_lamp_and_dim_light():
    lamp = GRAY.copy()
    lamp[:60, :60] = 255
    found = aim.hints(lamp, hand(), 12)
    assert "Lampa" in found[0] and "ciemno" in found[1]


def test_frames_survive_the_stream_and_a_cut_ends_it():
    jpeg = cv2.imencode(".jpg", GRAY)[1].tobytes()
    packet = aim.HEADER.pack(1.5, len(jpeg)) + jpeg
    got = list(aim.frames(io.BytesIO(packet * 2 + packet[:50])))
    assert [t for t, _ in got] == [1.5, 1.5]
    assert got[0][1].shape == GRAY.shape


def test_window_picture_has_ascii_text_only():
    assert aim.ascii_text("Dłoń za mała: podejdź bliżej").isascii()
    assert aim.draw(GRAY, hand(), "Victory 0.80", ["Za ciemno"]).shape == (720, 960, 3)
