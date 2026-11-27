export type Fidelity = "signoff-tool" | "educational" | "estimate";
export interface Metric { name: string; value: number; unit: string; fidelity: Fidelity; source: string; stage?: string | null }
export interface RunSummary {
  run_id: string; design: string; pdk: string; executor: string; started_at: string; finished_at: string | null;
  status: string; github_run: string | null;
  stages: { name: string; status: string; wall_s: number | null }[];
  key_metrics: Metric[];
}
export interface StageRecord { name: string; command: string[]; status: string; exit_code: number | null; wall_s: number | null; log: string | null; metrics: Metric[]; note: string | null }
export interface Manifest {
  run_id: string; design: string; pdk: string; library: string; design_hash: string; executor: string; image: string | null;
  tool_versions: Record<string, string>; started_at: string; finished_at: string | null; stages: StageRecord[];
  refusal: { code: string; reason: string } | null; parameters: Record<string, unknown>;
}
export interface Job { id: number; argv: string[]; created_at: string; status: string; exit_code: number | null; line_count: number }
export interface DesignInfo { path: string; name: string; top: string; clock_period_ns: number }
export interface LayerInfo { key: string; name: string; color: string; on: boolean; offset: number; count: number }
export interface LayoutMeta {
  design: string; die: [number, number, number, number]; rect_count: number; layers: LayerInfo[];
  instances: [string, string, number, number, number, number][];
  nets: Record<string, { use: string; pins: [string, string][]; segments: [string, number, number, number, number][] }>;
  source: Record<string, string>;
}

async function json<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init);
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json() as Promise<T>;
}

export const api = {
  runs: () => json<RunSummary[]>("/api/runs"),
  run: (id: string) => json<Manifest>(`/api/runs/${encodeURIComponent(id)}`),
  designs: () => json<DesignInfo[]>("/api/designs"),
  stages: () => json<string[]>("/api/stages"),
  jobs: () => json<Job[]>("/api/jobs"),
  startJob: (body: { design: string; until: string; where: string }) =>
    json<Job>("/api/jobs", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) }),
  log: async (id: string, stage: string) => (await fetch(`/api/runs/${encodeURIComponent(id)}/logs/${stage}`)).text(),
  layout: (id: string) => json<LayoutMeta>(`/api/runs/${encodeURIComponent(id)}/layout`),
  layoutBin: async (id: string) => new Float32Array(await (await fetch(`/api/runs/${encodeURIComponent(id)}/layout.bin`)).arrayBuffer()),
};

export function followJob(id: number, onLine: (l: string) => void, onDone: (status: string) => void): () => void {
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/jobs/${id}`);
  ws.onmessage = (e) => {
    const m = JSON.parse(e.data);
    if (m.line !== undefined) onLine(m.line);
    if (m.done) onDone(m.status);
  };
  return () => ws.close();
}

export interface HeatmapData { unit: string; fidelity: Fidelity; bins: [number, number, number, number, number][]; source: string }
export interface PathPin { pin: string; instance: string; cell: string; net: string | null; x: number; y: number; arrival_ns: number }
export interface TimingPath { startpoint: string; endpoint: string; type: string; slack_ns: number; arrival_ns: number; required_ns: number; pins: PathPin[] }
export interface VcdSignal { id: string; name: string; scope: string; width: number; changes: [number, string][] }
export interface Waves { file: string; timescale_ps: number; end: number; signals: VcdSignal[] }
export interface Floorplan { die: number[]; core: number[] | null; core_note: string; rows: { name: string; x: number; y: number; orient: string; count: number; step: number }[]; pins: { name: string; net: string; direction: string; layer: string | null; x: number | null; y: number | null }[] }

const enc = encodeURIComponent;
export const api3 = {
  heatmaps: (id: string) => json<Record<string, HeatmapData>>(`/api/runs/${enc(id)}/heatmaps`),
  paths: (id: string, kind = "max") => json<TimingPath[]>(`/api/runs/${enc(id)}/paths?kind=${kind}`),
  instanceMetrics: (id: string) => json<{ slack: Record<string, [number | null, number | null]>; power_w: Record<string, number>; source: string }>(`/api/runs/${enc(id)}/instance_metrics`),
  power: (id: string) => json<{ groups_w: Record<string, Record<string, number>>; source: string; fidelity: Fidelity }>(`/api/runs/${enc(id)}/power`),
  waves: (id: string) => json<Waves>(`/api/runs/${enc(id)}/waves`),
  floorplan: (id: string) => json<Floorplan>(`/api/runs/${enc(id)}/floorplan`),
  sources: (design: string) => json<{ path: string; text: string }[]>(`/api/designs/${enc(design)}/sources`),
  saveSource: (design: string, path: string, text: string) =>
    json<{ saved: string }>(`/api/designs/${enc(design)}/sources/${path}`, { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify({ text }) }),
};

export interface CompareRow {
  design: string; run_id: string; rows: number; cols: number; pes: number; dataflow: string; flow_wall_s: number; admitted: boolean; status: string;
  metrics: Record<string, Metric>; derived: Record<string, Metric>;
}
export interface Roofline {
  design: string; rows: number; cols: number; clock_hz: number; peak_ops: number; edge_bw_bytes: number; ridge_intensity: number;
  fidelity: Fidelity; assumptions: string;
  points: { workload: string; gemms: number; macs: number; cycles: number; bytes: number; intensity: number; achieved_ops: number; utilization: number }[];
}
export interface Dataflow { rows: number; cols: number; fields: string[]; cycles: { t_ns: number; load: number | null; en: number | null; pe: (number | null)[][][] }[]; truncated: boolean; source: string }
export const api4 = {
  compare: () => json<CompareRow[]>("/api/accel/compare"),
  roofline: (design: string) => json<Roofline>(`/api/accel/roofline?design=${encodeURIComponent(design)}`),
  dataflow: (id: string) => json<Dataflow>(`/api/runs/${encodeURIComponent(id)}/dataflow`),
};
