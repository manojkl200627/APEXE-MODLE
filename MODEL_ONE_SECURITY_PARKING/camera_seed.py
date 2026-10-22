import os
import queue
import threading
import time
import cv2
import socketio

SERVER = os.getenv("SERVER", "http://127.0.0.1:8880")
EVENT_VIDEO_FRAME = "model1_video_frame"
EVENT_SNAPSHOT = "model1_snapshot"
CAM_W, CAM_H = 1280, 720
SEND_FPS = 15
SEND_WIDTH = 960
SEND_QUALITY = 70
SNAPSHOT_QUALITY = 95









sio = socketio.Client(reconnection=True)
_frame_lock = threading.Lock()
_latest_frame = None
_last_queued = 0.0
_snapshot_queue = queue.Queue(maxsize=5)
_stop = threading.Event()













@sio.event
def connect():
    print("[model1] connected to", SERVER)

@sio.event
def disconnect():
    print("[model1] disconnected")

def queue_live_frame(frame):
    global _latest_frame, _last_queued
    now = time.time()
    if now - _last_queued < 1 / SEND_FPS:
        return
    _last_queued = now
    with _frame_lock:
        _latest_frame = frame.copy()

def queue_snapshot(frame):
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
    global _latest_frame
    while not _stop.is_set():
        try:
            if not sio.connected:
                sio.connect(SERVER, wait_timeout=5)
            
            while True:
                try:
                    snap = _snapshot_queue.get_nowait()
                except queue.Empty:
                    break
                sio.emit(EVENT_SNAPSHOT, snap)
                print(f"[model1] snapshot {snap['snapshot_id']} sent ({len(snap['image']) // 1024} KB)")
            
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
            print("[model1] connection/send error:", error)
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