import json
import os
import re
import cv2
import numpy as np
import socketio
from ultralytics import YOLO
from huggingface_hub import hf_hub_download
import easyocr

SERVER = os.getenv("SERVER", "http://127.0.0.1:8000")
sio = socketio.Client(reconnection=True)

print("Loading models...")
vehicle_model = YOLO("yolov8s.pt")
plate_path = hf_hub_download(repo_id="Koushim/yolov8-license-plate-detection", filename="best.pt")
plate_model = YOLO(plate_path)
reader = easyocr.Reader(["en"], gpu=False)
print("Models ready.")

VEHICLES = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}


def analyze_image(frame):
    """Detects vehicles, plates, and runs OCR."""
    h, w = frame.shape[:2]
    annotated = frame.copy()
    result = {"vehicle_type": [], "number_plate": []}

    # 1. Detect Vehicles
    v_res = vehicle_model.predict(frame, conf=0.3, imgsz=640, verbose=False)[0]
    for b in v_res.boxes:
        cls_id = int(b.cls[0])
        if cls_id in VEHICLES:
            v_type = VEHICLES[cls_id]
            result["vehicle_type"].append(v_type)
            x1, y1, x2, y2 = map(int, b.xyxy[0].tolist())
            cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 255, 0), 2)
            cv2.putText(annotated, v_type, (x1, max(20, y1 - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

    # 2. Detect Number Plates & Run OCR
    p_res = plate_model.predict(frame, conf=0.25, imgsz=640, verbose=False)[0]
    for b in p_res.boxes:
        x1, y1, x2, y2 = map(int, b.xyxy[0].tolist())
        crop = frame[max(0, y1):min(h, y2), max(0, x1):min(w, x2)]
        
        if crop.size > 0:
            ocr_res = reader.readtext(crop, allowlist="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
            plate_text = "".join([item[1] for item in ocr_res]).replace(" ", "").upper()
            
            if len(plate_text) >= 4:
                result["number_plate"].append(plate_text)
                cv2.rectangle(annotated, (x1, y1), (x2, y2), (255, 0, 0), 2)
                cv2.putText(annotated, plate_text, (x1, max(20, y1 - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 0, 0), 2)

    return result, annotated


# Listen for snapshot sent by camera_client
@sio.on("capture_snapshot_seed")
def on_snapshot(frame_bytes):
    print("\n[Analyzer] Snapshot received! Processing...")
    np_arr = np.frombuffer(frame_bytes, np.uint8)
    frame = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)

    # Run detection
    data, annotated = analyze_image(frame)
    print("[Analyzer] Result:", json.dumps(data))

    # Compress annotated frame to return
    _, jpg_out = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 80])

    # Send data and snapshot back to the server
    sio.emit("detection_data", {
        "json_data": data,
        "annotated_image": jpg_out.tobytes()
    })


if __name__ == "__main__":
    sio.connect(SERVER)
    print(f"Analyzer worker connected to {SERVER}. Waiting for snapshots...")
    sio.wait()