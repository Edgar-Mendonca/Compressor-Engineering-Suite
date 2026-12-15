// 0.6.4: the drawing set on the Drawings & 3D model page – the sheet list with a live preview, per-sheet settings and revisions,
// the export bar (DXF / DWG / PDF), the title-block data and the template library.
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type InputHTMLAttributes } from "react";
import { api, downloadDrawings, type Json } from "../api";
import { hash, stable } from "./fingerprint";
import type { Ctx } from "./common";

// ------------------------------------------------------------------ constants
const KINDS = ["gad", "section", "rotor", "stator", "assembly", "impeller", "nozzles"] as const;
const KIND_WORD: Record<string, string> = { gad: "General arrangement", section: "Cross-section", rotor: "Rotor and shaft", stator: "Stator (diaphragms and flow path)",
  assembly: "Rotor–stator assembly", impeller: "Impellers", nozzles: "Nozzle schedule" };
/** 0.6.5: overhung and integrally geared machines have volutes in place of the diaphragms. */
const kindWord = (k: string, project: Json) =>
  k === "stator" && (project?.geometry?.machine_type ?? "between_bearing") !== "between_bearing" ? "Volutes" : KIND_WORD[k];
const SIZES = ["A0", "A1", "A2", "A3", "A4"];
const SCALES = [1, 2, 2.5, 5, 10, 15, 20, 25, 50, 75, 100];
const DWG_VERSIONS: [string, string][] = [["R2000", "AutoCAD 2000"], ["R2004", "AutoCAD 2004"], ["R2007", "AutoCAD 2007"], ["R2010", "AutoCAD 2010"],
  ["R2013", "AutoCAD 2013"], ["R2018", "AutoCAD 2018"]];
const FIELD_WORD: Record<string, string> = { COMPANY: "Company", CLIENT: "Client", PROJECT: "Project name", PROJECT_NO: "Project number",
  TAG: "Equipment tag", TITLE: "Drawing title", DWG_NO: "Drawing number", REV: "Revision", SCALE: "Scale", SIZE: "Sheet size", SHEET: "Sheet n of m",
  DATE: "Date", DRAWN: "Drawn by", CHECKED: "Checked by", APPROVED: "Approved by", STATUS: "Status", MASS: "Mass", UNITS: "Units", PROJECTION: "Projection" };
const FIELDS = Object.keys(FIELD_WORD);

const DEF_SHEET = { include: true, number: "", title: "", size: "auto", orientation: "landscape", scale: null, template: "", status: "",
  revisions: [{ rev: "A", date: "", description: "First issue", by: "" }] };
const DEF_DRAWINGS = { company: "", client: "", project_no: "", equipment_tag: "", drawn_by: "", checked_by: "", approved_by: "", number_prefix: "CF",
  projection: "first", preliminary_mark: true, template: "builtin", dwg_version: "R2018" };

/** The project's drawing settings with every field present (older projects have none). */
function drawingsOf(project: Json): Json {
  const d = project?.drawings ?? {};
  const sheets: Json[] = d.sheets ?? [];
  return { ...DEF_DRAWINGS, ...d, sheets: KINDS.map((k) => ({ ...DEF_SHEET, kind: k, ...(sheets.find((s) => s.kind === k) ?? {}) })) };
}

const scaleWord = (s: number) => `1:${String(s)}`;
const today = () => new Date().toISOString().slice(0, 10);
const nextRev = (r: string) => (/^[A-Y]$/.test(r) ? String.fromCharCode(r.charCodeAt(0) + 1) : /^\d+$/.test(r) ? String(+r + 1) : r ? `${r}1` : "A");

// ------------------------------------------------------------------ requests: one at a time, cached by sheet and project
const previews = new Map<string, Json>();
const sheetLists = new Map<string, Json[]>();
let tplRev = 0;                      // bumped when a template changes: the same project then draws differently
let tplCache: Json[] = [];
let lastKind = "gad";
const remember = <T,>(m: Map<string, T>, k: string, v: T, max: number) => { m.delete(k); m.set(k, v); while (m.size > max) m.delete(m.keys().next().value as string); };
let chain: Promise<unknown> = Promise.resolve();
/** Run drawing requests one after another: the first one runs the project, the next one finds it in the server's cache. */
function serial<T>(signal: AbortSignal, f: () => Promise<T>): Promise<T> {
  const g = () => (signal.aborted ? Promise.reject(new DOMException("aborted", "AbortError")) : f());
  const p = chain.then(g, g);
  chain = p.catch(() => undefined);
  return p;
}
const fingerprint = (project: Json) => `${hash(stable(project))}:${tplRev}`;

function useTemplates(): [Json[], () => void] {
  const [list, setList] = useState<Json[]>(tplCache);
  const load = () => { api.drawingTemplates().then((l: Json[]) => { tplCache = l; setList(l); }).catch(() => undefined); };
  useEffect(load, []);
  return [list, load];
}

/** A text box that saves on leaving the field or Enter (each change re-draws the sheets). */
function TextField({ value, onCommit, ...rest }: { value: string; onCommit: (v: string) => void } & Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange">) {
  const [v, setV] = useState(value ?? "");
  useEffect(() => setV(value ?? ""), [value]);
  const commit = () => { if (v !== (value ?? "")) onCommit(v); };
  return <input className="inp" {...rest} value={v} onChange={(e) => setV(e.target.value)} onBlur={commit}
    onKeyDown={(e) => { if (e.key === "Enter") commit(); }} />;
}

// ------------------------------------------------------------------ sheet preview (inline SVG on white paper)
type View = { x: number; y: number; w: number; h: number };

/** The server's SVG made ready to sit in the page: no XML header, scales to its box, style classes renamed so they cannot clash. */
function prepSvg(svg: string): { html: string; vb: View } {
  let s = svg.replace(/^<\?xml[^>]*>\s*/, "");
  let vb: View = { x: 0, y: 0, w: 1000, h: 707 };
  s = s.replace(/<svg([^>]*)>/, (_m, attrs: string) => {
    const m = /viewBox="([^"]+)"/.exec(attrs);
    if (m) { const [x, y, w, h] = m[1].trim().split(/[\s,]+/).map(Number); vb = { x, y, w, h }; }
    const a = attrs.replace(/\s(width|height|preserveAspectRatio)="[^"]*"/g, "");
    return `<svg${a} width="100%" height="100%" preserveAspectRatio="xMidYMid meet" role="img">`;
  });
  s = s.replace(/\.C(\d+)\s*\{/g, ".dwC$1 {").replace(/class="C(\d+)"/g, 'class="dwC$1"');
  return { html: s, vb };
}

function SheetView({ svg, label }: { svg: string; label: string }) {
  const { html, vb } = useMemo(() => prepSvg(svg), [svg]);
  const vbKey = `${vb.w}x${vb.h}`;
  const [view, setView] = useState<View | null>(null);
  const [pxW, setPxW] = useState(900);
  const box = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; y: number; v: View; moved: boolean } | null>(null);
  const v = view ?? vb;
  useEffect(() => { setView(null); }, [vbKey]);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setPxW(Math.max(240, el.clientWidth)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const pxH = Math.min(pxW * vb.h / vb.w, Math.max(360, window.innerHeight * 0.72));
  const k = Math.max(v.w / pxW, v.h / pxH);
  useLayoutEffect(() => { box.current?.querySelector("svg")?.setAttribute("viewBox", `${v.x} ${v.y} ${v.w} ${v.h}`); }, [html, v.x, v.y, v.w, v.h]);
  const vRef = useRef(v);
  vRef.current = v;
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      const cur = vRef.current;
      const f = Math.exp(Math.sign(e.deltaY) * Math.min(Math.abs(e.deltaY), 120) / 120 * 0.18);
      const w = Math.min(Math.max(cur.w * f, vb.w / 30), vb.w * 1.5);
      const r = w / cur.w;
      const s = el.querySelector("svg");
      const ctm = s?.getScreenCTM();
      const p = ctm ? new DOMPoint(e.clientX, e.clientY).matrixTransform(ctm.inverse()) : { x: cur.x + cur.w / 2, y: cur.y + cur.h / 2 };
      setView({ x: p.x - (p.x - cur.x) * r, y: p.y - (p.y - cur.y) * r, w, h: cur.h * r });
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, [vb]);
  const zoom = (f: number) => setView({ x: v.x + v.w * (1 - f) / 2, y: v.y + v.h * (1 - f) / 2, w: v.w * f, h: v.h * f });
  return <>
    <div className="dw-stage">
      <div ref={box} className="dw-paper" style={{ height: pxH }} data-testid="dw-preview" aria-label={label} role="figure"
        onPointerDown={(e) => { (e.currentTarget as Element).setPointerCapture?.(e.pointerId); drag.current = { x: e.clientX, y: e.clientY, v, moved: false }; }}
        onPointerMove={(e) => {
          const d = drag.current;
          if (!d) return;
          const dx = e.clientX - d.x, dy = e.clientY - d.y;
          if (!d.moved && Math.hypot(dx, dy) < 3) return;
          d.moved = true;
          setView({ ...d.v, x: d.v.x - dx * k, y: d.v.y - dy * k });
        }}
        onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }}
        onDoubleClick={(e) => {
          const ctm = box.current?.querySelector("svg")?.getScreenCTM();
          if (!ctm) return;
          const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(ctm.inverse());
          setView({ x: p.x - v.w / 4, y: p.y - v.h / 4, w: v.w / 2, h: v.h / 2 });
        }}
        dangerouslySetInnerHTML={{ __html: html }} />
    </div>
    <div className="row dw-zoomrow">
      <span className="geo-zoom">
        <button className="btn" onClick={() => zoom(1 / 1.4)} aria-label="Zoom in">+</button>
        <button className="btn" onClick={() => zoom(1.4)} aria-label="Zoom out">−</button>
        <button className="btn" onClick={() => setView(null)} disabled={!view}>Fit</button>
      </span>
      <span className="muted dw-hint">Scroll to zoom, drag to move, double-click to zoom in, Fit to see the whole sheet.</span>
    </div>
  </>;
}

// ------------------------------------------------------------------ export bar
function ExportBar({ project, kind, number, nSet }: { project: Json; kind: string; number: string; nSet: number }) {
  const [dwg, setDwg] = useState<Json | null>(null);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState<{ text: string; error?: boolean } | null>(null);
  const [pathOpen, setPathOpen] = useState(false);
  const [path, setPath] = useState("");
  useEffect(() => { api.dwgStatus().then((s: Json) => { setDwg(s); setPath(s.configured || s.path || ""); }).catch(() => undefined); }, []);
  const go = async (fmt: "dxf" | "dwg" | "pdf", kinds?: string[]) => {
    const id = `${fmt}:${kinds ? "one" : "set"}`;
    setBusy(id); setMsg(null);
    try {
      const name = await downloadDrawings(fmt, project, kinds);
      if (name) setMsg({ text: `Saved ${name}` });
    } catch (e) {
      setMsg({ text: (e as Error).message, error: true });
    } finally {
      setBusy("");
    }
  };
  const savePath = async () => {
    try { const s = await api.dwgSetPath(path); setDwg(s); setMsg(s.available ? { text: "DWG converter found: DWG export is available." } : { text: "The converter was not found at that path.", error: true }); }
    catch (e) { setMsg({ text: (e as Error).message, error: true }); }
  };
  const noDwg = dwg && !dwg.available;
  const b = (fmt: "dxf" | "dwg" | "pdf", label: string, kinds?: string[]) => {
    const id = `${fmt}:${kinds ? "one" : "set"}`;
    return <button className="btn" disabled={!!busy || (fmt === "dwg" && !!noDwg) || (!kinds && !nSet)} onClick={() => go(fmt, kinds)}
      title={fmt === "dwg" && noDwg ? "DWG needs the ODA File Converter" : undefined}>{busy === id ? "Preparing…" : label}</button>;
  };
  return <div className="card dw-export" data-testid="dw-export">
    <div className="dw-exrow">
      <span className="dw-exlab">This drawing <span className="muted">({number || kindWord(kind, project)})</span></span>
      {b("dxf", "Download DXF", [kind])}{b("dwg", "Download DWG", [kind])}{b("pdf", "Download PDF", [kind])}
    </div>
    <div className="dw-exrow">
      <span className="dw-exlab">Whole set <span className="muted">({nSet} drawing{nSet === 1 ? "" : "s"} ticked)</span></span>
      {b("dxf", "DXF (zip)")}{b("dwg", "DWG (zip)")}{b("pdf", "PDF (one file)")}
    </div>
    {noDwg && <p className="dw-note"><span className="status attention">! DWG not available.</span> {dwg.help}{" "}
      <button className="dw-link" onClick={() => setPathOpen((o) => !o)}>Set converter path</button></p>}
    {noDwg && pathOpen && <div className="row dw-path">
      <input className="inp" value={path} onChange={(e) => setPath(e.target.value)} placeholder="C:\Program Files\ODA\ODAFileConverter 25.12.0\ODAFileConverter.exe"
        aria-label="Path to ODAFileConverter.exe" /><button className="btn" onClick={savePath} disabled={!path.trim()}>Save</button></div>}
    {msg && <p className={`dw-note ${msg.error ? "status fail" : "muted"}`} role={msg.error ? "alert" : "status"}>{msg.error ? "✕ " : ""}{msg.text}</p>}
    {!nSet && <p className="dw-note muted">Tick at least one drawing in the list to export the set.</p>}
  </div>;
}

// ------------------------------------------------------------------ Drawings tab
export function DrawingSet({ c }: { c: Ctx }) {
  const dr = drawingsOf(c.project);
  const [kind, setKindRaw] = useState(lastKind);
  const [page, setPage] = useState(0);
  const setKind = (k: string) => { setKindRaw(k); setPage(0); };
  const [templates] = useTemplates();
  const [sheets, setSheets] = useState<Json[] | null>(null);
  const [listErr, setListErr] = useState("");
  const [pv, setPv] = useState<Json | null>(null);
  const [loading, setLoading] = useState(true);
  const [pvErr, setPvErr] = useState("");
  const fp = useMemo(() => fingerprint(c.project), [c.project]);
  const proj = useRef(c.project);
  proj.current = c.project;
  useEffect(() => { lastKind = kind; }, [kind]);

  const setD = (patch: Json) => c.setProject({ ...c.project, drawings: { ...dr, ...patch } });
  const setSheet = (k: string, patch: Json) => setD({ sheets: dr.sheets.map((s: Json) => (s.kind === k ? { ...s, ...patch } : s)) });

  useEffect(() => {
    const hit = sheetLists.get(fp);
    if (hit) { setSheets(hit); setListErr(""); return; }
    const ac = new AbortController();
    const t = setTimeout(() => {
      serial(ac.signal, () => api.drawingSheets(proj.current, ac.signal)).then((l: Json[]) => { remember(sheetLists, fp, l, 30); setSheets(l); setListErr(""); })
        .catch((e) => { if (!ac.signal.aborted) setListErr((e as Error).message); });
    }, 350);
    return () => { clearTimeout(t); ac.abort(); };
  }, [fp]);

  const key = `${kind}|${page}|${fp}`;
  useEffect(() => {
    const hit = previews.get(key);
    if (hit) { setPv(hit); setLoading(false); setPvErr(""); return; }
    setLoading(true);
    const ac = new AbortController();
    const t = setTimeout(() => {
      serial(ac.signal, () => api.drawingPreview(proj.current, kind, ac.signal, page)).then((r: Json) => {
        const v = { ...r, kind, page };
        remember(previews, key, v, 12); setPv(v); setPvErr(""); setLoading(false);
      }).catch((e) => { if (!ac.signal.aborted) { setPvErr((e as Error).message); setLoading(false); } });
    }, 450);
    return () => { clearTimeout(t); ac.abort(); };
  }, [key]);

  const info = (k: string): Json | undefined => sheets?.find((s) => s.kind === k);
  const pagesOf = (k: string): Json[] => sheets?.filter((s) => s.kind === k) ?? [];
  const sh: Json = dr.sheets.find((s: Json) => s.kind === kind);
  const cur = pagesOf(kind)[page] ?? info(kind);
  const nSet = dr.sheets.filter((s: Json) => s.include).length;
  const tplName = (id: string) => templates.find((t) => t.id === id)?.name ?? (id === "builtin" ? "Built-in (ISO 7200)" : id);
  const usesTemplate = (sh.template || dr.template || "builtin") !== "builtin";
  const isTable = kind === "nozzles";

  const revs: Json[] = sh.revisions ?? [];
  const setRev = (i: number, patch: Json) => setSheet(kind, { revisions: revs.map((r, j) => (j === i ? { ...r, ...patch } : r)) });
  const addRev = () => setSheet(kind, { revisions: [...revs, { rev: nextRev(revs[revs.length - 1]?.rev ?? ""), date: today(), description: "", by: dr.drawn_by ?? "" }] });

  return <>
    {c.stale && <p className="status attention dw-stale">! The inputs changed since the last run: the drawings are made from the current inputs.</p>}
    <div className="dw-grid">
      <div className="card dw-list">
        <h3>Drawing set</h3>
        {listErr && <p className="status fail dw-note" role="alert">✕ {listErr}</p>}
        <ul data-testid="dw-sheets">
          {dr.sheets.map((s: Json) => {
            const i = info(s.kind);
            const warn: string[] = [...(i?.warnings ?? []), ...(i?.missing_tags?.length ? [`Template fields without a value: ${i.missing_tags.join(", ")}`] : [])];
            return <li key={s.kind} className={`${s.kind === kind ? "on" : ""} ${s.include ? "" : "off"}`}>
              <input type="checkbox" checked={!!s.include} onChange={(e) => setSheet(s.kind, { include: e.target.checked })}
                aria-label={`Include ${i?.title ?? kindWord(s.kind, c.project)} in the set`} title="Include in the set" />
              <button className="dw-pick" onClick={() => setKind(s.kind)} aria-pressed={s.kind === kind}>
                <span className="dw-no">{i?.number ?? (s.number || "…")}</span>
                <span className="dw-ti">{i?.title ?? (s.title || kindWord(s.kind, c.project))}</span>
                <span className="dw-meta">{i ? <>{pagesOf(s.kind).length > 1 && `${pagesOf(s.kind).length} sheets · `}{i.size} {i.orientation}{i.scale ? ` · ${i.scale_text}` : " · no scale"} · Rev {i.rev}</> : "…"}{!s.include && " · not in the set"}</span>
                {warn.length > 0 && <span className="dw-warn"><i aria-hidden="true">!</i>{warn.join(" · ")}</span>}
              </button>
            </li>;
          })}
        </ul>
        <p className="muted dw-note">Tick the drawings that go into the set. Numbers, titles and scales shown are the ones the drawing uses (automatic unless set).</p>
      </div>
      <div className="dw-main">
        <ExportBar project={c.project} kind={kind} number={cur?.number ?? ""} nSet={nSet} />
        <div className="card">
          <div className="row dw-head">
            <h3 style={{ margin: 0 }}>{cur ? `${cur.number} · ${cur.title}` : kindWord(kind, c.project)}</h3>
            {cur && <span className="muted">{cur.size} {cur.orientation} · {Math.round(cur.width_mm)} × {Math.round(cur.height_mm)} mm · scale {cur.scale ? cur.scale_text : "none (table)"} · title block: {tplName(cur.template)}</span>}
          </div>
          {pvErr && <p className="status fail dw-note" role="alert">✕ The preview could not be drawn: {pvErr}</p>}
          {pagesOf(kind).length > 1 && <div className="seg dw-pages" role="tablist" aria-label="Sheets of this drawing">
            {pagesOf(kind).map((p, j) => <button key={j} role="tab" aria-selected={j === page} className={j === page ? "on" : ""} onClick={() => setPage(j)}>{p.number}</button>)}</div>}
          {pv && pv.kind === kind && pv.page === page ? <div className={`dw-pv ${loading ? "busy" : ""}`}>
            <SheetView svg={pv.svg} label={`Preview of ${pv.info?.title ?? kindWord(kind, c.project)}`} />
            {loading && <div className="dw-loading" role="status"><span className="spin" />Loading…</div>}
          </div> : !pvErr && <div className="dw-stage dw-empty" role="status"><span className="spin" />Loading…</div>}
          {(pv?.info?.warnings?.length ?? 0) > 0 && pv.kind === kind && <ul className="dw-warns">{pv.info.warnings.map((w: string) => <li key={w} className="status attention">! {w}</li>)}</ul>}
        </div>
        <div className="card dw-settings">
          <h3>Sheet settings <span className="muted">· {kindWord(kind, c.project)}</span></h3>
          <div className="geo-form">
            <label><span>Sheet size</span>
              <select className="inp" value={sh.size} onChange={(e) => setSheet(kind, { size: e.target.value })} disabled={usesTemplate} aria-label="Sheet size">
                <option value="auto">Automatic{cur && !usesTemplate ? ` (now ${cur.size})` : ""}</option>
                {SIZES.map((z) => <option key={z} value={z}>{z}</option>)}</select>
              <small className="muted">{usesTemplate ? "Set by the template" : "Automatic: the smallest of A3–A0 the views fit at a usual scale"}</small></label>
            <label><span>Orientation</span>
              <select className="inp" value={sh.orientation} onChange={(e) => setSheet(kind, { orientation: e.target.value })} disabled={usesTemplate} aria-label="Orientation">
                <option value="landscape">Landscape</option><option value="portrait">Portrait</option></select>
              {usesTemplate && <small className="muted">Set by the template</small>}</label>
            <label><span>Scale</span>
              <select className="inp" value={sh.scale ?? ""} disabled={isTable} aria-label="Scale" onChange={(e) => setSheet(kind, { scale: e.target.value === "" ? null : parseFloat(e.target.value) })}>
                <option value="">Automatic{cur?.scale && !sh.scale ? ` (now ${cur.scale_text})` : ""}</option>
                {[...SCALES, ...(sh.scale && !SCALES.includes(sh.scale) ? [sh.scale] : [])].map((s) => <option key={s} value={s}>{scaleWord(s)}</option>)}</select>
              <small className="muted">{isTable ? "Table sheet: no scale" : "ISO 5455 scales; automatic picks the largest that fits"}</small></label>
            <label><span>Drawing number</span>
              <TextField value={sh.number} onCommit={(v) => setSheet(kind, { number: v.trim() })} placeholder={`automatic: ${cur && !sh.number ? cur.number : `${dr.number_prefix}-…`}`} aria-label="Drawing number" /></label>
            <label><span>Title</span>
              <TextField value={sh.title} onCommit={(v) => setSheet(kind, { title: v })} placeholder={`automatic: ${kindWord(kind, c.project)}`} aria-label="Drawing title" /></label>
            <label><span>Status</span>
              <TextField value={sh.status} onCommit={(v) => setSheet(kind, { status: v })} placeholder={`automatic: ${dr.preliminary_mark ? "Preliminary" : "For information"}`} aria-label="Drawing status" /></label>
            <label><span>Title block / template</span>
              <select className="inp" value={sh.template} aria-label="Title block / template" onChange={(e) => setSheet(kind, { template: e.target.value })}>
                <option value="">Project default ({tplName(dr.template || "builtin")})</option>
                {templates.map((t) => <option key={t.id} value={t.id}>{t.name}{t.id !== "builtin" ? ` · ${t.size} ${t.orientation}` : ""}</option>)}</select>
              <small className="muted">Templates are added in the Title block &amp; templates tab</small></label>
          </div>
          <h3 className="dw-sub">Revisions</h3>
          <div className="scroll"><table className="t dw-revs" data-testid="dw-revisions">
            <thead><tr><th>Rev</th><th>Date</th><th>Description</th><th>By</th><th><span className="sr">Delete</span></th></tr></thead>
            <tbody>{revs.map((r, i) => <tr key={i}>
              <td><TextField className="inp dw-rev" value={r.rev} onCommit={(v) => setRev(i, { rev: v.trim() })} aria-label={`Revision ${i + 1}: letter`} /></td>
              <td><TextField className="inp dw-date" value={r.date} onCommit={(v) => setRev(i, { date: v.trim() })} placeholder="today" aria-label={`Revision ${i + 1}: date`} /></td>
              <td><TextField className="inp dw-desc" value={r.description} onCommit={(v) => setRev(i, { description: v })} aria-label={`Revision ${i + 1}: description`} /></td>
              <td><TextField className="inp dw-by" value={r.by} onCommit={(v) => setRev(i, { by: v })} aria-label={`Revision ${i + 1}: by`} /></td>
              <td><button className="btn tiny" onClick={() => setSheet(kind, { revisions: revs.filter((_, j) => j !== i) })} aria-label={`Delete revision ${r.rev || i + 1}`}>Delete</button></td>
            </tr>)}
              {!revs.length && <tr><td colSpan={5} className="muted">No revisions: the title block shows revision “-”.</td></tr>}</tbody>
          </table></div>
          <div className="row" style={{ marginTop: 8, marginBottom: 0 }}>
            <button className="btn" onClick={addRev}>Add revision</button>
            <span className="muted dw-hint">The last row is the current revision; the title block lists the last five. A blank date prints today’s date.</span>
          </div>
        </div>
      </div>
    </div>
  </>;
}

// ------------------------------------------------------------------ Title block & templates tab
function MappingEditor({ t, onSaved }: { t: Json; onSaved: (m: Json) => void }) {
  const [err, setErr] = useState("");
  const tags: string[] = Object.keys(t.mapping ?? {}).sort();
  const set = async (tag: string, field: string) => {
    try { onSaved(await api.drawingTemplatePatch(t.id, { mapping: { ...t.mapping, [tag]: field } })); setErr(""); }
    catch (e) { setErr((e as Error).message); }
  };
  if (!tags.length) return <p className="muted dw-note">This template has no fields: it only adds the frame. Add block attributes or texts like {"{{DWG_NO}}"} to fill it.</p>;
  return <div className="dw-map">
    <table className="t"><thead><tr><th>Tag in the template</th><th>Filled with</th><th>State</th></tr></thead>
      <tbody>{tags.map((tag) => {
        const f = t.mapping[tag];
        const ok = FIELDS.includes(f);
        return <tr key={tag} className={ok ? "" : "attention"}>
          <td className="mono">{tag}</td>
          <td><select className="inp" value={ok ? f : ""} onChange={(e) => set(tag, e.target.value)} aria-label={`Field for tag ${tag}`}>
            <option value="">Not mapped (left blank)</option>
            {FIELDS.map((x) => <option key={x} value={x}>{FIELD_WORD[x]}</option>)}</select></td>
          <td>{ok ? <span className="status pass">✓ Mapped</span> : <span className="status attention">! Unknown tag</span>}</td>
        </tr>;
      })}</tbody></table>
    {err && <p className="status fail dw-note" role="alert">✕ {err}</p>}
  </div>;
}

function DwgConverter() {
  const [s, setS] = useState<Json | null>(null);
  const [path, setPath] = useState("");
  const [msg, setMsg] = useState("");
  useEffect(() => { api.dwgStatus().then((x: Json) => { setS(x); setPath(x.configured || x.path || ""); }).catch((e) => setMsg((e as Error).message)); }, []);
  const save = async () => {
    try { const x = await api.dwgSetPath(path); setS(x); setMsg(x.available ? "Saved: the converter was found." : "Saved, but no converter was found at that path."); }
    catch (e) { setMsg((e as Error).message); }
  };
  return <div className="card" data-testid="dw-dwg">
    <h3>DWG converter (ODA File Converter)</h3>
    {s && (s.available ? <p className="status pass">✓ Found: <span className="mono dw-pathtxt">{s.path}</span></p>
      : <p className="status attention">! Not found: DWG export is not available. DXF and PDF work without it.</p>)}
    {s && <p className="muted dw-note">{s.help}</p>}
    <div className="row dw-path">
      <input className="inp" value={path} onChange={(e) => setPath(e.target.value)} placeholder="Path to ODAFileConverter.exe" aria-label="Path to ODAFileConverter.exe" />
      <button className="btn" onClick={save}>Save</button></div>
    {msg && <p className="muted dw-note" role="status">{msg}</p>}
  </div>;
}

export function TitleBlock({ c }: { c: Ctx }) {
  const dr = drawingsOf(c.project);
  const setD = (patch: Json) => c.setProject({ ...c.project, drawings: { ...dr, ...patch } });
  const [templates, reload] = useTemplates();
  const [open, setOpen] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ text: string; error?: boolean } | null>(null);
  const changed = () => { tplRev++; reload(); };
  const upload = async (f: File) => {
    setBusy(true); setMsg(null);
    try {
      const b64 = await new Promise<string>((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(",")[1] ?? ""); r.onerror = () => rej(r.error); r.readAsDataURL(f); });
      const t = await api.drawingTemplateAdd(f.name.replace(/\.dxf$/i, ""), b64);
      const n = (t.tags ?? []).length, u: string[] = t.unknown ?? [];
      setMsg({ text: `Added “${t.name}”: ${t.size} ${t.orientation} (${Math.round(t.width_mm)} × ${Math.round(t.height_mm)} mm), ${n} field${n === 1 ? "" : "s"}${n ? ` (${t.tags.join(", ")})` : ""}.${u.length ? ` Not mapped yet: ${u.join(", ")} – choose a field for each below.` : ""}` });
      if (u.length) setOpen(t.id);
      changed();
    } catch (e) {
      setMsg({ text: (e as Error).message, error: true });
    } finally {
      setBusy(false);
    }
  };
  const rename = async (t: Json, name: string) => { if (!name.trim()) return; try { await api.drawingTemplatePatch(t.id, { name: name.trim() }); changed(); } catch (e) { setMsg({ text: (e as Error).message, error: true }); } };
  const remove = async (t: Json) => {
    if (!confirm(`Delete the template “${t.name}”? Drawings that use it go back to the built-in title block.`)) return;
    try {
      await api.drawingTemplateDelete(t.id);
      if (dr.template === t.id || dr.sheets.some((s: Json) => s.template === t.id)) {
        setD({ template: dr.template === t.id ? "builtin" : dr.template, sheets: dr.sheets.map((s: Json) => (s.template === t.id ? { ...s, template: "" } : s)) });
      }
      changed();
    } catch (e) { setMsg({ text: (e as Error).message, error: true }); }
  };
  const text = (key: string, label: string, hint?: string) => <label key={key}><span>{label}</span>
    <TextField value={dr[key] ?? ""} onCommit={(v) => setD({ [key]: v })} aria-label={label} />{hint && <small className="muted">{hint}</small>}</label>;
  const def = dr.template || "builtin";

  return <>
    <div className="card" data-testid="dw-titleblock">
      <h3>Title block data</h3>
      <p className="muted dw-lede">Printed in the title block of every drawing of this project. The project name comes from the project.</p>
      <div className="geo-form">
        {text("company", "Company")}{text("client", "Client")}{text("project_no", "Project number")}{text("equipment_tag", "Equipment tag", "e.g. K-101")}
        {text("drawn_by", "Drawn by")}{text("checked_by", "Checked by")}{text("approved_by", "Approved by")}
        {text("number_prefix", "Drawing number prefix", `Numbers become ${dr.number_prefix || "CF"}-GA-001, ${dr.number_prefix || "CF"}-XS-001 …`)}
        <label><span>Projection</span>
          <select className="inp" value={dr.projection} onChange={(e) => setD({ projection: e.target.value })}>
            <option value="first">First angle (ISO)</option><option value="third">Third angle</option></select>
          <small className="muted">{dr.projection === "first" ? "First angle (ISO, Europe): the view from the left is drawn on the right of the front view." : "Third angle (US): the view from the left is drawn on the left of the front view."}</small></label>
        <label><span>DWG version</span>
          <select className="inp" value={dr.dwg_version} onChange={(e) => setD({ dwg_version: e.target.value })}>
            {DWG_VERSIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
          <small className="muted">For DWG export; older versions open in older CAD programs</small></label>
        <div className="dw-check"><span>Preliminary mark</span>
          <label><input type="checkbox" checked={!!dr.preliminary_mark} onChange={(e) => setD({ preliminary_mark: e.target.checked })} />
            “Preliminary – not for construction”</label>
          <small className="muted">Printed across the top of every drawing until you untick it</small></div>
      </div>
    </div>

    <div className="card" style={{ marginTop: 14 }} data-testid="dw-templates">
      <h3>Templates</h3>
      <p className="dw-explain">A template is a DXF file holding your frame and title block. Its fields are block attributes or texts like {"{{DWG_NO}}"} and {"{{PROJECT}}"},
        filled from the project; you map unknown tags once. The drawings keep clear of the title-block area.</p>
      <div className="row">
        <label className={`btn primary ${busy ? "disabled" : ""}`}>{busy ? "Reading…" : "Add template (DXF)"}
          <input type="file" accept=".dxf" hidden disabled={busy} data-testid="dw-tpl-file" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) upload(f); }} /></label>
        <span className="muted dw-hint">Saved in the app’s data folder and available to every project.</span>
      </div>
      {msg && <p className={`dw-note ${msg.error ? "status fail" : "status pass"}`} role={msg.error ? "alert" : "status"}>{msg.error ? "✕ " : "✓ "}{msg.text}</p>}
      <div className="scroll"><table className="t dw-tpls">
        <thead><tr><th>Name</th><th>Sheet</th><th>Fields</th><th>Not mapped</th><th>Project default</th><th><span className="sr">Actions</span></th></tr></thead>
        <tbody>{templates.map((t) => {
          const builtin = t.id === "builtin";
          const unk: string[] = t.unknown ?? [];
          return [<tr key={t.id} className={unk.length ? "attention" : ""} data-name={t.name}>
            <td>{builtin ? t.name : <TextField className="inp dw-name" value={t.name} onCommit={(v) => rename(t, v)} aria-label={`Name of template ${t.name}`} />}
              {!builtin && t.added && <div className="muted dw-added">added {t.added}</div>}</td>
            <td>{builtin ? "A4–A0, either way" : `${t.size} ${t.orientation} · ${Math.round(t.width_mm)} × ${Math.round(t.height_mm)} mm`}</td>
            <td className="n">{builtin ? "ISO 7200" : (t.tags ?? []).length}</td>
            <td>{builtin ? "–" : unk.length ? <span className="status attention">! {unk.join(", ")}</span> : <span className="status pass">✓ none</span>}</td>
            <td>{def === t.id ? <span className="status pass">✓ Project default</span>
              : <button className="btn tiny" onClick={() => setD({ template: t.id })}>Use as project default</button>}</td>
            <td className="dw-acts">{!builtin && <>
              <button className="btn tiny" onClick={() => setOpen(open === t.id ? null : t.id)} aria-expanded={open === t.id}>{open === t.id ? "Close mapping" : "Edit mapping"}</button>
              <button className="btn tiny" onClick={() => remove(t)}>Delete</button></>}</td>
          </tr>,
          open === t.id && !builtin ? <tr key={`${t.id}:map`} className="dw-maprow"><td colSpan={6}>
            <MappingEditor t={t} onSaved={() => changed()} /></td></tr> : null];
        })}</tbody>
      </table></div>
    </div>
    <div style={{ marginTop: 14 }}><DwgConverter /></div>
  </>;
}
