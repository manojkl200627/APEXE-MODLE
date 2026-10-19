// Simple viewer: live frames + snapshot + analysed result.
// Setup:  npm install socket.io-client
// Put this file at src/App.jsx (Vite / Create React App).
// Server address: edit SERVER below or set VITE_SERVER in a .env file.

import { useEffect, useRef, useState } from "react";
import { io } from "socket.io-client";

const SERVER = import.meta.env?.VITE_SERVER || "http://127.0.0.1:8000";

// Socket.IO event names (must match the Python files)
const EVENT_VIDEO_FRAME = "model1_video_frame"; // live camera frames
const EVENT_SNAPSHOT = "model1_snapshot";       // snapshot frame (H pressed)
const EVENT_RESULT = "model2_result";           // analysed JSON + annotated image

// binary data from Socket.IO -> temporary image URL
function toUrl(bytes) {
  return URL.createObjectURL(new Blob([bytes], { type: "image/jpeg" }));
}

const css = `
  :root {
    --bg: #f5f6f8; --card: #ffffff; --text: #1c2430; --muted: #66707d;
    --line: #d9dde3; --accent: #1f6feb; --ok: #1a8f4c; --bad: #c0392b;
    --shot: #0b1220;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg: #12161c; --card: #1b212a; --text: #e6e9ee; --muted: #9aa4b2;
      --line: #2e3744; --accent: #5b9bff; --ok: #4cc38a; --bad: #ff7b6b;
      --shot: #05080d;
    }
  }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--text);
         font-family: system-ui, -apple-system, "Segoe UI", sans-serif; }
  .page { max-width: 1200px; margin: 0 auto; padding: 20px; }
  header { display: flex; align-items: center; justify-content: space-between;
           margin-bottom: 16px; }
  h1 { font-size: 20px; margin: 0; font-weight: 600; }
  h2 { font-size: 15px; margin: 0 0 10px; font-weight: 600; }
  .status { font-size: 14px; color: var(--muted); display: flex; align-items: center; gap: 8px; }
  .dot { width: 10px; height: 10px; border-radius: 50%; background: var(--bad); }
  .dot.on { background: var(--ok); }
  .grid { display: grid; gap: 16px; grid-template-columns: 1fr 1fr; }
  .wide { grid-column: 1 / -1; }
  @media (max-width: 800px) { .grid { grid-template-columns: 1fr; } }
  .card { background: var(--card); border: 1px solid var(--line);
          border-radius: 8px; padding: 14px; }
  .view { background: var(--shot); border-radius: 6px; aspect-ratio: 16 / 9;
          display: flex; align-items: center; justify-content: center; overflow: hidden; }
  .view img { width: 100%; height: 100%; object-fit: contain; display: block; }
  .empty { color: var(--muted); font-size: 14px; padding: 16px; text-align: center; }
  .meta { font-size: 13px; color: var(--muted); margin-top: 8px; }
  .rows { display: grid; grid-template-columns: 140px 1fr; gap: 8px 12px; font-size: 14px; }
  .rows dt { color: var(--muted); }
  .rows dd { margin: 0; display: flex; flex-wrap: wrap; gap: 6px; }
  .chip { border: 1px solid var(--line); border-radius: 999px; padding: 2px 10px; font-size: 13px; }
  pre { margin: 12px 0 0; padding: 10px; border-radius: 6px; overflow: auto;
        background: var(--bg); border: 1px solid var(--line); font-size: 13px; }
`;

export default function App() {
  const [connected, setConnected] = useState(false);
  const [liveUrl, setLiveUrl] = useState(null);
  const [fps, setFps] = useState(0);
  const [snapshot, setSnapshot] = useState(null); // { id, url }
  const [result, setResult] = useState(null);     // { id, data, url }

  const liveRef = useRef(null);
  const snapRef = useRef(null);
  const resultRef = useRef(null);
  const frameCount = useRef(0);

  useEffect(() => {
    const socket = io(SERVER, { transports: ["websocket"] });

    socket.on("connect", () => setConnected(true));
    socket.on("disconnect", () => setConnected(false));

    // live frames
    socket.on(EVENT_VIDEO_FRAME, (bytes) => {
      const url = toUrl(bytes);
      if (liveRef.current) URL.revokeObjectURL(liveRef.current);
      liveRef.current = url;
      frameCount.current += 1;
      setLiveUrl(url);
    });

    // snapshot sent from the camera
    socket.on(EVENT_SNAPSHOT, (msg) => {
      const url = toUrl(msg.image);
      if (snapRef.current) URL.revokeObjectURL(snapRef.current);
      snapRef.current = url;
      setSnapshot({ id: msg.snapshot_id, url });
      setResult(null); // waiting for the analysis of this new snapshot
    });

    // analysed data + annotated snapshot
    socket.on(EVENT_RESULT, (msg) => {
      const url = toUrl(msg.image);
      if (resultRef.current) URL.revokeObjectURL(resultRef.current);
      resultRef.current = url;
      setResult({ id: msg.snapshot_id, data: msg.data || {}, url });
    });

    // frames per second counter
    const timer = setInterval(() => {
      setFps(frameCount.current);
      frameCount.current = 0;
    }, 1000);

    return () => {
      clearInterval(timer);
      socket.disconnect();
    };
  }, []);

  const d = result?.data || {};
  const list = (v) => (Array.isArray(v) ? v : v !== undefined ? [v] : []);

  return (
    <>
      <style>{css}</style>
      <div className="page">
        <header>
          <h1>Smart parking viewer</h1>
          <div className="status">
            <span className={"dot" + (connected ? " on" : "")} />
            {connected ? `Connected, ${fps} fps` : "Not connected"}
          </div>
        </header>

        <div className="grid">
          {/* live frames */}
          <section className="card wide">
            <h2>Live camera</h2>
            <div className="view">
              {liveUrl ? (
                <img src={liveUrl} alt="Live camera" />
              ) : (
                <div className="empty">Waiting for frames. Start model1_camera.py.</div>
              )}
            </div>
          </section>

          {/* snapshot as sent by the camera */}
          <section className="card">
            <h2>Snapshot</h2>
            <div className="view">
              {snapshot ? (
                <img src={snapshot.url} alt="Snapshot" />
              ) : (
                <div className="empty">Type h in the camera terminal to send a snapshot.</div>
              )}
            </div>
            {snapshot && <div className="meta">Snapshot {snapshot.id}</div>}
          </section>

          {/* analysed snapshot with boxes */}
          <section className="card">
            <h2>Analysed snapshot</h2>
            <div className="view">
              {result ? (
                <img src={result.url} alt="Analysed snapshot" />
              ) : (
                <div className="empty">
                  {snapshot ? "Analysing, please wait..." : "No analysis yet."}
                </div>
              )}
            </div>
            {result && <div className="meta">Result for {result.id}</div>}
          </section>

          {/* analysed data */}
          <section className="card wide">
            <h2>Analysed data</h2>
            {result ? (
              <>
                {Object.keys(d).length === 0 ? (
                  <div className="empty">Nothing was detected in this snapshot.</div>
                ) : (
                  <dl className="rows">
                    {d.vehicle_type && (<><dt>Vehicle type</dt>
                      <dd>{list(d.vehicle_type).map((v, i) => <span className="chip" key={i}>{v}</span>)}</dd></>)}
                    {d.number_plate && (<><dt>Number plate</dt>
                      <dd>{list(d.number_plate).map((v, i) => <span className="chip" key={i}>{v}</span>)}</dd></>)}
                    {d.person !== undefined && (<><dt>People</dt>
                      <dd><span className="chip">{d.person}</span></dd></>)}
                    {d.card_number && (<><dt>Card number</dt>
                      <dd>{list(d.card_number).map((v, i) => <span className="chip" key={i}>{v}</span>)}</dd></>)}
                    {d.object && (<><dt>Other objects</dt>
                      <dd>{list(d.object).map((v, i) => <span className="chip" key={i}>{v}</span>)}</dd></>)}
                  </dl>
                )}
                <pre>{JSON.stringify(d, null, 2)}</pre>
              </>
            ) : (
              <div className="empty">The result appears here after a snapshot is analysed.</div>
            )}
          </section>
        </div>
      </div>
    </>
  );
}
