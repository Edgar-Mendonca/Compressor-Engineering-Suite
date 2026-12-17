// 0.6.0: datasheet import (review next to the source) and the case book (bundles x cases x sections).
// 0.7.3: the two pages moved to kcasebook.tsx (on the page kit); this module keeps the case book model and the machine editor, which the
// shell and the workflow import (the kit cannot be imported from here: it would close an import cycle through the store).
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, fmt, type Json } from "../api";

// ------------------------------------------------------------------ shared
export const P_UNITS = ["bara", "barg", "kPa(a)", "kPa(g)", "MPa(a)", "MPa(g)", "psia", "psig"];
export const T_UNITS = ["°C", "°F", "K"];
export const F_UNITS = ["MMSCFD", "MMSCMD", "Sm3/h", "Nm3/h", "Am3/h", "kg/s", "kg/h", "lb/h"];
export const u3 = (u: string) => String(u ?? "").replace("m3", "m³");

/** Vendor values: label and unit for each key stored in a section's vendor table. */
const VENDOR: Record<string, [string, string]> = {
  power_kw: ["Gas power", "kW"], train_power_kw: ["Train power", "kW"], head_kj_kg: ["Polytropic head", "kJ/kg"], eta_p_pct: ["Polytropic efficiency", "%"],
  speed_rpm: ["Speed", "rpm"], surge_flow_m3_h: ["Surge flow", "m³/h"], turndown_pct: ["Turndown", "%"], recycle_flow_kg_h: ["Recycle flow", "kg/h"],
  phi: ["Flow coefficient φ", ""], psi: ["Head coefficient ψ", ""], mass_flow_kg_h: ["Mass flow", "kg/h"],
};
const VORDER = Object.keys(VENDOR);
export const vendorLabel = (k: string): [string, string] => VENDOR[k] ?? (k.startsWith("flow_std_") ? ["Standard flow", u3(k.slice(9).toUpperCase())] : [k.replace(/_/g, " "), ""]);
export const vsort = (keys: string[]) => [...keys].sort((a, b) => ((VORDER.indexOf(a) + 1) || 99) - ((VORDER.indexOf(b) + 1) || 99));

export const emptySection = (): Json => ({
  components: {}, flow_value: null, flow_unit: "MMSCFD", flow_basis: "wet", mass_flow_kg_h: null, suction_pressure: null, suction_pressure_unit: "bara",
  suction_temperature: null, discharge_pressure: null, discharge_pressure_unit: "bara", temperature_unit: "°C", discharge_temperature: null,
  mw: null, z1: null, k1: null, inlet_flow_am3_h: null, vendor: {},
});
export const EMPTY_BOOK = { barometer_bara: 1.01325, bundles: [], active_bundle: 0, active_section: 0, pseudo: [], source: {} };

export type Col = { ci: number; si: number };
export const colsOf = (b: Json): Col[] => (b?.cases ?? []).flatMap((_: Json, ci: number) => (b.section_names as string[]).map((_n, si) => ({ ci, si })));
export const secOf = (b: Json, x: Col): Json => b.cases[x.ci]?.sections?.[x.si] ?? emptySection();
export const caseName = (c: Json) => `${c.name}${c.group ? ` · ${c.group}` : ""}`;
/** The unique label of a case (same rule as the server's case_label): the name, plus the variant group when the name does not state it. */
export const caseLabelOf = (c: Json): string => {
  const name = String(c?.name ?? "").trim(), g = String(c?.group ?? "").trim();
  if (!g || /\bMW\s*[+-]\s*\d/i.test(name) || name.replace(/\s/g, "").toLowerCase().includes(g.replace(/\s/g, "").toLowerCase())) return name;
  return `${name} ${g}`;
};
const hasGas = (s: Json) => Object.values(s?.components ?? {}).reduce((a: number, v) => a + Number(v || 0), 0) > 0;
const RATED = /\b(rated|design|guarantee)\b/i;
/** The case whose composition a section without one inherits (same rule as the server's base_case): the case set on the section
 *  (gas_from), else the closest stated MW (same group, then a rated case first), else the bundle's design case, a rated case, the first. */
export function inheritFrom(b: Json, ci: number, si: number, mws: Record<string, number> = {}, pseudo: Json[] = []): { from: string; why: string } | null {
  const c = b.cases[ci], s = c?.sections?.[si];
  if (!s || hasGas(s)) return null;
  const cands = (b.cases as Json[]).filter((x, j) => j !== ci && x.sections?.[si] && hasGas(x.sections[si]));
  if (!cands.length) return null;
  if (s.gas_from) { const x = cands.find((y) => caseLabelOf(y) === s.gas_from || y.name === s.gas_from); if (x) return { from: caseLabelOf(x), why: "set on the case book" }; }
  if (s.mw) {
    const mw = (x: Json) => x.sections[si].mw ?? mwOf(x.sections[si].components, mws, pseudo) ?? 0;
    const key = (x: Json): [number, number, number] => [Math.round(Math.abs(mw(x) - s.mw) * 1000), x.group !== c.group ? 1 : 0, RATED.test(caseLabelOf(x)) ? 0 : 1];
    const best = [...cands].sort((a, x) => { const p = key(a), q = key(x); return p[0] - q[0] || p[1] - q[1] || p[2] - q[2]; })[0];
    return { from: caseLabelOf(best), why: `closest stated MW, ${fmt(mw(best), 2)} vs ${fmt(s.mw, 2)} kg/kmol` };
  }
  const d = cands.find((x) => b.design_case && (caseLabelOf(x) === b.design_case || x.name === b.design_case));
  if (d) return { from: caseLabelOf(d), why: "the bundle's design case" };
  const r = cands.find((x) => RATED.test(caseLabelOf(x)));
  return r ? { from: caseLabelOf(r), why: "the rated case" } : { from: caseLabelOf(cands[0]), why: "the first case with a composition" };
}
/** What the analysis still needs for a section of a bundle: a blank composition is not missing when the section inherits one. */
export const missingIn = (b: Json, ci: number, si: number): string[] => {
  const m = missingOf(b.cases[ci]?.sections?.[si] ?? emptySection());
  return m.includes("gas composition") && inheritFrom(b, ci, si, MW_CACHE) ? m.filter((x) => x !== "gas composition") : m;
};

/** New book with one section changed (sections are added when the case has fewer than the bundle). */
export function withSection(book: Json, bi: number, ci: number, si: number, patch: (s: Json) => Json): Json {
  return { ...book, bundles: book.bundles.map((b: Json, i: number) => i !== bi ? b : { ...b, cases: b.cases.map((c: Json, j: number) => {
    if (j !== ci) return c;
    const secs = [...c.sections];
    while (secs.length <= si) secs.push(emptySection());
    secs[si] = patch(secs[si]);
    return { ...c, sections: secs };
  }) }) };
}

/** What the analysis still needs for a section (same rule as the server). */
export function missingOf(s: Json): string[] {
  const out: string[] = [];
  if (s.suction_pressure == null) out.push("suction pressure");
  if (s.suction_temperature == null) out.push("suction temperature");
  if (s.discharge_pressure == null) out.push("discharge pressure");
  if (s.mass_flow_kg_h == null && s.flow_value == null) out.push("flow");
  if (Object.values(s.components ?? {}).reduce((a: number, v) => a + Number(v || 0), 0) <= 0) out.push("gas composition");
  return out;
}

export const total = (g: Record<string, number>) => Object.values(g ?? {}).reduce((a, v) => a + Number(v || 0), 0);

/** Molecular weight of a composition, or null when a component is unknown. */
export function mwOf(g: Record<string, number>, mws: Record<string, number>, pseudo: Json[]): number | null {
  const t = total(g);
  if (t <= 0) return null;
  let s = 0;
  for (const [k, v] of Object.entries(g)) {
    if (!v) continue;
    const m = k.startsWith("PS:") ? pseudo.find((p) => p.name === k.slice(3))?.mw : mws[k];
    if (!m) return null;
    s += m * v;
  }
  return s / t;
}

/** Molecular weights of the components, kept once loaded (the workflow stage checks use them). */
const MW_CACHE: Record<string, number> = {};
/** Component list from the server: names, molecular weights and the usual order. */
export function useComponents() {
  const [comps, setComps] = useState<Json[]>([]);
  useEffect(() => { api.components().then((x: Json[]) => { x.forEach((q) => { MW_CACHE[q.key] = q.mw; }); setComps(x); }).catch(() => undefined); }, []);
  return useMemo(() => {
    const name: Record<string, string> = {}, mw: Record<string, number> = {}, order: Record<string, number> = {};
    comps.forEach((x, i) => { name[x.key] = x.name; mw[x.key] = x.mw; order[x.key] = i; });
    const label = (k: string) => (k.startsWith("PS:") ? `${k.slice(3)} (pseudo-component)` : name[k] ?? k);
    const sort = (keys: string[]) => [...keys].sort((a, b) => (a.startsWith("PS:") ? 1000 : order[a] ?? 500) - (b.startsWith("PS:") ? 1000 : order[b] ?? 500) || a.localeCompare(b));
    return { comps, mw, label, sort };
  }, [comps]);
}

/** A number box that lets the user type freely ("1.", "-", "2,5") and reports a number (or null when cleared). */
export function Num({ value, onChange, nullable = true, label, width, placeholder, onFocus, className }: {
  value: number | null | undefined; onChange: (v: number | null) => void; nullable?: boolean; label: string; width?: number; placeholder?: string;
  onFocus?: () => void; className?: string }) {
  const parse = (t: string): number | null | undefined => {
    const x = t.trim().replace(",", ".");
    if (x === "") return nullable ? null : undefined;
    return /^-?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/.test(x) ? parseFloat(x) : undefined;
  };
  const [t, setT] = useState(value == null ? "" : String(value));
  useEffect(() => { if (parse(t) !== (value ?? null)) setT(value == null ? "" : String(value)); }, [value]); // eslint-disable-line react-hooks/exhaustive-deps
  return <input className={`inp num ${className ?? ""}`} inputMode="decimal" aria-label={label} title={label} placeholder={placeholder} value={t}
    style={width ? { width } : undefined} onFocus={onFocus}
    onChange={(e) => { setT(e.target.value); const v = parse(e.target.value); if (v !== undefined) onChange(v); }} />;
}

/** Data warnings (0.7.6, the Case book side of casebook/datacheck.py): a section whose gas analysis does not belong to the molar
 * mass stated beside it (beyond MW_TOL_PCT), or whose composition repeats another section's of the same case while the stated
 * molar masses differ. Names the case, the computed and stated MW and the likely cause. */
export const MW_TOL_PCT = 1.0;
export type DataWarning = { bundle: number; ci: number; si: number; kind: "mw_mismatch" | "copied_composition"; computed: number | null; stated: number | null; text: string };
const VAR_RE = /\bMW\s*([+-])\s*(\d+(?:\.\d+)?)/gi;
const varLabels = (c: Json) => [...new Set([...`${c.group ?? ""} ${c.name ?? ""}`.matchAll(VAR_RE)].map((m) => Number(m[2]) * (m[1] === "+" ? 1 : -1)))];
const sameComp = (a: Record<string, number>, b: Record<string, number>) => {
  const ka = Object.entries(a ?? {}).filter(([, v]) => v), kb = Object.entries(b ?? {}).filter(([, v]) => v);
  return ka.length > 0 && ka.length === kb.length && ka.every(([k, v]) => Math.abs(v - Number(b[k] ?? 0)) < 1e-6);
};
function baseOf(b: Json, c: Json): Json | null {
  const stem = String(c.name).replace(VAR_RE, "").replace(/\s+/g, " ").replace(/^[\s\-()]+|[\s\-()]+$/g, "").toLowerCase();
  const plain = (b.cases as Json[]).filter((x) => x !== c && !varLabels(x).length);
  const hit = plain.find((x) => String(x.name).trim().toLowerCase() === stem || stem.startsWith(String(x.name).trim().toLowerCase()));
  if (hit) return hit;
  const key = /\bcase\s*[-#:]?\s*(\w+)/i.exec(stem)?.[1];
  const hits = key ? plain.filter((x) => /\bcase\s*[-#:]?\s*(\w+)/i.exec(x.name)?.[1]?.toLowerCase() === key.toLowerCase()) : [];
  return hits.length === 1 ? hits[0] : null;
}
export function dataWarnings(book: Json, mws: Record<string, number>, tol = MW_TOL_PCT): DataWarning[] {
  const out: DataWarning[] = [];
  const ps = book?.pseudo ?? [];
  const f2 = (x: number) => fmt(x, 2);
  (book?.bundles ?? []).forEach((b: Json, bi: number) => (b.cases ?? []).forEach((c: Json, ci: number) => (c.sections ?? []).forEach((s: Json, si: number) => {
    if (total(s.components) <= 0) return;
    const sec = b.section_names[si] ?? `Section ${si + 1}`;
    const mw = mwOf(s.components, mws, ps);
    const sj = (c.sections as Json[]).findIndex((o, j) => j !== si && total(o.components) > 0 && sameComp(o.components, s.components));
    const o = sj >= 0 ? c.sections[sj] : null;
    const bad = (x: Json) => { const m = mwOf(x.components, mws, ps); return !!(m && x.mw && Math.abs(m - x.mw) / x.mw * 100 > tol); };
    const differ = !!(o && o.mw && s.mw && Math.abs(o.mw - s.mw) / s.mw * 100 > tol);
    const d = mw && s.mw ? (100 * (mw - s.mw)) / s.mw : null;
    const isBad = d != null && Math.abs(d) > tol;
    const copy = differ && (isBad || (sj < si && !bad(o)));
    if (!isBad && !copy) return;
    const osec = sj >= 0 ? b.section_names[sj] ?? "" : "";
    let cause: string;
    if (copy) cause = `the composition of ${osec} is repeated in this column, while the stated molar masses differ (${f2(o.mw)} in ${osec}, ${f2(s.mw)} here): one gas analysis was probably given for both sections; the ${sec} gas usually loses heavy ends and water in the interstage knockout`;
    else cause = mwCause(b, c, si, s, mw as number, mws, ps, tol);
    const name = caseLabelOf(c);
    const text = d != null ? `${name} · ${sec}: molar mass from the composition ${f2(mw as number)} vs ${f2(s.mw)} kg/kmol stated (${d >= 0 ? "+" : ""}${fmt(d, 1)} %, tolerance ±${tol} %). Likely cause: ${cause}. The run uses the composition: check it against the datasheet.`
      : `${name} · ${sec}: same composition as ${osec} although the stated molar masses differ. Likely cause: ${cause}.`;
    out.push({ bundle: bi, ci, si, kind: copy ? "copied_composition" : "mw_mismatch", computed: mw, stated: s.mw ?? null, text });
  })));
  return out;
}
function mwCause(b: Json, c: Json, si: number, s: Json, mw: number, mws: Record<string, number>, ps: Json[], tol: number): string {
  const w = Number(s.components?.H2O ?? 0);
  if (w > 0) {
    const { H2O: _w, ...dryC } = s.components;
    const dry = mwOf(dryC, mws, ps);
    if (dry && Math.abs(dry - s.mw) / s.mw * 100 <= tol / 2) return `the stated MW is on a dry basis: without its ${w} mol % water the composition gives ${fmt(dry, 2)}`;
  }
  const labs = varLabels(c);
  const base = labs.length ? baseOf(b, c) : null;
  const bs = base?.sections?.[si];
  const bmw = bs && total(bs.components) > 0 ? mwOf(bs.components, mws, ps) : null;
  if (base && bmw) {
    const shift = mw - bmw, st = bs.mw ? s.mw - bs.mw : null, lim = (tol / 100) * s.mw;
    const near = (x: number) => labs.find((v) => Math.abs(x - v) <= lim);
    const sg = (x: number) => `${x >= 0 ? "+" : ""}${fmt(x, 2)}`;
    const ml = (v: number) => `MW${v >= 0 ? "+" : ""}${v}`;
    if (st == null || Math.abs(shift - st) > lim) {
      const n1 = near(shift), n2 = st == null ? undefined : near(st);
      return `the composition is ${sg(shift)} kg/kmol from its base case ${caseLabelOf(base)} (${fmt(bmw, 2)})${n1 != null ? `, as ${ml(n1)}` : ""}`
        + (st != null ? `, while the stated MW is ${sg(st)} from the base${n2 != null ? `, as ${ml(n2)}` : ""}` : "")
        + ` (case labelled ${labs.map(ml).join(" / ")}): probably the analysis of another variant`;
    }
  }
  const same = (b.cases as Json[]).filter((x) => x !== c && x.sections?.[si]?.mw && Math.abs(x.sections[si].mw - mw) / mw * 100 <= 0.2).map(caseLabelOf);
  if (same.length) return `the composition matches the stated MW of ${same.slice(0, 3).join(", ")}: probably that case's analysis`;
  return "a typing error in the stated MW or in the composition, or the composition of another case";
}

/** Checks of the book as it is now: missing values, composition totals, MW from the composition vs the datasheet. */
export function liveChecks(book: Json, mws: Record<string, number>, bundleOnly?: number) {
  const out: { status: string; text: string; bundle: number }[] = [];
  const warns = dataWarnings(book, mws);
  book.bundles.forEach((b: Json, bi: number) => {
    if (bundleOnly !== undefined && bi !== bundleOnly) return;
    colsOf(b).forEach((x) => {
      const c = b.cases[x.ci], s = secOf(b, x);
      const where = `${caseName(c)} · ${b.section_names[x.si]}`;
      const m = missingIn(b, x.ci, x.si);
      if (m.length) out.push({ bundle: bi, status: c.use ? "fail" : "review", text: `${where}: missing ${m.join(", ")}${c.use ? "" : " (case not used)"}` });
      const inh = c.use ? inheritFrom(b, x.ci, x.si, mws, book.pseudo ?? []) : null;
      if (inh) out.push({ bundle: bi, status: "attention", text: `${where}: no composition on the datasheet: the composition of ${inh.from} is used (${inh.why})` });
      const t = total(s.components);
      if (t > 0 && Math.abs(t - 100) > 0.6) out.push({ bundle: bi, status: "attention", text: `${where}: composition adds up to ${fmt(t, 2)} mol % (normalised to 100 in the analysis)` });
      const w = warns.find((q) => q.bundle === bi && q.ci === x.ci && q.si === x.si);
      if (w) { out.push({ bundle: bi, status: "attention", text: w.text }); return; }
      const mw = t > 0 && s.mw ? mwOf(s.components, mws, book.pseudo ?? []) : null;
      if (mw && s.mw) {
        const d = (100 * (mw - s.mw)) / s.mw;
        out.push({ bundle: bi, status: Math.abs(d) <= 1 ? "pass" : "attention",
          text: `${where}: molecular weight from the composition ${fmt(mw, 2)} vs datasheet ${fmt(s.mw, 2)} kg/kmol (${d >= 0 ? "+" : ""}${fmt(d, 1)} %)` });
      }
    });
  });
  return out;
}

/** Checks of the case book for the workflow stage state (fail / attention / review / pass). */
export const bookChecks = (book: Json) => (book?.bundles?.length ? liveChecks(book, MW_CACHE) : []);
/** A case of the book with every section complete. */
export const hasCompleteCase = (book: Json) => (book?.bundles ?? []).some((b: Json) => (b.cases ?? []).some((c: Json) =>
  c.use && b.section_names.every((_: string, si: number) => c.sections?.[si] && !missingIn(b, (b.cases as Json[]).indexOf(c), si).length)));
/** Import checks that need attention in the datasheet review still open (not yet used). */
export const importAttention = () => (kept.v ? (kept.v.res.checks as Json[]).filter((k) => k.status === "fail" || k.status === "attention").length : 0);

/** Construction data of a bundle: label and unit of each field. */
export const CON: Record<string, [string, string]> = {
  impellers_total: ["Impellers", ""], vanes: ["Vanes per impeller", ""], impeller_diameters_mm: ["Impeller diameters", "mm"],
  shaft_diameters_impellers_mm: ["Shaft diameter at the impellers", "mm"], shaft_diameter_coupling_mm: ["Shaft diameter at the coupling", "mm"],
  critical_speeds_rpm: ["Critical speeds", "rpm"], casing_split: ["Casing split", ""], casing_material: ["Casing material", ""],
  impeller_material: ["Impeller material", ""], max_casing_capacity_am3_h: ["Maximum casing capacity", "Am³/h"],
  settle_out_pressure_bara: ["Settle-out pressure", "bara"], nozzles: ["Nozzle", ""],
  shaft_material: ["Shaft material", ""], diaphragm_material: ["Diaphragm material", ""], balance_piston_material: ["Balance piston material", ""],
  balance_piston_diameter_mm: ["Balance piston diameter", "mm"], materials: ["Other materials", ""], end_seal_type: ["Shaft end seal", ""],
  bearing_journal_type: ["Journal bearings", ""], bearing_thrust_type: ["Thrust bearing", ""], mcs_rpm: ["Maximum continuous speed", "rpm"],
  trip_rpm: ["Trip speed", "rpm"], mawp_barg: ["Maximum allowable working pressure", "barg"], max_design_temperature_c: ["Maximum design temperature", "°C"],
  mdmt_c: ["Minimum design metal temperature", "°C"], hydrotest_barg: ["Hydrotest pressure", "barg"], relief_set_barg: ["Relief valve set pressure", "barg"],
  sour_service: ["Sour service", ""], h2s_mol_pct: ["H₂S", "mol %"], chlorides_ppm: ["Chlorides", "ppm"], weights_kg: ["Weights", "kg"],
};
const num0 = (v: number) => fmt(v, Number.isInteger(v) ? 0 : 1);
/** A construction value as text (lists with " / ", the settle-out pressure with its gauge note, a nozzle as one line). */
export function conText(field: string, v: Json): string {
  if (v == null || v === "") return "–";
  if (Array.isArray(v)) return v.length ? v.map((x) => (typeof x === "number" ? num0(x) : String(x))).join(" / ") : "–";
  if (field === "nozzles" && typeof v === "object") return [v.service, v.size, v.rating, v.facing, v.orientation].filter(Boolean).join(" · ");
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (typeof v === "object" && !("value" in v)) return Object.entries(v).map(([k, x]) => `${k}: ${typeof x === "number" ? num0(x) : String(x)}`).join(" · ") || "–";
  if (typeof v === "object" && "value" in v) return `${num0(v.value)} ${v.gauge ? "barg" : "bara"}`;
  return typeof v === "number" ? num0(v) : String(v);
}

// ------------------------------------------------------------------ datasheet import
export type Sel = { key?: string; page: number; box: number[] | null; text?: string };
export type Kept = { res: Json; book: Json; client: string; bi: number; baro0: number };
export const kept: { v: Kept | null } = { v: null };   // the last review survives a visit to another page
/** 0.7.8 AI Link: a review the assistant read (import_datasheet) shown on the Datasheet import view; the open page takes it at
 *  once (its `got`), otherwise it is kept for the page to show when it opens. */
export const importHook: { got: ((r: Json) => void) | null } = { got: null };
export const showImport = (r: Json, client = "") => {
  if (importHook.got) importHook.got(r);
  else kept.v = { res: r, book: r.book, client: client || r.book?.source?.client || "", bi: 0, baro0: r.book?.barometer_bara ?? 1.01325 };
};

export const fkey = (b: number, c: number, s: number, f: string) => `${b}|${c}|${s}|${f}`;
/** The book field a finding fills ("vendor.flow_std" is stored per unit). */
export const findingField = (f: Json) => (f.field === "vendor.flow_std" ? `vendor.flow_std_${String(f.unit).toLowerCase()}` : f.field);

type Row = { field: string; label: string; unit: (s: Json) => string; get: (s: Json) => number | null; set: (s: Json, v: number | null) => Json;
  need?: (s: Json) => boolean; head?: (b: Json, setAll: (patch: (s: Json) => Json) => void) => ReactNode };

export function conditionRows(b: Json): Row[] {
  const secs = colsOf(b).map((x) => secOf(b, x));
  const any = (k: string) => secs.some((s) => s[k] != null);
  const unitSel = (val: string, opts: string[], label: string, on: (v: string) => void) =>
    <select className="inp tiny" value={val} aria-label={label} onChange={(e) => on(e.target.value)}>{opts.map((u) => <option key={u} value={u}>{u3(u)}</option>)}</select>;
  const first = secs[0] ?? emptySection();
  const rows: Row[] = [
    { field: "suction_pressure", label: "Suction pressure", unit: (s) => s.suction_pressure_unit, get: (s) => s.suction_pressure,
      set: (s, v) => ({ ...s, suction_pressure: v }), need: (s) => s.suction_pressure == null,
      head: (_b, all) => unitSel(first.suction_pressure_unit, P_UNITS, "Suction pressure unit, all columns", (u) => all((s) => ({ ...s, suction_pressure_unit: u }))) },
    { field: "suction_temperature", label: "Suction temperature", unit: (s) => s.temperature_unit, get: (s) => s.suction_temperature,
      set: (s, v) => ({ ...s, suction_temperature: v }), need: (s) => s.suction_temperature == null,
      head: (_b, all) => unitSel(first.temperature_unit, T_UNITS, "Temperature unit, all columns", (u) => all((s) => ({ ...s, temperature_unit: u }))) },
    { field: "discharge_pressure", label: "Discharge pressure", unit: (s) => s.discharge_pressure_unit, get: (s) => s.discharge_pressure,
      set: (s, v) => ({ ...s, discharge_pressure: v }), need: (s) => s.discharge_pressure == null,
      head: (_b, all) => unitSel(first.discharge_pressure_unit, P_UNITS, "Discharge pressure unit, all columns", (u) => all((s) => ({ ...s, discharge_pressure_unit: u }))) },
  ];
  if (any("discharge_temperature")) rows.push({ field: "discharge_temperature", label: "Discharge temperature", unit: (s) => s.temperature_unit,
    get: (s) => s.discharge_temperature, set: (s, v) => ({ ...s, discharge_temperature: v }) });
  rows.push(
    { field: "flow_std", label: "Flow", unit: (s) => `${u3(s.flow_unit)} ${s.flow_basis}`, get: (s) => s.flow_value, set: (s, v) => ({ ...s, flow_value: v }),
      need: (s) => s.flow_value == null && s.mass_flow_kg_h == null,
      head: (_b, all) => <>{unitSel(first.flow_unit, F_UNITS, "Flow unit, all columns", (u) => all((s) => ({ ...s, flow_unit: u })))}
        {unitSel(first.flow_basis, ["wet", "dry"], "Flow basis, all columns", (u) => all((s) => ({ ...s, flow_basis: u })))}</> },
    { field: "mass_flow", label: "Mass flow", unit: () => "kg/h", get: (s) => s.mass_flow_kg_h, set: (s, v) => ({ ...s, mass_flow_kg_h: v }) },
    { field: "mw", label: "Molecular weight", unit: () => "kg/kmol", get: (s) => s.mw, set: (s, v) => ({ ...s, mw: v }) },
  );
  if (any("z1")) rows.push({ field: "z1", label: "Compressibility Z1", unit: () => "", get: (s) => s.z1, set: (s, v) => ({ ...s, z1: v }) });
  if (any("k1")) rows.push({ field: "k1", label: "cp/cv k1", unit: () => "", get: (s) => s.k1, set: (s, v) => ({ ...s, k1: v }) });
  if (any("inlet_flow_am3_h")) rows.push({ field: "inlet_flow_am3_h", label: "Inlet volume flow", unit: () => "Am³/h", get: (s) => s.inlet_flow_am3_h,
    set: (s, v) => ({ ...s, inlet_flow_am3_h: v }) });
  const vkeys = vsort([...new Set(secs.flatMap((s) => Object.keys(s.vendor ?? {})))]);
  vkeys.forEach((k) => {
    const [l, u] = vendorLabel(k);
    rows.push({ field: `vendor.${k}`, label: `Vendor ${l.charAt(0).toLowerCase()}${l.slice(1)}`, unit: () => u, get: (s) => s.vendor?.[k] ?? null,
      set: (s, v) => { const vd = { ...s.vendor }; if (v == null) delete vd[k]; else vd[k] = v; return { ...s, vendor: vd }; } });
  });
  return rows;
}

/** Sentences "where: what" as check-bar items. */
// ------------------------------------------------------------------ machine of a bundle (0.6.2)
/** A list of numbers typed as "15 / 15 / 17" (also commas or spaces); stored when the box is left or Enter is pressed. */
export function ListInput({ value, onChange, label, integer, width = 220 }: { value: number[]; onChange: (v: number[]) => void; label: string; integer?: boolean; width?: number }) {
  const show = (v: number[]) => (v ?? []).map((x) => String(x)).join(" / ");
  const [t, setT] = useState(show(value));
  const focus = useRef(false);
  useEffect(() => { if (!focus.current) setT(show(value)); }, [value]); // eslint-disable-line react-hooks/exhaustive-deps
  const commit = () => {
    const xs = t.split(/[\/,;\s]+/).map((x) => x.trim()).filter(Boolean).map(Number).filter((x) => Number.isFinite(x) && x > 0);
    const v = integer ? xs.map(Math.round) : xs;
    if (show(v) !== show(value)) onChange(v);
    setT(show(v));
  };
  return <input className="inp" value={t} aria-label={label} title={label} style={{ width }} placeholder="e.g. 340 / 330 / 320"
    onFocus={() => { focus.current = true; }} onBlur={() => { focus.current = false; commit(); }}
    onChange={(e) => setT(e.target.value)} onKeyDown={(e) => e.key === "Enter" && commit()} />;
}

/** A text box stored on every keystroke. */
export const TextIn = ({ value, onChange, label, width = 160 }: { value: string; onChange: (v: string) => void; label: string; width?: number }) =>
  <input className="inp" value={value ?? ""} aria-label={label} title={label} style={{ width }} onChange={(e) => onChange(e.target.value)} />;

const blankMachine = () => ({ impellers: null, impeller_diameters_mm: [], vanes: [] });

/** The machine of one bundle: rate the vendor's machine or let CentriForge design it; arrangement, impellers per section, speed,
 *  design case and the construction data from the datasheet. Edits go into the case book (they change the results like any input). */
export function MachineEditor({ b, setBundle, used, fixed }: { b: Json; setBundle: (nb: Json) => void; used?: Json; fixed?: string }) {
  const n = b.section_names.length;
  const mach: Json[] = Array.from({ length: n }, (_, i) => ({ ...blankMachine(), ...(b.machine?.[i] ?? {}) }));
  const setMach = (i: number, patch: Json) => setBundle({ ...b, machine: mach.map((m, j) => (j === i ? { ...m, ...patch } : m)) });
  const con: Json = b.construction ?? {};
  const setCon = (patch: Json) => setBundle({ ...b, construction: { ...con, ...patch } });
  const entered: (number | null)[] = mach.map((m) => m.impellers ?? null);
  const nEntered = entered.filter((x) => x != null).length;
  const sum = entered.reduce((a: number, x) => a + (x ?? 0), 0);
  const dsTotal: number | null = con.impellers_total ?? (con.vanes?.length || null);
  const mismatch = nEntered === n && dsTotal != null && sum !== dsTotal;
  const names: string[] = [...new Set<string>((b.cases ?? []).filter((x: Json) => x.use).map((x: Json) => caseLabelOf(x)))];
  const src = (f: string) => con.source?.[f] ? <span className="muted small"> · datasheet p. {con.source[f].page + 1}</span> : null;
  const nozzles: Json[] = con.nozzles ?? [];
  const setNoz = (i: number, patch: Json) => setCon({ nozzles: nozzles.map((z, j) => (j === i ? { ...z, ...patch } : z)) });
  const filled = Object.entries(con).filter(([k, v]) => k !== "source" && v != null && v !== "" && !(Array.isArray(v) && !v.length)).length;
  const conRow = (f: string, input: ReactNode) => { const [l, u] = CON[f]; return (
    <tr key={f}><th scope="row" className="q">{l}{u && <span className="u">{u}</span>}</th><td>{input}{src(f)}</td></tr>); };

  return (
    <div className="card mc-card" id="machine-card">
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 4 }}>
        <h3 style={{ margin: 0 }}>Machine · {b.name}</h3>
        {fixed && <span className={`wf-s ${fixed === "fixed" ? "done" : fixed === "outdated" ? "outdated" : "todo"}`}>
          {fixed === "fixed" ? "✓ Machine fixed" : fixed === "outdated" ? "↻ Fixed with other inputs – fix it again" : "○ Not fixed yet"}</span>}
      </div>
      <p className="muted small" style={{ marginTop: 0 }}>All sections of the bundle sit on one shaft in one casing and run at one speed.</p>
      <div className="mc-grid">
        <label>Machine
          <select className="inp" value={b.mode ?? "design"} aria-label="Machine mode" onChange={(e) => setBundle({ ...b, mode: e.target.value })}>
            <option value="vendor">Vendor machine – rate it</option><option value="design">CentriForge design</option></select></label>
        <label>Arrangement
          <select className="inp" value={b.arrangement ?? ""} aria-label="Arrangement" onChange={(e) => setBundle({ ...b, arrangement: e.target.value || null })}>
            <option value="">Automatic ({n === 2 ? "back-to-back" : "in-line"})</option><option value="in_line">In-line</option>
            <option value="back_to_back">Back-to-back</option></select></label>
        <label>Rated speed<span className="u">rpm, blank = automatic</span>
          <Num value={b.speed_rated_rpm ?? null} label="Rated speed rpm" width={120} placeholder="automatic" onChange={(v) => setBundle({ ...b, speed_rated_rpm: v })} /></label>
        <label>Design case<span className="u">the machine is sized or rated on it</span>
          <select className="inp" value={b.design_case ?? ""} aria-label="Design case" onChange={(e) => setBundle({ ...b, design_case: e.target.value || null })}>
            <option value="">Automatic (highest vendor speed, else rated / design case)</option>
            {names.map((x) => <option key={x} value={x}>{x}</option>)}</select></label>
        <label>Anti-surge control line<span className="u">% from surge, blank = vendor turndown in its recycle cases, else the basis</span>
          <Num value={b.surge_control_pct ?? null} label="Anti-surge control line %" width={120} placeholder="automatic"
            onChange={(v) => setBundle({ ...b, surge_control_pct: v == null ? null : Math.max(0, Math.min(50, v)) })} /></label>
        <label>Anti-surge loops<span className="u">where the recycle goes</span>
          <select className="inp" value={b.recycle ?? ""} aria-label="Anti-surge loops" onChange={(e) => setBundle({ ...b, recycle: e.target.value || null })}>
            <option value="">Automatic (from the datasheet's recycle flows, else one per section)</option>
            <option value="section">One loop per section</option><option value="overall">One loop around the bundle</option></select></label>
      </div>
      <div className="mc-imps">
        <span className="mc-lab">Impellers per section<span className="u">blank = from the section head</span></span>
        {b.section_names.map((sn: string, i: number) => (
          <label key={i} className="imp-inline">{sn}
            <Num value={entered[i]} label={`${sn} impellers`} width={92} placeholder="from head"
              onChange={(v) => setMach(i, { impellers: v == null ? null : Math.max(1, Math.min(12, Math.round(v))) })} /></label>))}
        <span className="mc-total">Total {nEntered === n ? <b>{sum}</b> : nEntered ? <><b>{sum}</b> entered + the rest from head</> : "from head"}
          {dsTotal != null && <> · datasheet <b>{dsTotal}</b></>}
          {used?.stages_per_section && <span className="muted"> · last run {used.stages_per_section.join(" + ")}</span>}</span>
      </div>
      {mismatch && <p className="status attention mc-warn">Check: the sections add up to {sum} impellers, the datasheet gives {dsTotal}.</p>}
      {b.mode === "vendor" && !dsTotal && nEntered < n && <p className="muted small">No impeller count on the datasheet: enter the impellers per section to rate the
        vendor's machine, or the count is taken from the head.</p>}
      <details className="mc-con">
        <summary>Construction data <span className="muted">— {filled ? `${filled} item${filled === 1 ? "" : "s"}${con.source && Object.keys(con.source).length ? ", read from the datasheet" : ""}, editable` : "none yet"}</span></summary>
        <div className="scroll"><table className="t bk mc-table"><tbody>
          {conRow("impellers_total", <Num value={con.impellers_total ?? null} label="Impellers on the datasheet" width={70} onChange={(v) => setCon({ impellers_total: v == null ? null : Math.round(v) })} />)}
          {conRow("vanes", <ListInput value={con.vanes ?? []} integer label="Vanes per impeller" onChange={(v) => setCon({ vanes: v })} />)}
          {conRow("impeller_diameters_mm", <ListInput value={con.impeller_diameters_mm ?? []} label="Impeller diameters mm" onChange={(v) => setCon({ impeller_diameters_mm: v })} />)}
          {conRow("shaft_diameters_impellers_mm", <ListInput value={con.shaft_diameters_impellers_mm ?? []} label="Shaft diameter at the impellers mm" onChange={(v) => setCon({ shaft_diameters_impellers_mm: v })} />)}
          {conRow("shaft_diameter_coupling_mm", <Num value={con.shaft_diameter_coupling_mm ?? null} label="Shaft diameter at the coupling mm" width={90} onChange={(v) => setCon({ shaft_diameter_coupling_mm: v })} />)}
          {conRow("critical_speeds_rpm", <ListInput value={con.critical_speeds_rpm ?? []} label="Critical speeds rpm" onChange={(v) => setCon({ critical_speeds_rpm: v })} />)}
          {conRow("casing_split", <select className="inp" value={con.casing_split ?? ""} aria-label="Casing split" onChange={(e) => setCon({ casing_split: e.target.value })}>
            <option value="">Not given</option><option value="horizontal">Horizontal (axial split)</option><option value="radial">Radial (barrel)</option></select>)}
          {conRow("casing_material", <TextIn value={con.casing_material} label="Casing material" onChange={(v) => setCon({ casing_material: v })} />)}
          {conRow("impeller_material", <TextIn value={con.impeller_material} label="Impeller material" onChange={(v) => setCon({ impeller_material: v })} />)}
          {conRow("max_casing_capacity_am3_h", <Num value={con.max_casing_capacity_am3_h ?? null} label="Maximum casing capacity Am³/h" width={90} onChange={(v) => setCon({ max_casing_capacity_am3_h: v })} />)}
          {conRow("settle_out_pressure_bara", <Num value={con.settle_out_pressure_bara ?? null} label="Settle-out pressure bara" width={90} onChange={(v) => setCon({ settle_out_pressure_bara: v })} />)}
        </tbody></table></div>
        <h4 className="mc-h4">Nozzles</h4>
        {nozzles.length ? <div className="scroll"><table className="t mc-noz">
          <thead><tr><th>Service</th><th>Size</th><th>Rating</th><th>Facing</th><th>Orientation</th><th /></tr></thead>
          <tbody>{nozzles.map((z, i) => <tr key={i}>
            {(["service", "size", "rating", "facing", "orientation"] as const).map((k) => <td key={k}>
              <TextIn value={z[k]} width={k === "service" ? 190 : 90} label={`Nozzle ${i + 1} ${k}`} onChange={(v) => setNoz(i, { [k]: v })} /></td>)}
            <td><button className="btn tiny" aria-label={`Remove nozzle ${i + 1}`} onClick={() => setCon({ nozzles: nozzles.filter((_, j) => j !== i) })}>×</button></td></tr>)}
          </tbody></table></div> : <p className="muted small">No nozzles listed.</p>}
        <button className="btn" style={{ marginTop: 8 }} onClick={() => setCon({ nozzles: [...nozzles, { service: "", size: "", rating: "", facing: "", orientation: "" }] })}>Add nozzle</button>
        <p className="muted small">Read from the datasheet's construction pages and checked against the analysis: critical speeds against the lateral analysis,
          the maximum casing capacity against the highest inlet flow, the settle-out pressure against the casing design pressure.</p>
      </details>
    </div>
  );
}
