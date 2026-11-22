"""Camera + MediaPipe GestureRecognizer, publishing gesture events over MQTT.

Runs on the Raspberry Pi (USB camera through OpenCV, or a CSI module through
picamera2) and on a laptop with a built-in camera for development:

    python -m gestmq.detector
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_tasks
from mediapipe.tasks.python import vision

from . import protocol
from .config import BrokerSettings, env
from .gestures import NO_GESTURE, Debouncer
from .mqttio import Service, setup_logging, stop_event

log = logging.getLogger("gestmq.detector")

MAX_READ_FAILURES = 100  # about 5 s without frames: exit and let systemd restart us


@dataclass(frozen=True)
class DetectorSettings:
    camera: str  # "0", "1", ... for OpenCV (USB/V4L2, laptop) or "picamera2" (CSI)
    width: int
    height: int
    model: Path
    min_score: float
    stable_frames: int
    cooldown_s: float
    telemetry_s: float
    preview: bool  # OpenCV window with the current label, for development

    @classmethod
    def from_env(cls) -> DetectorSettings:
        return cls(
            camera=env("CAMERA", "0"),
            width=int(env("WIDTH", "640")),
            height=int(env("HEIGHT", "480")),
            model=Path(env("MODEL", "models/gesture_recognizer.task")),
            min_score=float(env("MIN_SCORE", "0.6")),
            stable_frames=int(env("STABLE_FRAMES", "5")),
            cooldown_s=float(env("COOLDOWN_S", "1.0")),
            telemetry_s=float(env("TELEMETRY_S", "5")),
            preview=env("PREVIEW", "0") == "1",
        )


class Camera:
    """Frames as BGR arrays from OpenCV or picamera2."""

    def __init__(self, source: str, width: int, height: int) -> None:
        self._picam = None
        self._cap = None
        if source == "picamera2":
            from picamera2 import Picamera2  # system package (apt), see README

            self._picam = Picamera2()
            config = self._picam.create_video_configuration(
                main={"size": (width, height), "format": "RGB888"}  # BGR byte order
            )
            self._picam.configure(config)
            self._picam.start()
        else:
            self._cap = cv2.VideoCapture(int(source) if source.isdigit() else source)
            self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
            if not self._cap.isOpened():
                raise RuntimeError(f"camera {source!r} did not open")

    def read(self):
        if self._picam is not None:
            return self._picam.capture_array()
        ok, frame = self._cap.read()
        return frame if ok else None

    def close(self) -> None:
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


def cpu_temp_c() -> float | None:
    try:
        return round(int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000, 1)
    except (OSError, ValueError):
        return None  # not a Raspberry Pi


def main() -> int:
    setup_logging()
    cfg = DetectorSettings.from_env()
    stop = stop_event()
    service = Service("detector", BrokerSettings.from_env())
    service.start()

    recognizer = build_recognizer(cfg.model)
    camera = Camera(cfg.camera, cfg.width, cfg.height)
    debouncer = Debouncer(cfg.stable_frames, cfg.cooldown_s)
    run, seq = protocol.new_run_id(), 0
    log.info("camera %s at %dx%d, run %s", cfg.camera, cfg.width, cfg.height, run)

    start_ms = time.monotonic_ns() // 1_000_000
    last_ts_ms = -1
    failures = 0
    frames, infer_s, window_start = 0, 0.0, time.monotonic()
    try:
        while not stop.is_set():
            frame = camera.read()
            if frame is None:
                failures += 1
                if failures >= MAX_READ_FAILURES:
                    log.error("camera stopped delivering frames")
                    return 1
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
            fired = debouncer.update(label, mono_ns / 1e9)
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
                    fps=round(frames / (now - window_start), 1),
                    infer_ms=round(1000 * infer_s / max(frames, 1), 1),
                    cpu_temp_c=cpu_temp_c(),
                )
                service.publish(protocol.DETECTOR_TELEMETRY, payload, protocol.QOS_TELEMETRY)
                frames, infer_s, window_start = 0, 0.0, now
    finally:
        camera.close()
        recognizer.close()
        service.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
