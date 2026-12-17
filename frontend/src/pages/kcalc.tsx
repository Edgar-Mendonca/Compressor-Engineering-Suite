// 0.7.7 hand-off to Datum Calc: the "Open in Datum Calc" buttons of the "How it is calculated" tab. The backend writes a .dcalc
// calc sheet (inputs, live formulas, CentriForge's results as checks) and opens it; the reply is shown as a toast and a line.
import { createContext, useContext, useState, type MouseEvent, type ReactNode } from "react";
import type { Json } from "../api";
import { toast } from "../files";
import { store } from "../store";

export type CalcScope = "step" | "page" | "all";
export type CalcReply = { app: string; path: string; opened: boolean; paths: string[]; steps: number; translated: number; text: number };

/** Every calculation record in a run result (a dict with module and steps), with the operating case it belongs to. */
export function allRecords(r: Json): { traces: Json[]; cases: string[] } {
  const traces: Json[] = [], cases: string[] = [];
  const names: string[] = ((r?.operating_points ?? r?.cases ?? []) as Json[]).map((c, i) => String(c?.case ?? c?.name ?? `Case ${i + 1}`));
  const seen = new Set<Json>();
  const walk = (o: Json, ci: number | null, depth: number) => {
    if (!o || typeof o !== "object" || depth > 9) return;
    if (Array.isArray(o)) { o.forEach((x) => walk(x, ci, depth + 1)); return; }
    if (Array.isArray(o.steps) && typeof o.module === "string" && o.steps.length && !seen.has(o)) {
      seen.add(o); traces.push(o); cases.push(ci == null ? "" : names[ci] ?? ""); return;
    }
    for (const [k, v] of Object.entries(o)) {
      if ((k === "cases" || k === "operating_points") && Array.isArray(v) && depth === 0) v.forEach((x, i) => walk(x, i, depth + 2));
      else walk(v, ci, depth + 1);
    }
  };
  walk(r, null, 0);
  return { traces, cases };
}

/** The words shown for a reply (toast and the line under the buttons). */
export function replyText(r: CalcReply): string {
  const parts = r.paths?.length > 1 ? ` (${r.paths.length} sheets)` : "";
  const how = `${r.translated} of ${r.steps} steps worked out live with a check, ${r.text} as text with CentriForge's value`;
  return r.opened ? `Opened in ${r.app}${parts}: ${how}.` : `Saved ${r.path}${parts} – open it in ${r.app}. ${how}.`;
}

export async function sendToCalc(body: { module: string; scope: CalcScope; traces: Json[]; step?: number; title?: string; cases?: string[] }): Promise<CalcReply> {
  const s = store.get();
  const res = await fetch("/api/datum/calc", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...body, project_name: s.project?.name ?? "" }) });
  const j = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof j.detail === "string" ? j.detail : `${res.status} ${res.statusText}`);
  return j as CalcReply;
}

/** The page's records, for the per-record and per-step buttons inside a HowTab (module names the sheet). */
export const HowCtx = createContext<{ module: string; say: (t: string, error?: boolean) => void } | null>(null);
export const useHow = () => useContext(HowCtx);

/** Run a hand-off and report it: a toast (with the file path) and the line under the buttons. */
export async function handOff(body: Parameters<typeof sendToCalc>[0], say?: (t: string, error?: boolean) => void) {
  try {
    const r = await sendToCalc(body);
    const t = replyText(r);
    toast({ text: t, path: r.opened ? undefined : r.path });
    say?.(t);
  } catch (e) {
    const t = `Datum Calc: ${(e as Error).message}`;
    toast({ text: t, error: true });
    say?.(t, true);
  }
}

const ICON = <svg width="12" height="12" viewBox="0 0 16 16" aria-hidden="true" style={{ verticalAlign: "-2px", marginRight: 5 }}>
  <rect x="2" y="1.5" width="12" height="13" rx="2" fill="none" stroke="currentColor" strokeWidth="1.5" />
  <path d="M5 5h6M5 8h2M9 8h2M5 11h2M9 11h2" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" /></svg>;

/** The bar at the top of a "How it is calculated" tab: the page, or every record of the run, to Datum Calc. */
export function CalcBar({ traces, module, children }: { traces: Json[]; module: string; children?: ReactNode }) {
  const [busy, setBusy] = useState<CalcScope | null>(null);
  const [line, setLine] = useState<{ t: string; error?: boolean } | null>(null);
  const say = (t: string, error?: boolean) => setLine({ t, error });
  const go = async (scope: CalcScope) => {
    setBusy(scope);
    const all = scope === "all" ? allRecords(store.get().results) : null;
    await handOff(all ? { module, scope, traces: all.traces, cases: all.cases } : { module, scope, traces }, say);
    setBusy(null);
  };
  const n = traces.reduce((a, t) => a + (t?.steps?.length ?? 0), 0);
  return (
    <HowCtx.Provider value={{ module, say }}>
      <div className="calcbar" data-testid="datum-calc-bar" style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center", margin: "4px 0 10px" }}>
        <button className="chip" disabled={!n || !!busy} onClick={() => go("page")} data-testid="datum-calc-page"
          title="Write this page's calculation records as a Datum Calc sheet that works every step out again and checks it against CentriForge, and open it">
          {ICON}{busy === "page" ? "Writing…" : "Open page in Datum Calc"}</button>
        <button className="chip" disabled={!store.get().results || !!busy} onClick={() => go("all")} data-testid="datum-calc-all"
          title="Every calculation record of the last run, in one Datum Calc sheet (split in parts when very large)">
          {busy === "all" ? "Writing…" : "All records"}</button>
        <span className="muted" style={{ fontSize: 11 }}>{n} steps on this page · one-way copy, nothing comes back</span>
        {line && <span role="status" data-testid="datum-calc-reply" className={line.error ? "status fail" : "muted"} style={{ flexBasis: "100%", fontSize: 12 }}>{line.t}</span>}
      </div>
      {children}
    </HowCtx.Provider>
  );
}

/** "Open in Datum Calc" for one record (inside its card) or one step (on the step's line). */
export function CalcButton({ trace, step, small }: { trace: Json; step?: number; small?: boolean }) {
  const how = useHow();
  const [busy, setBusy] = useState(false);
  const [line, setLine] = useState<{ t: string; error?: boolean } | null>(null);
  const say = (t: string, error?: boolean) => { setLine({ t, error }); how?.say(t, error); };
  const go = async (e: MouseEvent) => {
    e.preventDefault(); e.stopPropagation();
    setBusy(true);
    await handOff(step == null ? { module: how?.module || trace.module, scope: "page", traces: [trace], title: `${trace.module}: ${trace.method}` }
      : { module: trace.module, scope: "step", traces: [trace], step }, how ? how.say : say);
    setBusy(false);
  };
  const label = busy ? "Writing…" : step == null ? "Open in Datum Calc" : "Calc";
  return (
    <>
      <button className="chip" onClick={go} disabled={busy} data-testid={step == null ? "datum-calc-record" : "datum-calc-step"}
        title={step == null ? "This record as a Datum Calc sheet: every step worked out again and checked against CentriForge"
          : "This step as a Datum Calc sheet: its inputs, the formula worked out live and a check against CentriForge's result"}
        style={small ? { padding: "1px 7px", marginLeft: 8, fontSize: 10 } : undefined}>{step == null && ICON}{label}</button>
      {!how && line && <span role="status" className={line.error ? "status fail" : "muted"} style={{ fontSize: 12, marginLeft: 8 }}>{line.t}</span>}
    </>
  );
}
