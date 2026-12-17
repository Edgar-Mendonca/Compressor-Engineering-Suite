import { createContext, lazy, Suspense, useContext } from "react";
import type { Json } from "../api";
import { Steps, Val, openTheory, pageOf } from "../components/Calc";
import { CalcButton } from "./kcalc";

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

/** Checks from the project checklist for the given module ids (prefix match). */
export function checksFor(results: Json, modules: string[]): Json[] {
  const all: Json[] = results?.checklist?.items ?? [];
  return modules.includes("*") ? all : all.filter((i) => modules.some((c) => i.module === c || i.module.startsWith(c + ".")));
}
export function counts(items: Json[]) {
  const n = (s: string) => items.filter((i) => i.status === s).length;
  return { pass: n("pass"), fail: n("fail"), attention: n("attention"), review: n("review"), total: items.length };
}

/** A tab to open on the next module page shown (the 0.7 view bar opens Drawings on its 3D model tab this way). */
export const pageTab = { next: "" };
/** The tab asked for one mounted island (mountIsland): several pages can be mounted at once (the print collects the
 *  views off screen side by side), so each reads its own; outside an island, the global one. Read and cleared once. */
export const PageTabCtx = createContext<{ next: string }>(pageTab);
export const useAskedTab = () => useContext(PageTabCtx);
export function Trace({ trace }: { trace: Json }) {
  if (!trace) return null;
  return (
    <details className="card" style={{ marginTop: 14 }}>
      <summary>How this is calculated <span className="muted">— {trace.method}</span></summary>
      <span style={{ float: "right", display: "flex", gap: 6 }}><CalcButton trace={trace} />
        {pageOf(trace.module) && <button className="chip" onClick={() => openTheory(pageOf(trace.module))}>Theory handbook ›</button>}</span>
      <h4>Assumptions</h4>
      <ul>{trace.assumptions.map((a: string) => <li key={a}>{a}</li>)}</ul>
      <Steps trace={trace} action={(i) => <CalcButton trace={trace} step={i} small />} />
      {trace.warnings.length > 0 && <ul>{trace.warnings.map((w: string) => <li key={w} className="status attention">{w}</li>)}</ul>}
      <p className="muted">Engine {trace.engine} · v{trace.version} · inputs {trace.inputs_hash}</p>
    </details>
  );
}

export const cas = (c: Ctx) => c.results?.casings?.[c.casing] ?? c.results?.casings?.[0];
export const sub = (c: Ctx, key: string, v: Json) => c.setProject({ ...c.project, [key]: v });

// ------------------------------------------------------------------ inputs
