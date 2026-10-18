# import json
# import os
# import re
# import time
# from collections import Counter, deque
# from concurrent.futures import ThreadPoolExecutor

# import cv2
# import numpy as np

# AUTO_DETECT = False             
# CAM_W, CAM_H = 1280, 720        
# VEHICLE_MODEL = "yolov8s.pt"  
# VEHICLE_CONF = 0.25          
# VEHICLE_MIN_AREA = 0.01     
# VEHICLE_VOTES = 2           
# VEHICLE_TYPE_WINDOW = 8        
# PLATE_CONF = 0.35
# PLATE_OCR_CONF = 0.25
# CARD_OCR_CONF = 0.30
# CARD_EVERY_N_JOBS = 3           
# CARD_FALLBACK_FULL_FRAME = True 
# HOLD_SECONDS = 3.0              
# VOTES_NEEDED = 2                
# AI_IMGSZ = 640

# VEHICLES = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}
# ALNUM = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

# TO_DIGIT = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1",
#             "Z": "2", "S": "5", "G": "6", "B": "8"}
# TO_LETTER = {"0": "O", "1": "I", "2": "Z", "4": "A",
#              "5": "S", "6": "G", "8": "B"}

# PLATE_TEMPLATES = {9: "LLDDLDDDD", 10: "LLDDLLDDDD", 11: "LLDDLLLDDDD"}
# INDIAN_PLATE = re.compile(r"^[A-Z]{2}\d{2}[A-Z]{1,3}\d{4}$")

# vehicle_model = None
# plate_model = None
# reader = None


# def load_models():
#     global vehicle_model, plate_model, reader
#     from ultralytics import YOLO
#     from huggingface_hub import hf_hub_download
#     import easyocr

#     vehicle_model = YOLO(VEHICLE_MODEL)
#     plate_path = hf_hub_download(
#         repo_id="Koushim/yolov8-license-plate-detection",
#         filename="best.pt",
#     )
#     plate_model = YOLO(plate_path)
#     reader = easyocr.Reader(["en"], gpu=False)

# def clean_alnum(text):
#     return re.sub(r"[^A-Z0-9]", "", text.upper())


# def fix_plate(text):
#     text = clean_alnum(text)
#     template = PLATE_TEMPLATES.get(len(text))
#     if template:
#         out = []
#         for ch, kind in zip(text, template):
#             out.append(TO_LETTER.get(ch, ch) if kind == "L"
#                        else TO_DIGIT.get(ch, ch))
#         text = "".join(out)
#     return text, bool(INDIAN_PLATE.match(text))


# def to_card_number(token):
#     if len(token) < 2:
#         return None
#     digits = sum(c.isdigit() for c in token)
#     all_digit_like = all(c.isdigit() or c in TO_DIGIT for c in token)

#     if digits >= 1 and all_digit_like and digits >= len(token) / 2:
#         return "".join(TO_DIGIT.get(c, c) for c in token)
   
#     if digits == 0 and all(c in "OIL" for c in token):
#         return "".join(TO_DIGIT[c] for c in token)
    
#     if digits >= 2 and len(token) >= 4:
#         return token
#     return None


# def enhance(img):
#     gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
#     clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
#     return clahe.apply(gray)


# def order_items(results):
#     items = []
#     for bbox, text, conf in results:
#         xs = [p[0] for p in bbox]
#         ys = [p[1] for p in bbox]
#         items.append((sum(xs) / 4, sum(ys) / 4, max(ys) - min(ys), text, conf))
#     if not items:
#         return []
#     avg_h = sum(i[2] for i in items) / len(items)
#     cys = [i[1] for i in items]
#     if max(cys) - min(cys) > 0.7 * avg_h:
#         mid = (max(cys) + min(cys)) / 2
#         items.sort(key=lambda i: (i[1] > mid, i[0]))
#     else:
#         items.sort(key=lambda i: i[0])
#     return items


# def read_plate(crop):
#     if crop is None or crop.size == 0:
#         return None
#     h, w = crop.shape[:2]
#     scale = min(4.0, max(1.0, 120.0 / h))
#     big = cv2.resize(crop, None, fx=scale, fy=scale,
#                      interpolation=cv2.INTER_CUBIC)
#     gray = enhance(big)
#     _, otsu = cv2.threshold(cv2.GaussianBlur(gray, (3, 3), 0), 0, 255,
#                             cv2.THRESH_BINARY + cv2.THRESH_OTSU)

#     best = None
#     for variant in (gray, otsu):
#         res = reader.readtext(variant, allowlist=ALNUM, paragraph=False)
#         items = order_items(res)
#         if not items:
#             continue
#         raw = "".join(i[3] for i in items)
#         conf = sum(i[4] for i in items) / len(items)
#         text, valid = fix_plate(raw)
#         if conf < PLATE_OCR_CONF or len(text) < 4:
#             continue
#         score = conf + (1.0 if valid else 0.0)
#         if best is None or score > best[0]:
#             best = (score, text, valid, conf)
#     return None if best is None else best[1:]


# def inside(cx, cy, boxes):
#     return any(x1 <= cx <= x2 and y1 <= cy <= y2 for x1, y1, x2, y2 in boxes)


# def find_card_rois(frame, avoid):
#     """Find card-shaped rectangles (aspect ratio about 1.2 - 2.2)."""
#     h, w = frame.shape[:2]
#     gray = cv2.GaussianBlur(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (5, 5), 0)
#     edges = cv2.Canny(gray, 50, 150)
#     edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=2)
#     contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

#     rois = []
#     for c in contours:
#         area = cv2.contourArea(c)
#         if area < 0.03 * w * h or area > 0.8 * w * h:
#             continue
#         approx = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
#         if len(approx) != 4 or not cv2.isContourConvex(approx):
#             continue
#         x, y, bw, bh = cv2.boundingRect(approx)
#         aspect = max(bw, bh) / max(1, min(bw, bh))
#         if not 1.2 <= aspect <= 2.2:
#             continue
#         if inside(x + bw / 2, y + bh / 2, avoid):
#             continue
#         rois.append((area, (x, y, x + bw, y + bh)))
#     rois.sort(reverse=True)

#     kept = []
#     for _, box in rois:
#         if all(not _same_box(box, k) for k in kept):
#             kept.append(box)
#     return kept[:3]


# def _same_box(a, b, thresh=0.7):
#     ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
#     iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
#     inter = ix * iy
#     union = ((a[2] - a[0]) * (a[3] - a[1]) +
#              (b[2] - b[0]) * (b[3] - b[1]) - inter)
#     return union > 0 and inter / union > thresh


# def ocr_region(frame, box, min_w=900):
#     x1, y1, x2, y2 = box
#     crop = frame[y1:y2, x1:x2]
#     if crop.size == 0:
#         return []
#     s = min(4.0, max(1.0, min_w / crop.shape[1]))
#     img = enhance(cv2.resize(crop, None, fx=s, fy=s,
#                              interpolation=cv2.INTER_CUBIC))
#     out = []
#     for bbox, text, conf in reader.readtext(img, allowlist=ALNUM):
#         pts = [(x1 + p[0] / s, y1 + p[1] / s) for p in bbox]
#         out.append((pts, text, conf))
#     return out


# def best_card_number(results, avoid=()):
#     best = None  # (len, conf, number, box)
#     for pts, text, conf in results:
#         if conf < CARD_OCR_CONF:
#             continue
#         cx = sum(p[0] for p in pts) / 4
#         cy = sum(p[1] for p in pts) / 4
#         if inside(cx, cy, avoid):
#             continue
#         number = to_card_number(clean_alnum(text))
#         if not number:
#             continue
#         xs = [p[0] for p in pts]
#         ys = [p[1] for p in pts]
#         box = (int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys)))
#         key = (len(number), conf)
#         if best is None or key > best[0]:
#             best = (key, number, box)
#     return None if best is None else (best[1], best[2])


# def read_card(frame, avoid):
#     h, w = frame.shape[:2]

#     try:
#         data, points, _ = cv2.QRCodeDetector().detectAndDecode(frame)
#         if data:
#             box = (0, 0, w, h)
#             if points is not None:
#                 pts = points.reshape(-1, 2)
#                 box = (int(pts[:, 0].min()), int(pts[:, 1].min()),
#                        int(pts[:, 0].max()), int(pts[:, 1].max()))
#             return data.strip().upper(), box
#     except Exception:
#         pass

#     for roi in find_card_rois(frame, avoid):
#         found = best_card_number(ocr_region(frame, roi))
#         if found:
#             return found[0], roi

#     if CARD_FALLBACK_FULL_FRAME:
#         found = best_card_number(ocr_region(frame, (0, 0, w, h), min_w=w), avoid)
#         if found:
#             return found
#     return None


# def process_frame(frame, do_card):
#     h, w = frame.shape[:2]

#     vr = vehicle_model.predict(frame, classes=list(VEHICLES), conf=VEHICLE_CONF,
#                                imgsz=AI_IMGSZ, device="cpu", agnostic_nms=True,
#                                verbose=False)[0]
#     vehicles = []  # (box, name, conf, area)
#     for b in vr.boxes:
#         x1, y1, x2, y2 = map(int, b.xyxy[0].tolist())
#         area = (x2 - x1) * (y2 - y1)
#         if area < VEHICLE_MIN_AREA * w * h:
#             continue
#         vehicles.append(((x1, y1, x2, y2), VEHICLES[int(b.cls[0])],
#                          float(b.conf[0]), area))
#     vehicles.sort(key=lambda v: v[2] * v[3], reverse=True) 
#     vehicle_type = vehicles[0][1] if vehicles else None

#     pr = plate_model.predict(frame, conf=PLATE_CONF, imgsz=AI_IMGSZ,
#                              device="cpu", verbose=False)[0]
#     plate_boxes = []
#     plate_best = None  # (valid, conf, text)
#     for b in pr.boxes:
#         x1, y1, x2, y2 = map(int, b.xyxy[0].tolist())
#         pad = 6
#         x1, y1 = max(0, x1 - pad), max(0, y1 - pad)
#         x2, y2 = min(w, x2 + pad), min(h, y2 + pad)
#         if x2 <= x1 or y2 <= y1:
#             continue
#         plate_boxes.append((x1, y1, x2, y2))
#         result = read_plate(frame[y1:y2, x1:x2])
#         if result:
#             text, valid, conf = result
#             key = (valid, conf)
#             if plate_best is None or key > plate_best[0]:
#                 plate_best = (key, text, valid)
#     plate = None if plate_best is None else (plate_best[1], plate_best[2])

#     card = None
#     if do_card:
#         avoid = [v[0] for v in vehicles] + plate_boxes
#         card = read_card(frame, avoid)

#     return {
#         "vehicles": [(v[0], v[1], v[2]) for v in vehicles],
#         "vehicle_type": vehicle_type,
#         "plate_boxes": plate_boxes,
#         "plate": plate,       
#         "card": card,        
#         "do_card": do_card,
#     }


# SNAP_DIR = "snapshots"
# SNAP_IMGSZ = 960            
# SNAP_PLATE_IMGSZ = 1280     
# SNAP_OBJECT_CONF = 0.25
# SNAP_PLATE_CONF = 0.25
# FONT = cv2.FONT_HERSHEY_SIMPLEX

# COL_PERSON = (0, 165, 255)   
# COL_VEHICLE = (0, 255, 0)    
# COL_PLATE = (255, 0, 0)      
# COL_CARD = (0, 255, 255)     
# COL_OTHER = (170, 170, 170)  


# def box_inside(inner, outer):
#     cx = (inner[0] + inner[2]) / 2
#     cy = (inner[1] + inner[3]) / 2
#     return outer[0] <= cx <= outer[2] and outer[1] <= cy <= outer[3]


# def read_all_cards(frame, avoid):
#     h, w = frame.shape[:2]
#     cards, seen = [], set()

#     def add(number, box, source):
#         if number and number not in seen:
#             seen.add(number)
#             cards.append({"number": number, "box": tuple(int(v) for v in box),
#                           "source": source})

#     try:
#         ok, infos, pts, _ = cv2.QRCodeDetector().detectAndDecodeMulti(frame)
#         if ok and pts is not None:
#             for info, p in zip(infos, pts):
#                 if info:
#                     p = p.reshape(-1, 2)
#                     add(info.strip().upper(),
#                         (p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max()),
#                         "QR code")
#     except Exception:
#         pass

#     for roi in find_card_rois(frame, avoid):
#         found = best_card_number(ocr_region(frame, roi))
#         if found:
#             add(found[0], roi, "card text")

#     if not cards and CARD_FALLBACK_FULL_FRAME:
#         found = best_card_number(ocr_region(frame, (0, 0, w, h), min_w=w), avoid)
#         if found:
#             add(found[0], found[1], "text in frame")
#     return cards


# def analyze_snapshot(frame):
#     h, w = frame.shape[:2]
#     t0 = time.time()

#     res = vehicle_model.predict(frame, conf=SNAP_OBJECT_CONF, imgsz=SNAP_IMGSZ,
#                                 device="cpu", agnostic_nms=True, verbose=False)[0]
#     persons, vehicles, objects = [], [], []
#     for b in res.boxes:
#         cls = int(b.cls[0])
#         item = {"box": tuple(map(int, b.xyxy[0].tolist())),
#                 "conf": round(float(b.conf[0]), 2)}
#         if cls == 0:
#             persons.append(item)
#         elif cls in VEHICLES:
#             item["type"] = VEHICLES[cls]
#             vehicles.append(item)
#         else:
#             item["name"] = res.names[cls]
#             objects.append(item)
#     for group in (persons, vehicles):
#         group.sort(key=lambda i: i["box"][0])          
#         for n, item in enumerate(group, 1):
#             item["id"] = n

#     pr = plate_model.predict(frame, conf=SNAP_PLATE_CONF, imgsz=SNAP_PLATE_IMGSZ,
#                              device="cpu", verbose=False)[0]
#     plates = []
#     for b in pr.boxes:
#         x1, y1, x2, y2 = map(int, b.xyxy[0].tolist())
#         pad = 8
#         x1, y1 = max(0, x1 - pad), max(0, y1 - pad)
#         x2, y2 = min(w, x2 + pad), min(h, y2 + pad)
#         if x2 <= x1 or y2 <= y1:
#             continue
#         item = {"box": (x1, y1, x2, y2), "conf": round(float(b.conf[0]), 2),
#                 "text": None, "valid_format": False, "vehicle_id": None}
#         result = read_plate(frame[y1:y2, x1:x2])
#         if result:
#             item["text"], item["valid_format"] = result[0], result[1]
#             item["ocr_conf"] = round(float(result[2]), 2)
#         for v in vehicles:
#             if box_inside(item["box"], v["box"]):
#                 item["vehicle_id"] = v["id"]
#                 break
#         plates.append(item)
#     plates.sort(key=lambda i: i["box"][0])

#     cards = read_all_cards(frame, [p["box"] for p in plates])
#     for c in cards:
#         c["person_id"] = next((p["id"] for p in persons if box_inside(c["box"], p["box"])), None)

#     return {
#         "time": time.strftime("%Y-%m-%d %H:%M:%S"),
#         "image_size": [w, h],
#         "persons": persons,
#         "vehicles": vehicles,
#         "plates": plates,
#         "cards": cards,
#         "other_objects": objects,
#         "other_object_counts": dict(Counter(o["name"] for o in objects)),
#         "analysis_seconds": round(time.time() - t0, 1),
#     }


# def summary_lines(r):
#     lines = [f"SNAPSHOT  {r['time']}", ""]
#     lines.append(f"Persons: {len(r['persons'])}")
#     lines.append(f"Vehicles: {len(r['vehicles'])}")
#     for v in r["vehicles"]:
#         plate = next((p["text"] for p in r["plates"]
#                       if p["vehicle_id"] == v["id"] and p["text"]), None)
#         lines.append(f"  {v['type']} {v['id']}" + (f"  plate {plate}" if plate else ""))
#     lines.append(f"Number plates: {len(r['plates'])}")
#     for p in r["plates"]:
#         if p["text"]:
#             note = "" if p["valid_format"] else "  (format not recognised)"
#             lines.append(f"  {p['text']}{note}")
#         else:
#             lines.append("  plate seen, text not readable")
#     lines.append(f"Cards: {len(r['cards'])}")
#     for c in r["cards"]:
#         who = f", person {c['person_id']}" if c["person_id"] else ""
#         lines.append(f"  {c['number']}  ({c['source']}{who})")
#     counts = r["other_object_counts"]
#     lines.append(f"Other objects: {sum(counts.values())}")
#     for name, n in sorted(counts.items(), key=lambda kv: -kv[1]):
#         lines.append(f"  {name} x{n}")
#     lines.append("")
#     lines.append(f"Analysed in {r['analysis_seconds']} s")
#     return lines


# def draw_snapshot(frame, r):
#     img = frame.copy()

#     def draw(box, color, label):
#         x1, y1, x2, y2 = box
#         cv2.rectangle(img, (x1, y1), (x2, y2), color, 2)
#         cv2.putText(img, label, (x1, max(18, y1 - 6)), FONT, 0.6, color, 2)

#     for o in r["other_objects"]:
#         draw(o["box"], COL_OTHER, f"{o['name']} {o['conf']:.2f}")
#     for p in r["persons"]:
#         draw(p["box"], COL_PERSON, f"person {p['id']}")
#     for v in r["vehicles"]:
#         draw(v["box"], COL_VEHICLE, f"{v['type']} {v['id']}")
#     for p in r["plates"]:
#         draw(p["box"], COL_PLATE, p["text"] or "plate ?")
#     for c in r["cards"]:
#         draw(c["box"], COL_CARD, f"card {c['number']}")

#     h = img.shape[0]
#     panel = np.full((h, 460, 3), 30, np.uint8)
#     lines = summary_lines(r)
#     max_lines = max(1, (h - 20) // 24)
#     if len(lines) > max_lines:
#         lines = lines[:max_lines - 1] + ["..."]
#     for i, line in enumerate(lines):
#         if line.startswith("Persons"):
#             color = COL_PERSON
#         elif line.startswith("Vehicles"):
#             color = COL_VEHICLE
#         elif line.startswith("Number plates"):
#             color = COL_PLATE
#         elif line.startswith("Cards"):
#             color = COL_CARD
#         else:
#             color = (235, 235, 235)
#         cv2.putText(panel, line, (12, 28 + i * 24), FONT, 0.55, color, 1, cv2.LINE_AA)
#     return np.hstack([img, panel])


# def build_json(r):
#     out = {}
#     vehicle_types = [v["type"] for v in r["vehicles"]]
#     plates = [p["text"] for p in r["plates"] if p["text"]]
#     cards = [c["number"] for c in r["cards"]]
#     objects = sorted({o["name"] for o in r["other_objects"]})
#     if vehicle_types:
#         out["vehicle_type"] = vehicle_types
#     if plates:
#         out["number_plate"] = plates
#     if r["persons"]:
#         out["person"] = len(r["persons"])
#     if objects:
#         out["object"] = objects
#     if cards:
#         out["card_number"] = cards
#     return out


# def snapshot_job(frame):
#     result = analyze_snapshot(frame)
#     annotated = draw_snapshot(frame, result)
#     os.makedirs(SNAP_DIR, exist_ok=True)
#     base = os.path.join(SNAP_DIR, "snapshot_" + time.strftime("%Y%m%d_%H%M%S"))
#     output = build_json(result)
#     cv2.imwrite(base + ".jpg", frame)
#     cv2.imwrite(base + "_analysis.jpg", annotated)
#     with open(base + ".json", "w", encoding="utf-8") as f:
#         json.dump(output, f, indent=2)
#     print("OUTPUT\t====>\t",output)
#     print("OUTPUT\t====>\t",annotated)
#     print("OUTPUT\t====>\t",base)

#     live = output

#     print(json.dumps(live), flush=True)
        
#     return output, annotated, base



# class Stable:
#     def __init__(self, window=6, votes=None, hold=None):
#         self.hist = deque(maxlen=window)
#         self.votes = VOTES_NEEDED if votes is None else votes
#         self.hold = HOLD_SECONDS if hold is None else hold
#         self.last_seen = 0.0

#     def update(self, value, now):
#         if value:
#             self.hist.append(value)
#             self.last_seen = now
#         if now - self.last_seen > self.hold:
#             self.hist.clear()
#             return None
#         if not self.hist:
#             return None
#         val, count = Counter(self.hist).most_common(1)[0]
#         return val if count >= self.votes else None



# def open_camera():
#     cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
#     if not cap.isOpened():
#         cap = cv2.VideoCapture(0)
#     if not cap.isOpened():
#         raise RuntimeError("Cannot open webcam")
#     cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAM_W)
#     cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAM_H)
#     cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
#     return cap


# def main():
#     print("Loading models (first run downloads them)...")
#     load_models()
#     cap = open_camera()

#     executor = ThreadPoolExecutor(max_workers=1)
#     future = None
#     last_submit = 0.0
#     job_count = 0

#     vehicle_stable = Stable(window=VEHICLE_TYPE_WINDOW, votes=VEHICLE_VOTES, hold=2.0)
#     plate_stable, card_stable = Stable(), Stable()
#     debug = False   
#     snap_future = None   
#     auto = AUTO_DETECT  
#     plate_valid = {}
#     vehicles, plate_boxes, card_box = [], [], None
#     shown = {}
#     last_printed = None

#     try:
#         while True:
#             ok, frame = cap.read()
#             if not ok:
#                 break
#             now = time.time()
#             clean = frame.copy()

#             if not auto:
#                 shown, vehicles, plate_boxes, card_box, last_printed = {}, [], [], None, None
#                 if future is not None and future.done():
#                     future = None   # throw away a late result

#             if auto and future is None and snap_future is None and now - last_submit >= 0.1:
#                 job_count += 1
#                 do_card = job_count % CARD_EVERY_N_JOBS == 0
#                 future = executor.submit(process_frame, frame.copy(), do_card)
#                 last_submit = now

#             if future is not None and future.done():
#                 try:
#                     r = future.result()
#                     vehicles = r["vehicles"]
#                     plate_boxes = r["plate_boxes"]

#                     plate_text = None
#                     if r["plate"]:
#                         plate_text = r["plate"][0]
#                         plate_valid[plate_text] = r["plate"][1]
#                     card_text = None
#                     if r["card"]:
#                         card_text, card_box = r["card"]
#                     elif r["do_card"]:
#                         card_box = None

#                     shown = {
#                         "vehicle_type": vehicle_stable.update(r["vehicle_type"], now),
#                         "plate": plate_stable.update(plate_text, now),
#                         "card": card_stable.update(card_text, now),
#                     }
#                     shown = {k: v for k, v in shown.items() if v}
#                     if "plate" in shown:
#                         shown["plate_valid_format"] = plate_valid.get(shown["plate"], False)

#                     if shown != last_printed:
#                         live = {"vehicle_type": shown.get("vehicle_type"),
#                                 "number_plate": shown.get("plate"),
#                                 "card_number": shown.get("card")}
#                         print(json.dumps({k: v for k, v in live.items() if v}))
#                         last_printed = dict(shown)
#                 except Exception as e:
#                     print("Detection error:", e)
#                 finally:
#                     future = None

#             if snap_future is not None and snap_future.done():
#                 try:
#                     output, annotated, base = snap_future.result()
#                     print(json.dumps(output))             # the snapshot result, as JSON
#                     print(f"(saved: {base}.jpg, {base}_analysis.jpg, {base}.json)")
#                     sh, sw = annotated.shape[:2]
#                     scale = min(1.0, 1500 / sw)
#                     if scale < 1.0:
#                         annotated = cv2.resize(annotated, None, fx=scale, fy=scale,
#                                                interpolation=cv2.INTER_AREA)
#                     cv2.imshow("Snapshot Analysis (C to close)", annotated)
#                 except Exception as e:
#                     print("Snapshot analysis error:", e)
#                 finally:
#                     snap_future = None

#             raw_vehicles = vehicles
#             if "vehicle_type" not in shown:
#                 vehicles = []
#             if "plate" not in shown:
#                 plate_boxes = []
#             if "card" not in shown:
#                 card_box = None

#             if debug:  # raw model output in grey, before any voting
#                 for (x1, y1, x2, y2), name, conf in raw_vehicles:
#                     cv2.rectangle(frame, (x1, y1), (x2, y2), (160, 160, 160), 1)
#                     cv2.putText(frame, f"raw {name} {conf:.2f}", (x1, y2 + 18),
#                                 cv2.FONT_HERSHEY_SIMPLEX, 0.5, (160, 160, 160), 1)
#             for i, ((x1, y1, x2, y2), name, conf) in enumerate(vehicles):
#                 if i == 0 and "vehicle_type" in shown:
#                     name = shown["vehicle_type"]   # steady label, no car/truck flicker
#                 cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
#                 cv2.putText(frame, f"{name} {conf:.2f}", (x1, max(20, y1 - 6)),
#                             cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
#             for x1, y1, x2, y2 in plate_boxes:
#                 cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 0, 0), 2)
#                 if "plate" in shown:
#                     cv2.putText(frame, shown["plate"], (x1, max(20, y1 - 6)),
#                                 cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 0, 0), 2)
#             if card_box and "card" in shown:
#                 x1, y1, x2, y2 = card_box
#                 cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 255), 2)
#                 cv2.putText(frame, "CARD " + shown["card"], (x1, max(20, y1 - 6)),
#                             cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)

#             y = 28
#             for label, key in (("Vehicle", "vehicle_type"),
#                                ("Plate", "plate"), ("Card", "card")):
#                 if key in shown:
#                     cv2.putText(frame, f"{label}: {shown[key]}", (10, y),
#                                 cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
#                     y += 30

#             if snap_future is not None:
#                 cv2.putText(frame, "ANALYSING SNAPSHOT...", (10, frame.shape[0] - 40),
#                             FONT, 0.9, (0, 200, 255), 2)
#             cv2.putText(frame, f"AUTO DETECT: {'ON' if auto else 'OFF'}",
#                         (10, 28 if not shown else y + 4), FONT, 0.7,
#                         (0, 255, 0) if auto else (0, 0, 255), 2)
#             cv2.putText(frame, "H: snapshot   A: auto detect on/off   D: debug   Q: quit",
#                         (10, frame.shape[0] - 12), FONT, 0.55, (255, 255, 255), 1)

#             cv2.imshow("Smart Parking AI - Press Q to quit", frame)
#             key = chr(cv2.waitKey(1) & 0xFF).lower()
#             if key == "q":
#                 break
#             if key == "d":
#                 debug = not debug
#             if key == "a":
#                 auto = not auto
#                 vehicle_stable = Stable(window=VEHICLE_TYPE_WINDOW, votes=VEHICLE_VOTES, hold=2.0)
#                 plate_stable, card_stable = Stable(), Stable()
#                 print("Auto detect", "ON" if auto else "OFF")
#             if key == "h" and snap_future is None:
#                 print("Snapshot captured - analysing, please wait...")
#                 snap_future = executor.submit(snapshot_job, clean)
#             if key == "c":
#                 try:
#                     cv2.destroyWindow("Snapshot Analysis (C to close)")
#                 except cv2.error:
#                     pass
#     finally:
#         cap.release()
#         cv2.destroyAllWindows()
#         executor.shutdown(wait=False, cancel_futures=True)


# if __name__ == "__main__":
#     main()


"""
Smart Parking AI - detection only (vehicle, number plate, card number)

SNAPSHOT ANALYSIS: press H to freeze the current frame and analyse it in full detail:
every object, every person, every vehicle (with its number plate) and every card number.
The result is shown in a window and saved in the "snapshots" folder as
snapshot_<time>.jpg (original), snapshot_<time>_analysis.jpg (marked up) and .json (data).

Live mode - what is reported:
  - vehicle_type : only when a car / motorcycle / bus / truck is visible
  - plate        : only when a number plate is detected and read
  - card         : only when a card (QR code, or card-shaped object with a number) is visible
Nothing is printed or shown for something that is not in front of the camera.

SENDING TO app.py (the FastAPI server):
  camera frames  ->  WebSocket  ws://127.0.0.1:8000/liveStr
  detected JSON  ->  POST       http://127.0.0.1:8000/receiveDataJson
If app.py is not running this file still works and keeps retrying in the background.

Install:
  pip install -r requirements.txt
Run (two terminals):
  python app.py        then open  http://127.0.0.1:8000
  python main.py
Keys: H = snapshot analysis, A = auto detect on/off (starts OFF), D = debug view,
      C = close result window, Q = quit
Auto detect is OFF by default: the camera just shows the picture until you press H.
Set AUTO_DETECT = True in the settings to start with it ON.
"""

import json
import os
import queue
import re
import threading
import time
import urllib.request
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

# ----------------------------- SETTINGS ---------------------------------
# sending to app.py
SEND_TO_SERVER = True
SERVER = os.getenv("SERVER", "127.0.0.1:8000")      # where app.py runs
LIVE_URL = f"ws://{SERVER}/liveStr"                 # camera frames go here
JSON_URL = f"http://{SERVER}/receiveDataJson"       # detected JSON goes here
SEND_FPS = 15                   # frames sent per second
SEND_WIDTH = 960                # frames are shrunk to this width before sending
SEND_QUALITY = 70               # JPEG quality of the sent frames (1-100)

AUTO_DETECT = False             # False = live auto detection OFF (use H for a snapshot)
CAM_W, CAM_H = 1280, 720        # lower to 640x480 if your laptop is slow
VEHICLE_MODEL = "yolov8s.pt"    # bigger and more accurate than yolov8n (use yolov8n.pt if too slow)
VEHICLE_CONF = 0.25             # lowered: 0.40 missed cars on a webcam
VEHICLE_MIN_AREA = 0.01         # ignore boxes smaller than 1% of the frame (noise)
VEHICLE_VOTES = 2               # vehicle must be seen this many times before it is shown
VEHICLE_TYPE_WINDOW = 8         # car/truck/bus labels are voted over this many readings
PLATE_CONF = 0.35
PLATE_OCR_CONF = 0.25
CARD_OCR_CONF = 0.30
CARD_EVERY_N_JOBS = 3           # card OCR is heavy, run it every Nth AI job
CARD_FALLBACK_FULL_FRAME = True # if no card shape is found, scan the whole frame
HOLD_SECONDS = 3.0              # keep a reading this long after it disappears
VOTES_NEEDED = 2                # same reading must appear this many times
AI_IMGSZ = 640

VEHICLES = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}
ALNUM = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

# Letters that OCR confuses with digits, and the reverse
TO_DIGIT = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1",
            "Z": "2", "S": "5", "G": "6", "B": "8"}
TO_LETTER = {"0": "O", "1": "I", "2": "Z", "4": "A",
             "5": "S", "6": "G", "8": "B"}

# Indian plate layouts: L = letter, D = digit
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
    """Turn an OCR token into a card number, or None if it is not one.
    'OOI' -> '001', 'O01' -> '001', '1234' -> '1234', 'WORD' -> None."""
    if len(token) < 2:
        return None
    digits = sum(c.isdigit() for c in token)
    all_digit_like = all(c.isdigit() or c in TO_DIGIT for c in token)

    # mostly numeric: fix look-alike letters
    if digits >= 1 and all_digit_like and digits >= len(token) / 2:
        return "".join(TO_DIGIT.get(c, c) for c in token)
    # no real digit, but only O / I / L characters (e.g. OOI = 001)
    if digits == 0 and all(c in "OIL" for c in token):
        return "".join(TO_DIGIT[c] for c in token)
    # alphanumeric ID such as AB1234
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
    """OCR a plate crop (full resolution) -> (text, valid_format, conf) or None."""
    if crop is None or crop.size == 0:
        return None
    h, w = crop.shape[:2]
    scale = min(4.0, max(1.0, 120.0 / h))
    big = cv2.resize(crop, None, fx=scale, fy=scale,
                     interpolation=cv2.INTER_CUBIC)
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

    # the same card often yields two almost identical outlines: keep one
    kept = []
    for _, box in rois:
        if all(not _same_box(box, k) for k in kept):
            kept.append(box)
    return kept[:3]


def _same_box(a, b, thresh=0.7):
    """True if two boxes overlap by more than `thresh` (intersection over union)."""
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = ((a[2] - a[0]) * (a[3] - a[1]) +
             (b[2] - b[0]) * (b[3] - b[1]) - inter)
    return union > 0 and inter / union > thresh


def ocr_region(frame, box, min_w=900):
    """OCR one region; returned boxes are in full-frame coordinates."""
    x1, y1, x2, y2 = box
    crop = frame[y1:y2, x1:x2]
    if crop.size == 0:
        return []
    s = min(4.0, max(1.0, min_w / crop.shape[1]))
    img = enhance(cv2.resize(crop, None, fx=s, fy=s,
                             interpolation=cv2.INTER_CUBIC))
    out = []
    for bbox, text, conf in reader.readtext(img, allowlist=ALNUM):
        pts = [(x1 + p[0] / s, y1 + p[1] / s) for p in bbox]
        out.append((pts, text, conf))
    return out


def best_card_number(results, avoid=()):
    best = None  # (len, conf, number, box)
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


def read_card(frame, avoid):
    """Returns (card_number, box) or None. 1) QR  2) card shape  3) full frame."""
    h, w = frame.shape[:2]

    # 1. QR code on the card
    try:
        data, points, _ = cv2.QRCodeDetector().detectAndDecode(frame)
        if data:
            box = (0, 0, w, h)
            if points is not None:
                pts = points.reshape(-1, 2)
                box = (int(pts[:, 0].min()), int(pts[:, 1].min()),
                       int(pts[:, 0].max()), int(pts[:, 1].max()))
            return data.strip().upper(), box
    except Exception:
        pass

    # 2. card-shaped rectangle, OCR only inside it
    for roi in find_card_rois(frame, avoid):
        found = best_card_number(ocr_region(frame, roi))
        if found:
            return found[0], roi

    # 3. fallback: whole frame, ignoring vehicles and plates
    if CARD_FALLBACK_FULL_FRAME:
        found = best_card_number(ocr_region(frame, (0, 0, w, h), min_w=w), avoid)
        if found:
            return found
    return None


# ----------------------------- MAIN AI JOB ------------------------------
def process_frame(frame, do_card):
    h, w = frame.shape[:2]

    # 1. Vehicles (full-resolution frame, not a tiny copy)
    # agnostic_nms: one object gets ONE box, so a car is not also reported as a truck
    vr = vehicle_model.predict(frame, classes=list(VEHICLES), conf=VEHICLE_CONF,
                               imgsz=AI_IMGSZ, device="cpu", agnostic_nms=True,
                               verbose=False)[0]
    vehicles = []  # (box, name, conf, area)
    for b in vr.boxes:
        x1, y1, x2, y2 = map(int, b.xyxy[0].tolist())
        area = (x2 - x1) * (y2 - y1)
        if area < VEHICLE_MIN_AREA * w * h:
            continue
        vehicles.append(((x1, y1, x2, y2), VEHICLES[int(b.cls[0])],
                         float(b.conf[0]), area))
    vehicles.sort(key=lambda v: v[2] * v[3], reverse=True)  # confident AND big first
    vehicle_type = vehicles[0][1] if vehicles else None

    # 2. Number plates
    pr = plate_model.predict(frame, conf=PLATE_CONF, imgsz=AI_IMGSZ,
                             device="cpu", verbose=False)[0]
    plate_boxes = []
    plate_best = None  # (valid, conf, text)
    for b in pr.boxes:
        x1, y1, x2, y2 = map(int, b.xyxy[0].tolist())
        pad = 6
        x1, y1 = max(0, x1 - pad), max(0, y1 - pad)
        x2, y2 = min(w, x2 + pad), min(h, y2 + pad)
        if x2 <= x1 or y2 <= y1:
            continue
        plate_boxes.append((x1, y1, x2, y2))
        result = read_plate(frame[y1:y2, x1:x2])
        if result:
            text, valid, conf = result
            key = (valid, conf)
            if plate_best is None or key > plate_best[0]:
                plate_best = (key, text, valid)
    plate = None if plate_best is None else (plate_best[1], plate_best[2])

    # 3. Card (only looked for on some jobs)
    card = None
    if do_card:
        avoid = [v[0] for v in vehicles] + plate_boxes
        card = read_card(frame, avoid)

    return {
        "vehicles": [(v[0], v[1], v[2]) for v in vehicles],
        "vehicle_type": vehicle_type,
        "plate_boxes": plate_boxes,
        "plate": plate,       # (text, valid_format) or None
        "card": card,         # (number, box) or None
        "do_card": do_card,
    }


# ----------------------------- SNAPSHOT ANALYSIS ------------------------
# Press H: freeze the current frame and run a slower, more thorough analysis
# (full-size models, every object, every person, vehicles, plates, cards).
SNAP_DIR = "snapshots"
SNAP_IMGSZ = 960            # detection size for objects (bigger = finds smaller things)
SNAP_PLATE_IMGSZ = 1280     # plates are small, so look at them at high resolution
SNAP_OBJECT_CONF = 0.25
SNAP_PLATE_CONF = 0.25
FONT = cv2.FONT_HERSHEY_SIMPLEX

COL_PERSON = (0, 165, 255)   # orange
COL_VEHICLE = (0, 255, 0)    # green
COL_PLATE = (255, 0, 0)      # blue
COL_CARD = (0, 255, 255)     # yellow
COL_OTHER = (170, 170, 170)  # grey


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

    # 1. QR codes (several at once)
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

    # 2. card-shaped rectangles, OCR only inside each one
    for roi in find_card_rois(frame, avoid):
        found = best_card_number(ocr_region(frame, roi))
        if found:
            add(found[0], roi, "card text")

    # 3. last resort: numbers anywhere in the frame (plates are excluded)
    if not cards and CARD_FALLBACK_FULL_FRAME:
        found = best_card_number(ocr_region(frame, (0, 0, w, h), min_w=w), avoid)
        if found:
            add(found[0], found[1], "text in frame")
    return cards


def analyze_snapshot(frame):
    """Thorough analysis of ONE frame. Returns a plain dict (JSON friendly)."""
    h, w = frame.shape[:2]
    t0 = time.time()

    # 1. every object the model knows (80 classes), one box per object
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
        group.sort(key=lambda i: i["box"][0])          # left to right
        for n, item in enumerate(group, 1):
            item["id"] = n

    # 2. number plates, read at high resolution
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

    # 3. cards (QR / card-shaped / text), ignoring the plates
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
    """Human-readable summary, used for both the console and the picture panel."""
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
    """Simple JSON for one snapshot. A key appears only if something was found:
    {"vehicle_type": ["car"], "number_plate": ["KA01AB1234"], "person": 1,
     "object": ["chair"], "card_number": ["001"]}"""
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


def snapshot_job(frame):
    """Analyse, annotate and save one snapshot. Runs on the worker thread."""
    result = analyze_snapshot(frame)
    annotated = draw_snapshot(frame, result)
    os.makedirs(SNAP_DIR, exist_ok=True)
    base = os.path.join(SNAP_DIR, "snapshot_" + time.strftime("%Y%m%d_%H%M%S"))
    output = build_json(result)
    cv2.imwrite(base + ".jpg", frame)
    cv2.imwrite(base + "_analysis.jpg", annotated)
    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)
    return output, annotated, base


# ----------------------------- STABILISER -------------------------------
class Stable:
    """Accept a value only after repeated sightings, drop it when it vanishes."""

    def __init__(self, window=6, votes=None, hold=None):
        self.hist = deque(maxlen=window)
        self.votes = VOTES_NEEDED if votes is None else votes
        self.hold = HOLD_SECONDS if hold is None else hold
        self.last_seen = 0.0

    def update(self, value, now):
        if value:
            self.hist.append(value)
            self.last_seen = now
        if now - self.last_seen > self.hold:
            self.hist.clear()
            return None
        if not self.hist:
            return None
        val, count = Counter(self.hist).most_common(1)[0]
        return val if count >= self.votes else None


# ----------------------------- SEND TO app.py ---------------------------
# Frames go to /liveStr (WebSocket), detected JSON goes to /receiveDataJson (HTTP POST).
# Both are sent from background threads, so a slow or stopped app.py never freezes the camera.
_frame_lock = threading.Lock()
_latest_frame = None            # newest frame waiting to be sent (older ones are dropped)
_last_queued = 0.0
_live_connected = False
_json_queue = queue.Queue(maxsize=100)
_no_proxy = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def send_frame(frame):
    """Hand the camera frame to the sender thread (about SEND_FPS per second)."""
    global _latest_frame, _last_queued
    now = time.time()
    if not (SEND_TO_SERVER and _live_connected) or now - _last_queued < 0.9 / SEND_FPS:
        return
    _last_queued = now
    with _frame_lock:
        _latest_frame = frame.copy()


def send_json(data):
    """Hand the detected JSON to the sender thread, which POSTs it to /receiveDataJson."""
    if not SEND_TO_SERVER:
        return
    try:
        _json_queue.put_nowait(dict(data))
    except queue.Full:
        pass


def _frame_sender():
    global _latest_frame, _live_connected
    from websockets.sync.client import connect

    warned = False
    while True:
        try:
            with connect(LIVE_URL, open_timeout=5, max_size=None, proxy=None) as ws:
                _live_connected = True
                warned = False
                print(f"[send] frames -> {LIVE_URL}")
                while True:
                    with _frame_lock:
                        frame, _latest_frame = _latest_frame, None
                    if frame is None:
                        time.sleep(0.005)
                        continue
                    if frame.shape[1] > SEND_WIDTH:
                        h, w = frame.shape[:2]
                        frame = cv2.resize(frame, (SEND_WIDTH, int(h * SEND_WIDTH / w)),
                                           interpolation=cv2.INTER_AREA)
                    ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, SEND_QUALITY])
                    if ok:
                        ws.send(jpg.tobytes())
        except Exception:
            if not warned:
                print(f"[send] cannot reach {LIVE_URL} - is app.py running? retrying every 2 s")
                warned = True
        finally:
            _live_connected = False
        time.sleep(2)


def _json_sender():
    warned = False
    while True:
        data = _json_queue.get()
        try:
            req = urllib.request.Request(JSON_URL, data=json.dumps(data).encode(), method="POST",
                                         headers={"Content-Type": "application/json"})
            _no_proxy.open(req, timeout=3).close()
            warned = False
        except Exception:
            if not warned:
                print(f"[send] cannot POST to {JSON_URL} - is app.py running?")
                warned = True


# ----------------------------- MAIN LOOP --------------------------------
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


def main():
    print("Loading models (first run downloads them)...")
    load_models()
    cap = open_camera()

    if SEND_TO_SERVER:    # start the two background senders (frames, JSON)
        threading.Thread(target=_frame_sender, daemon=True).start()
        threading.Thread(target=_json_sender, daemon=True).start()

    executor = ThreadPoolExecutor(max_workers=1)
    future = None
    last_submit = 0.0
    job_count = 0

    vehicle_stable = Stable(window=VEHICLE_TYPE_WINDOW, votes=VEHICLE_VOTES, hold=2.0)
    plate_stable, card_stable = Stable(), Stable()
    debug = False   # press D to show every raw vehicle detection
    snap_future = None   # running snapshot analysis (press H)
    auto = AUTO_DETECT   # live auto detection on/off (press A to toggle)
    plate_valid = {}
    vehicles, plate_boxes, card_box = [], [], None
    shown = {}
    last_printed = None

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            now = time.time()
            clean = frame.copy()   # untouched frame, used for snapshots

            # auto detect OFF: show the plain camera, forget any old readings
            if not auto:
                shown, vehicles, plate_boxes, card_box, last_printed = {}, [], [], None, None
                if future is not None and future.done():
                    future = None   # throw away a late result

            # live detection pauses while a snapshot is being analysed
            if auto and future is None and snap_future is None and now - last_submit >= 0.1:
                job_count += 1
                do_card = job_count % CARD_EVERY_N_JOBS == 0
                future = executor.submit(process_frame, frame.copy(), do_card)
                last_submit = now

            if future is not None and future.done():
                try:
                    r = future.result()
                    vehicles = r["vehicles"]
                    plate_boxes = r["plate_boxes"]

                    plate_text = None
                    if r["plate"]:
                        plate_text = r["plate"][0]
                        plate_valid[plate_text] = r["plate"][1]
                    card_text = None
                    if r["card"]:
                        card_text, card_box = r["card"]
                    elif r["do_card"]:
                        card_box = None

                    shown = {
                        "vehicle_type": vehicle_stable.update(r["vehicle_type"], now),
                        "plate": plate_stable.update(plate_text, now),
                        "card": card_stable.update(card_text, now),
                    }
                    shown = {k: v for k, v in shown.items() if v}
                    if "plate" in shown:
                        shown["plate_valid_format"] = plate_valid.get(shown["plate"], False)

                    if shown != last_printed:
                        live = {"vehicle_type": shown.get("vehicle_type"),
                                "number_plate": shown.get("plate"),
                                "card_number": shown.get("card")}
                        live = {k: v for k, v in live.items() if v}
                        print(json.dumps(live))
                        send_json(live)                       # -> /receiveDataJson
                        last_printed = dict(shown)
                except Exception as e:
                    print("Detection error:", e)
                finally:
                    future = None

            # ---- snapshot analysis finished: print, save, show ----
            if snap_future is not None and snap_future.done():
                try:
                    output, annotated, base = snap_future.result()
                    print(json.dumps(output))             # the snapshot result, as JSON
                    print(f"(saved: {base}.jpg, {base}_analysis.jpg, {base}.json)")
                    send_json(output)                         # -> /receiveDataJson
                    sh, sw = annotated.shape[:2]
                    scale = min(1.0, 1500 / sw)
                    if scale < 1.0:
                        annotated = cv2.resize(annotated, None, fx=scale, fy=scale,
                                               interpolation=cv2.INTER_AREA)
                    cv2.imshow("Snapshot Analysis (C to close)", annotated)
                except Exception as e:
                    print("Snapshot analysis error:", e)
                finally:
                    snap_future = None

            # clear drawings when nothing is reported
            raw_vehicles = vehicles
            if "vehicle_type" not in shown:
                vehicles = []
            if "plate" not in shown:
                plate_boxes = []
            if "card" not in shown:
                card_box = None

            # ---- draw only what is present ----
            if debug:  # raw model output in grey, before any voting
                for (x1, y1, x2, y2), name, conf in raw_vehicles:
                    cv2.rectangle(frame, (x1, y1), (x2, y2), (160, 160, 160), 1)
                    cv2.putText(frame, f"raw {name} {conf:.2f}", (x1, y2 + 18),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (160, 160, 160), 1)
            for i, ((x1, y1, x2, y2), name, conf) in enumerate(vehicles):
                if i == 0 and "vehicle_type" in shown:
                    name = shown["vehicle_type"]   # steady label, no car/truck flicker
                cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
                cv2.putText(frame, f"{name} {conf:.2f}", (x1, max(20, y1 - 6)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
            for x1, y1, x2, y2 in plate_boxes:
                cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 0, 0), 2)
                if "plate" in shown:
                    cv2.putText(frame, shown["plate"], (x1, max(20, y1 - 6)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 0, 0), 2)
            if card_box and "card" in shown:
                x1, y1, x2, y2 = card_box
                cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 255), 2)
                cv2.putText(frame, "CARD " + shown["card"], (x1, max(20, y1 - 6)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)

            y = 28
            for label, key in (("Vehicle", "vehicle_type"),
                               ("Plate", "plate"), ("Card", "card")):
                if key in shown:
                    cv2.putText(frame, f"{label}: {shown[key]}", (10, y),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
                    y += 30

            if snap_future is not None:
                cv2.putText(frame, "ANALYSING SNAPSHOT...", (10, frame.shape[0] - 40),
                            FONT, 0.9, (0, 200, 255), 2)
            cv2.putText(frame, f"AUTO DETECT: {'ON' if auto else 'OFF'}",
                        (10, 28 if not shown else y + 4), FONT, 0.7,
                        (0, 255, 0) if auto else (0, 0, 255), 2)
            send_frame(frame)      # -> /liveStr (with the boxes and status text, without the key hints)

            cv2.putText(frame, "H: snapshot   A: auto detect on/off   D: debug   Q: quit",
                        (10, frame.shape[0] - 12), FONT, 0.55, (255, 255, 255), 1)

            cv2.imshow("Smart Parking AI - Press Q to quit", frame)
            key = chr(cv2.waitKey(1) & 0xFF).lower()
            if key == "q":
                break
            if key == "d":
                debug = not debug
            if key == "a":
                auto = not auto
                vehicle_stable = Stable(window=VEHICLE_TYPE_WINDOW, votes=VEHICLE_VOTES, hold=2.0)
                plate_stable, card_stable = Stable(), Stable()
                print("Auto detect", "ON" if auto else "OFF")
                send_json({})                                 # clear the old detection on the page
            if key == "h" and snap_future is None:
                print("Snapshot captured - analysing, please wait...")
                snap_future = executor.submit(snapshot_job, clean)
            if key == "c":
                try:
                    cv2.destroyWindow("Snapshot Analysis (C to close)")
                except cv2.error:
                    pass
    finally:
        cap.release()
        cv2.destroyAllWindows()
        executor.shutdown(wait=False, cancel_futures=True)


if __name__ == "__main__":
    main()