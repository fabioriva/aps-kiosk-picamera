#!/usr/bin/python3

import argparse
import time

import numpy as np
from libcamera import controls
from picamera2 import Picamera2

FRAME_SIZE = (320, 240)
SAMPLE_INTERVAL = 0.2
PIXEL_DELTA = 20
CONFIRM_SAMPLES = 2


def parse_args():
    parser = argparse.ArgumentParser(description="Measure motion with the Pi Camera.")
    parser.add_argument("--roi", type=int, nargs=4, metavar=("X", "Y", "WIDTH", "HEIGHT"),
                        default=(64, 48, 192, 144), help="Region in pixels on the 320x240 image")
    parser.add_argument("--threshold", type=float, default=3.0,
                        help="Percentage of changed pixels to trigger motion (default: %(default)s)")
    parser.add_argument("--quiet-seconds", type=int, default=3,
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


def detect(camera, roi, threshold, quiet_seconds):
    x, y, width, height = roi
    region = np.s_[y:y + height, x:x + width]
    previous = camera.capture_array("lores")[region]
    moving = False
    consecutive_hits = 0
    last_hit = 0.0

    while True:
        time.sleep(SAMPLE_INTERVAL)
        current = camera.capture_array("lores")[region]
        delta = np.subtract(current, previous, dtype=np.int16)
        score = 100 * np.count_nonzero(np.abs(delta) >= PIXEL_DELTA) / delta.size
        previous = current

        now = time.monotonic()
        if score >= threshold:
            consecutive_hits += 1
            last_hit = now
        else:
            consecutive_hits = 0

        next_moving = consecutive_hits >= CONFIRM_SAMPLES or (moving and now - last_hit < quiet_seconds)
        state = "motion" if next_moving else "idle"
        transition = " transition" if next_moving != moving else ""
        print(f"score={score:.2f}% state={state}{transition}", flush=True)
        moving = next_moving


def main():
    args = parse_args()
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
            detect(camera, args.roi, args.threshold, args.quiet_seconds)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
