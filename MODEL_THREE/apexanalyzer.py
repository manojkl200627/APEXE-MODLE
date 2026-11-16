"""
apexanalyzer.py - receives frames from the server and analyzes them:
  person detection, multiple-person alert, helmet / no-helmet (RF-DETR),
  camera tampering, frozen camera.
Sends back {results, alerts, people}. No window, no buzzer (server does that).

Install:  pip install ultralytics rfdetr opencv-python numpy pillow "python-socketio[client]" websocket-client
Run:      python apexanalyzer.py        (SERVER env var, default http://127.0.0.1:7770)
Needs:    models/weights.pt  (helmet model)
"""
import os
import time
import cv2
import numpy as np
import socketio
from PIL import Image
from ultralytics import YOLO
from rfdetr import RFDETRSmall

SERVER = os.getenv("SERVER", "http://127.0.0.1:6660")

YOLO_MODEL_PATH = "yolov8n.pt"
PERSON_CONFIDENCE = 0.60
HELMET_MODEL_PATH = os.getenv("HELMET_MODEL", "models/weights.pt")
HELMET_CONFIDENCE = 0.50
HELMET_W, HELMET_H = 480, 360
# helmet model classes: 1 = Helmet, 2 = No Helmet (0 = bicycle, ignored)

TAMPER_SECONDS = 60
FROZEN_SECONDS = 10
WHITE_THRESHOLD = 240
LOW_VARIATION_THRESHOLD = 10
FROZEN_DIFF_THRESHOLD = 0.5

yolo = YOLO(YOLO_MODEL_PATH)
try:
    helmet_model = RFDETRSmall(pretrain_weights=HELMET_MODEL_PATH)
    print("helmet model loaded")
except Exception as e:
    helmet_model = None
    print("HELMET MODEL ERROR:", e)


def box_iou(a, b):
    ix1, iy1, ix2, iy2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


# ---------- camera tamper / frozen ----------
class CameraSecurity:
    def __init__(self):
        self.tamper_start = self.frozen_start = None
        self.prev = None

    def update(self, frame):
        now = time.monotonic()
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        variation = float(np.std(gray))
        suspicious = (np.mean(gray >= WHITE_THRESHOLD) > 0.95
                      or np.mean(gray <= 15) > 0.95
                      or variation < LOW_VARIATION_THRESHOLD)
        if suspicious:
            self.tamper_start = self.tamper_start or now
            tamper = now - self.tamper_start >= TAMPER_SECONDS
        else:
            self.tamper_start, tamper = None, False

        small = cv2.resize(gray, (160, 120))
        frozen = False
        if self.prev is not None:
            if float(np.mean(cv2.absdiff(small, self.prev))) < FROZEN_DIFF_THRESHOLD:
                self.frozen_start = self.frozen_start or now
                frozen = now - self.frozen_start >= FROZEN_SECONDS
            else:
                self.frozen_start = None
        self.prev = small
        return tamper, frozen


cam_sec = CameraSecurity()


# ---------- helmet ----------
def detect_helmets(frame):
    if helmet_model is None:
        return []
    h, w = frame.shape[:2]
    rgb = cv2.cvtColor(cv2.resize(frame, (HELMET_W, HELMET_H)), cv2.COLOR_BGR2RGB)
    pred = helmet_model.predict(Image.fromarray(rgb), threshold=HELMET_CONFIDENCE)
    sx, sy = w / HELMET_W, h / HELMET_H
    cands = []
    for box, conf, cid in zip(getattr(pred, "xyxy", []), getattr(pred, "confidence", []),
                              getattr(pred, "class_id", [])):
        conf, cid = float(conf), int(cid)
        if cid not in (1, 2) or conf < HELMET_CONFIDENCE:
            continue
        x1, y1, x2, y2 = map(float, box)
        b = (max(0, min(w - 1, int(x1 * sx))), max(0, min(h - 1, int(y1 * sy))),
             max(0, min(w - 1, int(x2 * sx))), max(0, min(h - 1, int(y2 * sy))))
        if b[2] > b[0] and b[3] > b[1]:
            cands.append({"box": b, "confidence": conf, "class_id": cid})
    cands.sort(key=lambda c: c["confidence"], reverse=True)
    kept = []
    for c in cands:
        if not any(box_iou(c["box"], k["box"]) > 0.5 for k in kept):
            kept.append(c)
    return kept


# ---------- detection ----------
def detect(frame):
    results, alerts = [], []

    people = 0
    for r in yolo.predict(frame, conf=PERSON_CONFIDENCE, classes=[0], verbose=False):
        if r.boxes is None:
            continue
        for b in r.boxes:
            x1, y1, x2, y2 = map(int, b.xyxy[0].tolist())
            people += 1
            results.append({"label": "person", "name": None,
                            "confidence": round(float(b.conf[0]), 2), "box": [x1, y1, x2, y2]})
    if people >= 2:
        alerts.append("Multiple people")

    helmets = detect_helmets(frame)
    for d in helmets:
        results.append({"label": "helmet" if d["class_id"] == 1 else "no helmet", "name": None,
                        "confidence": round(d["confidence"], 2), "box": list(d["box"])})
    if any(d["class_id"] == 1 for d in helmets):
        alerts.append("Helmet detected")

    tamper, frozen = cam_sec.update(frame)
    if tamper:
        alerts.append("Camera lens tampered")
    if frozen:
        alerts.append("Camera frozen")

    return results, alerts, people


# ---------- socket.io ----------
sio = socketio.Client(reconnection=True)


@sio.event
def connect():
    sio.emit("register", "analyzer")
    print("connected to", SERVER)


@sio.on("apex_analyze")
def on_analyze(jpg):
    frame = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        sio.emit("apex_result", {"results": [], "alerts": [], "people": 0})
        return
    try:
        results, alerts, people = detect(frame)
    except Exception as e:
        print("analyze error:", e)
        results, alerts, people = [], [], 0
    sio.emit("apex_result", {"results": results, "alerts": alerts, "people": people})


if __name__ == "__main__":
    sio.connect(SERVER)
    sio.wait()
