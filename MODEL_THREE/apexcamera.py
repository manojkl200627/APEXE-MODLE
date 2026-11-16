"""
apexcamera.py - ONLY captures the webcam and sends frames to the server.
If the camera fails, it stops sending (server detects "camera disconnected")
and keeps trying to reopen it.

Install:  pip install opencv-python "python-socketio[client]" websocket-client
Run:      python apexcamera.py        (SERVER env var, default http://127.0.0.1:7770)
Stop:     Ctrl+C
"""
import os
import time
import cv2
import socketio

SERVER = os.getenv("SERVER", "http://127.0.0.1:6660")
CAMERA_INDEX = int(os.getenv("CAMERA_INDEX", "0"))
EVENT_VIDEO_FRAME = "apex_video_frame"
FRAME_W, FRAME_H = 640, 480
SEND_FPS = 15
QUALITY = 70

sio = socketio.Client(reconnection=True)


@sio.event
def connect():
    sio.emit("register", "camera")
    print("[camera] connected to", SERVER)


@sio.event
def disconnect():
    print("[camera] disconnected from server")


def open_camera():
    cap = cv2.VideoCapture(CAMERA_INDEX, cv2.CAP_DSHOW)
    if not cap.isOpened():
        cap = cv2.VideoCapture(CAMERA_INDEX)
    if not cap.isOpened():
        return None
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_W)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_H)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


def main():
    cap, last = None, 0.0
    try:
        while True:
            if not sio.connected:
                try:
                    sio.connect(SERVER, wait_timeout=5)
                except Exception as e:
                    print("[camera] server not reachable:", e)
                    time.sleep(2)
                    continue

            if cap is None:
                cap = open_camera()
                if cap is None:
                    print("[camera] cannot open webcam, retrying...")
                    time.sleep(2)
                    continue
                print("[camera] webcam opened")

            ok, frame = cap.read()
            if not ok or frame is None:
                print("[camera] read failed, releasing camera")
                cap.release()
                cap = None
                time.sleep(1)
                continue

            now = time.time()
            if now - last < 1 / SEND_FPS:
                continue
            last = now
            frame = cv2.resize(frame, (FRAME_W, FRAME_H))
            ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, QUALITY])
            if ok:
                sio.emit(EVENT_VIDEO_FRAME, jpg.tobytes())
    except KeyboardInterrupt:
        pass
    finally:
        if cap is not None:
            cap.release()
        if sio.connected:
            sio.disconnect()


if __name__ == "__main__":
    main()
