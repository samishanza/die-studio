import { useEffect, useState } from "react";
import { api3 } from "../api";
import { fmt, MetricChip } from "../components/MetricChip";

const cell: React.CSSProperties = { padding: "4px 10px", borderBottom: "1px solid #21262d", textAlign: "right", fontVariantNumeric: "tabular-nums" };

export function Power({ runId }: { runId: string | null }) {
  const [groups, setGroups] = useState<Record<string, Record<string, number>> | null>(null);
  const [top, setTop] = useState<[string, number][]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!runId) return;
    setError(""); setGroups(null); setTop([]);
    api3.power(runId).then((p) => setGroups(p.groups_w)).catch((e) => setError(String(e)));
    api3.instanceMetrics(runId).then((m) => setTop(Object.entries(m.power_w).sort((a, b) => b[1] - a[1]).slice(0, 15))).catch(() => {});
  }, [runId]);
  if (!runId) return <p style={{ opacity: 0.7 }}>Pick a run on the Dashboard.</p>;
  if (error) return <p style={{ color: "#f85149" }}>{error}</p>;
  if (!groups) return <p>loading…</p>;
  const total = groups.Total.total;
  const src = "OpenSTA report_power, default switching activity (not from simulation)";
  return (
    <div style={{ display: "grid", gap: 20, maxWidth: 900 }}>
      <div><MetricChip m={{ name: "power.total", value: total, unit: "W", fidelity: "signoff-tool", source: src }} label="Total" /></div>
      <table style={{ borderCollapse: "collapse", fontSize: 13 }}>
        <thead><tr>{["Group", "Internal", "Switching", "Leakage", "Total", "Share"].map((h) => <th key={h} style={{ ...cell, opacity: 0.7, textAlign: h === "Group" ? "left" : "right" }}>{h}</th>)}</tr></thead>
        <tbody>{Object.entries(groups).filter(([g, v]) => g !== "Total" && v.total > 0).map(([g, v]) => (
          <tr key={g}>
            <td style={{ ...cell, textAlign: "left" }}>{g}</td>
            {(["internal", "switching", "leakage", "total"] as const).map((k) => <td key={k} style={cell}>{fmt(v[k], "W")}</td>)}
            <td style={cell}><div style={{ display: "flex", alignItems: "center", gap: 6, justifyContent: "flex-end" }}>
              <div style={{ width: 120 * (v.total / total), height: 8, background: "#58a6ff", borderRadius: 2 }} />{((100 * v.total) / total).toFixed(1)}%</div></td>
          </tr>))}</tbody>
      </table>
      <div>
        <h4 style={{ margin: "0 0 6px" }}>Highest-power cells</h4>
        <table style={{ borderCollapse: "collapse", fontSize: 12 }}>
          <tbody>{top.map(([n, w]) => <tr key={n}><td style={{ ...cell, textAlign: "left" }}>{n}</td><td style={cell}>{fmt(w, "W")}</td><td style={cell}>{((100 * w) / total).toFixed(2)}%</td></tr>)}</tbody>
        </table>
      </div>
      <p style={{ opacity: 0.6, fontSize: 12 }}>{src}. The Layout 2D view shows the same numbers as a Power heatmap and as power per cell; the heatmap sums to this total (checked in tests).</p>
    </div>
  );
}
