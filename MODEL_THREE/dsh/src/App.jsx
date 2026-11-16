import { useEffect, useRef, useState } from "react";
import { io } from "socket.io-client";

const SERVER = import.meta.env.VITE_SERVER || "http://127.0.0.1:6660";
const RESULT_MAX_AGE = 1500; // ms - hide boxes if no fresh result

function boxColor(r, multiple) {
  if (r.label === "helmet") return "#ff3b3b";
  if (r.label === "no helmet") return "#2ecc71";
  return multiple ? "#ff3b3b" : "#2ecc71"; // person
}

export default function App() {
  const canvasRef = useRef(null);
  const resultRef = useRef({ results: [], alerts: [], people: 0, t: 0 });
  const framesRef = useRef({ count: 0, last: performance.now() });

  const [connected, setConnected] = useState(false);
  const [fps, setFps] = useState(0);
  const [info, setInfo] = useState({ alerts: [], people: 0, results: [] });
  const [hasFrame, setHasFrame] = useState(false);

  useEffect(() => {
    const socket = io(SERVER, { transports: ["websocket", "polling"] });

    socket.on("connect", () => {
      setConnected(true);
      socket.emit("register", "viewer");
    });
    socket.on("disconnect", () => setConnected(false));

    // ---- live frame (raw JPEG bytes) ----
    socket.on("apex_view_frame", async (data) => {
      try {
        const blob = new Blob([data], { type: "image/jpeg" });
        const bmp = await createImageBitmap(blob);
        const canvas = canvasRef.current;
        if (!canvas) return;
        if (canvas.width !== bmp.width) {
          canvas.width = bmp.width;
          canvas.height = bmp.height;
        }
        const ctx = canvas.getContext("2d");
        ctx.drawImage(bmp, 0, 0);

        // boxes from the latest analyzer result
        const res = resultRef.current;
        if (performance.now() - res.t < RESULT_MAX_AGE) {
          const multiple = res.people >= 2;
          ctx.lineWidth = 2;
          ctx.font = "14px sans-serif";
          for (const r of res.results) {
            const [x1, y1, x2, y2] = r.box;
            const color = boxColor(r, multiple);
            ctx.strokeStyle = color;
            ctx.fillStyle = color;
            ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);
            ctx.fillText(`${r.label.toUpperCase()} ${r.confidence}`, x1, Math.max(14, y1 - 6));
          }
        }
        bmp.close();

        setHasFrame(true);
        const f = framesRef.current;
        f.count += 1;
        const now = performance.now();
        if (now - f.last >= 1000) {
          setFps(Math.round((f.count * 1000) / (now - f.last)));
          f.count = 0;
          f.last = now;
        }
      } catch (e) {
        console.error("frame error", e);
      }
    });

    // ---- analyzer result ----
    socket.on("apex_view_result", (d) => {
      resultRef.current = {
        results: d.results || [],
        alerts: d.alerts || [],
        people: d.people ?? (d.results || []).filter((r) => r.label === "person").length,
        t: performance.now(),
      };
      setInfo({
        alerts: d.alerts || [],
        people: resultRef.current.people,
        results: d.results || [],
      });
    });

    return () => socket.disconnect();
  }, []);

  const alerting = info.alerts.length > 0;

  return (
    <div className="page">
      <header>
        <h1>APEX EDGE – ATM SECURITY</h1>
        <div className="badges">
          <span className={`badge ${connected ? "ok" : "bad"}`}>
            {connected ? "Server connected" : "Server offline"}
          </span>
          <span className="badge">{fps} FPS</span>
        </div>
      </header>

      <main>
        <section className="video">
          <canvas ref={canvasRef} width={640} height={480} />
          {!hasFrame && <div className="placeholder">Waiting for camera frames…</div>}
          {alerting && <div className="alert-banner">⚠ {info.alerts.join(" | ")}</div>}
        </section>

        <aside>
          <div className={`card status ${alerting ? "bad" : "ok"}`}>
            SYSTEM STATUS: {alerting ? "ALERT" : "MONITORING"}
          </div>

          <div className="card">
            <h3>People count</h3>
            <div className={`big ${info.people >= 2 ? "red" : "green"}`}>{info.people}</div>
          </div>

          <div className="card">
            <h3>Alerts</h3>
            {info.alerts.length === 0 ? (
              <p className="muted">No active alerts</p>
            ) : (
              <ul>
                {info.alerts.map((a) => (
                  <li key={a} className="red">{a}</li>
                ))}
              </ul>
            )}
          </div>

          <div className="card">
            <h3>Detections</h3>
            {info.results.length === 0 ? (
              <p className="muted">Nothing detected</p>
            ) : (
              <ul>
                {info.results.map((r, i) => (
                  <li key={i}>
                    {r.label} <span className="muted">({r.confidence})</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </aside>
      </main>
    </div>
  );
}