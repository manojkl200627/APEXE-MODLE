"""
camera.py - ONLY captures the webcam and sends frames straight to the server
(model1_video_frame, automatically, SEND_FPS). No key presses needed.

Install:  pip install opencv-python "python-socketio[client]" websocket-client
Run:      python camera.py            (SERVER env var, default http://127.0.0.1:8880)
Stop:     Ctrl+C
"""
import os
import threading
import time
import cv2
import socketio

SERVER = os.getenv("SERVER", "http://127.0.0.1:7770")
EVENT_VIDEO_FRAME = "model1_video_frame"
CAM_W, CAM_H = 1280, 720
SEND_FPS = 15
SEND_WIDTH = 960
SEND_QUALITY = 70

sio = socketio.Client(reconnection=True)
_frame_lock = threading.Lock()
_latest_frame = None
_last_queued = 0.0
_stop = threading.Event()


@sio.event
def connect():
    sio.emit("register", "camera")
    print("[model2] connected to", SERVER)


@sio.event
def disconnect():
    print("[model2] disconnected")


def queue_live_frame(frame):
    global _latest_frame, _last_queued
    now = time.time()
    if now - _last_queued < 1 / SEND_FPS:
        return
    _last_queued = now
    with _frame_lock:
        _latest_frame = frame.copy()


def sender_thread():
    global _latest_frame
    while not _stop.is_set():
        try:
            if not sio.connected:
                sio.connect(SERVER, wait_timeout=5)

            with _frame_lock:
                frame = _latest_frame
                _latest_frame = None
            if frame is not None:
                h, w = frame.shape[:2]
                if w > SEND_WIDTH:
                    frame = cv2.resize(frame, (SEND_WIDTH, int(h * SEND_WIDTH / w)), interpolation=cv2.INTER_AREA)
                ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, SEND_QUALITY])
                if ok:
                    sio.emit(EVENT_VIDEO_FRAME, jpg.tobytes())

            time.sleep(0.005)
        except Exception as error:
            print("[model2] connection/send error:", error)
            if sio.connected:
                sio.disconnect()
            time.sleep(2)


def open_camera():
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    if not cap.isOpened():
        cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        raise RuntimeError("Cannot open webcam")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAM_W)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAM_H)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


_current_frame = None
_current_lock = threading.Lock()


def camera_thread(cap):
    global _current_frame
    while not _stop.is_set():
        ok, frame = cap.read()
        if not ok:
            print("[model2] camera read failed, stopping")
            _stop.set()
            break
        with _current_lock:
            _current_frame = frame
        queue_live_frame(frame)


def main():
    cap = open_camera()
    threading.Thread(target=sender_thread, daemon=True).start()
    threading.Thread(target=camera_thread, args=(cap,), daemon=True).start()

    print("[model2] camera running (no window), sending frames directly. Ctrl+C to quit.")
    try:
        while not _stop.is_set():
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        _stop.set()
        time.sleep(0.2)
        cap.release()
        if sio.connected:
            sio.disconnect()


if __name__ == "__main__":
    main()