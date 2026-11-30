import { Link, useNavigate } from "@tanstack/react-router";
import { useEffect, useMemo, useState } from "react";
import { api, type Manifest, type Metric } from "../api";
import { fmt } from "../components/MetricChip";
import { Empty, ErrorBox, OutcomeBadge, PageSkeleton } from "../components/ui";
import { load, useRuns } from "../data";

export type CompareSearch = { runs?: string };
export function validateCompareSearch(s: Record<string, unknown>): CompareSearch {
  return { runs: typeof s.runs === "string" && /^[\w.,-]{1,2000}$/.test(s.runs) ? s.runs : undefined };
}

// Which way is better, for highlighting only. Anything not listed is shown without a winner.
const BETTER: [RegExp, 1 | -1][] = [
  [/^timing\.(setup|hold)\.(ws|wns|tns)$/, 1],
  [/(area|power|wirelength|drc_violations|violations|\.count$|^route\..*overflow)/, -1],
];
const better = (name: string) => BETTER.find(([re]) => re.test(name))?.[1] ?? 0;

const HEAD = ["timing.setup.ws", "timing.hold.ws", "design.instance.area", "design.instance.utilization", "power.total", "drc_violations", "lvs_match"];

function metricsOf(m: Manifest): Map<string, Metric> {
  const out = new Map<string, Metric>();
  for (const s of m.stages) for (const x of s.metrics) out.set(x.name, x);
  return out;
}

/** Side-by-side metrics of 2–8 runs. Each value keeps its fidelity tag; the best per row (where "better" is
 *  defined) is marked, and every other value shows its change from the first run, the baseline. */
export function ComparePage({ search }: { search: CompareSearch }) {
  const ids = useMemo(() => (search.runs ?? "").split(",").filter(Boolean).slice(0, 8), [search.runs]);
  const [ms, setMs] = useState<(Manifest | string)[] | null>(null);
  const runs = useRuns();
  const navigate = useNavigate();
  const [all, setAll] = useState(false);
  useEffect(() => {
    setMs(null);
    Promise.all(ids.map((id) => load(`run:${id}`, () => api.run(id)).catch((e) => String(e.message ?? e)))).then(setMs);
  }, [ids]);
  if (ids.length < 2) return <><h1>Compare runs</h1><Empty title="Pick at least two runs">Tick runs in the <Link to="/runs">runs table</Link>, then choose Compare.</Empty></>;
  if (!ms) return <PageSkeleton rows={10} />;
  const good = ms.filter((m): m is Manifest => typeof m !== "string");
  const missing = ids.filter((_, i) => typeof ms[i] === "string");
  const maps = good.map(metricsOf);
  const names = [...new Set(maps.flatMap((m) => [...m.keys()]))];
  const rows = all ? [...HEAD.filter((n) => names.includes(n)), ...names.filter((n) => !HEAD.includes(n)).sort()] : HEAD.filter((n) => names.includes(n));
  const outcome = (id: string) => runs.data?.find((r) => r.run_id === id)?.outcome;
  const remove = (id: string) => navigate({ to: "/compare", search: { runs: ids.filter((x) => x !== id).join(",") || undefined } });
  return (
    <div style={{ display: "grid", gap: 12 }}>
      <div className="between">
        <div><h1>Compare runs</h1><p className="muted" style={{ margin: 0 }}>The first column is the baseline; other columns show the change from it. Green marks the best value where better is defined.</p></div>
        <label className="row muted"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} /> all {names.length} metrics</label>
      </div>
      {missing.length > 0 && <ErrorBox error={missing.join(", ")} what="these runs (they may have moved to FarmShare)" />}
      {good.length < 2 ? <Empty title="Fewer than two runs could be loaded" /> :
        <div style={{ overflow: "auto" }}>
          <table className="t" data-testid="compare-table">
            <thead><tr><th>Metric</th>{good.map((m, i) => (
              <th key={m.run_id} style={{ minWidth: 190 }}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <Link to="/runs/$runId" params={{ runId: m.run_id }} className="mono" style={{ fontSize: 12 }}>{m.run_id.replace(/-sky130$/, "")}</Link>
                  <button className="btn" style={{ padding: "0 6px" }} aria-label={`Remove ${m.run_id}`} onClick={() => remove(m.run_id)}>×</button>
                </div>
                <div className="row" style={{ marginTop: 4 }}>{i === 0 && <span className="badge neutral">baseline</span>}<OutcomeBadge o={outcome(m.run_id)} /></div>
                <div className="muted" style={{ fontWeight: 400, fontSize: 12 }}>{m.design}</div>
              </th>))}</tr></thead>
            <tbody>
              {rows.map((name) => {
                const vals = maps.map((mp) => mp.get(name));
                const dir = better(name);
                const nums = vals.map((v) => v?.value).filter((v): v is number => v !== undefined);
                const best = dir === 0 || nums.length < 2 ? undefined : dir > 0 ? Math.max(...nums) : Math.min(...nums);
                const base = vals[0]?.value;
                return (
                  <tr key={name}>
                    <td className="mono" style={{ fontSize: 12 }}>{name}</td>
                    {vals.map((v, i) => (
                      <td key={i} className="num" style={{ textAlign: "left" }}>
                        {v ? <>
                          <span className={best !== undefined && v.value === best && new Set(nums).size > 1 ? "best" : ""}>{fmt(v.value, v.unit)}</span>
                          {i > 0 && base !== undefined && base !== 0 && v.value !== base && v.unit !== "bool" &&
                            <span className="faint" style={{ fontSize: 11, marginLeft: 6 }}>{v.value > base ? "+" : ""}{(((v.value - base) / Math.abs(base)) * 100).toFixed(1)}%</span>}
                          <div className="faint" style={{ fontSize: 10 }} title={v.source}>{v.fidelity}</div>
                        </> : <span className="faint">—</span>}
                      </td>))}
                  </tr>);
              })}
              <tr><td className="muted">tool time</td>{good.map((m) => <td key={m.run_id} className="num" style={{ textAlign: "left" }}>{(m.stages.reduce((a, s) => a + (s.wall_s ?? 0), 0) / 60).toFixed(1)} min</td>)}</tr>
            </tbody>
          </table>
        </div>}
    </div>
  );
}
