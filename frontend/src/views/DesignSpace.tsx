import { useEffect, useState } from "react";

// dark-mode categorical slots 1-3, in fixed order: grid, random, Bayesian optimisation
const COLOR: Record<string, string> = { grid: "#338ced", random: "#e76624", bo: "#00a888" };
const LABEL: Record<string, string> = { grid: "grid", random: "random", bo: "Bayesian opt." };
const INK = "#c9d1d9", MUTED = "#8b949e", GRID = "#21262d", SURF = "#0d1117", BAD = "#eb6263";
const cell: React.CSSProperties = { padding: "4px 8px", borderBottom: `1px solid ${GRID}`, textAlign: "left" };

interface Evaluation {
  key: string; round: number; settings: Record<string, number>; github_run: number | null; run_id: string | null;
  admitted: boolean; refusal: string | null; setup_wns: number | null; flow_seconds: number | null; on_front: boolean;
  objectives: { clock_period_ns: number; power_w: number; die_area_um2: number } | null;
}
interface Study { name: string; strategy: string; budget: number; batch: number; rounds: { round: number; github_run: number; status: string; wall_minutes?: number }[]; evaluations: Evaluation[]; hv_curve: number[]; reference: number[]; source: string }
interface MlRow { model: string; test: Record<string, { pearson: number; spearman: number; mae: number; top10_hit: number; gcells: number }> }
interface Ml { train: string[]; test: string[]; rows: MlRow[]; notes: string[]; fidelity: string; label_source: string }

function Legend({ strategies }: { strategies: string[] }) {
  return <div style={{ display: "flex", gap: 14, fontSize: 12, color: INK, flexWrap: "wrap" }}>
    {strategies.map((s) => <span key={s}><span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 5, background: COLOR[s] ?? MUTED, marginRight: 6 }} />{LABEL[s] ?? s}</span>)}
    <span><span style={{ display: "inline-block", width: 9, height: 9, borderRadius: 5, border: `2px solid ${MUTED}`, marginRight: 6 }} />refused by the gate</span>
    <span><span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 5, background: MUTED, boxShadow: `0 0 0 2px ${SURF}, 0 0 0 3.5px ${INK}`, marginRight: 8 }} />on its Pareto front</span>
  </div>;
}

function HvChart({ studies }: { studies: Study[] }) {
  const W = 440, H = 220, p = { l: 48, r: 90, t: 20, b: 32 };
  const n = Math.max(...studies.map((s) => s.hv_curve.length), 1);
  const hi = Math.max(...studies.flatMap((s) => s.hv_curve), 1e-6);
  const X = (i: number) => p.l + (i / Math.max(n - 1, 1)) * (W - p.l - p.r);
  const Y = (v: number) => H - p.b - (v / hi) * (H - p.t - p.b);
  const [hover, setHover] = useState<number | null>(null);
  return (
    <svg width={W} height={H} role="img" aria-label="Hypervolume against evaluations"
      onMouseMove={(e) => { const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect(); const i = Math.round(((e.clientX - r.left - p.l) / (W - p.l - p.r)) * (n - 1)); setHover(i >= 0 && i < n ? i : null); }}
      onMouseLeave={() => setHover(null)}>
      <text x={p.l} y={12} fill={INK} fontSize={12}>Hypervolume of the admitted Pareto front</text>
      {[0, hi / 2, hi].map((v) => <g key={v}><line x1={p.l} x2={W - p.r} y1={Y(v)} y2={Y(v)} stroke={GRID} /><text x={p.l - 6} y={Y(v) + 3} fill={MUTED} fontSize={10} textAnchor="end">{v.toFixed(3)}</text></g>)}
      {[1, Math.ceil(n / 2), n].map((v) => <text key={v} x={X(v - 1)} y={H - p.b + 14} fill={MUTED} fontSize={10} textAnchor="middle">{v}</text>)}
      <text x={(W - p.r + p.l) / 2} y={H - 4} fill={MUTED} fontSize={11} textAnchor="middle">flow evaluations</text>
      {studies.map((s) => <polyline key={s.name} points={s.hv_curve.map((v, i) => `${X(i)},${Y(v)}`).join(" ")} fill="none" stroke={COLOR[s.strategy] ?? MUTED} strokeWidth={2} />)}
      {(() => {  // end labels, pushed apart so close final values stay readable
        const ends = studies.filter((s) => s.hv_curve.length).map((s) => ({ s, y: Y(s.hv_curve[s.hv_curve.length - 1]) + 4 }))
          .sort((a, b) => a.y - b.y);
        for (let i = 1; i < ends.length; i++) ends[i].y = Math.max(ends[i].y, ends[i - 1].y + 13);
        return ends.map(({ s, y }) => <text key={s.name} x={X(s.hv_curve.length - 1) + 6} y={y} fill={INK} fontSize={11}>{LABEL[s.strategy] ?? s.strategy}</text>);
      })()}
      {hover !== null && <g><line x1={X(hover)} x2={X(hover)} y1={p.t} y2={H - p.b} stroke={MUTED} />
        {studies.map((s, k) => s.hv_curve[hover] !== undefined && <text key={s.name} x={Math.min(X(hover) + 6, W - p.r - 80)} y={p.t + 14 + 13 * k} fill={INK} fontSize={11}>{LABEL[s.strategy]}: {s.hv_curve[hover].toFixed(4)}</text>)}</g>}
    </svg>
  );
}

function Projection({ studies, yKey, yLabel, yFmt }: { studies: Study[]; yKey: "power_w" | "die_area_um2"; yLabel: string; yFmt: (v: number) => string }) {
  const W = 400, H = 260, p = { l: 64, r: 12, t: 20, b: 36 };
  const pts = studies.flatMap((s) => s.evaluations.filter((e) => e.objectives).map((e) => ({ s, e, x: e.objectives!.clock_period_ns, y: e.objectives![yKey] })));
  if (!pts.length) return null;
  const xs = pts.map((q) => q.x), ys = pts.map((q) => q.y);
  const x0 = Math.min(...xs) * 0.9, x1 = Math.max(...xs) * 1.05, y0 = Math.min(...ys) * 0.9, y1 = Math.max(...ys) * 1.05;
  const X = (v: number) => p.l + ((v - x0) / (x1 - x0)) * (W - p.l - p.r);
  const Y = (v: number) => H - p.b - ((v - y0) / (y1 - y0)) * (H - p.t - p.b);
  return (
    <svg width={W} height={H} role="img" aria-label={`Clock period against ${yLabel}`}>
      <text x={p.l} y={12} fill={INK} fontSize={12}>{yLabel} against clock period</text>
      {[x0, (x0 + x1) / 2, x1].map((v) => <g key={`x${v}`}><line x1={X(v)} x2={X(v)} y1={p.t} y2={H - p.b} stroke={GRID} /><text x={X(v)} y={H - p.b + 14} fill={MUTED} fontSize={10} textAnchor="middle">{v.toFixed(1)}</text></g>)}
      {[y0, (y0 + y1) / 2, y1].map((v) => <g key={`y${v}`}><line x1={p.l} x2={W - p.r} y1={Y(v)} y2={Y(v)} stroke={GRID} /><text x={p.l - 6} y={Y(v) + 3} fill={MUTED} fontSize={10} textAnchor="end">{yFmt(v)}</text></g>)}
      <text x={(W + p.l) / 2} y={H - 6} fill={MUTED} fontSize={11} textAnchor="middle">clock period (ns) ← faster</text>
      {pts.map(({ s, e, x, y }) => {
        const c = COLOR[s.strategy] ?? MUTED;
        return <g key={`${s.name}-${e.key}`}>
          <title>{`${LABEL[s.strategy]} ${e.key}: ${x} ns, ${yFmt(y)}${e.admitted ? "" : ` (refused: ${e.refusal})`}; util ${e.settings.CORE_UTILIZATION}%, density ${e.settings.PLACE_DENSITY}`}</title>
          <circle cx={X(x)} cy={Y(y)} r={10} fill="transparent" />
          {e.admitted
            ? <circle cx={X(x)} cy={Y(y)} r={5} fill={c} stroke={e.on_front ? INK : SURF} strokeWidth={e.on_front ? 2 : 1.5} />
            : <circle cx={X(x)} cy={Y(y)} r={4} fill="none" stroke={c} strokeWidth={1.5} />}
        </g>;
      })}
    </svg>
  );
}

export function DesignSpace() {
  const [studies, setStudies] = useState<Study[]>([]);
  const [ml, setMl] = useState<Ml | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    fetch("/api/explore/studies").then((r) => r.json()).then(setStudies).catch((e) => setErr(String(e)));
    fetch("/api/explore/ml").then((r) => (r.ok ? r.json() : null)).then(setMl).catch(() => setMl(null));
  }, []);
  if (err) return <p style={{ color: BAD }}>{err}</p>;
  const order = ["grid", "random", "bo"];
  const ss = [...studies].sort((a, b) => order.indexOf(a.strategy) - order.indexOf(b.strategy));
  const minutes = ss.flatMap((s) => s.rounds).reduce((t, r) => t + (r.wall_minutes ?? 0), 0);
  return (
    <div style={{ display: "grid", gap: 18 }}>
      {!ss.length && <p style={{ color: MUTED }}>No studies yet. Start one with <code>die explore mac8-bo --strategy bo</code>.</p>}
      {ss.length > 0 && <>
        <p style={{ fontSize: 12, color: MUTED, margin: 0, maxWidth: 900 }}>Each point is a full RTL-to-GDS run of mac8 on GitHub with one setting of clock period, core utilisation and placement density. Objectives (clock period, total power, die area; all smaller is better) come from OpenROAD/OpenSTA's finish report (signoff-tool). A point counts only if the gate admits it (timing met, DRC clean, LVS match). Strategies only propose; the flow decides. {ss.reduce((t, s) => t + s.evaluations.length, 0)} runs, about {minutes.toFixed(0)} runner minutes.</p>
        <Legend strategies={ss.map((s) => s.strategy)} />
        <div style={{ display: "flex", gap: 20, flexWrap: "wrap" }}>
          <HvChart studies={ss} />
          <Projection studies={ss} yKey="power_w" yLabel="Total power" yFmt={(v) => `${(v * 1e6).toFixed(0)} µW`} />
          <Projection studies={ss} yKey="die_area_um2" yLabel="Die area" yFmt={(v) => `${(v / 1000).toFixed(1)}k µm²`} />
        </div>
        <p style={{ fontSize: 12, color: MUTED, margin: 0 }}>Hypervolume is the share of the box up to the reference point ({ss[0].reference[0]} ns, {(ss[0].reference[1] * 1e3).toFixed(1)} mW, {ss[0].reference[2].toLocaleString()} µm², fixed before any run) that the admitted points dominate; computed by Die Studio (educational).</p>
        <table style={{ borderCollapse: "collapse", fontSize: 12 }}>
          <thead><tr>{["Strategy", "Point", "Clock (ns)", "Util %", "Density", "Gate", "Setup WNS", "Power", "Die area", "Run"].map((h) => <th key={h} style={{ ...cell, color: MUTED }}>{h}</th>)}</tr></thead>
          <tbody>{ss.flatMap((s) => s.evaluations.map((e) => (
            <tr key={`${s.name}-${e.key}`}>
              <td style={cell}><span style={{ color: COLOR[s.strategy] }}>●</span> {LABEL[s.strategy]}</td><td style={cell}>{e.key}{e.on_front ? " · front" : ""}</td>
              <td style={cell}>{e.settings.CLOCK_PERIOD}</td><td style={cell}>{e.settings.CORE_UTILIZATION}</td><td style={cell}>{e.settings.PLACE_DENSITY}</td>
              <td style={{ ...cell, color: e.admitted ? "#3fb950" : BAD }}>{e.admitted ? "admitted" : e.refusal}</td>
              <td style={cell}>{e.setup_wns?.toFixed(3) ?? "—"}</td>
              <td style={cell}>{e.objectives ? `${(e.objectives.power_w * 1e6).toFixed(1)} µW` : "—"}</td>
              <td style={cell}>{e.objectives ? `${e.objectives.die_area_um2.toFixed(0)} µm²` : "—"}</td>
              <td style={{ ...cell, color: MUTED }}>{e.run_id ?? ""}</td>
            </tr>)))}</tbody>
        </table>
      </>}
      {ml && <section>
        <h3 style={{ margin: "8px 0 4px" }}>Congestion predictor <span style={{ fontSize: 11, color: MUTED }}>{ml.fidelity}</span></h3>
        <p style={{ fontSize: 12, color: MUTED, margin: "0 0 6px", maxWidth: 900 }}>Predict OpenROAD's routing-congestion heatmap ({ml.label_source}) from the placement alone. Trained on {ml.train.join(", ")}; tested on designs it never saw: {ml.test.join(", ")}. Scored per GCell.</p>
        <table style={{ borderCollapse: "collapse", fontSize: 12 }}>
          <thead><tr><th style={{ ...cell, color: MUTED }}>Model</th>{ml.test.flatMap((t) => [<th key={`${t}r`} style={{ ...cell, color: MUTED }}>{t} Pearson r</th>, <th key={`${t}k`} style={{ ...cell, color: MUTED }}>{t} top-10% hit</th>, <th key={`${t}m`} style={{ ...cell, color: MUTED }}>{t} MAE</th>])}</tr></thead>
          <tbody>{ml.rows.map((r) => <tr key={r.model}><td style={cell}>{r.model}</td>{ml.test.flatMap((t) => [<td key={`${t}r`} style={cell}>{r.test[t].pearson.toFixed(3)}</td>, <td key={`${t}k`} style={cell}>{(100 * r.test[t].top10_hit).toFixed(0)}%</td>, <td key={`${t}m`} style={cell}>{r.test[t].mae.toFixed(3)}</td>])}</tr>)}</tbody>
        </table>
        <ul style={{ fontSize: 12, color: INK, maxWidth: 900 }}>{ml.notes.map((n) => <li key={n}>{n}</li>)}</ul>
      </section>}
    </div>
  );
}
