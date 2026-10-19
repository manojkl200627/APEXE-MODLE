"""
PART 2 - model2 (snapshot analyzer)

* Listens for snapshots sent by model1.
* Runs the thorough analysis (objects, persons, vehicles, plates, cards).
* Sends the JSON result AND the annotated snapshot back to the server.

Socket.IO events used by this file:
    model1_snapshot   (received)  {"snapshot_id": str, "image": jpeg bytes}
    model2_result     (sent)      {"snapshot_id": str, "data": {...json...},
                                   "image": annotated jpeg bytes}
"""
import json
import os
import queue
import re
import time
from collections import Counter

import cv2
import numpy as np
import socketio

# ----------------------------- SETTINGS ---------------------------------
SERVER = os.getenv("SERVER", "http://127.0.0.1:8880")

# Socket.IO event names
EVENT_SNAPSHOT_IN = "model1_snapshot"     # comes from model1 (camera)
EVENT_RESULT_OUT = "model2_result"        # goes to the server

SAVE_LOCAL = True                         # also save files into SNAP_DIR
SNAP_DIR = "snapshots"
RESULT_QUALITY = 85                       # JPEG quality of the annotated image sent back

VEHICLE_MODEL = "yolov8s.pt"
PLATE_OCR_CONF = 0.25
CARD_OCR_CONF = 0.30
CARD_FALLBACK_FULL_FRAME = True

SNAP_IMGSZ = 960
SNAP_PLATE_IMGSZ = 1280
SNAP_OBJECT_CONF = 0.25
SNAP_PLATE_CONF = 0.25
FONT = cv2.FONT_HERSHEY_SIMPLEX

COL_PERSON = (0, 165, 255)
COL_VEHICLE = (0, 255, 0)
COL_PLATE = (255, 0, 0)
COL_CARD = (0, 255, 255)
COL_OTHER = (170, 170, 170)

VEHICLES = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}
ALNUM = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

TO_DIGIT = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1",
            "Z": "2", "S": "5", "G": "6", "B": "8"}
TO_LETTER = {"0": "O", "1": "I", "2": "Z", "4": "A",
             "5": "S", "6": "G", "8": "B"}

PLATE_TEMPLATES = {9: "LLDDLDDDD", 10: "LLDDLLDDDD", 11: "LLDDLLLDDDD"}
INDIAN_PLATE = re.compile(r"^[A-Z]{2}\d{2}[A-Z]{1,3}\d{4}$")

vehicle_model = None
plate_model = None
reader = None


# ----------------------------- MODELS -----------------------------------
def load_models():
    global vehicle_model, plate_model, reader
    from ultralytics import YOLO
    from huggingface_hub import hf_hub_download
    import easyocr

    vehicle_model = YOLO(VEHICLE_MODEL)
    plate_path = hf_hub_download(
        repo_id="Koushim/yolov8-license-plate-detection",
        filename="best.pt",
    )
    plate_model = YOLO(plate_path)
    reader = easyocr.Reader(["en"], gpu=False)


# ----------------------------- TEXT HELPERS -----------------------------
def clean_alnum(text):
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def fix_plate(text):
    """Correct O/0, I/1 etc. by position using the Indian plate layout."""
    text = clean_alnum(text)
    template = PLATE_TEMPLATES.get(len(text))
    if template:
        out = []
        for ch, kind in zip(text, template):
            out.append(TO_LETTER.get(ch, ch) if kind == "L"
                       else TO_DIGIT.get(ch, ch))
        text = "".join(out)
    return text, bool(INDIAN_PLATE.match(text))


def to_card_number(token):
    """Turn an OCR token into a card number, or None if it is not one."""
    if len(token) < 2:
        return None
    digits = sum(c.isdigit() for c in token)
    all_digit_like = all(c.isdigit() or c in TO_DIGIT for c in token)

    if digits >= 1 and all_digit_like and digits >= len(token) / 2:
        return "".join(TO_DIGIT.get(c, c) for c in token)
    if digits == 0 and all(c in "OIL" for c in token):
        return "".join(TO_DIGIT[c] for c in token)
    if digits >= 2 and len(token) >= 4:
        return token
    return None


def enhance(img):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    return clahe.apply(gray)


def order_items(results):
    """Sort OCR pieces left-to-right (or row by row for 2-line plates)."""
    items = []
    for bbox, text, conf in results:
        xs = [p[0] for p in bbox]
        ys = [p[1] for p in bbox]
        items.append((sum(xs) / 4, sum(ys) / 4, max(ys) - min(ys), text, conf))
    if not items:
        return []
    avg_h = sum(i[2] for i in items) / len(items)
    cys = [i[1] for i in items]
    if max(cys) - min(cys) > 0.7 * avg_h:
        mid = (max(cys) + min(cys)) / 2
        items.sort(key=lambda i: (i[1] > mid, i[0]))
    else:
        items.sort(key=lambda i: i[0])
    return items


# ----------------------------- PLATE ------------------------------------
def read_plate(crop):
    """OCR a plate crop -> (text, valid_format, conf) or None."""
    if crop is None or crop.size == 0:
        return None
    h, w = crop.shape[:2]
    scale = min(4.0, max(1.0, 120.0 / h))
    big = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    gray = enhance(big)
    _, otsu = cv2.threshold(cv2.GaussianBlur(gray, (3, 3), 0), 0, 255,
                            cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    best = None
    for variant in (gray, otsu):
        res = reader.readtext(variant, allowlist=ALNUM, paragraph=False)
        items = order_items(res)
        if not items:
            continue
        raw = "".join(i[3] for i in items)
        conf = sum(i[4] for i in items) / len(items)
        text, valid = fix_plate(raw)
        if conf < PLATE_OCR_CONF or len(text) < 4:
            continue
        score = conf + (1.0 if valid else 0.0)
        if best is None or score > best[0]:
            best = (score, text, valid, conf)
    return None if best is None else best[1:]


# ----------------------------- CARD -------------------------------------
def inside(cx, cy, boxes):
    return any(x1 <= cx <= x2 and y1 <= cy <= y2 for x1, y1, x2, y2 in boxes)


def _same_box(a, b, thresh=0.7):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = ((a[2] - a[0]) * (a[3] - a[1]) +
             (b[2] - b[0]) * (b[3] - b[1]) - inter)
    return union > 0 and inter / union > thresh


def find_card_rois(frame, avoid):
    """Find card-shaped rectangles (aspect ratio about 1.2 - 2.2)."""
    h, w = frame.shape[:2]
    gray = cv2.GaussianBlur(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    edges = cv2.Canny(gray, 50, 150)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=2)
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

    rois = []
    for c in contours:
        area = cv2.contourArea(c)
        if area < 0.03 * w * h or area > 0.8 * w * h:
            continue
        approx = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
        if len(approx) != 4 or not cv2.isContourConvex(approx):
            continue
        x, y, bw, bh = cv2.boundingRect(approx)
        aspect = max(bw, bh) / max(1, min(bw, bh))
        if not 1.2 <= aspect <= 2.2:
            continue
        if inside(x + bw / 2, y + bh / 2, avoid):
            continue
        rois.append((area, (x, y, x + bw, y + bh)))
    rois.sort(reverse=True)

    kept = []
    for _, box in rois:
        if all(not _same_box(box, k) for k in kept):
            kept.append(box)
    return kept[:3]


def ocr_region(frame, box, min_w=900):
    """OCR one region; returned boxes are in full-frame coordinates."""
    x1, y1, x2, y2 = box
    crop = frame[y1:y2, x1:x2]
    if crop.size == 0:
        return []
    s = min(4.0, max(1.0, min_w / crop.shape[1]))
    img = enhance(cv2.resize(crop, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC))
    out = []
    for bbox, text, conf in reader.readtext(img, allowlist=ALNUM):
        pts = [(x1 + p[0] / s, y1 + p[1] / s) for p in bbox]
        out.append((pts, text, conf))
    return out


def best_card_number(results, avoid=()):
    best = None
    for pts, text, conf in results:
        if conf < CARD_OCR_CONF:
            continue
        cx = sum(p[0] for p in pts) / 4
        cy = sum(p[1] for p in pts) / 4
        if inside(cx, cy, avoid):
            continue
        number = to_card_number(clean_alnum(text))
        if not number:
            continue
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        box = (int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys)))
        key = (len(number), conf)
        if best is None or key > best[0]:
            best = (key, number, box)
    return None if best is None else (best[1], best[2])


def box_inside(inner, outer):
    """True if the centre of `inner` lies inside `outer`."""
    cx = (inner[0] + inner[2]) / 2
    cy = (inner[1] + inner[3]) / 2
    return outer[0] <= cx <= outer[2] and outer[1] <= cy <= outer[3]


def read_all_cards(frame, avoid):
    """Every card in the frame: QR codes, card-shaped rectangles, last-resort text."""
    h, w = frame.shape[:2]
    cards, seen = [], set()

    def add(number, box, source):
        if number and number not in seen:
            seen.add(number)
            cards.append({"number": number, "box": tuple(int(v) for v in box),
                          "source": source})

    try:
        ok, infos, pts, _ = cv2.QRCodeDetector().detectAndDecodeMulti(frame)
        if ok and pts is not None:
            for info, p in zip(infos, pts):
                if info:
                    p = p.reshape(-1, 2)
                    add(info.strip().upper(),
                        (p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max()),
                        "QR code")
    except Exception:
        pass

    for roi in find_card_rois(frame, avoid):
        found = best_card_number(ocr_region(frame, roi))
        if found:
            add(found[0], roi, "card text")

    if not cards and CARD_FALLBACK_FULL_FRAME:
        found = best_card_number(ocr_region(frame, (0, 0, w, h), min_w=w), avoid)
        if found:
            add(found[0], found[1], "text in frame")
    return cards


# ----------------------------- SNAPSHOT ANALYSIS ------------------------
def analyze_snapshot(frame):
    """Thorough analysis of ONE frame. Returns a plain dict."""
    h, w = frame.shape[:2]
    t0 = time.time()

    res = vehicle_model.predict(frame, conf=SNAP_OBJECT_CONF, imgsz=SNAP_IMGSZ,
                                device="cpu", agnostic_nms=True, verbose=False)[0]
    persons, vehicles, objects = [], [], []
    for b in res.boxes:
        cls = int(b.cls[0])
        item = {"box": tuple(map(int, b.xyxy[0].tolist())),
                "conf": round(float(b.conf[0]), 2)}
        if cls == 0:
            persons.append(item)
        elif cls in VEHICLES:
            item["type"] = VEHICLES[cls]
            vehicles.append(item)
        else:
            item["name"] = res.names[cls]
            objects.append(item)
    for group in (persons, vehicles):
        group.sort(key=lambda i: i["box"][0])
        for n, item in enumerate(group, 1):
            item["id"] = n

    pr = plate_model.predict(frame, conf=SNAP_PLATE_CONF, imgsz=SNAP_PLATE_IMGSZ,
                             device="cpu", verbose=False)[0]
    plates = []
    for b in pr.boxes:
        x1, y1, x2, y2 = map(int, b.xyxy[0].tolist())
        pad = 8
        x1, y1 = max(0, x1 - pad), max(0, y1 - pad)
        x2, y2 = min(w, x2 + pad), min(h, y2 + pad)
        if x2 <= x1 or y2 <= y1:
            continue
        item = {"box": (x1, y1, x2, y2), "conf": round(float(b.conf[0]), 2),
                "text": None, "valid_format": False, "vehicle_id": None}
        result = read_plate(frame[y1:y2, x1:x2])
        if result:
            item["text"], item["valid_format"] = result[0], result[1]
            item["ocr_conf"] = round(float(result[2]), 2)
        for v in vehicles:
            if box_inside(item["box"], v["box"]):
                item["vehicle_id"] = v["id"]
                break
        plates.append(item)
    plates.sort(key=lambda i: i["box"][0])

    cards = read_all_cards(frame, [p["box"] for p in plates])
    for c in cards:
        c["person_id"] = next((p["id"] for p in persons if box_inside(c["box"], p["box"])), None)

    return {
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "image_size": [w, h],
        "persons": persons,
        "vehicles": vehicles,
        "plates": plates,
        "cards": cards,
        "other_objects": objects,
        "other_object_counts": dict(Counter(o["name"] for o in objects)),
        "analysis_seconds": round(time.time() - t0, 1),
    }


def summary_lines(r):
    lines = [f"SNAPSHOT  {r['time']}", ""]
    lines.append(f"Persons: {len(r['persons'])}")
    lines.append(f"Vehicles: {len(r['vehicles'])}")
    for v in r["vehicles"]:
        plate = next((p["text"] for p in r["plates"]
                      if p["vehicle_id"] == v["id"] and p["text"]), None)
        lines.append(f"  {v['type']} {v['id']}" + (f"  plate {plate}" if plate else ""))
    lines.append(f"Number plates: {len(r['plates'])}")
    for p in r["plates"]:
        if p["text"]:
            note = "" if p["valid_format"] else "  (format not recognised)"
            lines.append(f"  {p['text']}{note}")
        else:
            lines.append("  plate seen, text not readable")
    lines.append(f"Cards: {len(r['cards'])}")
    for c in r["cards"]:
        who = f", person {c['person_id']}" if c["person_id"] else ""
        lines.append(f"  {c['number']}  ({c['source']}{who})")
    counts = r["other_object_counts"]
    lines.append(f"Other objects: {sum(counts.values())}")
    for name, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        lines.append(f"  {name} x{n}")
    lines.append("")
    lines.append(f"Analysed in {r['analysis_seconds']} s")
    return lines


def draw_snapshot(frame, r):
    """Annotated copy of the frame with a text summary panel on the right."""
    img = frame.copy()

    def draw(box, color, label):
        x1, y1, x2, y2 = box
        cv2.rectangle(img, (x1, y1), (x2, y2), color, 2)
        cv2.putText(img, label, (x1, max(18, y1 - 6)), FONT, 0.6, color, 2)

    for o in r["other_objects"]:
        draw(o["box"], COL_OTHER, f"{o['name']} {o['conf']:.2f}")
    for p in r["persons"]:
        draw(p["box"], COL_PERSON, f"person {p['id']}")
    for v in r["vehicles"]:
        draw(v["box"], COL_VEHICLE, f"{v['type']} {v['id']}")
    for p in r["plates"]:
        draw(p["box"], COL_PLATE, p["text"] or "plate ?")
    for c in r["cards"]:
        draw(c["box"], COL_CARD, f"card {c['number']}")

    h = img.shape[0]
    panel = np.full((h, 460, 3), 30, np.uint8)
    lines = summary_lines(r)
    max_lines = max(1, (h - 20) // 24)
    if len(lines) > max_lines:
        lines = lines[:max_lines - 1] + ["..."]
    for i, line in enumerate(lines):
        if line.startswith("Persons"):
            color = COL_PERSON
        elif line.startswith("Vehicles"):
            color = COL_VEHICLE
        elif line.startswith("Number plates"):
            color = COL_PLATE
        elif line.startswith("Cards"):
            color = COL_CARD
        else:
            color = (235, 235, 235)
        cv2.putText(panel, line, (12, 28 + i * 24), FONT, 0.55, color, 1, cv2.LINE_AA)
    return np.hstack([img, panel])


def build_json(r):
    """A key appears only if something was found."""
    out = {}
    vehicle_types = [v["type"] for v in r["vehicles"]]
    plates = [p["text"] for p in r["plates"] if p["text"]]
    cards = [c["number"] for c in r["cards"]]
    objects = sorted({o["name"] for o in r["other_objects"]})
    if vehicle_types:
        out["vehicle_type"] = vehicle_types
    if plates:
        out["number_plate"] = plates
    if r["persons"]:
        out["person"] = len(r["persons"])
    if objects:
        out["object"] = objects
    if cards:
        out["card_number"] = cards
    return out


def snapshot_job(frame, snapshot_id):
    """Analyse one snapshot. Returns (json_output, annotated_image)."""
    result = analyze_snapshot(frame)
    annotated = draw_snapshot(frame, result)
    output = build_json(result)

    if SAVE_LOCAL:
        os.makedirs(SNAP_DIR, exist_ok=True)
        base = os.path.join(SNAP_DIR, f"snapshot_{snapshot_id}")
        cv2.imwrite(base + ".jpg", frame)
        cv2.imwrite(base + "_analysis.jpg", annotated)
        with open(base + ".json", "w", encoding="utf-8") as f:
            json.dump(output, f, indent=2)
    return output, annotated


# ----------------------------- SOCKET.IO --------------------------------
sio = socketio.Client(reconnection=True)
_incoming = queue.Queue(maxsize=10)     # snapshots waiting to be analysed


@sio.event
def connect():
    print("[model2] connected to", SERVER)


@sio.event
def disconnect():
    print("[model2] disconnected")


@sio.on(EVENT_SNAPSHOT_IN)
def on_snapshot(data):
    """Runs on the Socket.IO thread: just store the snapshot, analyse elsewhere."""
    try:
        _incoming.put_nowait(data)
        print(f"[model2] snapshot {data.get('snapshot_id')} received")
    except queue.Full:
        print("[model2] busy, snapshot dropped")


def main():
    print("[model2] loading models (first run downloads them)...")
    load_models()

    while not sio.connected:
        try:
            sio.connect(SERVER, wait_timeout=5)
        except Exception as error:
            print("[model2] cannot connect, retrying:", error)
            time.sleep(2)

    print("[model2] ready, waiting for snapshots (Ctrl+C to stop)")
    try:
        while True:
            try:
                data = _incoming.get(timeout=1)
            except queue.Empty:
                continue

            snapshot_id = data.get("snapshot_id") or time.strftime("%Y%m%d_%H%M%S")
            frame = cv2.imdecode(np.frombuffer(data["image"], np.uint8), cv2.IMREAD_COLOR)
            if frame is None:
                print("[model2] could not decode snapshot")
                continue

            try:
                output, annotated = snapshot_job(frame, snapshot_id)
                ok, jpg = cv2.imencode(".jpg", annotated,
                                       [cv2.IMWRITE_JPEG_QUALITY, RESULT_QUALITY])
                if not ok:
                    print("[model2] could not encode analysed image")
                    continue

                print(json.dumps(output))
                sio.emit(EVENT_RESULT_OUT, {
                    "snapshot_id": snapshot_id,
                    "data": output,
                    "image": jpg.tobytes(),
                })
                print(f"[model2] result for {snapshot_id} sent")
            except Exception as error:
                print("[model2] analysis error:", error)
    except KeyboardInterrupt:
        pass
    finally:
        if sio.connected:
            sio.disconnect()


if __name__ == "__main__":
    main()