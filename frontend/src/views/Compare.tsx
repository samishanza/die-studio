import { useEffect, useState } from "react";
import { api4, type CompareRow, type Metric, type Roofline } from "../api";
import { fmt, MetricChip } from "../components/MetricChip";

const INK = "#c9d1d9", MUTED = "#8b949e", GRID = "#21262d", MARK = "#58a6ff";
const cell: React.CSSProperties = { padding: "5px 10px", borderBottom: `1px solid ${GRID}`, textAlign: "left" };

/** One measure across array sizes: a single-series bar chart, value labels on the bars, hover for the source. */
function Bars({ title, rows, pick }: { title: string; rows: CompareRow[]; pick: (r: CompareRow) => Metric | undefined }) {
  const W = 260, H = 150, pad = { l: 8, r: 8, t: 22, b: 26 };
  const vals = rows.map((r) => pick(r)?.value ?? 0), max = Math.max(...vals, 1e-12);
  const bw = (W - pad.l - pad.r) / rows.length;
  const tag = rows.map(pick).find(Boolean)?.fidelity;
  return (
    <figure style={{ margin: 0 }}>
      <svg width={W} height={H} role="img" aria-label={title}>
        <text x={pad.l} y={14} fill={INK} fontSize={12}>{title}</text>
        {tag && <text x={W - pad.r} y={14} fill={MUTED} fontSize={10} textAnchor="end">{tag}</text>}
        <line x1={pad.l} x2={W - pad.r} y1={H - pad.b} y2={H - pad.b} stroke={GRID} />
        {rows.map((r, i) => {
          const m = pick(r), v = m?.value ?? 0, h = ((H - pad.t - pad.b - 14) * v) / max;
          const x = pad.l + i * bw + bw * 0.2, y = H - pad.b - h;
          return (
            <g key={r.design}>
              <title>{`${r.design}: ${m ? fmt(m.value, m.unit) : "n/a"} (${m?.fidelity}; ${m?.source ?? ""})`}</title>
              <rect x={x - 4} y={pad.t} width={bw * 0.6 + 8} height={H - pad.t - pad.b} fill="transparent" />
              <path d={`M${x},${H - pad.b} V${y + 4} q0,-4 4,-4 h${bw * 0.6 - 8} q4,0 4,4 V${H - pad.b} Z`} fill={MARK} />
              <text x={x + bw * 0.3} y={y - 4} fill={INK} fontSize={10} textAnchor="middle">{m ? fmt(m.value, m.unit) : "—"}</text>
              <text x={x + bw * 0.3} y={H - 8} fill={MUTED} fontSize={10} textAnchor="middle">{r.rows}×{r.cols}</text>
            </g>
          );
        })}
      </svg>
    </figure>
  );
}

function RooflineChart({ rf }: { rf: Roofline }) {
  const W = 620, H = 360, p = { l: 64, r: 16, t: 16, b: 44 };
  const xs = [0.1, ...rf.points.map((q) => q.intensity), rf.ridge_intensity * 8];
  const x0 = Math.log10(Math.min(...xs) / 2), x1 = Math.log10(Math.max(...xs) * 2);
  const y1 = Math.log10(rf.peak_ops * 2), y0 = Math.log10(Math.min(...rf.points.map((q) => q.achieved_ops), rf.edge_bw_bytes * 0.1) / 2);
  const X = (v: number) => p.l + ((Math.log10(v) - x0) / (x1 - x0)) * (W - p.l - p.r);
  const Y = (v: number) => H - p.b - ((Math.log10(v) - y0) / (y1 - y0)) * (H - p.t - p.b);
  const roof = (i: number) => Math.min(rf.peak_ops, rf.edge_bw_bytes * i);
  const curve = Array.from({ length: 60 }, (_, k) => 10 ** (x0 + ((x1 - x0) * k) / 59));
  const decades = (a: number, b: number) => { const out = []; for (let e = Math.ceil(a); e <= Math.floor(b); e++) out.push(10 ** e); return out; };
  return (
    <svg width={W} height={H} role="img" aria-label="Roofline">
      {decades(x0, x1).map((v) => <g key={`x${v}`}><line x1={X(v)} x2={X(v)} y1={p.t} y2={H - p.b} stroke={GRID} /><text x={X(v)} y={H - p.b + 14} fill={MUTED} fontSize={10} textAnchor="middle">{v}</text></g>)}
      {decades(y0, y1).map((v) => <g key={`y${v}`}><line x1={p.l} x2={W - p.r} y1={Y(v)} y2={Y(v)} stroke={GRID} /><text x={p.l - 6} y={Y(v) + 3} fill={MUTED} fontSize={10} textAnchor="end">{(v / 1e9).toPrecision(2)}</text></g>)}
      <text x={(W + p.l) / 2} y={H - 8} fill={MUTED} fontSize={11} textAnchor="middle">operational intensity (ops / byte at the array edge)</text>
      <text x={14} y={(H - p.b) / 2} fill={MUTED} fontSize={11} transform={`rotate(-90 14 ${(H - p.b) / 2})`} textAnchor="middle">GOP/s</text>
      <polyline points={curve.map((i) => `${X(i)},${Y(roof(i))}`).join(" ")} fill="none" stroke={INK} strokeWidth={2} />
      <text x={W - p.r} y={Y(rf.peak_ops) - 6} fill={INK} fontSize={11} textAnchor="end">peak {(rf.peak_ops / 1e9).toFixed(1)} GOP/s</text>
      {rf.points.map((q, i) => (
        <g key={q.workload}>
          <title>{`${q.workload}: ${(q.achieved_ops / 1e9).toFixed(2)} GOP/s, ${q.intensity.toFixed(1)} ops/B, ${(100 * q.utilization).toFixed(0)}% of PEs busy, ${q.cycles.toLocaleString()} cycles (estimate)`}</title>
          <circle cx={X(q.intensity)} cy={Y(q.achieved_ops)} r={12} fill="transparent" />
          <circle cx={X(q.intensity)} cy={Y(q.achieved_ops)} r={5} fill={MARK} stroke="#0d1117" strokeWidth={2} />
          {/* numbered, fanned out below-right so close points stay readable; the table below names them */}
          <line x1={X(q.intensity)} y1={Y(q.achieved_ops)} x2={X(q.intensity) + 18 + 16 * i} y2={Y(q.achieved_ops) + 22 + 14 * i} stroke={MUTED} />
          <text x={X(q.intensity) + 21 + 16 * i} y={Y(q.achieved_ops) + 26 + 14 * i} fill={INK} fontSize={11}>{i + 1}</text>
        </g>
      ))}
    </svg>
  );
}

interface CimRow { config: { name: string; rows: number; cols: number; w_bits: number; x_bits: number }; area_um2: number; fmax_mhz: number; power_w_at_fmax: number; throughput_gops: number; tops_per_w: number; energy_per_cycle_pj: number }

function CimPanel() {
  const [d, setD] = useState<{ rows: CimRow[]; assumptions: string[] } | null>(null);
  useEffect(() => { fetch("/api/cim/estimates").then((r) => r.json()).then(setD).catch(() => setD(null)); }, []);
  if (!d) return null;
  const est = (name: string, value: number, unit: string): Metric => ({ name, value, unit, fidelity: "estimate", source: "Die Studio CIM cost model from SKY130 HD Liberty cells" });
  return (
    <section>
      <h3 style={{ margin: "0 0 6px" }}>Digital compute-in-memory macro <span style={{ fontSize: 11, color: MUTED }}>estimate</span></h3>
      <p style={{ fontSize: 12, color: INK, maxWidth: 820, margin: "0 0 6px" }}>Weights stay in latches beside the adders; inputs stream one bit per cycle. Counted as if built from SKY130 HD standard cells, so these are upper bounds on area and energy that a custom bit-cell layout would beat. Throughput counts 2 ops per multiply-accumulate.</p>
      <table style={{ borderCollapse: "collapse", fontSize: 13 }}>
        <thead><tr>{["Macro", "Rows x cols", "Weight x input bits", "Area", "fmax", "Power at fmax", "Throughput", "Efficiency"].map((h) => <th key={h} style={{ ...cell, color: MUTED }}>{h}</th>)}</tr></thead>
        <tbody>{d.rows.map((r) => <tr key={r.config.name}><td style={cell}>{r.config.name}</td><td style={cell}>{r.config.rows} x {r.config.cols}</td><td style={cell}>{r.config.w_bits} x {r.config.x_bits}</td>
          <td style={cell}><MetricChip m={est("area", r.area_um2, "um^2")} /></td><td style={cell}><MetricChip m={est("fmax", r.fmax_mhz, "MHz")} /></td>
          <td style={cell}><MetricChip m={est("power", r.power_w_at_fmax, "W")} /></td><td style={cell}><MetricChip m={est("throughput", r.throughput_gops, "GOP/s")} /></td>
          <td style={cell}><MetricChip m={est("efficiency", r.tops_per_w, "TOPS/W")} /></td></tr>)}</tbody>
      </table>
      <ul style={{ fontSize: 12, color: MUTED, maxWidth: 820 }}>{d.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
    </section>
  );
}

export function Compare() {
  const [rows, setRows] = useState<CompareRow[]>([]);
  const [sel, setSel] = useState("");
  const [rf, setRf] = useState<Roofline | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { api4.compare().then((r) => { setRows(r); if (r.length) setSel(r[r.length - 1].design); }).catch((e) => setError(String(e))); }, []);
  useEffect(() => { if (sel) api4.roofline(sel).then(setRf).catch((e) => setError(String(e))); }, [sel]);
  if (error) return <p style={{ color: "#f85149" }}>{error}</p>;
  if (!rows.length) return <p style={{ opacity: 0.7 }}>No admitted runs of generated arrays yet.</p>;
  const M = (k: string) => (r: CompareRow) => r.metrics[k];
  const D = (k: string) => (r: CompareRow) => r.derived[k];
  return (
    <div style={{ display: "grid", gap: 20 }}>
      <table style={{ borderCollapse: "collapse", fontSize: 13 }}>
        <thead><tr>{["Array", "PEs", "Clock (met)", "fmax", "Setup WNS", "Cells", "Cell area", "Power", "Peak", "Flow time", "Run"].map((h) => <th key={h} style={{ ...cell, color: MUTED }}>{h}</th>)}</tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.design}>
            <td style={cell}>{r.design} <span style={{ color: MUTED }}>({r.dataflow})</span>
              <div style={{ fontSize: 11, color: r.admitted ? "#3fb950" : "#d29922" }}>{r.status}</div></td><td style={cell}>{r.pes}</td>
            <td style={cell}><MetricChip m={r.derived.clock_mhz} /></td><td style={cell}><MetricChip m={r.derived.fmax_mhz} /></td>
            <td style={cell}><MetricChip m={r.metrics.setup_wns} /></td><td style={cell}><MetricChip m={r.metrics.instances} /></td>
            <td style={cell}><MetricChip m={r.metrics.cell_area} /></td><td style={cell}><MetricChip m={r.metrics.power} /></td>
            <td style={cell}><MetricChip m={r.derived.peak_gops} /></td><td style={cell}>{(r.flow_wall_s / 60).toFixed(1)} min</td>
            <td style={{ ...cell, color: MUTED, fontSize: 11 }}>{r.run_id}</td>
          </tr>))}</tbody>
      </table>
      <div style={{ display: "flex", gap: 24, flexWrap: "wrap" }}>
        <Bars title="Cell area" rows={rows} pick={M("cell_area")} />
        <Bars title="Power (default activity)" rows={rows} pick={M("power")} />
        <Bars title="fmax estimate" rows={rows} pick={D("fmax_mhz")} />
        <Bars title="Peak throughput at met clock" rows={rows} pick={D("peak_gops")} />
      </div>
      <section>
        <h3 style={{ margin: "0 0 6px" }}>Roofline · <select value={sel} onChange={(e) => setSel(e.target.value)}>{rows.map((r) => <option key={r.design}>{r.design}</option>)}</select>
          <span style={{ fontSize: 11, color: MUTED, marginLeft: 8 }}>estimate</span></h3>
        {rf && <>
          <RooflineChart rf={rf} />
          <table style={{ borderCollapse: "collapse", fontSize: 12, marginTop: 8 }}>
            <thead><tr>{["#", "Workload", "GEMMs", "MACs", "Cycles", "PE utilisation", "ops/byte", "GOP/s"].map((h) => <th key={h} style={{ ...cell, color: MUTED }}>{h}</th>)}</tr></thead>
            <tbody>{rf.points.map((q, i) => <tr key={q.workload}><td style={cell}>{i + 1}</td><td style={cell}>{q.workload}</td><td style={cell}>{q.gemms}</td><td style={cell}>{q.macs.toLocaleString()}</td>
              <td style={cell}>{q.cycles.toLocaleString()}</td><td style={cell}>{(100 * q.utilization).toFixed(1)}%</td><td style={cell}>{q.intensity.toFixed(1)}</td><td style={cell}>{(q.achieved_ops / 1e9).toFixed(2)}</td></tr>)}</tbody>
          </table>
          <p style={{ fontSize: 12, color: INK, maxWidth: 800 }}>Ridge at {rf.ridge_intensity.toFixed(1)} ops/byte. Because partial sums leave the array after every K tile, the traffic per MAC is set mostly by the array shape, so every workload lands near the same intensity on a given array; larger arrays move the ridge and the workloads right.</p>
          <p style={{ fontSize: 12, color: MUTED, maxWidth: 800 }}>Assumptions: {rf.assumptions}. Cycle counts come from the array's schedule, which equals the simulated schedule length (tested).</p>
        </>}
      </section>
      <CimPanel />
    </div>
  );
}
