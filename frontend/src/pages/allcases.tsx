// 0.6.1: every case of the case book run on its section's machine ("All cases") and the performance datasheet.
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, downloadCasebookReport, fmt, type Json } from "../api";
import { Plot, SERIES } from "../components/Plot";
import { Kpis, ModulePage, Spinner, Table, type Ctx, type Kpi } from "./common";

type Nav = Ctx & { open: (id: string) => void };
const STATUS_WORD: Record<string, string> = { pass: "Pass", fail: "Fail", attention: "Attention", review: "Review" };
const ORDER: Record<string, number> = { fail: 0, attention: 1, review: 2, pass: 3 };
const bySeverity = <T extends { status: string }>(xs: T[]) => [...xs].sort((a, b) => (ORDER[a.status] ?? 9) - (ORDER[b.status] ?? 9));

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
function useRunAll(c: Ctx) {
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
export const runAllBusy = () => store.busy;

/** A tab to open on the next visit of All cases (from the Performance stage: "Curves of all cases"). */
export const nextTab = { allcases: "" };

/** The picked section and case survive a visit to another page and are shared by both pages. */
const picked = { sec: 0, kase: "" as string };

const secLabel = (s: Json) => `${s.bundle} · ${s.section}`;
const caseLabel = (r: Json) => `${r.case}${r.is_design ? " (design)" : ""}`;

function SectionPick({ sections, value, onChange }: { sections: Json[]; value: number; onChange: (i: number) => void }) {
  return (
    <div className="row">
      <span className="muted">Bundle and section</span>
      <div className="chips" style={{ margin: 0 }}>{sections.map((s, i) =>
        <button key={i} className={`chip ${i === value ? "on" : ""}`} onClick={() => onChange(i)}>{secLabel(s)}
          <span className="muted"> · {s.cases.length} case{s.cases.length === 1 ? "" : "s"}</span></button>)}</div>
    </div>
  );
}

function Empty({ c, title, lead }: { c: Nav; title: string; lead: ReactNode }) {
  return <ModulePage title={title} lead={lead}
    tabs={[{ id: "empty", label: "Case book", body: () => (
      <div className="card imp-empty">
        <h3>No cases to run yet</h3>
        <p className="muted">The case book of this project is empty. Import the client datasheet (or type the cases in on Cases & bundles), then come back
          here: every case of every section is run in one go, each with its own gas, on the machine sized for the section's design case.</p>
        <div className="row"><button className="btn primary" onClick={() => c.open("import")}>Import a datasheet</button>
          <button className="btn" onClick={() => c.open("cases")}>Open Cases & bundles</button></div>
      </div>) }]} />;
}

/** Word / PDF / Excel downloads of the all-cases report. */
function ReportButtons({ project }: { project: Json }) {
  const [busy, setBusy] = useState("");
  const dl = async (k: "docx" | "pdf" | "xlsx") => { setBusy(k); try { await downloadCasebookReport(k, project); } finally { setBusy(""); } };
  return <div className="row ac-report">
    {([["docx", "Word report"], ["pdf", "PDF report"], ["xlsx", "Excel workbook"]] as const).map(([k, l]) =>
      <button key={k} className="btn" disabled={!!busy} onClick={() => dl(k)}>{busy === k ? <><span className="spin" />Preparing…</> : `↓ ${l}`}</button>)}
  </div>;
}

function RunChecks({ items }: { items: Json[] }) {
  if (!items.length) return <p className="muted">No checks: every case ran and agrees with the vendor values within the limits.</p>;
  return (
    <div className="scroll"><table className="t">
      <thead><tr><th>Bundle and section</th><th>Case</th><th>Check</th><th>Result</th></tr></thead>
      <tbody>{bySeverity(items).map((i, k) => (
        <tr key={k} className={i.status}><td>{i.where}</td><td>{i.case}</td><td>{i.text}</td>
          <td><span className={`status ${i.status}`}>{STATUS_WORD[i.status] ?? i.status}</span></td></tr>))}
      </tbody></table></div>
  );
}

// ------------------------------------------------------------------ All cases
export function AllCasesPage(c: Nav) {
  const ra = useRunAll(c);
  const [sec, setSecState] = useState(picked.sec);
  const [view, setView] = useState("");          // "" = combined map of the design case, else a case name
  const [onlyDiff, setOnlyDiff] = useState(false);
  const [initial] = useState(() => { const t = nextTab.allcases; nextTab.allcases = ""; return t || undefined; });
  const setSec = (i: number) => { picked.sec = i; picked.kase = ""; setSecState(i); setView(""); };
  const lead = <>Every bundle × section × case run with its own gas on the bundle's machine (all sections on one shaft). Each case runs at one bundle
    speed: the section that needs the highest speed sets it, the other sections throttle their excess pressure or recycle.</>;
  if (!ra.has) return <Empty c={c} title="All cases" lead={lead} />;
  const res = ra.res;
  const runBtn = <button className="btn primary" disabled={ra.busy} onClick={ra.run}>{ra.busy ? "Running…" : res ? "Run all cases again" : "Run all cases"}</button>;
  if (!res) {
    return <ModulePage title="All cases" lead={lead} extra={runBtn} initial={initial} tabs={[{ id: "results", label: "Results", body: () => <>
      {ra.busy ? <Spinner text="Running every case of every section… (usually 5 to 15 s)" /> : <p className="muted">Press Run all cases to size each section
        on its design case and run every case on it.</p>}
      {ra.err && <div className="error">{ra.err}</div>}</> }]} />;
  }
  const sections: Json[] = res.sections;
  const si = Math.min(sec, sections.length - 1);
  const s = sections[si];
  const sm = res.summary;
  const m = s?.machine;
  const checks: Json[] = res.checks ?? [];
  const nBad = checks.filter((k) => k.status === "fail" || k.status === "attention").length;

  const machineLine = m ? <p className="ac-machine"><b>{secLabel(s)}:</b> {m.stages} of the bundle's {m.impellers_total ?? m.stages} impellers ·
    head coefficient ψ {fmt(m.psi, 2)} {m.fits === false ? <span className="status attention">outside 0.30–0.70</span> : m.fits ? <span className="status pass">fits</span> : null}</p> : null;
  const bu: Json = (res.bundles ?? []).find((x: Json) => x.bundle_index === s?.bundle_index);
  const bm = bu?.machine;
  const bundleCard = bu ? <div className="card ac-bundle">
    <h3>Bundle · {bu.bundle}</h3>
    {bm ? <p className="ac-machine"><b>{bm.configuration}</b> · impeller diameter {fmt(bm.impeller_diameter_m * 1e3, 0)} mm · tip speed {fmt(bm.tip_speed_m_s, 0)} m/s ·
      rated speed {fmt(bm.speed_rpm, 0)} rpm ({bm.bundle?.speed_from}) · {bm.bundle?.mode === "vendor" ? "vendor machine, rated" : "CentriForge design"} on {bm.bundle?.design_case}</p>
      : <p className="muted">{(bu.notes ?? []).join(" ") || "The machine of this bundle could not be built."}</p>}
    {bu.cases?.length ? <Table rows={bu.cases} rowClass={(r) => (r.feasible ? "" : "fail")}
      cols={[["Case", (r) => r.case], ["Bundle speed rpm", (r) => r.speed_rpm, 0], ["Speed %", (r) => r.speed_pct, 1], ["Set by", (r) => r.governing_section ?? "–"],
        ["Total power kW", (r) => r.power_kw, 0],
        ["Status", (r) => <span className={`status ${r.feasible ? "pass" : "fail"}`}>{r.feasible ? "Feasible" : "Not feasible"}</span>]]} /> : null}
    <p className="muted small">One speed per case for the whole bundle: “Set by” is the section that needs the highest speed. Total power is the sum of the sections' shaft power.</p>
  </div> : null;
  const skipped = s?.skipped?.length ? <div className="notice">Not run in {secLabel(s)}: {s.skipped.map((k: Json) => `${k.case} (missing ${k.missing.join(", ")})`).join(" · ")}.
    Fill the missing values on Cases & bundles.</div> : null;
  const busyLine = ra.busy ? <Spinner text="Running every case again…" /> : null;

  const results = () => <>
    {busyLine}{ra.err && <div className="error">{ra.err}</div>}
    <Kpis items={[
      ["Cases feasible", `${sm.feasible} / ${sm.cases}`, sm.skipped ? `${sm.skipped} not run (missing values)` : `${sm.sections} sections`, sm.feasible === sm.cases && !sm.skipped ? "pass" : "fail"],
      ["Vendor values within limits", `${sm.within} / ${sm.compared}`, sm.compared ? "CentriForge vs vendor, per value" : "no vendor values given",
        sm.compared ? (sm.within === sm.compared ? "pass" : "attention") : ""],
      ["Highest shaft power kW", fmt(sm.max_power_kw, 0)],
      ["Highest speed rpm", fmt(sm.max_speed_rpm, 0)],
    ] as Kpi[]} />
    <SectionPick sections={sections} value={si} onChange={setSec} />
    {bundleCard}
    {skipped}
    <div className="card" style={{ marginTop: 14 }}>
      <h3>Cases · {secLabel(s)}</h3>
      {machineLine}
      {s.cases.length ? <Table rows={s.cases} rowClass={(r) => (r.feasible ? (r.is_design ? "sel" : "") : "fail")}
        cols={[["Case", (r) => caseLabel(r)], ["MW kg/kmol", (r) => r.mw, 2], ["Ps bara", (r) => r.suction_bara, 2], ["Ts °C", (r) => r.suction_c, 1],
          ["Pd bara", (r) => r.discharge_bara ?? r.discharge_req_bara, 2], ["Mass flow kg/h", (r) => r.mass_flow_kg_h, 0], ["Speed %", (r) => r.speed_pct, 1],
          ["Set by this section", (r) => (r.governs ? "Yes" : r.own_speed_pct != null ? `No (alone ${fmt(r.own_speed_pct, 1)} %)` : "–")],
          ["Excess pressure bar", (r) => r.excess_bar ?? null, 2],
          ["Head kJ/kg", (r) => r.head_kj_kg, 1], ["ηp %", (r) => r.eta_p_pct, 1], ["Shaft power kW", (r) => r.power_kw, 0], ["Td °C", (r) => r.discharge_c, 1],
          ["Turndown %", (r) => r.turndown_pct, 1], ["Recycle kg/h", (r) => r.recycle_kg_h, 0],
          ["Status", (r) => <span className={`status ${r.feasible ? "pass" : "fail"}`}>{r.feasible ? "Feasible" : "Not feasible"}</span>]]} />
        : <p className="muted">No case of this section could be run.</p>}
      {s.cases.some((r: Json) => r.notes?.length) && <ul className="ac-notes">{s.cases.filter((r: Json) => r.notes?.length).map((r: Json) =>
        <li key={r.case}><b>{r.case}:</b> {r.notes.join("; ")}</li>)}</ul>}
      <p className="muted small">Pd is the discharge pressure reached (the required one when the case was not solved). “Set by this section” says whether this
        section sets the bundle speed (otherwise the speed it would need alone). Excess pressure is what a section run at the higher bundle speed throttles off.
        Turndown is the flow margin to surge at the case's speed; recycle is the flow added by the anti-surge valve to stay on the control line. The design case
        is highlighted, cases not feasible are tinted red.</p>
    </div>
    {(res.notes ?? []).length > 0 && <ul className="muted small ac-notes">{res.notes.map((n: string) => <li key={n}>{n}</li>)}</ul>}
  </>;

  const curves = () => {
    const design = s.cases.find((r: Json) => r.is_design) ?? s.cases[0];
    const shown = view ? s.cases.find((r: Json) => r.case === view) ?? design : design;
    const mp = shown?.map;
    const pts: Json[] = view ? [shown] : s.cases;
    const ops = pts.filter((r) => r.q_am3_h != null);
    const lines = (y: (p: Json) => number) => mp ? [
      ...mp.lines.map((l: Json, i: number) => ({ x: l.points.map((p: Json) => p.q_am3_h), y: l.points.map(y), mode: "lines",
        name: `${fmt(l.speed_frac * 100, 0)} % (${fmt(l.speed_rpm, 0)} rpm)`, line: { color: SERIES[0], width: 1.1 + 0.4 * (i % 2) } })),
      { x: mp.surge_line.map((p: Json) => p.q_am3_h), y: mp.surge_line.map(y), name: "Surge limit", mode: "lines", line: { color: SERIES[3], width: 2, dash: "dash" } },
      { x: mp.stonewall_line.map((p: Json) => p.q_am3_h), y: mp.stonewall_line.map(y), name: "Stonewall", mode: "lines", line: { color: SERIES[5], width: 1.6, dash: "dot" } },
    ] : [];
    const opTrace = (y: (r: Json) => number | null) => ({ x: ops.map((r) => r.q_am3_h), y: ops.map(y), text: ops.map((r) => r.case), mode: "markers+text",
      textposition: "top right", name: view ? "Operating point" : "Operating cases", marker: { color: SERIES[1], size: 9 } });
    return <>
      {busyLine}
      <SectionPick sections={sections} value={si} onChange={setSec} />
      <div className="row">
        <label className="muted imp-inline">Map shown
          <select className="inp" value={view} aria-label="Map shown" onChange={(e) => setView(e.target.value)}>
            <option value="">All cases on the design case map ({design?.case})</option>
            {s.cases.map((r: Json) => <option key={r.case} value={r.case}>{r.case}: its own map</option>)}</select></label>
      </div>
      {!mp ? <p className="muted">No map for this case.</p> : <>
        <div className="card">
          <h3>Polytropic head vs inlet flow · {secLabel(s)}</h3>
          <Plot height={420} data={[...lines((p) => p.head_kj_kg), opTrace((r) => r.head_kj_kg)]}
            layout={{ legend_pos: "outside", xaxis: { title: "Inlet volume flow (Am³/h)" }, yaxis: { title: "Polytropic head (kJ/kg)" } }} />
        </div>
        <div className="card" style={{ marginTop: 14 }}>
          <h3>Polytropic efficiency vs inlet flow · {secLabel(s)}</h3>
          <Plot height={340} data={[...lines((p) => p.eta_p * 100), opTrace((r) => r.eta_p_pct)]}
            layout={{ legend_pos: "outside", xaxis: { title: "Inlet volume flow (Am³/h)" }, yaxis: { title: "Polytropic efficiency ηp (%)" } }} />
        </div>
        <p className="muted small">{view ? `The map of ${shown.case} with its own gas and suction conditions.`
          : "Speed lines of the design case. The other cases have their own gas and suction conditions, so their points sit only approximately on these lines: pick a case to see its own map."}
          {" "}Surge limit dashed, stonewall dotted.</p>
      </>}
    </>;
  };

  const vendor = () => {
    const rows = s.cases.flatMap((r: Json) => (r.compare ?? []).map((x: Json) => ({ ...x, case: r.case })));
    const shown = bySeverity(onlyDiff ? rows.filter((x: Json) => x.status !== "pass") : rows);
    const dp = (v: number | null, u: string) => (v == null ? "–" : fmt(v, u === "rpm" || u === "kg/h" || u === "kW" ? 0 : 1));
    return <>
      {busyLine}
      <SectionPick sections={sections} value={si} onChange={setSec} />
      <div className="card">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h3 style={{ margin: 0 }}>CentriForge vs vendor · {secLabel(s)}</h3>
          <label className="imp-inline"><input type="checkbox" checked={onlyDiff} onChange={(e) => setOnlyDiff(e.target.checked)} /> Only differences beyond the limit</label>
        </div>
        {rows.length ? <Table rows={shown} rowClass={(x) => (x.status === "pass" ? "" : x.status)}
          cols={[["Case", (x) => x.case], ["Item", (x) => x.item], ["CentriForge", (x) => `${dp(x.ours, x.unit)} ${x.unit}`], ["Vendor", (x) => `${dp(x.vendor, x.unit)} ${x.unit}`],
            ["Difference", (x) => (x.diff == null ? "–" : `${x.diff >= 0 ? "+" : ""}${fmt(x.diff, 1)} ${x.diff_unit === "%" ? "%" : "points"}`)],
            ["Limit", (x) => `±${fmt(x.limit, 0)} ${x.diff_unit === "%" ? "%" : "points"}`],
            ["Status", (x) => <span className={`status ${x.status}`}>{x.status === "pass" ? "Within limit" : STATUS_WORD[x.status] ?? x.status}</span>]]} />
          : <p className="muted">The datasheet gives no vendor values for this section.</p>}
        {rows.length > 0 && !shown.length && <p className="muted">Every vendor value is within its limit.</p>}
        <p className="muted small">Differences are CentriForge minus vendor: in per cent of the vendor value, or in points for efficiency and turndown. Vendor power is
          compared with our shaft power. Enter more vendor values on the Performance datasheet page.</p>
      </div>
    </>;
  };

  return (
    <ModulePage title="All cases" lead={lead} extra={runBtn} initial={initial}
      tabs={[
        { id: "results", label: "Results", badge: `${sm.feasible}/${sm.cases}`, body: results },
        { id: "curves", label: "Curves", body: curves },
        { id: "vendor", label: "Vendor comparison", badge: sm.compared ? sm.compared - sm.within || "" : "", body: vendor },
        { id: "checks", label: "Checks", badge: nBad || "", body: () => <>{busyLine}<div className="card"><h3>Checks · all sections</h3><RunChecks items={checks} /></div></> },
        { id: "report", label: "Report", body: () => (
          <div className="card ac-reportcard">
            <h3>Performance report of all cases</h3>
            <p>The machine of each section, a table of every case, the maps with the operating points, the vendor comparison, the checks and the
              performance datasheet of every case. The cases are run again from the current inputs so the report matches them.</p>
            <ReportButtons project={c.project} />
          </div>) },
      ]} />
  );
}

// ------------------------------------------------------------------ Performance datasheet
/** Labels of the standard lines (to list the hidden ones; the server leaves them out). */
const STD: Record<string, string> = {
  mw: "Molecular weight", suction_bara: "Suction pressure", suction_c: "Suction temperature", discharge_bara: "Discharge pressure", mass_flow_kg_h: "Mass flow",
  q_am3_h: "Inlet volume flow", speed_rpm: "Speed", speed_pct: "Speed, % of design", head_kj_kg: "Polytropic head", eta_p_pct: "Polytropic efficiency",
  power_kw: "Shaft power", discharge_c: "Discharge temperature", discharge_out_bara: "Discharge pressure reached", surge_flow_am3_h: "Surge flow at this speed",
  turndown_pct: "Turndown to surge", recycle_kg_h: "Recycle flow", stages: "Impellers", impeller_diameter_mm: "Impeller diameter",
  tip_speed_m_s: "Tip speed at design speed", design_speed_rpm: "Design speed",
};
const SI_UNITS = ["", "bara", "barg", "°C", "kg/h", "kg/s", "Am³/h", "kJ/kg", "kW", "rpm", "%", "mm", "m/s", "kg/kmol", "dB", "kN", "N·m"];
const EMPTY_DS = { units: "SI", vendors: [], custom: [], hidden: [], values: {}, notes: "" };

const parseNum = (t: string): number | null => {
  const x = String(t ?? "").replace(/,/g, "").trim();
  return /^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/.test(x) ? parseFloat(x) : null;
};
/** A value as text, rounded the way the datasheet shows it. */
const showNum = (x: number, unit: string) => {
  const a = Math.abs(x);
  if (x === 0 || ((unit === "" || unit === "rpm") && Number.isInteger(x))) return fmt(x, 0);
  return fmt(x, a >= 1000 ? 0 : a >= 100 ? 1 : a >= 1 ? 2 : 3);
};
const slug = (s: string) => s.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 40) || "line";

/** A vendor cell: free text while typing, the stored value again once the cell is left. */
function VendorCell({ value, onChange, label, disabled }: { value: string; onChange: (t: string) => void; label: string; disabled?: boolean }) {
  const [t, setT] = useState(value);
  const focus = useRef(false);
  useEffect(() => { if (!focus.current) setT(value); }, [value]);
  return <input className="inp ds-in" value={t} aria-label={label} title={label} disabled={disabled}
    onFocus={() => { focus.current = true; }} onBlur={() => { focus.current = false; setT(value); }}
    onChange={(e) => { setT(e.target.value); onChange(e.target.value); }} />;
}

export function DatasheetPage(c: Nav) {
  const ra = useRunAll(c);
  const ds: Json = { ...EMPTY_DS, ...(c.project.datasheet ?? {}) };
  const setDs = (patch: Json) => c.setProject({ ...c.project, datasheet: { ...ds, ...patch } });
  const [sec, setSecState] = useState(picked.sec);
  const [kase, setKaseState] = useState(picked.kase);
  const [sheet, setSheet] = useState<Json>(null);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);
  const [add, setAdd] = useState({ label: "", unit: "", group: "Additional" });
  const res = ra.res;
  const slim = useMemo(() => res && { ...res, sections: res.sections.map((s: Json) => ({ ...s, cases: s.cases.map(({ map: _m, ...r }: Json) => r) })) }, [res]);
  const sections: Json[] = (res?.sections ?? []).filter((s: Json) => s.cases.length);
  const si = Math.min(sec, Math.max(0, sections.length - 1));
  const s = sections[si];
  const caseOk = s?.cases.some((r: Json) => r.case === kase) ? kase : "";
  const setSec = (i: number) => { picked.sec = i; picked.kase = ""; setSecState(i); setKaseState(""); };
  const setKase = (k: string) => { picked.kase = k; setKaseState(k); };

  const reqKey = JSON.stringify([s?.bundle_index, s?.section_index, caseOk, c.project.datasheet ?? null]);
  const first = useRef(true);
  useEffect(() => {
    if (!slim || !s) return;
    let live = true;
    setLoading(true);
    const t = setTimeout(async () => {
      try {
        const r = await api.casebookDatasheet(c.project, slim, s.bundle_index, s.section_index, caseOk || null);
        if (live) { setSheet(r); setErr(""); }
      } catch (e) { if (live) setErr((e as Error).message); } finally { if (live) setLoading(false); }
    }, first.current ? 0 : 450);
    first.current = false;
    return () => { live = false; clearTimeout(t); };
  }, [slim, reqKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const note = <>CentriForge layout – covers the data of the API 617 datasheet; it is not the API form.</>;
  if (!ra.has) return <Empty c={c} title="Performance datasheet" lead={note} />;
  const runBtn = <button className="btn" disabled={ra.busy} onClick={ra.run}>{ra.busy ? "Running…" : "Run all cases again"}</button>;
  if (!res || !s) {
    return <ModulePage title="Performance datasheet" lead={note} extra={runBtn} tabs={[{ id: "sheet", label: "Datasheet", body: () => <>
      {ra.busy ? <Spinner text="Running every case of every section for the datasheet… (usually 5 to 15 s)" />
        : res ? <p className="muted">No case of the case book could be run: check the missing values on All cases.</p>
          : <p className="muted">Press Run all cases again to fill the CentriForge column.</p>}
      {ra.err && <div className="error">{ra.err}</div>}</> }]} />;
  }

  const us = ds.units === "US";
  const vendors: string[] = ds.vendors.length ? ds.vendors : (sheet?.vendors ?? []);
  const current = !!sheet && sheet.bundle === s.bundle && sheet.section === s.section && (!caseOk || sheet.case === caseOk);
  const lines: Json[] = sheet?.lines ?? [];
  const sheetChecks: Json[] = sheet?.checks ?? [];
  const vkey = (ln: Json) => `${sheet.bundle}|${sheet.section}|${sheet.case}|${ln.key}`;
  const unitOf = (ln: Json) => (us && ln.us ? ln.us[0] : ln.unit);
  const toShow = (v: number | null | undefined, ln: Json) => {
    if (v == null || typeof v !== "number") return "–";
    return showNum(us && ln.us ? v * ln.us[1] + ln.us[2] : v, ln.unit);
  };
  /** The vendor value as text in the units shown: stored SI text, else what the server gives (the client's vendor value). */
  const cellText = (ln: Json, j: number) => {
    const stored = ds.values[vkey(ln)]?.[j];
    const v = stored != null && stored !== "" ? stored : ln.vendors?.[j];
    if (v == null || v === "") return "";
    const x = parseNum(v);
    if (x == null) return String(v);
    if (!(us && ln.us)) return String(v).replace(/[^0-9]/g, "").length > 8 ? String(Number(x.toPrecision(7))) : String(v);
    return String(Number((x * ln.us[1] + ln.us[2]).toPrecision(6)));
  };
  const setCell = (ln: Json, j: number, text: string) => {
    const k = vkey(ln);
    const arr: (string | null)[] = [...(ds.values[k] ?? [])];
    while (arr.length < vendors.length) arr.push(null);
    const x = parseNum(text);
    arr[j] = text.trim() === "" ? null : x == null ? text : us && ln.us ? String(Number(((x - ln.us[2]) / ln.us[1]).toPrecision(9))) : text.trim();
    setDs({ values: { ...ds.values, [k]: arr }, vendors });
  };
  const tint = (ln: Json, name: string) => {
    const hit = sheetChecks.filter((k) => k.line === ln.label && k.vendor === name);
    return hit.some((k) => k.status === "fail") ? "ds-fail" : hit.some((k) => k.status === "attention") ? "ds-att" : "";
  };
  const hitText = (ln: Json, name: string) => sheetChecks.filter((k) => k.line === ln.label && k.vendor === name).map((k) => k.text).join("\n");

  // vendors
  const addVendor = () => setDs({ vendors: [...vendors, `Vendor ${vendors.length + 1}`] });
  const renameVendor = (j: number, n: string) => setDs({ vendors: vendors.map((v, i) => (i === j ? n : v)) });
  const removeVendor = (j: number) => {
    if (!confirm(`Remove ${vendors[j] || `vendor ${j + 1}`} and the values typed for it in every case?`)) return;
    setDs({ vendors: vendors.filter((_, i) => i !== j),
      values: Object.fromEntries(Object.entries(ds.values as Record<string, (string | null)[]>).map(([k, a]) => [k, a.filter((_, i) => i !== j)])) });
  };
  // custom and hidden lines
  const groups = [...new Set([...lines.map((l) => l.group as string), "Operating conditions", "Performance", "Machine", "Additional"])];
  const addLine = () => {
    const label = add.label.trim();
    if (!label) return;
    const taken = new Set([...Object.keys(STD), ...ds.custom.map((x: Json) => x.key || x.label)]);
    let k = slug(label), n = 2;
    while (taken.has(k)) k = `${slug(label)}_${n++}`;
    setDs({ custom: [...ds.custom, { key: k, label, unit: add.unit.trim(), group: add.group.trim() || "Additional" }] });
    setAdd({ ...add, label: "" });
  };
  const removeLine = (key: string) => setDs({ custom: ds.custom.filter((x: Json) => (x.key || x.label) !== key),
    values: Object.fromEntries(Object.entries(ds.values).filter(([k]) => !k.endsWith(`|${key}`))) });
  const hide = (key: string) => setDs({ hidden: [...ds.hidden, key] });
  const unhide = (key: string) => setDs({ hidden: ds.hidden.filter((x: string) => x !== key) });

  const byGroup: [string, Json[]][] = [];
  lines.forEach((l) => { const g = byGroup.find(([n]) => n === l.group); if (g) g[1].push(l); else byGroup.push([l.group, [l]]); });
  const filled = vendors.map((_, j) => lines.filter((l) => cellText(l, j) !== "").length);
  const nAtt = sheetChecks.filter((k) => k.status === "attention").length, nFail = sheetChecks.filter((k) => k.status === "fail").length;

  const topBar = (
    <div className="card ds-bar">
      <div className="row">
        <label className="muted imp-inline">Bundle and section
          <select className="inp" value={si} aria-label="Bundle and section" onChange={(e) => setSec(Number(e.target.value))}>
            {sections.map((x, i) => <option key={i} value={i}>{secLabel(x)}</option>)}</select></label>
        <label className="muted imp-inline">Case
          <select className="inp" value={caseOk || s.cases[0]?.case} aria-label="Case" onChange={(e) => setKase(e.target.value)}>
            {s.cases.map((r: Json) => <option key={r.case} value={r.case}>{caseLabel(r)}</option>)}</select></label>
        <span className="muted">Units</span>
        <div className="chips" style={{ margin: 0 }} role="group" aria-label="Units">{["SI", "US"].map((u) =>
          <button key={u} className={`chip ${ds.units === u ? "on" : ""}`} aria-pressed={ds.units === u} onClick={() => setDs({ units: u })}>{u}</button>)}</div>
        <span className="spacer" />
        {loading && <span className="muted"><span className="spin" />Updating…</span>}
      </div>
      <div className="row" style={{ marginBottom: 0 }}>
        <span className="muted">Vendors</span>
        {vendors.map((v, j) => <span key={j} className="imp-secname">
          <input className="inp" value={v} style={{ width: 130 }} aria-label={`Vendor ${j + 1} name`} onChange={(e) => renameVendor(j, e.target.value)} />
          <button className="btn tiny" title={`Remove ${v}`} aria-label={`Remove ${v || `vendor ${j + 1}`}`} onClick={() => removeVendor(j)}>×</button></span>)}
        <button className="btn" disabled={vendors.length >= 4} onClick={addVendor}>Add vendor</button>
        {!vendors.length && <span className="muted">Add a vendor column to type the vendor's offer next to CentriForge.</span>}
      </div>
    </div>
  );

  const table = (
    <div className="card">
      <h3>{sheet?.case ?? ""} · {secLabel(s)}{sheet?.machine_from ? <span className="muted ds-sub"> · machine sized on {sheet.machine_from}</span> : null}</h3>
      {!sheet ? <Spinner text="Building the datasheet…" /> : <div className="scroll"><table className="t ds">
        <thead><tr><th>Line</th><th>Unit</th><th className="n">Specified</th><th className="n">CentriForge</th>
          {vendors.map((v, j) => <th key={j} className="n ds-v">{v || `Vendor ${j + 1}`}</th>)}<th /></tr></thead>
        {byGroup.map(([g, ls]) => <tbody key={g}>
          <tr className="ds-group"><th colSpan={5 + vendors.length}>{g}</th></tr>
          {ls.map((ln) => <tr key={ln.key} className={ln.custom ? "ds-custom" : ""}>
            <th scope="row" className="ds-line">{ln.label}</th>
            <td className="muted">{unitOf(ln) || "–"}</td>
            <td className="n">{toShow(ln.specified, ln)}</td>
            <td className="n ds-ours">{ln.custom ? <span className="muted">–</span> : toShow(ln.ours, ln)}</td>
            {vendors.map((v, j) => <td key={j} className={`n ${tint(ln, v)}`} title={hitText(ln, v)}>
              <VendorCell value={cellText(ln, j)} disabled={!current} label={`${v || `Vendor ${j + 1}`} ${ln.label}${unitOf(ln) ? ` ${unitOf(ln)}` : ""}`}
                onChange={(t) => setCell(ln, j, t)} />
              {tint(ln, v) && <span className={`ds-flag ${tint(ln, v) === "ds-fail" ? "fail" : "attention"}`}>{tint(ln, v) === "ds-fail" ? "Fail" : "Check"}</span>}</td>)}
            <td>{ln.custom
              ? <button className="btn tiny" title={`Remove line ${ln.label}`} aria-label={`Remove line ${ln.label}`} onClick={() => removeLine(ln.key)}>Remove</button>
              : <button className="chip ds-hide" title={`Hide ${ln.label}`} aria-label={`Hide line ${ln.label}`} onClick={() => hide(ln.key)}>Hide</button>}</td>
          </tr>)}
        </tbody>)}
      </table></div>}
      {ds.hidden.length > 0 && <div className="row ds-hidden"><span className="muted">Hidden lines:</span>
        {ds.hidden.map((k: string) => <button key={k} className="chip" onClick={() => unhide(k)} title={`Show ${STD[k] ?? k} again`}>Show {STD[k] ?? k}</button>)}</div>}
      <div className="row ds-add">
        <span className="muted">Add line</span>
        <input className="inp" value={add.label} placeholder="Label, e.g. Noise at 1 m" aria-label="New line label" style={{ width: 210 }}
          onChange={(e) => setAdd({ ...add, label: e.target.value })} onKeyDown={(e) => e.key === "Enter" && addLine()} />
        <input className="inp" list="ds-units" value={add.unit} placeholder="SI unit" aria-label="New line unit" style={{ width: 100 }}
          onChange={(e) => setAdd({ ...add, unit: e.target.value })} />
        <datalist id="ds-units">{SI_UNITS.filter(Boolean).map((u) => <option key={u} value={u} />)}</datalist>
        <input className="inp" list="ds-groups" value={add.group} placeholder="Group" aria-label="New line group" style={{ width: 170 }}
          onChange={(e) => setAdd({ ...add, group: e.target.value })} />
        <datalist id="ds-groups">{groups.map((g) => <option key={g} value={g} />)}</datalist>
        <button className="btn" disabled={!add.label.trim()} onClick={addLine}>Add line</button>
      </div>
      <p className="muted small">Type vendor values in the units shown ({us ? "US: they are stored in SI" : "SI"}); text such as “later” or “n/a” is kept as typed.
        Specified comes from the case book, CentriForge from the run of all cases. A tinted cell differs from CentriForge by more than the check limit.
        The first vendor column starts with the vendor values read from the client datasheet. Lines added here are the same for every case.</p>
    </div>
  );

  const checksCard = (
    <div className="card" style={{ marginTop: 14 }}>
      <h3>Checks · {sheet?.case ?? ""}</h3>
      {!sheetChecks.length ? <p className="muted">No checks for this case.</p> : <div className="scroll"><table className="t">
        <thead><tr><th>Check</th><th>Vendor</th><th>Result</th></tr></thead>
        <tbody>{bySeverity(sheetChecks).map((k, i) => <tr key={i} className={k.status}><td>{k.text}</td><td>{k.vendor || "–"}</td>
          <td><span className={`status ${k.status}`}>{STATUS_WORD[k.status] ?? k.status}</span></td></tr>)}</tbody></table></div>}
    </div>
  );

  const kpis: Kpi[] = [
    ["Vendors", String(vendors.length), vendors.length ? vendors.join(", ") : "none yet"],
    ...vendors.map((v, j): Kpi => [`Lines filled · ${v || `Vendor ${j + 1}`}`, `${filled[j]} / ${lines.length}`]),
    ["Checks needing attention", String(nAtt), "", nAtt ? "attention" : "pass"],
    ["Checks failed", String(nFail), "", nFail ? "fail" : "pass"],
  ];

  const body = (): ReactNode => <>
    {ra.busy && <Spinner text="Running every case again…" />}
    {ra.err && <div className="error">{ra.err}</div>}
    {err && <div className="error">{err}</div>}
    {topBar}
    <Kpis items={kpis} />
    {table}
    {checksCard}
  </>;

  return (
    <ModulePage title="Performance datasheet" lead={note} extra={runBtn}
      tabs={[
        { id: "sheet", label: "Datasheet", badge: nAtt + nFail || "", body },
        { id: "export", label: "Export", body: () => (
          <div className="card ac-reportcard">
            <h3>Export the datasheet</h3>
            <p>The report contains the datasheet of every case, with the vendor columns typed here, together with the results of all cases.</p>
            <ReportButtons project={c.project} />
          </div>) },
      ]} />
  );
}
