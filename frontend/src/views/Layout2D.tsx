import { useEffect, useMemo, useRef, useState } from "react";
import { api, api3, type HeatmapData, type LayoutMeta } from "../api";
import { MetricChip } from "../components/MetricChip";
import { distToSegment, hexToRgba, LayoutRenderer, outlines, ramp, segmentRects, type View } from "./layoutGl";

type Pick =
  | { kind: "instance"; name: string; macro: string; x: number; y: number; w: number; h: number }
  | { kind: "net"; name: string };

const isFillOrTap = (macro: string) => /__(fill|decap|tapvpwrvgnd|tap)_/.test(macro);

export type LayoutLink = { cx?: number; cy?: number; s?: number; overlay?: string };

/** `link` restores a shared view (centre in um, um per pixel, overlay); `onLink` reports changes (debounced). */
export function Layout2D({ runId, link, onLink }: { runId: string | null; link?: LayoutLink; onLink?: (l: LayoutLink) => void }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const rendererRef = useRef<LayoutRenderer | null>(null);
  const cellsRef = useRef<{ buf: WebGLBuffer; count: number } | null>(null);
  const [meta, setMeta] = useState<LayoutMeta | null>(null);
  const [on, setOn] = useState<Record<string, boolean>>({});
  const [showCells, setShowCells] = useState(true);
  const [view, setView] = useState<View>({ cx: 50, cy: 50, umPerPx: 0.15 });
  const [pick, setPick] = useState<Pick | null>(null);
  const [error, setError] = useState("");
  const [heatmaps, setHeatmaps] = useState<Record<string, HeatmapData>>({});
  const [cellMetrics, setCellMetrics] = useState<{ slack: Record<string, [number | null, number | null]>; power_w: Record<string, number> } | null>(null);
  const [overlay, setOverlay] = useState("none");
  const [legend, setLegend] = useState<{ min: number; max: number; unit: string; fidelity: string; source: string; reverse?: boolean } | null>(null);

  // Load geometry for the run.
  useEffect(() => {
    if (!runId) return;
    setError(""); setMeta(null); setPick(null);
    Promise.all([api.layout(runId), api.layoutBin(runId)]).then(([m, rects]) => {
      const r = new LayoutRenderer(canvasRef.current!);
      r.setRects(rects);
      rendererRef.current = r;
      setOn(Object.fromEntries(m.layers.map((l) => [l.key, l.on])));
      setMeta(m);
      const c = canvasRef.current!, [x0, y0, x1, y1] = m.die;
      const fit = { cx: (x0 + x1) / 2, cy: (y0 + y1) / 2, umPerPx: Math.max((x1 - x0) / c.width, (y1 - y0) / c.height) * 1.08 };
      const ok = link && link.cx !== undefined && link.cy !== undefined && link.s !== undefined && link.s > 0;
      setView(ok ? { cx: link!.cx!, cy: link!.cy!, umPerPx: link!.s! } : fit);
      if (link?.overlay) setOverlay(link.overlay);
    }).catch((e) => setError(String(e)));
    setHeatmaps({}); setCellMetrics(null); setOverlay(link?.overlay ?? "none");
    api3.heatmaps(runId).then(setHeatmaps).catch(() => {});  // runs before Phase 3 have none
    api3.instanceMetrics(runId).then(setCellMetrics).catch(() => {});
  }, [runId]);

  // Report the camera and overlay so the page can keep them in the URL (replace, not push: pans are not history).
  useEffect(() => {
    if (!onLink || !meta) return;
    const t = setTimeout(() => onLink({ cx: +view.cx.toFixed(2), cy: +view.cy.toFixed(2), s: +view.umPerPx.toPrecision(4), overlay: overlay === "none" ? undefined : overlay }), 400);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view.cx, view.cy, view.umPerPx, overlay, meta]);

  // Heatmap / per-cell overlay.
  useEffect(() => {
    const r = rendererRef.current;
    if (!r || !meta) return;
    let boxes: [number, number, number, number, number][] = [];
    let reverse = false;
    if (heatmaps[overlay]) {
      const h = heatmaps[overlay];
      boxes = h.bins;
      setLegend({ min: 0, max: Math.max(...h.bins.map((b) => b[4])), unit: h.unit, fidelity: h.fidelity, source: h.source });
    } else if (cellMetrics && (overlay === "cell_slack" || overlay === "cell_power")) {
      for (const [name, , x, y, w, h] of meta.instances) {
        const v = overlay === "cell_slack" ? cellMetrics.slack[name]?.[0] : (cellMetrics.power_w[name] ?? null) !== null ? cellMetrics.power_w[name] * 1e6 : null;
        if (v !== null && v !== undefined) boxes.push([x, y, x + w, y + h, v]);
      }
      const vals = boxes.map((b) => b[4]);
      reverse = overlay === "cell_slack";  // low slack is the hot end
      setLegend(vals.length ? { min: Math.min(...vals), max: Math.max(...vals), unit: overlay === "cell_slack" ? "ns setup slack" : "uW",
        fidelity: "signoff-tool", source: overlay === "cell_slack" ? "OpenSTA worst setup slack over each cell's pins" : "OpenSTA report_power -instances, default activity", reverse } : null);
    } else {
      setLegend(null);
    }
    const lo = boxes.length ? Math.min(...boxes.map((b) => b[4])) : 0, hi = boxes.length ? Math.max(...boxes.map((b) => b[4])) : 1;
    const base = heatmaps[overlay] ? 0 : lo;
    const rects = new Float32Array(boxes.length * 4), cols = new Float32Array(boxes.length * 4);
    boxes.forEach(([x0, y0, x1, y1, v], i) => {
      let t = hi > base ? (v - base) / (hi - base) : 0;
      if (reverse) t = 1 - t;
      const [cr, cg, cb] = ramp(t);
      rects.set([x0, y0, x1, y1], i * 4);
      cols.set([cr, cg, cb, 0.55], i * 4);
    });
    r.setColored(rects, cols);
    setView((v) => ({ ...v }));
  }, [overlay, heatmaps, cellMetrics, meta]);

  // Cell outlines are rebuilt when zoom changes enough that a 1-px line would look different.
  const pxBucket = Math.round(Math.log2(view.umPerPx) * 2);
  useEffect(() => {
    const r = rendererRef.current;
    if (!r || !meta) return;
    const w = view.umPerPx * window.devicePixelRatio;
    const boxes = meta.instances.filter((i) => !isFillOrTap(i[1])).map(([, , x, y, iw, ih]) => [x, y, x + iw, y + ih] as [number, number, number, number]);
    cellsRef.current = { buf: r.makeBuffer(outlines(boxes, w)), count: boxes.length * 4 };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [meta, pxBucket]);

  // Selection overlay.
  useEffect(() => {
    const r = rendererRef.current;
    if (!r || !meta) return;
    const w = 1.5 * view.umPerPx * window.devicePixelRatio;
    if (pick?.kind === "instance") r.setOverlay(outlines([[pick.x, pick.y, pick.x + pick.w, pick.y + pick.h]], w * 1.5));
    else if (pick?.kind === "net") r.setOverlay(segmentRects(meta.nets[pick.name].segments, w));
    else r.setOverlay(new Float32Array());
  }, [pick, meta, pxBucket]); // eslint-disable-line react-hooks/exhaustive-deps

  // Draw on every state change; measure frame time.
  useEffect(() => {
    const r = rendererRef.current, c = canvasRef.current;
    if (!r || !meta || !c) return;
    const layers = meta.layers.filter((l) => on[l.key]).map((l) => ({ offset: l.offset, count: l.count, color: hexToRgba(l.color, 0.45) }));
    const cells = showCells && cellsRef.current ? { ...cellsRef.current, offset: 0, color: [0.8, 0.82, 0.88, 0.35] as [number, number, number, number] } : undefined;
    r.draw(view, layers, [1, 1, 1, 0.95], cells);
  }, [meta, on, view, showCells, pick]);

  // Keep the canvas at device resolution.
  useEffect(() => {
    const c = canvasRef.current!;
    const ro = new ResizeObserver(() => {
      const dpr = window.devicePixelRatio;
      c.width = Math.round(c.clientWidth * dpr);
      c.height = Math.round(c.clientHeight * dpr);
      setView((v) => ({ ...v }));
    });
    ro.observe(c);
    return () => ro.disconnect();
  }, []);

  const toWorld = (e: { clientX: number; clientY: number }) => {
    const c = canvasRef.current!, b = c.getBoundingClientRect(), dpr = window.devicePixelRatio;
    const px = (e.clientX - b.left) * dpr - c.width / 2, py = c.height / 2 - (e.clientY - b.top) * dpr;
    return { x: view.cx + px * view.umPerPx, y: view.cy + py * view.umPerPx };
  };

  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const onDown = (e: React.MouseEvent) => { drag.current = { x: e.clientX, y: e.clientY, moved: false }; };
  const onMove = (e: React.MouseEvent) => {
    const d = drag.current;
    if (!d) return;
    const dx = e.clientX - d.x, dy = e.clientY - d.y;
    if (Math.abs(dx) + Math.abs(dy) > 2) d.moved = true;
    d.x = e.clientX; d.y = e.clientY;
    const k = view.umPerPx * window.devicePixelRatio;
    setView((v) => ({ ...v, cx: v.cx - dx * k, cy: v.cy + dy * k }));
  };
  const onUp = (e: React.MouseEvent) => {
    const d = drag.current;
    drag.current = null;
    if (!d || d.moved || !meta) return;
    const p = toWorld(e), tol = 5 * view.umPerPx * window.devicePixelRatio;
    const visibleMetal = new Set(meta.layers.filter((l) => on[l.key]).map((l) => l.name.split(".")[0]));
    let best: { name: string; d: number } | null = null;
    for (const [name, n] of Object.entries(meta.nets)) {
      for (const [layer, x1, y1, x2, y2] of n.segments) {
        if (!visibleMetal.has(layer)) continue;
        const dd = distToSegment(p.x, p.y, x1, y1, x2, y2);
        if (dd < tol && (!best || dd < best.d)) best = { name, d: dd };
      }
    }
    if (best) return setPick({ kind: "net", name: best.name });
    const hit = meta.instances.find(([, , x, y, w, h]) => p.x >= x && p.x <= x + w && p.y >= y && p.y <= y + h);
    setPick(hit ? { kind: "instance", name: hit[0], macro: hit[1], x: hit[2], y: hit[3], w: hit[4], h: hit[5] } : null);
  };
  const onWheel = (e: React.WheelEvent) => {
    const p = toWorld(e), f = Math.exp(e.deltaY * 0.0015);
    setView((v) => ({ umPerPx: v.umPerPx * f, cx: p.x + (v.cx - p.x) * f, cy: p.y + (v.cy - p.y) * f }));
  };

  const netInfo = useMemo(() => {
    if (!meta || pick?.kind !== "net") return null;
    const n = meta.nets[pick.name], perLayer: Record<string, number> = {};
    for (const [layer, x1, y1, x2, y2] of n.segments) perLayer[layer] = (perLayer[layer] ?? 0) + Math.abs(x2 - x1) + Math.abs(y2 - y1);
    return { n, perLayer };
  }, [meta, pick]);

  if (!runId) return <p style={{ opacity: 0.7 }}>Pick a run with a finished layout on the Dashboard.</p>;

  return (
    <div style={{ display: "flex", gap: 16, height: "calc(100vh - 110px)" }}>
      <div style={{ flex: 1, position: "relative", border: "1px solid #21262d", borderRadius: 6, overflow: "hidden" }}>
        <canvas ref={canvasRef} style={{ width: "100%", height: "100%", display: "block", cursor: "crosshair" }}
          onMouseDown={onDown} onMouseMove={onMove} onMouseUp={onUp} onMouseLeave={() => (drag.current = null)} onWheel={onWheel} />
        {error && !meta && (
          <div role="status" data-testid="layout-missing" style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", textAlign: "center", padding: 24 }}>
            <div><b>No layout for this run here</b><div className="muted" style={{ fontSize: 13, marginTop: 6, maxWidth: 460 }}>
              {error.startsWith("Error: 404") ? "Its DEF/GDS isn't on this machine (many sweep runs keep them on FarmShare only)." : error}</div></div>
          </div>)}
        <div style={{ position: "absolute", left: 8, bottom: 6, fontSize: 11, opacity: 0.7 }}>
          {meta ? `${meta.design} · ${meta.rect_count.toLocaleString()} rects · ${(view.umPerPx * 1000 * window.devicePixelRatio).toFixed(0)} nm/px` : error || "loading…"}
        </div>
      </div>
      <aside style={{ width: 260, overflow: "auto", fontSize: 12 }}>
        {pick?.kind === "instance" && (
          <section style={{ marginBottom: 12 }}>
            <b>Instance</b>
            <div style={{ wordBreak: "break-all" }}>{pick.name}</div>
            <div style={{ opacity: 0.7 }}>{pick.macro}</div>
            <div>at ({pick.x.toFixed(3)}, {pick.y.toFixed(3)}) µm · {pick.w.toFixed(2)} × {pick.h.toFixed(2)} µm</div>
            <div style={{ opacity: 0.5 }}>from DEF placement and the cell outline in the GDS</div>
          </section>
        )}
        {netInfo && pick?.kind === "net" && (
          <section style={{ marginBottom: 12 }}>
            <b>Net</b> <span style={{ wordBreak: "break-all" }}>{pick.name}</span>
            <div>{netInfo.n.pins.length} pins: {netInfo.n.pins.slice(0, 8).map(([i, p]) => `${i}/${p}`).join(", ")}{netInfo.n.pins.length > 8 ? " …" : ""}</div>
            <div>routed centreline (DEF): {Object.entries(netInfo.perLayer).map(([l, v]) => `${l} ${v.toFixed(2)} µm`).join(", ")}</div>
          </section>
        )}
        <label style={{ display: "block", marginBottom: 6 }}>overlay{" "}
          <select value={overlay} onChange={(e) => setOverlay(e.target.value)}>
            <option value="none">none</option>
            {Object.keys(heatmaps).map((k) => <option key={k} value={k}>{k} heatmap</option>)}
            {cellMetrics && <option value="cell_slack">setup slack per cell</option>}
            {cellMetrics && <option value="cell_power">power per cell</option>}
          </select>
        </label>
        {Object.keys(heatmaps).length === 0 && <div style={{ opacity: 0.5, marginBottom: 6 }}>No heatmaps: this run predates the extract step.</div>}
        {legend && (
          <div style={{ marginBottom: 10 }}>
            <div style={{ height: 10, borderRadius: 2, background: `linear-gradient(to right, ${[0, 0.33, 0.66, 1].map((t) => { const [r, g, b] = ramp(legend.reverse ? 1 - t : t); return `rgb(${r * 255},${g * 255},${b * 255})`; }).join(",")})` }} />
            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <span>{legend.min.toPrecision(3)}</span><span>{legend.unit}</span><span>{legend.max.toPrecision(3)}</span>
            </div>
            <MetricChip m={{ name: overlay, value: legend.reverse ? legend.min : legend.max, unit: legend.unit, fidelity: legend.fidelity as never, source: legend.source }} label={legend.reverse ? "worst" : "max"} />
            <div style={{ opacity: 0.5 }}>{legend.source}</div>
          </div>
        )}
        <label style={{ display: "block", marginBottom: 8 }}><input type="checkbox" checked={showCells} onChange={(e) => setShowCells(e.target.checked)} /> cell outlines (no fill/tap)</label>
        <div style={{ display: "flex", gap: 6, marginBottom: 6 }}>
          <button onClick={() => meta && setOn(Object.fromEntries(meta.layers.map((l) => [l.key, true])))}>all</button>
          <button onClick={() => meta && setOn(Object.fromEntries(meta.layers.map((l) => [l.key, false])))}>none</button>
          <button onClick={() => meta && setOn(Object.fromEntries(meta.layers.map((l) => [l.key, l.on])))}>default</button>
        </div>
        {meta?.layers.map((l) => (
          <label key={l.key} style={{ display: "flex", alignItems: "center", gap: 6, padding: "2px 0" }}>
            <input type="checkbox" checked={!!on[l.key]} onChange={(e) => setOn((o) => ({ ...o, [l.key]: e.target.checked }))} />
            <span style={{ width: 12, height: 12, background: l.color, display: "inline-block", borderRadius: 2 }} />
            <span style={{ flex: 1 }}>{l.name}</span><span style={{ opacity: 0.5 }}>{l.key} · {l.count}</span>
          </label>
        ))}
        {meta && <div style={{ opacity: 0.5, marginTop: 8 }}>layer map: {meta.source.layer_map}</div>}
      </aside>
    </div>
  );
}
