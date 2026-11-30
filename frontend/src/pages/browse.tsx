import { Link, useNavigate } from "@tanstack/react-router";
import { Fragment, useMemo } from "react";
import { Empty, ErrorBox, OutcomeBadge, PageSkeleton, Stat } from "../components/ui";
import { designNames, useDesigns, useResearch, useRuns, useStudies, type Evaluation, type Outcome, type Study } from "../data";
import { ParetoChart } from "../components/ParetoChart";
import { RunsTable, type RunsSearch } from "./runs";

const enc = encodeURIComponent;

export function Home() {
  const runs = useRuns();
  const studies = useStudies();
  const research = useResearch();
  const designs = useDesigns();
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    runs.data?.forEach((r) => { c[r.outcome.kind] = (c[r.outcome.kind] ?? 0) + 1; });
    return c;
  }, [runs.data]);
  if (runs.error) return <ErrorBox error={runs.error} what="runs" />;
  return (
    <div style={{ display: "grid", gap: 24 }}>
      <div>
        <h1>Die Studio</h1>
        <p className="muted" style={{ margin: 0 }}>RTL to routed GDSII on SKY130, every stage visible. For learning and research, not sign-off. Press <span className="kbd">⌘K</span> to jump anywhere.</p>
      </div>
      <div className="grid">
        <Link to="/runs" className="card" style={{ color: "inherit" }}><Stat label="Runs">{runs.data ? <b style={{ fontSize: 22 }}>{runs.data.length.toLocaleString()}</b> : "…"}</Stat>
          <div className="row" style={{ marginTop: 6 }}>{(["admitted", "label_only", "refused", "running"] as const).filter((k) => counts[k]).map((k) =>
            <span key={k} className={`badge ${k}`}>{counts[k]} {k.replace("_", " ")}</span>)}</div></Link>
        <Link to="/studies" className="card" style={{ color: "inherit" }}><Stat label="Studies">{studies.data ? <b style={{ fontSize: 22 }}>{studies.data.length}</b> : "…"}</Stat>
          <div className="muted" style={{ marginTop: 6, fontSize: 13 }}>design-space exploration: grid, random, BO</div></Link>
        <Link to="/designs" className="card" style={{ color: "inherit" }}><Stat label="Designs">{designs.data && runs.data ? <b style={{ fontSize: 22 }}>{designNames(designs.data, runs.data).length}</b> : "…"}</Stat>
          <div className="muted" style={{ marginTop: 6, fontSize: 13 }}>accelerators, macro-dose sets, CIM</div></Link>
        <Link to="/research" className="card" style={{ color: "inherit" }}><Stat label="Research notes">{research.data ? <b style={{ fontSize: 22 }}>{research.data.length}</b> : "…"}</Stat>
          <div className="muted" style={{ marginTop: 6, fontSize: 13 }}>results, pre-registrations, known limitations</div></Link>
      </div>
      <section>
        <div className="between"><h2 style={{ marginTop: 0 }}>Recent runs</h2><Link to="/runs">All runs →</Link></div>
        {!runs.data ? <PageSkeleton rows={5} /> : runs.data.length === 0 ? <Empty title="No runs yet" /> :
          <table className="t"><tbody>{runs.data.slice(0, 8).map((r) => (
            <tr key={r.run_id}><td className="mono"><Link to="/runs/$runId" params={{ runId: r.run_id }}>{r.run_id}</Link></td>
              <td>{r.design}</td><td><OutcomeBadge o={r.outcome} /></td><td className="muted">{r.started_at.slice(0, 16).replace("T", " ")}</td></tr>))}</tbody></table>}
      </section>
    </div>
  );
}

export function DesignsPage() {
  const runs = useRuns();
  const designs = useDesigns();
  if (runs.error) return <ErrorBox error={runs.error} what="runs" />;
  if (!runs.data || !designs.data) return <PageSkeleton />;
  const names = designNames(designs.data, runs.data);
  const byDesign = new Map<string, number>();
  runs.data.forEach((r) => byDesign.set(r.design, (byDesign.get(r.design) ?? 0) + 1));
  const info = new Map(designs.data.map((d) => [d.name, d]));
  // group generated sets (dv2k_main_000…) under their family so the list stays readable
  const family = (n: string) => n.replace(/_\d{3}$/, "_*").replace(/^(dr_k\d)_p\d$/, "$1_p*").replace(/^dv2c_.*$/, "dv2c_*").replace(/^(v2_\w+?\d+x\d+)_i\d_p\d$/, "$1_*");
  const groups = new Map<string, string[]>();
  names.forEach((n) => { const f = family(n); groups.set(f, [...(groups.get(f) ?? []), n]); });
  return (
    <>
      <h1>Designs</h1>
      <p className="muted" style={{ marginTop: 0 }}>{names.length} designs. Generated sets are grouped by family.</p>
      {names.length === 0 ? <Empty title="No designs" /> :
        <table className="t"><thead><tr><th>Design</th><th>Top</th><th className="num">Clock</th><th className="num">Runs</th></tr></thead>
          <tbody>{[...groups.entries()].map(([f, members]) => members.length === 1 ? (
            <tr key={f}><td><Link to="/designs/$design" params={{ design: members[0] }}>{members[0]}</Link></td>
              <td className="mono">{info.get(members[0])?.top ?? "—"}</td>
              <td className="num">{info.get(members[0]) ? `${info.get(members[0])!.clock_period_ns} ns` : "—"}</td>
              <td className="num">{byDesign.get(members[0]) ?? 0}</td></tr>
          ) : (
            <tr key={f}><td colSpan={4}>
              <details><summary><b>{f}</b> <span className="muted">· {members.length} designs · {members.reduce((a, n) => a + (byDesign.get(n) ?? 0), 0)} runs</span></summary>
                <div className="row" style={{ marginTop: 6 }}>{members.map((n) => <Link key={n} to="/designs/$design" params={{ design: n }} className="mono">{n}</Link>)}</div>
              </details></td></tr>
          ))}</tbody></table>}
    </>
  );
}

export function DesignPage({ design, search }: { design: string; search: RunsSearch }) {
  const runs = useRuns();
  const designs = useDesigns();
  const studies = useStudies();
  const navigate = useNavigate();
  if (runs.error) return <ErrorBox error={runs.error} what="runs" />;
  if (!runs.data || !designs.data) return <PageSkeleton />;
  const info = designs.data.find((d) => d.name === design);
  const mine = runs.data.filter((r) => r.design === design);
  if (!info && mine.length === 0) return <Empty title={`No design ${design}`}><Link to="/designs">All designs</Link></Empty>;
  const related = (studies.data ?? []).filter((s) => s.design === design || s.space === design);
  return (
    <div style={{ display: "grid", gap: 16 }}>
      <div>
        <h1 className="mono">{design}</h1>
        {info ? <div className="row muted">top <code>{info.top}</code><span>·</span>clock {info.clock_period_ns} ns<span>·</span><code>{info.path}</code>
          <span style={{ flex: 1 }} /><Link to="/runs/new" search={{ design }} className="btn">New run of {design}</Link></div>
          : <div className="muted">No design.json on this machine; runs only.</div>}
      </div>
      {related.length > 0 && <div className="row"><span className="muted">Studies:</span>{related.map((s) => <Link key={s.name} to="/studies/$study" params={{ study: s.name }}>{s.name}</Link>)}</div>}
      <h2 style={{ margin: 0 }}>Runs</h2>
      {mine.length === 0 ? <Empty title="No runs of this design yet" /> :
        <RunsTable runs={mine} fixedDesign={design} search={search} height="calc(100vh - 330px)"
          onSearch={(s) => navigate({ to: "/designs/$design", params: { design }, search: { ...s, design: undefined }, replace: true })} />}
    </div>
  );
}

export function evalOutcome(e: Evaluation): Outcome {
  if (e.outcome) return { kind: e.outcome.kind as Outcome["kind"], code: e.outcome.code };
  if (e.admitted) return { kind: "admitted", code: null };
  if (e.refusal === "not_run" || !e.run_id) return { kind: "running", code: "not run" };
  return { kind: "refused", code: e.refusal };
}

const fmtObj = (v: number | null | undefined) => v == null ? "—" : Math.abs(v) >= 1000 ? v.toFixed(0) : Number(v.toPrecision(4)).toString();

export function StudiesPage() {
  const studies = useStudies();
  if (studies.error) return <ErrorBox error={studies.error} what="studies" />;
  if (!studies.data) return <PageSkeleton />;
  return (
    <>
      <h1>Studies</h1>
      <p className="muted" style={{ marginTop: 0 }}>Design-space exploration. Objectives are tool outputs (signoff-tool); hypervolume is educational.</p>
      {studies.data.length === 0 ? <Empty title="No studies yet">Run <code>die explore</code>.</Empty> :
        <table className="t"><thead><tr><th>Study</th><th>Space</th><th>Strategy</th><th className="num">Seed</th><th className="num">Points</th><th className="num">Admitted</th><th className="num">On front</th></tr></thead>
          <tbody>{studies.data.map((s) => (
            <tr key={s.name}><td><Link to="/studies/$study" params={{ study: s.name }}>{s.name}</Link></td><td className="mono">{s.space}</td><td>{s.strategy}</td>
              <td className="num">{s.seed}</td><td className="num">{s.evaluations.length}/{s.budget}</td>
              <td className="num">{s.evaluations.filter((e) => e.admitted).length}</td><td className="num">{s.evaluations.filter((e) => e.on_front).length}</td></tr>))}</tbody></table>}
    </>
  );
}

function findStudy(list: Study[] | undefined, name: string) { return list?.find((s) => s.name === name); }

export function StudyPage({ study }: { study: string }) {
  const studies = useStudies();
  const navigate = useNavigate();
  if (studies.error) return <ErrorBox error={studies.error} what="studies" />;
  if (!studies.data) return <PageSkeleton />;
  const st = findStudy(studies.data, study);
  if (!st) return <Empty title={`No study ${study}`}><Link to="/studies">All studies</Link></Empty>;
  const keys = Object.keys(st.evaluations[0]?.settings ?? {});
  const hv = st.hv_curve.filter((x): x is number => x != null);
  return (
    <div style={{ display: "grid", gap: 16 }}>
      <div>
        <h1>{st.name}</h1>
        <div className="row muted">{st.strategy}<span>·</span>space <code>{st.space}</code><span>·</span>seed {st.seed}<span>·</span>batch {st.batch}<span>·</span>{st.evaluations.length}/{st.budget} points</div>
      </div>
      <div className="grid">
        <div className="card"><Stat label="Admitted">{st.evaluations.filter((e) => e.admitted).length}</Stat></div>
        <div className="card"><Stat label="On the Pareto front">{st.evaluations.filter((e) => e.on_front).length}</Stat></div>
        <div className="card"><Stat label="Final hypervolume">{hv.length ? <>{fmtObj(hv[hv.length - 1])} <span className="badge neutral">{st.fidelity.hypervolume}</span></> : "—"}</Stat></div>
        <div className="card"><Stat label="Objectives">{st.objectives.join(", ")}</Stat></div>
      </div>
      <ParetoChart study={st.name} evaluations={st.evaluations} objectives={st.objectives} />
      <h2 style={{ margin: 0 }}>Points</h2>
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>Select a point to see its settings, objectives and run.</p>
      <div style={{ overflow: "auto" }}>
        <table className="t"><thead><tr><th>Point</th><th className="num">Round</th>{keys.map((k) => <th key={k}>{k}</th>)}
          {st.objectives.map((o) => <th key={o} className="num">{o}</th>)}<th>Gate</th><th>Front</th></tr></thead>
          <tbody>{st.evaluations.map((e) => (
            <tr key={e.key} className="clickable" data-testid="point-row" onClick={() => navigate({ to: "/studies/$study/points/$point", params: { study, point: e.key } })}>
              <td><Link to="/studies/$study/points/$point" params={{ study, point: e.key }} onClick={(ev) => ev.stopPropagation()}>{e.key}</Link></td>
              <td className="num">{e.round}</td>
              {keys.map((k) => <td key={k} className="mono">{String(e.settings[k])}</td>)}
              {st.objectives.map((o) => <td key={o} className="num">{fmtObj(e.objectives?.[o])}</td>)}
              <td><OutcomeBadge o={evalOutcome(e)} /></td><td>{e.on_front ? "★" : ""}</td>
            </tr>))}</tbody></table>
      </div>
    </div>
  );
}

export function PointPage({ study, point }: { study: string; point: string }) {
  const studies = useStudies();
  if (studies.error) return <ErrorBox error={studies.error} what="studies" />;
  if (!studies.data) return <PageSkeleton rows={4} />;
  const st = findStudy(studies.data, study);
  const e = st?.evaluations.find((x) => x.key === point);
  if (!st || !e) return <Empty title={`No point ${point} in ${study}`}><Link to="/studies/$study" params={{ study }}>Back to the study</Link></Empty>;
  const from = { study, point };
  return (
    <div style={{ display: "grid", gap: 16, maxWidth: 900 }}>
      <div className="between">
        <div><h1>Point {e.key}</h1><div className="row muted">{st.name}<span>·</span>round {e.round}<span>·</span><OutcomeBadge o={evalOutcome(e)} />{e.on_front && <span className="badge admitted">on the front</span>}</div></div>
        {e.run_id && <div className="row">
          <Link to="/runs/$runId" params={{ runId: e.run_id }} search={from} className="btn" data-testid="open-run">Open run</Link>
          <Link to="/runs/$runId/$tab" params={{ runId: e.run_id, tab: "layout2d" }} search={from} className="btn">Layout 2D</Link>
        </div>}
      </div>
      <div style={{ display: "grid", gap: 16, gridTemplateColumns: "1fr 1fr" }}>
        <section className="card"><h3 style={{ marginTop: 0 }}>Settings</h3>
          <dl className="kv">{Object.entries(e.settings).map(([k, v]) => <Fragment key={k}><dt>{k}</dt><dd className="mono">{String(v)}</dd></Fragment>)}</dl></section>
        <section className="card"><h3 style={{ marginTop: 0 }}>Objectives <span className="badge neutral">{st.fidelity.objectives}</span></h3>
          {e.objectives ? <dl className="kv">{st.objectives.map((o) => <Fragment key={o}><dt>{o}</dt><dd className="num" style={{ textAlign: "left" }}>{fmtObj(e.objectives?.[o])}</dd></Fragment>)}
            {e.setup_wns != null && <><dt>setup WNS</dt><dd>{fmtObj(e.setup_wns)} ns</dd></>}
            {e.flow_seconds != null && <><dt>flow time</dt><dd>{(e.flow_seconds / 60).toFixed(1)} min</dd></>}</dl>
            : <p className="muted">No objectives: the point was {evalOutcome(e).kind === "refused" ? `refused (${e.refusal})` : "not evaluated"}.</p>}
          <p className="faint" style={{ fontSize: 12, marginBottom: 0 }}>{st.source}</p></section>
      </div>
      {!e.run_id && <Empty title="No run for this point" />}
    </div>
  );
}

export function ResearchPage() {
  const notes = useResearch();
  if (notes.error) return <ErrorBox error={notes.error} what="research notes" />;
  if (!notes.data) return <PageSkeleton />;
  const results = notes.data.filter((n) => !n.external && /result|calibration|engines-vs-tools|audit/.test(n.name));
  const other = notes.data.filter((n) => !n.external && !results.includes(n));
  const ext = notes.data.filter((n) => n.external);
  const List = ({ items }: { items: typeof notes.data }) => items!.length === 0 ? <p className="muted">None yet.</p> :
    <table className="t"><tbody>{items!.map((n) => <tr key={n.name}><td style={{ width: 110 }} className="muted">{n.date ?? ""}</td>
      <td><Link to="/research/$" params={{ _splat: n.name }}>{n.title}</Link></td></tr>)}</tbody></table>;
  return (
    <div style={{ display: "grid", gap: 8, maxWidth: 960 }}>
      <h1>Research</h1>
      <div className="note">Known limitation: OpenROAD's IR-drop numbers come from a network in which PSM moves some vias to nearby nodes
        (6–13% on these grids). <Link to="/research/$" params={{ _splat: "2026-11-29-macro-dose-v2-calibration" }} hash="known-limitation-openroad-s-ir-numbers-snap-vias-added-2026-11-29">Read the note →</Link></div>
      <h2>Die Studio results</h2><List items={results} />
      <h2>Designs and pre-registrations</h2><List items={other} />
      <h2>From chip-tdl</h2>
      {ext.length === 0 ? <Empty title="chip-tdl's summary hasn't arrived yet">It will be copied here (read-only) once its path is shared.</Empty> : <List items={ext} />}
    </div>
  );
}
