import { useEffect, useState } from "react";
import { api, type DesignInfo, type Metric, type RunSummary as BaseRun } from "./api";

/** One fetch per key per page load; components share the promise and its result. */
const cache = new Map<string, Promise<unknown>>();
const done = new Map<string, unknown>();

export function load<T>(key: string, fetcher: () => Promise<T>): Promise<T> {
  if (!cache.has(key)) {
    const p = fetcher().then((v) => { done.set(key, v); return v; });
    p.catch(() => cache.delete(key)); // a failed fetch is retried next time
    cache.set(key, p);
  }
  return cache.get(key) as Promise<T>;
}

/** Drop a cached key so the next use refetches (e.g. the runs list after a new run). */
export function forget(key: string) { cache.delete(key); done.delete(key); }

export type Resource<T> = { data: T | undefined; error: string | null; loading: boolean };

export function useResource<T>(key: string | null, fetcher: () => Promise<T>): Resource<T> {
  const [state, setState] = useState<Resource<T>>(() =>
    key && done.has(key) ? { data: done.get(key) as T, error: null, loading: false } : { data: undefined, error: null, loading: key !== null });
  useEffect(() => {
    if (key === null) { setState({ data: undefined, error: null, loading: false }); return; }
    let live = true;
    if (done.has(key)) { setState({ data: done.get(key) as T, error: null, loading: false }); return; }
    setState({ data: undefined, error: null, loading: true });
    load(key, fetcher).then(
      (data) => live && setState({ data, error: null, loading: false }),
      (e) => live && setState({ data: undefined, error: String(e?.message ?? e), loading: false }));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return state;
}

export type Outcome = { kind: "admitted" | "refused" | "label_only" | "running"; code: string | null };
export type RunSummary = BaseRun & { outcome: Outcome };

export interface Evaluation {
  key: string; round: number; settings: Record<string, number | string>; run_id: string | null; admitted: boolean;
  refusal: string | null; objectives: Record<string, number | null> | null; setup_wns: number | null;
  flow_seconds: number | null; outcome?: { kind: string; code: string | null; detail: string }; on_front: boolean;
}
export interface Study {
  name: string; strategy: string; design: string; space: string; budget: number; batch: number; seed: number;
  evaluations: Evaluation[]; hv_curve: (number | null)[]; objectives: string[];
  fidelity: Record<string, string>; source: string;
}
export interface ResearchNote { name: string; title: string; external: boolean; date: string | null }

async function json<T>(url: string): Promise<T> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${r.status} ${(await r.text()).slice(0, 200)}`);
  return r.json() as Promise<T>;
}

export const useRuns = () => useResource("runs", () => api.runs() as Promise<RunSummary[]>);
export const useDesigns = () => useResource<DesignInfo[]>("designs", api.designs);
export const useStudies = () => useResource<Study[]>("studies", () => json<Study[]>("/api/explore/studies"));
export const useRun = (id: string) => useResource(`run:${id}`, () => api.run(id));
export const useResearch = () => useResource<ResearchNote[]>("research", () => json<ResearchNote[]>("/api/research"));
export const useResearchDoc = (name: string) =>
  useResource<string>(`research:${name}`, async () => {
    const r = await fetch(`/api/research/${name.split("/").map(encodeURIComponent).join("/")}`);
    if (!r.ok) throw new Error(`${r.status} ${(await r.text()).slice(0, 200)}`);
    return r.text();
  });

export const metricOf = (r: { key_metrics: Metric[] }, name: string) => r.key_metrics.find((m) => m.name === name);

/** Designs named in runs, studies and design.json files: the union, so a design with only runs still has a page. */
export function designNames(designs?: DesignInfo[], runs?: RunSummary[]): string[] {
  const s = new Set<string>();
  designs?.forEach((d) => s.add(d.name));
  runs?.forEach((r) => s.add(r.design));
  return [...s].sort();
}
