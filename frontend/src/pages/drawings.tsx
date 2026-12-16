// 0.6.3: the Drawings & 3D model page – the geometry model of the machine (results.geometry): cross-section, dimensions and
// masses, inputs, checks and the calculation steps. 0.6.4: the drawing set (DXF / DWG / PDF) and title blocks, in drawingset.tsx.
// 0.7.3: built with the page kit – the geometry inputs beside the cross-section, the drawing set with its sheet list and settings in the
// inputs column, the 3D model, dimensions and masses as result tables; the geometry checks in the check bar.
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { api, download3d, fmt, type Json } from "../api";
import { Register } from "../components/Calc";
import { safeName, saveBlob } from "../files";
import { AnalysisBanner, ProvisionalBanner } from "../workflow";
import { DrawingSet, TitleBlock } from "./drawingset";
import { checksFor, Trace, useAskedTab, type Ctx } from "./common";
import { CheckBar, EmptyState, Field, Fold, InputsPanel, KitPage, KpiStrip, markOf, PageHeader, Panel, ResultTable, Skeleton, SplitLayout, kfmt, usePageTab } from "../kit/kit";
import { KvTable, StatusMark } from "./kc3";

const MachineModel3D = lazy(() => import("../components/MachineModel3D").then((m) => ({ default: m.MachineModel3D })));

// ------------------------------------------------------------------ words
export const CASING_WORD: Record<string, string> = { barrel: "Barrel (radially split)", horizontal_split: "Horizontally split" };
const ARRANGEMENT_WORD: Record<string, string> = { in_line: "In-line", back_to_back: "Back-to-back", double_flow: "Double flow", side_stream: "Side stream" };
const arrangementWord = (a: string) => ARRANGEMENT_WORD[a] ?? String(a ?? "").replace(/_/g, " ").replace(/^./, (x) => x.toUpperCase());
const cap = (s: string) => String(s ?? "").replace(/^./, (x) => x.toUpperCase());
/** 0.6.5 machine types. */
export const MACHINE_WORD: Record<string, string> = { between_bearing: "Between-bearing", overhung: "Overhung", integrally_geared: "Integrally geared" };
const MACHINE_OPTIONS: [string, string, string][] = [
  ["between_bearing", "Between-bearing – in-line or back-to-back", "Impellers on one shaft between two bearings, in one casing: the usual multistage process machine"],
  ["overhung", "Overhung – single stage", "One impeller on the shaft end, axial suction and a volute discharge; bearings and thrust on the drive side"],
  ["integrally_geared", "Integrally geared", "A bull gear drives up to four pinions, each with one or two impellers in volutes, every pinion at its own speed"]];
const machineOf = (g: Json) => (g?.machine_type ?? "between_bearing") as string;
/** The casing as text: the between-bearing types as words, the other machine types as the results give it. */
export const casingText = (t: string) => (CASING_WORD[t] ? `${CASING_WORD[t]} casing` : cap(t));

/** Layers in drawing order (back to front), with the name shown in the legend. */
const LAYERS: [string, string][] = [["CASING", "Casing"], ["PASSAGE", "Diffusers & return channels"], ["IMPELLER", "Impellers"],
  ["SHAFT", "Shaft"], ["SEAL", "Seals"], ["BEARING", "Journal bearings"], ["NOZZLE", "Nozzles"], ["CENTRE", "Centre line"]];
const LAYER_NAME = Object.fromEntries(LAYERS);
const layerName = (l: string, g: Json) => (l === "PASSAGE" && machineOf(g) !== "between_bearing" ? "Diffusers & volutes" : LAYER_NAME[l] ?? l);
const LAYER_ORDER = Object.fromEntries(LAYERS.map(([l], i) => [l, i]));
const FILL: Record<string, number> = { CASING: 0.18, IMPELLER: 0.3, SHAFT: 0.28, SEAL: 0.35, BEARING: 0.35, NOZZLE: 0.22 };
/** Colours for the downloaded SVG (white paper); the page itself uses the CSS variables --geo-*. */
const PAPER: Record<string, string> = { CASING: "#5f6f80", PASSAGE: "#0e8a91", IMPELLER: "#0b5cad", SHAFT: "#3d4c5c", SEAL: "#b7791f",
  BEARING: "#8a5cc2", NOZZLE: "#c2414b", CENTRE: "#5b6878" };


export { geometryDot } from "./geodot";

// ------------------------------------------------------------------ section model
type Shape = { key: number; layer: string; closed: boolean; label: string; upper: boolean; lower: boolean; pts: number[][] };
type View = { x: number; y: number; w: number; h: number };
type Model = { shapes: Shape[]; fit: View; z0: number; z1: number; yBottom: number; layers: string[] };

const pathOf = (pts: number[][], closed: boolean, sign: number) =>
  pts.map(([z, r], i) => `${i ? "L" : "M"}${z.toFixed(1)},${(sign * r).toFixed(1)}`).join("") + (closed ? "Z" : "");

/** Shapes of the outline with their hover names; upper half drawn at y = -r, lower half at y = +r. Nozzles are drawn on the side
 *  they point to (top unless the orientation says bottom). */
function buildModel(g: Json): Model {
  const nozzles: Json[] = g.nozzles ?? [];
  let nz = 0;
  const last: Record<string, string> = {};
  const shapes: Shape[] = (g.outline as Json[]).map((s, key) => {
    let label = s.label || last[s.layer] || LAYER_NAME[s.layer] || cap(String(s.layer).toLowerCase());
    if (s.label && (s.layer === "IMPELLER" || s.layer === "PASSAGE")) last[s.layer] = s.label;
    if (s.layer === "PASSAGE") label = cap(label);
    let upper = true, lower = s.layer !== "CENTRE";
    if (s.layer === "NOZZLE") {
      const down = /bottom|down/i.test(nozzles[nz++]?.orientation ?? "");
      upper = !down; lower = down;
    }
    return { key, layer: s.layer, closed: !!s.closed, label, upper, lower, pts: s.pts };
  }).sort((a, b) => (LAYER_ORDER[a.layer] ?? 99) - (LAYER_ORDER[b.layer] ?? 99) || a.key - b.key);
  let z0 = Infinity, z1 = -Infinity, top = 0, bottom = 0;
  for (const s of shapes) for (const [z, r] of s.pts) {
    z0 = Math.min(z0, z); z1 = Math.max(z1, z);
    if (s.upper) top = Math.max(top, r);
    if (s.lower) bottom = Math.max(bottom, r);
  }
  const W = z1 - z0;
  const pad = 0.03 * W;
  const yBottom = bottom + 0.05 * W;               // the z ruler
  const fit = { x: z0 - pad, y: -top - 0.1 * W, w: W + 2 * pad, h: top + yBottom + 0.1 * W + 0.04 * W };
  const layers = LAYERS.map(([l]) => l).filter((l) => shapes.some((s) => s.layer === l));
  return { shapes, fit, z0, z1, yBottom, layers };
}

/** Tick step of the z ruler for a drawing of the given length (mm). */
const tickStep = (w: number) => [50, 100, 200, 250, 500, 1000, 2000].find((s) => w / s <= 12) ?? 5000;
const nozzleLabelPos = (s: Shape): [number, number] => {
  const zs = s.pts.map((p) => p[0]), rs = s.pts.map((p) => p[1]);
  return [(Math.min(...zs) + Math.max(...zs)) / 2, Math.max(...rs)];
};
/** Nozzle labels as [shape, z, y, yNozzle]: on one line above the highest nozzle (below the lowest for nozzles pointing down), moved one
 *  line further out where a label would overlap its neighbour. */
function nozzleLabels(m: Model, fs: number): [Shape, number, number, number][] {
  const noz = m.shapes.filter((s) => s.layer === "NOZZLE").map((s) => [s, ...nozzleLabelPos(s)] as [Shape, number, number]);
  const top = Math.max(0, ...noz.filter(([s]) => s.upper).map((n) => n[2])), bot = Math.max(0, ...noz.filter(([s]) => !s.upper).map((n) => n[2]));
  const placed: { side: boolean; a: number; b: number; level: number }[] = [];
  return noz.sort((x, y) => x[1] - y[1]).map(([s, z, r]) => {
    const half = 0.29 * fs * s.label.length + 0.3 * fs;
    let level = 0;
    while (placed.some((p) => p.side === s.upper && p.level === level && p.a < z + half && z - half < p.b)) level++;
    placed.push({ side: s.upper, a: z - half, b: z + half, level });
    const off = (0.7 + 1.3 * level) * fs;
    return [s, z, s.upper ? -top - off : bot + off + 0.8 * fs, s.upper ? -r : r];
  });
}

/** The cross-section as a standalone SVG file (white paper, fixed colours). */
function exportSvg(m: Model, g: Json, hidden: Set<string>, title: string): string {
  const v = m.fit;
  const px = 1600;
  const k = v.w / px;                                  // mm per px
  const fs = 13 * k, sw = 1.2 * k;
  const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  const out: string[] = [];
  for (const s of m.shapes) {
    if (hidden.has(s.layer)) continue;
    const c = PAPER[s.layer] ?? "#333";
    const fill = s.closed && FILL[s.layer] ? `fill="${c}" fill-opacity="${FILL[s.layer]}"` : `fill="none"`;
    const dash = s.layer === "CENTRE" ? ` stroke-dasharray="${(14 * k).toFixed(1)} ${(5 * k).toFixed(1)} ${(3 * k).toFixed(1)} ${(5 * k).toFixed(1)}"` : "";
    for (const [on, sign] of [[s.upper, -1], [s.lower, 1]] as [boolean, number][]) {
      if (on) out.push(`<path d="${pathOf(s.pts, s.closed, sign)}" stroke="${c}" stroke-width="${sw.toFixed(2)}" ${fill}${dash}><title>${esc(s.label)}</title></path>`);
    }
  }
  if (!hidden.has("NOZZLE")) for (const [s, z, y, yn] of nozzleLabels(m, fs)) {
    if (Math.abs(y - yn) > 1.5 * fs) out.push(`<line x1="${z.toFixed(1)}" y1="${(y + (y < yn ? 0.3 : -1) * fs).toFixed(1)}" x2="${z.toFixed(1)}" y2="${yn.toFixed(1)}" stroke="#5b6878" stroke-width="${(0.6 * k).toFixed(2)}" stroke-dasharray="${(2 * k).toFixed(1)} ${(2 * k).toFixed(1)}"/>`);
    out.push(`<text x="${z.toFixed(1)}" y="${y.toFixed(1)}" font-size="${fs.toFixed(1)}" text-anchor="middle" fill="#0c1a2b">${esc(s.label)}</text>`);
  }
  const step = tickStep(m.z1 - m.z0);
  const y = m.yBottom;
  out.push(`<line x1="${m.z0}" y1="${y}" x2="${m.z1}" y2="${y}" stroke="#5b6878" stroke-width="${sw}"/>`);
  for (let t = Math.ceil(m.z0 / step) * step; t <= m.z1; t += step) {
    out.push(`<line x1="${t}" y1="${y}" x2="${t}" y2="${y + 0.6 * fs}" stroke="#5b6878" stroke-width="${sw}"/>`);
    out.push(`<text x="${t}" y="${y + 1.8 * fs}" font-size="${fs * 0.9}" text-anchor="middle" fill="#5b6878">${t}</text>`);
  }
  out.push(`<text x="${v.x + fs}" y="${v.y + 1.6 * fs}" font-size="${fs * 1.15}" fill="#0c1a2b">${esc(title)}</text>`);
  out.push(`<text x="${v.x + fs}" y="${v.y + v.h - 0.8 * fs}" font-size="${fs * 0.9}" fill="#5b6878">z along the shaft from the coupling end (mm) · ${esc(
    `${arrangementWord(g.arrangement)} · ${casingText(g.casing?.type)}`)} · preliminary geometry, not a vendor drawing</text>`);
  const vb = `${v.x.toFixed(1)} ${v.y.toFixed(1)} ${v.w.toFixed(1)} ${v.h.toFixed(1)}`;
  return `<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" viewBox="${vb}" width="${px}" height="${Math.round(px * v.h / v.w)}" ` +
    `font-family="IBM Plex Sans, Segoe UI, Arial, sans-serif" stroke-linejoin="round">\n<rect x="${v.x}" y="${v.y}" width="${v.w}" height="${v.h}" fill="#fff"/>\n${out.join("\n")}\n</svg>\n`;
}

// ------------------------------------------------------------------ cross-section view
function CrossSection({ g, hidden, toggle, ends, zText }: { g: Json; hidden: Set<string>; toggle: (l: string) => void; ends: [string, string]; zText: string }) {
  const m = useMemo(() => buildModel(g), [g]);
  const [view, setView] = useState<View | null>(null);
  const [hover, setHover] = useState<Shape | null>(null);
  const [pxW, setPxW] = useState(1000);
  const box = useRef<HTMLDivElement>(null);
  const svg = useRef<SVGSVGElement>(null);
  const drag = useRef<{ x: number; y: number; v: View; moved: boolean } | null>(null);
  const v = view ?? m.fit;
  useEffect(() => { setView(null); }, [m]);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setPxW(Math.max(200, el.clientWidth)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const pxH = Math.min(pxW * m.fit.h / m.fit.w, Math.max(320, window.innerHeight * 0.56));
  // user units per screen pixel (preserveAspectRatio "meet")
  const k = Math.max(v.w / pxW, v.h / pxH);
  const toUser = (cx: number, cy: number) => {
    const ctm = svg.current?.getScreenCTM();
    if (!ctm) return { x: v.x + v.w / 2, y: v.y + v.h / 2 };
    const p = new DOMPoint(cx, cy).matrixTransform(ctm.inverse());
    return { x: p.x, y: p.y };
  };
  const vRef = useRef(v);
  vRef.current = v;
  useEffect(() => {
    const el = svg.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      const cur = vRef.current;
      const f = Math.exp(Math.sign(e.deltaY) * Math.min(Math.abs(e.deltaY), 120) / 120 * 0.18);
      const w = Math.min(Math.max(cur.w * f, m.fit.w / 40), m.fit.w * 2);
      const r = w / cur.w;
      const ctm = el.getScreenCTM();
      const p = ctm ? new DOMPoint(e.clientX, e.clientY).matrixTransform(ctm.inverse()) : { x: cur.x + cur.w / 2, y: cur.y + cur.h / 2 };
      setView({ x: p.x - (p.x - cur.x) * r, y: p.y - (p.y - cur.y) * r, w, h: cur.h * r });
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, [m]);
  const zoom = (f: number) => setView({ x: v.x + v.w * (1 - f) / 2, y: v.y + v.h * (1 - f) / 2, w: v.w * f, h: v.h * f });

  const fs = 12.5 * k;
  const sw = 1.3;
  const step = tickStep(m.z1 - m.z0);
  const ticks: number[] = [];
  for (let t = Math.ceil(m.z0 / step) * step; t <= m.z1; t += step) ticks.push(t);
  const nozzleCount = (g.nozzles ?? []).length;
  return (
    <div className="geo-wrap">
      <div className="kc3tools" style={{ marginBottom: 8, alignItems: "flex-start" }}>
        <div className="kc3layers" role="group" aria-label="Layers" style={{ flex: 1 }}>
          {m.layers.map((l) => <button key={l} className={hidden.has(l) ? "off" : ""} aria-pressed={!hidden.has(l)} onClick={() => toggle(l)}
            title={hidden.has(l) ? "Hidden: click to show" : "Shown: click to hide"}>
            <i className={`geo-sw ${l}`} aria-hidden="true" />{layerName(l, g)}</button>)}
        </div>
        <span className="kc3tools">
          <button className="kbtn" onClick={() => zoom(1 / 1.4)} aria-label="Zoom in">+</button>
          <button className="kbtn" onClick={() => zoom(1.4)} aria-label="Zoom out">−</button>
          <button className="kbtn" onClick={() => setView(null)} disabled={!view}>FIT</button>
        </span>
      </div>
      <div ref={box} className="geo-box" style={{ height: pxH }}>
        <svg ref={svg} className="geo-svg" data-testid="geo-section" viewBox={`${v.x} ${v.y} ${v.w} ${v.h}`} width="100%" height={pxH}
          preserveAspectRatio="xMidYMid meet" role="img" aria-label="Cross-section of the machine, upper and lower half"
          onPointerDown={(e) => { (e.target as Element).setPointerCapture?.(e.pointerId); drag.current = { x: e.clientX, y: e.clientY, v, moved: false }; }}
          onPointerMove={(e) => {
            const d = drag.current;
            if (!d) return;
            const dx = e.clientX - d.x, dy = e.clientY - d.y;
            if (!d.moved && Math.hypot(dx, dy) < 3) return;
            d.moved = true;
            setView({ ...d.v, x: d.v.x - dx * k, y: d.v.y - dy * k });
          }}
          onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }}
          onDoubleClick={(e) => { const p = toUser(e.clientX, e.clientY); setView({ x: p.x - v.w / 4, y: p.y - v.h / 4, w: v.w / 2, h: v.h / 2 }); }}>
          {m.shapes.filter((s) => !hidden.has(s.layer)).map((s) => {
            const on = hover?.key === s.key;
            const fill = s.closed && FILL[s.layer] ? `var(--geo-${s.layer.toLowerCase()})` : "none";
            const style = { stroke: `var(--geo-${s.layer.toLowerCase()})`, fill, fillOpacity: on ? Math.min(0.6, (FILL[s.layer] ?? 0) + 0.25) : FILL[s.layer] ?? 0 };
            const dash = s.layer === "CENTRE" ? `${14 * k} ${5 * k} ${3 * k} ${5 * k}` : undefined;
            return [[s.upper, -1], [s.lower, 1]].filter(([o]) => o).map(([, sign]) => {
              const d = pathOf(s.pts, s.closed, sign as number);
              return <g key={`${s.key}:${sign}`} className="geo-shape" onPointerEnter={() => setHover(s)} onPointerLeave={() => setHover((h) => (h?.key === s.key ? null : h))}>
                <path d={d} style={style} strokeWidth={on ? sw * 2 : sw} vectorEffect="non-scaling-stroke" strokeDasharray={dash} strokeLinejoin="round" />
                {!s.closed && s.layer !== "CENTRE" && <path d={d} className="geo-hit" strokeWidth={9} vectorEffect="non-scaling-stroke" />}
                <title>{s.label}</title>
              </g>;
            });
          })}
          {!hidden.has("NOZZLE") && nozzleLabels(m, fs).map(([s, z, y, yn]) => <g key={`n${s.key}`}>
            {Math.abs(y - yn) > 1.5 * fs && <line className="geo-leader" strokeDasharray={`${3 * k} ${3 * k}`} x1={z} y1={y + (y < yn ? 0.3 : -1) * fs} x2={z} y2={yn} vectorEffect="non-scaling-stroke" />}
            <text className="geo-label" x={z} y={y} fontSize={fs} textAnchor="middle">{s.label}</text></g>)}
          <g className="geo-ruler">
            <line x1={m.z0} y1={m.yBottom} x2={m.z1} y2={m.yBottom} strokeWidth={1} vectorEffect="non-scaling-stroke" />
            {ticks.map((t) => <g key={t}><line x1={t} y1={m.yBottom} x2={t} y2={m.yBottom + 0.6 * fs} strokeWidth={1} vectorEffect="non-scaling-stroke" />
              <text x={t} y={m.yBottom + 1.8 * fs} fontSize={fs * 0.92} textAnchor="middle">{t}</text></g>)}
            <text x={m.z0} y={m.yBottom - 0.5 * fs} fontSize={fs * 0.92}>{ends[0]}</text>
            <text x={m.z1} y={m.yBottom - 0.5 * fs} fontSize={fs * 0.92} textAnchor="end">{ends[1]}</text>
          </g>
        </svg>
      </div>
      <p className="kc3hover" aria-live="polite">
        {hover ? <><b>{hover.label}</b> <span className="muted">· {layerName(hover.layer, g)}</span></>
          : <span className="muted">Point at a part to see its name. Scroll to zoom, drag to move, double-click to zoom in, Fit to see the whole {machineOf(g) === "integrally_geared" ? "pinion" : "machine"}.</span>}
      </p>
      <p className="kc3note" style={{ marginTop: 2 }}>Full section: upper half as calculated, lower half mirrored about the shaft centre line. {zText}; ruler in mm.
        {" "}{nozzleCount} nozzle{nozzleCount === 1 ? "" : "s"}, drawn on the side they point to.</p>
    </div>
  );
}

// ------------------------------------------------------------------ inputs
type GField = { key: string; label: string; unit: string; auto?: (g: Json) => number | undefined; nd?: number; hint?: string; bbOnly?: boolean };
const FIELDS: GField[] = [
  { key: "diffuser_ratio", label: "Diffuser ratio D3/D2", unit: "-", nd: 2, hint: "1.4–1.8 is usual for vaneless diffusers" },
  { key: "design_pressure_bara", label: "Design pressure", unit: "bar(a)", auto: (g) => g.casing.design_pressure_bara, nd: 1, hint: "Automatic: 1.1 × the highest of settle-out and every case's discharge pressure" },
  { key: "design_temperature_c", label: "Design temperature", unit: "°C", auto: (g) => g.casing.design_temperature_c, nd: 0, hint: "Automatic: highest discharge temperature + 15 °C" },
  { key: "casing_id_mm", label: "Casing bore", unit: "mm", auto: (g) => g.casing.required_bore_mm, nd: 0, hint: "Automatic: largest stator diameter + 2 × 10 mm gap", bbOnly: true },
  { key: "casing_length_mm", label: "Casing length", unit: "mm", auto: (g) => g.casing.length_mm, nd: 0, hint: "Automatic: from the rotor (seal to seal plus end covers)", bbOnly: true },
  { key: "corrosion_allowance_mm", label: "Corrosion allowance", unit: "mm", nd: 1 },
  { key: "weld_efficiency", label: "Weld joint efficiency", unit: "-", nd: 2, hint: "1.0 for a forged or fully radiographed shell" },
  { key: "suction_nozzle_velocity_m_s", label: "Suction nozzle velocity", unit: "m/s", nd: 0, hint: "Target: sizes the nozzle" },
  { key: "discharge_nozzle_velocity_m_s", label: "Discharge nozzle velocity", unit: "m/s", nd: 0, hint: "Target: sizes the nozzle" },
  { key: "volute_velocity_m_s", label: "Collector velocity", unit: "m/s", nd: 0, hint: "Target in the discharge collector (volute throat)" },
];

/** The geometry inputs (project.geometry) in fold groups: machine type, then casing, stator or volutes and nozzles. Blank = automatic. */
function GeometryInputs({ c, g }: { c: Ctx; g: Json | null }) {
  const def: Json = c.schema?.$defs?.GeometryInputs?.properties ?? {};
  const defaults: Json = Object.fromEntries(Object.entries(def).map(([k, p]) => [k, (p as Json).default ?? null]));
  const val: Json = { ...defaults, ...(c.project.geometry ?? {}) };
  const set = (patch: Json) => c.setProject({ ...c.project, geometry: { ...val, ...patch } });
  const lim = (p: Json) => p?.anyOf?.find((q: Json) => q.type !== "null") ?? p ?? {};
  const range = (k: string): [number, number] | undefined => { const p = lim(def[k]); const lo = p.minimum ?? p.exclusiveMinimum, hi = p.maximum ?? p.exclusiveMaximum;
    return lo !== undefined || hi !== undefined ? [lo ?? -1e12, hi ?? 1e12] : undefined; };
  const nullable = (k: string) => !!def[k]?.anyOf?.some((p: Json) => p.type === "null");
  // the machine type is a choice, not an automatic value: Reset keeps it
  const resettable = Object.keys(defaults).filter((k) => k !== "machine_type");
  const isAuto = resettable.every((k) => (val[k] ?? null) === (defaults[k] ?? null));
  const mt: string = val.machine_type ?? "between_bearing";
  const bb = mt === "between_bearing";
  const sameType = !!g && machineOf(g) === mt;   // results of the selected type (else the automatic values are not known yet)
  const autoType = g && sameType && bb ? (CASING_WORD[g.casing.type] ?? g.casing.type) : "";
  const train = c.project?.train ?? {};
  const motorRpm = 120 * (train.line_frequency_hz ?? 50) / (train.motor_poles ?? 2);
  const nImp: number = g?.stages?.length && machineOf(g) !== "overhung" ? g.stages.length : 0;
  const nSet = resettable.filter((k) => (val[k] ?? null) !== (defaults[k] ?? null)).length;
  return (
    <InputsPanel page="drawings">
      <Fold id="machine" title="Machine" help="c3-machine" meta={<span>{MACHINE_WORD[mt] ?? mt}</span>}>
        <Field label="Machine type" value={mt} options={MACHINE_OPTIONS.map(([v, l]) => [v, l])} onChange={(v) => set({ machine_type: v })} testid="geo-machine-type" />
        <p>{MACHINE_OPTIONS.find((o) => o[0] === mt)?.[2]}</p>
        {mt === "integrally_geared" && <>
          <Field label="Pinions" value={val.pinions ?? null} kind="int" unit="-" range={[1, 4]} nullable placeholder={`auto${nImp ? ` ${Math.min(4, Math.ceil(nImp / 2))}` : ""}`}
            hint="Blank: two impellers per pinion; at most two per pinion, so a smaller number is raised" onChange={(v) => set({ pinions: v })} />
          <Field label="Bull gear speed" value={val.bull_gear_rpm ?? null} unit="rpm" nd={0} range={[0, 1e6]} nullable placeholder={`auto ${fmt(sameType && g.gearbox ? g.gearbox.bull_gear_rpm : motorRpm, 0)}`}
            hint={`Blank: motor synchronous speed (${fmt(train.line_frequency_hz ?? 50, 0)} Hz, ${train.motor_poles ?? 2} poles)`} onChange={(v) => set({ bull_gear_rpm: v })} />
        </>}
        {!bb && <p>Rotordynamics, bearings and the mechanical checks still use the between-bearing rotor: for this machine type they are marked as not valid. The geometry and the drawings follow the type.</p>}
      </Fold>
      <Fold id="casing" title={<h4 className="kc3ft">Casing, {bb ? "stator" : "volutes"} and nozzles</h4>} help="c3-casing" meta={<span>{nSet ? `${nSet} set` : "automatic"}</span>}>
        {bb && <Field label="Casing type" value={val.casing_type ?? "auto"} options={[["auto", `Automatic${autoType ? ` (now: ${autoType})` : ""}`], ["barrel", "Barrel (radially split)"], ["horizontal_split", "Horizontally split"]]}
          hint="Automatic: barrel when the datasheet says radial split, above 70 bara, or hydrogen partial pressure above 13.8 bar" onChange={(v) => set({ casing_type: v })} />}
        {FIELDS.filter((f) => bb || !f.bbOnly).map((f) => {
          const v = val[f.key];
          const auto = g && sameType && f.auto ? f.auto(g) : undefined;
          const label = f.key === "volute_velocity_m_s" && !bb ? "Volute throat velocity" : f.label;
          const tooSmall = f.key === "casing_id_mm" && g && sameType && typeof v === "number" && v < g.casing.required_bore_mm;
          const ph = nullable(f.key) ? (auto !== undefined ? `auto ${fmt(auto, f.nd ?? 1)}` : "auto") : `default ${fmt(defaults[f.key], f.nd ?? 1)}`;
          return <Field key={f.key} label={label} value={v ?? null} unit={f.unit} nd={f.nd ?? 1} range={range(f.key)} nullable placeholder={ph} hint={f.hint}
            state={tooSmall ? "attention" : undefined} msg={tooSmall ? `Less than the stator needs (${fmt(g.casing.required_bore_mm, 0)} mm).` : undefined}
            onChange={(x) => set({ [f.key]: x === null ? (nullable(f.key) ? null : defaults[f.key]) : x })} />;
        })}
        <div className="kc3acts"><button className="kbtn" disabled={isAuto} onClick={() => c.setProject({ ...c.project, geometry: { ...defaults, machine_type: mt } })}>RESET TO AUTOMATIC</button>
          <span className="hint">{c.stale ? "Inputs changed: run again to update the drawing." : "Blank fields take the automatic value."}</span></div>
      </Fold>
    </InputsPanel>
  );
}

// ------------------------------------------------------------------ 3D model tab (0.6.7)
/** Models by the results they were made for: a new run gives a new results object and so a new model. */
const models = new WeakMap<object, Json>();

function Model3DTab({ c }: { c: Ctx }) {
  const res: Json = c.results;
  const [data, setData] = useState<Json | null>(() => models.get(res) ?? null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState<{ text: string; error?: boolean } | null>(null);
  const proj = useRef(c.project);
  proj.current = c.project;
  useEffect(() => {
    const hit = models.get(res);
    if (hit) { setData(hit); setErr(""); setLoading(false); return; }
    setLoading(true); setErr("");
    const ac = new AbortController();
    api.model3d(proj.current, ac.signal).then((d: Json) => { models.set(res, d); setData(d); setLoading(false); })
      .catch((e) => { if (!ac.signal.aborted) { setErr((e as Error).message); setLoading(false); } });
    return () => ac.abort();
  }, [res]);
  const go = async (f: "step" | "stl") => {
    setBusy(f); setMsg(null);
    try { setMsg({ text: `Saved ${await download3d(f, c.project)}` }); }
    catch (e) { setMsg({ text: (e as Error).message, error: true }); }
    finally { setBusy(""); }
  };
  const nParts = data?.parts?.length ?? 0;
  const note = <p className="kc3note m3d-note">STEP: an AP214 assembly with one named, coloured solid per part, in mm – it opens in SolidWorks, Inventor, Creo,
    NX or FreeCAD. STL: one triangle mesh, for viewers, 3D printing and meshing. Preliminary geometry, not the vendor's detailed design.</p>;
  return <div className="kscroll">
    <Panel title="3D model" sub={data ? <span data-testid="m3d-caption"><b>{MACHINE_WORD[data.machine_type] ?? cap(data.machine_type)}</b> · {nParts} parts · millimetres</span> : "Built from the geometry model"}
      tools={<span className="kc3tools" data-testid="m3d-export">
        <button className="kbtn pri" disabled={!!busy} onClick={() => go("step")} data-testid="m3d-step">{busy === "step" ? "PREPARING…" : "STEP (3D CAD)"}</button>
        <button className="kbtn" disabled={!!busy} onClick={() => go("stl")} data-testid="m3d-stl">{busy === "stl" ? "PREPARING…" : "STL (MESH)"}</button></span>}>
      <div className="kc3m3d">
        {msg && <p className={`kc3msg ${msg.error ? "bad" : ""}`} role={msg.error ? "alert" : "status"} data-testid="m3d-msg">{msg.error ? "× " : ""}{msg.text}</p>}
        {c.stale && <p className="kc3msg">▲ The inputs changed since the last run: the model shows the last run; the downloads use the current inputs.</p>}
        {err ? <><p className="kc3msg bad" role="alert">× The 3D model could not be built: {err}</p>{note}</>
          : !data ? <><Skeleton caption="Building the 3D model…" rows={2} />{note}</>
            : <>{loading && <div className="kc3busy"><i className="kspin" />Updating the 3D model…</div>}
              <Suspense fallback={<Skeleton caption="Loading the 3D view…" rows={2} />}><MachineModel3D data={data} note={note} /></Suspense></>}
      </div>
    </Panel>
  </div>;
}

function velocityWord(n: Json) {
  if (n.velocity_m_s <= n.target_m_s * 1.0001) return "At or below target";
  if (n.velocity_m_s <= 1.15 * n.target_m_s) return "Within 15 % of target";
  return "Above target";
}

export function DrawingsPage(c: Ctx) {
  const g: Json = c.results?.geometry ?? null;
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const toggle = (l: string) => setHidden((h) => { const n = new Set(h); if (n.has(l)) n.delete(l); else n.add(l); return n; });
  const mt = machineOf(g);
  const pins: Json[] = mt === "integrally_geared" ? g?.pinions ?? [] : [];
  const [pinSel, setPinSel] = useState(0);
  const pk = Math.min(pinSel, Math.max(0, pins.length - 1));
  const pin: Json = pins[pk] ?? null;
  // the drawn geometry: the machine, or one pinion of an integrally geared machine with its own nozzles
  const gv: Json = useMemo(() => (g && pin ? { ...g, outline: pin.outline, nozzles: (g.nozzles ?? []).filter((n: Json) => n.pinion === pin.pinion) } : g), [g, pin]);
  const model = useMemo(() => (gv?.outline?.length ? buildModel(gv) : null), [gv]);
  const tabs = [{ id: "drawings", label: "Drawings" }, { id: "section", label: "Cross-section & inputs" }, { id: "model3d", label: "3D model" },
    { id: "dims", label: "Dimensions & masses" }, { id: "titleblock", label: "Title block & templates" }, { id: "how", label: "How it is calculated" }];
  const ask = useAskedTab();
  if (ask.next === "inputs" || ask.next === "checks") ask.next = "section";   // Setup opens the geometry inputs
  const [tab, setTab] = usePageTab("drawings", tabs);
  const gChecks: Json[] = g?.checks ?? [];
  const fromList = checksFor(c.results, ["drawings"]);
  const checks: Json[] = fromList.length ? fromList : gChecks.map((k) => ({ category: "Geometry", check: k.item, criterion: "-", value: k.text, status: k.status, reference: "ASME VIII-1 / B16.5 / API 617" }));
  const title = `${c.project?.name ?? "Compressor"} – cross-section${pin ? `, pinion ${pin.pinion}` : ""}`;
  const file = safeName(c.project?.name ?? "compressor");
  const header = <PageHeader crumb={["Output"]} title="Drawings & 3D model" help={tab === "model3d" ? "model3d" : "drawings"} tabs={tabs} tab={tab} onTab={setTab} />;
  const bar = <CheckBar items={checks} empty="Run the analysis to build the geometry model and its checks." onShow={() => { setTab("section"); return false; }} />;
  const banners = <><div className="kc3ban"><AnalysisBanner results={c.results} /></div></>;

  const inputs = <GeometryInputs c={c} g={g} />;
  if (!g) {
    const none = c.results ? "These results have no geometry model: press Run all to build it." : "Press Run all to build the geometry model of the machine: the cross-section, dimensions, masses and checks appear here.";
    const empty = (text: string) => <div className="kscroll">{c.running ? <Skeleton caption="Running the analysis · geometry model" /> : <EmptyState text={text} />}</div>;
    return <KitPage id="drawings">{header}{bar}
      {tab === "titleblock" ? <TitleBlock c={c} />
        : tab === "section" ? <SplitLayout page="drawings" left={inputs} right={c.running ? <Skeleton caption="Running the analysis · geometry model" /> : <EmptyState text={none} />} />
          : tab === "model3d" ? empty(c.results ? none : "Press Run all to build the geometry model: the 3D model of the machine is made from it and appears here, ready to download as STEP (3D CAD) or STL (mesh).")
            : tab === "drawings" ? empty(c.results ? none : "Press Run all to build the geometry model: the drawings (general arrangement, cross-section, rotor, stator and nozzle schedule) are made from it and appear here with a preview, ready to download as DXF, DWG or PDF. The title-block data and your own templates can be set up now, in Title block & templates.")
              : empty(none)}
    </KitPage>;
  }
  const cs = g.casing, dims = g.dimensions, ms = g.masses;
  const bb = mt === "between_bearing";
  const auto = bb && (c.project.geometry?.casing_type ?? "auto") === "auto";
  const nSec = new Set(g.stages.map((s: Json) => s.section)).size;
  const nImp = g.stages.length;
  const ends: [string, string] = mt === "integrally_geared" && pin ? [`Stage ${pin.stages[0]} impeller`, pin.stages.length > 1 ? `Stage ${pin.stages[1]} impeller` : "Shaft end"]
    : mt === "overhung" ? ["Drive end (coupling)", "Suction"] : ["Drive end (coupling)", "Non-drive end"];
  const zText = mt === "integrally_geared" ? `z runs along pinion ${pin?.pinion ?? 1} from the stage ${pin?.stages?.[0] ?? 1} end; the bull gear and the gearbox are on the general arrangement`
    : "z runs along the shaft from the coupling end";
  const downloadJson = () => { const { trace: _t, ...rest } = g; void _t; saveBlob(new Blob([JSON.stringify(rest, null, 1)], { type: "application/json" }), `${file}_geometry.json`); };
  const downloadSvg = () => model && saveBlob(new Blob([exportSvg(model, gv, hidden, title)], { type: "image/svg+xml" }), `${file}_cross_section${pin ? `_pinion_${pin.pinion}` : ""}.svg`);
  const caption = bb ? <span data-testid="geo-caption"><b>{arrangementWord(g.arrangement)}</b> · {casingText(cs.type)}{auto ? " (chosen automatically)" : ""}
    {" "}· bore {kfmt(cs.inner_diameter_mm, 0)} × {kfmt(cs.length_mm, 0)} mm · {kfmt(ms.total_kg / 1000, 1)} t · {nImp} impellers in {nSec} section{nSec > 1 ? "s" : ""}</span>
    : <span data-testid="geo-caption"><b>{MACHINE_WORD[mt] ?? cap(mt)}</b>
      {String(cs.type ?? "").toLowerCase().startsWith((MACHINE_WORD[mt] ?? mt).toLowerCase()) ? <> · {String(cs.type).slice((MACHINE_WORD[mt] ?? mt).length).trim().replace(/^\((.*)\)$/, "$1")}</> : <> · {casingText(cs.type)}</>}
      {pin ? <>{" "}· <b>pinion {pin.pinion} of {pins.length}</b>: {kfmt(pin.speed_rpm, 0)} rpm, ratio {kfmt(pin.ratio, 2)}, stage{pin.stages.length > 1 ? "s" : ""} {pin.stages.join(" + ")}</>
        : <>{" "}· {kfmt(g.stages[0]?.volute_outer_mm, 0)} mm volute</>}
      {" "}· {kfmt(ms.total_kg / 1000, 1)} t · {nImp} impeller{nImp > 1 ? "s" : ""}</span>;
  const nBad = gChecks.filter((k) => k.status !== "pass").length;

  // ---------------------------------------------------------------- tab: cross-section with the geometry inputs
  const section = () => <SplitLayout page="drawings" left={inputs} right={<>
    <KpiStrip items={[{ label: bb ? "Casing" : "Machine", value: bb ? String(CASING_WORD[cs.type] ?? cs.type).split(" (")[0] : (MACHINE_WORD[mt] ?? cap(mt)),
        sub: bb ? `${String(CASING_WORD[cs.type] ?? "").split(" (")[1]?.replace(")", "") ?? ""}${auto ? " · chosen automatically" : " · set in the inputs"}` : casingText(cs.type) },
      { label: bb ? "Bore × length" : "Volute outer diameter", value: bb ? `${kfmt(cs.inner_diameter_mm, 0)} × ${kfmt(cs.length_mm, 0)}` : cs.outer_diameter_mm, unit: "mm", nd: 0 },
      { label: "Length overall", value: dims.length_mm, unit: "mm", nd: 0 }, { label: "Total mass", value: ms.total_kg / 1000, unit: "t", nd: 1, calc: "" },
      { label: "Nozzles", value: String((g.nozzles ?? []).length), sub: `${(g.nozzles ?? []).filter((n: Json) => n.velocity_m_s > 1.15 * n.target_m_s).length} above target velocity` },
      { label: "Geometry checks", value: `${gChecks.length - nBad} of ${gChecks.length} pass`, state: gChecks.some((k) => k.status === "fail") ? "fail" : nBad ? "att" : "ok" }]} />
    <Panel title="Cross-section" sub={caption} tools={<span className="kc3tools geo-export">
      <button className="kbtn" onClick={downloadJson}>GEOMETRY JSON</button><button className="kbtn" onClick={downloadSvg} disabled={!model}>CROSS-SECTION SVG</button></span>}>
      {pins.length > 0 && <div className="kc3layers" role="group" aria-label="Pinion" data-testid="geo-pinions" style={{ marginBottom: 8 }}>
        {pins.map((p, i) => <button key={p.pinion} className={i === pk ? "on" : ""} aria-pressed={i === pk} onClick={() => setPinSel(i)}>
          Pinion {p.pinion} · stage{p.stages.length > 1 ? "s" : ""} {p.stages.join(", ")} · {kfmt(p.speed_rpm, 0)} rpm</button>)}</div>}
      {c.stale && <p className="kc3msg">▲ The inputs changed since the last run: the drawing shows the last run.</p>}
      {model ? <CrossSection g={gv} hidden={hidden} toggle={toggle} ends={ends} zText={zText} /> : <p className="kc3note">No outline in these results.</p>}
      <p className="kc3note">The drawings (DXF, DWG, PDF) are in the Drawings tab, the 3D model (STEP, STL) in the 3D model tab.</p>
    </Panel>
    <div className="kc3ban"><ProvisionalBanner project={c.project} open={(id) => c.open?.(id)} /></div>
    <ResultTable testid="geo-checks" title="Geometry checks" rows={[...gChecks].sort((a, b) => ["fail", "attention", "pass"].indexOf(a.status) - ["fail", "attention", "pass"].indexOf(b.status))}
      mark={(k) => markOf(k.status)} cols={[{ key: "i", label: "Check", get: (k) => k.item, text: true }, { key: "t", label: "Result", get: (k) => k.text, text: true, cls: () => "wrap" },
        { key: "s", label: "Status", get: (k) => <StatusMark s={k.status} />, text: true, csv: (k) => k.status }]}
      foot={<span>These checks belong to the geometry model; the casing check repeats the hoop stress of the shell with the corrosion allowance removed.{!bb && " The volute wall stress is one of them."}</span>} />
  </>} />;

  // ---------------------------------------------------------------- tab: dimensions & masses
  const hoopBad = cs.hoop_stress_mpa > cs.allowable_mpa * 1.0001;
  const dimsTab = () => <div className="kscroll">
    <div className="krow">
      <KvTable title="Casing" sub={bb ? (auto ? "type chosen automatically" : undefined) : MACHINE_WORD[mt] ?? cap(mt)} rows={bb ? [
        ["Type", CASING_WORD[cs.type] ?? cs.type], ["Bore (inner diameter)", cs.inner_diameter_mm, "mm", 0, "Casing bore mm"], ["Outer diameter", cs.outer_diameter_mm, "mm", 0, "Casing outer diameter mm"],
        ["Shell thickness", cs.shell_mm, "mm", 0, "Shell thickness mm"], ["End cover thickness", cs.end_cover_mm, "mm", 0, "End cover mm"],
        ["Length over end covers", cs.length_mm, "mm", 0, "Casing length mm"], ["Material", cs.material], ["Design pressure", cs.design_pressure_bara, "bar(a)", 1, "Design pressure bara"],
        ["Design temperature", cs.design_temperature_c, "°C", 0], ["Allowable stress", cs.allowable_mpa, "MPa", 0, "Allowable stress MPa"],
        [<>Hoop stress, corroded wall{hoopBad && <> <StatusMark s="fail" /></>}</>, cs.hoop_stress_mpa, "MPa", 0], ["Bore the stator needs", cs.required_bore_mm, "mm", 0],
        ["Flange class (ASME B16.5)", `Class ${cs.flange_class}`]]
        : [["Machine type", MACHINE_WORD[mt] ?? cap(mt)], ["Type", cap(cs.type)], ["Volute outer diameter, largest", cs.outer_diameter_mm, "mm", 0, "Volute outer diameter mm"],
          ["Volute wall, largest", cs.shell_mm, "mm", 0, "Volute wall mm"], [mt === "integrally_geared" ? "Gearbox depth" : "Casing length", cs.length_mm, "mm", 0, "Casing length mm"], ["Material", cs.material],
          ["Design pressure", cs.design_pressure_bara, "bar(a)", 1, "Design pressure bara"], ["Design temperature", cs.design_temperature_c, "°C", 0],
          ["Allowable stress", cs.allowable_mpa, "MPa", 0, "Allowable stress MPa"], ["Flange class (ASME B16.5)", `Class ${cs.flange_class}`]]}
        foot={!bb ? <span>The volute wall stress is in the geometry checks (check bar, Cross-section tab).</span> : undefined} />
      <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <KvTable title="Overall dimensions" rows={[[bb ? "Length overall (shaft + 400 mm)" : mt === "integrally_geared" ? "Length overall (gearbox width)" : "Length overall", dims.length_mm, "mm", 0],
          [mt === "integrally_geared" ? "Gearbox depth" : "Casing length", dims.casing_length_mm, "mm", 0], ["Width", dims.width_mm, "mm", 0],
          ["Height above the centre line", dims.height_above_centre_mm, "mm", 0], ["Overall height", dims.overall_height_mm, "mm", 0],
          [mt === "integrally_geared" ? "Bearing span, pinion 1" : "Bearing span", dims.bearing_span_mm, "mm", 0]]} />
        <KvTable title="Masses" sub="Estimates" rows={bb ? [["Rotor", ms.rotor_kg, "kg", 0], ["Stator (diaphragms)", ms.stator_kg, "kg", 0], ["Bundle (rotor + stator)", ms.bundle_kg, "kg", 0],
          ["Casing with end covers", ms.casing_kg, "kg", 0], [<b key="t">Total, with 10 % of the casing for attachments</b>, ms.total_kg, "kg", 0], ["Casing centre of gravity, z", ms.casing_cog_z_mm, "mm", 0]]
          : [[mt === "integrally_geared" ? "Rotors (pinions and bull gear)" : "Rotor", ms.rotor_kg, "kg", 0], ...(mt === "integrally_geared" ? [["Pinions", ms.bundle_kg, "kg", 0] as [string, number, string, number]] : []),
            ["Volutes", ms.stator_kg, "kg", 0], [mt === "integrally_geared" ? "Volutes and gearbox casing" : "Volute and bearing housing", ms.casing_kg, "kg", 0],
            [<b key="t">{mt === "integrally_geared" ? "Total, with 20 % for attachments" : "Total, with 25 % of the casing for attachments"}</b>, ms.total_kg, "kg", 0]]} />
      </div>
    </div>
    {bb ? <ResultTable title="Stages" rows={g.stages} csvName="geometry_stages" cols={[{ key: "s", label: "Stage", get: (s) => String(s.stage), text: true }, { key: "se", label: "Section", get: (s) => String(s.section), text: true },
      { key: "f", label: "Flow direction", get: (s) => (s.direction < 0 ? "toward DE" : "toward NDE"), text: true }, { key: "d2", label: "Impeller tip", sym: "D2", get: (s) => s.D2_mm, unit: "mm", nd: 0 },
      { key: "b2", label: "Tip width", sym: "b2", get: (s) => s.b2_mm, unit: "mm", nd: 1 }, { key: "d3", label: "Diffuser outlet", sym: "D3", get: (s) => s.D3_mm, unit: "mm", nd: 0 },
      { key: "e", label: "Exit", get: (s) => cap(s.exit), text: true }, { key: "so", label: "Stator outer diameter", get: (s) => s.stator_outer_mm, unit: "mm", nd: 0 }]}
      foot={<span>DE drive (coupling) end · NDE non-drive end. Stages flowing toward DE belong to a back-to-back section and are drawn mirrored.</span>} />
      : <ResultTable testid="geo-volutes" title="Volutes" rows={g.stages} csvName="geometry_volutes" cols={[{ key: "s", label: "Stage", get: (s) => String(s.stage), text: true },
        ...(mt === "integrally_geared" ? [{ key: "p", label: "Pinion", get: (s: Json) => String(s.pinion ?? "–"), text: true }] : []),
        { key: "d2", label: "Impeller tip", sym: "D2", get: (s) => s.D2_mm, unit: "mm", nd: 0 }, { key: "d3", label: "Diffuser outlet", sym: "D3", get: (s) => s.D3_mm, unit: "mm", nd: 0 },
        { key: "a", label: "Throat area", get: (s) => s.volute_throat_mm2, unit: "mm²", nd: 0 }, { key: "sd", label: "Section diameter", get: (s) => s.volute_section_mm, unit: "mm", nd: 0 },
        { key: "od", label: "Volute outer diameter", get: (s) => s.volute_outer_mm, unit: "mm", nd: 0 }, { key: "v", label: "Throat velocity", get: (s) => s.volute_velocity_m_s, unit: "m/s", nd: 1 }]}
        foot={<span>Vaneless diffuser to D3, then an external volute of circular section growing linearly with the angle from the tongue to the throat; tangential discharge.</span>} />}
    {pins.length > 0 && <div className="krow">
      <ResultTable testid="geo-pinion-table" title="Pinions" rows={pins} cols={[{ key: "p", label: "Pinion", get: (p) => String(p.pinion), text: true }, { key: "s", label: "Stages", get: (p) => p.stages.join(", "), text: true },
        { key: "n", label: "Speed", get: (p) => p.speed_rpm, unit: "rpm", nd: 0 }, { key: "r", label: "Ratio", get: (p) => p.ratio, nd: 2 }, { key: "w", label: "Power", get: (p) => p.power_kw, unit: "kW", nd: 0 },
        { key: "d", label: "Impeller tips D2", get: (p) => p.D2_mm.map((d: number) => kfmt(d, 0)).join(" / "), unit: "mm", text: true }, { key: "pd", label: "Pitch diameter", get: (p) => p.pitch_diameter_mm, unit: "mm", nd: 0 }]}
        foot={<span>Each pinion keeps the design tip speed: its first impeller is sized for the same flow coefficient, the second turns at the same pinion speed.</span>} />
      <KvTable testid="geo-gearbox" title="Gearbox" rows={[["Bull gear pitch diameter", g.gearbox.bull_gear_mm, "mm", 0], ["Bull gear speed", g.gearbox.bull_gear_rpm, "rpm", 0],
        ["Face width", g.gearbox.face_width_mm, "mm", 0], ["Pitch-line velocity", g.gearbox.pitch_velocity_m_s, "m/s", 0], ["Gearbox width", g.gearbox.width_mm, "mm", 0],
        ["Gearbox height", g.gearbox.height_mm, "mm", 0], ["Gearbox depth", g.gearbox.depth_mm, "mm", 0]]} />
    </div>}
    <ResultTable title="Nozzles" rows={g.nozzles} csvName="nozzles" mark={(n) => (n.velocity_m_s > 1.15 * n.target_m_s ? "att" : "ok")} cols={[
      { key: "s", label: "Service", get: (n) => n.service, text: true }, { key: "z", label: "Size", get: (n) => `${n.nps_in}"`, text: true, unit: "inch" },
      { key: "f", label: "Flange", get: (n) => `Class ${n.class}`, text: true }, { key: "q", label: "Flow", get: (n) => n.flow_m3_h, unit: "m³/h", nd: 0 },
      { key: "v", label: "Velocity", get: (n) => n.velocity_m_s, unit: "m/s", nd: 1 }, { key: "t", label: "Target", get: (n) => n.target_m_s, unit: "m/s", nd: 0 },
      { key: "w", label: "Velocity vs target", get: (n) => velocityWord(n), text: true }, { key: "o", label: "Orientation", get: (n) => n.orientation ?? "–", text: true },
      { key: "d", label: "Datasheet size", get: (n) => (n.vendor ? [n.vendor.size, n.vendor.rating, n.vendor.facing].filter(Boolean).join(" · ") : "not given"), text: true }]} />
  </div>;

  const body = tab === "drawings" ? <DrawingSet c={c} /> : tab === "section" ? section() : tab === "model3d" ? <Model3DTab c={c} /> : tab === "dims" ? dimsTab()
    : tab === "titleblock" ? <TitleBlock c={c} /> : <div className="kscroll content-06"><Trace trace={g.trace} /></div>;
  return (
    <KitPage id="drawings">
      <Register traces={[g.trace]} />
      {header}{bar}{banners}
      {body}
    </KitPage>
  );
}
