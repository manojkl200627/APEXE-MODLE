import os
import sys
import threading
import cv2
import numpy as np
import socketio

SERVER = "http://127.0.0.1:8000"
sio = socketio.Client(reconnection=True)

# Shared thread-safe state
_frame_lock = threading.Lock()
_latest_frame = None
_running = True
_trigger_snapshot = False


@sio.on("detection_data")
def on_detection(data):
    print("\n--- Received Detection Data ---")
    print(data.get("json_data"))

    # Save the annotated snapshot to disk instead of popping up an imshow window
    img_bytes = data.get("annotated_image")
    if img_bytes:
        np_arr = np.frombuffer(img_bytes, np.uint8)
        annotated = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
        if annotated is not None:
            cv2.imwrite("latest_snapshot_result.jpg", annotated)
            print("[Saved] Annotated snapshot saved to 'latest_snapshot_result.jpg'\n")


def terminal_listener():
    """Listens for commands in the console without blocking the video capture loop."""
    global _running, _trigger_snapshot

    print("\n[Controls]")
    print("  Type 'h' and press Enter -> Send snapshot for analysis")
    print("  Type 'q' and press Enter -> Quit program\n")

    while _running:
        try:
            cmd = sys.stdin.readline().strip().lower()
            if cmd == "h":
                _trigger_snapshot = True
            elif cmd == "q":
                _running = False
                break
        except (EOFError, KeyboardInterrupt):
            _running = False
            break


def main():
    global _latest_frame, _running, _trigger_snapshot

    sio.connect(SERVER)
    print(f"Connected to {SERVER}")

    cap = cv2.VideoCapture(0)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    # Start non-blocking terminal input thread
    t = threading.Thread(target=terminal_listener, daemon=True)
    t.start()

    try:
        while _running:
            ret, frame = cap.read()
            if not ret:
                print("Failed to read frame from camera.")
                break

            # 1. Compress and stream live feed to Socket.IO
            small_frame = cv2.resize(frame, (640, 360))
            _, jpg_stream = cv2.imencode(".jpg", small_frame, [cv2.IMWRITE_JPEG_QUALITY, 60])
            sio.emit("video_frame_seed", jpg_stream.tobytes())

            # 2. Check if user typed 'h' in terminal
            if _trigger_snapshot:
                _trigger_snapshot = False
                print("[Action] Sending snapshot for analysis...")
                _, jpg_snap = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
                sio.emit("capture_snapshot_seed", jpg_snap.tobytes())

    finally:
        _running = False
        cap.release()
        if sio.connected:
            sio.disconnect()
        print("[Exited] Camera closed and disconnected.")


if __name__ == "__main__":
    main()