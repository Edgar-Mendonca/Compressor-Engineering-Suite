import { lazy, Suspense, useState, type ReactNode } from "react";
import { fmt, type Json } from "../api";
import { Steps, Val, openTheory, pageOf } from "../components/Calc";

export const ImpellerFEAView = lazy(() => import("../components/ImpellerFEAView").then((m) => ({ default: m.ImpellerFEAView })));
export const SectionPlot = lazy(() => import("../components/ImpellerFEAView").then((m) => ({ default: m.SectionPlot })));
export const RotorView = lazy(() => import("../components/RotorView").then((m) => ({ default: m.RotorView })));
export const Lazy = ({ children }: { children: JSX.Element }) => <Suspense fallback={<p className="muted">Loading 3D view…</p>}>{children}</Suspense>;

export type Ctx = {
  schema: Json; project: Json; setProject: (p: Json) => void; results: Json; casing: number; setCasing: (n: number) => void;
  run: (p: Json) => Promise<void>; running: boolean; savedId: number | null; setSavedId: (n: number | null) => void;
  setResults: (r: Json, p: Json) => void;
  /** The case picked in the top bar; pages show it highlighted and the others in grey. */
  caseIdx: number; setCaseIdx: (n: number) => void;
  /** Open another module page (set by the app shell). */
  open?: (id: string) => void;
  /** The inputs changed since the results were computed. */
  stale?: boolean;
};

export const Disclaimer = () => (
  <div className="notice">Preliminary engineering results for design studies and comparisons. Not a certificate of compliance with
    API 617 / 614 / 692, ISO 15156 or any other standard. Safety-critical conclusions require qualified engineering review.</div>
);

export const NeedRun = ({ results }: { results: Json }) => (results ? null : <p className="muted">Run the analysis to see results.</p>);

const UNIT = /^[([]?(kW|MW|W|kJ\/kg|J\/kg|bar|bara|barg|Pa|kPa|MPa|GPa|°C|K|rpm|Hz|cpm|mm|m|µm|μm|m\/s|kg|t|kg\/s|kg\/h|m³\/s|kg\/kmol|kg\/m³|Am³\/h|m³\/h|Nm³\/h|%|N|kN|N\/m|kN\/m|MN\/m|N·m|kN·m|N·s\/m|s|h|y|mm\/y|°|deg|L\/min|l\/min|MMSCFD|kg·m²|kgm²|µm p-p|mm\/s|dB|g|g\/mm|kJ|MJ)[)\]]?$/;
/** Split "Power kW" into ["Power", "kW"] so the unit can sit on its own line. */
export function splitUnit(h: string): [string, string] {
  const i = h.lastIndexOf(" ");
  if (i > 0 && UNIT.test(h.slice(i + 1))) return [h.slice(0, i), h.slice(i + 1).replace(/^[([]|[)\]]$/g, "")];
  return [h, ""];
}

/** A key number: [label, value, sub-text (limit, vendor value, unit note), status]. Status adds a word, not only a colour. */
export type Kpi = [string, string, string?, ("pass" | "fail" | "attention" | "")?];
const WORD = { pass: "OK", fail: "Fail", attention: "Check" } as const;
export function Kpis({ items }: { items: Kpi[] }) {
  return (
    <div className="kpis">
      {items.map(([l, v, sub, st]) => {
        const [name, unit] = splitUnit(l);
        const m = unit ? null : /^(-?[\d.,]+(?:e[+-]?\d+)?)\s+(\S.*)$/.exec(v);
        return (
          <div className={`kpi ${st ?? ""}`} key={l}>
            <div className={`v ${v.length > 16 ? "long" : ""}`}><Val label={l}>{m ? m[1] : v}</Val>{(unit || m) && <span className="u">{unit || m![2]}</span>}
              {st && <span className={`st ${st}`}>{WORD[st]}</span>}</div>
            <div className="l">{name}</div>{sub && <div className="s">{sub}</div>}
          </div>
        );
      })}
    </div>
  );
}

const clean = (v: string) => (v === "-0" || /^-0[.,]0*$/.test(v) ? v.slice(1) : v);
export function Table({ cols, rows, rowClass }: { cols: [string, (r: Json) => unknown, number?][]; rows: Json[]; rowClass?: (r: Json) => string }) {
  const numeric = cols.map(([, f]) => rows.some((r) => typeof f(r) === "number"));
  return (
    <div className="scroll">
      <table className="t">
        <thead><tr>{cols.map(([h], j) => { const [n, u] = splitUnit(h); return <th key={h} className={numeric[j] ? "n" : ""}>{n}{u && <span className="u">{u}</span>}</th>; })}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className={rowClass?.(r) ?? ""}>
              {cols.map(([h, f, nd]) => {
                const v = f(r);
                return <td key={h} className={typeof v === "number" ? "n" : ""}>{typeof v === "number" ? <Val label={h} row={i}>{clean(fmt(v, nd ?? 1))}</Val> : (v as string) ?? "–"}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Checks from the project checklist for the given module ids (prefix match). */
export function checksFor(results: Json, modules: string[]): Json[] {
  const all: Json[] = results?.checklist?.items ?? [];
  return modules.includes("*") ? all : all.filter((i) => modules.some((c) => i.module === c || i.module.startsWith(c + ".")));
}
export function counts(items: Json[]) {
  const n = (s: string) => items.filter((i) => i.status === s).length;
  return { pass: n("pass"), fail: n("fail"), attention: n("attention"), review: n("review"), total: items.length };
}
const tidy = (s: string) => String(s ?? "").replace(/degC/g, "°C").replace(/<=/g, "≤").replace(/>=/g, "≥");
const STATUS_WORD: Record<string, string> = { pass: "Pass", fail: "Fail", attention: "Attention", review: "Review" };

/** Pass / fail list for a module, failures first. */
export function Checks({ items, empty = "No checks for this module." }: { items: Json[]; empty?: string }) {
  const order = { fail: 0, attention: 1, review: 2, pass: 3 } as Record<string, number>;
  const sorted = [...items].sort((a, b) => (order[a.status] ?? 9) - (order[b.status] ?? 9));
  if (!items.length) return <p className="muted">{empty}</p>;
  return (
    <div className="scroll"><table className="t">
      <thead><tr><th>Check</th><th>Limit</th><th className="n">Value</th><th>Result</th><th>Reference</th></tr></thead>
      <tbody>{sorted.map((i, k) => (
        <tr key={k} className={i.status}><td>{tidy(i.check)}{i.note && <div className="muted small">{tidy(i.note)}</div>}</td><td>{tidy(i.criterion)}</td>
          <td className="n">{tidy(i.value)}</td><td><span className={`status ${i.status}`}>{STATUS_WORD[i.status] ?? i.status}</span></td><td className="muted">{i.reference}</td></tr>))}
      </tbody></table></div>
  );
}

/** Counts as pills with words: "2 fail · 1 attention · 14 pass". */
export function StatusPills({ items }: { items: Json[] }) {
  const c = counts(items);
  if (!c.total) return null;
  return <>{c.fail > 0 && <span className="pill fail">{c.fail} fail</span>}{c.attention > 0 && <span className="pill attention">{c.attention} attention</span>}
    <span className="pill pass">{c.pass} pass</span></>;
}

export type PageTab = { id: string; label: string; badge?: string | number; body: () => ReactNode };
/**
 * The common module page: title with check pills, a lead line, then tabs
 * (Results, Inputs, Checks, How it is calculated, plus any extra the page needs).
 * Tabs never wrap: they scroll sideways on a narrow window.
 */
/** A tab to open on the next module page shown (the 0.7 view bar opens Drawings on its 3D model tab this way). */
export const pageTab = { next: "" };
export function ModulePage({ title, lead, checks, tabs, extra, initial }: {
  title: string; lead?: ReactNode; checks?: Json[]; tabs: PageTab[]; extra?: ReactNode; initial?: string }) {
  const shown = tabs.filter(Boolean);
  const [tab, setTab] = useState(() => { const t = pageTab.next; pageTab.next = ""; return t && shown.some((x) => x.id === t) ? t : initial ?? shown[0]?.id; });
  const cur = shown.find((t) => t.id === tab) ?? shown[0];
  return (
    <>
      <div className="phead"><h2>{title}</h2>{checks && <StatusPills items={checks} />}<span className="spacer" />{extra}</div>
      {lead && <p className="lead">{lead}</p>}
      <div className="ptabs" role="tablist">{shown.map((t) => (
        <button key={t.id} role="tab" aria-selected={t.id === cur?.id} className={t.id === cur?.id ? "on" : ""} onClick={() => setTab(t.id)}>
          {t.label}{t.badge !== undefined && t.badge !== "" && <b>{t.badge}</b>}</button>))}</div>
      {cur?.body()}
    </>
  );
}

/** A short in-page contents list for long pages. Targets are element ids. */
export function Toc({ items }: { items: [string, string][] }) {
  return <nav className="toc" aria-label="On this page"><span className="muted">On this page:</span>{items.map(([id, l]) =>
    <a key={id} onClick={() => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" })}>{l}</a>)}</nav>;
}

export const Spinner = ({ text }: { text: string }) => <p className="muted"><span className="spin" />{text}</p>;

export function Trace({ trace }: { trace: Json }) {
  if (!trace) return null;
  return (
    <details className="card" style={{ marginTop: 14 }}>
      <summary>How this is calculated <span className="muted">— {trace.method}</span></summary>
      {pageOf(trace.module) && <button className="chip" style={{ float: "right" }} onClick={() => openTheory(pageOf(trace.module))}>Theory handbook ›</button>}
      <h4>Assumptions</h4>
      <ul>{trace.assumptions.map((a: string) => <li key={a}>{a}</li>)}</ul>
      <Steps trace={trace} />
      {trace.warnings.length > 0 && <ul>{trace.warnings.map((w: string) => <li key={w} className="status attention">{w}</li>)}</ul>}
      <p className="muted">Engine {trace.engine} · v{trace.version} · inputs {trace.inputs_hash}</p>
    </details>
  );
}

export const cas = (c: Ctx) => c.results?.casings?.[c.casing] ?? c.results?.casings?.[0];
export const sub = (c: Ctx, key: string, v: Json) => c.setProject({ ...c.project, [key]: v });

// ------------------------------------------------------------------ inputs
