import { useEffect, useState } from "react";

// dark-mode categorical slots 1-3, in fixed order: grid, random, Bayesian optimisation
const COLOR: Record<string, string> = { grid: "#338ced", random: "#e76624", bo: "#00a888" };
const LABEL: Record<string, string> = { grid: "grid", random: "random", bo: "Bayesian opt." };
const INK = "#c9d1d9", MUTED = "#8b949e", GRID = "#21262d", SURF = "#0d1117", BAD = "#eb6263";
const cell: React.CSSProperties = { padding: "4px 8px", borderBottom: `1px solid ${GRID}`, textAlign: "left" };

interface Evaluation {
  key: string; round: number; settings: Record<string, number>; github_run: number | null; run_id: string | null;
  admitted: boolean; refusal: string | null; setup_wns: number | null; flow_seconds: number | null; on_front: boolean;
  objectives: Record<string, number> | null;
}
interface Study { name: string; space: string; objectives: string[]; strategy: string; budget: number; batch: number; rounds: { round: number; github_run: number; status: string; wall_minutes?: number }[]; evaluations: Evaluation[]; hv_curve: number[]; reference: number[]; source: string }
interface MlRow { model: string; test: Record<string, { pearson: number; spearman: number; mae: number; top10_hit: number; gcells: number; runs?: number }> }
interface Ml { train: string[]; test: string[]; rows: MlRow[]; notes: string[]; fidelity: string; label_source: string; first_training_set?: { train: string[]; rows: MlRow[] } }

function Legend({ strategies }: { strategies: string[] }) {
  return <div style={{ display: "flex", gap: 14, fontSize: 12, color: INK, flexWrap: "wrap" }}>
    {strategies.map((s) => <span key={s}><span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 5, background: COLOR[s] ?? MUTED, marginRight: 6 }} />{LABEL[s] ?? s}</span>)}
    <span><span style={{ display: "inline-block", width: 9, height: 9, borderRadius: 5, border: `2px solid ${MUTED}`, marginRight: 6 }} />refused by the gate</span>
    <span><span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 5, background: MUTED, boxShadow: `0 0 0 2px ${SURF}, 0 0 0 3.5px ${INK}`, marginRight: 8 }} />on its Pareto front</span>
  </div>;
}

interface Summary {
  final: Record<string, { mean: number; sd: number; values: number[]; seeds: number }>;
  tests: Record<string, { U: number; p_one_sided: number }>;
  runs_to_reach: Record<string, Record<string, (number | null)[]>>;
  curves: Record<string, number[][]>;
}

function HvBand({ sum }: { sum: Summary }) {
  const W = 460, H = 230, p = { l: 48, r: 100, t: 20, b: 32 };
  const keys = ["grid", "random", "bo"].filter((k) => sum.curves[k]?.length);
  const n = Math.max(...keys.map((k) => sum.curves[k][0].length), 1);
  const hi = Math.max(...keys.flatMap((k) => sum.curves[k].flat()), 1e-6);
  const X = (i: number) => p.l + (i / Math.max(n - 1, 1)) * (W - p.l - p.r);
  const Y = (v: number) => H - p.b - (v / hi) * (H - p.t - p.b);
  const stat = (k: string) => Array.from({ length: n }, (_, i) => {
    const v = sum.curves[k].map((c) => c[i]);
    return { mean: v.reduce((a, b) => a + b, 0) / v.length, lo: Math.min(...v), hi: Math.max(...v) };
  });
  const [hover, setHover] = useState<number | null>(null);
  const ends = keys.map((k) => ({ k, y: Y(stat(k)[n - 1].mean) + 4 })).sort((a, b) => a.y - b.y);
  for (let i = 1; i < ends.length; i++) ends[i].y = Math.max(ends[i].y, ends[i - 1].y + 13);
  return (
    <svg width={W} height={H} role="img" aria-label="Hypervolume against evaluations, mean and range over seeds"
      onMouseMove={(e) => { const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect(); const i = Math.round(((e.clientX - r.left - p.l) / (W - p.l - p.r)) * (n - 1)); setHover(i >= 0 && i < n ? i : null); }}
      onMouseLeave={() => setHover(null)}>
      <text x={p.l} y={12} fill={INK} fontSize={12}>Hypervolume: mean over seeds, band = min to max</text>
      {[0, hi / 2, hi].map((v) => <g key={v}><line x1={p.l} x2={W - p.r} y1={Y(v)} y2={Y(v)} stroke={GRID} /><text x={p.l - 6} y={Y(v) + 3} fill={MUTED} fontSize={10} textAnchor="end">{v.toFixed(3)}</text></g>)}
      {[1, Math.ceil(n / 2), n].map((v) => <text key={v} x={X(v - 1)} y={H - p.b + 14} fill={MUTED} fontSize={10} textAnchor="middle">{v}</text>)}
      <text x={(W - p.r + p.l) / 2} y={H - 4} fill={MUTED} fontSize={11} textAnchor="middle">flow evaluations</text>
      {keys.map((k) => { const st = stat(k); return <g key={k}>
        <path d={`M${st.map((q, i) => `${X(i)},${Y(q.hi)}`).join(" L")} L${st.map((q, i) => `${X(i)},${Y(q.lo)}`).reverse().join(" L")} Z`} fill={COLOR[k]} fillOpacity={0.15} />
        <polyline points={st.map((q, i) => `${X(i)},${Y(q.mean)}`).join(" ")} fill="none" stroke={COLOR[k]} strokeWidth={2} />
      </g>; })}
      {ends.map(({ k, y }) => <text key={k} x={X(n - 1) + 6} y={y} fill={INK} fontSize={11}>{LABEL[k]} ({sum.curves[k].length})</text>)}
      {hover !== null && <g><line x1={X(hover)} x2={X(hover)} y1={p.t} y2={H - p.b} stroke={MUTED} />
        {keys.map((k, j) => <text key={k} x={Math.min(X(hover) + 6, W - p.r - 90)} y={p.t + 14 + 13 * j} fill={INK} fontSize={11}>{LABEL[k]}: {stat(k)[hover].mean.toFixed(4)}</text>)}</g>}
    </svg>
  );
}

function StatsTable({ sum }: { sum: Summary }) {
  const keys = ["grid", "random", "bo"].filter((k) => sum.final[k]);
  const targets = Object.keys(sum.runs_to_reach[keys[0]] ?? {});
  const med = (v: (number | null)[]) => { const ok = v.filter((x): x is number => x !== null).sort((a, b) => a - b); return ok.length ? `${ok[Math.floor((ok.length - 1) / 2)]}${ok.length < v.length ? ` (${v.length - ok.length} never)` : ""}` : "never"; };
  return (
    <div style={{ display: "grid", gap: 8 }}>
      <table style={{ borderCollapse: "collapse", fontSize: 12 }}>
        <thead><tr>{["Strategy", "Seeds", "Final hypervolume (mean ± sd)", ...targets.map((t) => `Runs to reach ${t} (median)`)].map((h) => <th key={h} style={{ ...cell, color: MUTED }}>{h}</th>)}</tr></thead>
        <tbody>{keys.map((k) => <tr key={k}><td style={cell}><span style={{ color: COLOR[k] }}>●</span> {LABEL[k]}</td><td style={cell}>{sum.final[k].seeds}</td>
          <td style={cell}>{sum.final[k].mean.toFixed(4)} ± {sum.final[k].sd.toFixed(4)}</td>
          {targets.map((t) => <td key={t} style={cell}>{med(sum.runs_to_reach[k][t])}</td>)}</tr>)}</tbody>
      </table>
      <table style={{ borderCollapse: "collapse", fontSize: 12 }}>
        <thead><tr>{["Claim", "U", "one-sided p (exact)"].map((h) => <th key={h} style={{ ...cell, color: MUTED }}>{h}</th>)}</tr></thead>
        <tbody>{["bo>random", "bo>grid", "random>grid"].filter((t) => sum.tests[t]).map((t) => { const [a, b] = t.split(">"); return (
          <tr key={t}><td style={cell}>{LABEL[a]} ends higher than {LABEL[b]}</td><td style={cell}>{sum.tests[t].U}</td><td style={cell}>{sum.tests[t].p_one_sided.toFixed(3)}</td></tr>); })}</tbody>
      </table>
    </div>
  );
}

const XLABEL: Record<string, string> = { clock_period_ns: "clock period (ns) ← faster", ns_per_op: "time per operation at peak (ns) ← faster" };

function Projection({ studies, yKey, yLabel, yFmt }: { studies: Study[]; yKey: "power_w" | "die_area_um2"; yLabel: string; yFmt: (v: number) => string }) {
  const xKey = studies[0]?.objectives[0] ?? "clock_period_ns";
  const W = 400, H = 260, p = { l: 64, r: 12, t: 20, b: 36 };
  const pts = studies.flatMap((s) => s.evaluations.filter((e) => e.objectives).map((e) => ({ s, e, x: e.objectives![xKey], y: e.objectives![yKey] })));
  if (!pts.length) return null;
  const xs = pts.map((q) => q.x), ys = pts.map((q) => q.y);
  const x0 = Math.min(...xs) * 0.9, x1 = Math.max(...xs) * 1.05, y0 = Math.min(...ys) * 0.9, y1 = Math.max(...ys) * 1.05;
  const X = (v: number) => p.l + ((v - x0) / (x1 - x0)) * (W - p.l - p.r);
  const Y = (v: number) => H - p.b - ((v - y0) / (y1 - y0)) * (H - p.t - p.b);
  return (
    <svg width={W} height={H} role="img" aria-label={`Clock period against ${yLabel}`}>
      <text x={p.l} y={12} fill={INK} fontSize={12}>{yLabel} against {xKey === "ns_per_op" ? "time per operation" : "clock period"}</text>
      {[x0, (x0 + x1) / 2, x1].map((v) => <g key={`x${v}`}><line x1={X(v)} x2={X(v)} y1={p.t} y2={H - p.b} stroke={GRID} /><text x={X(v)} y={H - p.b + 14} fill={MUTED} fontSize={10} textAnchor="middle">{v < 1 ? v.toFixed(3) : v.toFixed(1)}</text></g>)}
      {[y0, (y0 + y1) / 2, y1].map((v) => <g key={`y${v}`}><line x1={p.l} x2={W - p.r} y1={Y(v)} y2={Y(v)} stroke={GRID} /><text x={p.l - 6} y={Y(v) + 3} fill={MUTED} fontSize={10} textAnchor="end">{yFmt(v)}</text></g>)}
      <text x={(W + p.l) / 2} y={H - 6} fill={MUTED} fontSize={11} textAnchor="middle">{XLABEL[xKey] ?? xKey}</text>
      {pts.map(({ s, e, x, y }) => {
        const c = COLOR[s.strategy] ?? MUTED;
        return <g key={`${s.name}-${e.key}`}>
          <title>{`${LABEL[s.strategy]} ${e.key}: ${x} ns, ${yFmt(y)}${e.settings.ARRAY ? `, ${e.settings.ARRAY}x${e.settings.ARRAY}` : ""}${e.admitted ? "" : ` (refused: ${e.refusal})`}; util ${e.settings.CORE_UTILIZATION}%, density ${e.settings.PLACE_DENSITY}`}</title>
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
  const [sum, setSum] = useState<Summary | null>(null);
  const [only, setOnly] = useState("");
  const [space, setSpace] = useState("mac8");
  const [err, setErr] = useState("");
  useEffect(() => {
    fetch("/api/explore/studies").then((r) => r.json()).then(setStudies).catch((e) => setErr(String(e)));
    fetch("/api/explore/ml").then((r) => (r.ok ? r.json() : null)).then(setMl).catch(() => setMl(null));
  }, []);
  useEffect(() => { fetch(`/api/explore/summary?space=${space}`).then((r) => r.json()).then(setSum).catch(() => setSum(null)); }, [space]);
  if (err) return <p style={{ color: BAD }}>{err}</p>;
  const order = ["grid", "random", "bo"];
  const spaces = [...new Set(studies.map((s) => s.space))];
  const ss = [...studies].filter((s) => s.space === space).sort((a, b) => order.indexOf(a.strategy) - order.indexOf(b.strategy));
  // one batch job can serve several studies (a shared rerun): count each GitHub run once
  const minutes = [...new Map(ss.flatMap((s) => s.rounds).map((r) => [r.github_run, r.wall_minutes ?? 0])).values()].reduce((t, m) => t + m, 0);
  return (
    <div style={{ display: "grid", gap: 18 }}>
      {!ss.length && <p style={{ color: MUTED }}>No studies yet. Start one with <code>die explore mac8-bo --strategy bo</code>.</p>}
      {spaces.length > 1 && <label style={{ fontSize: 13 }}>Search space <select value={space} onChange={(e) => { setSpace(e.target.value); setOnly(""); }}>
        {spaces.map((x) => <option key={x} value={x}>{x === "mac8" ? "mac8: clock, utilisation, density" : "systolic array: size 2x2-4x4, clock, utilisation, density"}</option>)}</select></label>}
      {ss.length > 0 && <>
        <p style={{ fontSize: 12, color: MUTED, margin: 0, maxWidth: 900 }}>Each point is a full RTL-to-GDS run on GitHub with one setting of {space === "mac8" ? "mac8's clock period, core utilisation and placement density" : "array size, clock period, core utilisation and placement density"}. Objectives ({space === "mac8" ? "clock period" : "time per operation at peak = clock / (2 x PEs)"}, total power, die area; all smaller is better) come from OpenROAD/OpenSTA's finish report (signoff-tool). A point counts only if the gate admits it (timing met, DRC clean, LVS match). Strategies only propose; the flow decides. {ss.reduce((t, s) => t + s.evaluations.length, 0)} runs, about {minutes.toFixed(0)} runner minutes.</p>
        <Legend strategies={[...new Set(ss.map((s) => s.strategy))]} />
        <div style={{ display: "flex", gap: 20, flexWrap: "wrap" }}>
          {sum && <HvBand sum={sum} />}
          <Projection studies={ss} yKey="power_w" yLabel="Total power" yFmt={(v) => `${(v * 1e6).toFixed(0)} µW`} />
          <Projection studies={ss} yKey="die_area_um2" yLabel="Die area" yFmt={(v) => `${(v / 1000).toFixed(1)}k µm²`} />
        </div>
        <p style={{ fontSize: 12, color: MUTED, margin: 0 }}>Hypervolume is the share of the box up to the reference point ({ss[0].reference[0]} ns{space === "mac8" ? "" : " per op"}, {(ss[0].reference[1] * 1e3).toFixed(1)} mW, {ss[0].reference[2].toLocaleString()} µm², fixed before any run) that the admitted points dominate; computed by Die Studio (educational).</p>
        {sum && <StatsTable sum={sum} />}
        <label style={{ fontSize: 12 }}>Evaluations of <select value={only} onChange={(e) => setOnly(e.target.value)}>
          <option value="">every study</option>{ss.map((s) => <option key={s.name} value={s.name}>{s.name}</option>)}</select></label>
        <table style={{ borderCollapse: "collapse", fontSize: 12 }}>
          <thead><tr>{["Strategy", "Point", ...(space === "mac8" ? [] : ["Array"]), "Clock (ns)", "Util %", "Density", "Gate", "Setup WNS", "Power", "Die area", "Run"].map((h) => <th key={h} style={{ ...cell, color: MUTED }}>{h}</th>)}</tr></thead>
          <tbody>{ss.filter((s) => !only || s.name === only).flatMap((s) => s.evaluations.map((e) => (
            <tr key={`${s.name}-${e.key}`}>
              <td style={cell}><span style={{ color: COLOR[s.strategy] }}>●</span> {s.name}</td><td style={cell}>{e.key}{e.on_front ? " · front" : ""}</td>
              {space !== "mac8" && <td style={cell}>{e.settings.ARRAY}x{e.settings.ARRAY}</td>}<td style={cell}>{e.settings.CLOCK_PERIOD}</td><td style={cell}>{e.settings.CORE_UTILIZATION}</td><td style={cell}>{e.settings.PLACE_DENSITY}</td>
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
        <p style={{ fontSize: 12, color: MUTED, margin: "0 0 6px", maxWidth: 900 }}>Predict OpenROAD's routing-congestion heatmap ({ml.label_source}) from the placement alone. Trained on {ml.train.join(", ")}; tested on {ml.test.map((t) => `${t} (${ml.rows[0].test[t].runs ?? 1} run${(ml.rows[0].test[t].runs ?? 1) === 1 ? "" : "s"})`).join(", ")}, which are not in training. Scored per GCell, averaged over runs.</p>
        <table style={{ borderCollapse: "collapse", fontSize: 12 }}>
          <thead><tr><th style={{ ...cell, color: MUTED }}>Model</th>{ml.test.flatMap((t) => [<th key={`${t}r`} style={{ ...cell, color: MUTED }}>{t} Pearson r</th>, <th key={`${t}k`} style={{ ...cell, color: MUTED }}>{t} top-10% hit</th>, <th key={`${t}m`} style={{ ...cell, color: MUTED }}>{t} MAE</th>])}</tr></thead>
          <tbody>{ml.rows.map((r) => <tr key={r.model}><td style={cell}>{r.model}</td>{ml.test.flatMap((t) => [<td key={`${t}r`} style={cell}>{r.test[t].pearson.toFixed(3)}</td>, <td key={`${t}k`} style={cell}>{(100 * r.test[t].top10_hit).toFixed(0)}%</td>, <td key={`${t}m`} style={cell}>{r.test[t].mae.toFixed(3)}</td>])}</tr>)}</tbody>
        </table>
        {ml.first_training_set && <>
          <p style={{ fontSize: 12, color: MUTED, margin: "10px 0 6px", maxWidth: 900 }}>Stricter test, same runs: trained only on {ml.first_training_set.train.join(", ")}, with no array of the test family.</p>
          <table style={{ borderCollapse: "collapse", fontSize: 12 }}>
            <thead><tr><th style={{ ...cell, color: MUTED }}>Model</th>{ml.test.map((t) => <th key={t} style={{ ...cell, color: MUTED }}>{t} Pearson r</th>)}</tr></thead>
            <tbody>{ml.first_training_set.rows.map((r) => <tr key={r.model}><td style={cell}>{r.model}</td>{ml.test.map((t) => <td key={t} style={cell}>{r.test[t].pearson.toFixed(3)}</td>)}</tr>)}</tbody>
          </table>
        </>}
        <ul style={{ fontSize: 12, color: INK, maxWidth: 900 }}>{ml.notes.map((n) => <li key={n}>{n}</li>)}</ul>
      </section>}
    </div>
  );
}
