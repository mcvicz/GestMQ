"""The OpenCV camera path (USB cameras on the Pi, laptops), tested on a video file."""

import time

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

from gestmq.detector import Camera  # noqa: E402


@pytest.fixture
def clip(tmp_path):
    path = tmp_path / "clip.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 30, (160, 120))
    if not writer.isOpened():
        pytest.skip("OpenCV cannot write MJPG here")
    for i in range(30):
        frame = np.zeros((120, 160, 3), np.uint8)
        frame[:, :, 1] = i * 8  # a green level that changes frame by frame
        writer.write(frame)
    writer.release()
    return path


def test_reads_frames_then_reports_the_end(clip):
    camera = Camera(str(clip), 160, 120)
    try:
        frame = camera.read()
        assert frame is not None and frame.shape == (120, 160, 3)
        deadline = time.time() + 5
        while camera.read() is not None and time.time() < deadline:
            pass
        # the file ended: the reader thread finished and read() returns None at once
        t = time.time()
        assert camera.read() is None
        assert time.time() - t < 0.5
    finally:
        camera.close()


def test_missing_camera_raises():
    with pytest.raises(RuntimeError):
        Camera("/nonexistent/video.avi", 160, 120)
