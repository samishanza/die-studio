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
