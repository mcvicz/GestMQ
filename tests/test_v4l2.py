"""The USB camera buffer check, with a fake driver instead of a camera."""

import struct

import pytest

from gestmq import v4l2

pytestmark = pytest.mark.skipif(v4l2.fcntl is None, reason="no fcntl on this system")


@pytest.fixture
def camera(tmp_path, monkeypatch):
    """A fake V4L2 device; camera(size) sets the buffer size the driver reports."""
    path = tmp_path / "video0"
    path.write_bytes(b"")
    calls = []

    def setup(size, error=None):
        def ioctl(fd, request, arg):
            calls.append(request)
            if error:
                raise error
            if request == v4l2._QUERYBUF:
                struct.pack_into("<I", arg, 72, size)
            return 0

        monkeypatch.setattr(v4l2.fcntl, "ioctl", ioctl)
        return str(path), calls

    return setup


def test_normal_frame_size_is_accepted(camera):
    path, calls = camera(320 * 240 * 2)
    assert v4l2.buffer_size(path, 640, 480) == 153600
    v4l2.check_buffer_size(path, 640, 480)
    assert calls[-1] == v4l2._REQBUFS  # the buffers are given back


def test_absurd_frame_size_is_refused(camera):
    path, _ = camera(0xF0000000)
    with pytest.raises(RuntimeError, match="not opening it"):
        v4l2.check_buffer_size(path, 640, 480)


def test_driver_that_cannot_be_asked_does_not_block_the_camera(camera, tmp_path):
    path, _ = camera(0, error=OSError(22, "Invalid argument"))
    v4l2.check_buffer_size(path, 640, 480)
    v4l2.check_buffer_size(str(tmp_path / "missing"), 640, 480)
