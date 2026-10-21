
import socketio
import uvicorn
from fastapi import FastAPI

sio = socketio.AsyncServer(
    async_mode="asgi",
    cors_allowed_origins="*",
    max_http_buffer_size=20 * 1024 * 1024,
)

fastapi_app = FastAPI()


@fastapi_app.get("/")
async def home():
    return {"status": "APEXE server model 1 running"}


@sio.event
async def connect(sid, environ, auth=None):
    print("[CONNECTED]", sid)


@sio.event
async def disconnect(sid, reason=None):
    print("[DISCONNECTED]", sid)


@sio.on("model1_video_frame")
async def relay_video(sid, data):
    await sio.emit("model1_video_frame", data, skip_sid=sid)


@sio.on("model1_snapshot")
async def relay_snapshot(sid, data):
    print("[SNAPSHOT] Received; forwarding to analyzer")
    await sio.emit("model1_snapshot", data, skip_sid=sid)


@sio.on("model2_result")
async def relay_result(sid, data):
    print("[RESULT] Received; forwarding to camera")
    await sio.emit("model2_result", data, skip_sid=sid)


app = socketio.ASGIApp(
    sio,
    other_asgi_app=fastapi_app,
)


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8880)
