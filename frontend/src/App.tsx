import { useState } from "react";
import { VIEWS, type ViewId } from "./views";

export function App() {
  const [view, setView] = useState<ViewId>("dashboard");
  return (
    <div style={{ display: "flex", height: "100vh", background: "#0d1117", color: "#c9d1d9", fontFamily: "ui-sans-serif, system-ui" }}>
      <nav style={{ width: 180, borderRight: "1px solid #21262d", padding: 12 }}>
        <div style={{ fontWeight: 600, marginBottom: 12 }}>Die Studio</div>
        {VIEWS.map((v) => (
          <button key={v.id} onClick={() => setView(v.id)}
            style={{ display: "block", width: "100%", textAlign: "left", padding: "6px 8px", marginBottom: 2, border: 0,
                     borderRadius: 4, cursor: "pointer", color: "inherit", background: v.id === view ? "#1f6feb33" : "transparent" }}>
            {v.label}
          </button>
        ))}
      </nav>
      <main style={{ flex: 1, padding: 24 }}>
        <h2 style={{ marginTop: 0 }}>{VIEWS.find((v) => v.id === view)!.label}</h2>
        <p style={{ opacity: 0.7 }}>Not built yet. See docs/plans for the phase that delivers this view.</p>
      </main>
    </div>
  );
}
