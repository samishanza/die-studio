import { useEffect, useState } from "react";
import { api3, type TimingPath } from "../api";
import { MetricChip } from "../components/MetricChip";

const cell: React.CSSProperties = { padding: "4px 8px", borderBottom: "1px solid #21262d", textAlign: "left", fontVariantNumeric: "tabular-nums" };

export function Timing({ runId, onFly }: { runId: string | null; onFly: (p: TimingPath) => void }) {
  const [kind, setKind] = useState("max");
  const [paths, setPaths] = useState<TimingPath[]>([]);
  const [sel, setSel] = useState(0);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!runId) return;
    setError(""); setPaths([]); setSel(0);
    api3.paths(runId, kind).then(setPaths).catch((e) => setError(String(e)));
  }, [runId, kind]);
  if (!runId) return <p style={{ opacity: 0.7 }}>Pick a run on the Dashboard.</p>;
  const p = paths[sel];
  return (
    <div style={{ display: "grid", gap: 16 }}>
      <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
        <select value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="max">setup (max delay)</option><option value="min">hold (min delay)</option>
        </select>
        {error && <span style={{ color: "#f85149" }}>{error}</span>}
        <span style={{ opacity: 0.6, fontSize: 12 }}>OpenSTA report_checks, 10 worst paths; positions from the routed design</span>
      </div>
      <table style={{ borderCollapse: "collapse", fontSize: 13 }}>
        <thead><tr>{["#", "Startpoint", "Endpoint", "Arrival", "Required", "Slack", "Pins", ""].map((h) => <th key={h} style={{ ...cell, opacity: 0.7 }}>{h}</th>)}</tr></thead>
        <tbody>{paths.map((q, i) => (
          <tr key={i} onClick={() => setSel(i)} style={{ cursor: "pointer", background: i === sel ? "#1f6feb22" : undefined }}>
            <td style={cell}>{i + 1}</td><td style={cell}>{q.startpoint}</td><td style={cell}>{q.endpoint}</td>
            <td style={cell}>{q.arrival_ns.toFixed(3)} ns</td><td style={cell}>{q.required_ns.toFixed(3)} ns</td>
            <td style={cell}><MetricChip m={{ name: "slack", value: q.slack_ns, unit: "ns", fidelity: "signoff-tool", source: "OpenSTA report_checks (text report)" }} /></td>
            <td style={cell}>{q.pins.length}</td>
            <td style={cell}><button onClick={(e) => { e.stopPropagation(); onFly(q); }}>Fly through in 3D</button></td>
          </tr>))}</tbody>
      </table>
      {p && (
        <table style={{ borderCollapse: "collapse", fontSize: 12 }}>
          <thead><tr>{["Pin", "Cell", "Net", "Arrival (ns)", "Incr (ns)", "x, y (µm)"].map((h) => <th key={h} style={{ ...cell, opacity: 0.7 }}>{h}</th>)}</tr></thead>
          <tbody>{p.pins.map((q, i) => (
            <tr key={i}><td style={cell}>{q.pin}</td><td style={cell}>{q.cell.replace("sky130_fd_sc_hd__", "")}</td><td style={cell}>{q.net ?? ""}</td>
              <td style={cell}>{q.arrival_ns.toFixed(3)}</td><td style={cell}>{i ? (q.arrival_ns - p.pins[i - 1].arrival_ns).toFixed(3) : ""}</td>
              <td style={cell}>{q.x.toFixed(2)}, {q.y.toFixed(2)}</td></tr>))}</tbody>
        </table>
      )}
    </div>
  );
}
