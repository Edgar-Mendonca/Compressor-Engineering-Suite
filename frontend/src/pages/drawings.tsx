// 0.6.3: the Drawings & 3D model page – the geometry model of the machine (results.geometry): cross-section, dimensions and
// masses, inputs, checks and the calculation steps. 0.6.4: the drawing set (DXF / DWG / PDF) and title blocks, in drawingset.tsx.
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { fmt, type Json } from "../api";
import { Register, Val } from "../components/Calc";
import { safeName, saveBlob } from "../files";
import { ProvisionalBanner } from "../workflow";
import { DrawingSet, TitleBlock } from "./drawingset";
import { ModulePage, Table, Trace, type Ctx } from "./common";

// ------------------------------------------------------------------ words
export const CASING_WORD: Record<string, string> = { barrel: "Barrel (radially split)", horizontal_split: "Horizontally split" };
const ARRANGEMENT_WORD: Record<string, string> = { in_line: "In-line", back_to_back: "Back-to-back", double_flow: "Double flow", side_stream: "Side stream" };
const arrangementWord = (a: string) => ARRANGEMENT_WORD[a] ?? String(a ?? "").replace(/_/g, " ").replace(/^./, (x) => x.toUpperCase());
const cap = (s: string) => String(s ?? "").replace(/^./, (x) => x.toUpperCase());

/** Layers in drawing order (back to front), with the name shown in the legend. */
const LAYERS: [string, string][] = [["CASING", "Casing"], ["PASSAGE", "Diffusers & return channels"], ["IMPELLER", "Impellers"],
  ["SHAFT", "Shaft"], ["SEAL", "Seals"], ["BEARING", "Journal bearings"], ["NOZZLE", "Nozzles"], ["CENTRE", "Centre line"]];
const LAYER_NAME = Object.fromEntries(LAYERS);
const LAYER_ORDER = Object.fromEntries(LAYERS.map(([l], i) => [l, i]));
const FILL: Record<string, number> = { CASING: 0.18, IMPELLER: 0.3, SHAFT: 0.28, SEAL: 0.35, BEARING: 0.35, NOZZLE: 0.22 };
/** Colours for the downloaded SVG (white paper); the page itself uses the CSS variables --geo-*. */
const PAPER: Record<string, string> = { CASING: "#5f6f80", PASSAGE: "#0e8a91", IMPELLER: "#0b5cad", SHAFT: "#3d4c5c", SEAL: "#b7791f",
  BEARING: "#8a5cc2", NOZZLE: "#c2414b", CENTRE: "#5b6878" };

const STATUS: Record<string, [string, string]> = { pass: ["✓", "Pass"], attention: ["!", "Attention"], fail: ["✕", "Fail"] };

/** Geometry checks as the sidebar dot reads them: "fail", "attention", "pass" or "" (no geometry). */
export function geometryDot(results: Json): string {
  const ck: Json[] = results?.geometry?.checks ?? [];
  if (!ck.length) return "";
  return ck.some((k) => k.status === "fail") ? "fail" : ck.some((k) => k.status === "attention") ? "attention" : "pass";
}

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
    `${arrangementWord(g.arrangement)} · ${CASING_WORD[g.casing?.type] ?? g.casing?.type} casing`)} · preliminary geometry, not a vendor drawing</text>`);
  const vb = `${v.x.toFixed(1)} ${v.y.toFixed(1)} ${v.w.toFixed(1)} ${v.h.toFixed(1)}`;
  return `<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" viewBox="${vb}" width="${px}" height="${Math.round(px * v.h / v.w)}" ` +
    `font-family="IBM Plex Sans, Segoe UI, Arial, sans-serif" stroke-linejoin="round">\n<rect x="${v.x}" y="${v.y}" width="${v.w}" height="${v.h}" fill="#fff"/>\n${out.join("\n")}\n</svg>\n`;
}

// ------------------------------------------------------------------ cross-section view
function CrossSection({ g, hidden, toggle }: { g: Json; hidden: Set<string>; toggle: (l: string) => void }) {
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
      <div className="geo-tools row">
        <div className="geo-legend" role="group" aria-label="Layers">
          {m.layers.map((l) => <button key={l} className={`geo-layer ${hidden.has(l) ? "off" : ""}`} aria-pressed={!hidden.has(l)} onClick={() => toggle(l)}
            title={hidden.has(l) ? "Hidden: click to show" : "Shown: click to hide"}>
            <i className={`geo-sw ${l}`} aria-hidden="true" />{LAYER_NAME[l] ?? l}<span className="geo-onoff">{hidden.has(l) ? "hidden" : ""}</span></button>)}
        </div>
        <div className="geo-zoom">
          <button className="btn" onClick={() => zoom(1 / 1.4)} aria-label="Zoom in">+</button>
          <button className="btn" onClick={() => zoom(1.4)} aria-label="Zoom out">−</button>
          <button className="btn" onClick={() => setView(null)} disabled={!view}>Fit</button>
        </div>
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
            <text x={m.z0} y={m.yBottom - 0.5 * fs} fontSize={fs * 0.92}>Drive end (coupling)</text>
            <text x={m.z1} y={m.yBottom - 0.5 * fs} fontSize={fs * 0.92} textAnchor="end">Non-drive end</text>
          </g>
        </svg>
      </div>
      <p className="geo-hover small" aria-live="polite">
        {hover ? <><b>{hover.label}</b> <span className="muted">· {LAYER_NAME[hover.layer] ?? hover.layer}</span></>
          : <span className="muted">Point at a part to see its name. Scroll to zoom, drag to move, double-click to zoom in, Fit to see the whole machine.</span>}
      </p>
      <p className="muted small" style={{ marginTop: 0 }}>Full section: upper half as calculated, lower half mirrored about the shaft centre line. z runs along the shaft
        from the coupling end; ruler in mm. {nozzleCount} nozzles, drawn on the side they point to.</p>
    </div>
  );
}

// ------------------------------------------------------------------ inputs
type Field = { key: string; label: string; unit: string; auto?: (g: Json) => number | undefined; nd?: number; hint?: string };
const FIELDS: Field[] = [
  { key: "diffuser_ratio", label: "Diffuser ratio D3/D2", unit: "", nd: 2, hint: "1.4–1.8 is usual for vaneless diffusers" },
  { key: "design_pressure_bara", label: "Design pressure", unit: "bara", auto: (g) => g.casing.design_pressure_bara, nd: 1, hint: "Automatic: 1.1 × the highest of settle-out and every case's discharge pressure" },
  { key: "design_temperature_c", label: "Design temperature", unit: "°C", auto: (g) => g.casing.design_temperature_c, nd: 0, hint: "Automatic: highest discharge temperature + 15 °C" },
  { key: "casing_id_mm", label: "Casing bore", unit: "mm", auto: (g) => g.casing.required_bore_mm, nd: 0, hint: "Automatic: largest stator diameter + 2 × 10 mm gap" },
  { key: "casing_length_mm", label: "Casing length", unit: "mm", auto: (g) => g.casing.length_mm, nd: 0, hint: "Automatic: from the rotor (seal to seal plus end covers)" },
  { key: "corrosion_allowance_mm", label: "Corrosion allowance", unit: "mm", nd: 1 },
  { key: "weld_efficiency", label: "Weld joint efficiency", unit: "", nd: 2, hint: "1.0 for a forged or fully radiographed shell" },
  { key: "suction_nozzle_velocity_m_s", label: "Suction nozzle velocity, target", unit: "m/s", nd: 0 },
  { key: "discharge_nozzle_velocity_m_s", label: "Discharge nozzle velocity, target", unit: "m/s", nd: 0 },
  { key: "volute_velocity_m_s", label: "Discharge collector velocity", unit: "m/s", nd: 0 },
];

function GeometryInputs({ c, g }: { c: Ctx; g: Json | null }) {
  const def: Json = c.schema?.$defs?.GeometryInputs?.properties ?? {};
  const defaults: Json = Object.fromEntries(Object.entries(def).map(([k, p]) => [k, (p as Json).default ?? null]));
  const val: Json = { ...defaults, ...(c.project.geometry ?? {}) };
  const set = (patch: Json) => c.setProject({ ...c.project, geometry: { ...val, ...patch } });
  const range = (k: string): [number | undefined, number | undefined] => [def[k]?.minimum, def[k]?.maximum];
  const nullable = (k: string) => !!def[k]?.anyOf?.some((p: Json) => p.type === "null");
  const isAuto = Object.keys(defaults).every((k) => (val[k] ?? null) === (defaults[k] ?? null));
  const autoType = g ? (CASING_WORD[g.casing.type] ?? g.casing.type) : "";
  return (
    <div className="card" data-testid="geo-inputs">
      <h3>Geometry inputs</h3>
      <p className="muted small">Leave a field blank for the automatic value, shown in grey. Changes take effect on the next run.</p>
      <div className="geo-form">
        <label><span>Casing type</span>
          <select className="inp" value={val.casing_type ?? "auto"} onChange={(e) => set({ casing_type: e.target.value })}>
            <option value="auto">Automatic{autoType ? ` (now: ${autoType})` : ""}</option>
            <option value="barrel">Barrel (radially split)</option>
            <option value="horizontal_split">Horizontally split</option></select>
          <small className="muted">Automatic: barrel when the datasheet says radial split, above 70 bara, or hydrogen partial pressure above 13.8 bar</small></label>
        {FIELDS.map((f) => {
          const v = val[f.key];
          const [lo, hi] = range(f.key);
          const out = typeof v === "number" && ((lo !== undefined && v < lo) || (hi !== undefined && v > hi));
          const auto = g && f.auto ? f.auto(g) : undefined;
          const ph = nullable(f.key) ? (auto !== undefined ? `automatic: ${fmt(auto, f.nd ?? 1)}` : "automatic") : `default ${fmt(defaults[f.key], f.nd ?? 1)}`;
          const tooSmall = f.key === "casing_id_mm" && g && typeof v === "number" && v < g.casing.required_bore_mm;
          return <label key={f.key}>
            <span>{f.label}{f.unit && <span className="u"> ({f.unit})</span>}</span>
            <input className="inp" type="number" step="any" value={v ?? ""} placeholder={ph} min={lo} max={hi} aria-label={`${f.label}${f.unit ? ` (${f.unit})` : ""}`}
              onChange={(e) => {
                const raw = e.target.value;
                set({ [f.key]: raw === "" ? (nullable(f.key) ? null : defaults[f.key]) : parseFloat(raw) });
              }} />
            {out ? <small className="status attention">Outside {lo}–{hi}{f.unit ? ` ${f.unit}` : ""}: the run will not accept it</small>
              : tooSmall ? <small className="status attention">Less than the stator needs ({fmt(g.casing.required_bore_mm, 0)} mm)</small>
                : <small className="muted">{f.hint ?? (lo !== undefined ? `Allowed ${lo}–${hi}${f.unit ? ` ${f.unit}` : ""}` : "")}</small>}
          </label>;
        })}
      </div>
      <div className="row" style={{ marginTop: 14, marginBottom: 0 }}>
        <button className="btn" disabled={isAuto} onClick={() => c.setProject({ ...c.project, geometry: { ...defaults } })}>Reset to automatic</button>
        <button className="btn primary" disabled={c.running || !c.stale} onClick={() => c.run(c.project)}>{c.running ? "Running…" : "Run again"}</button>
        <span className="muted small">{c.stale ? "The inputs changed since the last run: run again to update the drawing." : "The drawing is up to date with these inputs."}</span>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ page
const kv = (rows: [string, ReactNode, string?][]) => (
  <div className="scroll"><table className="t geo-kv"><tbody>{rows.map(([l, v, u]) => <tr key={l}><th scope="row">{l}</th><td className="n">{v}</td><td className="muted">{u ?? ""}</td></tr>)}</tbody></table></div>
);
const V = ({ l, v, nd = 0 }: { l: string; v: number; nd?: number }) => <Val label={l}>{fmt(v, nd)}</Val>;

function velocityWord(n: Json) {
  if (n.velocity_m_s <= n.target_m_s * 1.0001) return "At or below target";
  if (n.velocity_m_s <= 1.15 * n.target_m_s) return "Within 15 % of target";
  return "Above target";
}

export function DrawingsPage(c: Ctx) {
  const g: Json = c.results?.geometry ?? null;
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const toggle = (l: string) => setHidden((h) => { const n = new Set(h); if (n.has(l)) n.delete(l); else n.add(l); return n; });
  const model = useMemo(() => (g?.outline?.length ? buildModel(g) : null), [g]);
  const checks: Json[] = g?.checks ?? [];
  const nBad = checks.filter((k) => k.status !== "pass").length;
  const title = `${c.project?.name ?? "Compressor"} – cross-section`;
  const file = safeName(c.project?.name ?? "compressor");
  const downloadJson = () => { const { trace: _t, ...rest } = g; void _t; saveBlob(new Blob([JSON.stringify(rest, null, 1)], { type: "application/json" }), `${file}_geometry.json`); };
  const downloadSvg = () => model && saveBlob(new Blob([exportSvg(model, g, hidden, title)], { type: "image/svg+xml" }), `${file}_cross_section.svg`);
  const note = <p className="muted small geo-note">The drawings (DXF, DWG, PDF) are in the Drawings tab; the STEP 3D model follows in a later release.</p>;
  const lead = <>The geometry model of the machine – stator, casing, nozzles, rotor and bearings – built from the design results, and the drawing set made
    from it: general arrangement, cross-section, rotor, stator and nozzle schedule as DXF, DWG or PDF. Preliminary: for proposals, layout and checks,
    not the vendor's detailed design.</>;
  const titleTab = { id: "titleblock", label: "Title block & templates", body: () => <TitleBlock c={c} /> };

  if (!g) {
    const none = c.results ? "These results have no geometry model: press Run all to build it." : "Press Run all to build the geometry model of the machine: the cross-section, dimensions, masses and checks appear here.";
    return <ModulePage title="Drawings & 3D model" lead={lead} tabs={[
      { id: "drawings", label: "Drawings", body: () => <div className="card"><p className="muted">{c.results ? none
        : "Press Run all to build the geometry model: the drawings (general arrangement, cross-section, rotor, stator and nozzle schedule) are made from it and appear here with a preview, ready to download as DXF, DWG or PDF."}</p>
        <p className="muted">The title-block data and your own templates can be set up now, in the Title block &amp; templates tab.</p></div> },
      { id: "section", label: "Cross-section", body: () => (
        <div className="card"><p className="muted">{none}</p>{note}</div>) },
      titleTab]} />;
  }
  const cs = g.casing, dims = g.dimensions, ms = g.masses;
  const auto = (c.project.geometry?.casing_type ?? "auto") === "auto";
  const exportBtns = <span className="row geo-export" style={{ margin: 0 }}>
    <button className="btn" onClick={downloadJson}>Download geometry (JSON)</button>
    <button className="btn" onClick={downloadSvg} disabled={!model}>Download cross-section (SVG)</button></span>;

  const section = () => <>
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
        <h3 style={{ margin: 0 }}>Cross-section</h3>
        <span className="geo-caption" data-testid="geo-caption"><b>{arrangementWord(g.arrangement)}</b> · {CASING_WORD[cs.type] ?? cs.type} casing{auto ? " (chosen automatically)" : ""}
          {" "}· bore {fmt(cs.inner_diameter_mm, 0)} × {fmt(cs.length_mm, 0)} mm · {fmt(ms.total_kg / 1000, 1)} t · {g.stages.length} impellers in {new Set(g.stages.map((s: Json) => s.section)).size} section{new Set(g.stages.map((s: Json) => s.section)).size > 1 ? "s" : ""}</span>
      </div>
      {c.stale && <p className="status attention small">The inputs changed since the last run: the drawing shows the last run.</p>}
      {model ? <CrossSection g={g} hidden={hidden} toggle={toggle} /> : <p className="muted">No outline in these results.</p>}
      <div className="row" style={{ marginTop: 8, marginBottom: 0 }}>{exportBtns}{note}</div>
    </div>
    <div style={{ marginTop: 14 }}><ProvisionalBanner project={c.project} open={(id) => c.open?.(id)} /></div>
  </>;

  const tables = () => <>
    <div className="grid" style={{ marginTop: 0 }}>
      <div className="card"><h3>Casing</h3>
        {kv([["Type", <>{CASING_WORD[cs.type] ?? cs.type}{auto ? <span className="muted"> (automatic)</span> : null}</>],
          ["Bore (inner diameter)", <V l="Casing bore mm" v={cs.inner_diameter_mm} />, "mm"], ["Outer diameter", <V l="Casing outer diameter mm" v={cs.outer_diameter_mm} />, "mm"],
          ["Shell thickness", <V l="Shell thickness mm" v={cs.shell_mm} />, "mm"], ["End cover thickness", <V l="End cover mm" v={cs.end_cover_mm} />, "mm"],
          ["Length over end covers", <V l="Casing length mm" v={cs.length_mm} />, "mm"], ["Material", cs.material],
          ["Design pressure", <V l="Design pressure bara" v={cs.design_pressure_bara} nd={1} />, "bara"], ["Design temperature", fmt(cs.design_temperature_c, 0), "°C"],
          ["Allowable stress", <V l="Allowable stress MPa" v={cs.allowable_mpa} />, "MPa"],
          ["Hoop stress, corroded wall", <span className={cs.hoop_stress_mpa > cs.allowable_mpa * 1.0001 ? "status fail" : ""}>{fmt(cs.hoop_stress_mpa, 0)}</span>, "MPa"],
          ["Bore the stator needs", fmt(cs.required_bore_mm, 0), "mm"], ["Flange class (ASME B16.5)", `Class ${cs.flange_class}`]])}
      </div>
      <div className="grid" style={{ marginTop: 0, gridTemplateColumns: "1fr" }}>
        <div className="card"><h3>Overall dimensions</h3>
          {kv([["Length overall (shaft + 400 mm)", fmt(dims.length_mm, 0), "mm"], ["Casing length", fmt(dims.casing_length_mm, 0), "mm"], ["Width", fmt(dims.width_mm, 0), "mm"],
            ["Height above the centre line", fmt(dims.height_above_centre_mm, 0), "mm"], ["Overall height", fmt(dims.overall_height_mm, 0), "mm"],
            ["Bearing span", fmt(dims.bearing_span_mm, 0), "mm"]])}</div>
        <div className="card"><h3>Masses (estimates)</h3>
          {kv([["Rotor", fmt(ms.rotor_kg, 0), "kg"], ["Stator (diaphragms)", fmt(ms.stator_kg, 0), "kg"], ["Bundle (rotor + stator)", fmt(ms.bundle_kg, 0), "kg"],
            ["Casing with end covers", fmt(ms.casing_kg, 0), "kg"], ["Total, with 10 % of the casing for attachments", <b>{fmt(ms.total_kg, 0)}</b>, "kg"],
            ["Casing centre of gravity, z", fmt(ms.casing_cog_z_mm, 0), "mm"]])}</div>
      </div>
    </div>
    <div className="card" style={{ marginTop: 14 }}><h3>Stages</h3>
      <Table rows={g.stages} cols={[["Stage", (s) => String(s.stage)], ["Section", (s) => String(s.section)],
        ["Flow direction", (s) => (s.direction < 0 ? "toward DE" : "toward NDE")], ["Impeller tip D2 mm", (s) => s.D2_mm, 0], ["Tip width b2 mm", (s) => s.b2_mm, 1],
        ["Diffuser outlet D3 mm", (s) => s.D3_mm, 0], ["Exit", (s) => cap(s.exit)], ["Stator outer diameter mm", (s) => s.stator_outer_mm, 0]]} />
      <p className="muted small">DE drive (coupling) end · NDE non-drive end. Stages flowing toward DE belong to a back-to-back section and are drawn mirrored.</p>
    </div>
    <div className="card" style={{ marginTop: 14 }}><h3>Nozzles</h3>
      <Table rows={g.nozzles} rowClass={(n) => (n.velocity_m_s > 1.15 * n.target_m_s ? "attention" : "")} cols={[["Service", (n) => n.service],
        ["Size (inch)", (n) => `${n.nps_in}"`], ["Flange", (n) => `Class ${n.class}`], ["Flow m³/h", (n) => n.flow_m3_h, 0], ["Velocity m/s", (n) => n.velocity_m_s, 1],
        ["Target m/s", (n) => n.target_m_s, 0], ["Velocity vs target", (n) => velocityWord(n)], ["Orientation", (n) => n.orientation ?? "–"],
        ["Datasheet size", (n) => (n.vendor ? [n.vendor.size, n.vendor.rating, n.vendor.facing].filter(Boolean).join(" · ") : "not given")]]} />
    </div>
  </>;

  const checkList = () => <div className="card"><h3>Geometry checks</h3>
    {!checks.length ? <p className="muted">No geometry checks.</p> :
      <ul className="geo-checks" data-testid="geo-checks">{[...checks].sort((a, b) => ["fail", "attention", "pass"].indexOf(a.status) - ["fail", "attention", "pass"].indexOf(b.status))
        .map((k, i) => { const [ic, w] = STATUS[k.status] ?? ["?", k.status]; return (
          <li key={i} className={k.status}><span className={`geo-st ${k.status}`}><i aria-hidden="true">{ic}</i>{w}</span><b>{k.item}</b><span>{k.text}</span></li>); })}</ul>}
    <p className="muted small">These checks belong to the geometry model; the casing check repeats the hoop stress of the shell with the corrosion allowance removed.</p></div>;

  return <ModulePage title="Drawings & 3D model" lead={lead} extra={<Register traces={[g.trace]} />}
    tabs={[
      { id: "drawings", label: "Drawings", body: () => <DrawingSet c={c} /> },
      { id: "section", label: "Cross-section", body: section },
      { id: "dims", label: "Dimensions & masses", body: tables },
      { id: "inputs", label: "Inputs", body: () => <GeometryInputs c={c} g={g} /> },
      { id: "checks", label: "Checks", badge: nBad || "", body: checkList },
      { id: "how", label: "How it is calculated", body: () => <Trace trace={g.trace} /> },
      titleTab,
    ]} />;
}
