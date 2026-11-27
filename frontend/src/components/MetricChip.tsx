import type { Fidelity, Metric } from "../api";

const TAG: Record<Fidelity, { bg: string; fg: string }> = {
  "signoff-tool": { bg: "#1f6feb33", fg: "#79c0ff" },
  educational: { bg: "#d2992233", fg: "#e3b341" },
  estimate: { bg: "#8b949e33", fg: "#c9d1d9" },
};

export function fmt(v: number, unit: string): string {
  if (unit === "W") return v === 0 ? "0 W" : v < 1e-6 ? `${(v * 1e9).toFixed(2)} nW` : v < 1e-3 ? `${(v * 1e6).toFixed(1)} µW` : `${(v * 1e3).toFixed(2)} mW`;
  if (unit === "1" && v <= 1 && v > 0 && !Number.isInteger(v)) return `${(v * 100).toFixed(1)}%`;
  if (unit === "bool") return v === 1 ? "match" : "MISMATCH";
  const s = Math.abs(v) >= 1000 ? v.toFixed(0) : Number(v.toPrecision(4)).toString();
  return unit === "1" ? s : `${s} ${unit === "um^2" ? "µm²" : unit === "um" ? "µm" : unit}`;
}

/** Every number is shown with its fidelity tag and its source on hover. */
export function MetricChip({ m, label }: { m?: Metric; label?: string }) {
  if (!m) return <span style={{ opacity: 0.4 }}>—</span>;
  const t = TAG[m.fidelity];
  return (
    <span title={`${m.name} · ${m.source}`} style={{ whiteSpace: "nowrap" }}>
      {label && <span style={{ opacity: 0.6 }}>{label} </span>}
      <span style={{ fontVariantNumeric: "tabular-nums" }}>{fmt(m.value, m.unit)}</span>
      <span style={{ marginLeft: 6, padding: "1px 5px", borderRadius: 3, fontSize: 10, background: t.bg, color: t.fg }}>{m.fidelity}</span>
    </span>
  );
}
