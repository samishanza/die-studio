import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { api, type LayoutMeta, type TimingPath } from "../api";

interface StackLayer { name: string; z: number; t: number; between?: string[] }
interface Stack { source: string; note: string; layers: Record<string, StackLayer> }

// One instanced unit box per layer; each instance is a GDS rectangle extruded to its layer's z range.
const VS = `
attribute vec4 rect;            // x0 y0 x1 y1 (um)
uniform float z0; uniform float z1; uniform float zScale;
varying vec3 vN; varying vec3 vPos;
void main() {
  vec3 p = vec3(mix(rect.x, rect.z, position.x + 0.5), mix(rect.y, rect.w, position.y + 0.5),
                mix(z0, z1, position.z + 0.5) * zScale);
  vN = normalMatrix * normal;
  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  vPos = mv.xyz;
  gl_Position = projectionMatrix * mv;
}`;
const FS = `
uniform vec3 color; uniform float opacity;
varying vec3 vN; varying vec3 vPos;
void main() {
  vec3 n = normalize(vN);
  float l = 0.35 + 0.65 * max(dot(n, normalize(vec3(0.4, 0.6, 1.0))), 0.0);
  gl_FragColor = vec4(color * l, opacity);
}`;

type Measure = { mean: number; p5: number; frames: number } | null;

export function Layout3D({ runId, path }: { runId: string | null; path?: TimingPath | null }) {
  const host = useRef<HTMLDivElement>(null);
  const [meta, setMeta] = useState<LayoutMeta | null>(null);
  const [stack, setStack] = useState<Stack | null>(null);
  const [on, setOn] = useState<Record<string, boolean>>({});
  const [zScale, setZScale] = useState(4);
  const [fps, setFps] = useState(0);
  const [bench, setBench] = useState<Measure>(null);
  const [error, setError] = useState("");
  const sceneRef = useRef<{
    meshes: Map<string, THREE.Mesh>; scene?: THREE.Scene; camera?: THREE.PerspectiveCamera; controls?: OrbitControls;
    benchStart?: (done: (m: Measure) => void) => void; fly?: (curve: THREE.CatmullRomCurve3, seconds: number, onStep: (u: number) => void, height?: number) => void;
  } | null>(null);
  const pathGroup = useRef<THREE.Group | null>(null);
  const [flyInfo, setFlyInfo] = useState("");

  useEffect(() => {
    if (!runId) return;
    let disposed = false;
    const el = host.current!;
    const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
    renderer.setPixelRatio(window.devicePixelRatio);
    renderer.setSize(el.clientWidth, el.clientHeight);
    renderer.setClearColor(0x080a10);
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(45, el.clientWidth / el.clientHeight, 0.1, 5000);
    camera.up.set(0, 0, 1);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    const meshes = new Map<string, THREE.Mesh>();
    const box = new THREE.BoxGeometry(1, 1, 1);
    let frameTimes: number[] = [];
    let benchDone: ((m: Measure) => void) | null = null;
    let benchT0 = 0;
    let benchTimes: number[] = [];

    Promise.all([api.layout(runId), api.layoutBin(runId), fetch("/api/pdk/sky130hd/stack").then((r) => r.json() as Promise<Stack>)])
      .then(([m, rects, st]) => {
        if (disposed) return;
        for (const l of m.layers) {
          const s = st.layers[l.key];
          if (!s || !l.count) continue;  // only layers with a known height are drawn in 3D
          const g = new THREE.InstancedBufferGeometry();
          g.index = box.index;
          g.setAttribute("position", box.getAttribute("position"));
          g.setAttribute("normal", box.getAttribute("normal"));
          g.setAttribute("rect", new THREE.InstancedBufferAttribute(rects.subarray(l.offset * 4, (l.offset + l.count) * 4), 4));
          g.instanceCount = l.count;
          const isCut = !!s.between;
          const mat = new THREE.ShaderMaterial({
            vertexShader: VS, fragmentShader: FS, transparent: isCut, depthWrite: !isCut,
            uniforms: { z0: { value: s.z }, z1: { value: s.z + s.t }, zScale: { value: zScale },
                        color: { value: new THREE.Color(l.color) }, opacity: { value: isCut ? 0.85 : 1 } },
          });
          const mesh = new THREE.Mesh(g, mat);
          mesh.frustumCulled = false;  // instanced extents are not in the base geometry's bounds
          mesh.visible = l.on;
          scene.add(mesh);
          meshes.set(l.key, mesh);
        }
        const [x0, y0, x1, y1] = m.die;
        const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, span = Math.max(x1 - x0, y1 - y0);
        controls.target.set(cx, cy, 0);
        camera.position.set(cx - span * 0.6, cy - span * 0.9, span * 0.8);
        setOn(Object.fromEntries(m.layers.filter((l) => st.layers[l.key]).map((l) => [l.key, l.on])));
        setStack(st);
        setMeta(m);
      })
      .catch((e) => setError(String(e)));

    let flight: { curve: THREE.CatmullRomCurve3; t0: number; seconds: number; onStep: (u: number) => void; height: number } | null = null;
    sceneRef.current = {
      meshes, scene, camera, controls,
      benchStart: (done) => { benchDone = done; benchT0 = performance.now(); benchTimes = []; },
      fly: (curve, seconds, onStep, height = 30) => { flight = { curve, t0: performance.now(), seconds, onStep, height }; },
    };

    let last = performance.now(), raf = 0;
    const loop = (t: number) => {
      raf = requestAnimationFrame(loop);
      const dt = t - last;
      last = t;
      frameTimes.push(dt);
      if (frameTimes.length >= 30) {
        setFps(1000 / (frameTimes.reduce((a, b) => a + b, 0) / frameTimes.length));
        frameTimes = [];
      }
      if (benchDone) {  // orbit the camera once around the die for 6 s and record every frame time
        const u = (t - benchT0) / 6000;
        const r = Math.hypot(camera.position.x - controls.target.x, camera.position.y - controls.target.y);
        const a = Math.atan2(camera.position.y - controls.target.y, camera.position.x - controls.target.x) + 0.02;
        camera.position.x = controls.target.x + r * Math.cos(a);
        camera.position.y = controls.target.y + r * Math.sin(a);
        benchTimes.push(dt);
        if (u >= 1) {
          const sorted = [...benchTimes].sort((a, b) => b - a);
          const mean = 1000 / (benchTimes.reduce((a, b) => a + b, 0) / benchTimes.length);
          const p5 = 1000 / sorted[Math.floor(sorted.length * 0.05)];
          benchDone({ mean, p5, frames: benchTimes.length });
          benchDone = null;
        }
      }
      if (flight) {  // camera rides above the metal stack, trailing the path and looking down at the point ahead
        const u = Math.min((t - flight.t0) / (flight.seconds * 1000), 1);
        const p = flight.curve.getPointAt(u), ahead = flight.curve.getPointAt(Math.min(u + 0.04, 1));
        camera.position.set(p.x - (ahead.x - p.x) * 3, p.y - (ahead.y - p.y) * 3 - 6, flight.height);
        camera.lookAt(ahead);
        controls.target.copy(ahead);
        flight.onStep(u);
        if (u >= 1) flight = null;
      } else {
        controls.update();
      }
      renderer.render(scene, camera);
    };
    raf = requestAnimationFrame(loop);
    const ro = new ResizeObserver(() => {
      renderer.setSize(el.clientWidth, el.clientHeight);
      camera.aspect = el.clientWidth / el.clientHeight;
      camera.updateProjectionMatrix();
    });
    ro.observe(el);
    return () => {
      disposed = true;
      cancelAnimationFrame(raf);
      ro.disconnect();
      controls.dispose();
      meshes.forEach((m) => { m.geometry.dispose(); (m.material as THREE.Material).dispose(); });
      renderer.dispose();
      el.removeChild(renderer.domElement);
    };
  }, [runId]);

  useEffect(() => {
    sceneRef.current?.meshes.forEach((m, key) => {
      m.visible = !!on[key];
      (m.material as THREE.ShaderMaterial).uniforms.zScale.value = zScale;
    });
  }, [on, zScale, meta]);

  // The selected critical path: a tube through its pins, drawn just above met1 (pins are on li1/met1).
  useEffect(() => {
    const sc = sceneRef.current;
    if (!sc?.scene || !meta || !path || !stack) return;
    if (pathGroup.current) sc.scene.remove(pathGroup.current);
    const z = (stack.layers["68/20"].z + stack.layers["68/20"].t) * zScale + 0.3;
    const pts = path.pins.map((p) => new THREE.Vector3(p.x, p.y, z));
    const dedup = pts.filter((p, i) => i === 0 || p.distanceTo(pts[i - 1]) > 1e-3);
    if (dedup.length < 2) return;
    const curve = new THREE.CatmullRomCurve3(dedup, false, "centripetal");
    const g = new THREE.Group();
    // drawn over the metal (no depth test) so the path stays visible inside the stack
    const onTop = (m: THREE.Mesh) => { m.renderOrder = 10; (m.material as THREE.Material).depthTest = false; return m; };
    g.add(onTop(new THREE.Mesh(new THREE.TubeGeometry(curve, dedup.length * 12, 0.35, 8), new THREE.MeshBasicMaterial({ color: 0xffffff }))));
    const total = path.pins[path.pins.length - 1].arrival_ns - path.pins[0].arrival_ns || 1;
    for (const p of path.pins) {
      const f = (p.arrival_ns - path.pins[0].arrival_ns) / total;
      const s = new THREE.Mesh(new THREE.SphereGeometry(0.5, 12, 8), new THREE.MeshBasicMaterial({ color: new THREE.Color().setHSL(0.6 - 0.6 * f, 1, 0.55) }));
      s.position.set(p.x, p.y, z);
      g.add(onTop(s));
    }
    sc.scene.add(g);
    pathGroup.current = g;
    setFlyInfo(`${path.startpoint} → ${path.endpoint} · slack ${path.slack_ns.toFixed(4)} ns`);
    (sc as { curve?: THREE.CatmullRomCurve3 }).curve = curve;
  }, [path, meta, stack, zScale]);

  const fly = () => {
    const sc = sceneRef.current as { fly?: (c: THREE.CatmullRomCurve3, s: number, f: (u: number) => void, h?: number) => void; curve?: THREE.CatmullRomCurve3 } | null;
    if (!sc?.fly || !sc.curve || !path) return;
    const pins = path.pins;
    const top = stack ? (stack.layers["72/20"].z + stack.layers["72/20"].t) * zScale : 30;
    sc.fly(sc.curve, 12, (u) => {
      const i = Math.min(Math.floor(u * (pins.length - 1)), pins.length - 1);
      setFlyInfo(`${pins[i].pin} (${pins[i].cell.replace("sky130_fd_sc_hd__", "")}) · arrival ${pins[i].arrival_ns.toFixed(3)} ns · path slack ${path.slack_ns.toFixed(4)} ns`);
    }, top + 14);
  };

  if (!runId) return <p style={{ opacity: 0.7 }}>Pick a run with a finished layout on the Dashboard.</p>;
  const total = meta?.layers.filter((l) => on[l.key]).reduce((a, l) => a + l.count, 0) ?? 0;

  return (
    <div style={{ display: "flex", gap: 16, height: "calc(100vh - 110px)" }}>
      <div ref={host} style={{ flex: 1, position: "relative", border: "1px solid #21262d", borderRadius: 6, overflow: "hidden" }}>
        <div style={{ position: "absolute", left: 8, top: 6, fontSize: 12, background: "#0008", padding: "2px 6px", borderRadius: 4 }}>
          {meta ? `${fps.toFixed(0)} fps · ${total.toLocaleString()} boxes drawn` : error || "loading…"}
        </div>
      </div>
      <aside style={{ width: 260, overflow: "auto", fontSize: 12 }}>
        <label style={{ display: "block" }}>vertical scale ×{zScale}
          <input type="range" min={1} max={20} value={zScale} onChange={(e) => setZScale(+e.target.value)} style={{ width: "100%" }} />
        </label>
        <div style={{ opacity: 0.6, marginBottom: 8 }}>{zScale === 1 ? "true to scale" : `heights exaggerated ×${zScale}`}</div>
        <button disabled={!meta} onClick={() => { setBench(null); sceneRef.current?.benchStart?.(setBench); }}>Measure frame rate (6 s orbit)</button>
        {path && <div style={{ margin: "8px 0", padding: 6, border: "1px solid #30363d", borderRadius: 4 }}>
          <button onClick={fly}>Fly along the critical path (12 s)</button>
          <div style={{ marginTop: 4 }}>{flyInfo}</div>
          <div style={{ opacity: 0.5 }}>Path pins from OpenSTA; sphere colour = arrival time (blue early, red late). The tube joins pin positions; it is not the routed wire.</div>
        </div>}
        {bench && <div style={{ margin: "6px 0" }}>mean {bench.mean.toFixed(1)} fps · 5th-percentile {bench.p5.toFixed(1)} fps · {bench.frames} frames</div>}
        <div style={{ marginTop: 10 }}>
          {meta?.layers.filter((l) => stack?.layers[l.key]).map((l) => (
            <label key={l.key} style={{ display: "flex", alignItems: "center", gap: 6, padding: "2px 0" }}>
              <input type="checkbox" checked={!!on[l.key]} onChange={(e) => setOn((o) => ({ ...o, [l.key]: e.target.checked }))} />
              <span style={{ width: 12, height: 12, background: l.color, display: "inline-block", borderRadius: 2 }} />
              <span style={{ flex: 1 }}>{stack!.layers[l.key].name}</span>
              <span style={{ opacity: 0.5 }}>z {stack!.layers[l.key].z.toFixed(2)} µm</span>
            </label>
          ))}
        </div>
        {stack && <p style={{ opacity: 0.5 }}>{stack.source} {stack.note}</p>}
      </aside>
    </div>
  );
}
