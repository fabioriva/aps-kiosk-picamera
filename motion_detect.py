#!/usr/bin/python3

import argparse
import time
from dataclasses import dataclass

import numpy as np

FRAME_SIZE = (320, 240)
DEFAULT_ROI = (64, 48, 192, 144)
DEFAULT_THRESHOLD = 3.0
DEFAULT_QUIET_SECONDS = 3
SAMPLE_INTERVAL = 0.2
PIXEL_DELTA = 20
CONFIRM_SAMPLES = 2


@dataclass(frozen=True)
class MotionSample:
    score: float
    state: str
    changed: bool


class MotionDetector:
    def __init__(self, roi=DEFAULT_ROI, threshold=DEFAULT_THRESHOLD, quiet_seconds=DEFAULT_QUIET_SECONDS):
        x, y, width, height = roi
        self.region = np.s_[y:y + height, x:x + width]
        self.threshold = threshold
        self.quiet_seconds = quiet_seconds
        self.previous = None
        self.moving = False
        self.consecutive_hits = 0
        self.last_hit = 0.0

    def update(self, frame, now):
        current = frame[self.region].astype(np.int16)
        previous = self.previous
        self.previous = current
        if previous is None:
            return None

        delta = np.abs(current - previous)
        score = 100 * np.count_nonzero(delta >= PIXEL_DELTA) / delta.size
        if score >= self.threshold:
            self.consecutive_hits += 1
            self.last_hit = now
        else:
            self.consecutive_hits = 0

        moving = self.consecutive_hits >= CONFIRM_SAMPLES or (
            self.moving and now - self.last_hit < self.quiet_seconds
        )
        changed = moving != self.moving
        self.moving = moving
        return MotionSample(score, "motion" if moving else "idle", changed)


def parse_args():
    parser = argparse.ArgumentParser(description="Measure motion with the Pi Camera.")
    parser.add_argument("--roi", type=int, nargs=4, metavar=("X", "Y", "WIDTH", "HEIGHT"),
                        default=DEFAULT_ROI, help="Region in pixels on the 320x240 image")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD,
                        help="Percentage of changed pixels to trigger motion (default: %(default)s)")
    parser.add_argument("--quiet-seconds", type=int, default=DEFAULT_QUIET_SECONDS,
                        help="Seconds without motion before returning to idle (default: %(default)s)")
    args = parser.parse_args()

    x, y, width, height = args.roi
    if x < 0 or y < 0 or width < 1 or height < 1 or x + width > FRAME_SIZE[0] or y + height > FRAME_SIZE[1]:
        parser.error("--roi must be inside the 320x240 image and have a positive width and height")
    if not 0 < args.threshold <= 100:
        parser.error("--threshold must be greater than 0 and at most 100")
    if args.quiet_seconds < 1:
        parser.error("--quiet-seconds must be at least 1")
    return args


def detect(camera, detector):
    detector.update(camera.capture_array("lores"), time.monotonic())
    while True:
        time.sleep(SAMPLE_INTERVAL)
        sample = detector.update(camera.capture_array("lores"), time.monotonic())
        transition = " transition" if sample.changed else ""
        print(f"score={sample.score:.2f}% state={sample.state}{transition}", flush=True)


def main():
    args = parse_args()
    from libcamera import controls
    from picamera2 import Picamera2

    detector = MotionDetector(args.roi, args.threshold, args.quiet_seconds)
    try:
        with Picamera2() as camera:
            camera.configure(camera.create_video_configuration(
                main={"size": (640, 480)},
                lores={"size": FRAME_SIZE, "format": "YUV420"},
            ))
            if "AfMode" in camera.camera_controls:
                camera.set_controls({"AfMode": controls.AfModeEnum.Continuous})
            camera.start()
            print(f"roi={tuple(args.roi)} threshold={args.threshold:g}% quiet={args.quiet_seconds}s", flush=True)
            time.sleep(2)
            detect(camera, detector)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
