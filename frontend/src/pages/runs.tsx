import { Link, useNavigate } from "@tanstack/react-router";
import { useVirtualizer } from "@tanstack/react-virtual";
import { useMemo, useRef } from "react";
import { MetricChip } from "../components/MetricChip";
import { Empty, ErrorBox, OutcomeBadge, PageSkeleton } from "../components/ui";
import { metricOf, useRuns, type RunSummary } from "../data";

export type RunsSearch = { q?: string; design?: string; outcome?: string; sort?: SortKey; dir?: "asc" | "desc"; sel?: string };
export const MAX_COMPARE = 8;
export const selected = (s: RunsSearch) => (s.sel ? s.sel.split(",").filter(Boolean) : []);
export type SortKey = "started" | "run" | "design" | "outcome" | "wns" | "area" | "power";
const SORTS: SortKey[] = ["started", "run", "design", "outcome", "wns", "area", "power"];

export function validateRunsSearch(s: Record<string, unknown>): RunsSearch {
  const str = (v: unknown) => (typeof v === "string" && v.length > 0 && v.length < 200 ? v : undefined);
  return {
    q: str(s.q), design: str(s.design), outcome: str(s.outcome),
    sort: SORTS.includes(s.sort as SortKey) ? (s.sort as SortKey) : undefined,
    dir: s.dir === "asc" || s.dir === "desc" ? s.dir : undefined,
    sel: typeof s.sel === "string" && /^[\w.,-]{1,2000}$/.test(s.sel) ? s.sel.split(",").slice(0, MAX_COMPARE).join(",") : undefined,
  };
}

const val = (r: RunSummary, k: SortKey): string | number => {
  switch (k) {
    case "run": return r.run_id;
    case "design": return r.design;
    case "outcome": return `${r.outcome.kind}:${r.outcome.code ?? ""}`;
    case "wns": return metricOf(r, "timing.setup.ws")?.value ?? Number.NEGATIVE_INFINITY;
    case "area": return metricOf(r, "design.instance.area")?.value ?? Number.NEGATIVE_INFINITY;
    case "power": return metricOf(r, "power.total")?.value ?? Number.NEGATIVE_INFINITY;
    default: return r.started_at;
  }
};

export function filterRuns(runs: RunSummary[], s: RunsSearch): RunSummary[] {
  const q = s.q?.toLowerCase();
  const out = runs.filter((r) =>
    (!s.design || r.design === s.design) &&
    (!s.outcome || r.outcome.kind === s.outcome || `${r.outcome.kind}:${r.outcome.code}` === s.outcome) &&
    (!q || r.run_id.toLowerCase().includes(q) || r.design.toLowerCase().includes(q) || (r.outcome.code ?? "").includes(q) || r.executor.includes(q)));
  const k = s.sort ?? "started";
  const dir = (s.dir ?? (k === "started" ? "desc" : "asc")) === "asc" ? 1 : -1;
  return out.sort((a, b) => { const x = val(a, k), y = val(b, k); return (x < y ? -1 : x > y ? 1 : 0) * dir; });
}

const COLS: { key: SortKey | null; label: string }[] = [
  { key: "run", label: "Run" }, { key: "design", label: "Design" }, { key: "outcome", label: "Gate" },
  { key: "wns", label: "Setup WNS" }, { key: "area", label: "Cell area" }, { key: "power", label: "Power" },
  { key: "started", label: "Started" },
];

/** Searchable, sortable, filterable and virtualised (fixed 36 px rows). Filters and sort live in the URL. */
export function RunsTable({ runs, search, onSearch, fixedDesign, height = "calc(100vh - 230px)" }: {
  runs: RunSummary[]; search: RunsSearch; onSearch: (s: RunsSearch) => void; fixedDesign?: string; height?: string;
}) {
  const rows = useMemo(() => filterRuns(runs, { ...search, design: fixedDesign ?? search.design }), [runs, search, fixedDesign]);
  const designs = useMemo(() => [...new Set(runs.map((r) => r.design))].sort(), [runs]);
  const outcomes = useMemo(() => {
    const m = new Map<string, number>();
    runs.forEach((r) => { m.set(r.outcome.kind, (m.get(r.outcome.kind) ?? 0) + 1); if (r.outcome.code) { const k = `${r.outcome.kind}:${r.outcome.code}`; m.set(k, (m.get(k) ?? 0) + 1); } });
    return [...m.entries()].sort();
  }, [runs]);
  const parent = useRef<HTMLDivElement>(null);
  const v = useVirtualizer({ count: rows.length, getScrollElement: () => parent.current, estimateSize: () => 36, overscan: 12 });
  const sortBy = (k: SortKey) => {
    const cur = search.sort ?? "started";
    const dir = cur === k ? ((search.dir ?? (k === "started" ? "desc" : "asc")) === "asc" ? "desc" : "asc") : (k === "started" ? "desc" : "asc");
    onSearch({ ...search, sort: k, dir });
  };
  const arrow = (k: SortKey | null) => k && (search.sort ?? "started") === k ? ((search.dir ?? (k === "started" ? "desc" : "asc")) === "asc" ? " ↑" : " ↓") : "";
  const sel = selected(search);
  const toggle = (id: string) => {
    const next = sel.includes(id) ? sel.filter((x) => x !== id) : [...sel, id].slice(-MAX_COMPARE);
    onSearch({ ...search, sel: next.length ? next.join(",") : undefined });
  };
  const navigate = useNavigate();
  const cols = "36px minmax(250px, 2fr) minmax(100px, 0.9fr) minmax(140px, 1.1fr) 190px 190px 180px 130px";
  return (
    <div style={{ display: "grid", gap: 10 }}>
      <div className="row">
        <input className="search" type="search" placeholder="Search runs (id, design, gate code)…" aria-label="Search runs"
          value={search.q ?? ""} onChange={(e) => onSearch({ ...search, q: e.target.value || undefined })} />
        {!fixedDesign && (
          <select aria-label="Filter by design" value={search.design ?? ""} onChange={(e) => onSearch({ ...search, design: e.target.value || undefined })}>
            <option value="">All designs</option>
            {designs.map((d) => <option key={d}>{d}</option>)}
          </select>)}
        <select aria-label="Filter by gate outcome" value={search.outcome ?? ""} onChange={(e) => onSearch({ ...search, outcome: e.target.value || undefined })}>
          <option value="">Any gate outcome</option>
          {outcomes.map(([k, n]) => <option key={k} value={k}>{k.replace(":", " · ")} ({n})</option>)}
        </select>
        <span className="muted" data-testid="runs-count">{rows.length.toLocaleString()} of {runs.length.toLocaleString()} runs</span>
        <span style={{ flex: 1 }} />
        {sel.length > 0 && <>
          <button className="btn" onClick={() => onSearch({ ...search, sel: undefined })}>Clear selection</button>
          <Link to="/compare" search={{ runs: sel.join(",") }} className="btn" data-testid="compare-selected"
            aria-disabled={sel.length < 2} style={sel.length < 2 ? { opacity: 0.5, pointerEvents: "none" } : undefined}>
            Compare {sel.length} run{sel.length === 1 ? "" : "s"}</Link>
        </>}
      </div>
      <div className="vt" style={{ ["--cols" as string]: cols }} role="table" aria-rowcount={rows.length}>
        <div className="vt-head" role="row">
          <div role="columnheader" aria-label="Select" />
          {COLS.map((c) => <div key={c.label} role="columnheader" aria-sort={c.key && (search.sort ?? "started") === c.key ? ((search.dir ?? (c.key === "started" ? "desc" : "asc")) === "asc" ? "ascending" : "descending") : "none"}>
            {c.key ? <button onClick={() => sortBy(c.key!)}>{c.label}{arrow(c.key)}</button> : <span style={{ padding: "8px 10px", display: "block" }}>{c.label}</span>}
          </div>)}
        </div>
        {rows.length === 0 ? <div style={{ padding: 16 }}><Empty title="No runs match">Clear the search or filters to see all runs.</Empty></div> : (
          <div ref={parent} className="vt-body" style={{ height, maxHeight: rows.length * 36 + 2 }}>
            <div style={{ height: v.getTotalSize(), position: "relative" }}>
              {v.getVirtualItems().map((it) => {
                const r = rows[it.index];
                return (
                  <div key={r.run_id} className={`vt-row${sel.includes(r.run_id) ? " selected" : ""}`} role="row" style={{ transform: `translateY(${it.start}px)` }} data-testid="run-row"
                    onClick={(e) => { if ((e.target as HTMLElement).closest("input,a")) return; navigate({ to: "/runs/$runId", params: { runId: r.run_id } }); }}>
                    <div><input type="checkbox" aria-label={`Select ${r.run_id} for comparison`} checked={sel.includes(r.run_id)} onChange={() => toggle(r.run_id)} /></div>
                    <div className="mono" title={r.run_id}><Link to="/runs/$runId" params={{ runId: r.run_id }} style={{ color: "inherit" }}>{r.run_id}</Link></div>
                    <div>{r.design}</div>
                    <div><OutcomeBadge o={r.outcome} /></div>
                    <div><MetricChip m={metricOf(r, "timing.setup.ws")} /></div>
                    <div><MetricChip m={metricOf(r, "design.instance.area")} /></div>
                    <div><MetricChip m={metricOf(r, "power.total")} /></div>
                    <div className="muted">{r.started_at.slice(0, 16).replace("T", " ")}</div>
                  </div>);
              })}
            </div>
          </div>)}
      </div>
    </div>
  );
}

export function RunsPage({ search }: { search: RunsSearch }) {
  const runs = useRuns();
  const navigate = useNavigate();
  // the table's own navigate covers row clicks; this one keeps filters in the URL
  if (runs.error) return <ErrorBox error={runs.error} what="runs" />;
  if (!runs.data) return <PageSkeleton />;
  return (
    <>
      <h1>Runs</h1>
      <p className="muted" style={{ marginTop: 0 }}>Every flow run on this machine. Numbers carry their fidelity tag; hover for the source.</p>
      {runs.data.length === 0 ? <Empty title="No runs yet">Start one with <code>die run</code>.</Empty> :
        <RunsTable runs={runs.data} search={search} onSearch={(s) => navigate({ to: "/runs", search: s, replace: true })} />}
    </>
  );
}
