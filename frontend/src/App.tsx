import { useState } from "react";
import { VIEWS, type ViewId } from "./views";
import { Dashboard } from "./views/Dashboard";
import { Layout2D } from "./views/Layout2D";
import { Layout3D } from "./views/Layout3D";
import { Timing } from "./views/Timing";
import { Waves } from "./views/Waves";
import { Power } from "./views/Power";
import { Floorplan } from "./views/Floorplan";
import { RtlEditor } from "./views/RtlEditor";
import { Compare } from "./views/Compare";
import { Dataflow } from "./views/Dataflow";
import { Engines } from "./views/Engines";
import { DesignSpace } from "./views/DesignSpace";
import { Stack3D } from "./views/Stack3D";
import type { TimingPath } from "./api";

export function App() {
  const [view, setView] = useState<ViewId>("dashboard");
  const [runId, setRunId] = useState<string | null>(null);
  const [path, setPath] = useState<TimingPath | null>(null);
  const built: Partial<Record<ViewId, JSX.Element>> = {
    dashboard: <Dashboard onOpenLayout={(id, v) => { setRunId(id); setView(v); }} onSelect={setRunId} />,
    layout2d: <Layout2D runId={runId} />,
    layout3d: <Layout3D runId={runId} path={path} />,
    rtl: <RtlEditor />,
    compare: <Compare />,
    dataflow: <Dataflow runId={runId} />,
    engines: <Engines runId={runId} />,
    dse: <DesignSpace />,
    stack3d: <Stack3D runId={runId} />,
    waves: <Waves runId={runId} />,
    power: <Power runId={runId} />,
    floorplan: <Floorplan runId={runId} />,
    timing: <Timing runId={runId} onFly={(p) => { setPath(p); setView("layout3d"); }} />,
  };
  return (
    <div style={{ display: "flex", height: "100vh", background: "#0d1117", color: "#c9d1d9", fontFamily: "ui-sans-serif, system-ui" }}>
      <nav style={{ width: 180, borderRight: "1px solid #21262d", padding: 12, flexShrink: 0 }}>
        <div style={{ fontWeight: 600, marginBottom: 12 }}>Die Studio</div>
        {VIEWS.map((v) => (
          <button key={v.id} onClick={() => setView(v.id)}
            style={{ display: "block", width: "100%", textAlign: "left", padding: "6px 8px", marginBottom: 2, border: 0,
                     borderRadius: 4, cursor: "pointer", color: built[v.id] ? "inherit" : "#6e7681",
                     background: v.id === view ? "#1f6feb33" : "transparent" }}>
            {v.label}
          </button>
        ))}
      </nav>
      <main style={{ flex: 1, padding: 24, overflow: "auto", minWidth: 0 }}>
        <h2 style={{ marginTop: 0 }}>{VIEWS.find((v) => v.id === view)!.label}{view !== "dashboard" && runId ? ` · ${runId}` : ""}</h2>
        {built[view] ?? <p style={{ opacity: 0.7 }}>Not built yet: Phase {VIEWS.find((v) => v.id === view)!.phase}.</p>}
      </main>
    </div>
  );
}
