"""Buffer-size check for USB cameras, made before OpenCV opens them (Linux).

A cheap UVC camera can report a wrong frame size to the kernel. The driver then
tries to allocate capture buffers of that size, the Pi runs out of memory and
the kernel starts killing processes (seen on 2026-12-23 with an Etron 1e4e:0100
webcam on a Pi 5). Asking for buffers in USERPTR mode makes the driver work out
the same size without allocating any frame memory, so it can be checked first.
"""

from __future__ import annotations

import logging
import os
import struct

try:
    import fcntl
except ImportError:  # Windows: no V4L2 there either
    fcntl = None

log = logging.getLogger("gestmq.v4l2")

MAX_BUFFER = 32 * 1024 * 1024  # an uncompressed 4K frame is about 16 MB

_CAPTURE, _USERPTR = 1, 2  # V4L2_BUF_TYPE_VIDEO_CAPTURE, V4L2_MEMORY_USERPTR


def _iowr(nr: int, size: int) -> int:
    return (3 << 30) | (size << 16) | (ord("V") << 8) | nr


# struct sizes on 64-bit Linux
_S_FMT, _REQBUFS, _QUERYBUF = _iowr(5, 208), _iowr(8, 20), _iowr(9, 88)


def _request(fd: int, count: int) -> None:
    fcntl.ioctl(fd, _REQBUFS, bytearray(struct.pack("<5I", count, _CAPTURE, _USERPTR, 0, 0)))


def buffer_size(path: str, width: int, height: int, fourcc: str = "") -> int | None:
    """Bytes per capture buffer the driver would allocate; None when it cannot be asked."""
    if fcntl is None:
        return None
    try:
        fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
    except OSError:
        return None  # OpenCV will report the missing device
    try:
        fmt = bytearray(208)
        struct.pack_into("<I", fmt, 0, _CAPTURE)
        pixels = struct.unpack("<I", (fourcc or "YUYV")[:4].ljust(4).encode())[0]
        struct.pack_into("<4I", fmt, 8, width, height, pixels, 1)
        fcntl.ioctl(fd, _S_FMT, fmt)  # the driver picks the nearest size it supports
        _request(fd, 1)
        buf = bytearray(88)
        struct.pack_into("<2I", buf, 0, 0, _CAPTURE)
        struct.pack_into("<I", buf, 60, _USERPTR)
        fcntl.ioctl(fd, _QUERYBUF, buf)
        _request(fd, 0)
        return struct.unpack_from("<I", buf, 72)[0]
    except OSError as exc:
        log.debug("%s: cannot check the buffer size (%s)", path, exc)
        return None
    finally:
        os.close(fd)


def check_buffer_size(path: str, width: int, height: int, fourcc: str = "") -> None:
    """Raises RuntimeError when opening the camera could exhaust the memory."""
    size = buffer_size(path, width, height, fourcc)
    if size is not None and size > MAX_BUFFER:
        raise RuntimeError(f"camera {path} reports a {size / 1e6:.0f} MB frame, not opening it")
