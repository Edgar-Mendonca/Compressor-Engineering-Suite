// CentriForge 0.7.2 page kit: the building blocks of every page interior (mock-ups mock072, approved design).
// PageHeader, CheckBar, SplitLayout, InputsPanel + Fold + Field, UnitSwitch, ResultTable, ChartFrame, KpiStrip, Panel,
// EmptyState and Skeleton. kit.css is imported here, once. Values are SI in the project and the results; the kit shows them
// in the project's unit system (units.ts).
import { createContext, useContext, useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import type { Json } from "../api";
import { Val } from "../components/Calc";
import { Plot, type PlotApi, type PlotNear } from "../components/Plot";
import { saveBlob, toast } from "../files";
import { splitUnit, useAskedTab } from "../pages/common";
import { helpCard } from "../shell/helpui";
import { isStale, ls, run, setProject, store, type State } from "../store";
import { toDatumPlot } from "./datumplot";
import { registerHelp } from "./khelp";
import "./khelp_c3";
import { digitsIn, kfmt, kparse, systemOf, toSI, toShown, unitIn, type System } from "./units";
import "./kit.css";

export { kfmt } from "./units";
registerHelp();

// ---------------------------------------------------------------- store, unit system, time of the run
/** The time each set of results arrived (for "Results of run HH:MM"). */
const runAt = new WeakMap<object, number>();
let lastRes: Json = null;
store.subscribe(() => { const r = store.get().results; if (r && r !== lastRes) { lastRes = r; if (!runAt.has(r)) runAt.set(r, Date.now()); } });

export function useKit() {
  const s: State = useSyncExternalStore(store.subscribe, store.get);
  const sys = systemOf(s.project);
  const setSys = (u: System) => { const p = store.get().project; if (p && systemOf(p) !== u) setProject({ ...p, datasheet: { ...(p.datasheet ?? {}), units: u } }); };
  return { s, project: s.project, results: s.results, running: s.running, stale: isStale(s), sys, setSys };
}
const UnitCtx = createContext<System>("SI");
/** The unit system for the kit parts inside (set by KitPage). */
export const useSys = () => useContext(UnitCtx);

const lsGet = (k: string) => ls.get(k);
const lsSet = (k: string, v: string) => ls.set(k, v);

// ---------------------------------------------------------------- marks
export type Mark = "ok" | "att" | "fail" | "rev" | undefined;
const GLYPH: Record<string, string> = { ok: "✓", att: "!", fail: "×", rev: "?" };
export const markOf = (status?: string): Mark => (status === "pass" ? "ok" : status === "attention" ? "att" : status === "fail" ? "fail" : status === "review" ? "rev" : undefined);
export const MarkGlyph = ({ m }: { m: Mark }) => (m ? <span className={`kmg ${m}`} aria-label={{ ok: "pass", att: "attention", fail: "fail", rev: "review" }[m]}>{GLYPH[m]}</span> : null);
const tidy = (s: unknown) => String(s ?? "").replace(/degC/g, "°C").replace(/<=/g, "≤").replace(/>=/g, "≥").replace(/\bum\b/g, "µm");

// ---------------------------------------------------------------- page, header, tabs
/** The kit page: fills the page area; header, check bar, then the body (a SplitLayout or a scrolling column). */
export function KitPage({ id, children }: { id: string; children: ReactNode }) {
  const { sys } = useKit();
  return <UnitCtx.Provider value={sys}><div className="kpg" data-kit={id} data-testid={`kit-${id}`}>{children}</div></UnitCtx.Provider>;
}

export type KTab = { id: string; label: string; n?: number | string };
/** The active in-page tab, remembered per page (and the tab the view bar or Setup asked for, once). */
export function usePageTab(page: string, tabs: KTab[], initial?: string): [string, (t: string) => void] {
  const ask = useAskedTab();
  const [tab, setTabState] = useState(() => {
    const asked = ask.next; ask.next = "";
    const saved = lsGet(`cf.tab.${page}`) ?? "";
    const ok = (t: string) => !!t && tabs.some((x) => x.id === t);
    return ok(asked) ? asked : ok(initial ?? "") ? initial! : ok(saved) ? saved : tabs[0]?.id ?? "";
  });
  const cur = tabs.some((x) => x.id === tab) ? tab : tabs[0]?.id ?? "";
  return [cur, (t: string) => { setTabState(t); lsSet(`cf.tab.${page}`, t); }];
}

const hhmm = (t: number) => new Date(t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });

/** Breadcrumb, title with its help card, in-page tabs, "Results of run HH:MM · up to date / outdated" and Run page. */
export function PageHeader({ crumb, title, help, tabs, tab, onTab, tools, runLabel = "Run page", onRun }: {
  crumb: string[]; title: string; help?: string; tabs?: KTab[]; tab?: string; onTab?: (t: string) => void; tools?: ReactNode;
  runLabel?: string | null; onRun?: () => unknown }) {
  const { project, results, running, stale } = useKit();
  const t = results ? runAt.get(results) : undefined;
  return (
    <div className="kphd">
      <div className="tt"><span className="crumb">{crumb.join(" › ")} ›</span>
        <h1>{title}{help && <button className="help" title={`What is ${title}?`} aria-label={`Help: ${title}`} onClick={() => helpCard(help)}>?</button>}</h1></div>
      {tabs && tabs.length > 1 && <div className="kptabs" role="tablist">{tabs.map((x) => (
        <button key={x.id} role="tab" aria-selected={x.id === tab} className={x.id === tab ? "on" : ""} onClick={() => onTab?.(x.id)}>
          {x.label}{x.n !== undefined && x.n !== "" && <span className="n">{x.n}</span>}</button>))}</div>}
      <div className="tools">
        {tools}
        {running ? <span className="runst"><i className="kspin" />Running…</span>
          : results ? <span className={`runst ${stale ? "old" : ""}`} title={stale ? "Inputs changed since this run" : "The results match the inputs"}>
            Results of run {t ? hhmm(t) : "–"} · {stale ? "outdated" : "up to date"}</span>
            : <span className="runst">Not run yet</span>}
        {runLabel && <button className="kbtn pri" disabled={running || !project} data-testid="run-page"
          title="Run the analysis this page shows (the run updates every page)" onClick={() => (onRun ? onRun() : project && run(project))}>
          <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M3 1.5v9l7.5-4.5z" fill="currentColor" /></svg>{runLabel.toUpperCase()}</button>}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- check bar
/**
 * One line under the header: the counts as chips (each opens the list of those checks), and the first problem quoted with
 * Show (the page scrolls to it, or the list opens on it).
 */
export function CheckBar({ items, onShow, empty = "Run the analysis to see the checks of this page." }: {
  items: Json[]; onShow?: (item: Json) => boolean | void; empty?: string }) {
  const [open, setOpen] = useState<string | null>(null);
  const [hl, setHl] = useState<Json>(null);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const f = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(null); };
    document.addEventListener("mousedown", f);
    return () => document.removeEventListener("mousedown", f);
  }, [open]);
  const n = (s: string) => items.filter((i) => i.status === s).length;
  const c = { pass: n("pass"), attention: n("attention"), fail: n("fail"), review: n("review") };
  const first = items.find((i) => i.status === "fail") ?? items.find((i) => i.status === "attention");
  const order: Record<string, number> = { fail: 0, attention: 1, review: 2, pass: 3 };
  const list = (open === "all" ? [...items] : items.filter((i) => i.status === open)).sort((a, b) => (order[a.status] ?? 9) - (order[b.status] ?? 9));
  const chip = (k: string, cls: string, label: string, v: number) => (
    <button className={`kchip ${cls} ${v ? "" : "zero"} ${open === k ? "on" : ""}`} aria-pressed={open === k} onClick={() => setOpen(open === k ? null : k)}>{label}</button>);
  return (
    <div className="kcbar" ref={box} data-testid="checkbar">
      <span className="cl">Checks</span>
      {!items.length ? <span className="sum">{empty}</span> : <>
        <span className="sum"><b>{items.length}</b> check{items.length === 1 ? "" : "s"} · {c.pass} pass{c.attention ? ` · ${c.attention} attention` : ""}{c.fail ? ` · ${c.fail} fail` : ""}{c.review ? ` · ${c.review} review` : ""}</span>
        {chip("all", "", `All ${items.length}`, items.length)}
        {chip("pass", "ok", `✓ ${c.pass} pass`, c.pass)}
        {chip("attention", "att", `! ${c.attention} attention`, c.attention)}
        {chip("fail", "bad", `× ${c.fail} fail`, c.fail)}
        {first ? <span className={`first ${first.status === "fail" ? "bad" : ""}`} title={`${tidy(first.check)}: ${tidy(first.value)} (limit ${tidy(first.criterion)})`}>
          <span aria-hidden="true">{first.status === "fail" ? "×" : "▲"}</span><span><b>{tidy(first.check)}</b> : {tidy(first.value)} against {tidy(first.criterion)}</span>
          <button className="klnk" onClick={() => { if (!onShow?.(first)) { setHl(first); setOpen(first.status); } }}>Show</button></span>
          : <span className="allok">All checks pass</span>}
      </>}
      {open && list.length > 0 && <div className="kcpop" role="dialog" aria-label="Checks">
        <table><tbody>{list.map((i, k) => (
          <tr key={k} className={i === hl ? "hl" : ""}><td style={{ width: 24 }}><MarkGlyph m={markOf(i.status)} /></td>
            <td>{tidy(i.check)}{i.note && <span className="note">{tidy(i.note)}</span>}</td><td className="v">{tidy(i.value)}</td>
            <td className="c">{tidy(i.criterion)}</td><td className="c">{i.reference}</td></tr>))}</tbody></table></div>}
    </div>
  );
}

// ---------------------------------------------------------------- split layout
const IN_DEF = 340, IN_MIN = 260, IN_MAX = 520;
/** Inputs left, results right; drag the handle (260–520 px, double-click resets), the width is remembered per page. */
export function SplitLayout({ page, left, right }: { page: string; left: ReactNode; right: ReactNode }) {
  const key = `cf.split.${page}`;
  const [w, setW] = useState(() => { const v = Number(lsGet(key)); return v >= IN_MIN && v <= IN_MAX ? v : IN_DEF; });
  const [closed, setClosed] = useState(() => lsGet(`${key}.closed`) === "1");
  const [drag, setDrag] = useState(false);
  const save = (v: number) => lsSet(key, String(Math.round(v)));
  const down = (e: React.PointerEvent) => {
    if (closed) return;
    const x0 = e.clientX, w0 = w;
    const z = (document.querySelector(".pgscroll .content") as HTMLElement | null)?.style.zoom;
    const k = z ? Number(z) || 1 : 1;
    setDrag(true);
    let last = w0;
    const move = (ev: PointerEvent) => { last = Math.max(IN_MIN, Math.min(IN_MAX, w0 + (ev.clientX - x0) / k)); setW(last); };
    const up = () => { setDrag(false); save(last); window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
  };
  const toggle = () => { setClosed(!closed); lsSet(`${key}.closed`, closed ? "0" : "1"); };
  return (
    <div className={`ksplit ${closed ? "closed" : ""}`} style={{ ["--inw" as string]: `${w}px` }}>
      {closed ? <button className="kin" title="Show the inputs" onClick={toggle}><span className="kstrip-closed">Inputs ›</span></button> : left}
      <div className={`krh ${drag ? "drag" : ""}`} role="separator" aria-orientation="vertical" aria-label="Resize the inputs column"
        title="Drag to resize · double-click: default width · Alt+click: fold the inputs"
        onPointerDown={(e) => (e.altKey ? toggle() : down(e))} onDoubleClick={() => { setW(IN_DEF); save(IN_DEF); }}><i /></div>
      <div className="kres">{right}</div>
    </div>
  );
}

// ---------------------------------------------------------------- inputs column, fold groups, unit switch
export function UnitSwitch() {
  const { sys, setSys } = useKit();
  return (
    <span className="kusw" role="group" aria-label="Units" title="Units shown on the pages (stored values stay SI); also on the Performance datasheet">
      {(["SI", "US"] as const).map((u) => <button key={u} className={sys === u ? "on" : ""} aria-pressed={sys === u} onClick={() => setSys(u)}>{u}</button>)}
    </span>
  );
}

const FoldCtx = createContext<{ page: string; gen: number; all: boolean | null }>({ page: "", gen: 0, all: null });
/** The inputs column: INPUTS, the unit switch, Collapse all / Expand all, then the fold groups. */
export function InputsPanel({ page, children, title = "Inputs" }: { page: string; children: ReactNode; title?: string }) {
  const key = `cf.fold.${page}.all`;
  const [all, setAll] = useState<boolean | null>(null);
  const [gen, setGen] = useState(0);
  const allOpen = all ?? lsGet(key) !== "0";
  const set = (open: boolean) => { lsSet(key, open ? "1" : "0"); setAll(open); setGen(gen + 1); };
  return (
    <div className="kin" data-testid="inputs">
      <div className="ih"><b>{title}</b><UnitSwitch />
        <button className="klnk" onClick={() => set(!allOpen)}>{allOpen ? "Collapse all" : "Expand all"}</button></div>
      <div className="ib"><FoldCtx.Provider value={{ page, gen, all }}>{children}</FoldCtx.Provider></div>
    </div>
  );
}
/** Counts for a fold header: ✓ n ▲ n × n. */
export const foldMeta = (ok: number, att = 0, err = 0) => <>{ok > 0 && <span className="k">✓ {ok}</span>}{att > 0 && <span className="w">▲ {att}</span>}{err > 0 && <span className="e">× {err}</span>}</>;
/** A fold group; its open state is remembered per page. */
export function Fold({ id, title, meta, help, children, open: dflt = true }: { id: string; title: ReactNode; meta?: ReactNode; help?: string; children: ReactNode; open?: boolean }) {
  const { page, gen, all } = useContext(FoldCtx);
  const key = `cf.fold.${page}.${id}`;
  const read = () => { const v = lsGet(key); return v === null ? dflt : v === "1"; };
  const [open, setOpen] = useState(read);
  useEffect(() => { if (gen && all !== null) { setOpen(all); lsSet(key, all ? "1" : "0"); } }, [gen]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <details className="kfold" open={open} data-fold={id} onToggle={(e) => { const o = (e.target as HTMLDetailsElement).open; if (o !== open) { setOpen(o); lsSet(key, o ? "1" : "0"); } }}>
      <summary>{title}{help && <button className="help" title="What is this?" onClick={(e) => { e.preventDefault(); helpCard(help); }}>?</button>}<span className="meta">{meta}</span></summary>
      {open && <div className="fbd">{children}</div>}
    </details>
  );
}

// ---------------------------------------------------------------- field
export type FieldProps = {
  label: ReactNode; sym?: ReactNode; title?: string;
  /** SI value (number), text, boolean or null. */
  value: unknown;
  /** SI unit (converted in US); "" or "-" for dimensionless. */
  unit?: string; nd?: number;
  /** Where the value comes from (under the label). */
  hint?: ReactNode;
  /** Valid range in SI: outside it the value is refused (red, not passed on). */
  range?: [number, number];
  /** Calculated or linked: dashed, read-only. */
  calc?: boolean;
  state?: "attention" | "error"; msg?: ReactNode;
  onChange?: (v: Json) => void;
  kind?: "num" | "int" | "text" | "select" | "bool";
  options?: [string, string][];
  /** Blank allowed (sent as null, shown as the placeholder). */
  nullable?: boolean; placeholder?: string; wide?: boolean; testid?: string;
  /** Something after the unit (e.g. a remove button). */
  after?: ReactNode;
};
/** One input: label + symbol, the value box (right-aligned, tabular), the unit, the hint and the valid range; attention and error
 *  states carry a message. */
export function Field(f: FieldProps) {
  const sys = useSys();
  const kind = f.kind ?? (f.options ? "select" : typeof f.value === "boolean" ? "bool" : typeof f.value === "string" && !f.unit ? "text" : "num");
  const unit = f.unit && f.unit !== "-" ? f.unit : "";
  const uShown = unit ? unitIn(unit, sys) : f.unit === "-" ? "–" : "";
  const nd = kind === "int" ? 0 : digitsIn(f.nd ?? 2, unit, sys);
  const shown = typeof f.value === "number" && Number.isFinite(f.value) ? kfmt(toShown(f.value, unit, sys), nd) : f.value == null ? "" : String(f.value);
  const [draft, setDraft] = useState<string | null>(null);
  const [bad, setBad] = useState<string>("");
  const rng = f.range && unit ? [toShown(f.range[0], unit, sys), toShown(f.range[1], unit, sys)] : f.range;
  const rngText = !rng ? "" : !Number.isFinite(rng[1]) ? `≥ ${kfmt(rng[0], rangeDigits(rng[0]))}` : !Number.isFinite(rng[0]) ? `≤ ${kfmt(rng[1], rangeDigits(rng[1]))}`
    : `${kfmt(rng[0], rangeDigits(rng[0]))} – ${kfmt(rng[1], rangeDigits(rng[1]))}`;
  const commit = (t: string) => {
    if (kind === "text") { f.onChange?.(t); return; }
    if (t.trim() === "") { if (f.nullable) { setBad(""); f.onChange?.(null); } else setBad("A value is needed."); return; }
    const x = kparse(t);
    if (x === null) { setBad("Not a number."); return; }
    if (rng && (x < rng[0] - 1e-9 || x > rng[1] + 1e-9)) { setBad(`must be ${rngText}${uShown && uShown !== "–" ? ` ${uShown}` : ""}`); return; }
    setBad("");
    const si = toSI(x, unit, sys);
    f.onChange?.(kind === "int" ? Math.round(si) : si);
  };
  const state = bad ? "error" : f.state;
  const msg = bad ? <><span aria-hidden="true">×</span><span><b>Not accepted:</b> {bad} The page cannot run with it.</span></>
    : f.msg ? <><span aria-hidden="true">{f.state === "error" ? "×" : "▲"}</span><span>{f.msg}</span></> : null;
  let box: ReactNode;
  if (f.calc || !f.onChange) box = <span className="v ro" title={typeof f.title === "string" ? f.title : "Calculated or linked: read only"}>{kind === "bool" ? (f.value ? "yes" : "no") : (shown || "–")}</span>;
  else if (kind === "select") box = <select className="v" value={String(f.value ?? "")} aria-label={typeof f.label === "string" ? f.label : undefined} onChange={(e) => f.onChange!(e.target.value)}>
    {f.options!.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>;
  else if (kind === "bool") box = <input type="checkbox" checked={!!f.value} aria-label={typeof f.label === "string" ? f.label : undefined} onChange={(e) => f.onChange!(e.target.checked)} />;
  else box = <input className={`v ${kind === "text" ? "txt" : ""}`} inputMode={kind === "text" ? "text" : "decimal"} value={draft ?? shown} placeholder={f.placeholder ?? (f.nullable ? "auto" : "")}
    aria-label={typeof f.label === "string" ? f.label : undefined} data-testid={f.testid}
    onFocus={() => setDraft(shown)} onChange={(e) => { setDraft(e.target.value); if (kind === "text") commit(e.target.value); }}
    onBlur={(e) => { commit(e.target.value); setDraft(null); }} onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); if (e.key === "Escape") { setBad(""); setDraft(null); (e.target as HTMLInputElement).blur(); } }} />;
  return (
    <div className={`kfld ${state === "attention" ? "att" : state === "error" ? "err" : ""} ${f.wide ? "wide" : ""}`} title={f.title}>
      <label>{f.label}{f.sym && <span className="sym">{f.sym}</span>}</label>
      {box}
      {kind !== "select" && !(kind === "text" && !f.calc) && <span className="u">{uShown}{f.after}</span>}
      {(f.hint || rngText) && <div className="h"><span>{f.hint}</span>{rngText && <span className="rg">{rngText}</span>}</div>}
      {msg && <div className="m">{msg}</div>}
    </div>
  );
}
const rangeDigits = (v: number) => (Math.abs(v) >= 100 || Number.isInteger(v) ? 0 : Math.abs(v) >= 1 ? 1 : 2);

// ---------------------------------------------------------------- result table
export type Col = {
  key: string; label: ReactNode; sym?: ReactNode; unit?: string; nd?: number;
  get: (r: Json, i: number) => unknown;
  /** Left-aligned text column. */
  text?: boolean; cls?: (r: Json) => string; csv?: (r: Json, i: number) => string;
  /** The result's formula (the trace step's ui name): the number opens it. */
  calc?: string;
};
/** Columns of a 0.6 page table ([header with unit, value, decimals]) as kit columns: "Power kW" -> Power, unit kW. */
export const colsOf = (old: [string, (r: Json) => unknown, number?][]): Col[] => old.map(([h, get, nd], k) => {
  const [label, unit] = splitUnit(h);
  return { key: `${k}`, label, unit: unit || undefined, nd: nd ?? 1, get, calc: h };
});
/** Plain text of a header (for copy / CSV). */
const plain = (n: ReactNode): string => (typeof n === "string" || typeof n === "number" ? String(n) : Array.isArray(n) ? n.map(plain).join("") : (n as Json)?.props?.children !== undefined ? plain((n as Json).props.children) : "");

/** Result table: title bar with Copy and CSV, sticky two-row header (names, units), tabular decimal-aligned numbers, row marks. */
export function ResultTable({ title, sub, cols, rows, mark, sel, onRow, foot, tools, max, testid, dim, csvName }: {
  title: ReactNode; sub?: ReactNode; cols: Col[]; rows: Json[]; mark?: (r: Json) => Mark; sel?: (r: Json, i: number) => boolean;
  onRow?: (r: Json, i: number) => void; foot?: ReactNode; tools?: ReactNode; max?: number; testid?: string; dim?: (r: Json) => boolean; csvName?: string }) {
  const sys = useSys();
  cols = cols.map((c) => (c.text !== undefined ? c : { ...c, text: !rows.some((r, i) => typeof c.get(r, i) === "number") }));
  const unitOf = (c: Col) => (c.text ? (c.unit ?? "") : c.unit && c.unit !== "-" ? unitIn(c.unit, sys) : "–");
  const cell = (c: Col, r: Json, i: number): ReactNode => {
    const v = c.get(r, i);
    if (typeof v === "number") return kfmt(toShown(v, c.unit && c.unit !== "-" ? c.unit : "", sys), digitsIn(c.nd ?? 1, c.unit ?? "", sys));
    return (v ?? "–") as ReactNode;
  };
  const shownCell = (c: Col, r: Json, i: number): ReactNode => (c.calc && typeof c.get(r, i) === "number" ? <Val label={c.calc} row={i}>{cell(c, r, i)}</Val> : cell(c, r, i));
  const textOf = (c: Col, r: Json, i: number) => { if (c.csv) return c.csv(r, i); const v = cell(c, r, i); return typeof v === "string" ? v.replace(/ /g, "").replace(/−/g, "-") : plain(v); };
  const table = () => [[...(mark ? ["Mark"] : []), ...cols.map((c) => { const u = unitOf(c); return `${plain(c.label)}${c.sym ? ` ${plain(c.sym)}` : ""}${u && u !== "–" ? ` [${u}]` : ""}`; })],
    ...rows.map((r, i) => [...(mark ? [{ ok: "pass", att: "attention", fail: "fail", rev: "review" }[mark(r) ?? "ok"] ?? ""] : []), ...cols.map((c) => textOf(c, r, i))])];
  const copy = async () => {
    const t = table().map((x) => x.join("\t")).join("\n");
    try { await navigator.clipboard.writeText(t); toast({ text: `Copied ${rows.length} rows: paste them into Excel or a report.` }); }
    catch { toast({ text: "The clipboard is not available here: use CSV.", error: true }); }
  };
  const csv = () => saveBlob(new Blob(["﻿" + table().map((x) => x.map((s) => `"${String(s).replace(/"/g, '""')}"`).join(",")).join("\r\n")], { type: "text/csv" }),
    `${(csvName ?? plain(title)).replace(/[^\w-]+/g, "_") || "table"}.csv`);
  return (
    <section className="ktw" data-testid={testid}>
      <div className="tb"><h3>{title}</h3>{sub && <small>{sub}</small>}<span className="grow" />{tools}
        <button className="kbtn" onClick={copy} title="Copy the table (tab-separated, for Excel)">COPY</button>
        <button className="kbtn" onClick={csv} title="Save the table as CSV"><svg viewBox="0 0 12 12" aria-hidden="true"><path d="M6 1v7M3 4l3-3 3 3M1.5 8v2.5h9V8" stroke="currentColor" fill="none" strokeWidth="1.2" /></svg>CSV</button></div>
      <div className="ktsc" style={max ? { maxHeight: max } : undefined}>
        <table className="krt">
          <thead>
            <tr>{mark && <th className="mk l" />}{cols.map((c) => <th key={c.key} className={c.text ? "l" : ""}>{c.label}{c.sym && <span className="sym">{c.sym}</span>}</th>)}</tr>
            <tr className="un">{mark && <th className="mk l" />}{cols.map((c) => <th key={c.key} className={c.text ? "l" : ""}>{unitOf(c)}</th>)}</tr>
          </thead>
          <tbody>{rows.map((r, i) => {
            const m = mark?.(r);
            return (
              <tr key={i} className={[m ?? "", sel?.(r, i) ? "sel" : "", onRow ? "click" : "", dim?.(r) ? "dim" : ""].join(" ")} onClick={onRow ? () => onRow(r, i) : undefined}>
                {mark && <td className="mk"><MarkGlyph m={m} /></td>}
                {cols.map((c) => <td key={c.key} className={[c.text ? "l" : "", c.cls?.(r) ?? ""].join(" ")}>{shownCell(c, r, i)}</td>)}
              </tr>);
          })}</tbody>
        </table>
      </div>
      {foot && <div className="tf">{foot}</div>}
    </section>
  );
}

// ---------------------------------------------------------------- chart frame
export type Legend = { label: ReactNode; color: string; kind?: "line" | "dash" | "dot" | "band" | "diamond" | "ring" | "point" };
/** Datum Plot style chart: title, subtitle and legend in the frame header, Datum Plot (0.7.7: the chart as a .dplot opened in
 *  Datum Plot, a one-way copy), Export menu (PNG, SVG, PDF, CSV, edit), hover readout.
 *  The chart is drawn by the app's chart engine (components/Plot, backend prism.py) in its "datum" look. */
export function ChartFrame({ title, sub, legend, data, layout, height = 340, readout, tools, testid }: {
  title: ReactNode; sub?: ReactNode; legend?: Legend[]; data: Json[]; layout?: Json; height?: number; readout?: (p: PlotNear) => ReactNode;
  tools?: ReactNode; testid?: string }) {
  const api = useRef<PlotApi | null>(null);
  const [menu, setMenu] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!menu) return;
    const f = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setMenu(false); };
    document.addEventListener("mousedown", f);
    return () => document.removeEventListener("mousedown", f);
  }, [menu]);
  const go = (f: string) => { setMenu(false); if (f === "edit") api.current?.toggleEdit(); else api.current?.exportAs(f).catch((e) => toast({ text: (e as Error).message, error: true })); };
  const lay = useMemo(() => ({ ...(layout ?? {}), legend_pos: "none" }), [layout]);
  const [sending, setSending] = useState(false);
  const toPlot = async () => {
    const c = api.current?.chart();
    if (!c || sending) return;
    const hd = box.current?.querySelector("header .ttl");
    setSending(true);
    try { await toDatumPlot(c, hd?.querySelector("b")?.textContent?.trim() ?? "", hd?.querySelector("small")?.textContent?.trim() ?? "", box.current); }
    finally { setSending(false); }
  };
  return (
    <figure className="kcfr" ref={box} data-testid={testid} style={{ margin: 0 }}>
      <header>
        <div className="ttl"><b>{title}</b>{sub && <small>{sub}</small>}</div>
        {legend && <div className="klgd">{legend.map((l, i) => (
          <span key={i} className="li" style={{ ["--c" as string]: l.color }}>
            {l.kind === "diamond" ? <i className="dm" /> : l.kind === "ring" ? <i className="tg" /> : l.kind === "point" ? <i className="dot" />
              : <i className={`sw ${l.kind === "dash" ? "da" : l.kind === "dot" ? "do" : l.kind === "band" ? "bd" : ""}`} />}{l.label}</span>))}</div>}
        <div className="tools" style={legend ? undefined : { marginLeft: "auto" }}>{tools}
          <button className="kbtn kdplot" data-testid="to-datum-plot" disabled={sending} onClick={toPlot}
            title="Open this chart in Datum Plot: its series, axes, units and reference lines as a .dplot document (a one-way copy)">
            <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M1.5 1v9.5H11" stroke="currentColor" fill="none" strokeWidth="1.1" />
              <path d="M2.5 9C4.5 8.5 6 5.5 9.5 3" stroke="currentColor" fill="none" strokeWidth="1.1" /><path d="M9.5 1.4l1.4 1.4-1.4 1.4-1.4-1.4z" fill="#F2B233" /></svg>
            {sending ? "SENDING…" : "DATUM PLOT"}</button>
          <button className="kbtn" aria-haspopup="menu" aria-expanded={menu} onClick={() => setMenu(!menu)}>
            <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M6 1v7M3 4l3-3 3 3M1.5 8v2.5h9V8" stroke="currentColor" fill="none" strokeWidth="1.2" /></svg>EXPORT ▾</button></div>
      </header>
      {menu && <div className="kxmenu" role="menu">
        <button role="menuitem" onClick={() => go("png")}>PNG image<small>print quality</small></button>
        <button role="menuitem" onClick={() => go("svg")}>SVG vector</button>
        <button role="menuitem" onClick={() => go("pdf")}>PDF</button>
        <button role="menuitem" onClick={() => go("csv")}>CSV data<small>{data.length} series</small></button>
        <hr /><button role="menuitem" onClick={() => go("edit")}>Edit chart…<small>axes, style</small></button>
      </div>}
      <div className="kcpl"><Plot data={data} layout={lay} height={height} datum bare apiRef={api} readout={readout} /></div>
    </figure>
  );
}
/** A readout card: title and rows [label, value, unit]. */
export function Readout({ title, rows }: { title: ReactNode; rows: [ReactNode, string, string?][] }) {
  return <><b>{title}</b><table><tbody>{rows.map(([l, v, u], i) => <tr key={i}><td>{l}</td><td className="r">{v}{u && <span className="u">{u}</span>}</td></tr>)}</tbody></table></>;
}

// ---------------------------------------------------------------- KPI strip, panel, segmented switch
export type KItem = { label: ReactNode; value: unknown; unit?: string; nd?: number; state?: "ok" | "att" | "fail"; sub?: ReactNode; calc?: string };
export function KpiStrip({ items }: { items: KItem[] }) {
  const sys = useSys();
  return (
    <div className="kst">{items.map((k, i) => {
      const u = k.unit && k.unit !== "-" ? unitIn(k.unit, sys) : "";
      const v = typeof k.value === "number" ? kfmt(toShown(k.value, k.unit ?? "", sys), digitsIn(k.nd ?? 1, k.unit ?? "", sys)) : String(k.value ?? "–");
      const calc = k.calc ?? (typeof k.label === "string" ? k.label : "");
      return <div key={i}><div className="l">{k.label}</div><div className={`v ${k.state ?? ""}`} title={typeof k.value === "string" ? k.value : undefined}>{calc ? <Val label={calc}>{v}</Val> : v}{u && <small>{u}</small>}</div>{k.sub && <div className="s">{k.sub}</div>}</div>;
    })}</div>
  );
}
export function Panel({ title, sub, tools, children, flush, id, style }: { title: ReactNode; sub?: ReactNode; tools?: ReactNode; children: ReactNode; flush?: boolean; id?: string; style?: React.CSSProperties }) {
  return <section className="kpanel" id={id} style={style}><div className="tb"><h3>{title}</h3>{sub && <small>{sub}</small>}<span className="grow" />{tools}</div>
    <div className={`bd ${flush ? "flush" : ""}`}>{children}</div></section>;
}
export function Seg<T extends string>({ value, items, onChange, label }: { value: T; items: [T, string][]; onChange: (v: T) => void; label?: string }) {
  return <span className="kseg" role="group" aria-label={label}>{items.map(([v, l]) => <button key={v} className={v === value ? "on" : ""} aria-pressed={v === value} onClick={() => onChange(v)}>{l}</button>)}</span>;
}

// ---------------------------------------------------------------- empty state, skeleton
export function EmptyState({ title = "Run the project to see results", text, actions }: { title?: string; text: ReactNode; actions?: ReactNode }) {
  const { project, running } = useKit();
  return (
    <div className="kempty" data-testid="empty-state">
      <div className="ico"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14l11-7z" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" /></svg></div>
      <b>{title}</b><p>{text}</p>
      <div className="acts">{actions ?? <button className="kbtn pri" disabled={running || !project} onClick={() => project && run(project)}>▶ RUN ALL</button>}</div>
    </div>
  );
}
/** Loading: the final layout in grey (a chart and a table), with what is running. */
export function Skeleton({ caption, rows = 6 }: { caption: ReactNode; rows?: number }) {
  return (
    <div className="kskbox" aria-busy="true">
      <div className="kskcap"><i className="kspin" />{caption}</div>
      <div className="kskrow"><div className="ksk" style={{ height: 10, width: "30%" }} /><span style={{ flex: 1 }} /><div className="ksk" style={{ height: 10, width: "18%" }} /></div>
      <div className="ksk" style={{ height: 180 }} />
      {Array.from({ length: rows }, (_, i) => <div key={i} className="kskrow">{Array.from({ length: 6 }, (_, j) => <div key={j} className="ksk" style={{ height: 9, flex: 1 }} />)}</div>)}
    </div>
  );
}
import "./khelp_c1";
