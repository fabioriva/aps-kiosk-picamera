#!/usr/bin/python3

# Mostly copied from https://picamera.readthedocs.io/en/release-1.13/recipes2.html
# Run this script, then open http://127.0.0.1:8000 on the Raspberry Pi.
# Note: needs simplejpeg to be installed (pip3 install simplejpeg).

import argparse
import io
import json
import logging
import os
import re
import socketserver
import time
from http import server
from threading import Condition, Event, Lock, Thread

from libcamera import controls
from picamera2 import Picamera2
from picamera2.encoders import JpegEncoder
from picamera2.outputs import FileOutput

from motion_detect import FRAME_SIZE, SAMPLE_INTERVAL, MotionDetector

MOTION_MAX_AGE = 2

PAGE = """\
<html>
<head>
<title>picamera2 MJPEG streaming demo</title>
</head>
<body>
<h1>Picamera2 MJPEG Streaming</h1>
<img src="stream.mjpg" width="640" height="480" />
</body>
</html>
"""


class StreamingOutput(io.BufferedIOBase):
    def __init__(self):
        self.frame = None
        self.condition = Condition()

    def write(self, buf):
        with self.condition:
            self.frame = buf
            self.condition.notify_all()


class MotionStatus:
    def __init__(self):
        self.lock = Lock()
        self.latest = None

    def update(self, sample, now):
        with self.lock:
            self.latest = (sample, now)

    def snapshot(self):
        with self.lock:
            latest = self.latest
        if latest is None:
            return None
        sample, timestamp = latest
        if time.monotonic() - timestamp > MOTION_MAX_AGE:
            return None
        return {"state": sample.state, "score": round(sample.score, 2)}


class StreamingHandler(server.BaseHTTPRequestHandler):
    def is_local_face_request(self):
        return (self.headers.get('Host') == '127.0.0.1:8000'
                and self.headers.get('X-APS-Face') == '1')

    def send_json(self, content, status=200):
        data = json.dumps(content).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', len(data))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.path not in ('/face/recognize', '/face/enroll', '/face/remove'):
            return self.send_error(404)
        if not self.is_local_face_request():
            return self.send_error(403)

        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 <= size <= 128:
                return self.send_error(400)
            self.connection.settimeout(2)
            payload = json.loads(self.rfile.read(size)) if size else {}
        except (ValueError, OSError):
            return self.send_error(400)
        if not isinstance(payload, dict):
            return self.send_error(400)
        user_id = None
        if self.path != '/face/recognize':
            user_id = payload.get('userId')
            if not isinstance(user_id, str) or not re.fullmatch(r'[0-9]{1,8}', user_id):
                return self.send_error(400)

        outcome = {"state": "unavailable"}
        if self.server.faces is not None:
            try:
                if self.path == '/face/remove':
                    outcome = self.server.faces.remove(user_id)
                else:
                    preview_id = self.headers.get('X-APS-Face-Preview') if user_id is None else None
                    outcome = self.server.faces.run(user_id, preview_id)
            except Exception:
                logging.exception("Face identification failed")
        self.send_json(outcome, 503 if outcome["state"] == "unavailable" else 200)

    def do_GET(self):
        if self.path == '/':
            self.send_response(301)
            self.send_header('Location', '/index.html')
            self.end_headers()
        elif self.path == '/index.html':
            content = PAGE.encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html')
            self.send_header('Content-Length', len(content))
            self.end_headers()
            self.wfile.write(content)
        elif self.path == '/motion':
            snapshot = self.server.motion.snapshot()
            self.send_json(snapshot if snapshot is not None else {"state": "unavailable"},
                           200 if snapshot is not None else 503)
        elif self.path == '/face/box':
            preview_id = self.headers.get('X-APS-Face-Preview')
            if not self.is_local_face_request() or not preview_id:
                return self.send_error(403)
            box = self.server.faces.preview_box(preview_id) if self.server.faces else None
            self.send_json({"box": box})
        elif self.path == '/stream.mjpg':
            output = self.server.output
            self.send_response(200)
            self.send_header('Age', 0)
            self.send_header('Cache-Control', 'no-cache, private')
            self.send_header('Pragma', 'no-cache')
            self.send_header(
                'Content-Type', 'multipart/x-mixed-replace; boundary=FRAME')
            self.end_headers()
            try:
                while True:
                    with output.condition:
                        output.condition.wait()
                        frame = output.frame
                    self.wfile.write(b'--FRAME\r\n')
                    self.send_header('Content-Type', 'image/jpeg')
                    self.send_header('Content-Length', len(frame))
                    self.end_headers()
                    self.wfile.write(frame)
                    self.wfile.write(b'\r\n')
            except Exception as e:
                logging.warning(
                    'Removed streaming client %s: %s',
                    self.client_address, str(e))
        else:
            self.send_error(404)
            self.end_headers()


class StreamingServer(socketserver.ThreadingMixIn, server.HTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address, output):
        self.output = output
        self.motion = MotionStatus()
        self.faces = None
        super().__init__(address, StreamingHandler)


def run_motion(camera, stop, status):
    detector = MotionDetector()
    if stop.wait(2):
        return

    try:
        while not stop.is_set():
            job = camera.capture_array("lores", wait=False)
            frame = camera.wait(job, timeout=1)
            now = time.monotonic()
            sample = detector.update(frame, now)
            if sample is not None:
                status.update(sample, now)
                if sample.changed:
                    print(f"score={sample.score:.2f}% state={sample.state} transition", flush=True)
            stop.wait(SAMPLE_INTERVAL)
    except Exception:
        if not stop.is_set():
            logging.exception("Motion detection stopped")


def main():
    parser = argparse.ArgumentParser(description="Serve the Pi Camera as an MJPEG stream.")
    parser.add_argument("--host", default="127.0.0.1", help="Local IPv4 address to bind (default: %(default)s)")
    parser.add_argument("--motion", action="store_true", help="Detect motion alongside the MJPEG stream")
    parser.add_argument("--face-dir", default=os.environ.get("APS_FACE_DIR"),
                        help="Private directory with face models and profiles")
    args = parser.parse_args()
    if args.face_dir and args.host != "127.0.0.1":
        parser.error("--face-dir requires the loopback host 127.0.0.1")

    address = (args.host, 8000)
    output = StreamingOutput()
    stop = Event()
    worker = None
    with StreamingServer(address, output) as httpd, Picamera2() as camera:
        config = camera.create_video_configuration(
            main={"size": (640, 480)},
            lores={"size": FRAME_SIZE, "format": "YUV420"} if args.motion or args.face_dir else None,
        )
        camera.configure(config)
        if args.face_dir:
            try:
                from face_id import FaceIdentifier

                httpd.faces = FaceIdentifier(args.face_dir, camera)
            except Exception:
                logging.exception("Face identification is unavailable")
        if "AfMode" in camera.camera_controls:
            camera.set_controls({"AfMode": controls.AfModeEnum.Continuous})
        camera.start_recording(JpegEncoder(), FileOutput(output))
        try:
            if args.motion:
                worker = Thread(target=run_motion, args=(camera, stop, httpd.motion), name="motion-detection")
                worker.start()
            print(f"Streaming on http://{address[0]}:{address[1]}/stream.mjpg", flush=True)
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            if worker is not None and worker.is_alive():
                worker.join()
            camera.stop_recording()


if __name__ == "__main__":
    main()
