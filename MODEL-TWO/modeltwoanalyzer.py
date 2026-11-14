"""
analyzer.py - receives frames from the server, detects persons + objects,
recognizes known faces, and sends back results + alerts.

Install:  pip install ultralytics face_recognition opencv-python numpy "python-socketio[client]" websocket-client
Run:      python analyzer.py            (SERVER env var, default http://127.0.0.1:8880)

ONLY analyzes: frame in -> {results, alerts} out.
"""
import os
import cv2
import numpy as np
import face_recognition
import socketio
from ultralytics import YOLO

SERVER = os.getenv("SERVER", "http://127.0.0.1:7770")

SHARP_OBJECTS = {"knife", "scissors"}
FIGHT_IOU, FIGHT_MOTION, FIGHT_FRAMES = 0.15, 20, 3

yolo = YOLO("yolov8n.pt")
known_names, known_encodings = [], []
_prev_gray, _fight_count = None, 0


# ---------- known faces ----------
def add_known(name, rgb):
    enc = face_recognition.face_encodings(rgb)
    if not enc:
        print("no face in photo for", name)
        return
    if name in known_names:                      # replace existing
        i = known_names.index(name)
        known_names.pop(i)
        known_encodings.pop(i)
    known_names.append(name)
    known_encodings.append(enc[0])
    print("loaded", name)


def identify(crop_bgr):
    if crop_bgr.size == 0:
        return "Unknown"
    encs = face_recognition.face_encodings(cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2RGB))
    if not encs or not known_encodings:
        return "Unknown"
    d = face_recognition.face_distance(known_encodings, encs[0])
    i = int(np.argmin(d))
    return known_names[i] if d[i] < 0.5 else "Unknown"


# ---------- fight heuristic (overlap + fast motion, needs video) ----------
def _iou(a, b):
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union else 0


def _fight(frame, boxes):
    global _prev_gray, _fight_count
    gray = cv2.GaussianBlur(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (9, 9), 0)
    hit = False
    if _prev_gray is not None and _prev_gray.shape == gray.shape:
        diff = cv2.absdiff(gray, _prev_gray)
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]
                if _iou(a, b) > FIGHT_IOU:
                    x1, y1 = min(a[0], b[0]), min(a[1], b[1])
                    x2, y2 = max(a[2], b[2]), max(a[3], b[3])
                    if diff[y1:y2, x1:x2].mean() > FIGHT_MOTION:
                        hit = True
    _prev_gray = gray
    _fight_count = _fight_count + 1 if hit else 0
    return _fight_count >= FIGHT_FRAMES


# ---------- detection ----------
def detect(frame):
    results, alerts, people = [], [], []
    for b in yolo(frame, verbose=False)[0].boxes:
        x1, y1, x2, y2 = map(int, b.xyxy[0])
        x1, y1 = max(x1, 0), max(y1, 0)
        label, conf = yolo.names[int(b.cls[0])], float(b.conf[0])
        name = None
        if label == "person":
            people.append((x1, y1, x2, y2))
            name = identify(frame[y1:y2, x1:x2])
            if name == "Unknown":
                if "Unknown person" not in alerts:
                    alerts.append("Unknown person")
        elif label in SHARP_OBJECTS:
            if "Sharp object detected" not in alerts:
                alerts.append("Sharp object detected")
        results.append({"label": label, "name": name, "confidence": round(conf, 2),
                        "box": [x1, y1, x2, y2]})
    if _fight(frame, people):
        alerts.append("Don't fight")
    return results, alerts


# ---------- socket.io ----------
sio = socketio.Client(reconnection=True)


@sio.event
def connect():
    known_names.clear()
    known_encodings.clear()
    sio.emit("register", "analyzer")             # server replies with all known people
    print("connected to", SERVER)


@sio.on("add_person")
def on_add_person(d):
    img = cv2.imdecode(np.frombuffer(d["jpg"], np.uint8), cv2.IMREAD_COLOR)
    add_known(d["name"], cv2.cvtColor(img, cv2.COLOR_BGR2RGB))


@sio.on("model1_analyze")                       # live video frame (raw JPEG bytes)
def on_analyze(jpg):
    frame = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
    results, alerts = detect(frame)
    sio.emit("model1_result", {"results": results, "alerts": alerts})


if __name__ == "__main__":
    sio.connect(SERVER)
    sio.wait()