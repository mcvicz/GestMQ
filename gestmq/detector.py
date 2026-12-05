"""Camera + MediaPipe GestureRecognizer, publishing gesture events over MQTT.

Runs on the Raspberry Pi (CSI module through picamera2, or a USB camera
through OpenCV) and on a laptop with a built-in camera for development:

    python -m gestmq.detector

Besides debounced gesture events it streams the hand landmarks of every frame
(``gestmq/detector/hand``, QoS 0, at most GESTMQ_HAND_HZ messages/s) for the
lab groups and the dashboard.

Without a camera the service keeps running, reports ``camera: null`` in its
telemetry and retries every few seconds, so plugging a camera in is enough.
"""

from __future__ import annotations

import glob
import logging
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_tasks
from mediapipe.tasks.python import vision

from . import protocol
from .config import BrokerSettings, env
from .gestures import NO_GESTURE, Debouncer
from .mqttio import Service, setup_logging, stop_event

log = logging.getLogger("gestmq.detector")

MAX_READ_FAILURES = 100  # about 5 s without frames: reopen the camera
CAMERA_RETRY_S = 5


@dataclass(frozen=True)
class DetectorSettings:
    # "auto", "picamera2" (CSI), a number for OpenCV (laptop) or a device path
    camera: str
    width: int
    height: int
    camera_fps: int  # rpicam-vid frame rate; no need to exceed what MediaPipe keeps up with
    model: Path
    min_score: float
    stable_frames: int
    cooldown_s: float
    telemetry_s: float
    hand_hz: float  # landmark stream rate limit
    preview: bool  # OpenCV window with the current label, for development

    @classmethod
    def from_env(cls) -> DetectorSettings:
        return cls(
            camera=env("CAMERA", "auto"),
            width=int(env("WIDTH", "640")),
            height=int(env("HEIGHT", "480")),
            camera_fps=int(env("CAMERA_FPS", "30")),
            model=Path(env("MODEL", "models/gesture_recognizer.task")),
            min_score=float(env("MIN_SCORE", "0.55")),
            stable_frames=int(env("STABLE_FRAMES", "5")),
            cooldown_s=float(env("COOLDOWN_S", "1.0")),
            telemetry_s=float(env("TELEMETRY_S", "5")),
            hand_hz=float(env("HAND_HZ", "15")),
            preview=env("PREVIEW", "0") == "1",
        )


def resolve_camera(setting: str) -> str:
    """Pick a camera source for GESTMQ_CAMERA=auto.

    Order: a CSI module through picamera2, then the same module through the
    rpicam-vid command (a Pi 4 runs a separate Python 3.12 for MediaPipe, which
    cannot import the system's picamera2), then a USB camera by its stable udev
    name, then OpenCV index 0 (laptop). On a Pi 5, /dev/video0 is usually an
    ISP node, not a camera, which is why USB cameras are looked up by id.
    """
    if setting != "auto":
        return setting
    try:
        from picamera2 import Picamera2

        if any("usb" not in str(cam.get("Id", "")).lower() for cam in Picamera2.global_camera_info()):
            return "picamera2"
    except Exception:  # not a Pi, other Python, or libcamera trouble
        pass
    if shutil.which("rpicam-vid") and shutil.which("rpicam-hello"):
        try:
            listing = subprocess.run(["rpicam-hello", "--list-cameras"], capture_output=True,
                                     text=True, timeout=15).stdout
            if any(line.strip()[:1].isdigit() and " : " in line and "usb" not in line.lower()
                   for line in listing.splitlines()):
                return "rpicam"
        except (OSError, subprocess.SubprocessError):
            pass
    usb = sorted(glob.glob("/dev/v4l/by-id/*-video-index0"))
    if usb:
        return usb[0]
    return "0"


class RpicamStream:
    """A CSI camera through ``rpicam-vid``, raw YUV420 frames on its stdout.

    A reader thread keeps only the newest frame, so a detector slower than the
    camera always gets a fresh frame instead of a growing backlog.
    """

    def __init__(self, width: int, height: int, fps: int = 30) -> None:
        self.width, self.height = width, height
        self.frame_bytes = width * height * 3 // 2
        self._proc = subprocess.Popen(
            ["rpicam-vid", "-t", "0", "-n", "--width", str(width), "--height", str(height),
             "--framerate", str(fps), "--codec", "yuv420", "-o", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
        )
        self._latest: bytes | None = None
        self._seq = 0
        self._taken = 0
        self._cond = threading.Condition()
        self._thread = threading.Thread(target=self._reader, name="rpicam-reader", daemon=True)
        self._thread.start()

    def _reader(self) -> None:
        stream = self._proc.stdout
        while True:
            buf = bytearray()
            while len(buf) < self.frame_bytes:
                chunk = stream.read(self.frame_bytes - len(buf))
                if not chunk:
                    with self._cond:
                        self._latest = None
                        self._cond.notify_all()
                    return
                buf += chunk
            with self._cond:
                self._latest, self._seq = bytes(buf), self._seq + 1
                self._cond.notify_all()

    def read(self, timeout: float = 2.0):
        with self._cond:
            if not self._cond.wait_for(lambda: self._seq > self._taken or not self._thread.is_alive(),
                                       timeout):
                return None
            if self._latest is None:
                return None
            raw, self._taken = self._latest, self._seq
        yuv = np.frombuffer(raw, np.uint8).reshape(self.height * 3 // 2, self.width)
        return cv2.cvtColor(yuv, cv2.COLOR_YUV2BGR_I420)

    def close(self) -> None:
        self._proc.terminate()
        try:
            self._proc.wait(3)
        except subprocess.TimeoutExpired:
            self._proc.kill()


class Camera:
    """Frames as BGR arrays from picamera2, rpicam-vid or OpenCV."""

    def __init__(self, source: str, width: int, height: int, fps: int = 30) -> None:
        self.source = source
        self._picam = None
        self._cap = None
        self._rpicam = None
        if source == "rpicam":
            self._rpicam = RpicamStream(width, height, fps)
            if self._rpicam.read(timeout=10) is None:  # also lets exposure settle
                self._rpicam.close()
                raise RuntimeError("rpicam-vid delivered no frames")
        elif source == "picamera2":
            from picamera2 import Picamera2  # system package (apt python3-picamera2)

            self._picam = Picamera2()
            config = self._picam.create_video_configuration(
                main={"size": (width, height), "format": "RGB888"}  # BGR byte order
            )
            self._picam.configure(config)
            self._picam.start()
            time.sleep(2)  # let exposure and white balance settle
        else:
            if source.isdigit():
                self._cap = cv2.VideoCapture(int(source))
            else:
                self._cap = cv2.VideoCapture(source, cv2.CAP_V4L2)
            self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
            if not self._cap.isOpened():
                raise RuntimeError(f"camera {source!r} did not open")

    def read(self):
        if self._rpicam is not None:
            return self._rpicam.read()
        if self._picam is not None:
            return self._picam.capture_array()
        ok, frame = self._cap.read()
        return frame if ok else None

    def close(self) -> None:
        if self._rpicam is not None:
            self._rpicam.close()
        if self._picam is not None:
            self._picam.stop()
        if self._cap is not None:
            self._cap.release()


def build_recognizer(model: Path) -> vision.GestureRecognizer:
    if not model.is_file():
        raise SystemExit(f"model not found: {model} (download it with: make model)")
    options = vision.GestureRecognizerOptions(
        base_options=mp_tasks.BaseOptions(model_asset_path=str(model)),
        running_mode=vision.RunningMode.VIDEO,
        num_hands=1,
    )
    return vision.GestureRecognizer.create_from_options(options)


def top_gesture(result, min_score: float) -> tuple[str, float, str | None]:
    """(label, score, hand) of the best gesture; NO_GESTURE below min_score."""
    if not result.gestures:
        return NO_GESTURE, 0.0, None
    best = result.gestures[0][0]
    hand = result.handedness[0][0].category_name if result.handedness else None
    if best.score < min_score:
        return NO_GESTURE, best.score, hand
    return best.category_name or NO_GESTURE, best.score, hand


def landmarks(result) -> list[list[float]] | None:
    """21 [x, y, z] points of the first hand, rounded for the wire; None without a hand."""
    if not result.hand_landmarks:
        return None
    return [[round(p.x, 4), round(p.y, 4), round(p.z, 4)] for p in result.hand_landmarks[0]]


def cpu_temp_c() -> float | None:
    try:
        return round(int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000, 1)
    except (OSError, ValueError):
        return None  # not a Raspberry Pi


def open_camera(cfg: DetectorSettings) -> Camera | None:
    source = resolve_camera(cfg.camera)
    try:
        camera = Camera(source, cfg.width, cfg.height, cfg.camera_fps)
    except Exception as exc:
        log.warning("no camera (%s: %s), retrying in %d s", source, exc, CAMERA_RETRY_S)
        return None
    log.info("camera %s at %dx%d", source, cfg.width, cfg.height)
    return camera


def main() -> int:
    setup_logging()
    cfg = DetectorSettings.from_env()
    stop = stop_event()
    service = Service("detector", BrokerSettings.from_env())
    service.start()

    recognizer = build_recognizer(cfg.model)
    debouncer = Debouncer(cfg.stable_frames, cfg.cooldown_s)
    run, seq = protocol.new_run_id(), 0
    log.info("run %s", run)

    camera = None
    frame_no, last_hand_s, had_hand = 0, float("-inf"), False
    start_ms = time.monotonic_ns() // 1_000_000
    last_ts_ms = -1
    failures = 0
    frames, infer_s, window_start = 0, 0.0, time.monotonic()
    try:
        while not stop.is_set():
            if camera is None:
                camera = open_camera(cfg)
                if camera is None:
                    payload = protocol.encode("detector", camera=None, cpu_temp_c=cpu_temp_c())
                    service.publish(protocol.DETECTOR_TELEMETRY, payload, protocol.QOS_TELEMETRY)
                    stop.wait(CAMERA_RETRY_S)
                    continue
                failures, frames, infer_s, window_start = 0, 0, 0.0, time.monotonic()

            frame = camera.read()
            if frame is None:
                failures += 1
                if failures >= MAX_READ_FAILURES:
                    log.error("camera %s stopped delivering frames, reopening", camera.source)
                    camera.close()
                    camera = None
                else:
                    time.sleep(0.05)
                continue
            failures = 0

            mono_ns = time.monotonic_ns()
            frame = cv2.flip(frame, 1)  # mirror image: MediaPipe handedness assumes a selfie view
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            # VIDEO mode needs strictly increasing timestamps
            ts_ms = max(last_ts_ms + 1, mono_ns // 1_000_000 - start_ms)
            last_ts_ms = ts_ms
            t = time.perf_counter()
            result = recognizer.recognize_for_video(
                mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts_ms
            )
            infer_s += time.perf_counter() - t
            frames += 1

            label, score, hand = top_gesture(result, cfg.min_score)
            now_s = mono_ns / 1e9

            # landmark stream: every frame with a hand (rate limited), and a
            # "no hand" message when it disappears, then once per second
            points = landmarks(result)
            interval = 1.0 / cfg.hand_hz if points is not None else 1.0
            if now_s - last_hand_s >= interval or (points is None and had_hand):
                frame_no += 1
                last_hand_s, had_hand = now_s, points is not None
                height, width = frame.shape[:2]
                payload = protocol.encode(
                    "detector",
                    run=run,
                    frame=frame_no,
                    mono_ns=mono_ns,
                    w=width,
                    h=height,
                    hand=hand,
                    gesture=label if points is not None else None,
                    score=round(score, 2),
                    lm=points,
                )
                service.publish(protocol.HAND, payload, protocol.QOS_STREAM)

            fired = debouncer.update(label, now_s)
            if fired:
                seq += 1
                payload = protocol.encode(
                    "detector",
                    run=run,
                    seq=seq,
                    gesture=fired,
                    hand=hand,
                    score=round(score, 2),
                    mono_ns=mono_ns,
                )
                service.publish(protocol.GESTURE, payload, protocol.QOS_EVENT)
                log.info("gesture %s (score %.2f, seq %d)", fired, score, seq)

            if cfg.preview:
                cv2.putText(frame, f"{label} {score:.2f}", (10, 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 0), 2)
                cv2.imshow("GestMQ detector (q quits)", frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

            now = time.monotonic()
            if now - window_start >= cfg.telemetry_s:
                payload = protocol.encode(
                    "detector",
                    camera=camera.source,
                    fps=round(frames / (now - window_start), 1),
                    infer_ms=round(1000 * infer_s / max(frames, 1), 1),
                    cpu_temp_c=cpu_temp_c(),
                )
                service.publish(protocol.DETECTOR_TELEMETRY, payload, protocol.QOS_TELEMETRY)
                frames, infer_s, window_start = 0, 0.0, now
    finally:
        if camera is not None:
            camera.close()
        recognizer.close()
        service.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
