import { useNavigate } from "@tanstack/react-router";
import { useMemo, useState } from "react";
import type { Evaluation } from "../data";

// Validated with the dataviz validator (dark, surface #161b22, all pairs): blue/orange ΔE 33 normal, 27.5 CVD.
const FRONT = "#338ced";
const OTHER = "#e76624";
const W = 720, H = 380, M = { l: 72, r: 16, t: 16, b: 48 };

const LABEL: Record<string, string> = {
  clock_period_ns: "Clock period (ns)", power_w: "Power (W)", die_area_um2: "Die area (µm²)",
  pj_per_op: "Energy per op (pJ)", ns_per_op: "Time per op (ns)",
};
const label = (o: string) => LABEL[o] ?? o;
const short = (v: number) => Math.abs(v) >= 1000 ? v.toFixed(0) : Math.abs(v) >= 1 ? Number(v.toPrecision(3)).toString() : v.toPrecision(2);

function ticks(lo: number, hi: number, n = 5): number[] {
  const span = hi - lo || 1;
  const step = 10 ** Math.floor(Math.log10(span / n));
  const k = [1, 2, 5, 10].find((m) => span / (step * m) <= n) ?? 10;
  const s = step * k;
  const out: number[] = [];
  for (let v = Math.ceil(lo / s) * s; v <= hi + 1e-12; v += s) out.push(+v.toPrecision(12));
  return out;
}

/** Admitted points of a study on two of its objectives (all minimised). Points on the Pareto front, computed by the
 *  study across all objectives, are blue; other admitted points orange. Refused points have no objectives and are
 *  counted in the caption. Hover for values, click to open the point. */
export function ParetoChart({ study, evaluations, objectives }: { study: string; evaluations: Evaluation[]; objectives: string[] }) {
  const navigate = useNavigate();
  const [x, setX] = useState(objectives[0]);
  const [y, setY] = useState(objectives[1] ?? objectives[0]);
  const [hover, setHover] = useState<Evaluation | null>(null);
  const pts = useMemo(() => evaluations.filter((e) => e.admitted && e.objectives?.[x] != null && e.objectives?.[y] != null), [evaluations, x, y]);
  if (objectives.length < 2) return null;
  const xs = pts.map((e) => e.objectives![x]!), ys = pts.map((e) => e.objectives![y]!);
  const pad = (a: number[]) => { const lo = Math.min(...a), hi = Math.max(...a), p = (hi - lo || Math.abs(hi) || 1) * 0.06; return [lo - p, hi + p]; };
  const [x0, x1] = pts.length ? pad(xs) : [0, 1];
  const [y0, y1] = pts.length ? pad(ys) : [0, 1];
  const sx = (v: number) => M.l + ((v - x0) / (x1 - x0)) * (W - M.l - M.r);
  const sy = (v: number) => H - M.b - ((v - y0) / (y1 - y0)) * (H - M.t - M.b);
  const refused = evaluations.filter((e) => !e.admitted).length;
  const front = pts.filter((e) => e.on_front).length;
  return (
    <figure style={{ margin: 0 }} className="card">
      <div className="between" style={{ marginBottom: 8 }}>
        <figcaption>
          <b>Admitted points</b>
          <div className="muted" style={{ fontSize: 12 }}>{pts.length} admitted · {front} on the front (all {objectives.length} objectives, minimised){refused ? ` · ${refused} refused or not run, not plotted` : ""}</div>
        </figcaption>
        <div className="row" style={{ fontSize: 13 }}>
          <label className="row">x <select value={x} onChange={(e) => setX(e.target.value)} aria-label="x axis">{objectives.map((o) => <option key={o} value={o}>{label(o)}</option>)}</select></label>
          <label className="row">y <select value={y} onChange={(e) => setY(e.target.value)} aria-label="y axis">{objectives.map((o) => <option key={o} value={o}>{label(o)}</option>)}</select></label>
        </div>
      </div>
      <div className="row" style={{ fontSize: 12, gap: 16, marginBottom: 4 }} aria-hidden>
        <span className="row" style={{ gap: 6 }}><svg width="10" height="10"><circle cx="5" cy="5" r="4.5" fill={FRONT} /></svg>On the Pareto front</span>
        <span className="row" style={{ gap: 6 }}><svg width="10" height="10"><rect x="1" y="1" width="8" height="8" fill={OTHER} /></svg>Admitted, dominated</span>
      </div>
      <div style={{ position: "relative" }}>
        <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label={`${study}: ${label(y)} against ${label(x)}`} data-testid="pareto-chart" style={{ display: "block", maxWidth: 960 }}>
          {ticks(y0, y1).map((t) => <g key={`y${t}`}>
            <line x1={M.l} x2={W - M.r} y1={sy(t)} y2={sy(t)} stroke="#21262d" />
            <text x={M.l - 8} y={sy(t)} textAnchor="end" dominantBaseline="middle" fill="#8b949e" fontSize="11">{short(t)}</text></g>)}
          {ticks(x0, x1).map((t) => <g key={`x${t}`}>
            <line y1={M.t} y2={H - M.b} x1={sx(t)} x2={sx(t)} stroke="#21262d" />
            <text y={H - M.b + 16} x={sx(t)} textAnchor="middle" fill="#8b949e" fontSize="11">{short(t)}</text></g>)}
          <text x={(M.l + W - M.r) / 2} y={H - 8} textAnchor="middle" fill="#c9d1d9" fontSize="12">{label(x)}</text>
          <text transform={`translate(14 ${(M.t + H - M.b) / 2}) rotate(-90)`} textAnchor="middle" fill="#c9d1d9" fontSize="12">{label(y)}</text>
          {[...pts].sort((a, b) => Number(a.on_front) - Number(b.on_front)).map((e) => {
            const cx = sx(e.objectives![x]!), cy = sy(e.objectives![y]!), on = hover?.key === e.key;
            return <g key={e.key} style={{ cursor: "pointer" }} onMouseEnter={() => setHover(e)} onMouseLeave={() => setHover(null)}
              onClick={() => navigate({ to: "/studies/$study/points/$point", params: { study, point: e.key } })}>
              {e.on_front ? <circle cx={cx} cy={cy} r={on ? 7 : 5} fill={FRONT} stroke="#161b22" strokeWidth="2" />
                : <rect x={cx - (on ? 6 : 4)} y={cy - (on ? 6 : 4)} width={on ? 12 : 8} height={on ? 12 : 8} fill={OTHER} stroke="#161b22" strokeWidth="2" />}
              <circle cx={cx} cy={cy} r={12} fill="transparent" />
            </g>;
          })}
        </svg>
        {hover && (
          <div role="tooltip" style={{ position: "absolute", left: `${(sx(hover.objectives![x]!) / W) * 100}%`, top: `${(sy(hover.objectives![y]!) / H) * 100}%`,
            transform: "translate(12px, -50%)", background: "#0d1117", border: "1px solid #30363d", borderRadius: 6, padding: "6px 10px", fontSize: 12, pointerEvents: "none", whiteSpace: "nowrap", zIndex: 2 }}>
            <b>Point {hover.key}</b> {hover.on_front ? "· on the front" : ""}
            {objectives.map((o) => <div key={o}><span className="muted">{label(o)}</span> {hover.objectives?.[o] != null ? short(hover.objectives[o]!) : "—"}</div>)}
          </div>)}
      </div>
    </figure>
  );
}
