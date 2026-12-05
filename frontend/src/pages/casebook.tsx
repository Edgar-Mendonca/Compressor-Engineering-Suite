// 0.6.0: datasheet import (review next to the source) and the case book (bundles x cases x sections).
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, fmt, type Json } from "../api";
import { ModulePage, Spinner, sub, type Ctx } from "./common";
import { machineState } from "./fingerprint";

type Nav = Ctx & { open: (id: string) => void };

// ------------------------------------------------------------------ shared
const P_UNITS = ["bara", "barg", "kPa(a)", "kPa(g)", "MPa(a)", "MPa(g)", "psia", "psig"];
const T_UNITS = ["°C", "°F", "K"];
const F_UNITS = ["MMSCFD", "MMSCMD", "Sm3/h", "Nm3/h", "Am3/h", "kg/s", "kg/h", "lb/h"];
const u3 = (u: string) => String(u ?? "").replace("m3", "m³");
const STATUS_WORD: Record<string, string> = { pass: "Pass", fail: "Fail", attention: "Attention", review: "Review" };

/** Vendor values: label and unit for each key stored in a section's vendor table. */
const VENDOR: Record<string, [string, string]> = {
  power_kw: ["Gas power", "kW"], train_power_kw: ["Train power", "kW"], head_kj_kg: ["Polytropic head", "kJ/kg"], eta_p_pct: ["Polytropic efficiency", "%"],
  speed_rpm: ["Speed", "rpm"], surge_flow_m3_h: ["Surge flow", "m³/h"], turndown_pct: ["Turndown", "%"], recycle_flow_kg_h: ["Recycle flow", "kg/h"],
  phi: ["Flow coefficient φ", ""], psi: ["Head coefficient ψ", ""], mass_flow_kg_h: ["Mass flow", "kg/h"],
};
const VORDER = Object.keys(VENDOR);
const vendorLabel = (k: string): [string, string] => VENDOR[k] ?? (k.startsWith("flow_std_") ? ["Standard flow", u3(k.slice(9).toUpperCase())] : [k.replace(/_/g, " "), ""]);
const vsort = (keys: string[]) => [...keys].sort((a, b) => ((VORDER.indexOf(a) + 1) || 99) - ((VORDER.indexOf(b) + 1) || 99));

export const emptySection = (): Json => ({
  components: {}, flow_value: null, flow_unit: "MMSCFD", flow_basis: "wet", mass_flow_kg_h: null, suction_pressure: null, suction_pressure_unit: "bara",
  suction_temperature: null, discharge_pressure: null, discharge_pressure_unit: "bara", temperature_unit: "°C", discharge_temperature: null,
  mw: null, z1: null, k1: null, inlet_flow_am3_h: null, vendor: {},
});
const EMPTY_BOOK = { barometer_bara: 1.01325, bundles: [], active_bundle: 0, active_section: 0, pseudo: [], source: {} };

type Col = { ci: number; si: number };
const colsOf = (b: Json): Col[] => (b?.cases ?? []).flatMap((_: Json, ci: number) => (b.section_names as string[]).map((_n, si) => ({ ci, si })));
const secOf = (b: Json, x: Col): Json => b.cases[x.ci]?.sections?.[x.si] ?? emptySection();
const caseName = (c: Json) => `${c.name}${c.group ? ` · ${c.group}` : ""}`;

/** New book with one section changed (sections are added when the case has fewer than the bundle). */
function withSection(book: Json, bi: number, ci: number, si: number, patch: (s: Json) => Json): Json {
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

const total = (g: Record<string, number>) => Object.values(g ?? {}).reduce((a, v) => a + Number(v || 0), 0);

/** Molecular weight of a composition, or null when a component is unknown. */
function mwOf(g: Record<string, number>, mws: Record<string, number>, pseudo: Json[]): number | null {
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
function useComponents() {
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

function CheckList({ items, empty }: { items: { status: string; text: string }[]; empty: string }) {
  const order: Record<string, number> = { fail: 0, attention: 1, review: 2, pass: 3 };
  if (!items.length) return <p className="muted">{empty}</p>;
  return (
    <div className="scroll"><table className="t">
      <thead><tr><th>Check</th><th>Result</th></tr></thead>
      <tbody>{[...items].sort((a, b) => (order[a.status] ?? 9) - (order[b.status] ?? 9)).map((i, k) => (
        <tr key={k} className={i.status}><td>{i.text}</td><td><span className={`status ${i.status}`}>{STATUS_WORD[i.status] ?? i.status}</span></td></tr>))}
      </tbody></table></div>
  );
}

/** Checks of the book as it is now: missing values, composition totals, MW from the composition vs the datasheet. */
function liveChecks(book: Json, mws: Record<string, number>, bundleOnly?: number) {
  const out: { status: string; text: string; bundle: number }[] = [];
  book.bundles.forEach((b: Json, bi: number) => {
    if (bundleOnly !== undefined && bi !== bundleOnly) return;
    colsOf(b).forEach((x) => {
      const c = b.cases[x.ci], s = secOf(b, x);
      const where = `${caseName(c)} · ${b.section_names[x.si]}`;
      const m = missingOf(s);
      if (m.length) out.push({ bundle: bi, status: c.use ? "fail" : "review", text: `${where}: missing ${m.join(", ")}${c.use ? "" : " (case not used)"}` });
      const t = total(s.components);
      if (t > 0 && Math.abs(t - 100) > 0.6) out.push({ bundle: bi, status: "attention", text: `${where}: composition adds up to ${fmt(t, 2)} mol % (normalised to 100 in the analysis)` });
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
  c.use && b.section_names.every((_: string, si: number) => c.sections?.[si] && !missingOf(c.sections[si]).length)));
/** Import checks that need attention in the datasheet review still open (not yet used). */
export const importAttention = () => (kept ? (kept.res.checks as Json[]).filter((k) => k.status === "fail" || k.status === "attention").length : 0);

/** Construction data of a bundle: label and unit of each field. */
const CON: Record<string, [string, string]> = {
  impellers_total: ["Impellers", ""], vanes: ["Vanes per impeller", ""], impeller_diameters_mm: ["Impeller diameters", "mm"],
  shaft_diameters_impellers_mm: ["Shaft diameter at the impellers", "mm"], shaft_diameter_coupling_mm: ["Shaft diameter at the coupling", "mm"],
  critical_speeds_rpm: ["Critical speeds", "rpm"], casing_split: ["Casing split", ""], casing_material: ["Casing material", ""],
  impeller_material: ["Impeller material", ""], max_casing_capacity_am3_h: ["Maximum casing capacity", "Am³/h"],
  settle_out_pressure_bara: ["Settle-out pressure", "bara"], nozzles: ["Nozzle", ""],
};
const num0 = (v: number) => fmt(v, Number.isInteger(v) ? 0 : 1);
/** A construction value as text (lists with " / ", the settle-out pressure with its gauge note, a nozzle as one line). */
function conText(field: string, v: Json): string {
  if (v == null || v === "") return "–";
  if (Array.isArray(v)) return v.length ? v.map((x) => (typeof x === "number" ? num0(x) : String(x))).join(" / ") : "–";
  if (field === "nozzles" && typeof v === "object") return [v.service, v.size, v.rating, v.facing, v.orientation].filter(Boolean).join(" · ");
  if (typeof v === "object" && "value" in v) return `${num0(v.value)} ${v.gauge ? "barg" : "bara"}`;
  return typeof v === "number" ? num0(v) : String(v);
}

// ------------------------------------------------------------------ datasheet import
type Sel = { key?: string; page: number; box: number[] | null; text?: string };
type Kept = { res: Json; book: Json; client: string; bi: number; baro0: number };
let kept: Kept | null = null;   // the last review survives a visit to another page

const fkey = (b: number, c: number, s: number, f: string) => `${b}|${c}|${s}|${f}`;
/** The book field a finding fills ("vendor.flow_std" is stored per unit). */
const findingField = (f: Json) => (f.field === "vendor.flow_std" ? `vendor.flow_std_${String(f.unit).toLowerCase()}` : f.field);

type Row = { field: string; label: string; unit: (s: Json) => string; get: (s: Json) => number | null; set: (s: Json, v: number | null) => Json;
  need?: (s: Json) => boolean; head?: (b: Json, setAll: (patch: (s: Json) => Json) => void) => ReactNode };

function conditionRows(b: Json): Row[] {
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

export function ImportPage(c: Nav) {
  const [client, setClient] = useState(kept?.client ?? "");
  const [clients, setClients] = useState<Json[]>([]);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [res, setRes] = useState<Json>(kept?.res ?? null);
  const [book, setBook] = useState<Json>(kept?.book ?? null);
  const [bi, setBi] = useState(kept?.bi ?? 0);
  const [baro0, setBaro0] = useState(kept?.baro0 ?? 1.01325);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [sel, setSel] = useState<Sel | null>(null);
  const [page, setPage] = useState(0);
  const [map, setMap] = useState<Record<string, string>>({});
  const [askClient, setAskClient] = useState(false);
  const [view, setView] = useState(res ? "review" : "open");
  const cm = useComponents();
  const reload = () => api.casebookClients().then(setClients).catch(() => undefined);
  useEffect(() => { reload(); api.casebookFields().then(setFields).catch(() => undefined); }, []);
  useEffect(() => { kept = res ? { res, book, client, bi, baro0 } : null; }, [res, book, client, bi, baro0]);

  const got = (r: Json) => {
    setRes(r); setBook(r.book); setBaro0(r.book.barometer_bara); setBi(0); setSel(null); setMap({});
    setPage(r.pages.find((p: Json) => p.used)?.index ?? 0); setView("review");
  };
  const readFile = (f: File) => {
    setErr(""); setBusy(`Reading ${f.name}…`);
    const fr = new FileReader();
    fr.onerror = () => { setBusy(""); setErr("The file could not be read."); };
    fr.onload = async () => {
      try {
        const b64 = String(fr.result).split(",", 2)[1] ?? "";
        got(await api.casebookImport({ filename: f.name, data_b64: b64, client: client.trim() || undefined }));
      } catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
    };
    fr.readAsDataURL(f);
  };
  const reread = async () => {
    setErr(""); setBusy("Reading the datasheet again…");
    try { got(await api.casebookImport({ filename: res.book.source?.file ?? "", import_id: res.import_id, client: client.trim() || undefined })); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
  };
  const learn = async (u: Json) => {
    const field = map[u.key];
    if (!client.trim()) { setAskClient(true); return; }
    setErr(""); setBusy("Remembering the row and reading the datasheet again…");
    try { await api.casebookLearn(client.trim(), u.key, field ?? ""); reload(); await reread(); }
    catch (e) { setErr((e as Error).message); setBusy(""); }
  };

  const findings: Json[] = res?.findings ?? [];
  const byKey = useMemo(() => {
    const m: Record<string, Json> = {};
    findings.forEach((f) => { m[fkey(f.bundle, f.case, f.section, findingField(f))] = f; });
    return m;
  }, [findings]);
  const pick = (key: string) => {
    const f = byKey[key];
    if (f) { setSel({ key, page: f.page, box: f.box, text: `“${f.label}” → ${fmt(f.value, 4).replace(/\.?0+$/, "")} ${f.unit}` }); setPage(f.page); }
    else setSel({ key, page, box: null, text: "Typed in or missing: not read from the datasheet." });
  };
  const pickFinding = (f: Json) => { setBi(f.bundle); pick(fkey(f.bundle, f.case, f.section, findingField(f))); };

  const clientBox = (
    <label className="muted imp-field">Client (remembers how this client's rows are labelled)
      <input className="inp" list="imp-clients" value={client} placeholder="e.g. a client or project name" onChange={(e) => { setClient(e.target.value); setAskClient(false); }} />
      <datalist id="imp-clients">{clients.map((x) => <option key={x.name} value={x.name}>{`${x.labels} remembered rows`}</option>)}</datalist>
    </label>
  );
  const openCard = (
    <div className="card imp-open">
      <h3>Open a datasheet</h3>
      <p className="muted">The file is read on this PC only: nothing is uploaded or sent anywhere.</p>
      <div className="row imp-openrow">
        {clientBox}
        <label className="btn primary">Choose PDF or Excel file…
          <input type="file" accept=".pdf,.xlsx,.xlsm" hidden disabled={!!busy} onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) readFile(f); }} /></label>
      </div>
      {busy && <Spinner text={busy} />}
      {err && <div className="error">{err}</div>}
      <p className="muted small">Reads API-style datasheets and process simulation summaries: one column per case and section, quantities with their units on the
        left, gas analyses in the same column layout. Every value keeps the page and position it came from so you can check it on the next screen.</p>
      {res && <p className="small">Now open: <b>{res.book.source?.file}</b>{" "}<button className="chip" onClick={() => setView("review")}>Back to the review</button></p>}
    </div>
  );

  if (!res || !book || view === "open") {
    return <ModulePage key="open" title="Datasheet import"
      lead={<>Read the operating cases, gas analyses and vendor values of a client datasheet (PDF or Excel), check each value against the page it
        came from, then hand the cases to Cases & bundles.</>}
      tabs={[{ id: "open", label: "Open file", body: () => openCard }]} />;
  }

  const b = book.bundles[Math.min(bi, book.bundles.length - 1)];
  const bIdx = Math.min(bi, book.bundles.length - 1);
  const cols = b ? colsOf(b) : [];
  const rows = b ? conditionRows(b) : [];
  const setAll = (patch: (s: Json) => Json) => {
    let nb = book;
    cols.forEach((x) => { nb = withSection(nb, bIdx, x.ci, x.si, patch); });
    setBook(nb);
  };
  const setCell = (x: Col, r: { set: (s: Json, v: number | null) => Json }, v: number | null) => setBook(withSection(book, bIdx, x.ci, x.si, (s) => r.set(s, v)));
  const gasKeys = b ? cm.sort([...new Set(cols.flatMap((x) => Object.keys(secOf(b, x).components ?? {})))]) : [];
  const checks = [
    ...liveChecks(book, cm.mw),
    ...(res.checks as Json[]).filter((k) => k.bundle == null && Math.abs(book.barometer_bara - baro0) < 1e-9).map((k) => ({ ...k, bundle: -1 })),
  ];
  const nBad = checks.filter((k) => k.status === "fail" || k.status === "attention").length;
  const unused: Json[] = res.unused ?? [];

  const head = (
    <thead>
      <tr><th rowSpan={2} className="q0">Quantity</th>{b.cases.map((cs: Json, ci: number) => <th key={ci} colSpan={b.section_names.length} className="case">{caseName(cs)}</th>)}</tr>
      <tr>{cols.map((x) => <th key={`${x.ci}-${x.si}`} className={`n ${x.si === 0 ? "case" : ""}`}>{b.section_names[x.si]}</th>)}</tr>
    </thead>
  );
  const cell = (x: Col, field: string, value: number | null, unit: string, set: (v: number | null) => void, need = false) => {
    const k = fkey(bIdx, x.ci, x.si, field);
    const f = byKey[k];
    const unsure = f && !f.sure;
    return (
      <td key={`${x.ci}-${x.si}`} className={`n ${x.si === 0 ? "case" : ""} ${sel?.key === k ? "on" : ""} ${need ? "miss" : ""} ${f ? "src" : ""}`}>
        <Num value={value} onChange={set} onFocus={() => pick(k)} width={66} label={`${caseName(b.cases[x.ci])} ${b.section_names[x.si]} ${field}`}
          placeholder={need ? "missing" : ""} />
        {unit && <span className="u">{u3(unit)}</span>}
        {unsure && <span className="tag-unit" title={`Unit not stated clearly in “${f.label}”: check it`}>check unit</span>}
      </td>
    );
  };

  const conRows: { r: Json; i: number }[] = ((res.construction ?? []) as Json[]).map((r, i) => ({ r, i })).filter(({ r }) => r.bundle === b?.name);
  const pickCon = (r: Json, i: number) => { setSel({ key: `con:${i}`, page: r.page, box: r.box, text: `“${r.label}” → ${conText(r.field, r.value)}` }); setPage(r.page); };
  const conBoxes = conRows.map(({ r, i }) => ({ page: r.page, box: r.box, title: `${(CON[r.field] ?? [r.field])[0]}: ${conText(r.field, r.value)}`, pick: () => pickCon(r, i) }));
  const left = b && <>
    <div className="row">
      <span className="muted">Bundle</span>
      <div className="chips" style={{ margin: 0 }}>{book.bundles.map((x: Json, i: number) =>
        <button key={i} className={`chip ${i === bIdx ? "on" : ""}`} onClick={() => { setBi(i); setSel(null); }}>{x.name}</button>)}</div>
      <span className="spacer" />
      <label className="muted small imp-inline">Site barometer
        <Num value={book.barometer_bara} nullable={false} width={80} label="Site barometer bara" onChange={(v) => setBook({ ...book, barometer_bara: v })} /> bara</label>
    </div>
    <div className="card imp-tablecard">
      <h3>Conditions and vendor values</h3>
      <div className="scroll"><table className="t bk">{head}
        <tbody>{rows.map((r) => (
          <tr key={r.field}>
            <th scope="row" className="q">{r.label}{r.head && <div className="units">{r.head(b, setAll)}</div>}</th>
            {cols.map((x) => { const s = secOf(b, x); return cell(x, r.field, r.get(s), r.unit(s), (v) => setCell(x, r, v), !!r.need?.(s)); })}
          </tr>))}
        </tbody></table></div>
      <p className="muted small">Click a value to see where it was read. Empty red cells are values the analysis needs: type them in. “Check unit” marks a pressure
        whose label does not say whether it is gauge or absolute (taken as absolute).</p>
    </div>
    <div className="card imp-tablecard">
      <h3>Gas composition · mol %</h3>
      {gasKeys.length ? <div className="scroll"><table className="t bk">{head}
        <tbody>
          {gasKeys.map((k) => (
            <tr key={k}><th scope="row" className="q">{cm.label(k)}</th>
              {cols.map((x) => { const s = secOf(b, x); return cell(x, `gas.${k}`, s.components?.[k] ?? null, "", (v) =>
                setBook(withSection(book, bIdx, x.ci, x.si, (q) => { const g = { ...q.components }; if (v == null) delete g[k]; else g[k] = v; return { ...q, components: g }; }))); })}
            </tr>))}
          <tr className="tot"><th scope="row" className="q">Total</th>{cols.map((x) => { const t = total(secOf(b, x).components);
            return <td key={`${x.ci}-${x.si}`} className={`n ${x.si === 0 ? "case" : ""} ${t > 0 && Math.abs(t - 100) > 0.6 ? "warn" : ""}`}>{t > 0 ? fmt(t, 2) : "–"}</td>; })}</tr>
        </tbody></table></div> : <p className="muted">No gas analysis was found for this bundle. Enter it on Cases & bundles after using the cases.</p>}
      {book.pseudo?.length > 0 && <p className="muted small">Pseudo-components: {book.pseudo.map((p: Json) =>
        `${p.name} (MW ${fmt(p.mw, 1)}${p.liquid_density_kg_m3 ? `, ${fmt(p.liquid_density_kg_m3, 0)} kg/m³` : ""})`).join(" · ")}</p>}
    </div>
    <div className="card imp-tablecard" id="imp-machine">
      <h3>Machine (construction pages) · {b.name}</h3>
      {!conRows.length ? <p className="muted">No construction data was read for this bundle (impellers, vanes, diameters, critical speeds, casing, nozzles).
        Type it in on Cases & bundles, in the Machine card.</p> : <>
        <div className="scroll"><table className="t where">
          <thead><tr><th>Item</th><th>Value</th><th>Read from</th></tr></thead>
          <tbody>{conRows.map(({ r, i }) => { const [l, u] = CON[r.field] ?? [r.field.replace(/_/g, " "), ""]; const on = sel?.key === `con:${i}`;
            return <tr key={i} className={on ? "sel" : ""}>
              <td>{l}{u && typeof r.value !== "object" && <span className="muted"> ({u})</span>}</td>
              <td><button className="chip imp-conval" onClick={() => pickCon(r, i)} title="Show where it was read">{conText(r.field, r.value)}</button></td>
              <td className="muted small">“{r.label}” · page {r.page + 1}</td></tr>; })}
          </tbody></table></div>
        {(() => { const con = b.construction ?? {}; const n = con.impellers_total ?? (con.vanes?.length || null);
          return n ? <p className="small">The bundle has <b>{n} impellers</b>{con.vanes?.length ? " (one per vane count)" : ""}: used as the vendor's machine
            ({b.mode === "vendor" ? "rated as the vendor machine" : "CentriForge design"}). Edit it on Cases & bundles.</p> : null; })()}
      </>}
      <p className="muted small">Click a value to see where it was read. These values describe the vendor's machine; the impeller count and diameters set the
        machine when the bundle is rated as the vendor's machine.</p>
    </div>
    <div className="card imp-tablecard" id="imp-checks">
      <h3>Checks</h3>
      <CheckList items={checks} empty="No checks." />
    </div>
    <div className="card imp-tablecard" id="imp-unused">
      <h3>Rows not recognised · {unused.length}</h3>
      {!unused.length ? <p className="muted">Every row with numbers was recognised.</p> : <>
        <p className="muted small">Rows with numbers that match no known quantity. Pick what a row means: it is remembered for this client and the file is read again
          (edits made above are replaced by the new reading).</p>
        {(askClient || !client.trim()) && <div className={`imp-ask ${askClient ? "on" : ""}`}>{clientBox}
          {askClient && <span className="status attention">Name the client first, then press Remember again.</span>}</div>}
        <div className="scroll"><table className="t where">
          <thead><tr><th>Row label</th><th>Values</th><th>Means</th><th /></tr></thead>
          <tbody>{unused.map((u, i) => (
            <tr key={i} className={sel?.text === `unused:${i}` ? "sel" : ""}>
              <td>{u.label}{u.page != null && <> <button className="chip" onClick={() => { setSel({ page: u.page, box: u.box, text: `unused:${i}` }); setPage(u.page); }}>Show</button></>}</td>
              <td className="mono small">{(u.values ?? []).slice(0, 6).map((v: number) => fmt(v, 2).replace(/\.?0+$/, "")).join(" · ")}
                {u.count > 1 && <div className="muted">appears {u.count} times</div>}</td>
              <td>{u.key ? <select className="inp" value={map[u.key] ?? ""} aria-label={`Meaning of ${u.label}`} onChange={(e) => setMap({ ...map, [u.key]: e.target.value })}>
                <option value="">Pick a quantity…</option>{Object.entries(fields).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select> : <span className="muted">–</span>}</td>
              <td>{u.key && <button className="btn" disabled={!map[u.key] || !!busy} onClick={() => learn(u)}>Remember</button>}</td>
            </tr>))}
          </tbody></table></div>
      </>}
    </div>
  </>;

  const useCases = () => { c.setProject({ ...c.project, case_book: book }); kept = null; c.open("cases"); };
  const prev = c.project.case_book?.bundles?.length ?? 0;
  const review = () => <>
    <div className="row imp-bar">
      <span><b>{book.source?.file}</b> <span className="muted">· {res.kind === "pdf" ? "PDF" : "Excel"} · {findings.length} values read · {book.bundles.length} bundle{book.bundles.length === 1 ? "" : "s"}
        {book.source?.client ? ` · client ${book.source.client}` : ""}</span></span>
      <span className="spacer" />
      {nBad > 0 && <a className="small" onClick={() => document.getElementById("imp-checks")?.scrollIntoView({ behavior: "smooth" })}>{nBad} check{nBad === 1 ? "" : "s"} to review</a>}
      {unused.length > 0 && <a className="small" onClick={() => document.getElementById("imp-unused")?.scrollIntoView({ behavior: "smooth" })}>{unused.length} row{unused.length === 1 ? "" : "s"} not recognised</a>}
    </div>
    {busy && <Spinner text={busy} />}
    {err && <div className="error">{err}</div>}
    {!book.bundles.length ? <div className="notice">No operating cases were found in this file. Check that it is the process datasheet, or enter the cases on
      Cases & bundles.</div> :
      <div className="imp-split">
        <div className="imp-left">{left}</div>
        <Source res={res} page={page} setPage={setPage} sel={sel} bundle={bIdx} onPick={pickFinding} extra={conBoxes} />
      </div>}
  </>;

  return (
    <ModulePage key={`review-${res.import_id}`} title="Datasheet import" initial="review"
      lead={<>Check every value against the source on the right, fix units and missing values, then use the cases. The file is read on this PC only.</>}
      extra={<>
        {prev > 0 && <span className="muted small">Replaces the {prev} bundle{prev === 1 ? "" : "s"} in this project</span>}
        <button className="btn primary" disabled={!book.bundles.length} onClick={useCases}>Use these cases</button></>}
      tabs={[
        { id: "review", label: "Review", badge: findings.length, body: review },
        { id: "open", label: "Open another file", body: () => openCard },
      ]} />
  );
}

/** The source: page picker and the page picture (PDF) or the sheet as a grid (Excel), with every value read marked. */
type ExtraBox = { page: number; box: number[]; title: string; pick: () => void };
function Source({ res, page, setPage, sel, bundle, onPick, extra = [] }: { res: Json; page: number; setPage: (n: number) => void; sel: Sel | null; bundle: number;
  onPick: (f: Json) => void; extra?: ExtraBox[] }) {
  const [zoom, setZoom] = useState(1);
  const view = useRef<HTMLDivElement>(null);
  const pages: Json[] = res.pages;
  const unusedOn = (res.unused as Json[]).filter((u) => u.page != null);
  const shown = pages.filter((p) => p.used || p.index === page || unusedOn.some((u) => u.page === p.index) || extra.some((x) => x.page === p.index));
  const pg = pages.find((p) => p.index === page) ?? pages[0];
  const here = (res.findings as Json[]).filter((f) => f.page === pg?.index && f.bundle === bundle);
  const strong = sel && sel.box && sel.page === pg?.index ? sel.box : null;
  useEffect(() => {
    const v = view.current, el = v?.querySelector(".on") as HTMLElement | null;
    if (!v || !el) return;
    const a = v.getBoundingClientRect(), r = el.getBoundingClientRect();
    v.scrollTo({ top: v.scrollTop + r.top - a.top - a.height / 2 + r.height / 2, left: v.scrollLeft + r.left - a.left - a.width / 2 + r.width / 2, behavior: "smooth" });
  }, [sel, page, zoom]);
  const count = (i: number) => (res.findings as Json[]).filter((f) => f.page === i).length + extra.filter((x) => x.page === i).length;
  return (
    <div className="card imp-src">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h3 style={{ margin: 0 }}>Source · {pg?.name}</h3>
        <div className="chips" style={{ margin: 0 }}>{[[1, "Fit width"], [1.5, "150 %"], [2, "200 %"]].map(([z, l]) =>
          <button key={z} className={`chip ${zoom === z ? "on" : ""}`} onClick={() => setZoom(z as number)}>{l}</button>)}</div>
      </div>
      <div className="imp-thumbs" role="tablist" aria-label="Pages">{shown.map((p) => (
        <button key={p.index} role="tab" aria-selected={p.index === pg?.index} className={`imp-thumb ${p.index === pg?.index ? "on" : ""}`} onClick={() => setPage(p.index)}>
          {res.kind === "pdf" && <img src={api.casebookPageUrl(res.import_id, p.index)} alt="" loading="lazy" />}
          <span>{p.name}</span><span className="muted">{count(p.index)} values</span></button>))}</div>
      <p className="small imp-caption">{sel?.text && !sel.text.startsWith("unused:") ? sel.text : sel?.text ? "Row not recognised (dashed box)." : "Click a value on the left, or a box here."}</p>
      <div className="imp-view" ref={view}>
        {pg && (res.kind === "pdf"
          ? <div className="imp-page" style={{ width: `${zoom * 100}%`, aspectRatio: `${pg.width} / ${pg.height}` }}>
              <img src={api.casebookPageUrl(res.import_id, pg.index)} alt={`${pg.name} of the datasheet`} />
              {here.map((f, i) => <Box key={i} box={f.box} pg={pg} title={`${f.label}: ${f.value} ${f.unit}`} onClick={() => onPick(f)} />)}
              {extra.filter((x) => x.page === pg.index).map((x, i) => <Box key={`c${i}`} box={x.box} pg={pg} cls="con" title={x.title} onClick={x.pick} />)}
              {unusedOn.filter((u) => u.page === pg.index).map((u, i) => <Box key={`u${i}`} box={u.box} pg={pg} cls="unused" title={`Not recognised: ${u.label}`} />)}
              {strong && <Box box={strong} pg={pg} cls="on" title="Selected" />}
            </div>
          : <Sheet sheet={(res.sheets as Json[])?.find((s) => s.index === pg.index)} findings={here} strong={strong} zoom={zoom} onPick={onPick}
              unused={unusedOn.filter((u) => u.page === pg.index)} />)}
      </div>
    </div>
  );
}

function Box({ box, pg, cls = "", title, onClick }: { box: number[]; pg: Json; cls?: string; title: string; onClick?: () => void }) {
  const pad = 1.5;
  const [x0, t, x1, b] = box;
  return <div className={`imp-box ${cls}`} title={title} onClick={onClick} style={{
    left: `${((x0 - pad) / pg.width) * 100}%`, top: `${((t - pad) / pg.height) * 100}%`,
    width: `${((x1 - x0 + 2 * pad) / pg.width) * 100}%`, height: `${((b - t + 2 * pad) / pg.height) * 100}%` }} />;
}

const colName = (i: number) => { let s = ""; i += 1; while (i > 0) { const m = (i - 1) % 26; s = String.fromCharCode(65 + m) + s; i = Math.floor((i - 1) / 26); } return s; };

/** An Excel sheet drawn as a grid: boxes are on 100 units per column and 10 per row. */
function Sheet({ sheet, findings, strong, zoom, onPick, unused }: { sheet: Json; findings: Json[]; strong: number[] | null; zoom: number;
  onPick: (f: Json) => void; unused: Json[] }) {
  const grid = useMemo(() => {
    const cells: Record<string, string> = {};
    let nc = 1, nr = 1;
    (sheet?.cells ?? []).forEach(([t, x, y]: [string, number, number]) => {
      const c = Math.floor(x / 100), r = Math.floor(y / 10);
      cells[`${r},${c}`] = cells[`${r},${c}`] ? `${cells[`${r},${c}`]} ${t}` : t;
      nc = Math.max(nc, c + 1); nr = Math.max(nr, r + 1);
    });
    return { cells, nc, nr };
  }, [sheet]);
  if (!sheet) return <p className="muted" style={{ padding: 12 }}>This sheet is not available.</p>;
  const span = (box: number[]) => { const out: string[] = []; const r = Math.floor(box[1] / 10);
    for (let c = Math.floor(box[0] / 100); c <= Math.floor((box[2] - 1) / 100); c++) out.push(`${r},${c}`); return out; };
  const hit: Record<string, Json> = {}, un = new Set<string>(), on = new Set<string>(strong ? span(strong) : []);
  findings.forEach((f) => span(f.box).forEach((k) => { hit[k] = f; }));
  unused.forEach((u) => span(u.box).forEach((k) => un.add(k)));
  return (
    <table className="sheet" style={{ fontSize: `${12 * zoom}px` }}>
      <thead><tr><th />{Array.from({ length: grid.nc }, (_, c) => <th key={c}>{colName(c)}</th>)}</tr></thead>
      <tbody>{Array.from({ length: grid.nr }, (_, r) => (
        <tr key={r}><th>{r + 1}</th>{Array.from({ length: grid.nc }, (_, c) => {
          const k = `${r},${c}`, f = hit[k];
          return <td key={c} className={`${f ? "hit" : ""} ${un.has(k) ? "unused" : ""} ${on.has(k) ? "on" : ""}`} title={grid.cells[k] ?? ""}
            onClick={f ? () => onPick(f) : undefined}>{grid.cells[k] ?? ""}</td>;
        })}</tr>))}
      </tbody>
    </table>
  );
}

// ------------------------------------------------------------------ cases & bundles
export function CaseBookPage(c: Nav) {
  const book: Json = c.project.case_book ?? EMPTY_BOOK;
  const [err, setErr] = useState("");
  const setBook = (b: Json) => { setErr(""); sub(c, "case_book", b); };
  const [bi, setBi] = useState(Math.max(0, Math.min(book.active_bundle ?? 0, (book.bundles?.length ?? 1) - 1)));
  const [si, setSi] = useState(book.active_section ?? 0);
  const [notes, setNotes] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const cm = useComponents();
  const bundles: Json[] = book.bundles ?? [];
  const bIdx = Math.min(bi, bundles.length - 1);
  const b = bundles[bIdx];
  const addBundle = () => {
    setBook({ ...book, bundles: [...bundles, { name: `Bundle ${bundles.length + 1}`, section_names: ["Stage 1"],
      cases: [{ name: "Case 1", group: "", use: true, sections: [emptySection()] }] }] });
    setBi(bundles.length);
  };

  // which bundle / section the analysis is using now: the project's cases carry the book's case names
  const ab = book.active_bundle ?? 0, as = book.active_section ?? 0;
  const activeB = bundles[ab];
  const names = new Set((activeB?.cases ?? []).map((x: Json) => `${x.name} ${x.group}`.trim().slice(0, 60)));
  const inUse = !!activeB && c.project.cases.length > 0 && c.project.cases.every((x: Json) => names.has(x.name));
  const lead = <>Every bundle (rotor), operating case and section of the project, as read from the datasheet or typed in, and the machine of each bundle.
    The detailed analysis uses the whole bundle (every impeller on one shaft) and the curves of one section: pick them in the top bar. {inUse
      ? <b>In the analysis now: {activeB.name} · {activeB.section_names[as] ?? `section ${as + 1}`}.</b>
      : bundles.length ? <b>Not handed to the analysis yet: it uses the cases on Gas & operating cases.</b> : null}</>;

  if (!b) {
    return <ModulePage title="Cases & bundles" lead={lead} tabs={[{ id: "book", label: "Case book", body: () => (
      <div className="card imp-empty">
        <h3>Import a datasheet or add a bundle</h3>
        <p className="muted">The case book holds every bundle, case and section with its own gas. It is empty: read the client datasheet, or start a bundle and
          type the cases in.</p>
        <div className="row"><button className="btn primary" onClick={() => c.open("import")}>Import a datasheet</button>
          <button className="btn" onClick={addBundle}>Add bundle</button></div>
      </div>) }]} />;
  }

  const secN = b.section_names.length;
  const siA = Math.min(si, secN - 1);
  const setBundle = (nb: Json) => setBook({ ...book, bundles: bundles.map((x, i) => (i === bIdx ? nb : x)) });
  const setCase = (ci: number, patch: Json) => setBundle({ ...b, cases: b.cases.map((x: Json, j: number) => (j === ci ? { ...x, ...patch } : x)) });
  const setSec = (ci: number, s: number, patch: (q: Json) => Json) => setBook(withSection(book, bIdx, ci, s, patch));
  const apply = async () => {
    setBusy(true); setErr(""); setNotes(null);
    try {
      const r = await api.casebookApply({ ...c.project, case_book: book }, bIdx, siA);
      c.setProject({ ...c.project, gas: r.project.gas, cases: r.project.cases, case_book: r.project.case_book });
      setNotes(r.notes ?? []);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  const status = <>
    {err && <div className="error">{err}</div>}
    {notes && <div className="notice">
      <b>{b.name} · {b.section_names[siA]} is now in the analysis</b> ({c.project.cases.length} case{c.project.cases.length === 1 ? "" : "s"} on Gas & operating
      cases): the rotor and the mechanical pages use every impeller of {b.name}, the curves are those of {b.section_names[siA]}. Press Run all to update the results.
      {notes.length > 0 && <ul>{notes.map((n) => <li key={n}>{n}</li>)}</ul>}
      <button className="chip" onClick={() => c.open("gas")}>Open Gas & operating cases</button>{" "}<button className="chip" onClick={() => setNotes(null)}>Close</button>
    </div>}
  </>;

  const bundleBar = (
    <div className="row">
      <span className="muted">Bundle</span>
      <div className="chips" style={{ margin: 0 }}>{bundles.map((x, i) =>
        <button key={i} className={`chip ${i === bIdx ? "on" : ""}`} onClick={() => setBi(i)}>{x.name}{i === ab && inUse ? " ●" : ""}</button>)}</div>
      <button className="btn" onClick={addBundle}>Add bundle</button>
      <span className="spacer" />
      <label className="muted small imp-inline">Bundle name
        <input className="inp" value={b.name} style={{ width: 150 }} onChange={(e) => setBundle({ ...b, name: e.target.value })} /></label>
      <button className="btn" disabled={bundles.length < 1} title={`Remove ${b.name}`}
        onClick={() => { if (confirm(`Remove ${b.name} and its cases?`)) { setBook({ ...book, bundles: bundles.filter((_, i) => i !== bIdx),
          active_bundle: Math.max(0, ab > bIdx ? ab - 1 : ab === bIdx ? 0 : ab) }); setBi(0); } }}>Remove bundle</button>
      <label className="muted small imp-inline">Site barometer
        <Num value={book.barometer_bara} nullable={false} width={80} label="Site barometer bara" onChange={(v) => setBook({ ...book, barometer_bara: v })} /> bara</label>
    </div>
  );
  const sectionsBar = (
    <div className="row">
      <span className="muted">Sections</span>
      {b.section_names.map((n: string, k: number) => (
        <span key={k} className="imp-secname">
          <input className="inp" value={n} style={{ width: 110 }} aria-label={`Section ${k + 1} name`}
            onChange={(e) => setBundle({ ...b, section_names: b.section_names.map((x: string, j: number) => (j === k ? e.target.value : x)) })} />
          <button className="btn tiny" disabled={secN < 2} title={`Remove section ${n}`} aria-label={`Remove section ${n}`} onClick={() => {
            if (!confirm(`Remove section ${n} from every case of ${b.name}?`)) return;
            setBundle({ ...b, section_names: b.section_names.filter((_: string, j: number) => j !== k), machine: (b.machine ?? []).filter((_: Json, j: number) => j !== k),
              cases: b.cases.map((x: Json) => ({ ...x, sections: x.sections.filter((_: Json, j: number) => j !== k) })) });
          }}>×</button></span>))}
      <button className="btn" onClick={() => setBundle({ ...b, section_names: [...b.section_names, `Stage ${secN + 1}`],
        cases: b.cases.map((x: Json) => ({ ...x, sections: [...x.sections, ...Array.from({ length: Math.max(0, secN + 1 - x.sections.length) }, emptySection)] })) })}>
        Add section</button>
    </div>
  );

  const sel = (val: string, opts: string[], label: string, on: (v: string) => void) =>
    <select className="inp tiny" value={val} aria-label={label} onChange={(e) => on(e.target.value)}>{opts.map((u) => <option key={u} value={u}>{u3(u)}</option>)}</select>;
  const conditions = () => <>
    {status}{bundleBar}{sectionsBar}
    <MachineEditor b={b} setBundle={setBundle} fixed={machineState(c.project, bIdx)}
      used={c.results?.bundle?.index === bIdx && c.results?.bundle?.name === b.name ? c.results.sizing : undefined} />
    <div className="card" style={{ marginTop: 14 }}>
      <h3>Operating conditions · {b.name}</h3>
      <div className="scroll"><table className="t bk cb">
        <thead><tr><th>Use</th><th>Case</th><th>Group</th><th>Section</th><th>Suction pressure</th><th>Suction temperature</th><th>Discharge pressure</th>
          <th>Flow<span className="u">standard or volume</span></th><th>Mass flow<span className="u">kg/h (used when given)</span></th><th /></tr></thead>
        <tbody>{b.cases.map((cs: Json, ci: number) => b.section_names.map((sn: string, k: number) => {
          const s = cs.sections[k] ?? emptySection();
          const m = missingOf(s);
          const lab = `${caseName(cs)} ${sn}`;
          return (
            <tr key={`${ci}-${k}`} className={`${k === 0 ? "first" : ""} ${cs.use ? "" : "off"}`}>
              {k === 0 && <>
                <td rowSpan={secN}><input type="checkbox" checked={cs.use} aria-label={`Use ${cs.name}`} onChange={(e) => setCase(ci, { use: e.target.checked })} /></td>
                <td rowSpan={secN}><input className="inp" value={cs.name} style={{ width: 170 }} aria-label="Case name" onChange={(e) => setCase(ci, { name: e.target.value })} /></td>
                <td rowSpan={secN}><input className="inp" value={cs.group} style={{ width: 80 }} placeholder="e.g. MW+3" aria-label={`${cs.name} group`}
                  onChange={(e) => setCase(ci, { group: e.target.value })} /></td></>}
              <td className={k === siA ? "secon" : ""}>{sn}{m.length > 0 && cs.use && <div className="status fail small">missing {m.join(", ")}</div>}</td>
              <td><span className="pair"><Num value={s.suction_pressure} label={`${lab} suction pressure`} width={64} className={s.suction_pressure == null ? "missing" : ""}
                onChange={(v) => setSec(ci, k, (q) => ({ ...q, suction_pressure: v }))} />
                {sel(s.suction_pressure_unit, P_UNITS, `${lab} suction pressure unit`, (u) => setSec(ci, k, (q) => ({ ...q, suction_pressure_unit: u })))}</span></td>
              <td><span className="pair"><Num value={s.suction_temperature} label={`${lab} suction temperature`} width={56} className={s.suction_temperature == null ? "missing" : ""}
                onChange={(v) => setSec(ci, k, (q) => ({ ...q, suction_temperature: v }))} />
                {sel(s.temperature_unit, T_UNITS, `${lab} temperature unit`, (u) => setSec(ci, k, (q) => ({ ...q, temperature_unit: u })))}</span></td>
              <td><span className="pair"><Num value={s.discharge_pressure} label={`${lab} discharge pressure`} width={64} className={s.discharge_pressure == null ? "missing" : ""}
                onChange={(v) => setSec(ci, k, (q) => ({ ...q, discharge_pressure: v }))} />
                {sel(s.discharge_pressure_unit, P_UNITS, `${lab} discharge pressure unit`, (u) => setSec(ci, k, (q) => ({ ...q, discharge_pressure_unit: u })))}</span></td>
              <td><span className="pair"><Num value={s.flow_value} label={`${lab} flow`} width={64} className={s.flow_value == null && s.mass_flow_kg_h == null ? "missing" : ""}
                onChange={(v) => setSec(ci, k, (q) => ({ ...q, flow_value: v }))} />
                {sel(s.flow_unit, F_UNITS, `${lab} flow unit`, (u) => setSec(ci, k, (q) => ({ ...q, flow_unit: u })))}
                {sel(s.flow_basis, ["wet", "dry"], `${lab} flow basis`, (u) => setSec(ci, k, (q) => ({ ...q, flow_basis: u })))}</span></td>
              <td><Num value={s.mass_flow_kg_h} label={`${lab} mass flow kg/h`} width={76} onChange={(v) => setSec(ci, k, (q) => ({ ...q, mass_flow_kg_h: v }))} /></td>
              {k === 0 && <td rowSpan={secN} className="acts">
                <button className="btn tiny" title={`Duplicate ${cs.name}`} aria-label={`Duplicate ${cs.name}`} onClick={() => setBundle({ ...b, cases: [...b.cases.slice(0, ci + 1),
                  { ...structuredClone(cs), name: `${cs.name} (copy)` }, ...b.cases.slice(ci + 1)] })}>Copy</button>
                <button className="btn tiny" title={`Remove ${cs.name}`} aria-label={`Remove ${cs.name}`} disabled={b.cases.length < 2}
                  onClick={() => setBundle({ ...b, cases: b.cases.filter((_: Json, j: number) => j !== ci) })}>×</button></td>}
            </tr>
          );
        }))}</tbody></table></div>
      <button className="btn" style={{ marginTop: 10 }} onClick={() => setBundle({ ...b, cases: [...b.cases,
        { name: `Case ${b.cases.length + 1}`, group: "", use: true, sections: b.section_names.map(() => emptySection()) }] })}>Add case</button>
      <p className="muted small">Gauge pressures (barg, kPa(g), psig) are made absolute with the site barometer. A dry standard flow is made wet with the water in
        the section's gas. When a mass flow is given it is used instead of the standard flow. Unticked cases are left out of the analysis.</p>
    </div>
    <VendorTable b={b} />
  </>;

  return (
    <ModulePage title="Cases & bundles" lead={lead}
      extra={<>
        <label className="small muted imp-inline">Section for the analysis
          <select className="inp" value={siA} aria-label="Section for the analysis" onChange={(e) => setSi(Number(e.target.value))}>
            {b.section_names.map((n: string, k: number) => <option key={k} value={k}>{b.name} · {n}</option>)}</select></label>
        <button className="btn primary" disabled={busy} onClick={apply}>{busy ? "Applying…" : "Use for the analysis"}</button></>}
      tabs={[
        { id: "cond", label: "Conditions", badge: b.cases.length, body: conditions },
        { id: "gas", label: "Gas per section", badge: (book.pseudo?.length ?? 0) ? `${book.pseudo.length} pseudo` : "", body: () => <>{status}{bundleBar}
          <GasBook book={book} setBook={setBook} bi={bIdx} cm={cm} /></> },
        { id: "checks", label: "Checks", badge: liveChecks(book, cm.mw, bIdx).filter((k) => k.status !== "pass").length || "", body: () => <>{status}{bundleBar}
          <div className="card"><h3>Checks · {b.name}</h3><CheckList items={liveChecks(book, cm.mw, bIdx)} empty="No checks for this bundle." /></div></> },
      ]} />
  );
}

function VendorTable({ b }: { b: Json }) {
  const cols = colsOf(b);
  const keys = vsort([...new Set(cols.flatMap((x) => Object.keys(secOf(b, x).vendor ?? {})))]);
  return (
    <details className="card" style={{ marginTop: 14 }}>
      <summary>Vendor data <span className="muted">— {keys.length ? `${keys.length} quantities, read-only` : "none in this bundle"}</span></summary>
      {keys.length ? <div className="scroll" style={{ marginTop: 10 }}><table className="t bk">
        <thead>
          <tr><th rowSpan={2} className="q0">Quantity</th>{b.cases.map((cs: Json, ci: number) => <th key={ci} colSpan={b.section_names.length} className="case">{caseName(cs)}</th>)}</tr>
          <tr>{cols.map((x) => <th key={`${x.ci}-${x.si}`} className={`n ${x.si === 0 ? "case" : ""}`}>{b.section_names[x.si]}</th>)}</tr>
        </thead>
        <tbody>{keys.map((k) => { const [l, u] = vendorLabel(k); return (
          <tr key={k}><th scope="row" className="q">{l}{u && <span className="u">{u}</span>}</th>
            {cols.map((x) => { const v = secOf(b, x).vendor?.[k]; return <td key={`${x.ci}-${x.si}`} className={`n ${x.si === 0 ? "case" : ""}`}>
              {v == null ? "–" : fmt(v, Math.abs(v) < 10 ? 3 : Math.abs(v) < 1000 ? 1 : 0)}</td>; })}</tr>); })}</tbody>
      </table></div> : <p className="muted">The datasheet gave no vendor values for this bundle.</p>}
      <p className="muted small">Values the vendor stated on the datasheet, kept for comparison with the analysis. They are not used as inputs.</p>
    </details>
  );
}

function GasBook({ book, setBook, bi, cm }: { book: Json; setBook: (b: Json) => void; bi: number; cm: ReturnType<typeof useComponents> }) {
  const b = book.bundles[bi];
  const cols = colsOf(b);
  const [extra, setExtra] = useState<string[]>([]);
  const [add, setAdd] = useState("");
  const [src, setSrc] = useState(0);
  const [dst, setDst] = useState(cols.length > 1 ? 1 : 0);
  const [msg, setMsg] = useState("");
  const pseudo: Json[] = book.pseudo ?? [];
  const keys = cm.sort([...new Set([...cols.flatMap((x) => Object.keys(secOf(b, x).components ?? {})), ...extra])]);
  const avail = [...cm.comps.map((x) => x.key), ...pseudo.map((p) => `PS:${p.name}`)].filter((k) => !keys.includes(k));
  const colLabel = (x: Col) => `${caseName(b.cases[x.ci])} · ${b.section_names[x.si]}`;
  const setComp = (x: Col, k: string, v: number | null) => setBook(withSection(book, bi, x.ci, x.si, (q) => {
    const g = { ...q.components }; if (v == null) delete g[k]; else g[k] = v; return { ...q, components: g }; }));
  const normalise = (x: Col) => setBook(withSection(book, bi, x.ci, x.si, (q) => { const t = total(q.components);
    return t > 0 ? { ...q, components: Object.fromEntries(Object.entries(q.components).map(([k, v]) => [k, Math.round((Number(v) * 1e6) / t) / 1e4])) } : q; }));
  const copy = () => {
    const from = cols[src], to = cols[dst];
    if (!from || !to || src === dst) return;
    setBook(withSection(book, bi, to.ci, to.si, (q) => ({ ...q, components: { ...secOf(b, from).components } })));
    setMsg(`Copied the gas of ${colLabel(from)} to ${colLabel(to)}.`);
  };
  const setPseudo = (i: number, patch: Json) => {
    const old = pseudo[i], np = pseudo.map((p, j) => (j === i ? { ...p, ...patch } : p));
    let nb = { ...book, pseudo: np };
    if (patch.name !== undefined && patch.name !== old.name) {   // keep the composition keys in step with the name
      const ok = `PS:${old.name}`, nk = `PS:${patch.name}`;
      nb = { ...nb, bundles: nb.bundles.map((bb: Json) => ({ ...bb, cases: bb.cases.map((cc: Json) => ({ ...cc, sections: cc.sections.map((s: Json) =>
        ok in (s.components ?? {}) ? { ...s, components: Object.fromEntries(Object.entries(s.components).map(([k, v]) => [k === ok ? nk : k, v])) } : s) })) })) };
    }
    setBook(nb);
  };
  return <>
    <div className="card">
      <h3>Gas composition per case and section · mol %</h3>
      <div className="row">
        <span className="muted">Copy gas from</span>
        <select className="inp" value={src} aria-label="Copy gas from" onChange={(e) => setSrc(Number(e.target.value))}>{cols.map((x, i) => <option key={i} value={i}>{colLabel(x)}</option>)}</select>
        <span className="muted">to</span>
        <select className="inp" value={dst} aria-label="Copy gas to" onChange={(e) => setDst(Number(e.target.value))}>{cols.map((x, i) => <option key={i} value={i}>{colLabel(x)}</option>)}</select>
        <button className="btn" disabled={src === dst} onClick={copy}>Copy</button>
        {msg && <span className="muted small">{msg}</span>}
      </div>
      <div className="scroll"><table className="t bk">
        <thead>
          <tr><th rowSpan={2} className="q0">Component</th>{b.cases.map((cs: Json, ci: number) => <th key={ci} colSpan={b.section_names.length} className="case">{caseName(cs)}</th>)}</tr>
          <tr>{cols.map((x) => <th key={`${x.ci}-${x.si}`} className={`n ${x.si === 0 ? "case" : ""}`}>{b.section_names[x.si]}</th>)}</tr>
        </thead>
        <tbody>
          {keys.map((k) => <tr key={k}><th scope="row" className="q">{cm.label(k)}</th>{cols.map((x) => <td key={`${x.ci}-${x.si}`} className={`n ${x.si === 0 ? "case" : ""}`}>
            <Num value={secOf(b, x).components?.[k] ?? null} width={70} label={`${colLabel(x)} ${k} mol %`} onChange={(v) => setComp(x, k, v)} /></td>)}</tr>)}
          <tr className="tot"><th scope="row" className="q">Total mol %</th>{cols.map((x) => { const t = total(secOf(b, x).components); return (
            <td key={`${x.ci}-${x.si}`} className={`n ${x.si === 0 ? "case" : ""} ${t > 0 && Math.abs(t - 100) > 0.6 ? "warn" : ""}`}>{t > 0 ? fmt(t, 2) : "–"}
              {t > 0 && Math.abs(t - 100) > 1e-6 && <div><button className="btn tiny" onClick={() => normalise(x)} title={`Normalise ${colLabel(x)} to 100 %`}>Normalise</button></div>}</td>); })}</tr>
          <tr><th scope="row" className="q">Molecular weight<span className="u">kg/kmol, from the composition</span></th>{cols.map((x) => { const s = secOf(b, x);
            const m = mwOf(s.components ?? {}, cm.mw, pseudo); return <td key={`${x.ci}-${x.si}`} className={`n ${x.si === 0 ? "case" : ""}`}>{m ? fmt(m, 2) : "–"}
              {s.mw ? <div className="muted small">datasheet {fmt(s.mw, 2)}</div> : null}</td>; })}</tr>
        </tbody></table></div>
      <div className="row" style={{ marginTop: 10 }}>
        <select className="inp" value={add} aria-label="Component to add" onChange={(e) => setAdd(e.target.value)}>
          <option value="">Add component…</option>{avail.map((k) => <option key={k} value={k}>{cm.label(k)}</option>)}</select>
        <button className="btn" disabled={!add} onClick={() => { setExtra([...extra, add]); setAdd(""); }}>Add</button>
      </div>
      <p className="muted small">Each section has its own gas (water knocked out between stages changes it). A blank cell is 0. The analysis normalises to 100 %.</p>
    </div>
    <div className="card" style={{ marginTop: 14 }}>
      <h3>Pseudo-components · shared by every bundle</h3>
      {pseudo.length ? <div className="scroll"><table className="t">
        <thead><tr><th>Name</th><th className="n">Molecular weight<span className="u">kg/kmol</span></th><th className="n">Liquid density<span className="u">kg/m³ at standard conditions</span></th>
          <th className="n">Normal boiling point<span className="u">°C, blank = estimated</span></th><th /></tr></thead>
        <tbody>{pseudo.map((p, i) => <tr key={i}>
          <td><input className="inp" value={p.name} style={{ width: 110 }} aria-label={`Pseudo-component ${i + 1} name`} onChange={(e) => setPseudo(i, { name: e.target.value })} /></td>
          <td className="n"><Num value={p.mw} nullable={false} width={80} label={`${p.name} molecular weight`} onChange={(v) => v && v > 0 && setPseudo(i, { mw: v })} /></td>
          <td className="n"><Num value={p.liquid_density_kg_m3} width={80} label={`${p.name} liquid density`} onChange={(v) => setPseudo(i, { liquid_density_kg_m3: v })} /></td>
          <td className="n"><Num value={p.tb_c} width={96} placeholder="estimated" label={`${p.name} boiling point`} onChange={(v) => setPseudo(i, { tb_c: v })} /></td>
          <td><button className="btn tiny" title={`Remove ${p.name}`} onClick={() => setBook({ ...book, pseudo: pseudo.filter((_, j) => j !== i) })}>Remove</button></td>
        </tr>)}</tbody></table></div> : <p className="muted">No pseudo-components. Add one for a petroleum fraction such as C7+ given by its molecular weight and density.</p>}
      <button className="btn" style={{ marginTop: 10 }} onClick={() => {
        let n = pseudo.length + 1; while (pseudo.some((p) => p.name === `C${n + 6}+`)) n++;
        setBook({ ...book, pseudo: [...pseudo, { name: `C${n + 6}+`, mw: 100, liquid_density_kg_m3: 720, tb_c: null }] }); }}>Add pseudo-component</button>
      <p className="muted small">Pseudo-components appear in the composition under their name. Critical constants are estimated from molecular weight and density
        (Riazi-Daubert, Kesler-Lee); the analysis then uses the Peng-Robinson model.</p>
    </div>
  </>;
}

// ------------------------------------------------------------------ machine of a bundle (0.6.2)
/** A list of numbers typed as "15 / 15 / 17" (also commas or spaces); stored when the box is left or Enter is pressed. */
function ListInput({ value, onChange, label, integer, width = 220 }: { value: number[]; onChange: (v: number[]) => void; label: string; integer?: boolean; width?: number }) {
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
const TextIn = ({ value, onChange, label, width = 160 }: { value: string; onChange: (v: string) => void; label: string; width?: number }) =>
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
  const names: string[] = [...new Set<string>((b.cases ?? []).filter((x: Json) => x.use).map((x: Json) => x.name))];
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
