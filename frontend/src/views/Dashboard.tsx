import { useCallback, useEffect, useRef, useState } from "react";
import { api, followJob, type DesignInfo, type Job, type Manifest, type RunSummary } from "../api";
import { MetricChip } from "../components/MetricChip";

const cell: React.CSSProperties = { padding: "6px 10px", borderBottom: "1px solid #21262d", textAlign: "left", verticalAlign: "top" };
const btn: React.CSSProperties = { background: "#238636", color: "white", border: 0, borderRadius: 4, padding: "6px 12px", cursor: "pointer" };

function statusColor(s: string) {
  return s === "admitted" ? "#3fb950" : s.startsWith("refused") ? "#f85149" : s === "running" ? "#d29922" : "#8b949e";
}

export function Dashboard({ onOpenLayout, onSelect }: { onOpenLayout: (runId: string, view: "layout2d" | "layout3d") => void; onSelect: (runId: string) => void }) {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [designs, setDesigns] = useState<DesignInfo[]>([]);
  const [stages, setStages] = useState<string[]>([]);
  const [design, setDesign] = useState("designs/mac8");
  const [until, setUntil] = useState("lvs");
  const [job, setJob] = useState<Job | null>(null);
  const [lines, setLines] = useState<string[]>([]);
  const [jobStatus, setJobStatus] = useState<string>("");
  const [selected, setSelected] = useState<Manifest | null>(null);
  const [error, setError] = useState("");
  const logRef = useRef<HTMLPreElement>(null);

  const refresh = useCallback(() => api.runs().then(setRuns).catch((e) => setError(String(e))), []);
  useEffect(() => {
    refresh();
    api.designs().then(setDesigns).catch(() => {});
    api.stages().then(setStages).catch(() => {});
  }, [refresh]);
  useEffect(() => { logRef.current?.scrollTo(0, logRef.current.scrollHeight); }, [lines]);

  const start = async (where: string) => {
    setError(""); setLines([]); setJobStatus("running");
    try {
      const j = await api.startJob({ design, until, where });
      setJob(j);
      followJob(j.id, (l) => setLines((xs) => [...xs, l]), (s) => { setJobStatus(s); refresh(); });
    } catch (e) { setError(String(e)); setJobStatus(""); }
  };

  const metric = (r: RunSummary, name: string) => r.key_metrics.find((m) => m.name === name);

  return (
    <div style={{ display: "grid", gap: 20 }}>
      <section style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        <select value={design} onChange={(e) => setDesign(e.target.value)}>
          {designs.map((d) => <option key={d.path} value={d.path}>{d.name} ({d.clock_period_ns} ns)</option>)}
        </select>
        <label>until <select value={until} onChange={(e) => setUntil(e.target.value)}>
          {stages.map((s) => <option key={s}>{s}</option>)}
        </select></label>
        <button style={btn} disabled={jobStatus === "running"} onClick={() => start("github")}>Run on GitHub runner</button>
        <button style={{ ...btn, background: "#30363d" }} disabled={jobStatus === "running"} onClick={() => start("dry-run")}>Dry run</button>
        {job && <span style={{ color: statusColor(jobStatus === "ok" ? "admitted" : jobStatus) }}>job {job.id}: {jobStatus}</span>}
        {error && <span style={{ color: "#f85149" }}>{error}</span>}
      </section>

      {lines.length > 0 && (
        <pre ref={logRef} style={{ background: "#010409", border: "1px solid #21262d", borderRadius: 6, padding: 12, maxHeight: 260, overflow: "auto", margin: 0, fontSize: 12 }}>
          {lines.join("\n")}
        </pre>
      )}

      <table style={{ borderCollapse: "collapse", width: "100%", fontSize: 13 }}>
        <thead><tr>{["Run", "Status", "Setup WNS", "Hold WNS", "Cell area", "Power", "DRC", "LVS", ""].map((h) => <th key={h} style={{ ...cell, opacity: 0.7 }}>{h}</th>)}</tr></thead>
        <tbody>
          {runs.map((r) => (
            <tr key={r.run_id} style={{ cursor: "pointer" }} onClick={() => { onSelect(r.run_id); api.run(r.run_id).then(setSelected); }}>
              <td style={cell}><div>{r.run_id}</div><div style={{ opacity: 0.5, fontSize: 11 }}>{r.executor}{r.github_run ? ` · GitHub run ${r.github_run}` : ""}</div></td>
              <td style={{ ...cell, color: statusColor(r.status) }}>{r.status}</td>
              <td style={cell}><MetricChip m={metric(r, "timing.setup.ws")} /></td>
              <td style={cell}><MetricChip m={metric(r, "timing.hold.ws")} /></td>
              <td style={cell}><MetricChip m={metric(r, "design.instance.area")} /></td>
              <td style={cell}><MetricChip m={metric(r, "power.total")} /></td>
              <td style={cell}><MetricChip m={metric(r, "drc_violations")} /></td>
              <td style={cell}><MetricChip m={metric(r, "lvs_match")} /></td>
              <td style={cell}>{r.stages.some((s) => s.name === "finish" && s.status === "ok") &&
                <span style={{ display: "flex", gap: 4 }}>
                  <button style={{ ...btn, background: "#1f6feb" }} onClick={(e) => { e.stopPropagation(); onOpenLayout(r.run_id, "layout2d"); }}>2D</button>
                  <button style={{ ...btn, background: "#1f6feb" }} onClick={(e) => { e.stopPropagation(); onOpenLayout(r.run_id, "layout3d"); }}>3D</button>
                </span>}</td>
            </tr>
          ))}
          {runs.length === 0 && <tr><td style={cell} colSpan={9}>No runs yet.</td></tr>}
        </tbody>
      </table>

      {selected && <RunDetail m={selected} />}
    </div>
  );
}

function RunDetail({ m }: { m: Manifest }) {
  const [log, setLog] = useState<{ stage: string; text: string } | null>(null);
  return (
    <section>
      <h3 style={{ margin: "0 0 8px" }}>{m.run_id}</h3>
      <div style={{ fontSize: 12, opacity: 0.7, marginBottom: 8 }}>
        design hash {m.design_hash.slice(0, 12)} · {Object.entries(m.tool_versions).map(([k, v]) => `${k} ${v}`).join(" · ")} · image {m.image?.split("@")[1]?.slice(0, 19)}
      </div>
      <div style={{ marginBottom: 8 }}>Gate: {m.refusal ? <b style={{ color: "#f85149" }}>refused, {m.refusal.code}: {m.refusal.reason}</b>
        : m.finished_at ? <b style={{ color: "#3fb950" }}>admitted</b> : "running"}</div>
      <table style={{ borderCollapse: "collapse", fontSize: 13 }}>
        <tbody>{m.stages.map((s) => (
          <tr key={s.name}>
            <td style={cell}>{s.name}</td><td style={cell}>{s.status}</td><td style={cell}>{s.wall_s?.toFixed(1)} s</td>
            <td style={cell}>{s.metrics.length} metrics</td>
            <td style={cell}>{s.log && <a href="#" onClick={(e) => { e.preventDefault(); api.log(m.run_id, s.name).then((t) => setLog({ stage: s.name, text: t })); }}>log</a>}</td>
          </tr>))}</tbody>
      </table>
      {log && <pre style={{ background: "#010409", padding: 12, maxHeight: 300, overflow: "auto", fontSize: 11 }}>{`# ${log.stage} (tool output, shown as text)\n`}{log.text}</pre>}
    </section>
  );
}
