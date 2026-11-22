"""MediaPipe runs and the label filter behaves on a frame without a hand.

Skipped when mediapipe or the model (make model) is missing.
"""

from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("mediapipe")

MODEL = Path("models/gesture_recognizer.task")
pytestmark = pytest.mark.skipif(not MODEL.is_file(), reason="model missing, run: make model")


def test_recognizer_on_empty_frame():
    import mediapipe as mp

    from gestmq.detector import build_recognizer, top_gesture
    from gestmq.gestures import NO_GESTURE

    recognizer = build_recognizer(MODEL)
    try:
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        for ts in range(0, 100, 33):
            result = recognizer.recognize_for_video(
                mp.Image(image_format=mp.ImageFormat.SRGB, data=frame), ts
            )
            assert top_gesture(result, 0.6) == (NO_GESTURE, 0.0, None)
    finally:
        recognizer.close()
