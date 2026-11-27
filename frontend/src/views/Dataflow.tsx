import { useEffect, useState } from "react";
import { api4, type Dataflow as DF } from "../api";

export function Dataflow({ runId }: { runId: string | null }) {
  const [df, setDf] = useState<DF | null>(null);
  const [error, setError] = useState("");
  const [k, setK] = useState(0);
  const [playing, setPlaying] = useState(false);
  useEffect(() => {
    if (!runId) return;
    setDf(null); setError(""); setK(0);
    api4.dataflow(runId).then(setDf).catch((e) => setError(String(e)));
  }, [runId]);
  useEffect(() => {
    if (!playing || !df) return;
    const id = setInterval(() => setK((x) => (x + 1) % df.cycles.length), 250);
    return () => clearInterval(id);
  }, [playing, df]);
  if (!runId) return <p style={{ opacity: 0.7 }}>Pick a run of a generated array (ws4x4, ws8x8) on the Dashboard.</p>;
  if (error) return <p style={{ color: "#f85149" }}>{error}</p>;
  if (!df) return <p>loading…</p>;
  const f = df.cycles[k];
  const maxAbs = Math.max(1, ...df.cycles.flatMap((c) => c.pe.flat().map((v) => Math.abs(v[2] ?? 0))));
  const size = Math.max(34, Math.min(80, 560 / df.cols));
  return (
    <div style={{ display: "grid", gap: 10 }}>
      <div style={{ display: "flex", gap: 10, alignItems: "center", fontSize: 12 }}>
        <button onClick={() => setPlaying((p) => !p)}>{playing ? "pause" : "play"}</button>
        <button onClick={() => setK((x) => Math.max(0, x - 1))}>◀ cycle</button>
        <button onClick={() => setK((x) => Math.min(df.cycles.length - 1, x + 1))}>cycle ▶</button>
        <input type="range" min={0} max={df.cycles.length - 1} value={k} onChange={(e) => setK(+e.target.value)} style={{ width: 300 }} />
        <span>cycle {k} · {f.t_ns.toFixed(0)} ns · {f.load ? "loading weights" : f.en ? "computing" : "idle"}</span>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: `repeat(${df.cols}, ${size}px)`, gap: 3 }}>
        {f.pe.flatMap((row, r) => row.map(([a, w, p], c) => {
          const heat = p === null ? 0 : Math.abs(p) / maxAbs;
          return (
            <div key={`${r}-${c}`} title={`PE(${r},${c})  a=${a}  w=${w}  psum=${p}`}
              style={{ width: size, height: size, borderRadius: 4, fontSize: size > 50 ? 10 : 8, lineHeight: 1.25, padding: 2, boxSizing: "border-box",
                       background: `rgba(88,166,255,${0.08 + 0.7 * heat})`, border: a ? "1px solid #f0883e" : "1px solid #30363d", overflow: "hidden" }}>
              {size > 44 && <><div>a {a ?? "x"}</div><div>w {w ?? "x"}</div></>}<div>Σ {p ?? "x"}</div>
            </div>);
        }))}
      </div>
      <div style={{ fontSize: 12, opacity: 0.6 }}>
        Activations move east (orange border = non-zero activation passing through), partial sums move south and leave the bottom row,
        weights stay put after loading. Shading = |partial sum|. {df.source}.{df.truncated ? " First 400 cycles." : ""}
      </div>
    </div>
  );
}
