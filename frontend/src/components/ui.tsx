import type { ReactNode } from "react";
import type { Outcome } from "../data";

export function Skeleton({ h = 14, w = "100%", style }: { h?: number; w?: number | string; style?: React.CSSProperties }) {
  return <div className="skeleton" style={{ height: h, width: w, ...style }} aria-hidden />;
}

export function PageSkeleton({ rows = 8 }: { rows?: number }) {
  return (
    <div aria-busy="true" aria-label="Loading" data-testid="skeleton" style={{ display: "grid", gap: 10 }}>
      <Skeleton h={22} w={280} />
      <Skeleton h={14} w={420} />
      <div style={{ height: 8 }} />
      {Array.from({ length: rows }, (_, i) => <Skeleton key={i} h={28} />)}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="empty"><b>{title}</b>{children}</div>;
}

export function ErrorBox({ error, what }: { error: string; what: string }) {
  return (
    <div className="error" role="alert">
      <b>Couldn't load {what}.</b>
      <div className="mono muted" style={{ marginTop: 4 }}>{error}</div>
    </div>
  );
}

const OUTCOME_LABEL: Record<string, string> = {
  admitted: "admitted", refused: "refused", label_only: "label only", running: "running",
};

/** The gate's verdict. label_only covers deliberate partial runs and lvs_unsigned (hard macro the deck can't compare). */
export function OutcomeBadge({ o }: { o?: Outcome }) {
  if (!o) return <span className="badge neutral">unknown</span>;
  const code = o.code ? ` · ${o.code}` : "";
  return <span className={`badge ${o.kind}`} title={OUTCOME_HELP[o.code ?? o.kind] ?? ""}>{OUTCOME_LABEL[o.kind] ?? o.kind}{code}</span>;
}

const OUTCOME_HELP: Record<string, string> = {
  admitted: "The gate admitted this run: DRC, LVS, timing and routing all passed.",
  lvs_unsigned: "Every check passed except LVS of a hard macro the KLayout deck cannot compare. Label data only; never admitted.",
  partial: "A deliberate partial run: every stage that ran succeeded; DRC/LVS were not checked. Label data only.",
  timing_violated: "Refused: setup or hold slack is negative.",
  stage_failed: "Refused: a flow tool exited with an error.",
};

export function Stat({ label, children }: { label: string; children: ReactNode }) {
  return <div className="stat"><span className="label">{label}</span><span>{children}</span></div>;
}
