"""
PART 1 - model1 (camera client, headless)

* No camera window is shown.
* Streams live camera frames to the server all the time.
* Commands are typed in the TERMINAL (then press Enter):
      h  -> send the current full-quality frame as a snapshot
      q  -> quit

Socket.IO events used by this file:
    model1_video_frame   (sent)  live JPEG bytes
    model1_snapshot      (sent)  {"snapshot_id": str, "image": jpeg bytes}
"""
import os
import queue
import threading
import time

import cv2
import socketio

# ----------------------------- SETTINGS ---------------------------------
SERVER = os.getenv("SERVER", "http://127.0.0.1:8880")

# Socket.IO event names (model1 = camera part)
EVENT_VIDEO_FRAME = "model1_video_frame"
EVENT_SNAPSHOT = "model1_snapshot"

CAM_W, CAM_H = 1280, 720
SEND_FPS = 15
SEND_WIDTH = 960            # live frames are resized to this width
SEND_QUALITY = 70           # live JPEG quality
SNAPSHOT_QUALITY = 95       # snapshot JPEG quality (full resolution, for analysis)

# ----------------------------- SENDER -----------------------------------
sio = socketio.Client(reconnection=True)

_frame_lock = threading.Lock()
_latest_frame = None                      # newest live frame (older ones are dropped)
_last_queued = 0.0
_snapshot_queue = queue.Queue(maxsize=5)  # snapshots waiting to be sent
_stop = threading.Event()


@sio.event
def connect():
    print("[model1] connected to", SERVER)


@sio.event
def disconnect():
    print("[model1] disconnected")


def queue_live_frame(frame):
    """Keep only the newest frame, limited to SEND_FPS."""
    global _latest_frame, _last_queued
    now = time.time()
    if now - _last_queued < 1 / SEND_FPS:
        return
    _last_queued = now
    with _frame_lock:
        _latest_frame = frame.copy()


def queue_snapshot(frame):
    """Queue one full-resolution frame to send as a snapshot."""
    ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, SNAPSHOT_QUALITY])
    if not ok:
        print("[model1] snapshot encode failed")
        return None
    snapshot_id = time.strftime("%Y%m%d_%H%M%S")
    try:
        _snapshot_queue.put_nowait({"snapshot_id": snapshot_id, "image": jpg.tobytes()})
    except queue.Full:
        print("[model1] snapshot queue full, try again in a moment")
        return None
    return snapshot_id


def sender_thread():
    """Background thread: connects, sends snapshots first, then live frames."""
    global _latest_frame
    while not _stop.is_set():
        try:
            if not sio.connected:
                sio.connect(SERVER, wait_timeout=5)

            # 1. snapshots (priority)
            while True:
                try:
                    snap = _snapshot_queue.get_nowait()
                except queue.Empty:
                    break
                sio.emit(EVENT_SNAPSHOT, snap)
                print(f"[model1] snapshot {snap['snapshot_id']} sent "
                      f"({len(snap['image']) // 1024} KB)")

            # 2. live frame
            with _frame_lock:
                frame = _latest_frame
                _latest_frame = None
            if frame is not None:
                h, w = frame.shape[:2]
                if w > SEND_WIDTH:
                    frame = cv2.resize(frame, (SEND_WIDTH, int(h * SEND_WIDTH / w)),
                                       interpolation=cv2.INTER_AREA)
                ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, SEND_QUALITY])
                if ok:
                    sio.emit(EVENT_VIDEO_FRAME, jpg.tobytes())

            time.sleep(0.005)

        except Exception as error:
            print("[model1] connection/send error:", error)
            if sio.connected:
                sio.disconnect()
            time.sleep(2)


# ----------------------------- CAMERA -----------------------------------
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


_current_frame = None                     # newest untouched frame, used for snapshots
_current_lock = threading.Lock()


def camera_thread(cap):
    """Reads the camera continuously (no window is shown)."""
    global _current_frame
    while not _stop.is_set():
        ok, frame = cap.read()
        if not ok:
            print("[model1] camera read failed, stopping")
            _stop.set()
            break
        with _current_lock:
            _current_frame = frame
        queue_live_frame(frame)


def main():
    cap = open_camera()
    threading.Thread(target=sender_thread, daemon=True).start()
    threading.Thread(target=camera_thread, args=(cap,), daemon=True).start()

    print("[model1] camera running (no window).")
    print("Type  h + Enter = send snapshot,   q + Enter = quit")

    try:
        while not _stop.is_set():
            try:
                cmd = input("> ").strip().lower()
            except EOFError:
                break

            if cmd == "q":
                break
            elif cmd == "h":
                with _current_lock:
                    frame = None if _current_frame is None else _current_frame.copy()
                if frame is None:
                    print("[model1] no camera frame yet, try again")
                elif queue_snapshot(frame):
                    print("[model1] snapshot queued")
            elif cmd:
                print("Unknown command. Use h (snapshot) or q (quit).")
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