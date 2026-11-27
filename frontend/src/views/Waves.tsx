import { useEffect, useMemo, useRef, useState } from "react";
import { api3, type Waves as WavesData } from "../api";

const ROW = 26, NAME_W = 170;

function fmtVal(v: string, width: number, radix: string): string {
  if (width === 1 || /[xz]/i.test(v)) return v;
  const n = BigInt("0b" + v);
  if (radix === "hex") return "0x" + n.toString(16);
  if (radix === "signed") { const s = n >= 1n << BigInt(width - 1) ? n - (1n << BigInt(width)) : n; return s.toString(); }
  return n.toString();
}

export function Waves({ runId }: { runId: string | null }) {
  const [data, setData] = useState<WavesData | null>(null);
  const [error, setError] = useState("");
  const [view, setView] = useState({ t0: 0, t1: 200_000 });
  const [radix, setRadix] = useState("signed");
  const [cursor, setCursor] = useState<number | null>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    if (!runId) return;
    setData(null); setError("");
    api3.waves(runId).then((d) => { setData(d); setView({ t0: 0, t1: Math.min(d.end, 200_000) }); }).catch((e) => setError(String(e)));
  }, [runId]);
  const signals = useMemo(() => data?.signals ?? [], [data]);

  useEffect(() => {
    const c = canvas.current;
    if (!c || !data) return;
    const dpr = window.devicePixelRatio, W = c.clientWidth, H = signals.length * ROW + 24;
    c.width = W * dpr; c.height = H * dpr; c.style.height = `${H}px`;
    const g = c.getContext("2d")!;
    g.scale(dpr, dpr);
    g.fillStyle = "#0d1117"; g.fillRect(0, 0, W, H);
    const plotW = W - NAME_W, span = view.t1 - view.t0;
    const X = (t: number) => NAME_W + ((t - view.t0) / span) * plotW;
    g.font = "11px ui-monospace, monospace";
    g.fillStyle = "#8b949e";  // time axis in ns
    for (let k = 0; k <= 10; k++) {
      const t = view.t0 + (span * k) / 10;
      g.fillText(`${((t * data.timescale_ps) / 1000).toFixed(1)} ns`, X(t) + 2, 12);
      g.fillRect(X(t), 16, 1, H);
    }
    signals.forEach((s, i) => {
      const y = 24 + i * ROW, hi = y + 4, lo = y + ROW - 6;
      g.fillStyle = "#c9d1d9";
      g.fillText(`${s.name}`, 6, y + ROW / 2 + 2);
      g.strokeStyle = s.width === 1 ? "#3fb950" : "#58a6ff";
      g.fillStyle = "#c9d1d9";
      const ch = s.changes;
      for (let k = 0; k < ch.length; k++) {
        const ta = ch[k][0], tb = k + 1 < ch.length ? ch[k + 1][0] : data.end;
        if (tb < view.t0 || ta > view.t1) continue;
        const xa = Math.max(X(ta), NAME_W), xb = Math.min(X(tb), W), v = ch[k][1];
        g.beginPath();
        if (s.width === 1) {
          const yy = v === "1" ? hi : v === "0" ? lo : (hi + lo) / 2;
          g.moveTo(xa, yy); g.lineTo(xb, yy);
          if (k + 1 < ch.length && X(tb) <= W) { const nv = ch[k + 1][1]; g.lineTo(xb, nv === "1" ? hi : nv === "0" ? lo : (hi + lo) / 2); }
        } else {
          g.moveTo(xa + 2, hi); g.lineTo(xb - 2, hi); g.lineTo(xb, (hi + lo) / 2); g.lineTo(xb - 2, lo); g.lineTo(xa + 2, lo); g.lineTo(xa, (hi + lo) / 2); g.closePath();
          if (xb - xa > 40) g.fillText(fmtVal(v, s.width, radix), xa + 4, y + ROW / 2 + 2);
        }
        g.stroke();
      }
    });
    if (cursor !== null) { g.fillStyle = "#f0883e"; g.fillRect(X(cursor), 16, 1, H); }
  }, [data, view, radix, cursor, signals]);

  if (!runId) return <p style={{ opacity: 0.7 }}>Pick a run on the Dashboard.</p>;
  if (error) return <p style={{ color: "#f85149" }}>{error}</p>;
  if (!data) return <p>loading…</p>;
  const toT = (e: React.MouseEvent) => {
    const r = (e.target as HTMLCanvasElement).getBoundingClientRect(), x = e.clientX - r.left - NAME_W;
    return view.t0 + (x / (r.width - NAME_W)) * (view.t1 - view.t0);
  };
  const valueAt = (s: (typeof signals)[number], t: number) => {
    let v = s.changes[0]?.[1] ?? "x";
    for (const [tt, vv] of s.changes) { if (tt > t) break; v = vv; }
    return fmtVal(v, s.width, radix);
  };
  return (
    <div>
      <div style={{ display: "flex", gap: 8, marginBottom: 8, alignItems: "center", fontSize: 12 }}>
        <span>{data.file} · Icarus Verilog via cocotb · {signals.length} signals · {((data.end * data.timescale_ps) / 1e6).toFixed(2)} µs</span>
        <button onClick={() => setView((v) => ({ t0: v.t0, t1: v.t0 + (v.t1 - v.t0) / 2 }))}>zoom in</button>
        <button onClick={() => setView((v) => ({ t0: v.t0, t1: Math.min(data.end, v.t0 + (v.t1 - v.t0) * 2) }))}>zoom out</button>
        <button onClick={() => setView((v) => { const d = v.t1 - v.t0; return { t0: Math.max(0, v.t0 - d / 2), t1: Math.max(d, v.t1 - d / 2) }; })}>◀</button>
        <button onClick={() => setView((v) => { const d = v.t1 - v.t0; return { t0: Math.min(data.end - d, v.t0 + d / 2), t1: Math.min(data.end, v.t1 + d / 2) }; })}>▶</button>
        <select value={radix} onChange={(e) => setRadix(e.target.value)}><option value="signed">signed</option><option value="unsigned">unsigned</option><option value="hex">hex</option></select>
      </div>
      <canvas ref={canvas} style={{ width: "100%", display: "block", border: "1px solid #21262d", borderRadius: 6 }} onClick={(e) => setCursor(toT(e))} />
      {cursor !== null && (
        <div style={{ fontSize: 12, marginTop: 8 }}>
          cursor {((cursor * data.timescale_ps) / 1000).toFixed(2)} ns: {signals.map((s) => `${s.name}=${valueAt(s, cursor)}`).join("  ")}
        </div>
      )}
    </div>
  );
}
