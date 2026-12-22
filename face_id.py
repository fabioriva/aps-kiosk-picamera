"""On-demand face identification for the kiosk prototype."""

import json
import math
import os
import re
import tempfile
import time
from pathlib import Path
from threading import Lock

import cv2
import numpy as np

FACE_SIZE = (320, 240)
FACE_WAIT_S = 3.0
SAMPLE_INTERVAL_S = 0.15
MATCH_THRESHOLD = 0.50
MATCH_MARGIN = 0.08
MAX_PROFILES = 50
USER_ID = re.compile(r"[0-9]{1,8}")


def unit_vector(vector):
    vector = np.asarray(vector, dtype=np.float32).reshape(-1)
    length = np.linalg.norm(vector)
    if vector.size != 128 or not math.isfinite(length) or length == 0:
        raise ValueError("Invalid SFace vector")
    return vector / length


class FaceIdentifier:
    def __init__(self, directory, camera):
        directory = Path(directory)
        if directory.stat().st_mode & 0o077:
            raise ValueError("The face directory must be private (chmod 700)")
        self.camera = camera
        self.store = directory / "profiles.json"
        self.lock = Lock()
        self.preview = (None, None)
        self.profiles = {}
        if self.store.exists():
            if self.store.stat().st_mode & 0o077:
                raise ValueError("profiles.json must be private (chmod 600)")
            stored = json.loads(self.store.read_text())
            if (not isinstance(stored, dict) or len(stored) > MAX_PROFILES
                    or not all(USER_ID.fullmatch(key) for key in stored)):
                raise ValueError("Invalid face profiles")
            self.profiles = {key: unit_vector(value) for key, value in stored.items()}
        cv2.setNumThreads(2)
        self.detector = cv2.FaceDetectorYN.create(
            str(directory / "face_detection_yunet_2023mar.onnx"), "", FACE_SIZE, 0.8
        )
        self.recognizer = cv2.FaceRecognizerSF.create(
            str(directory / "face_recognition_sface_2021dec.onnx"), ""
        )

    def preview_box(self, preview_id):
        active_id, box = self.preview
        return box if active_id == preview_id else None

    def capture(self, first_face_wait=0, preview_id=None):
        samples = []
        deadline = time.monotonic() + first_face_wait
        while len(samples) < 3:
            job = self.camera.capture_array("lores", wait=False)
            yuv = self.camera.wait(job, timeout=1)
            image = cv2.cvtColor(yuv, cv2.COLOR_YUV2BGR_I420)
            if (image.shape[1], image.shape[0]) != FACE_SIZE:
                image = cv2.resize(image, FACE_SIZE)
            _, faces = self.detector.detect(image)
            if preview_id:
                box = None
                if faces is not None and len(faces) == 1:
                    x, y, width, height = map(float, faces[0][:4])
                    frame_width, frame_height = FACE_SIZE
                    box = (x / frame_width, y / frame_height,
                           width / frame_width, height / frame_height)
                self.preview = (preview_id, box)
            if faces is None or len(faces) == 0:
                if samples or time.monotonic() + SAMPLE_INTERVAL_S >= deadline:
                    return "no_face", None
                time.sleep(SAMPLE_INTERVAL_S)
                continue
            if len(faces) > 1:
                return "multiple", None
            if min(faces[0][2:4]) < 64:
                return "too_far", None

            crop = self.recognizer.alignCrop(image, faces[0])
            samples.append(unit_vector(self.recognizer.feature(crop)))
            if len(samples) < 3:
                time.sleep(SAMPLE_INTERVAL_S)

        if any(float(base @ other) < MATCH_THRESHOLD
               for i, base in enumerate(samples) for other in samples[i + 1:]):
            return "unstable", None
        return None, unit_vector(np.mean(samples, axis=0))

    def save_profiles(self, profiles):
        with tempfile.NamedTemporaryFile(mode="w", dir=self.store.parent, delete=False) as file:
            temporary_path = Path(file.name)
            try:
                json.dump({key: value.tolist() for key, value in profiles.items()}, file)
                file.flush()
                os.fsync(file.fileno())
                os.replace(temporary_path, self.store)
            finally:
                temporary_path.unlink(missing_ok=True)
        self.profiles = profiles

    def remove(self, user_id):
        if not self.lock.acquire(blocking=False):
            return {"state": "busy"}
        try:
            if user_id not in self.profiles:
                return {"state": "missing"}
            profiles = self.profiles.copy()
            del profiles[user_id]
            self.save_profiles(profiles)
            return {"state": "removed"}
        finally:
            self.lock.release()

    def run(self, user_id=None, preview_id=None):
        if not self.lock.acquire(blocking=False):
            return {"state": "busy"}
        try:
            if user_id is None and not self.profiles:
                return {"state": "empty"}
            if user_id is not None:
                if user_id in self.profiles:
                    return {"state": "duplicate"}
                if len(self.profiles) >= MAX_PROFILES:
                    return {"state": "full"}
            state, vector = self.capture(FACE_WAIT_S if user_id is None else 0, preview_id)
            if state:
                return {"state": state}
            if user_id is not None:
                self.save_profiles({**self.profiles, user_id: vector})
                return {"state": "enrolled"}

            scores = sorted(((float(profile @ vector), key)
                             for key, profile in self.profiles.items()), reverse=True)
            best, identity = scores[0]
            if best < MATCH_THRESHOLD or (len(scores) > 1 and best - scores[1][0] < MATCH_MARGIN):
                return {"state": "unknown"}
            return {"state": "matched", "userId": identity}
        finally:
            self.preview = (None, None)
            self.lock.release()
