"""Live camera window with hints, for aiming the camera (make kamera).

    python -m gestmq.tools.aim --send          on the Pi: camera frames to stdout
    python -m gestmq.tools.aim                 on the laptop: frames from stdin, in a window

The picture travels through the SSH connection only: nothing is published on
MQTT or HTTP and nothing is saved. The laptop runs the same recognizer with the
same settings as the Pi, so the skeleton in the window is what the Pi would see.
"""

from __future__ import annotations

import argparse
import os
import struct
import sys
import time

import cv2
import mediapipe as mp
import numpy as np

from .. import detector

HEADER = struct.Struct("<dI")  # capture time in seconds, JPEG size
MAX_JPEG = 5_000_000
SEND_LIMIT_S = 900  # the detector is stopped meanwhile, so never forever

BURNT = 0.015  # share of white pixels that means a lamp or a window
DIM_FPS = 15  # a USB camera without enough light lengthens the exposure and slows down
SMALL, LARGE = 0.35, 0.9  # height of the hand, as a share of the picture
EDGE = 0.03
BONES = ((0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11), (11, 12),
         (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17))


def hints(frame: np.ndarray, lm: list[list[float]] | None, fps: float) -> list[str]:
    """What to change, most important first; empty when the picture is fine."""
    out = []
    if (cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) > 245).mean() > BURNT:
        out.append("Lampa albo okno w kadrze: opuść lub obróć kamerę")
    if 0 < fps < DIM_FPS:
        out.append(f"Za ciemno ({fps:.0f} klatek/s): doświetl dłoń z przodu")
    if lm is None:
        return [*out, "Nie widzę dłoni"]
    xs, ys = [p[0] for p in lm], [p[1] for p in lm]
    if max(ys) > 1 - EDGE:
        out.append("Dłoń za nisko: unieś dłoń albo pochyl kamerę w dół")
    elif min(ys) < EDGE:
        out.append("Dłoń za wysoko: opuść dłoń albo unieś kamerę")
    if min(xs) < EDGE or max(xs) > 1 - EDGE:
        out.append("Dłoń przy bocznej krawędzi: przesuń ją do środka")
    height = max(ys) - min(ys)
    if height < SMALL:
        out.append("Dłoń za mała: podejdź bliżej")
    elif height > LARGE:
        out.append("Dłoń za duża: odsuń się")
    return out


def ascii_text(text: str) -> str:
    """OpenCV's fonts have no Polish letters."""
    return text.translate(str.maketrans("ąćęłńóśźżĄĆĘŁŃÓŚŹŻ", "acelnoszzACELNOSZZ"))


def draw(frame: np.ndarray, lm: list[list[float]] | None, label: str, lines: list[str]) -> np.ndarray:
    view = cv2.resize(frame, (960, 720), interpolation=cv2.INTER_CUBIC)
    height, width = view.shape[:2]
    cv2.rectangle(view, (width // 5, height // 8), (width * 4 // 5, height * 7 // 8), (150, 150, 150), 1)
    if lm is not None:
        points = [(int(p[0] * width), int(p[1] * height)) for p in lm]
        for a, b in BONES:
            cv2.line(view, points[a], points[b], (246, 130, 59), 4, cv2.LINE_AA)
    rows = [(label, (255, 255, 255))] + [(line, (90, 200, 255)) for line in lines or []]
    if not lines:
        rows.append(("Dobrze", (120, 220, 120)))
    cv2.rectangle(view, (0, 0), (width, 18 + 34 * len(rows)), (25, 22, 20), -1)
    for i, (text, colour) in enumerate(rows):
        cv2.putText(view, ascii_text(text), (16, 34 + 34 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.8, colour, 2, cv2.LINE_AA)
    return view


def send(cfg: detector.DetectorSettings) -> int:
    camera = detector.open_camera(cfg)
    if camera is None:
        return 1
    end = time.monotonic() + SEND_LIMIT_S
    try:
        while time.monotonic() < end:
            frame = camera.read()
            if frame is None:
                return 1
            jpeg = cv2.imencode(".jpg", detector.upright_mirror(frame, cfg.rotate), [cv2.IMWRITE_JPEG_QUALITY, 92])[1]
            sys.stdout.buffer.write(HEADER.pack(time.monotonic(), len(jpeg)) + jpeg.tobytes())
            sys.stdout.buffer.flush()
    except BrokenPipeError:  # the window was closed
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    finally:
        camera.close()
    return 0


def frames(stream):
    """(capture time, BGR frame) from the bytes written by send()."""
    while len(head := stream.read(HEADER.size)) == HEADER.size:
        taken, size = HEADER.unpack(head)
        if size > MAX_JPEG:
            raise ValueError("this is not a camera stream")
        data = stream.read(size)
        frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) if len(data) == size else None
        if frame is None:
            return
        yield taken, frame


def show(cfg: detector.DetectorSettings, stream) -> int:
    title = "GestMQ: ustawianie kamery (q konczy)"
    recognizer = detector.build_recognizer(cfg.model, cfg.hand_confidence)
    start = previous = None
    fps, last_ms, told = 0.0, -1, None
    for taken, frame in frames(stream):
        start = taken if start is None else start
        if previous is not None and taken > previous:
            rate = 1 / (taken - previous)
            fps = rate if not fps else 0.9 * fps + 0.1 * rate
        previous = taken
        last_ms = max(last_ms + 1, int((taken - start) * 1000))
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        result = recognizer.recognize_for_video(image, last_ms)
        lm = detector.landmarks(result)
        label, score, _ = detector.top_gesture(result, cfg.min_score)
        lines = hints(frame, lm, fps)
        cv2.imshow(title, draw(frame, lm, f"{label} {score:.2f}" if lm else "-", lines))
        if lines != told and last_ms > 1000:
            print("  ".join(lines) or "Dobrze", flush=True)
            told = lines
        if cv2.waitKey(1) & 0xFF == ord("q") or cv2.getWindowProperty(title, cv2.WND_PROP_VISIBLE) < 1:
            break
    cv2.destroyAllWindows()
    return 0 if start is not None else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--send", action="store_true", help="on the Pi: write camera frames to stdout")
    args = parser.parse_args(argv)
    cfg = detector.DetectorSettings.from_env()
    return send(cfg) if args.send else show(cfg, sys.stdin.buffer)


if __name__ == "__main__":
    raise SystemExit(main())
