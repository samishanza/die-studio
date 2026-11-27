import { useEffect, useState } from "react";
import { api3, type Floorplan as FP, type HeatmapData } from "../api";
import { ramp } from "./layoutGl";

export function Floorplan({ runId }: { runId: string | null }) {
  const [fp, setFp] = useState<FP | null>(null);
  const [density, setDensity] = useState<HeatmapData | null>(null);
  const [error, setError] = useState("");
  const [hover, setHover] = useState("");
  useEffect(() => {
    if (!runId) return;
    setFp(null); setError(""); setDensity(null);
    api3.floorplan(runId).then(setFp).catch((e) => setError(String(e)));
    api3.heatmaps(runId).then((h) => setDensity(h.Placement ?? null)).catch(() => {});
  }, [runId]);
  if (!runId) return <p style={{ opacity: 0.7 }}>Pick a run on the Dashboard.</p>;
  if (error) return <p style={{ color: "#f85149" }}>{error}</p>;
  if (!fp) return <p>loading…</p>;
  const [x0, y0, x1, y1] = fp.die, pad = 6, W = x1 - x0 + 2 * pad, H = y1 - y0 + 2 * pad;
  const Y = (y: number) => y1 + pad - y;  // SVG y grows downward
  const max = density ? Math.max(...density.bins.map((b) => b[4])) : 1;
  return (
    <div style={{ display: "flex", gap: 16 }}>
      <svg viewBox={`${x0 - pad} 0 ${W} ${H}`} style={{ width: "min(70vh, 60vw)", background: "#010409", border: "1px solid #21262d", borderRadius: 6 }}>
        <rect x={x0} y={Y(y1)} width={x1 - x0} height={y1 - y0} fill="none" stroke="#8b949e" strokeWidth={0.4} />
        {fp.core && <rect x={fp.core[0]} y={Y(fp.core[3])} width={fp.core[2] - fp.core[0]} height={fp.core[3] - fp.core[1]} fill="none" stroke="#58a6ff" strokeWidth={0.3} strokeDasharray="1 1" />}
        {density?.bins.map(([a, b, c, d, v], i) => { const [r, g, bl] = ramp(v / max); return <rect key={i} x={a} y={Y(d)} width={c - a} height={d - b} fill={`rgb(${r * 255},${g * 255},${bl * 255})`} opacity={0.55} />; })}
        {fp.rows.map((r) => <line key={r.name} x1={r.x} x2={r.x + r.count * r.step} y1={Y(r.y)} y2={Y(r.y)} stroke={r.orient === "N" ? "#30363d" : "#484f58"} strokeWidth={0.12} />)}
        {fp.pins.filter((p) => p.x !== null).map((p) => (
          <g key={p.name} onMouseEnter={() => setHover(`${p.name} · ${p.direction} · ${p.layer}`)}>
            <rect x={p.x! - 0.8} y={Y(p.y!) - 0.8} width={1.6} height={1.6} fill={p.direction === "INPUT" ? "#3fb950" : p.direction === "OUTPUT" ? "#f0883e" : "#d2a8ff"} />
          </g>))}
      </svg>
      <aside style={{ fontSize: 12, width: 260 }}>
        <div>die {(x1 - x0).toFixed(2)} × {(y1 - y0).toFixed(2)} µm</div>
        {fp.core && <div>core {(fp.core[2] - fp.core[0]).toFixed(2)} × {(fp.core[3] - fp.core[1]).toFixed(2)} µm <span style={{ opacity: 0.5 }}>({fp.core_note})</span></div>}
        <div>{fp.rows.length} rows · {fp.pins.length} pins</div>
        <div style={{ margin: "8px 0" }}><span style={{ color: "#3fb950" }}>■</span> input <span style={{ color: "#f0883e" }}>■</span> output <span style={{ color: "#d2a8ff" }}>■</span> power</div>
        {density && <div>shading: placement density, max {max.toFixed(1)}% <span style={{ opacity: 0.5 }}>({density.source})</span></div>}
        <div style={{ marginTop: 8, minHeight: 16 }}>{hover}</div>
        <p style={{ opacity: 0.5 }}>From the final DEF (rows and pin placement). Editing the floorplan is not supported yet; change CORE_UTILIZATION in the design's config.mk and rerun.</p>
      </aside>
    </div>
  );
}
