import "../monaco";
import Editor from "@monaco-editor/react";
import { useEffect, useState } from "react";
import { api, api3, type DesignInfo } from "../api";

export function RtlEditor() {
  const [designs, setDesigns] = useState<DesignInfo[]>([]);
  const [design, setDesign] = useState("mac8");
  const [files, setFiles] = useState<{ path: string; text: string }[]>([]);
  const [active, setActive] = useState(0);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState("");
  useEffect(() => { api.designs().then(setDesigns); }, []);
  useEffect(() => { setActive(0); setDraft({}); setMsg(""); api3.sources(design).then(setFiles); }, [design]);
  const f = files[active];
  const dirty = f && draft[f.path] !== undefined && draft[f.path] !== f.text;
  const save = async () => {
    if (!f) return;
    await api3.saveSource(design, f.path, draft[f.path]);
    setFiles((xs) => xs.map((x) => (x.path === f.path ? { ...x, text: draft[f.path] } : x)));
    setMsg(`saved ${f.path}. Start a run from the Dashboard to see its effect; nothing here changes a finished run.`);
  };
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8, height: "calc(100vh - 110px)" }}>
      <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
        <select value={design} onChange={(e) => setDesign(e.target.value)}>
          {designs.map((d) => <option key={d.name} value={d.name}>{d.name}</option>)}
        </select>
        {files.map((x, i) => <button key={x.path} onClick={() => setActive(i)} style={{ fontWeight: i === active ? 700 : 400 }}>{x.path}</button>)}
        <button disabled={!dirty} onClick={save} style={{ marginLeft: "auto" }}>Save</button>
        <span style={{ fontSize: 12, opacity: 0.7 }}>{msg}</span>
      </div>
      {f && (
        <div style={{ flex: 1, border: "1px solid #21262d", borderRadius: 6, overflow: "hidden" }}>
          <Editor key={design + f.path} theme="vs-dark" language={f.path.endsWith(".sdc") ? "tcl" : "systemverilog"}
            defaultValue={f.text} onChange={(v) => setDraft((d) => ({ ...d, [f.path]: v ?? "" }))}
            options={{ fontSize: 13, minimap: { enabled: false } }} />
        </div>
      )}
    </div>
  );
}
