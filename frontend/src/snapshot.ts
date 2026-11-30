/** Static-preview mode (built with VITE_SNAPSHOT=1): /api/* GETs are answered from a gzipped snapshot of the local
 *  API (scripts/snapshot_preview.py), so the app can be browsed with no backend. Writes are refused: it's read-only. */
export const SNAPSHOT = import.meta.env.VITE_SNAPSHOT === "1";

export interface SnapshotMeta { taken_at: string; runs: number; layouts: string[] }
type Entry = { file: string; status: number; type: string };
let index: Promise<{ meta: SnapshotMeta; urls: Record<string, Entry> }> | null = null;
const loadIndex = () => (index ??= fetch("/snapshot/index.json").then((r) => r.json() as Promise<{ meta: SnapshotMeta; urls: Record<string, Entry> }>));

export const snapshotMeta = async (): Promise<SnapshotMeta> => (await loadIndex()).meta;

export function installSnapshotFetch() {
  const real = window.fetch.bind(window);
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : input.url, location.href);
    if (url.origin !== location.origin || !url.pathname.startsWith("/api/")) return real(input, init);
    const method = (init?.method ?? (input instanceof Request ? input.method : "GET")).toUpperCase();
    if (method !== "GET") return new Response("This is a read-only snapshot: nothing can be run or saved here.", { status: 405 });
    const e = (await loadIndex()).urls[url.pathname + url.search];
    if (!e) return new Response("Not included in this snapshot.", { status: 404 });
    const gz = await real(`/snapshot/${e.file}`);
    if (!gz.ok || !gz.body) return new Response("Snapshot file missing.", { status: 404 });
    const body = gz.body.pipeThrough(new DecompressionStream("gzip"));
    return new Response(body, { status: e.status, headers: { "content-type": e.type } });
  };
}
