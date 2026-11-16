"""
apexserver.py - Socket.IO hub (default port 7770).
  camera -> server -> analyzer, analyzer -> server -> BUZZER (+ viewer).
  Also detects CAMERA DISCONNECTION (no frames for DISCONNECT_SECONDS).

ONE COMMON BUZZER: 1s ON / 1s OFF while ANY alert is active.
winsound only exists on Windows; elsewhere (Docker) the buzzer is printed.

Install:  pip install flask flask-socketio simple-websocket
Run:      python apexserver.py
"""
import os
import time
import threading
from flask import Flask, request
from flask_socketio import SocketIO, emit, join_room

try:
    import winsound
except ImportError:
    winsound = None

PORT = int(os.getenv("PORT", "6660"))
EVENT_VIDEO_FRAME = "apex_video_frame"
EVENT_RESULT = "apex_result"
DISCONNECT_SECONDS = 3
ALERT_TTL = 2.0                      # alert stays active this long after last report
BUZZER_FREQUENCY = 1600
BUZZER_ON, BUZZER_OFF, CHUNK_MS = 1.0, 1.0, 50

app = Flask(__name__)
sio = SocketIO(app, cors_allowed_origins="*", max_http_buffer_size=20_000_000)
analyzers = set()
busy = {"on": False, "t": 0.0}
state = {"last_frame": 0.0, "camera_seen": False}
alerts_seen = {}                     # alert text -> last time reported
lock = threading.Lock()


def active_alerts():
    now = time.time()
    with lock:
        return [a for a, t in alerts_seen.items() if now - t <= ALERT_TTL]


def report(alerts):
    now = time.time()
    with lock:
        for a in alerts:
            if a not in alerts_seen or now - alerts_seen[a] > ALERT_TTL:
                print("[server] ALERT:", a)
            alerts_seen[a] = now


# ---------- common buzzer ----------
def beep(ms):
    if winsound:
        winsound.Beep(BUZZER_FREQUENCY, ms)
    else:
        time.sleep(ms / 1000)


def buzzer_worker():
    print("[server] COMMON BUZZER READY", "(winsound)" if winsound else "(print only)")
    while True:
        if not active_alerts():
            time.sleep(0.02)
            continue
        if not winsound:
            print("[server] BUZZER ON:", active_alerts())
        t0 = time.monotonic()
        while active_alerts() and time.monotonic() - t0 < BUZZER_ON:
            try:
                beep(CHUNK_MS)
            except Exception as e:
                print("[server] buzzer error:", e)
                time.sleep(0.1)
                break
        t0 = time.monotonic()
        while active_alerts() and time.monotonic() - t0 < BUZZER_OFF:
            time.sleep(0.02)


def watchdog():
    """Camera disconnected = no frames for DISCONNECT_SECONDS."""
    while True:
        time.sleep(0.5)
        if state["camera_seen"] and time.time() - state["last_frame"] >= DISCONNECT_SECONDS:
            report(["Camera disconnected"])
            sio.emit("apex_view_result", {"results": [], "alerts": ["Camera disconnected"]}, to="viewer")


threading.Thread(target=buzzer_worker, daemon=True).start()
threading.Thread(target=watchdog, daemon=True).start()


# ---------- socket events ----------
@sio.on("register")
def register(role):
    if role == "viewer":
        join_room("viewer")
        print("[server] viewer connected")
    elif role == "analyzer":
        join_room("analyzer")
        analyzers.add(request.sid)
        busy["on"] = False
        print("[server] analyzer connected")
    else:
        print("[server] camera connected")


@sio.on(EVENT_VIDEO_FRAME)                       # camera -> analyzer
def video_frame(data):
    state["last_frame"] = time.time()
    state["camera_seen"] = True
    emit("apex_view_frame", data, to="viewer")
    if not analyzers:
        return
    if busy["on"] and time.time() - busy["t"] < 3:
        return
    busy["on"], busy["t"] = True, time.time()
    emit("apex_analyze", data, to="analyzer")


@sio.on(EVENT_RESULT)                            # analyzer -> buzzer
def result(data):
    busy["on"] = False
    emit("apex_view_result", data, to="viewer")
    report(data["alerts"])
    print(f"[server] people={data.get('people', 0)} | alerts: {data['alerts']}")


@sio.on("disconnect")
def disconnect():
    analyzers.discard(request.sid)


if __name__ == "__main__":
    print(f"[server] http://127.0.0.1:{PORT}")
    sio.run(app, host="0.0.0.0", port=PORT, allow_unsafe_werkzeug=True)
