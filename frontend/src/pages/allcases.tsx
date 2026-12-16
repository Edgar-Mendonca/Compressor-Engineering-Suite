// 0.6.1: every case of the case book run on its section's machine ("All cases") and the performance datasheet.
// 0.7.3: the two pages moved to kallcases.tsx (on the page kit); this module keeps the shared run of all cases and the datasheet helpers,
// which the shell and the workflow import (the kit cannot be imported from here: it would close an import cycle through the store).
import { useEffect, useRef, useState } from "react";
import { api, fmt, type Json } from "../api";
import type { Ctx } from "./common";

// ------------------------------------------------------------------ shared run-all result
/** The case book without the analysis scope and the machine decision (they do not change the run of all cases). */
const bookKey = (b: Json) => b && { ...b, active_bundle: undefined, active_section: undefined, active_case: undefined, bundle_analysis: undefined,
  bundles: (b.bundles ?? []).map((x: Json) => ({ ...x, machine_fixed: undefined, fixed_inputs: undefined })) };
/** Inputs that change the run-all result: everything but labels, the datasheet's vendor columns, the scope and the single-section cases. */
export const runAllKey = (p: Json) => JSON.stringify(p ? { ...p, name: undefined, description: undefined, revision: undefined, datasheet: undefined,
  test_tags: undefined, test_doc: undefined, dynamics: undefined, cases: undefined, gas: p.gas?.backend, case_book: bookKey(p.case_book) } : p);

type Store = { res: Json; key: string; busy: boolean; pending: string; err: string; errKey: string };
let store: Store = { res: null, key: "", busy: false, pending: "", err: "", errKey: "" };
const subs = new Set<() => void>();
const setStore = (s: Partial<Store>) => { store = { ...store, ...s }; subs.forEach((f) => f()); };
let seq = 0;

async function startRun(p: Json) {
  const k = runAllKey(p);
  if (store.busy && store.pending === k) return;
  const id = ++seq;
  setStore({ busy: true, pending: k, err: "", errKey: "" });
  try {
    const r = await api.casebookRunAll(p, true);
    if (id === seq) setStore({ res: r, key: k, busy: false, pending: "" });
  } catch (e) {
    if (id === seq) setStore({ busy: false, pending: "", err: (e as Error).message, errKey: k });
  }
}

/** The run-all result shared by All cases and the Performance datasheet; runs on first open when the case book has bundles. */
export function useRunAll(c: Ctx) {
  const [, force] = useState(0);
  useEffect(() => { const f = () => force((x) => x + 1); subs.add(f); return () => { subs.delete(f); }; }, []);
  const k = runAllKey(c.project);
  const has = (c.project?.case_book?.bundles?.length ?? 0) > 0;
  const fresh = !!store.res && store.key === k;
  useEffect(() => {
    if (has && !fresh && !(store.busy && store.pending === k) && store.errKey !== k) startRun(c.project);
  }, [k, has]); // eslint-disable-line react-hooks/exhaustive-deps
  return { res: fresh ? store.res : null, busy: store.busy, err: store.errKey === k ? store.err : "", has, run: () => startRun(c.project) };
}

/** The run-all result held for these inputs (fresh), the last one held for other inputs (out of date), without starting a run. */
export function useRunAllHeld(p: Json): { res: Json; outdated: boolean } {
  const [, force] = useState(0);
  useEffect(() => onRunAll(() => force((x) => x + 1)), []);
  return runAllHeld(p);
}
/** The same without a hook (the 0.7 shell reads it for the view bar), with its change listener and the run itself. */
export const runAllHeld = (p: Json): { res: Json; outdated: boolean } => {
  const fresh = !!store.res && store.key === runAllKey(p);
  return { res: fresh ? store.res : null, outdated: !!store.res && !fresh };
};
export const onRunAll = (f: () => void) => { subs.add(f); return () => { subs.delete(f); }; };
export const runAllCases = (p: Json) => startRun(p);

/** A tab to open on the next visit of All cases (from the Performance stage: "Curves of all cases"). */
export const nextTab = { allcases: "" };

/** The picked section and case survive a visit to another page and are shared by both pages. */
export const picked = { sec: 0, kase: "" as string };

export const secLabel = (s: Json) => `${s.bundle} · ${s.section}`;
export const caseLabel = (r: Json) => `${r.case}${r.is_design ? " (design)" : ""}`;

// ------------------------------------------------------------------ Performance datasheet
/** Labels of the standard lines (to list the hidden ones; the server leaves them out). */
export const STD: Record<string, string> = {
  mw: "Molecular weight", k1: "Isentropic exponent cp/cv at suction", z1: "Compressibility at suction", suction_bara: "Suction pressure", suction_c: "Suction temperature", discharge_bara: "Discharge pressure", mass_flow_kg_h: "Mass flow",
  q_am3_h: "Inlet volume flow", speed_rpm: "Speed", speed_pct: "Speed, % of design", head_kj_kg: "Polytropic head", eta_p_pct: "Polytropic efficiency",
  power_kw: "Shaft power", discharge_c: "Discharge temperature", discharge_out_bara: "Discharge pressure reached", surge_flow_am3_h: "Surge flow at this speed",
  turndown_pct: "Turndown to surge", recycle_kg_h: "Recycle flow", stages: "Impellers", impeller_diameter_mm: "Impeller diameter",
  tip_speed_m_s: "Tip speed at design speed", design_speed_rpm: "Design speed",
};
export const SI_UNITS = ["", "bara", "barg", "°C", "kg/h", "kg/s", "Am³/h", "kJ/kg", "kW", "rpm", "%", "mm", "m/s", "kg/kmol", "dB", "kN", "N·m"];
export const EMPTY_DS = { units: "SI", vendors: [], custom: [], hidden: [], values: {}, notes: "" };

export const parseNum = (t: string): number | null => {
  const x = String(t ?? "").replace(/,/g, "").trim();
  return /^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/.test(x) ? parseFloat(x) : null;
};
/** A value as text, rounded the way the datasheet shows it. */
export const showNum = (x: number, unit: string) => {
  const a = Math.abs(x);
  if (x === 0 || ((unit === "" || unit === "rpm") && Number.isInteger(x))) return fmt(x, 0);
  return fmt(x, a >= 1000 ? 0 : a >= 100 ? 1 : a >= 1 ? 2 : 3);
};
export const slug = (s: string) => s.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 40) || "line";

/** A vendor cell: free text while typing, the stored value again once the cell is left. */
export function VendorCell({ value, onChange, label, disabled }: { value: string; onChange: (t: string) => void; label: string; disabled?: boolean }) {
  const [t, setT] = useState(value);
  const focus = useRef(false);
  useEffect(() => { if (!focus.current) setT(value); }, [value]);
  return <input className="inp ds-in" value={t} aria-label={label} title={label} disabled={disabled}
    onFocus={() => { focus.current = true; }} onBlur={() => { focus.current = false; setT(value); }}
    onChange={(e) => { setT(e.target.value); onChange(e.target.value); }} />;
}
