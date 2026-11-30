import { Link } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { api, followJob, type Job } from "../api";
import { Empty, ErrorBox, PageSkeleton } from "../components/ui";
import { forget, useDesigns, useResource } from "../data";
import { SNAPSHOT } from "../snapshot";

/** Start a flow run: `die run` as a job on this machine's API, streamed here line by line. A GitHub-runner run
 *  uses GitHub Actions minutes; a dry run only prints what would run. */
export function NewRunPage({ design: initial }: { design?: string }) {
  const designs = useDesigns();
  const stages = useResource<string[]>("stages", api.stages);
  const [design, setDesign] = useState(initial ? `designs/${initial}` : "");
  const [until, setUntil] = useState("lvs");
  const [job, setJob] = useState<Job | null>(null);
  const [status, setStatus] = useState("");
  const [lines, setLines] = useState<string[]>([]);
  const [error, setError] = useState("");
  const logRef = useRef<HTMLPreElement>(null);
  const stop = useRef<(() => void) | null>(null);
  useEffect(() => () => stop.current?.(), []);
  useEffect(() => { logRef.current?.scrollTo(0, logRef.current.scrollHeight); }, [lines]);
  useEffect(() => { if (!design && designs.data?.length) setDesign(designs.data.find((d) => d.name === "mac8")?.path ?? designs.data[0].path); }, [designs.data, design]);

  if (SNAPSHOT) return <Empty title="Runs can't be started from the preview">This is a read-only snapshot. Start runs from the app on the Mac.</Empty>;
  if (designs.error) return <ErrorBox error={designs.error} what="designs" />;
  if (!designs.data) return <PageSkeleton rows={4} />;
  const running = status === "running" || status === "queued";
  const start = async (where: "github" | "dry-run") => {
    setError(""); setLines([]); setStatus("running");
    try {
      const j = await api.startJob({ design, until, where });
      setJob(j);
      stop.current = followJob(j.id, (l) => setLines((xs) => [...xs, l]), (s) => { setStatus(s); forget("runs"); });
    } catch (e) { setError(String(e)); setStatus(""); }
  };
  const runId = lines.map((l) => /runs\/(\d{8}T\d{6}Z-[\w-]+-sky130)/.exec(l)?.[1]).find(Boolean);
  return (
    <div style={{ display: "grid", gap: 16, maxWidth: 980 }}>
      <div><h1>New run</h1><p className="muted" style={{ margin: 0 }}>Runs the flow (<code>die run</code>) up to the chosen stage. The gate decides admission; nothing here edits a finished run.</p></div>
      {designs.data.length === 0 ? <Empty title="No designs with a design.json" /> : (
        <div className="card row" style={{ gap: 14 }}>
          <label className="row">Design
            <select value={design} onChange={(e) => setDesign(e.target.value)} aria-label="Design">
              {designs.data.map((d) => <option key={d.path} value={d.path}>{d.name} ({d.clock_period_ns} ns)</option>)}
            </select></label>
          <label className="row">until
            <select value={until} onChange={(e) => setUntil(e.target.value)} aria-label="Last stage">
              {(stages.data ?? ["lvs"]).map((s) => <option key={s}>{s}</option>)}
            </select></label>
          <span style={{ flex: 1 }} />
          <button className="btn" disabled={running} onClick={() => start("dry-run")}>Dry run</button>
          <button className="btn" disabled={running} style={{ background: "var(--accent)", borderColor: "var(--accent)", color: "white" }}
            title="Uses GitHub Actions minutes" onClick={() => start("github")}>Run on GitHub runner</button>
        </div>)}
      {error && <ErrorBox error={error} what="the job" />}
      {job && (
        <section>
          <div className="row" style={{ marginBottom: 8 }}>
            <b>Job {job.id}</b>
            <span className={`badge ${status === "ok" ? "admitted" : status === "failed" ? "refused" : "running"}`}>{status}</span>
            {runId && <Link to="/runs/$runId" params={{ runId }}>Open {runId}</Link>}
          </div>
          <pre ref={logRef} data-testid="job-log" style={{ background: "var(--bg-sunk)", border: "1px solid var(--line)", borderRadius: 6, padding: 12, maxHeight: 420, overflow: "auto", margin: 0, whiteSpace: "pre-wrap" }}>
            {lines.join("\n") || "Waiting for output…"}
          </pre>
        </section>)}
    </div>
  );
}
