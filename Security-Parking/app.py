
# from fastapi import FastAPI
# from contextlib import asynccontextmanager
# import subprocess
# import threading
# import json
# import sys

# process = None


# def read_detection_output():
#     if process is None or process.stdout is None:
#         return

#     for line in process.stdout:
#         line = line.strip()

#         if not line:
#             continue

#         try:
#             data = json.loads(line)
#             print("Detection received:", data, flush=True)
#         except json.JSONDecodeError:
#             print("AI:", line, flush=True)


# @asynccontextmanager
# async def lifespan(app: FastAPI):
#     global process

#     process = subprocess.Popen(
#         [sys.executable, "-u", "main.py"],
#         stdout=subprocess.PIPE,
#         stderr=None,
#         text=True,
#         encoding="utf-8",
#         errors="replace",
#         bufsize=1
#     )

#     reader = threading.Thread(
#         target=read_detection_output,
#         daemon=True
#     )
#     reader.start()

#     try:
#         yield
#     finally:
#         if process and process.poll() is None:
#             process.terminate()
#             process.wait()


# app = FastAPI(lifespan=lifespan)


# @app.get("/")
# def home():
#     return {"message": "Vehicle detection API is running"}




"""
app.py - the FastAPI server.

Run:   python app.py        then open   http://127.0.0.1:8000

main.py (the AI) sends its output to two routes:

  WS    /liveStr            camera frames (JPEG). Every frame that arrives is broadcast to
                            everybody else connected to /liveStr (for example the browser page).
  POST  /receiveDataJson    the detected data as JSON,
                            e.g. {"vehicle_type": "car", "number_plate": "KA01AB1234"}
  GET   /receiveDataJson    returns the latest detected data

  GET   /                   a simple page showing the live video and the latest data
"""

import asyncio
import os
import time

import uvicorn
from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

app = FastAPI(title="Smart Parking")
app.add_middleware(CORSMiddleware, allow_methods=["GET"], allow_headers=["*"],
                   allow_origins=["http://localhost:3000", "http://localhost:5173"])

viewers = {}                               # everybody connected to /liveStr: websocket -> its own queue
latest = {"time": None, "data": {}}        # the latest JSON received


# ----------------------------- /liveStr  (frames) ------------------------
async def deliver(ws: WebSocket, queue: asyncio.Queue):
    """Sends queued frames to ONE connection. A slow connection only skips frames."""
    try:
        while True:
            await ws.send_bytes(await queue.get())
    except Exception:
        pass


@app.websocket("/liveStr")
async def live_str(ws: WebSocket):
    await ws.accept()
    queue = asyncio.Queue(maxsize=2)
    viewers[ws] = queue
    task = asyncio.create_task(deliver(ws, queue))
    try:
        while True:
            frame = await ws.receive_bytes()            # a frame from main.py
            for other, other_queue in viewers.items():  # broadcast to everybody else
                if other is not ws:
                    if other_queue.full():
                        other_queue.get_nowait()        # drop the oldest frame
                    other_queue.put_nowait(frame)
    except Exception:
        pass
    finally:
        viewers.pop(ws, None)
        task.cancel()


# ----------------------------- /receiveDataJson  (detected data) ---------
@app.post("/receiveDataJson")
async def receive_data_json(data: dict):
    latest["time"] = time.strftime("%H:%M:%S")
    latest["data"] = data
    return {"ok": True}


@app.get("/receiveDataJson")
async def get_data_json():
    return latest


# ----------------------------- the page ----------------------------------
@app.get("/", response_class=HTMLResponse)
async def page():
    return PAGE


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Smart Parking Live</title>
<style>
:root{--bg:#f4f5f7;--panel:#fff;--text:#16181d;--muted:#6b7280;--line:#e2e5ea;--ok:#16a34a;--bad:#dc2626}
@media (prefers-color-scheme:dark){:root{--bg:#0f1115;--panel:#181b21;--text:#e8eaed;--muted:#9aa1ac;--line:#2a2e36;--ok:#22c55e;--bad:#f87171}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
header{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:14px 16px;border-bottom:1px solid var(--line);background:var(--panel)}
h1{font-size:17px;margin:0}
.pills{display:flex;gap:8px}
.pill{display:inline-flex;align-items:center;gap:6px;padding:3px 10px;border:1px solid var(--line);border-radius:999px;font-size:13px;color:var(--muted)}
.dot{width:8px;height:8px;border-radius:50%;background:var(--bad)}
.on .dot{background:var(--ok)}
main{display:grid;grid-template-columns:minmax(0,2fr) minmax(0,1fr);gap:16px;padding:16px;max-width:1400px;margin:0 auto}
@media (max-width:800px){main{grid-template-columns:1fr}}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;overflow:hidden;align-self:start}
.card h2{display:flex;justify-content:space-between;font-size:12px;font-weight:600;color:var(--muted);text-transform:uppercase;letter-spacing:.05em;margin:0;padding:10px 14px;border-bottom:1px solid var(--line)}
.card h2 span{text-transform:none;letter-spacing:0;font-weight:400}
.stage{background:#000;aspect-ratio:16/9;display:flex;align-items:center;justify-content:center}
.stage img{width:100%;height:100%;object-fit:contain;display:none}
.wait{color:#9aa1ac;font-size:14px}
pre{margin:0;padding:12px 14px;font:13px/1.5 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;white-space:pre-wrap;word-break:break-word;min-height:4em}
</style>
</head>
<body>
<header>
  <h1>Smart Parking Live</h1>
  <div class="pills">
    <span class="pill" id="pCam"><span class="dot"></span><span class="t">Camera offline</span></span>
    <span class="pill" id="pFps">0 fps</span>
  </div>
</header>
<main>
  <section class="card">
    <h2>Live camera <span>/liveStr</span></h2>
    <div class="stage"><span class="wait" id="wait">Waiting for camera...</span><img id="video" alt="Live camera"></div>
  </section>
  <section class="card">
    <h2>Detected data <span id="time">/receiveDataJson</span></h2>
    <pre id="json">Waiting for data...</pre>
  </section>
</main>
<script>
const $ = id => document.getElementById(id);
let frames = 0, lastFrame = 0;

// frames: WebSocket /liveStr
function connect() {
  const ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/liveStr');
  ws.onmessage = e => {
    const img = $('video'), old = img.src;
    img.src = URL.createObjectURL(e.data);
    img.style.display = 'block';
    $('wait').style.display = 'none';
    if (old.startsWith('blob:')) URL.revokeObjectURL(old);
    frames++;
    lastFrame = Date.now();
    status();
  };
  ws.onclose = () => setTimeout(connect, 2000);
}
connect();

// data: GET /receiveDataJson, twice a second
async function poll() {
  try {
    const r = await fetch('/receiveDataJson', {cache: 'no-store'});
    const j = await r.json();
    $('json').textContent = !j.time ? 'Waiting for data...'
      : Object.keys(j.data).length ? JSON.stringify(j.data, null, 2) : 'Nothing detected';
    $('time').textContent = j.time ? 'updated ' + j.time : '/receiveDataJson';
  } catch (e) {}
}
setInterval(poll, 500);
poll();

// status: the camera is "online" while frames keep arriving
function status() {
  const on = Date.now() - lastFrame < 3000;
  $('pCam').classList.toggle('on', on);
  $('pCam').querySelector('.t').textContent = on ? 'Camera online' : 'Camera offline';
  if (!on) {
    $('video').style.display = 'none';
    $('wait').style.display = '';
    $('wait').textContent = 'Waiting for camera...';
  }
}
setInterval(() => {
  status();
  $('pFps').textContent = frames + ' fps';
  frames = 0;
}, 1000);
</script>
</body>
</html>
"""


if __name__ == "__main__":
    uvicorn.run(app, host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")))