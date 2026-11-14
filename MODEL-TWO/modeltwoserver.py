"""
server.py - Socket.IO hub on port 8880.
  receives  model1_video_frame from camera.py, forwards it to analyzer.py,
  receives model1_result and does the VOICEOVER.
  stores uploaded person photos (web page).
  also streams frames + results to the React viewer (role "viewer").

Install:  pip install flask flask-socketio simple-websocket pyttsx3
Run:      python server.py     ->  http://127.0.0.1:8880  (upload page)
"""
import os
import time
import queue
import threading
try:
    import pyttsx3
except ImportError:
    pyttsx3 = None
from flask import Flask, request, jsonify, render_template_string
from flask_socketio import SocketIO, emit, join_room
from werkzeug.utils import secure_filename

PORT = int(os.getenv("PORT", "7770"))
EVENT_VIDEO_FRAME = "model1_video_frame"
EVENT_RESULT = "model1_result"
KNOWN_DIR = "known_faces"
SPEAK_COOLDOWN = 5
os.makedirs(KNOWN_DIR, exist_ok=True)

app = Flask(__name__)
sio = SocketIO(app, cors_allowed_origins="*", max_http_buffer_size=20_000_000)
analyzers = set()
busy = {"on": False, "t": 0.0}          # drop live frames while analyzer is busy

# ---------- voiceover ----------
_q, _last = queue.Queue(), {}


def _voice_worker():
    try:
        eng = pyttsx3.init()
    except Exception as e:
        eng = None
        print("[server] voice unavailable, printing instead:", e)
    while True:
        text = _q.get()
        print("[server] VOICE:", text)
        if eng:
            eng.say(text)
            eng.runAndWait()


def speak(text):
    if time.time() - _last.get(text, 0) >= SPEAK_COOLDOWN:
        _last[text] = time.time()
        _q.put(text)


threading.Thread(target=_voice_worker, daemon=True).start()


# ---------- known people ----------
def save_person(name, data):
    name = secure_filename(name.strip())
    if not name:
        return None
    with open(os.path.join(KNOWN_DIR, f"{name}.jpg"), "wb") as f:
        f.write(data)
    sio.emit("add_person", {"name": name, "jpg": data}, to="analyzer")
    return name


PAGE = """
<h2>Upload known person</h2>
<form action="/upload_person" method="post" enctype="multipart/form-data">
  <input name="name" placeholder="Name" required>
  <input type="file" name="photo" accept="image/*" required>
  <button>Upload</button>
</form>
"""


@app.get("/")
def home():
    return render_template_string(PAGE)


@app.post("/upload_person")
def upload_person():
    photo = request.files.get("photo")
    name = save_person(request.form.get("name", ""), photo.read()) if photo else None
    if not name:
        return jsonify(error="name and photo required"), 400
    return jsonify(status="saved", name=name, analyzer_online=bool(analyzers))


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
        for fn in os.listdir(KNOWN_DIR):                  # send all known people
            with open(os.path.join(KNOWN_DIR, fn), "rb") as f:
                emit("add_person", {"name": os.path.splitext(fn)[0], "jpg": f.read()})
        print("[server] analyzer connected")
    else:
        print("[server] camera connected")


@sio.on(EVENT_VIDEO_FRAME)                                # camera -> analyzer
def video_frame(data):
    emit("model1_view_frame", data, to="viewer")          # live picture for the React page
    if not analyzers:
        return
    if busy["on"] and time.time() - busy["t"] < 3:
        return
    busy["on"], busy["t"] = True, time.time()
    emit("model1_analyze", data, to="analyzer")


@sio.on(EVENT_RESULT)                                     # analyzer -> voiceover
def result(data):
    busy["on"] = False
    emit("model1_view_result", data, to="viewer")         # boxes + alerts for the React page
    objs = sorted({r["name"] or r["label"] for r in data["results"]})
    print(f"[server] {', '.join(objs) or 'nothing'} | alerts: {data['alerts']}")
    for a in data["alerts"]:
        speak(a)


@sio.on("disconnect")
def disconnect():
    analyzers.discard(request.sid)


if __name__ == "__main__":
    print(f"[server] http://127.0.0.1:{PORT}")
    sio.run(app, host="0.0.0.0", port=PORT, allow_unsafe_werkzeug=True)