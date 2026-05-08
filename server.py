#!/usr/bin/env python3

from picamera2 import Picamera2
import asyncio
import cv2
import numpy as np
import time
import urllib.request
import websockets

import os
from dotenv import load_dotenv

# Load variables from .env file into environment
load_dotenv()
API = os.getenv("PUBLIC_API") 

clients = set()

print(API + "/motion/1")

async def register_client(ws):
    clients.add(ws)
    try:
        await ws.wait_closed()
    finally:
        clients.remove(ws)


async def camera_loop():
    # lsize = (320, 240)
    lsize = (640, 480)

    picam2 = Picamera2()
    # video_config = picam2.create_video_configuration(main={"size": lsize})
    video_config = picam2.create_video_configuration(lores={"size": lsize, "format": "YUV420"})
    picam2.configure(video_config)
    picam2.start()

    time.sleep(10)  # Allow the camera to warm up

    w, h = lsize
    prev = None
    motion = True
    no_motion = 60  # set motion = False after 60 secs without detection
    pd_threshold = 25  # pixels difference threshold
    start_time = 0

    while True:
        try:
            # cur = picam2.capture_array("lores")
            cur = picam2.capture_buffer("lores")

            # Motion detection
            cur = cur[:w * h].reshape(h, w)
            if prev is not None:
                # Measure pixels differences between current and previous frame
                mse = np.square(np.subtract(cur, prev)).mean()
                if mse > pd_threshold:
                    print("Motion detected!", mse)
                    motion = True
                    start_time = time.time()  # init start time
                    urllib.request.urlopen(API + "/motion/1").read()
                else:
                    diff = time.time() - start_time
                    if diff > no_motion and motion:
                        print("No motion detected!")
                        motion = False
                        urllib.request.urlopen(API + "/motion/0").read()
            prev = cur

            # Encode as JPEG
            ok, jpeg = cv2.imencode(".jpg", cur)
            if not ok:
                continue
            data = jpeg.tobytes()

            # Broadcast to all connected clients
            if clients:
                await asyncio.gather(
                    *[ws.send(data) for ws in list(clients)],
                    return_exceptions=True,
                )

            await asyncio.sleep(0.05)  # ~20 FPS

        except Exception as e:
            print("Exception", e)


async def main():
    # WebSocket server on ws://0.0.0.0:8765
    async with websockets.serve(register_client, "0.0.0.0", 8765, max_size=None):
        # Run camera loop forever
        await camera_loop()


if __name__ == "__main__":
    asyncio.run(main())
