import { Link, useNavigate } from "@tanstack/react-router";
import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { api, type Manifest, type Metric, type TimingPath } from "../api";
import { MetricChip } from "../components/MetricChip";
import { Empty, ErrorBox, OutcomeBadge, PageSkeleton, Skeleton } from "../components/ui";
import { useResource, useRun, useRuns } from "../data";
import { Dataflow } from "../views/Dataflow";
import { Floorplan } from "../views/Floorplan";
import { Layout2D } from "../views/Layout2D";
import { Power } from "../views/Power";
import { Timing } from "../views/Timing";
import { Waves } from "../views/Waves";
import { SNAPSHOT, snapshotMeta } from "../snapshot";

// three.js views and the engines page load on demand, so the first page stays small
const Layout3D = lazy(() => import("../views/Layout3D").then((m) => ({ default: m.Layout3D })));
const Stack3D = lazy(() => import("../views/Stack3D").then((m) => ({ default: m.Stack3D })));
const Engines = lazy(() => import("../views/Engines").then((m) => ({ default: m.Engines })));

export type RunSearch = { study?: string; point?: string; stage?: string; cx?: number; cy?: number; s?: number; overlay?: string };
export function validateRunSearch(s: Record<string, unknown>): RunSearch {
  const str = (v: unknown) => (typeof v === "string" && /^[\w.:-]{1,120}$/.test(v) ? v : undefined);
  const num = (v: unknown) => { const n = typeof v === "number" ? v : typeof v === "string" ? Number(v) : NaN; return Number.isFinite(n) ? n : undefined; };
  return { study: str(s.study), point: str(s.point), stage: str(s.stage), cx: num(s.cx), cy: num(s.cy), s: num(s.s), overlay: str(s.overlay) };
}

export const TABS = [
  { id: "layout2d", label: "Layout 2D", needs: "finish" },
  { id: "layout3d", label: "Layout 3D", needs: "finish" },
  { id: "timing", label: "Timing", needs: "extract" },
  { id: "power", label: "Power", needs: "extract" },
  { id: "logs", label: "Logs", needs: null },
] as const;
export const MORE_TABS = [
  { id: "floorplan", label: "Floorplan", needs: "floorplan" },
  { id: "waves", label: "Waves", needs: "sim" },
  { id: "dataflow", label: "Dataflow", needs: "sim" },
  { id: "engines", label: "Engines vs Tools", needs: "finish" },
  { id: "stack3d", label: "Stacked 3D", needs: "finish" },
] as const;
export type TabId = (typeof TABS)[number]["id"] | (typeof MORE_TABS)[number]["id"];
export const ALL_TABS: readonly { id: TabId; label: string; needs: string | null }[] = [...TABS, ...MORE_TABS];

const stageOk = (m: Manifest, name: string) => m.stages.some((s) => s.name === name && s.status === "ok");

const PPA: { name: string; label: string }[] = [
  { name: "timing.setup.ws", label: "Setup WNS" }, { name: "timing.hold.ws", label: "Hold WNS" },
  { name: "design.instance.area", label: "Cell area" }, { name: "design.instance.utilization", label: "Utilisation" },
  { name: "power.total", label: "Power" }, { name: "drc_violations", label: "DRC" }, { name: "lvs_match", label: "LVS" },
];

function allMetrics(m: Manifest): Map<string, Metric> {
  const out = new Map<string, Metric>();
  for (const s of m.stages) for (const x of s.metrics) out.set(x.name, x); // later stages win, as in the finish report
  return out;
}

/** The card above every tab: PPA with fidelity tags, the gate verdict (including lvs_unsigned / label_only), provenance. */
function SummaryCard({ m }: { m: Manifest }) {
  const runs = useRuns();
  const summary = runs.data?.find((r) => r.run_id === m.run_id);
  const metrics = useMemo(() => allMetrics(m), [m]);
  const wall = m.stages.reduce((a, s) => a + (s.wall_s ?? 0), 0);
  const tags = new Set([...metrics.values()].map((x) => x.fidelity));
  const extra = ["drc_violations_top", "drc_waived", "lvs_unsigned"].map((n) => metrics.get(n)).filter(Boolean) as Metric[];
  return (
    <section className="card" data-testid="run-summary">
      <div className="between">
        <div>
          <h1 className="mono" style={{ fontSize: 17 }}>{m.run_id}</h1>
          <div className="row muted" style={{ fontSize: 13 }}>
            <Link to="/designs/$design" params={{ design: m.design }}>{m.design}</Link>
            <span>·</span><span>{m.pdk} / {m.library}</span><span>·</span><span>{m.executor}</span>
            <span>·</span><span>{(wall / 60).toFixed(1)} min of tool time</span>
          </div>
        </div>
        <div style={{ textAlign: "right" }}>
          <div className="muted" style={{ fontSize: 12 }}>Gate</div>
          {summary ? <OutcomeBadge o={summary.outcome} /> : runs.loading ? <Skeleton w={90} h={18} /> :
            <span className={`badge ${m.refusal ? "refused" : "neutral"}`}>{m.refusal ? `refused · ${m.refusal.code}` : "—"}</span>}
          {m.refusal && <div className="muted" style={{ fontSize: 12, maxWidth: 360 }}>{m.refusal.reason}</div>}
        </div>
      </div>
      <div className="grid" style={{ marginTop: 14, gridTemplateColumns: "repeat(auto-fill, minmax(170px, 1fr))" }}>
        {PPA.map((p) => <div className="stat" key={p.name}><span className="label">{p.label}</span><MetricChip m={metrics.get(p.name)} /></div>)}
        {extra.map((x) => <div className="stat" key={x.name}><span className="label">{x.name}</span><MetricChip m={x} /></div>)}
      </div>
      <div className="row muted" style={{ fontSize: 12, marginTop: 12 }}>
        <span>Fidelity in this run:</span>{[...tags].sort().map((t) => <span key={t} className="badge neutral">{t}</span>)}
        <span>· design {m.design_hash.slice(0, 10)}</span>
        {m.image && <span>· image {m.image.split("@")[1]?.slice(0, 15) ?? m.image}</span>}
        {Object.entries(m.tool_versions).map(([k, v]) => <span key={k}>· {k} {v}</span>)}
      </div>
    </section>
  );
}

export function RunLayout({ runId, tab, search }: { runId: string; tab: TabId | null; search: RunSearch }) {
  const run = useRun(runId);
  if (run.error) return run.error.startsWith("404") ? <Empty title={`No run ${runId}`}>It may have been moved to FarmShare. <Link to="/runs">All runs</Link></Empty> : <ErrorBox error={run.error} what={`run ${runId}`} />;
  if (!run.data) return <PageSkeleton rows={4} />;
  const m = run.data;
  const keep = { study: search.study, point: search.point };
  return (
    <div>
      <SummaryCard m={m} />
      <nav className="tabs" aria-label="Run views">
        <Link to="/runs/$runId" params={{ runId }} search={keep} activeOptions={{ exact: true, includeSearch: false }} activeProps={{ className: "active" }}>Overview</Link>
        {ALL_TABS.map((t) => {
          const ok = t.needs === null || stageOk(m, t.needs);
          return <Link key={t.id} to="/runs/$runId/$tab" params={{ runId, tab: t.id }} search={keep} activeOptions={{ includeSearch: false }}
            activeProps={{ className: "active" }} style={ok ? undefined : { opacity: 0.45 }} title={ok ? undefined : `Needs the ${t.needs} stage`}>{t.label}</Link>;
        })}
      </nav>
      {tab === null ? <Overview m={m} /> : <Suspense fallback={<PageSkeleton rows={6} />}><TabBody m={m} tab={tab} search={search} /></Suspense>}
    </div>
  );
}

function Overview({ m }: { m: Manifest }) {
  const params = Object.entries(m.parameters ?? {});
  return (
    <div style={{ display: "grid", gap: 20, gridTemplateColumns: "minmax(0, 3fr) minmax(0, 2fr)" }}>
      <section>
        <h2 style={{ marginTop: 0 }}>Stages</h2>
        {m.stages.length === 0 ? <Empty title="No stages recorded" /> :
          <table className="t"><thead><tr><th>Stage</th><th>Status</th><th className="num">Wall</th><th className="num">Metrics</th><th></th></tr></thead>
            <tbody>{m.stages.map((s, i) => (
              <tr key={`${s.name}-${i}`}>
                <td>{s.name}</td>
                <td><span className={`badge ${s.status === "ok" ? "admitted" : s.status === "skipped" ? "neutral" : "refused"}`}>{s.status}</span></td>
                <td className="num">{s.wall_s != null ? `${s.wall_s.toFixed(1)} s` : "—"}</td>
                <td className="num">{s.metrics.length}</td>
                <td>{s.log && <Link to="/runs/$runId/$tab" params={{ runId: m.run_id, tab: "logs" }} search={{ stage: s.name }}>log</Link>}</td>
              </tr>))}</tbody></table>}
      </section>
      <section>
        <h2 style={{ marginTop: 0 }}>Parameters</h2>
        {params.length === 0 ? <p className="muted">None recorded.</p> :
          <dl className="kv">{params.map(([k, v]) => <FragmentKV key={k} k={k} v={v} />)}</dl>}
      </section>
    </div>
  );
}

function FragmentKV({ k, v }: { k: string; v: unknown }) {
  const text = typeof v === "object" ? JSON.stringify(v) : String(v);
  return <><dt>{k}</dt><dd className="mono" style={{ wordBreak: "break-word" }}>{text.length > 240 ? `${text.slice(0, 240)}…` : text}</dd></>;
}

let flyPath: TimingPath | null = null; // Timing → Layout 3D hand-off (a path is too large for the URL)

function TabBody({ m, tab, search }: { m: Manifest; tab: TabId; search: RunSearch }) {
  const navigate = useNavigate();
  const t = ALL_TABS.find((x) => x.id === tab)!;
  if (t.needs && !stageOk(m, t.needs)) {
    return <Empty title={`${t.label} isn't available for this run`}>It needs the <code>{t.needs}</code> stage, which this run {m.stages.some((s) => s.name === t.needs) ? "did not complete" : "did not reach"}.</Empty>;
  }
  const id = m.run_id;
  if (SNAPSHOT && (tab === "layout2d" || tab === "layout3d")) return <SnapshotLayout id={id}>{body()}</SnapshotLayout>;
  return body();
  function body() { switch (tab) {
    case "layout2d": return <Layout2D runId={id} link={{ cx: search.cx, cy: search.cy, s: search.s, overlay: search.overlay }}
      onLink={(l) => navigate({ to: "/runs/$runId/$tab", params: { runId: id, tab: "layout2d" }, search: (p: RunSearch) => ({ ...p, ...l }), replace: true })} />;
    case "layout3d": return <Layout3D runId={id} path={flyPath} />;
    case "timing": return <Timing runId={id} onFly={(p) => { flyPath = p; navigate({ to: "/runs/$runId/$tab", params: { runId: id, tab: "layout3d" }, search: { study: search.study, point: search.point } }); }} />;
    case "power": return <Power runId={id} />;
    case "logs": return <Logs m={m} stage={search.stage} />;
    case "floorplan": return <Floorplan runId={id} />;
    case "waves": return <Waves runId={id} />;
    case "dataflow": return <Dataflow runId={id} />;
    case "engines": return <Engines runId={id} />;
    case "stack3d": return <Stack3D runId={id} />;
  } }
}

/** In the static preview only some runs carry their full layout (about 23 MB each); say so instead of failing. */
function SnapshotLayout({ id, children }: { id: string; children: React.ReactNode }) {
  const meta = useResource("snapshot-meta", snapshotMeta);
  if (!meta.data) return <Skeleton h={400} />;
  if (meta.data.layouts.includes(id)) return <>{children}</>;
  return <Empty title="Layout not included in this snapshot">
    The preview carries full layouts for {meta.data.layouts.length} runs (most sweep runs keep their layouts on FarmShare). This run's other tabs are here;
    its layout opens in the local app.{" "}
    {meta.data.layouts.length > 0 && <>Runs with a layout: {meta.data.layouts.map((r, i) => <span key={r}>{i ? ", " : ""}<Link to="/runs/$runId/$tab" params={{ runId: r, tab: "layout2d" }}>{r}</Link></span>)}.</>}
  </Empty>;
}

const MAX_LINES = 20000;

function Logs({ m, stage }: { m: Manifest; stage?: string }) {
  const withLogs = m.stages.filter((s) => s.log);
  const navigate = useNavigate();
  const current = stage && withLogs.some((s) => s.name === stage) ? stage : withLogs[withLogs.length - 1]?.name;
  const log = useResource(current ? `log:${m.run_id}:${current}` : null, () => api.log(m.run_id, current!));
  const [filter, setFilter] = useState("");
  useEffect(() => setFilter(""), [current]);
  if (withLogs.length === 0) return <Empty title="No logs recorded for this run" />;
  const lines = (log.data ?? "").split("\n");
  const shown = (filter ? lines.filter((l) => l.toLowerCase().includes(filter.toLowerCase())) : lines);
  const clipped = shown.length > MAX_LINES;
  return (
    <div style={{ display: "grid", gridTemplateColumns: "180px minmax(0, 1fr)", gap: 16 }}>
      <nav aria-label="Stages with logs" style={{ display: "grid", gap: 2, alignContent: "start" }}>
        {withLogs.map((s) => (
          <a key={s.name} href="#" className={s.name === current ? "active" : ""} style={{ padding: "4px 8px", borderRadius: 4, background: s.name === current ? "var(--accent-weak)" : undefined, color: "var(--text)" }}
            onClick={(e) => { e.preventDefault(); navigate({ to: "/runs/$runId/$tab", params: { runId: m.run_id, tab: "logs" }, search: (p: RunSearch) => ({ ...p, stage: s.name }) }); }}>
            {s.name} <span className={s.status === "ok" ? "faint" : ""} style={s.status === "ok" ? undefined : { color: "var(--bad)" }}>{s.status === "ok" ? "" : s.status}</span>
          </a>))}
      </nav>
      <div>
        <div className="row" style={{ marginBottom: 8 }}>
          <input className="search" type="search" placeholder="Filter lines…" aria-label="Filter log lines" value={filter} onChange={(e) => setFilter(e.target.value)} />
          <span className="muted" style={{ fontSize: 12 }}>Tool output, shown as text. {log.data ? `${shown.length.toLocaleString()} lines` : ""}{clipped ? ` (last ${MAX_LINES.toLocaleString()} shown)` : ""}</span>
        </div>
        {log.error ? <ErrorBox error={log.error} what={`the ${current} log`} /> : !log.data && log.loading ? <div style={{ display: "grid", gap: 6 }}>{Array.from({ length: 12 }, (_, i) => <Skeleton key={i} h={12} />)}</div> :
          <pre data-testid="log-text" style={{ background: "var(--bg-sunk)", border: "1px solid var(--line)", borderRadius: 6, padding: 12, margin: 0, maxHeight: "calc(100vh - 380px)", overflow: "auto", whiteSpace: "pre-wrap" }}>
            {(clipped ? shown.slice(-MAX_LINES) : shown).join("\n") || "(empty)"}
          </pre>}
      </div>
    </div>
  );
}
