"""Read-only snapshot of the local Die Studio API for a static preview build.

Fetches GET endpoints from a running API (default http://127.0.0.1:8000) and writes each response gzipped under
<out>/snapshot/f/<n>.gz, with <out>/snapshot/index.json mapping the request URL (path + query, exactly as the front end
asks for it) to its file, status and content type. The front end, built with VITE_SNAPSHOT=1, answers /api/* from it.

Every run gets its summary-level data (manifest, timing paths, power, floorplan, heatmaps, logs). Full layouts
(layout + layout.bin) are included only for the runs chosen by --layouts, because one layout is about 23 MB raw.
Nothing here computes a number: every byte is an API response.
"""

from __future__ import annotations

import argparse
import gzip
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

GLOBAL = [
    "/api/runs", "/api/designs", "/api/stages", "/api/explore/studies", "/api/explore/ml", "/api/research",
    "/api/accel/compare", "/api/cim/estimates", "/api/engines/runs", "/api/pdk/sky130hd/stack", "/api/jobs",
]
PER_RUN = ["", "/heatmaps", "/paths?kind=max", "/paths?kind=min", "/instance_metrics", "/power", "/waves",
           "/floorplan", "/dataflow", "/fold3d"]
LAYOUT = ["/layout", "/layout.bin"]


class Crawl:
    def __init__(self, base: str, out: Path):
        self.base, self.dir = base.rstrip("/"), out / "snapshot"
        (self.dir / "f").mkdir(parents=True, exist_ok=True)
        self.index: dict[str, dict] = {}
        self.raw = self.packed = 0
        self.lock = threading.Lock()

    def get(self, url: str) -> bytes | None:
        """Fetch and store `url` once; a repeat call returns the stored body. None for a non-200 response or while
        another thread is still fetching the same URL."""
        with self.lock:
            e = self.index.get(url)
            if e is None:
                name = f"f/{len(self.index)}.gz"
                self.index[url] = {"file": name}
        if e is not None:
            if e.get("status") != 200:
                return None
            return gzip.decompress((self.dir / e["file"]).read_bytes())
        try:
            with urllib.request.urlopen(self.base + url, timeout=300) as r:
                status, ctype, body = r.status, r.headers.get("content-type", ""), r.read()
        except urllib.error.HTTPError as err:
            status, ctype, body = err.code, err.headers.get("content-type", ""), err.read()
        packed = gzip.compress(body, compresslevel=9, mtime=0)
        (self.dir / name).write_bytes(packed)
        with self.lock:
            self.index[url] = {"file": name, "status": status, "type": ctype}
            self.raw += len(body)
            self.packed += len(packed)
        return body if status == 200 else None

    def json(self, url: str):
        b = self.get(url)
        return json.loads(b) if b else None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--layouts", default="per-design",
                    help="'per-design' (latest admitted run of each design, else latest run) or comma-separated run ids")
    a = ap.parse_args()
    c = Crawl(a.api, a.out)
    enc = urllib.parse.quote
    runs = c.json("/api/runs") or []
    designs = c.json("/api/designs") or []
    for u in GLOBAL:
        c.get(u)
    for d in designs:
        c.get(f"/api/accel/roofline?design={enc(d['name'], safe='')}")
        c.get(f"/api/designs/{enc(d['name'], safe='')}/sources")
    for n in c.json("/api/research") or []:
        c.get("/api/research/" + "/".join(enc(p, safe="") for p in n["name"].split("/")))
    for space in sorted({s.get("space") for s in c.json("/api/explore/studies") or [] if s.get("space")}):
        c.get(f"/api/explore/summary?space={space}")

    if a.layouts == "per-design":
        best: dict[str, dict] = {}
        for r in sorted(runs, key=lambda r: r["started_at"]):
            cur = best.get(r["design"])
            if cur is None or r["outcome"]["kind"] == "admitted" or cur["outcome"]["kind"] != "admitted":
                best[r["design"]] = r
        with_layout = {r["run_id"] for r in best.values()}
    else:
        with_layout = set(a.layouts.split(","))

    t0 = time.time()
    done = [0]

    def one(r: dict) -> None:
        rid = enc(r["run_id"], safe="")
        man = c.json(f"/api/runs/{rid}")
        for p in PER_RUN[1:]:
            c.get(f"/api/runs/{rid}{p}")
        for st in (man or {}).get("stages", []):
            if st.get("log"):
                c.get(f"/api/runs/{rid}/logs/{enc(st['name'], safe='')}")
        if r["run_id"] in with_layout:
            for p in LAYOUT:
                c.get(f"/api/runs/{rid}{p}")
        with c.lock:
            done[0] += 1
            if done[0] % 50 == 0:
                print(f"{done[0]}/{len(runs)} runs, {c.packed / 1e6:.1f} MB packed, {time.time() - t0:.0f} s", flush=True)

    with ThreadPoolExecutor(a.workers) as pool:
        list(pool.map(one, runs))

    meta = {"taken_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "runs": len(runs),
            "layouts": sorted(with_layout), "raw_bytes": c.raw, "packed_bytes": c.packed}
    (c.dir / "index.json").write_text(json.dumps({"meta": meta, "urls": c.index}))
    print(json.dumps(meta | {"layouts": len(with_layout), "urls": len(c.index)}))


if __name__ == "__main__":
    main()
