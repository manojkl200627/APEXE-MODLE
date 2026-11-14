import { useEffect, useRef, useState } from "react";
import { io } from "socket.io-client";

const SERVER = import.meta.env.VITE_SERVER || `http://10.231.30.38:7770`;
const SHARP = ["knife", "scissors"];

function boxColor(r) {
  if (SHARP.includes(r.label)) return "#ef4444";          // red    = sharp object
  if (r.label === "person") return r.name === "Unknown" ? "#f59e0b" : "#3b82f6"; // orange = unknown, blue = known
  return "#22c55e";                                        // green  = other objects
}

function drawBoxes(ctx, results) {
  ctx.lineWidth = 3;
  ctx.font = "bold 18px sans-serif";
  for (const r of results) {
    const [x1, y1, x2, y2] = r.box;
    const color = boxColor(r);
    const text = `${r.name || r.label} ${r.confidence}`;
    ctx.strokeStyle = color;
    ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);
    const w = ctx.measureText(text).width + 8;
    ctx.fillStyle = color;
    ctx.fillRect(x1, Math.max(y1 - 24, 0), w, 24);
    ctx.fillStyle = "#fff";
    ctx.fillText(text, x1 + 4, Math.max(y1 - 6, 18));
  }
}

export default function App() {
  const canvasRef = useRef(null);
  const resultRef = useRef({ results: [], alerts: [] });
  const showBoxesRef = useRef(true);
  const fpsRef = useRef({ count: 0, t: performance.now() });

  const [connected, setConnected] = useState(false);
  const [fps, setFps] = useState(0);
  const [showBoxes, setShowBoxes] = useState(true);
  const [alerts, setAlerts] = useState([]);
  const [objects, setObjects] = useState([]);
  const [log, setLog] = useState([]);

  useEffect(() => {
    showBoxesRef.current = showBoxes;
  }, [showBoxes]);

  useEffect(() => {
    const socket = io(SERVER);
    let drawing = false;

    socket.on("connect", () => {
      setConnected(true);
      socket.emit("register", "viewer");
    });
    socket.on("disconnect", () => setConnected(false));

    // live picture (raw JPEG bytes from the camera)
    socket.on("model1_view_frame", async (buf) => {
      if (drawing) return;                       // skip frames if we are behind
      drawing = true;
      try {
        const bmp = await createImageBitmap(new Blob([buf], { type: "image/jpeg" }));
        const canvas = canvasRef.current;
        if (canvas) {
          if (canvas.width !== bmp.width) canvas.width = bmp.width;
          if (canvas.height !== bmp.height) canvas.height = bmp.height;
          const ctx = canvas.getContext("2d");
          ctx.drawImage(bmp, 0, 0);
          if (showBoxesRef.current) drawBoxes(ctx, resultRef.current.results);
        }
        bmp.close();

        const f = fpsRef.current;
        f.count++;
        const now = performance.now();
        if (now - f.t >= 1000) {
          setFps(Math.round((f.count * 1000) / (now - f.t)));
          f.count = 0;
          f.t = now;
        }
      } finally {
        drawing = false;
      }
    });

    // analysis result (boxes + alerts) for the latest frames
    socket.on("model1_view_result", (d) => {
      resultRef.current = d;
      setAlerts(d.alerts);
      setObjects([...new Set(d.results.map((r) => r.name || r.label))]);
      if (d.alerts.length) {
        const time = new Date().toLocaleTimeString();
        setLog((old) => [...d.alerts.map((a) => ({ a, time })), ...old].slice(0, 10));
      }
    });

    return () => socket.disconnect();
  }, []);

  return (
    <div className="app">
      <header>
        <h1>Live Detection</h1>
        <span className={`pill ${connected ? "ok" : "bad"}`}>
          {connected ? `connected · ${fps} fps` : "disconnected"}
        </span>
      </header>

      <main>
        <div className="video">
          <canvas ref={canvasRef} width={960} height={540} />
          {alerts.length > 0 && (
            <div className="banner">{alerts.join("  •  ")}</div>
          )}
          {connected && fps === 0 && (
            <div className="waiting">Waiting for camera frames…</div>
          )}
        </div>

        <aside>
          <label className="toggle">
            <input
              type="checkbox"
              checked={showBoxes}
              onChange={(e) => setShowBoxes(e.target.checked)}
            />
            Show boxes
          </label>

          <h3>Detected now</h3>
          <div className="chips">
            {objects.length ? objects.map((o) => <span key={o}>{o}</span>) : <em>nothing</em>}
          </div>

          <h3>Recent alerts</h3>
          <ul className="log">
            {log.length ? (
              log.map((l, i) => (
                <li key={i}>
                  <b>{l.a}</b> <small>{l.time}</small>
                </li>
              ))
            ) : (
              <em>none</em>
            )}
          </ul>

          <div className="legend">
            <i style={{ background: "#22c55e" }} /> object
            <i style={{ background: "#3b82f6" }} /> known person
            <i style={{ background: "#f59e0b" }} /> unknown person
            <i style={{ background: "#ef4444" }} /> sharp object
          </div>
        </aside>
      </main>
    </div>
  );
}