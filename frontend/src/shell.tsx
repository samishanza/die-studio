import { Link, Outlet, useLocation, useNavigate, useRouterState } from "@tanstack/react-router";
import { Command } from "cmdk";
import { Fragment, useEffect, useState } from "react";
import { api } from "./api";
import { SNAPSHOT, snapshotMeta } from "./snapshot";
import { designNames, useDesigns, useResearch, useResource, useRuns, useStudies } from "./data";
import { OutcomeBadge } from "./components/ui";

const NAV = [
  { to: "/", label: "Home", exact: true },
  { to: "/designs", label: "Designs" },
  { to: "/studies", label: "Studies" },
  { to: "/runs", label: "Runs" },
  { to: "/compare", label: "Compare runs" },
  { to: "/research", label: "Research" },
] as const;
const TOOLS = [
  { tool: "accelerators", label: "Accelerators & Roofline" },
  { tool: "design-space", label: "Design Space" },
  { tool: "rtl", label: "RTL Editor" },
] as const;

export function Shell() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setOpen((o) => !o); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return (
    <div className="shell">
      <nav className="side" aria-label="Main">
        <div className="brand"><Link to="/" style={{ color: "inherit" }}>Die Studio</Link>
          <button className="kbd" onClick={() => setOpen(true)} aria-label="Open command palette" title="Search (⌘K)">⌘K</button></div>
        <Link to="/runs/new" className="new-run" activeProps={{ className: "new-run active" }}>+ New run</Link>
        {NAV.map((n) => (
          <Link key={n.to} to={n.to} activeOptions={{ exact: "exact" in n }} activeProps={{ className: "active" }}>{n.label}</Link>
        ))}
        <div className="group">Tools</div>
        {TOOLS.map((t) => (
          <Link key={t.tool} to="/tools/$tool" params={{ tool: t.tool }} activeProps={{ className: "active" }}>{t.label}</Link>
        ))}
      </nav>
      <div className="main">
        <header className="topbar"><Breadcrumbs /></header>
        <ApiBanner />
        <main className="content" id="content"><Outlet /></main>
      </div>
      {open && <Palette onClose={() => setOpen(false)} />}
    </div>
  );
}

/** Shown when the backend can't be reached (e.g. a static preview build): one plain notice instead of a raw error
 *  on every page. */
function ApiBanner() {
  const probe = useResource<string[]>("stages", api.stages);
  const meta = useResource(SNAPSHOT ? "snapshot-meta" : null, snapshotMeta);
  if (SNAPSHOT) return (
    <div role="status" data-testid="snapshot-banner" className="api-banner">
      <b>Read-only snapshot</b>{meta.data ? <> taken {meta.data.taken_at.slice(0, 10)}: {meta.data.runs} runs, full layouts for {meta.data.layouts.length} of them</> : null}.
      Nothing can be run or saved here. Runs without a layout show their other tabs.
    </div>);
  if (!probe.error) return null;
  return (
    <div role="status" data-testid="api-banner" className="api-banner">
      <b>No data here.</b> This page can't reach the Die Studio API, so runs, studies and layouts don't load.
      Run the API on the Mac (<code>uvicorn backend.api.app:app</code>) and open the app locally to see them.
    </div>
  );
}

type Crumb = { label: string; href?: string };
const TAB_LABEL: Record<string, string> = {
  layout2d: "Layout 2D", layout3d: "Layout 3D", timing: "Timing", power: "Power", logs: "Logs", floorplan: "Floorplan",
  waves: "Waves", dataflow: "Dataflow", engines: "Engines vs Tools", stack3d: "Stacked 3D",
};
const TOOL_LABEL: Record<string, string> = Object.fromEntries(TOOLS.map((t) => [t.tool, t.label]));

/** Built from the URL alone, so a reloaded or shared link shows the same trail. A run opened from a study point
 *  carries ?study=&point= and its trail goes through the study. */
export function crumbsFor(pathname: string, search: Record<string, unknown>): Crumb[] {
  const seg = pathname.split("/").filter(Boolean).map(decodeURIComponent);
  const c: Crumb[] = [{ label: "Home", href: "/" }];
  const enc = encodeURIComponent;
  if (seg[0] === "designs") {
    c.push({ label: "Designs", href: "/designs" });
    if (seg[1]) c.push({ label: seg[1], href: `/designs/${enc(seg[1])}` });
  } else if (seg[0] === "studies") {
    c.push({ label: "Studies", href: "/studies" });
    if (seg[1]) c.push({ label: seg[1], href: `/studies/${enc(seg[1])}` });
    if (seg[2] === "points" && seg[3]) c.push({ label: `point ${seg[3]}`, href: `/studies/${enc(seg[1])}/points/${enc(seg[3])}` });
  } else if (seg[0] === "compare") {
    c.push({ label: "Runs", href: "/runs" }, { label: "Compare" });
  } else if (seg[0] === "runs" && seg[1] === "new") {
    c.push({ label: "Runs", href: "/runs" }, { label: "New run" });
  } else if (seg[0] === "runs") {
    const study = typeof search.study === "string" ? search.study : null;
    const point = typeof search.point === "string" ? search.point : null;
    if (study) {
      c.push({ label: "Studies", href: "/studies" }, { label: study, href: `/studies/${enc(study)}` });
      if (point) c.push({ label: `point ${point}`, href: `/studies/${enc(study)}/points/${enc(point)}` });
    } else c.push({ label: "Runs", href: "/runs" });
    const q = study ? `?study=${enc(study)}${point ? `&point=${enc(point)}` : ""}` : "";
    if (seg[1]) c.push({ label: seg[1], href: `/runs/${enc(seg[1])}${q}` });
    if (seg[2]) c.push({ label: TAB_LABEL[seg[2]] ?? seg[2], href: `/runs/${enc(seg[1])}/${enc(seg[2])}${q}` });
  } else if (seg[0] === "research") {
    c.push({ label: "Research", href: "/research" });
    if (seg[1]) c.push({ label: seg.slice(1).join("/"), href: `/research/${seg.slice(1).map(enc).join("/")}` });
  } else if (seg[0] === "tools" && seg[1]) {
    c.push({ label: "Tools" }, { label: TOOL_LABEL[seg[1]] ?? seg[1], href: `/tools/${enc(seg[1])}` });
  }
  return c;
}

function Breadcrumbs() {
  const loc = useLocation();
  const crumbs = crumbsFor(loc.pathname, loc.search as Record<string, unknown>);
  const navigate = useNavigate();
  return (
    <nav className="crumbs" aria-label="Breadcrumb">
      {crumbs.map((c, i) => (
        <Fragment key={i}>
          {i > 0 && <span className="sep">/</span>}
          {i === crumbs.length - 1 || !c.href ? <span className={i === crumbs.length - 1 ? "here" : "muted"} aria-current={i === crumbs.length - 1 ? "page" : undefined}>{c.label}</span>
            : <a href={c.href} onClick={(e) => { if (e.metaKey || e.ctrlKey) return; e.preventDefault(); navigate({ href: c.href! }); }}>{c.label}</a>}
        </Fragment>
      ))}
    </nav>
  );
}

function Palette({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const runs = useRuns();
  const designs = useDesigns();
  const studies = useStudies();
  const research = useResearch();
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const go = (href: string) => { onClose(); navigate({ href }); };
  useEffect(() => { const k = (e: KeyboardEvent) => e.key === "Escape" && onClose(); window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, [onClose]);
  const enc = encodeURIComponent;
  const loading = runs.loading || studies.loading || designs.loading;
  return (
    <div className="palette-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <Command className="palette" label="Command palette" loop>
        <Command.Input autoFocus placeholder="Search designs, studies, runs, notes…" />
        <Command.List>
          {loading && <Command.Loading><div style={{ padding: 12 }} className="muted">Loading…</div></Command.Loading>}
          <Command.Empty>No match.</Command.Empty>
          <Command.Group heading="Pages">
            {[...NAV.map((n) => ({ href: n.to, label: n.label })), ...TOOLS.map((t) => ({ href: `/tools/${t.tool}`, label: t.label }))]
              .filter((p) => p.href !== pathname)
              .map((p) => <Command.Item key={p.href} value={`page ${p.label}`} onSelect={() => go(p.href)}>{p.label}</Command.Item>)}
          </Command.Group>
          <Command.Group heading="Designs">
            {designNames(designs.data, runs.data).map((d) => (
              <Command.Item key={d} value={`design ${d}`} onSelect={() => go(`/designs/${enc(d)}`)}>{d}</Command.Item>))}
          </Command.Group>
          <Command.Group heading="Studies">
            {(studies.data ?? []).map((s) => (
              <Command.Item key={s.name} value={`study ${s.name} ${s.strategy}`} onSelect={() => go(`/studies/${enc(s.name)}`)}>
                {s.name}<span className="muted">{s.strategy} · {s.evaluations.length} points</span></Command.Item>))}
          </Command.Group>
          <Command.Group heading="Runs">
            {(runs.data ?? []).map((r) => (
              <Command.Item key={r.run_id} value={`run ${r.run_id}`} onSelect={() => go(`/runs/${enc(r.run_id)}`)}>
                <span className="mono">{r.run_id}</span><OutcomeBadge o={r.outcome} /></Command.Item>))}
          </Command.Group>
          <Command.Group heading="Research notes">
            {(research.data ?? []).map((n) => (
              <Command.Item key={n.name} value={`note ${n.title} ${n.name}`} onSelect={() => go(`/research/${n.name}`)}>{n.title}</Command.Item>))}
          </Command.Group>
        </Command.List>
      </Command>
    </div>
  );
}
