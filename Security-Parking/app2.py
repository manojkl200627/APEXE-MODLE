
import os
import time
import socketio
import uvicorn

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware

fastapi_app = FastAPI(title="Smart Parking")

fastapi_app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:5173",
        "http://localhost:8000",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)

sio = socketio.AsyncServer(
    async_mode="asgi",
    cors_allowed_origins=[
        "http://localhost:3000",
        "http://localhost:5173",
        "http://localhost:8000",
    ],
    max_http_buffer_size=10_000_000,
)

latest = {"time": None, "data": {}}


@sio.event
async def connect(sid, environ, auth=None):
    print("Connected:", sid)

    # Send the latest detection to a newly connected browser.
    await sio.emit("detection_update", latest, to=sid)


@sio.event
async def disconnect(sid, reason=None):
    print("Disconnected:", sid)


# AI -> server -> browser: binary JPEG frames
@sio.on("video_frame")
async def video_frame(sid, frame):
    await sio.emit("video_frame", frame, skip_sid=sid)


# AI -> server -> browser: detection JSON
@sio.on("detection_data")
async def detection_data(sid, data):
    latest["time"] = time.strftime("%H:%M:%S")
    latest["data"] = data

    await sio.emit("detection_update", latest)


PAGE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Smart Parking</title>

    <script src="https://cdn.socket.io/4.8.1/socket.io.min.js"></script>

    <style>
        body {
            font-family: Arial, sans-serif;
            background: #111827;
            color: white;
            margin: 0;
            padding: 30px;
        }

        h1 {
            color: #38bdf8;
        }

        .container {
            display: flex;
            gap: 20px;
            flex-wrap: wrap;
        }

        .box {
            background: #1f2937;
            padding: 20px;
            border-radius: 12px;
            flex: 1;
            min-width: 280px;
        }

        img {
            width: 100%;
            max-width: 640px;
            border-radius: 8px;
            background: black;
        }

        p {
            padding: 12px;
            background: #374151;
            border-radius: 6px;
        }

        span {
            color: #38bdf8;
        }

        #status {
            color: #fbbf24;
        }

        pre {
            white-space: pre-wrap;
            overflow-wrap: anywhere;
        }
    </style>
</head>

<body>
    <h1>Smart Parking Dashboard</h1>
    <p id="status">Connecting...</p>

    <div class="container">
        <div class="box">
            <h2>Live Camera Frame</h2>
            <img id="video" alt="Waiting for video frame...">
        </div>

        <div class="box">
            <h2>Detection Results</h2>

            <p>Vehicle: <span id="vehicle">null</span></p>
            <p>Card: <span id="card">null</span></p>
            <p>Number Plate: <span id="plate">null</span></p>
            <p>Updated: <span id="time">--</span></p>

            <h3>Raw Data</h3>
            <pre id="raw">{}</pre>
        </div>
    </div>

    <script>
        const socket = io();

        socket.on("connect", () => {
            document.getElementById("status").textContent =
                "Connected to server";
        });

        socket.on("disconnect", () => {
            document.getElementById("status").textContent =
                "Disconnected from server";
        });

        // Receive detection JSON from Python
        
socket.on("detection_update", (result) => {
    const data = result.data || {};

    document.getElementById("vehicle").textContent =
        data.vehicle_type ?? "null";

    document.getElementById("card").textContent =
        data.card_number ?? data.card ?? "null";

    document.getElementById("plate").textContent =
        data.number_plate ?? data.plate ?? "null";

    document.getElementById("time").textContent =
        result.time ?? "--";

    document.getElementById("raw").textContent =
        JSON.stringify(result, null, 2);
});


        // Receive binary JPEG frames from Python
        
socket.on("video_frame", (frame) => {
    const blob = new Blob([frame], {
        type: "image/jpeg"
    });

    const url = URL.createObjectURL(blob);
    const img = document.getElementById("video");
    const oldUrl = img.dataset.url;

    img.onload = () => {
        if (oldUrl) URL.revokeObjectURL(oldUrl);
    };

    img.dataset.url = url;
    img.src = url;
});

    </script>
</body>
</html>
"""


@fastapi_app.get("/", response_class=HTMLResponse)
async def page():
    return PAGE


# Socket.IO handles its events and forwards other HTTP
# requests to FastAPI, including the "/" page.
app = socketio.ASGIApp(sio, other_asgi_app=fastapi_app)


if __name__ == "__main__":
    uvicorn.run(
        app,
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
    )