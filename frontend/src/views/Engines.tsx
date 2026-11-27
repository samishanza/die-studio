import { useEffect, useMemo, useRef, useState } from "react";
import type { Metric } from "../api";
import { fmt, MetricChip } from "../components/MetricChip";

// dark-mode categorical slots 1 and 2: the real tool is always blue, our educational engine always orange
const TOOL = "#338ced", OURS = "#e76624", INK = "#c9d1d9", MUTED = "#8b949e", GRID = "#21262d", SURF = "#0d1117";
const RAMP = ["#0e3d7e", "#0f4a96", "#1757ac", "#1b64be", "#2370cd", "#257de0", "#338ced", "#519ced", "#6aabf1", "#84b9f3", "#9dc8f7", "#b6d5f8", "#cce3fd"];
const OVER = "#eb6263";
const cell: React.CSSProperties = { padding: "5px 10px", borderBottom: `1px solid ${GRID}`, textAlign: "left" };

type Tab = "sta" | "power" | "placer" | "router" | "synth";
const TABS: { id: Tab; label: string }[] = [
  { id: "sta", label: "Timing" }, { id: "power", label: "Power" }, { id: "placer", label: "Placement" },
  { id: "router", label: "Routing" }, { id: "synth", label: "Synthesis" },
];

async function get<T>(url: string): Promise<T> {
  const r = await fetch(url);
  if (!r.ok) throw new Error((await r.json().catch(() => ({ detail: r.statusText }))).detail ?? r.statusText);
  return r.json();
}

function useEngine<T>(url: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    if (!url) return;
    let live = true;
    setData(null); setErr("");
    get<T>(url).then((d) => live && setData(d)).catch((e) => live && setErr(String(e.message ?? e)));
    return () => { live = false; };
  }, [url]);
  return { data, err };
}

function Legend() {
  return (
    <div style={{ display: "flex", gap: 16, fontSize: 12, color: INK }}>
      <span><span style={{ display: "inline-block", width: 10, height: 10, background: TOOL, borderRadius: 2, marginRight: 6 }} />real tool</span>
      <span><span style={{ display: "inline-block", width: 10, height: 10, background: OURS, borderRadius: 2, marginRight: 6 }} />Die Studio engine</span>
    </div>
  );
}

function Agree({ v }: { v: number | null | undefined }) {
  if (v === null || v === undefined) return <span style={{ color: MUTED }}>—</span>;
  const pct = 100 * v;
  return <span style={{ fontVariantNumeric: "tabular-nums" }}>{pct >= 0 ? "+" : ""}{pct.toFixed(1)}%</span>;
}

function Side({ rows }: { rows: { label: string; ours?: Metric; ref?: Metric; agree?: number | null }[] }) {
  return (
    <table style={{ borderCollapse: "collapse", fontSize: 13 }}>
      <thead><tr>{["", "Die Studio engine", "Real tool", "Difference"].map((h) => <th key={h} style={{ ...cell, color: MUTED }}>{h}</th>)}</tr></thead>
      <tbody>{rows.map((r) => (
        <tr key={r.label}><td style={cell}>{r.label}</td><td style={cell}><MetricChip m={r.ours} /></td>
          <td style={cell}><MetricChip m={r.ref} /></td>
          <td style={cell}><Agree v={r.agree ?? (r.ours && r.ref && r.ref.value !== 0 ? (r.ours.value - r.ref.value) / Math.abs(r.ref.value) : null)} /></td></tr>))}
      </tbody>
    </table>
  );
}

function Notes({ items, extra }: { items: string[]; extra?: string }) {
  return (
    <div style={{ fontSize: 12, color: MUTED, maxWidth: 820 }}>
      {extra && <p style={{ color: INK }}>{extra}</p>}
      <div>Assumptions:</div>
      <ul style={{ margin: "4px 0 0 18px", padding: 0 }}>{items.map((a) => <li key={a}>{a}</li>)}</ul>
    </div>
  );
}

/** Simple line chart, one or two series over steps, crosshair tooltip on hover. */
function Steps({ title, series, unit }: { title: string; series: { name: string; color: string; values: number[] }[]; unit: string }) {
  const W = 420, H = 170, p = { l: 52, r: 12, t: 24, b: 26 };
  const n = Math.max(...series.map((s) => s.values.length));
  const all = series.flatMap((s) => s.values);
  const lo = Math.min(0, ...all), hi = Math.max(...all, 1e-9);
  const X = (i: number) => p.l + (n <= 1 ? 0 : (i * (W - p.l - p.r)) / (n - 1));
  const Y = (v: number) => H - p.b - ((v - lo) / (hi - lo || 1)) * (H - p.t - p.b);
  const [hover, setHover] = useState<number | null>(null);
  return (
    <svg width={W} height={H} role="img" aria-label={title}
      onMouseMove={(e) => { const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect(); const i = Math.round(((e.clientX - r.left - p.l) / (W - p.l - p.r)) * (n - 1)); setHover(i >= 0 && i < n ? i : null); }}
      onMouseLeave={() => setHover(null)}>
      <text x={p.l} y={14} fill={INK} fontSize={12}>{title}</text>
      {[lo, (lo + hi) / 2, hi].map((v) => <g key={v}><line x1={p.l} x2={W - p.r} y1={Y(v)} y2={Y(v)} stroke={GRID} /><text x={p.l - 6} y={Y(v) + 3} fill={MUTED} fontSize={10} textAnchor="end">{fmt(v, unit)}</text></g>)}
      <text x={W - p.r} y={H - 8} fill={MUTED} fontSize={10} textAnchor="end">step →</text>
      {series.map((s) => <polyline key={s.name} points={s.values.map((v, i) => `${X(i)},${Y(v)}`).join(" ")} fill="none" stroke={s.color} strokeWidth={2} />)}
      {hover !== null && <g>
        <line x1={X(hover)} x2={X(hover)} y1={p.t} y2={H - p.b} stroke={MUTED} />
        {series.map((s, k) => s.values[hover] !== undefined && <text key={s.name} x={Math.min(X(hover) + 6, W - 120)} y={p.t + 12 + 12 * k} fill={INK} fontSize={11}>{s.name}: {fmt(s.values[hover], unit)}</text>)}
      </g>}
    </svg>
  );
}

// --- Timing ---------------------------------------------------------------------------------------------------------

interface StaData {
  ours: Record<string, Metric>; ref: Record<string, Metric>; agreement: Record<string, number>; assumptions: string[]; seconds: number;
  worst_path: { endpoint: string; slack: number; steps: { pin: string; edge: string; arrival: number; slew: number }[] };
  scatter?: { ref: number[]; ours: number[]; n: number; median_abs_ns: number; p95_abs_ns: number; max_abs_ns: number };
}

function Scatter({ s }: { s: NonNullable<StaData["scatter"]> }) {
  const W = 380, H = 340, p = { l: 52, r: 12, t: 16, b: 40 };
  const all = [...s.ref, ...s.ours], lo = Math.min(...all), hi = Math.max(...all);
  const X = (v: number) => p.l + ((v - lo) / (hi - lo || 1)) * (W - p.l - p.r);
  const Y = (v: number) => H - p.b - ((v - lo) / (hi - lo || 1)) * (H - p.t - p.b);
  const ticks = [lo, (lo + hi) / 2, hi];
  return (
    <svg width={W} height={H} role="img" aria-label="Per-instance setup slack, ours against OpenSTA">
      {ticks.map((v) => <g key={v}><line x1={X(v)} x2={X(v)} y1={p.t} y2={H - p.b} stroke={GRID} /><text x={X(v)} y={H - p.b + 14} fill={MUTED} fontSize={10} textAnchor="middle">{v.toFixed(1)}</text>
        <line x1={p.l} x2={W - p.r} y1={Y(v)} y2={Y(v)} stroke={GRID} /><text x={p.l - 6} y={Y(v) + 3} fill={MUTED} fontSize={10} textAnchor="end">{v.toFixed(1)}</text></g>)}
      <line x1={X(lo)} y1={Y(lo)} x2={X(hi)} y2={Y(hi)} stroke={MUTED} strokeDasharray="4 4" />
      {s.ref.map((r, i) => <circle key={i} cx={X(r)} cy={Y(s.ours[i])} r={2.5} fill={OURS} fillOpacity={0.6} />)}
      <text x={(W + p.l) / 2} y={H - 8} fill={MUTED} fontSize={11} textAnchor="middle">OpenSTA slack (ns)</text>
      <text x={14} y={(H - p.b) / 2} fill={MUTED} fontSize={11} transform={`rotate(-90 14 ${(H - p.b) / 2})`} textAnchor="middle">Die Studio slack (ns)</text>
    </svg>
  );
}

function StaTab({ run }: { run: string }) {
  const { data: d, err } = useEngine<StaData>(`/api/runs/${run}/engines/sta`);
  if (err) return <p style={{ color: OVER }}>{err}</p>;
  if (!d) return <p style={{ color: MUTED }}>Running static timing analysis…</p>;
  const steps = d.worst_path.steps;
  return (
    <div style={{ display: "grid", gap: 16 }}>
      <Side rows={[
        { label: "Setup WNS", ours: d.ours.setup_wns, ref: d.ref.setup_wns, agree: d.agreement.setup_wns },
        { label: "Hold WNS", ours: d.ours.hold_wns, ref: d.ref.hold_wns, agree: d.agreement.hold_wns },
        { label: "Setup TNS", ours: d.ours.setup_tns, ref: d.ref.setup_tns },
      ]} />
      <p style={{ fontSize: 12, color: INK, margin: 0 }}>Target: WNS within 5% of OpenSTA. {Math.abs(d.agreement.setup_wns) <= 0.05 ? "Met." : "Not met."} Computed in {d.seconds} s.</p>
      <div style={{ display: "flex", gap: 24, flexWrap: "wrap", alignItems: "flex-start" }}>
        {d.scatter && <figure style={{ margin: 0 }}>
          <Scatter s={d.scatter} />
          <figcaption style={{ fontSize: 12, color: MUTED, maxWidth: 380 }}>Worst setup slack of each instance ({d.scatter.n.toLocaleString()} instances). On the dashed line the two agree. Median difference {(d.scatter.median_abs_ns * 1000).toFixed(0)} ps, 95th percentile {(d.scatter.p95_abs_ns * 1000).toFixed(0)} ps, worst {(d.scatter.max_abs_ns * 1000).toFixed(0)} ps.</figcaption>
        </figure>}
        <div>
          <Steps title="Critical path: arrival time at each pin" unit="ns" series={[{ name: "arrival", color: OURS, values: steps.map((s) => s.arrival) }]} />
          <div style={{ maxHeight: 220, overflow: "auto", fontSize: 11, fontFamily: "ui-monospace, monospace", color: INK }}>
            {steps.map((s, i) => <div key={i}>{s.arrival.toFixed(3)} ns  {s.edge === "rise" ? "↑" : "↓"} {s.pin}</div>)}
          </div>
        </div>
      </div>
      <Notes items={d.assumptions} />
    </div>
  );
}

// --- Power ----------------------------------------------------------------------------------------------------------

interface PowerData {
  groups: Record<string, Record<string, Metric>>; ref_groups: Record<string, Record<string, Metric>>;
  total: Metric; ref_total?: Metric; agreement?: Record<string, number>; assumptions: string[]; model: string; seconds: number;
}

function PairBars({ groups, ours, tool }: { groups: string[]; ours: number[]; tool: number[] }) {
  const W = 420, H = 190, p = { l: 8, r: 8, t: 10, b: 26 };
  const max = Math.max(...ours, ...tool, 1e-15);
  const gw = (W - p.l - p.r) / groups.length, bw = gw * 0.32;
  return (
    <svg width={W} height={H} role="img" aria-label="Power by group, ours against OpenSTA">
      <line x1={p.l} x2={W - p.r} y1={H - p.b} y2={H - p.b} stroke={GRID} />
      {groups.map((g, i) => [tool[i], ours[i]].map((v, k) => {
        const h = ((H - p.t - p.b - 16) * v) / max, x = p.l + i * gw + gw * 0.16 + k * (bw + 2), y = H - p.b - h;
        return (
          <g key={`${g}${k}`}>
            <title>{`${g}, ${k ? "Die Studio" : "OpenSTA"}: ${fmt(v, "W")}`}</title>
            <path d={`M${x},${H - p.b} V${y + 3} q0,-3 3,-3 h${bw - 6} q3,0 3,3 V${H - p.b} Z`} fill={k ? OURS : TOOL} />
            <text x={x + bw / 2} y={y - 4} fill={INK} fontSize={9} textAnchor="middle">{fmt(v, "W")}</text>
          </g>);
      }))}
      {groups.map((g, i) => <text key={g} x={p.l + i * gw + gw / 2} y={H - 8} fill={MUTED} fontSize={11} textAnchor="middle">{g}</text>)}
    </svg>
  );
}

function PowerTab({ run }: { run: string }) {
  const [model, setModel] = useState("zero_delay");
  const { data: d, err } = useEngine<PowerData>(`/api/runs/${run}/engines/power?model=${model}`);
  const groups = ["Sequential", "Combinational", "Clock"];
  return (
    <div style={{ display: "grid", gap: 16 }}>
      <label style={{ fontSize: 13 }}>Switching activity model{" "}
        <select value={model} onChange={(e) => setModel(e.target.value)}>
          <option value="zero_delay">zero-delay (no glitches)</option><option value="najm">transition density (counts glitches)</option>
        </select></label>
      {err && <p style={{ color: OVER }}>{err}</p>}
      {!d && !err && <p style={{ color: MUTED }}>Running timing, then power…</p>}
      {d && <>
        <Side rows={[...groups.map((g) => ({ label: g, ours: d.groups[g]?.total, ref: d.ref_groups[g]?.total, agree: d.agreement?.[g] })),
          { label: "Total", ours: d.total, ref: d.ref_total, agree: d.agreement?.Total }]} />
        <Legend />
        <PairBars groups={groups} ours={groups.map((g) => d.groups[g].total.value)} tool={groups.map((g) => d.ref_groups[g]?.total.value ?? 0)} />
        <Notes items={d.assumptions} extra={model === "najm" ? "Transition density treats every input change as arriving at its own moment, so each one can make the output toggle: on deep adders and multipliers that counts glitches OpenSTA's zero-delay propagation does not, and combinational power comes out several times higher." : "OpenSTA propagates activity without delays; with the zero-delay model our numbers line up group by group."} />
      </>}
    </div>
  );
}

// --- Placement ------------------------------------------------------------------------------------------------------

interface PlacerData {
  core: [number, number, number, number]; row_height: number; width: number[]; cells: number; nets: number; rows: number;
  blockages: [number, number, number, number][]; io: [number, number][];
  snapshots: { label: string; hpwl: number; overflow: number; x: number[]; y: number[] }[];
  ref_xy: { x: number[]; y: number[] }; ours: Metric; ref: Metric; ratio: number; log: string[]; assumptions: string[]; seconds: number;
}

function CellCanvas({ d, x, y, color, label }: { d: PlacerData; x: number[]; y: number[]; color: string; label: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const S = 360;
  useEffect(() => {
    const c = ref.current; if (!c) return;
    const g = c.getContext("2d")!; const [x0, y0, x1, y1] = d.core;
    const k = S / Math.max(x1 - x0, y1 - y0);
    g.fillStyle = SURF; g.fillRect(0, 0, S, S);
    g.strokeStyle = GRID; g.strokeRect(0.5, 0.5, (x1 - x0) * k, (y1 - y0) * k);
    g.fillStyle = "#30363d";
    for (const [bx0, by0, bx1, by1] of d.blockages) g.fillRect((bx0 - x0) * k, S - (by1 - y0) * k, Math.max(1, (bx1 - bx0) * k), (by1 - by0) * k);
    g.fillStyle = color;
    for (let i = 0; i < x.length; i++) {
      const w = d.width[i] * k, h = Math.max(1, d.row_height * k * 0.9);
      g.fillRect((x[i] - d.width[i] / 2 - x0) * k, S - (y[i] - y0) * k - h / 2, Math.max(1, w), h);
    }
    g.fillStyle = INK;
    for (const [px, py] of d.io) g.fillRect((px - x0) * k - 1.5, S - (py - y0) * k - 1.5, 3, 3);
  }, [d, x, y, color]);
  return <figure style={{ margin: 0 }}><canvas ref={ref} width={S} height={S} style={{ border: `1px solid ${GRID}` }} /><figcaption style={{ fontSize: 12, color: MUTED }}>{label}</figcaption></figure>;
}

function PlacerTab({ run }: { run: string }) {
  const { data: d, err } = useEngine<PlacerData>(`/api/runs/${run}/engines/placer`);
  const [k, setK] = useState(0);
  const [playing, setPlaying] = useState(false);
  useEffect(() => { if (d) setK(d.snapshots.length - 1); }, [d]);
  useEffect(() => {
    if (!playing || !d) return;
    const t = setInterval(() => setK((v) => { if (v >= d.snapshots.length - 1) { setPlaying(false); return v; } return v + 1; }), 350);
    return () => clearInterval(t);
  }, [playing, d]);
  if (err) return <p style={{ color: OVER }}>{err}</p>;
  if (!d) return <p style={{ color: MUTED }}>Placing (quadratic placement, spreading, legalisation; larger designs take a minute)…</p>;
  const s = d.snapshots[k];
  return (
    <div style={{ display: "grid", gap: 16 }}>
      <Side rows={[{ label: "Wirelength (HPWL)", ours: d.ours, ref: d.ref }]} />
      <div style={{ fontSize: 13, display: "flex", gap: 12, alignItems: "center" }}>
        <button onClick={() => { if (k >= d.snapshots.length - 1) setK(0); setPlaying(!playing); }}>{playing ? "Pause" : "Play"}</button>
        <input type="range" min={0} max={d.snapshots.length - 1} value={k} onChange={(e) => { setPlaying(false); setK(+e.target.value); }} style={{ width: 280 }} />
        <span>{s.label}: HPWL {s.hpwl.toFixed(0)} µm, {(100 * s.overflow).toFixed(1)}% over density</span>
      </div>
      <div style={{ display: "flex", gap: 20, flexWrap: "wrap" }}>
        <CellCanvas d={d} x={s.x} y={s.y} color={OURS} label={`Die Studio placer · ${s.label}`} />
        <CellCanvas d={d} x={d.ref_xy.x} y={d.ref_xy.y} color={TOOL} label="OpenROAD placement (final)" />
        <Steps title="Wirelength while spreading" unit="um" series={[{ name: "Die Studio HPWL", color: OURS, values: d.snapshots.map((q) => q.hpwl) }, { name: "OpenROAD HPWL", color: TOOL, values: d.snapshots.map(() => d.ref.value) }]} />
      </div>
      <Notes items={d.assumptions} extra={`${d.cells.toLocaleString()} cells, ${d.nets.toLocaleString()} nets, ${d.rows} rows; placed in ${d.seconds} s. The first frame is the pure quadratic solution: every cell pulled to the middle, shortest wires, illegal overlaps. Each round spreads over-full areas and pulls the solution toward the spread positions; wirelength rises until the cells fit, then legalisation snaps them to rows and sites and swaps improve the result.`} />
    </div>
  );
}

// --- Routing --------------------------------------------------------------------------------------------------------

interface RouterData {
  grid: { x0: number; y0: number; size: number; nx: number; ny: number; cap_h: number; cap_v: number };
  snapshots: { label: string; overflow: number; wirelength: number; congestion: number[][] }[];
  ours: Record<string, Metric>; ref_grt?: Metric; ref_routed?: Metric; heatmap_correlation?: number;
  nets: number; connections: number; log: string[]; assumptions: string[]; seconds: number;
}

function CongestionCanvas({ c }: { c: number[][] }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const S = 360, ny = c.length, nx = c[0]?.length ?? 1, k = S / Math.max(nx, ny);
  useEffect(() => {
    const g = ref.current?.getContext("2d"); if (!g) return;
    g.fillStyle = SURF; g.fillRect(0, 0, S, S);
    for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
      const v = c[j][i];
      g.fillStyle = v > 1 ? OVER : RAMP[Math.min(RAMP.length - 1, Math.floor(v * (RAMP.length - 1)))];
      g.fillRect(i * k + 0.5, S - (j + 1) * k + 0.5, k - 1, k - 1);
    }
  }, [c, nx, ny, k]);
  return <canvas ref={ref} width={S} height={S} style={{ border: `1px solid ${GRID}` }} />;
}

function RouterTab({ run }: { run: string }) {
  const [adj, setAdj] = useState("0.50");
  const { data: d, err } = useEngine<RouterData>(`/api/runs/${run}/engines/router?adjustment=${adj}`);
  const [k, setK] = useState(0);
  useEffect(() => { if (d) setK(d.snapshots.length - 1); }, [d]);
  return (
    <div style={{ display: "grid", gap: 16 }}>
      <label style={{ fontSize: 13 }}>Track capacity held back (layer adjustment){" "}
        <select value={adj} onChange={(e) => setAdj(e.target.value)}>
          {["0.50", "0.70", "0.75", "0.80"].map((a) => <option key={a} value={a}>{a}{a === "0.50" ? " (as the flow)" : " (squeezed: forces negotiation)"}</option>)}
        </select></label>
      {err && <p style={{ color: OVER }}>{err}</p>}
      {!d && !err && <p style={{ color: MUTED }}>Routing…</p>}
      {d && <>
        <Side rows={[{ label: "Wirelength vs detailed route", ours: d.ours.wirelength, ref: d.ref_routed },
          { label: "Wirelength vs global-route estimate", ours: d.ours.wirelength, ref: d.ref_grt },
          { label: "Overflowed edges", ours: d.ours.overflow }]} />
        <div style={{ fontSize: 13, display: "flex", gap: 12, alignItems: "center" }}>
          <input type="range" min={0} max={d.snapshots.length - 1} value={k} onChange={(e) => setK(+e.target.value)} style={{ width: 280 }} />
          <span>{d.snapshots[k].label}: {d.snapshots[k].overflow} overflowed edges, {d.snapshots[k].wirelength.toFixed(0)} µm</span>
        </div>
        <div style={{ display: "flex", gap: 20, flexWrap: "wrap", alignItems: "flex-start" }}>
          <figure style={{ margin: 0 }}>
            <CongestionCanvas c={d.snapshots[k].congestion} />
            <figcaption style={{ fontSize: 12, color: MUTED, display: "flex", gap: 8, alignItems: "center" }}>
              usage / capacity: 0 <span style={{ display: "inline-block", width: 120, height: 8, background: `linear-gradient(90deg, ${RAMP.join(",")})` }} /> 100%
              <span style={{ display: "inline-block", width: 10, height: 8, background: OVER }} /> over capacity</figcaption>
          </figure>
          {d.snapshots.length === 1 && <p style={{ fontSize: 12, color: INK, maxWidth: 380, margin: 0 }}>Pattern routing alone left no edge over capacity, so there was nothing to negotiate. Hold back more track capacity above to make the router negotiate.</p>}
          <Steps title="Negotiation: overflowed edges per round" unit="edges" series={[{ name: "overflow", color: OURS, values: d.snapshots.map((s) => s.overflow) }]} />
        </div>
        <Notes items={d.assumptions} extra={`${d.grid.nx} x ${d.grid.ny} GCells of ${d.grid.size} µm; ${d.grid.cap_h} horizontal and ${d.grid.cap_v} vertical tracks per GCell edge. ${d.nets.toLocaleString()} nets as ${d.connections.toLocaleString()} two-pin connections, routed in ${d.seconds} s.${d.heatmap_correlation !== undefined ? ` Our congestion map correlates with OpenROAD's routing heatmap at r = ${d.heatmap_correlation.toFixed(2)}.` : ""} OpenROAD's global-route number is an estimate that counts more than the wire finally drawn, so the detailed-route length is the fairer comparison.`} />
      </>}
    </div>
  );
}

// --- Synthesis ------------------------------------------------------------------------------------------------------

interface SynthData {
  adder: string; goal: string; period_ns: number; steps: Record<string, number | string>[];
  ours: Record<string, Metric>; ref: Record<string, Metric>; cell_mix: [string, number][]; ref_mix: [string, number][];
  equivalence: { vectors: number; mismatches: number; method: string }; assumptions: string[]; seconds: number;
}
const MODES = [["ripple", "area"], ["ripple", "delay"], ["prefix", "area"], ["prefix", "delay"]] as const;

function SynthTab({ run }: { run: string }) {
  const [rows, setRows] = useState<(SynthData | null)[]>([null, null, null, null]);
  const [err, setErr] = useState("");
  const [sel, setSel] = useState(3);
  useEffect(() => {
    setRows([null, null, null, null]); setErr("");
    MODES.forEach(([a, g], i) => get<SynthData>(`/api/runs/${run}/engines/synth?adder=${a}&goal=${g}`)
      .then((d) => setRows((r) => r.map((x, j) => (j === i ? d : x)))).catch((e) => setErr(String(e.message ?? e))));
  }, [run]);
  const done = rows.filter(Boolean) as SynthData[];
  const ref = done[0]?.ref;
  const W = 420, H = 260, p = { l: 56, r: 16, t: 16, b: 40 };
  const pts = useMemo(() => [...done.map((d) => ({ name: `${d.adder} / ${d.goal}`, a: d.ours.area.value, s: d.ours.wns.value, c: OURS })),
    ...(ref ? [{ name: "Yosys + ABC", a: ref.area.value, s: ref.wns.value, c: TOOL }] : [])], [done, ref]);
  if (err) return <p style={{ color: OVER }}>{err}</p>;
  if (!ref) return <p style={{ color: MUTED }}>Synthesising four ways…</p>;
  const as = pts.map((q) => q.a), ss = pts.map((q) => q.s);
  const ax0 = Math.min(...as) * 0.95, ax1 = Math.max(...as) * 1.05, sy0 = Math.min(...ss) - 0.5, sy1 = Math.max(...ss) + 0.5;
  const X = (v: number) => p.l + ((v - ax0) / (ax1 - ax0)) * (W - p.l - p.r);
  const Y = (v: number) => H - p.b - ((v - sy0) / (sy1 - sy0)) * (H - p.t - p.b);
  const cur = rows[sel];
  return (
    <div style={{ display: "grid", gap: 16 }}>
      <table style={{ borderCollapse: "collapse", fontSize: 13 }}>
        <thead><tr>{["#", "Adders", "Mapping goal", "Cells", "Cell area", "Setup slack, no wires", "Equivalence"].map((h) => <th key={h} style={{ ...cell, color: MUTED }}>{h}</th>)}</tr></thead>
        <tbody>
          {rows.map((d, i) => (
            <tr key={i} onClick={() => setSel(i)} style={{ cursor: "pointer", background: i === sel ? "#1f6feb22" : "transparent" }}>
              <td style={cell}>{i + 1} · Die Studio</td><td style={cell}>{MODES[i][0]}</td><td style={cell}>{MODES[i][1]}</td>
              {d ? <><td style={cell}><MetricChip m={d.ours.cells} /></td><td style={cell}><MetricChip m={d.ours.area} /></td><td style={cell}><MetricChip m={d.ours.wns} /></td>
                <td style={cell}>{d.equivalence.mismatches === 0 ? `equal on ${d.equivalence.vectors} vectors` : `${d.equivalence.mismatches} MISMATCHES`}</td></>
                : <td style={{ ...cell, color: MUTED }} colSpan={4}>running…</td>}
            </tr>))}
          <tr><td style={cell}>Yosys + ABC</td><td style={cell} colSpan={2}>ORFS synthesis</td><td style={cell}><MetricChip m={ref.cells} /></td><td style={cell}><MetricChip m={ref.area} /></td><td style={cell}><MetricChip m={ref.wns} /></td><td style={cell} /></tr>
        </tbody>
      </table>
      <div style={{ display: "flex", gap: 24, flexWrap: "wrap", alignItems: "flex-start" }}>
        <figure style={{ margin: 0 }}>
          <svg width={W} height={H} role="img" aria-label="Area against slack for each synthesis">
            {[ax0, (ax0 + ax1) / 2, ax1].map((v) => <g key={v}><line x1={X(v)} x2={X(v)} y1={p.t} y2={H - p.b} stroke={GRID} /><text x={X(v)} y={H - p.b + 14} fill={MUTED} fontSize={10} textAnchor="middle">{v.toFixed(0)}</text></g>)}
            {[sy0, (sy0 + sy1) / 2, sy1].map((v) => <g key={v}><line x1={p.l} x2={W - p.r} y1={Y(v)} y2={Y(v)} stroke={GRID} /><text x={p.l - 6} y={Y(v) + 3} fill={MUTED} fontSize={10} textAnchor="end">{v.toFixed(1)}</text></g>)}
            {pts.map((q, i) => {
              const cx = X(q.a), cy = Y(q.s), abc = q.c === TOOL, right = cx > W - 110;
              const label = abc ? q.name : String(i + 1);
              return <g key={q.name}><title>{`${abc ? "" : `${i + 1}: `}${q.name}: ${q.a.toFixed(0)} µm², ${q.s.toFixed(2)} ns`}</title>
                <circle cx={cx} cy={cy} r={12} fill="transparent" />
                <circle cx={cx} cy={cy} r={6} fill={q.c} stroke={SURF} strokeWidth={2} />
                <text x={abc && right ? cx - 9 : cx} y={abc ? cy + 4 : cy - 10} fill={INK} fontSize={11}
                  textAnchor={abc ? (right ? "end" : "start") : "middle"}>{label}</text></g>;
            })}
            <text x={(W + p.l) / 2} y={H - 8} fill={MUTED} fontSize={11} textAnchor="middle">cell area (µm²) → smaller is left</text>
            <text x={14} y={(H - p.b) / 2} fill={MUTED} fontSize={11} transform={`rotate(-90 14 ${(H - p.b) / 2})`} textAnchor="middle">slack (ns) ↑ faster</text>
          </svg>
          <figcaption style={{ fontSize: 12, color: MUTED, maxWidth: W }}>Better is up and to the left. Both netlists are timed by the Die Studio STA with no wires, so the comparison is like for like.</figcaption>
        </figure>
        {cur && <div style={{ fontSize: 12 }}>
          <div style={{ color: INK, marginBottom: 4 }}>{cur.adder} adders, {cur.goal} mapping: {String(cur.steps[0].and_nodes)} AND nodes, {String(cur.steps[0].adder_boxes)} adder cells, {String(cur.steps[0].flip_flops)} flip-flops</div>
          <table style={{ borderCollapse: "collapse" }}><thead><tr><th style={{ ...cell, color: MUTED }}>Cell</th><th style={{ ...cell, color: MUTED }}>Die Studio</th><th style={{ ...cell, color: MUTED }}>Yosys + ABC</th></tr></thead>
            <tbody>{Array.from(new Set([...cur.cell_mix.map((c) => c[0]), ...cur.ref_mix.map((c) => c[0])])).slice(0, 14).map((c) => (
              <tr key={c}><td style={cell}>{c}</td><td style={cell}>{cur.cell_mix.find((x) => x[0] === c)?.[1] ?? 0}</td><td style={cell}>{cur.ref_mix.find((x) => x[0] === c)?.[1] ?? 0}</td></tr>))}</tbody></table>
        </div>}
      </div>
      <Notes items={done[0].assumptions} extra="Ripple adders are small but every carry waits for the one before; a parallel-prefix adder computes carries in log2(n) levels for more gates. Mapping for area picks the fewest cells; mapping for delay picks the shallowest cover. The adder structure moves the result far more than the mapping goal does." />
    </div>
  );
}

// --- view -----------------------------------------------------------------------------------------------------------

export function Engines({ runId }: { runId: string | null }) {
  const [runs, setRuns] = useState<{ run_id: string; design: string; extract: boolean }[]>([]);
  const [run, setRun] = useState("");
  const [tab, setTab] = useState<Tab>("sta");
  useEffect(() => {
    get<typeof runs>("/api/engines/runs").then((r) => {
      setRuns(r);
      const pick = r.find((x) => x.run_id === runId && x.extract) ?? r.find((x) => x.design === "mac8" && x.extract) ?? r[0];
      if (pick) setRun(pick.run_id);
    });
  }, [runId]);
  return (
    <div style={{ display: "grid", gap: 16 }}>
      <div style={{ display: "flex", gap: 16, alignItems: "center", flexWrap: "wrap" }}>
        <label style={{ fontSize: 13 }}>Run{" "}
          <select value={run} onChange={(e) => setRun(e.target.value)}>
            {runs.filter((r) => r.extract).map((r) => <option key={r.run_id} value={r.run_id}>{r.design} · {r.run_id}</option>)}
          </select></label>
        <div style={{ display: "flex", gap: 4 }}>
          {TABS.map((t) => <button key={t.id} onClick={() => setTab(t.id)} style={{ padding: "5px 12px", border: `1px solid ${GRID}`, borderRadius: 4, cursor: "pointer", color: INK, background: t.id === tab ? "#1f6feb33" : "transparent" }}>{t.label}</button>)}
        </div>
        <Legend />
      </div>
      <p style={{ fontSize: 12, color: MUTED, margin: 0, maxWidth: 900 }}>Each engine is our own small implementation of the textbook method, run on the same inputs the real tool used, with its result beside the tool's. Engine numbers are tagged educational and never stand in for the tool's.</p>
      {run && tab === "sta" && <StaTab run={run} />}
      {run && tab === "power" && <PowerTab run={run} />}
      {run && tab === "placer" && <PlacerTab run={run} />}
      {run && tab === "router" && <RouterTab run={run} />}
      {run && tab === "synth" && <SynthTab run={run} />}
    </div>
  );
}
