// 0.6.7: the 3D model of the machine (POST /api/model3d): one mesh per part, part toggles, transparent casing,
// a section view through x = 0, hover / click names with the volume, and the view buttons Fit, Iso, Front, Side, Top.
// 0.7.2: part groups (rotor, stator, casing, seals, bearings, nozzles; from the mesh entries' `group`) and an explode slider.
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { fmt, type Json } from "../api";

/** Layers in the order of the chips, with their names. */
const LAYERS: [string, string][] = [["CASING", "Casing"], ["VOLUTE", "Volutes"], ["NOZZLE", "Nozzles"], ["GEARBOX", "Gearbox"], ["GEAR", "Gears"],
  ["IMPELLER", "Impellers"], ["SHAFT", "Shafts"], ["BEARING", "Bearings"]];
const LAYER_NAME: Record<string, string> = Object.fromEntries(LAYERS);
/** Layers drawn see-through while "Transparent casing" is on. */
const SHELL = new Set(["CASING", "VOLUTE", "NOZZLE", "GEARBOX"]);
const SHELL_OPACITY = 0.35;

/** Part groups of the toggles: the backend's group (rotor, stator, casing, bearings_seals), with seals, bearings and nozzles apart. */
export const GROUPS: [string, string][] = [["rotor", "Rotor"], ["stator", "Stator"], ["casing", "Casing"], ["seals", "Seals"], ["bearings", "Bearings"], ["nozzles", "Nozzles"]];
const GROUP_NAME: Record<string, string> = Object.fromEntries(GROUPS);
export const groupOf = (m: Json): string => (m.layer === "NOZZLE" ? "nozzles" : m.group === "bearings_seals" ? (m.layer === "BEARING" ? "bearings" : "seals") : m.group ?? "casing");
/** Exploded view at full slider, in model radii (R) and lengths (L): [lift up (y) in R, axial spread about the middle (share of the
 *  part's distance from it), push to the nearer end in L]. The rotor stays; the casing lifts off, the stator and seals open up axially. */
const EXPLODE: Record<string, [number, number, number]> = {
  rotor: [0, 0, 0], casing: [1.5, 0.1, 0], nozzles: [2.1, 0.1, 0], stator: [0.6, 0.45, 0], seals: [-0.8, 0.35, 0], bearings: [0, 0, 0.3] };

export type ViewKind = "fit" | "iso" | "front" | "side" | "top";
type Opts = { hiddenGroups: Set<string>; hiddenParts: Set<string>; transparent: boolean; section: boolean; sel: string | null; explode: number };
type Viewer = { update: (o: Opts) => void; view: (k: ViewKind) => void; dispose: () => void };
type Callbacks = { hover: (name: string | null, x: number, y: number) => void; pick: (name: string | null) => void };

const rgb = (c: number[]) => `rgb(${c.map((v) => Math.round(255 * v)).join(",")})`;

function createViewer(el: HTMLDivElement, data: Json, cb: Callbacks, initial: Opts): Viewer {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setClearColor(0x000000, 0);
  renderer.localClippingEnabled = true;
  renderer.setSize(el.clientWidth, el.clientHeight);
  el.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(30, el.clientWidth / Math.max(1, el.clientHeight), 1, 1e6);
  scene.add(camera);
  scene.add(new THREE.HemisphereLight(0xf4f7fb, 0x5a6470, 1.5));
  const key = new THREE.DirectionalLight(0xffffff, 1.3);
  key.position.set(0.6, 1.0, 1.2);
  camera.add(key);                                         // the key light follows the view
  const fill = new THREE.DirectionalLight(0xffffff, 0.45);
  fill.position.set(-1, -0.4, 0.3);
  camera.add(fill);

  const plane = new THREE.Plane(new THREE.Vector3(-1, 0, 0), 0); // keeps x <= 0: the half x > 0 is cut away
  const group = new THREE.Group();
  scene.add(group);
  const meshes: THREE.Mesh[] = [];
  const edges: THREE.LineSegments[] = [];
  for (const m of data.mesh as Json[]) {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.Float32BufferAttribute(m.positions, 3));
    geo.setIndex(m.indices);
    // small faceted parts (boxes) get flat normals; solids of revolution and volute tubes keep shared vertices (smooth around)
    const g = m.positions.length <= 3 * 64 ? geo.toNonIndexed() : geo;
    if (g !== geo) geo.dispose();
    g.computeVertexNormals();
    g.computeBoundingSphere();
    const mat = new THREE.MeshStandardMaterial({ color: new THREE.Color(...(m.colour as [number, number, number])), metalness: 0.12, roughness: 0.62,
      side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 });
    const mesh = new THREE.Mesh(g, mat);
    mesh.userData = { name: m.name, layer: m.layer, group: groupOf(m), centre: g.boundingSphere!.center.clone() };
    group.add(mesh);
    meshes.push(mesh);
    const e = new THREE.LineSegments(new THREE.EdgesGeometry(g, 35), new THREE.LineBasicMaterial({ color: 0x1d2733, transparent: true, opacity: 0.45 }));
    e.userData = mesh.userData;
    mesh.add(e);
    edges.push(e);
  }

  // the model's middle and size, for the exploded view
  const all = new THREE.Box3();
  for (const m of meshes) all.expandByObject(m);
  const mid = all.getCenter(new THREE.Vector3()), size = all.getSize(new THREE.Vector3());
  const R = Math.max(size.x, size.y) / 2, L = size.z;
  const offset = (m: THREE.Mesh, t: number) => {
    const [up, spread, end] = EXPLODE[m.userData.group as string] ?? [0, 0, 0];
    const dz = (m.userData.centre as THREE.Vector3).z - mid.z;
    return new THREE.Vector3(0, up * R * t, (spread * dz + end * L * Math.sign(dz)) * t);
  };

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = false;
  controls.screenSpacePanning = true;
  let raf = 0;
  const render = () => { raf = 0; renderer.render(scene, camera); };
  const request = () => { if (!raf) raf = requestAnimationFrame(render); };
  controls.addEventListener("change", request);

  let opts = initial;
  const sphere = () => {
    const box = new THREE.Box3();
    for (const m of meshes) if (m.visible) box.expandByObject(m);
    if (box.isEmpty()) for (const m of meshes) box.expandByObject(m);
    return box.getBoundingSphere(new THREE.Sphere());
  };
  const place = (dir: THREE.Vector3, up = new THREE.Vector3(0, 1, 0)) => {
    const s = sphere();
    const r = Math.max(s.radius, 1);
    const half = THREE.MathUtils.degToRad(camera.fov / 2);
    const fitH = r / Math.sin(half), fitW = r / Math.sin(Math.atan(Math.tan(half) * camera.aspect));
    const d = 1.08 * Math.max(fitH, fitW);
    camera.up.copy(up);
    camera.position.copy(s.center).addScaledVector(dir.clone().normalize(), d);
    camera.near = Math.max(0.5, d / 200);
    camera.far = d * 20;
    camera.updateProjectionMatrix();
    controls.target.copy(s.center);
    controls.update();
    request();
  };
  const view = (k: ViewKind) => {
    if (k === "fit") place(camera.position.clone().sub(controls.target), camera.up.clone());
    else if (k === "iso") place(new THREE.Vector3(1, 0.8, 1.1));
    else if (k === "front") place(new THREE.Vector3(0, 0, 1));        // camera on +z, looking along -z
    else if (k === "side") place(new THREE.Vector3(1, 0, 0));
    else place(new THREE.Vector3(0, 1, 0), new THREE.Vector3(0, 0, -1));
  };

  const update = (o: Opts) => {
    opts = o;
    for (const m of meshes) {
      const { name, layer, group: gp } = m.userData;
      m.visible = !o.hiddenGroups.has(gp) && !o.hiddenParts.has(name);
      m.position.copy(offset(m, o.explode));
      const mat = m.material as THREE.MeshStandardMaterial;
      const see = o.transparent && SHELL.has(layer) && name !== o.sel;
      mat.transparent = see;
      mat.opacity = see ? SHELL_OPACITY : 1;
      mat.depthWrite = !see;
      mat.clippingPlanes = o.section ? [plane] : [];
      mat.emissive.setHex(name === o.sel ? 0x1a4a80 : 0x000000);
      m.renderOrder = see ? 1 : 0;
      const em = m.children[0] as THREE.LineSegments;
      (em.material as THREE.LineBasicMaterial).clippingPlanes = o.section ? [plane] : [];
      (em.material as THREE.LineBasicMaterial).opacity = see ? 0.18 : 0.45;
      mat.needsUpdate = true;
    }
    request();
  };

  // hover and click: the first opaque part under the pointer, else the first see-through one; the cut-away half does not count
  const ray = new THREE.Raycaster();
  const ndc = new THREE.Vector2();
  const hit = (ev: PointerEvent): string | null => {
    const r = renderer.domElement.getBoundingClientRect();
    ndc.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, camera);
    const hits = ray.intersectObjects(meshes.filter((m) => m.visible), false).filter((h) => !opts.section || h.point.x <= 1e-3);
    const solid = hits.find((h) => !(h.object as THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial>).material.transparent);
    return ((solid ?? hits[0])?.object.userData.name as string) ?? null;
  };
  let pending: PointerEvent | null = null, hoverRaf = 0;
  const onMove = (ev: PointerEvent) => {
    if (ev.buttons) { cb.hover(null, 0, 0); return; }
    pending = ev;
    if (!hoverRaf) hoverRaf = requestAnimationFrame(() => {
      hoverRaf = 0;
      if (!pending) return;
      const r = el.getBoundingClientRect();
      cb.hover(hit(pending), pending.clientX - r.left, pending.clientY - r.top);
    });
  };
  const onLeave = () => { pending = null; cb.hover(null, 0, 0); };
  let down: [number, number] | null = null;
  const onDown = (ev: PointerEvent) => { down = [ev.clientX, ev.clientY]; };
  const onUp = (ev: PointerEvent) => {
    if (down && Math.hypot(ev.clientX - down[0], ev.clientY - down[1]) < 4 && ev.button === 0) cb.pick(hit(ev));
    down = null;
  };
  const cv = renderer.domElement;
  cv.addEventListener("pointermove", onMove);
  cv.addEventListener("pointerleave", onLeave);
  cv.addEventListener("pointerdown", onDown);
  cv.addEventListener("pointerup", onUp);

  const ro = new ResizeObserver(() => {
    const w = el.clientWidth, h = el.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    request();
  });
  ro.observe(el);

  update(initial);
  view("iso");

  return {
    update, view,
    dispose: () => {
      ro.disconnect();
      if (raf) cancelAnimationFrame(raf);
      if (hoverRaf) cancelAnimationFrame(hoverRaf);
      cv.removeEventListener("pointermove", onMove);
      cv.removeEventListener("pointerleave", onLeave);
      cv.removeEventListener("pointerdown", onDown);
      cv.removeEventListener("pointerup", onUp);
      controls.dispose();
      for (const m of meshes) { m.geometry.dispose(); (m.material as THREE.Material).dispose(); }
      for (const e of edges) { e.geometry.dispose(); (e.material as THREE.Material).dispose(); }
      renderer.dispose();
      renderer.forceContextLoss();
      cv.remove();
    },
  };
}

/** The 3D model viewer with its toolbar, label and parts list. `data` is the /api/model3d response. */
export function MachineModel3D({ data, note }: { data: Json; note?: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const viewer = useRef<Viewer | null>(null);
  const [hiddenGroups, setHiddenGroups] = useState<Set<string>>(new Set());
  const [explode, setExplode] = useState(0);
  const [hiddenParts, setHiddenParts] = useState<Set<string>>(new Set());
  const [transparent, setTransparent] = useState(true);
  const [section, setSection] = useState(false);
  const [sel, setSel] = useState<string | null>(null);
  const [hover, setHover] = useState<{ name: string; x: number; y: number } | null>(null);
  const [failed, setFailed] = useState("");
  const opts: Opts = { hiddenGroups, hiddenParts, transparent, section, sel, explode };
  const optsRef = useRef(opts);
  optsRef.current = opts;

  const parts: Json[] = data.parts ?? [];
  const byName = useMemo(() => Object.fromEntries(parts.map((p) => [p.name, p])), [parts]);
  const groupOfPart = useMemo(() => Object.fromEntries((data.mesh as Json[]).map((m) => [m.name, groupOf(m)])), [data]);
  const colour = useMemo(() => {
    const c: Record<string, number[]> = {};
    for (const m of data.mesh as Json[]) c[groupOf(m)] ??= m.colour;
    return c;
  }, [data]);
  const groups = GROUPS.filter(([g]) => colour[g]);
  const extra = Object.keys(colour).filter((g) => !GROUP_NAME[g]);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    setSel(null); setHover(null);
    let v: Viewer;
    try {
      v = createViewer(el, data, {
        hover: (name, x, y) => setHover(name ? { name, x, y } : null),
        pick: (name) => setSel((s) => (name && name !== s ? name : null)),
      }, { ...optsRef.current, sel: null });
    } catch (e) {
      setFailed((e as Error).message || "WebGL is not available");
      return;
    }
    setFailed("");
    viewer.current = v;
    return () => { v.dispose(); viewer.current = null; };
  }, [data]);
  useEffect(() => { viewer.current?.update(opts); }, [hiddenGroups, hiddenParts, transparent, section, sel]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { viewer.current?.update(opts); viewer.current?.view("fit"); }, [explode]); // eslint-disable-line react-hooks/exhaustive-deps

  const flip = (set: (f: (s: Set<string>) => Set<string>) => void, k: string) =>
    set((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  const label = (name: string) => {
    const p = byName[name];
    return p ? <><b>{p.name}</b> · {GROUP_NAME[groupOfPart[name]] ?? LAYER_NAME[p.layer] ?? p.layer} · {fmt(p.volume_cm3, 0)} cm³</> : name;
  };
  const shown = parts.filter((p) => !hiddenParts.has(p.name)).length;

  return <div className="m3d" data-testid="m3d">
    <div className="m3d-tools">
      <div className="m3d-layers" role="group" aria-label="Part groups">
        {[...groups, ...extra.map((g) => [g, g] as [string, string])].map(([g, n]) => {
          const on = !hiddenGroups.has(g);
          return <label key={g} className={`geo-layer m3d-chip ${on ? "" : "off"}`}>
            <input type="checkbox" checked={on} onChange={() => flip(setHiddenGroups, g)} data-testid={`m3d-group-${g}`} />
            <i className="m3d-sw" style={{ background: rgb(colour[g]), opacity: transparent && (g === "casing" || g === "nozzles") ? 0.55 : 1 }} aria-hidden="true" />{n}</label>;
        })}
      </div>
      <div className="m3d-switches">
        <label className="m3d-switch"><input type="checkbox" checked={transparent} onChange={(e) => setTransparent(e.target.checked)} data-testid="m3d-transparent" />
          Transparent casing</label>
        <label className="m3d-switch"><input type="checkbox" checked={section} onChange={(e) => setSection(e.target.checked)} data-testid="m3d-section" />
          Section view</label>
        <label className="m3d-switch m3d-explode" title="Pull the part groups apart: the casing lifts off, the stator and seals open up along the shaft">
          Explode<input type="range" min="0" max="100" step="5" value={Math.round(explode * 100)} onChange={(e) => setExplode(Number(e.target.value) / 100)}
            data-testid="m3d-explode" aria-label="Explode" /><span className="mono small">{Math.round(explode * 100)} %</span></label>
      </div>
    </div>
    <div className="m3d-box" ref={box} data-testid="m3d-canvas">
      {failed && <p className="m3d-fail status attention">! The 3D view could not start ({failed}). The STEP and STL downloads still work.</p>}
      {hover && <span className="m3d-tip" style={{ left: hover.x + 14, top: hover.y + 12 }} role="status">{label(hover.name)}</span>}
      {sel && <span className="m3d-sel" data-testid="m3d-selected">Selected: {label(sel)} <button className="dw-link" onClick={() => setSel(null)}>clear</button></span>}
      <span className="m3d-views">
        {([["fit", "Fit"], ["iso", "Iso"], ["front", "Front"], ["side", "Side"], ["top", "Top"]] as [ViewKind, string][]).map(([k, n]) =>
          <button key={k} className="btn" onClick={() => viewer.current?.view(k)} data-testid={`m3d-view-${k}`}
            title={k === "front" ? "Look along the shaft (−z)" : k === "side" ? "Look across the shaft (−x)" : k === "top" ? "Look down (−y)" : undefined}>{n}</button>)}
      </span>
      {section && <span className="m3d-badge">Section x = 0 · the half x &gt; 0 is cut away</span>}
    </div>
    <p className="muted m3d-hint">Drag to turn, right-drag or Shift-drag to move, scroll to zoom. Point at a part for its name and volume; click to select it.
      z runs along the {data.machine_type === "integrally_geared" ? "bull gear axis" : "shaft"} (mm), y up.</p>
    {note}
    <details className="m3d-parts" open>
      <summary>Parts <span className="muted">({shown} of {parts.length} shown)</span></summary>
      <div className="row" style={{ margin: "6px 0" }}>
        <button className="btn" onClick={() => setHiddenParts(new Set())} disabled={!hiddenParts.size}>Show all parts</button>
      </div>
      <div className="scroll m3d-plist"><table className="t" data-testid="m3d-parts">
        <thead><tr><th>Show</th><th>Part</th><th>Group</th><th className="n">Volume cm³</th></tr></thead>
        <tbody>{parts.map((p) => <tr key={p.name} className={p.name === sel ? "m3d-on" : ""}>
          <td><input type="checkbox" checked={!hiddenParts.has(p.name)} onChange={() => flip(setHiddenParts, p.name)} aria-label={`Show ${p.name}`} /></td>
          <td><button className="dw-link" onClick={() => setSel((s) => (s === p.name ? null : p.name))}>{p.name}</button></td>
          <td>{GROUP_NAME[groupOfPart[p.name]] ?? LAYER_NAME[p.layer] ?? p.layer}{hiddenGroups.has(groupOfPart[p.name]) && <span className="muted"> (group hidden)</span>}</td>
          <td className="n">{fmt(p.volume_cm3, 0)}</td></tr>)}</tbody></table></div>
    </details>
  </div>;
}
