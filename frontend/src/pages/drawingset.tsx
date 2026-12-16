// 0.7.3: page kit – the sheet list, settings and revisions in the inputs column, the export and the preview on the right.
// 0.6.4: the drawing set on the Drawings & 3D model page – the sheet list with a live preview, per-sheet settings and revisions,
// the export bar (DXF / DWG / PDF), the title-block data and the template library.
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type InputHTMLAttributes } from "react";
import { api, downloadDrawings, type Json } from "../api";
import { hash, stable } from "./fingerprint";
import type { Ctx } from "./common";
import { Field, Fold, InputsPanel, Panel, ResultTable, Seg, Skeleton, SplitLayout } from "../kit/kit";
import { BlurText, StatusMark } from "./kc3";

// ------------------------------------------------------------------ constants
const KINDS = ["gad", "section", "rotor", "stator", "assembly", "impeller", "nozzles"] as const;
const KIND_WORD: Record<string, string> = { gad: "General arrangement", section: "Cross-section", rotor: "Rotor and shaft", stator: "Stator (diaphragms and flow path)",
  assembly: "Rotor–stator assembly", impeller: "Impellers", nozzles: "Nozzle schedule" };
/** 0.6.5: overhung and integrally geared machines have volutes in place of the diaphragms (0.7.4: drawn from the parts, with the
 *  suction cover, diffuser back wall and eye seal; one sheet per pinion). */
const kindWord = (k: string, project: Json) =>
  k === "stator" && (project?.geometry?.machine_type ?? "between_bearing") !== "between_bearing" ? "Stator (suction covers, volutes)" : KIND_WORD[k];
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
  return <input className="kc3txt" {...rest} value={v} onChange={(e) => setV(e.target.value)} onBlur={commit}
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
    <div className="kc3zoom">
      <button className="kbtn" onClick={() => zoom(1 / 1.4)} aria-label="Zoom in">+</button>
      <button className="kbtn" onClick={() => zoom(1.4)} aria-label="Zoom out">−</button>
      <button className="kbtn" onClick={() => setView(null)} disabled={!view}>FIT</button>
      <span>Scroll to zoom, drag to move, double-click to zoom in, Fit to see the whole sheet.</span>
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
    return <button className={`kbtn ${fmt === "pdf" && kinds ? "pri" : ""}`} disabled={!!busy || (fmt === "dwg" && !!noDwg) || (!kinds && !nSet)} onClick={() => go(fmt, kinds)}
      title={fmt === "dwg" && noDwg ? "DWG needs the ODA File Converter" : undefined}>{busy === id ? "PREPARING…" : label}</button>;
  };
  return <Panel title="Export" sub="DXF and PDF always; DWG with the ODA File Converter">
    <div className="kc3exp" data-testid="dw-export">
      <span className="lab">This drawing <small>({number || kindWord(kind, project)})</small></span>
      <span className="btns">{b("dxf", "DXF", [kind])}{b("dwg", "DWG", [kind])}{b("pdf", "PDF", [kind])}</span>
      <span className="lab">Whole set <small>({nSet} drawing{nSet === 1 ? "" : "s"} ticked)</small></span>
      <span className="btns">{b("dxf", "DXF (ZIP)")}{b("dwg", "DWG (ZIP)")}{b("pdf", "PDF (ONE FILE)")}</span>
    </div>
    {noDwg && <p className="kc3msg"><StatusMark s="attention" word="DWG not available." /> {dwg.help}{" "}
      <button className="kc3lnk" onClick={() => setPathOpen((o) => !o)}>Set converter path</button></p>}
    {noDwg && pathOpen && <div className="kc3path">
      <input value={path} onChange={(e) => setPath(e.target.value)} placeholder="C:\Program Files\ODA\ODAFileConverter 25.12.0\ODAFileConverter.exe"
        aria-label="Path to ODAFileConverter.exe" /><button className="kbtn" onClick={savePath} disabled={!path.trim()}>SAVE</button></div>}
    {msg && <p className={`kc3msg ${msg.error ? "bad" : ""}`} role={msg.error ? "alert" : "status"}>{msg.error ? "× " : ""}{msg.text}</p>}
    {!nSet && <p className="kc3msg">Tick at least one drawing in the list to export the set.</p>}
  </Panel>;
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

  const left = <InputsPanel page="drawingset" title="Drawing set">
    <Fold id="sheets" title="Drawings" help="c3-sheets" meta={<span>{nSet} of {dr.sheets.length} in the set</span>}>
      {listErr && <p className="kc3msg bad" role="alert">× {listErr}</p>}
      <ul className="kc3sheets" data-testid="dw-sheets">
        {dr.sheets.map((s: Json) => {
          const i = info(s.kind);
          const warn: string[] = [...(i?.warnings ?? []), ...(i?.missing_tags?.length ? [`Template fields without a value: ${i.missing_tags.join(", ")}`] : [])];
          return <li key={s.kind} className={`${s.kind === kind ? "on" : ""} ${s.include ? "" : "off"}`}>
            <input type="checkbox" checked={!!s.include} onChange={(e) => setSheet(s.kind, { include: e.target.checked })}
              aria-label={`Include ${i?.title ?? kindWord(s.kind, c.project)} in the set`} title="Include in the set" />
            <button className="dw-pick" onClick={() => setKind(s.kind)} aria-pressed={s.kind === kind}>
              <span className="no">{i?.number ?? (s.number || "…")}</span>
              <span className="ti">{i?.title ?? (s.title || kindWord(s.kind, c.project))}</span>
              <span className="meta">{i ? <>{pagesOf(s.kind).length > 1 && `${pagesOf(s.kind).length} sheets · `}{i.size} {i.orientation}{i.scale ? ` · ${i.scale_text}` : " · no scale"} · Rev {i.rev}</> : "…"}{!s.include && " · not in the set"}</span>
              {warn.length > 0 && <span className="warn">▲ {warn.join(" · ")}</span>}
            </button>
          </li>;
        })}
      </ul>
      <p className="kc3msg">Tick the drawings that go into the set. Numbers, titles and scales shown are the ones the drawing uses (automatic unless set).</p>
    </Fold>
    <Fold id="sheet" title={<>Sheet settings · {kindWord(kind, c.project)}</>} help="c3-sheet">
      {usesTemplate ? <Field label="Sheet size" value={cur?.size ?? sh.size} hint="Set by the template" />
        : <Field label="Sheet size" value={sh.size} options={[["auto", `Automatic${cur ? ` (now ${cur.size})` : ""}`], ...SIZES.map((z) => [z, z] as [string, string])]}
          hint="Automatic: the smallest of A3–A0 the views fit at a usual scale" onChange={(v) => setSheet(kind, { size: v })} />}
      {usesTemplate ? <Field label="Orientation" value={cur?.orientation ?? sh.orientation} hint="Set by the template" />
        : <Field label="Orientation" value={sh.orientation} options={[["landscape", "Landscape"], ["portrait", "Portrait"]]} onChange={(v) => setSheet(kind, { orientation: v })} />}
      {isTable ? <Field label="Scale" value="none" hint="Table sheet: no scale" />
        : <Field label="Scale" value={sh.scale == null ? "" : String(sh.scale)} options={[["", `Automatic${cur?.scale && !sh.scale ? ` (now ${cur.scale_text})` : ""}`],
          ...[...SCALES, ...(sh.scale && !SCALES.includes(sh.scale) ? [sh.scale] : [])].map((x) => [String(x), scaleWord(x)] as [string, string])]}
          hint="ISO 5455 scales; automatic picks the largest that fits" onChange={(v) => setSheet(kind, { scale: v === "" ? null : parseFloat(v) })} />}
      <BlurText label="Drawing number" value={sh.number} placeholder={`automatic: ${cur && !sh.number ? cur.number : `${dr.number_prefix}-…`}`} onCommit={(v) => setSheet(kind, { number: v.trim() })} />
      <BlurText label="Title" value={sh.title} placeholder={`automatic: ${kindWord(kind, c.project)}`} onCommit={(v) => setSheet(kind, { title: v })} />
      <BlurText label="Status" value={sh.status} placeholder={`automatic: ${dr.preliminary_mark ? "Preliminary" : "For information"}`} onCommit={(v) => setSheet(kind, { status: v })} />
      <Field label="Title block / template" value={sh.template} options={[["", `Project default (${tplName(dr.template || "builtin")})`],
        ...templates.map((t) => [t.id, `${t.name}${t.id !== "builtin" ? ` · ${t.size} ${t.orientation}` : ""}`] as [string, string])]}
        hint="Templates are added in the Title block & templates tab" onChange={(v) => setSheet(kind, { template: v })} />
    </Fold>
    <Fold id="revs" title="Revisions" help="c3-revs" meta={<span>{revs.length ? `Rev ${revs[revs.length - 1].rev}` : "none"}</span>}>
      <div className="ktsc"><table className="krt kc3grid" data-testid="dw-revisions">
        <thead><tr><th className="l">Rev</th><th className="l">Date</th><th className="l">Description</th><th className="l">By</th><th><span className="sr">Delete</span></th></tr></thead>
        <tbody>{revs.map((r, i) => <tr key={i}>
          <td><TextField style={{ width: 34 }} value={r.rev} onCommit={(v) => setRev(i, { rev: v.trim() })} aria-label={`Revision ${i + 1}: letter`} /></td>
          <td><TextField style={{ width: 84 }} value={r.date} onCommit={(v) => setRev(i, { date: v.trim() })} placeholder="today" aria-label={`Revision ${i + 1}: date`} /></td>
          <td><TextField value={r.description} onCommit={(v) => setRev(i, { description: v })} aria-label={`Revision ${i + 1}: description`} /></td>
          <td><TextField style={{ width: 48 }} value={r.by} onCommit={(v) => setRev(i, { by: v })} aria-label={`Revision ${i + 1}: by`} /></td>
          <td><button className="kbtn" onClick={() => setSheet(kind, { revisions: revs.filter((_, j) => j !== i) })} aria-label={`Delete revision ${r.rev || i + 1}`}>×</button></td>
        </tr>)}
          {!revs.length && <tr><td colSpan={5} className="l mut">No revisions: the title block shows revision “-”.</td></tr>}</tbody>
      </table></div>
      <div className="kc3acts"><button className="kbtn" onClick={addRev}>ADD REVISION</button>
        <span className="hint">The last row is the current revision; the title block lists the last five. A blank date prints today’s date.</span></div>
    </Fold>
  </InputsPanel>;

  const right = <>
    {c.stale && <p className="kc3msg">▲ The inputs changed since the last run: the drawings are made from the current inputs.</p>}
    <ExportBar project={c.project} kind={kind} number={cur?.number ?? ""} nSet={nSet} />
    <Panel title={cur ? `${cur.number} · ${cur.title}` : kindWord(kind, c.project)}
      sub={cur ? `${cur.size} ${cur.orientation} · ${Math.round(cur.width_mm)} × ${Math.round(cur.height_mm)} mm · scale ${cur.scale ? cur.scale_text : "none (table)"} · title block: ${tplName(cur.template)}` : undefined}
      tools={pagesOf(kind).length > 1 ? <Seg label="Sheets of this drawing" value={String(page)} items={pagesOf(kind).map((p, j) => [String(j), p.number] as [string, string])} onChange={(v) => setPage(+v)} /> : undefined}>
      {pvErr && <p className="kc3msg bad" role="alert">× The preview could not be drawn: {pvErr}</p>}
      {pv && pv.kind === kind && pv.page === page ? <div className={`kc3pv ${loading ? "busy" : ""}`}>
        <SheetView svg={pv.svg} label={`Preview of ${pv.info?.title ?? kindWord(kind, c.project)}`} />
        {loading && <div className="dw-loading kc3busy" role="status"><i className="kspin" />Loading…</div>}
      </div> : !pvErr && <Skeleton caption="Drawing the sheet…" rows={3} />}
      {(pv?.info?.warnings?.length ?? 0) > 0 && pv.kind === kind && <ul className="kc3ol">{pv.info.warnings.map((w: string) => <li key={w}><StatusMark s="attention" word={w} /></li>)}</ul>}
    </Panel>
  </>;
  return <SplitLayout page="drawingset" left={left} right={right} />;
}

// ------------------------------------------------------------------ Title block & templates tab
function MappingEditor({ t, onSaved }: { t: Json; onSaved: (m: Json) => void }) {
  const [err, setErr] = useState("");
  const tags: string[] = Object.keys(t.mapping ?? {}).sort();
  const set = async (tag: string, field: string) => {
    try { onSaved(await api.drawingTemplatePatch(t.id, { mapping: { ...t.mapping, [tag]: field } })); setErr(""); }
    catch (e) { setErr((e as Error).message); }
  };
  if (!tags.length) return <p className="kc3msg">This template has no fields: it only adds the frame. Add block attributes or texts like {"{{DWG_NO}}"} to fill it.</p>;
  return <div className="kc3map">
    <table className="krt kc3grid"><thead><tr><th className="l">Tag in the template</th><th className="l">Filled with</th><th className="l">State</th></tr></thead>
      <tbody>{tags.map((tag) => {
        const f = t.mapping[tag];
        const ok = FIELDS.includes(f);
        return <tr key={tag}>
          <td className="l mono">{tag}</td>
          <td className="l"><select className="kc3sel" value={ok ? f : ""} onChange={(e) => set(tag, e.target.value)} aria-label={`Field for tag ${tag}`}>
            <option value="">Not mapped (left blank)</option>
            {FIELDS.map((x) => <option key={x} value={x}>{FIELD_WORD[x]}</option>)}</select></td>
          <td className="l">{ok ? <StatusMark s="pass" word="Mapped" /> : <StatusMark s="attention" word="Unknown tag" />}</td>
        </tr>;
      })}</tbody></table>
    {err && <p className="kc3msg bad" role="alert">× {err}</p>}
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
  return <section className="kpanel" data-testid="dw-dwg"><div className="tb"><h3>DWG converter (ODA File Converter)</h3></div><div className="bd">
    {s && (s.available ? <p className="kc3msg"><StatusMark s="pass" word="Found:" /> <span className="mono">{s.path}</span></p>
      : <p className="kc3msg"><StatusMark s="attention" word="Not found: DWG export is not available. DXF and PDF work without it." /></p>)}
    {s && <p className="kc3msg">{s.help}</p>}
    <div className="kc3path">
      <input value={path} onChange={(e) => setPath(e.target.value)} placeholder="Path to ODAFileConverter.exe" aria-label="Path to ODAFileConverter.exe" />
      <button className="kbtn" onClick={save}>SAVE</button></div>
    {msg && <p className="kc3msg" role="status">{msg}</p>}
  </div></section>;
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
  const text = (key: string, label: string, hint?: string) => <BlurText key={key} label={label} value={dr[key] ?? ""} hint={hint} onCommit={(v) => setD({ [key]: v })} />;
  const def = dr.template || "builtin";

  const left = <InputsPanel page="titleblock" title="Title block">
    <div data-testid="dw-titleblock">
      <Fold id="data" title="Title block data" help="c3-titleblock">
        <p className="kc3msg" style={{ marginTop: 0 }}>Printed in the title block of every drawing of this project. The project name comes from the project.</p>
        {text("company", "Company")}{text("client", "Client")}{text("project_no", "Project number")}{text("equipment_tag", "Equipment tag", "e.g. K-101")}
        {text("drawn_by", "Drawn by")}{text("checked_by", "Checked by")}{text("approved_by", "Approved by")}
        {text("number_prefix", "Number prefix", `Numbers become ${dr.number_prefix || "CF"}-GA-001, ${dr.number_prefix || "CF"}-XS-001 …`)}
      </Fold>
      <Fold id="style" title="Projection and output" help="c3-titleblock">
        <Field label="Projection" value={dr.projection} options={[["first", "First angle (ISO)"], ["third", "Third angle"]]} onChange={(v) => setD({ projection: v })}
          hint={dr.projection === "first" ? "First angle (ISO, Europe): the view from the left is drawn on the right of the front view." : "Third angle (US): the view from the left is drawn on the left of the front view."} />
        <Field label="DWG version" value={dr.dwg_version} options={DWG_VERSIONS} onChange={(v) => setD({ dwg_version: v })} hint="For DWG export; older versions open in older CAD programs" />
        <Field label="Preliminary mark" value={!!dr.preliminary_mark} onChange={(v) => setD({ preliminary_mark: v })}
          hint="“Preliminary – not for construction” across the top of every drawing until you untick it" />
      </Fold>
    </div>
  </InputsPanel>;

  const right = <>
    <ResultTable testid="dw-templates" title="Templates" sub="Saved in the app’s data folder and available to every project" rows={templates}
      tools={<label className={`kbtn pri ${busy ? "disabled" : ""}`}>{busy ? "READING…" : "ADD TEMPLATE (DXF)"}
        <input type="file" accept=".dxf" hidden disabled={busy} data-testid="dw-tpl-file" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) upload(f); }} /></label>}
      mark={(t) => ((t.unknown ?? []).length ? "att" : "ok")}
      cols={[
        { key: "n", label: "Name", text: true, get: (t) => (t.id === "builtin" ? t.name : <span data-name={t.name}><TextField value={t.name} onCommit={(v) => rename(t, v)} aria-label={`Name of template ${t.name}`} />
          {t.added && <small className="mut"> added {t.added}</small>}</span>), csv: (t) => t.name },
        { key: "s", label: "Sheet", text: true, get: (t) => (t.id === "builtin" ? "A4–A0, either way" : `${t.size} ${t.orientation} · ${Math.round(t.width_mm)} × ${Math.round(t.height_mm)} mm`) },
        { key: "f", label: "Fields", text: true, get: (t) => (t.id === "builtin" ? "ISO 7200" : String((t.tags ?? []).length)) },
        { key: "u", label: "Not mapped", text: true, get: (t) => (t.id === "builtin" ? "–" : (t.unknown ?? []).length ? <StatusMark s="attention" word={t.unknown.join(", ")} /> : <StatusMark s="pass" word="none" />),
          csv: (t) => (t.unknown ?? []).join(" ") },
        { key: "d", label: "Project default", text: true, get: (t) => (def === t.id ? <StatusMark s="pass" word="Project default" />
          : <button className="kbtn" onClick={() => setD({ template: t.id })}>USE AS DEFAULT</button>), csv: (t) => (def === t.id ? "yes" : "") },
        { key: "a", label: "", text: true, get: (t) => (t.id === "builtin" ? "" : <span className="kc3tools">
          <button className="kbtn" onClick={() => setOpen(open === t.id ? null : t.id)} aria-expanded={open === t.id}>{open === t.id ? "CLOSE MAPPING" : "EDIT MAPPING"}</button>
          <button className="kbtn" onClick={() => remove(t)}>DELETE</button></span>), csv: () => "" },
      ]}
      foot={<span>A template is a DXF file holding your frame and title block. Its fields are block attributes or texts like {"{{DWG_NO}}"} and {"{{PROJECT}}"},
        filled from the project; you map unknown tags once. The drawings keep clear of the title-block area.</span>} />
    {msg && <p className={`kc3msg ${msg.error ? "bad" : ""}`} role={msg.error ? "alert" : "status"}>{msg.error ? "× " : "✓ "}{msg.text}</p>}
    {(() => { const t = templates.find((x) => x.id === open && x.id !== "builtin"); return t ? <Panel title={`Field mapping · ${t.name}`} tools={<button className="kbtn" onClick={() => setOpen(null)}>CLOSE</button>}>
      <MappingEditor t={t} onSaved={() => changed()} /></Panel> : null; })()}
    <DwgConverter />
  </>;
  return <SplitLayout page="titleblock" left={left} right={right} />;
}
