import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { api } from "../api";
import { MetricChip } from "../components/MetricChip";

interface StackLayer { name: string; z: number; t: number; between?: string[] }
interface Stack { layers: Record<string, StackLayer> }
interface Fold {
  die: number[]; fold_x: number; footprint_um2: number; footprint_2d_um2: number; cells: { bottom: number; top: number };
  nets: number; bonds: number; bond_xy: [number, number][]; bond_density_per_mm2: number; mean_bond_spacing_um: number | null;
  hpwl_2d_um: number; hpwl_3d_um: number; wirelength_change: number | null; assumptions: string[];
}

// Each layer is drawn twice. side 0: the bottom tier keeps what lies left of the fold. side 1: the top tier takes
// the right half, mirrored about the fold and turned upside down above the bottom tier (face-to-face bonding).
const VS = `
attribute vec4 rect;
uniform float z0; uniform float z1; uniform float zScale; uniform float fold; uniform float side; uniform float zTop;
varying vec3 vN;
void main() {
  // clip each rectangle at the fold: the part left of it is on the bottom tier, the part right of it on the top
  float lo = side < 0.5 ? rect.x : max(rect.x, fold);
  float hi = side < 0.5 ? min(rect.z, fold) : rect.z;
  if (hi <= lo) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
  float x = mix(lo, hi, position.x + 0.5);
  float z = mix(z0, z1, position.z + 0.5);
  if (side > 0.5) { x = 2.0 * fold - x; z = zTop - z; }
  vec3 p = vec3(x, mix(rect.y, rect.w, position.y + 0.5), z * zScale);
  vN = normalMatrix * normal;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
}`;
const FS = `
uniform vec3 color; uniform float opacity; varying vec3 vN;
void main() {
  float l = 0.35 + 0.65 * max(dot(normalize(vN), normalize(vec3(0.4, 0.6, 1.0))), 0.0);
  gl_FragColor = vec4(color * l, opacity);
}`;

const MUTED = "#8b949e", INK = "#c9d1d9";
const SHOW = ["met1", "met2", "met3", "met4", "met5", "li1"];

export function Stack3D({ runId }: { runId: string | null }) {
  const host = useRef<HTMLDivElement>(null);
  const [fold, setFold] = useState<Fold | null>(null);
  const [gap, setGap] = useState(6);
  const [err, setErr] = useState("");
  const uniformsRef = useRef<{ zTop: { value: number } }[]>([]);
  const bondRef = useRef<THREE.InstancedMesh | null>(null);
  const topZRef = useRef(0);

  useEffect(() => {
    if (!runId) return;
    let disposed = false;
    const el = host.current!;
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(window.devicePixelRatio);
    renderer.setSize(el.clientWidth, el.clientHeight);
    renderer.setClearColor(0x080a10);
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(45, el.clientWidth / el.clientHeight, 0.1, 10000);
    camera.up.set(0, 0, 1);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    const box = new THREE.BoxGeometry(1, 1, 1);
    const disposables: { dispose(): void }[] = [];
    uniformsRef.current = [];
    const zScale = 4;
    Promise.all([api.layout(runId), api.layoutBin(runId), fetch("/api/pdk/sky130hd/stack").then((r) => r.json() as Promise<Stack>),
      fetch(`/api/runs/${encodeURIComponent(runId)}/fold3d`).then(async (r) => { if (!r.ok) throw new Error((await r.json()).detail); return r.json() as Promise<Fold>; })])
      .then(([m, rects, st, fd]) => {
        if (disposed) return;
        const zmax = Math.max(...m.layers.filter((l) => st.layers[l.key]).map((l) => st.layers[l.key].z + st.layers[l.key].t));
        topZRef.current = zmax;
        for (const l of m.layers) {
          const s = st.layers[l.key];
          if (!s || !l.count || !SHOW.some((k) => l.name.startsWith(k))) continue;
          for (const side of [0, 1]) {
            const g = new THREE.InstancedBufferGeometry();
            g.index = box.index;
            g.setAttribute("position", box.getAttribute("position"));
            g.setAttribute("normal", box.getAttribute("normal"));
            g.setAttribute("rect", new THREE.InstancedBufferAttribute(rects.subarray(l.offset * 4, (l.offset + l.count) * 4), 4));
            g.instanceCount = l.count;
            const u = { z0: { value: s.z }, z1: { value: s.z + s.t }, zScale: { value: zScale }, fold: { value: fd.fold_x },
              side: { value: side }, zTop: { value: 2 * zmax + gap }, color: { value: new THREE.Color(l.color) }, opacity: { value: 1 } };
            uniformsRef.current.push(u);
            const mat = new THREE.ShaderMaterial({ vertexShader: VS, fragmentShader: FS, uniforms: u });
            const mesh = new THREE.Mesh(g, mat);
            mesh.frustumCulled = false;
            scene.add(mesh);
            disposables.push(g, mat);
          }
        }
        // bonds: one pillar per net that crosses between tiers, across the gap between the two tiers' top metals
        const pillar = new THREE.BoxGeometry(1, 1, 1);
        const bm = new THREE.MeshBasicMaterial({ color: 0xf2a600 });
        const inst = new THREE.InstancedMesh(pillar, bm, Math.max(fd.bonds, 1));
        inst.count = fd.bonds;
        bondRef.current = inst;
        const place = (g: number) => {
          const mtx = new THREE.Matrix4();
          fd.bond_xy.forEach(([x, y], i) => {
            mtx.makeScale(0.8, 0.8, g * zScale);
            mtx.setPosition(x, y, (zmax + g / 2) * zScale);
            inst.setMatrixAt(i, mtx);
          });
          inst.instanceMatrix.needsUpdate = true;
        };
        place(gap);
        (inst as unknown as { place: (g: number) => void }).place = place;
        scene.add(inst);
        disposables.push(pillar, bm);
        const [x0, y0, , y1] = fd.die;
        const cx = (x0 + fd.fold_x) / 2, cy = (y0 + y1) / 2, span = Math.max(fd.fold_x - x0, y1 - y0);
        controls.target.set(cx, cy, zmax * zScale);
        camera.position.set(cx - span * 1.1, cy - span * 1.2, span * 0.9);
        setFold(fd);
      })
      .catch((e) => setErr(String(e.message ?? e)));
    let raf = 0;
    const loop = () => { raf = requestAnimationFrame(loop); controls.update(); renderer.render(scene, camera); };
    raf = requestAnimationFrame(loop);
    const ro = new ResizeObserver(() => { renderer.setSize(el.clientWidth, el.clientHeight); camera.aspect = el.clientWidth / el.clientHeight; camera.updateProjectionMatrix(); });
    ro.observe(el);
    return () => {
      disposed = true; cancelAnimationFrame(raf); ro.disconnect(); controls.dispose();
      disposables.forEach((d) => d.dispose()); renderer.dispose(); el.removeChild(renderer.domElement);
    };
  }, [runId]);

  useEffect(() => {
    for (const u of uniformsRef.current) u.zTop.value = 2 * topZRef.current + gap;
    const b = bondRef.current as unknown as { place?: (g: number) => void } | null;
    b?.place?.(gap);
  }, [gap]);

  if (!runId) return <p style={{ color: MUTED }}>Pick a run on the Dashboard first (any run that reached finish).</p>;
  const est = (name: string, value: number, unit: string) => ({ name, value, unit, fidelity: "estimate" as const, source: "Die Studio fold estimate of the 2D layout" });
  return (
    <div style={{ display: "grid", gap: 12 }}>
      {err && <p style={{ color: "#f85149" }}>{err}</p>}
      <p style={{ fontSize: 12, color: MUTED, margin: 0, maxWidth: 900 }}>The routed 2D layout folded into two tiers bonded face to face: the left half stays on the bottom tier, the right half is mirrored and turned over on top. Amber pillars are the inter-tier bonds, one for each net with cells on both tiers. This is a first-order estimate from the existing placement, not a 3D flow.</p>
      {fold && <div style={{ display: "flex", gap: 22, flexWrap: "wrap", fontSize: 13 }}>
        <MetricChip label="footprint" m={est("footprint", fold.footprint_um2, "um^2")} />
        <MetricChip label="bonds" m={est("bonds", fold.bonds, "1")} />
        <MetricChip label="mean bond spacing" m={est("spacing", fold.mean_bond_spacing_um ?? 0, "um")} />
        <MetricChip label="HPWL 2D" m={{ ...est("hpwl", fold.hpwl_2d_um, "um"), fidelity: "educational", source: "Die Studio HPWL of the routed 2D placement" }} />
        <MetricChip label="HPWL folded" m={est("hpwl3d", fold.hpwl_3d_um, "um")} />
        <span>wirelength change {fold.wirelength_change !== null ? `${(100 * fold.wirelength_change).toFixed(1)}%` : "—"} <span style={{ fontSize: 10, color: MUTED }}>estimate</span></span>
      </div>}
      <label style={{ fontSize: 13 }}>Gap between tiers (exaggerated) <input type="range" min={1} max={30} value={gap} onChange={(e) => setGap(+e.target.value)} /></label>
      <div ref={host} style={{ width: "100%", height: 520, borderRadius: 6, overflow: "hidden" }} />
      {fold && <ul style={{ fontSize: 12, color: INK, margin: 0, paddingLeft: 18 }}>{fold.assumptions.map((a) => <li key={a}>{a}</li>)}<li>{fold.cells.bottom.toLocaleString()} cells on the bottom tier, {fold.cells.top.toLocaleString()} on the top; {fold.nets.toLocaleString()} nets.</li></ul>}
    </div>
  );
}
