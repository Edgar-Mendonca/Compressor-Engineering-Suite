// 0.7.3: All cases (view All cases) and the Performance datasheet (view Datasheet), under Aero, on the page kit: inputs left, results
// right, the check bar of the run of all cases, an empty state before it. Everything of the 0.6 pages is kept. The shared run of all
// cases and the datasheet helpers are allcases.tsx.
import { useEffect, useMemo, useRef, useState } from "react";
import { api, downloadCasebookReport, fmt, type Json } from "../api";
import { SERIES, type PlotNear } from "../components/Plot";
import type { Ctx } from "./common";
import { CheckBar, ChartFrame, EmptyState, Field, Fold, foldMeta, InputsPanel, KitPage, KpiStrip, markOf, PageHeader, Panel, ResultTable, Readout, Skeleton, SplitLayout,
  usePageTab, type Col, type Mark } from "../kit/kit";
import { KActs, KBox, KBusy, KNote, textChecks } from "./kc1";
import { EMPTY_DS, SI_UNITS, STD, VendorCell, caseLabel, nextTab, parseNum, picked, secLabel, showNum, slug, useRunAll } from "./allcases";

type Nav = Ctx & { open: (id: string) => void };
const ORDER: Record<string, number> = { fail: 0, attention: 1, review: 2, pass: 3 };
const bySeverity = <T extends { status: string }>(xs: T[]) => [...xs].sort((a, b) => (ORDER[a.status] ?? 9) - (ORDER[b.status] ?? 9));

/** No case book yet: what to do. */
function NoBook({ c, id, title, header }: { c: Nav; id: string; title: string; header: JSX.Element }) {
  return <KitPage id={id}>{header}<CheckBar items={[]} empty="The checks of the case book run appear once it has cases." /><div className="kscroll">
    <EmptyState title="No cases to run yet" text={`The case book of this project is empty. Import the client datasheet (or type the cases in on the Case book), then come back:
      every case of every section is run in one go, each with its own gas, on the machine sized for the section's design case. ${title} uses that run.`}
      actions={<><button className="kbtn pri" onClick={() => c.open("import")}>IMPORT A DATASHEET</button><button className="kbtn" onClick={() => c.open("cases")}>OPEN CASE BOOK</button></>} />
  </div></KitPage>;
}

/** Word / PDF / Excel downloads of the all-cases report. */
function ReportButtons({ project }: { project: Json }) {
  const [busy, setBusy] = useState("");
  const dl = async (k: "docx" | "pdf" | "xlsx") => { setBusy(k); try { await downloadCasebookReport(k, project); } finally { setBusy(""); } };
  return <KActs>
    {([["docx", "Word report"], ["pdf", "PDF report"], ["xlsx", "Excel workbook"]] as const).map(([k, l]) =>
      <button key={k} className="kbtn" disabled={!!busy} onClick={() => dl(k)}>{busy === k ? <><i className="kspin" />PREPARING…</> : `↓ ${l.toUpperCase()}`}</button>)}
  </KActs>;
}

const runChecks = (items: Json[]) => textChecks(items, "the case book run", "All cases");
const checkCols: Col[] = [{ key: "w", label: "Bundle and section", get: (i) => i.where || "–", text: true }, { key: "c", label: "Case", get: (i) => i.case || "–", text: true },
  { key: "t", label: "Check", get: (i) => i.text, text: true, cls: () => "wrapc" }];

// ------------------------------------------------------------------ All cases
export function AllCasesPage(c: Nav) {
  const ra = useRunAll(c);
  const [sec, setSecState] = useState(picked.sec);
  const [view, setView] = useState("");          // "" = combined map of the design case, else a case name
  const [onlyDiff, setOnlyDiff] = useState(false);
  const [vBundle, setVBundle] = useState("");     // vendor comparison filters: "" = every bundle / every section
  const [vSec, setVSec] = useState("");
  const [vQty, setVQty] = useState("gas_power");
  const [chkBundle, setChkBundle] = useState("");   // "" = every bundle, else a bundle index
  const [initial] = useState(() => { const t = nextTab.allcases; nextTab.allcases = ""; return t || undefined; });
  const setSec = (i: number) => { picked.sec = i; picked.kase = ""; setSecState(i); setView(""); };
  const res = ra.res;
  const sm = res?.summary;
  const checks: Json[] = res?.checks ?? [];
  const nBad = checks.filter((k) => k.status === "fail" || k.status === "attention").length;
  const tabs = [{ id: "results", label: "Results", n: sm ? `${sm.feasible}/${sm.cases}` : undefined }, { id: "curves", label: "Curves" },
    { id: "vendor", label: "Vendor comparison", n: res?.vendor_comparison ? (res.vendor_comparison.summary.compared - res.vendor_comparison.summary.within) || "" : "" }, { id: "checks", label: "Checks", n: nBad || "" }, { id: "report", label: "Report" }];
  const [tab, setTab] = usePageTab("allcases", tabs, initial);
  const header = <PageHeader crumb={["Aero"]} title="All cases" help="allcases" tabs={ra.has ? tabs : undefined} tab={tab} onTab={setTab}
    tools={ra.busy ? <KBusy text="Running all cases…" /> : undefined} runLabel={ra.has ? (res ? "Run all cases again" : "Run all cases") : null} onRun={ra.run} />;
  if (!ra.has) return <NoBook c={c} id="allcases" title="All cases" header={header} />;
  if (!res) {
    return <KitPage id="allcases">{header}<CheckBar items={[]} empty={ra.busy ? "Running every case…" : "Run all cases to see the checks of every case."} /><div className="kscroll">
      {ra.err && <KNote kind="err">{ra.err}</KNote>}
      {ra.busy ? <Skeleton caption="Running every case of every section… (usually 5 to 15 s)" />
        : <EmptyState title="Run all cases" text="Each section is sized on its design case and every case of the case book is run on it, with its own gas."
          actions={<button className="kbtn pri" onClick={ra.run}>▶ RUN ALL CASES</button>} />}</div></KitPage>;
  }
  const sections: Json[] = res.sections;
  const si = Math.min(sec, sections.length - 1);
  const s = sections[si];
  const m = s?.machine;
  const bu: Json = (res.bundles ?? []).find((x: Json) => x.bundle_index === s?.bundle_index);
  const bm = bu?.machine;
  const design = s.cases.find((r: Json) => r.is_design) ?? s.cases[0];
  const allBundles: Json[] = res.bundles ?? [];
  const firstSec = (bi: number) => Math.max(0, sections.findIndex((x) => x.bundle_index === bi));

  // ---- vendor comparison (0.7.5): every case and section of every bundle; statuses follow the tolerances as edited now
  const vc: Json = res.vendor_comparison ?? { rows: [], tolerances: [], summary: { compared: 0, within: 0 }, bundles: [] };
  const vtOver: Record<string, number> = c.project.targets?.vendor_tolerances ?? {};
  const tolOf = (k: string) => (vtOver[k] > 0 ? vtOver[k] : vc.tolerances.find((t: Json) => t.key === k)?.default);
  const setTol = (k: string, v: number) => c.setProject({ ...c.project, targets: { ...(c.project.targets ?? {}), vendor_tolerances: { ...vtOver, [k]: v } } });
  const detRot: Json = (c as Json).results?.bundle?.vendor_rotor;       // criticals: from the detailed analysis of the active bundle
  const vRows: Json[] = vc.rows.filter((x: Json) => !(detRot && x.section === "Rotor" && x.bundle_index === detRot.bundle_index))
    .concat(detRot ? (detRot.rows ?? []).map((x: Json) => ({ ...x, bundle: allBundles.find((b) => b.bundle_index === detRot.bundle_index)?.bundle ?? "", bundle_index: detRot.bundle_index, section: "Rotor", case: "" })) : [])
    .map((x: Json) => { const lim = tolOf(x.key) ?? x.limit; const st = x.diff == null || x.status === "review" ? x.status : Math.abs(x.diff) <= lim + 1e-9 ? "pass" : "attention";
      return { ...x, limit: lim, status: st, ratio: x.diff == null ? null : Math.abs(x.diff) / lim }; });
  const vIn = vRows.filter((x) => vBundle === "" || String(x.bundle_index) === vBundle);
  const vSections: string[] = [...new Set(vIn.map((x) => String(x.section)))];
  const vShown = vIn.filter((x) => vSec === "" || x.section === vSec);
  const vsum = { compared: vRows.length, within: vRows.filter((x) => x.status === "pass").length };

  const inputs = (
    <InputsPanel page="allcases">
      <Fold id="sec" title="Bundle and section" help="c1-ac-section" meta={<span>{sections.length} section{sections.length === 1 ? "" : "s"}</span>}>
        <Field label="Section shown" value={String(si)} options={sections.map((x, i) => [String(i), `${secLabel(x)} · ${x.cases.length} case${x.cases.length === 1 ? "" : "s"}`])}
          onChange={(v) => setSec(Number(v))} />
        {m && <>
          <Field label="Impellers in this section" value={m.stages} kind="int" unit="-" calc hint={`of the bundle's ${m.impellers_total ?? m.stages}`} />
          <Field label="Head coefficient" sym="ψ" value={m.psi} unit="-" nd={2} calc hint="Fits 0.30–0.70"
            state={m.fits === false ? "attention" : undefined} msg={m.fits === false ? "Outside 0.30–0.70." : undefined} />
        </>}
      </Fold>
      <Fold id="machine" title={`Bundle machine · ${bu?.bundle ?? ""}`} help="c1-ac-machine" meta={bm ? <span>{bm.bundle?.mode === "vendor" ? "vendor, rated" : "CentriForge design"}</span> : undefined}>
        {bm ? <>
          <p className="kc1-txt"><b>{bm.configuration}</b></p>
          <Field label="Impeller diameter" sym="D₂" value={bm.impeller_diameter_m * 1e3} unit="mm" nd={0} calc />
          <Field label="Tip speed" sym="u₂" value={bm.tip_speed_m_s} unit="m/s" nd={0} calc />
          <Field label="Rated speed" sym="N" value={bm.speed_rpm} unit="rpm" nd={0} calc hint={bm.bundle?.speed_from} />
          <p className="kc1-txt">Sized or rated on <b>{bm.bundle?.design_case ?? "–"}</b>.</p>
        </> : <p>{(bu?.notes ?? []).join(" ") || "The machine of this bundle could not be built."}</p>}
        <KActs><button className="kbtn" onClick={() => c.open("cases")}>EDIT ON CASE BOOK ›</button></KActs>
      </Fold>
      <Fold id="curves" title="Curves" help="c1-ac-curves">
        <Field label="Map shown" value={view} options={[["", `All cases on the design case map (${design?.case ?? ""})`],
          ...(allBundles.length > 1 ? [["__bundles", `Every bundle side by side (${s.section})`] as [string, string]] : []),
          ...s.cases.map((r: Json) => [r.case, `${r.case}: its own map`] as [string, string])]}
          onChange={(v) => { setView(String(v)); setTab("curves"); }} />
      </Fold>
      <Fold id="vendor" title="Vendor comparison" help="c1-ac-vendor" meta={vsum.compared ? foldMeta(vsum.within, vsum.compared - vsum.within) : <span>none</span>}>
        {allBundles.length > 1 && <Field label="Bundle" value={vBundle} options={[["", "Every bundle"], ...allBundles.map((x) => [String(x.bundle_index), x.bundle] as [string, string])]}
          onChange={(v) => { setVBundle(String(v)); setVSec(""); setTab("vendor"); }} />}
        <Field label="Section" value={vSec} options={[["", "Every section"], ...vSections.map((x) => [x, x === "Bundle" ? "Bundle (speed, train power)" : x === "Rotor" ? "Rotor (critical, MCS, trip)" : x] as [string, string])]}
          onChange={(v) => { setVSec(String(v)); setTab("vendor"); }} />
        <Field label="Quantity in the chart" value={vQty} options={vc.tolerances.map((t: Json) => [t.key, t.item] as [string, string])} onChange={(v) => { setVQty(String(v)); setTab("vendor"); }} />
        <Field label="Only beyond the tolerance" title="Only differences beyond the tolerance" value={onlyDiff} kind="bool" onChange={(v) => { setOnlyDiff(!!v); setTab("vendor"); }} />
        <KActs><button className="kbtn" onClick={() => c.open("datasheet")}>VENDOR VALUES ON DATASHEET ›</button></KActs>
      </Fold>
      <Fold id="vtol" title="Comparison tolerances" help="c1-ac-vendor" open={false} meta={<span>{Object.keys(vtOver).length ? `${Object.keys(vtOver).length} changed` : "defaults"}</span>}>
        {vc.tolerances.map((t: Json) => <Field key={t.key} label={t.item} value={tolOf(t.key)} hint={`± ${t.kind === "pct" ? "%" : t.kind === "K" ? "K" : "points"} · default ${t.default} · ${t.basis}`}
          onChange={(v) => setTol(t.key, Number(v))} />)}
        {Object.keys(vtOver).length > 0 && <KActs><button className="kbtn" onClick={() => c.setProject({ ...c.project, targets: { ...(c.project.targets ?? {}), vendor_tolerances: {} } })}>BACK TO THE DEFAULTS</button></KActs>}
      </Fold>
    </InputsPanel>
  );

  const caseMark = (r: Json): Mark => (r.feasible ? "ok" : "fail");
  const bundleTable = allBundles.length > 1 ? <ResultTable testid="ac-bundles" title="Bundles side by side" sub="each bundle is its own machine with its own cases · click to show it"
    rows={allBundles} sel={(x) => x.bundle_index === s.bundle_index} onRow={(x) => setSec(firstSec(x.bundle_index))} csvName="bundles"
    mark={(x) => (x.summary && x.summary.feasible === x.summary.cases && !x.summary.skipped ? "ok" : "fail")}
    cols={[{ key: "b", label: "Bundle", get: (x) => x.bundle, text: true },
      { key: "m", label: "Machine", get: (x) => x.machine?.configuration?.replace(`${x.bundle}: `, "") ?? (x.notes ?? []).join(" ") ?? "–", text: true, cls: () => "wrapc" },
      { key: "n", label: "Rated speed", sym: "N", get: (x) => x.machine?.speed_rpm, unit: "rpm", nd: 0 },
      { key: "d", label: "Impeller", sym: "D₂", get: (x) => (x.machine?.impeller_diameter_m == null ? null : x.machine.impeller_diameter_m * 1e3), unit: "mm", nd: 0 },
      { key: "c", label: "Cases feasible", get: (x) => (x.summary ? `${x.summary.feasible} / ${x.summary.cases}` : "–"), text: true },
      { key: "mw", label: "Molar mass", sym: "M", get: (x) => (x.summary?.mw_min == null ? "–" : `${fmt(x.summary.mw_min, 2)} – ${fmt(x.summary.mw_max, 2)}`), unit: "kg/kmol", text: true },
      { key: "p", label: "Highest total power", sym: "P", get: (x) => x.summary?.max_power_kw, unit: "kW", nd: 0 },
      { key: "s", label: "Highest speed", get: (x) => x.summary?.max_speed_rpm, unit: "rpm", nd: 0 },
      { key: "v", label: "Vendor within limits", get: (x) => (x.summary?.compared ? `${x.summary.within} / ${x.summary.compared}` : "–"), text: true },
      { key: "g", label: "Inherited gas", get: (x) => (x.summary?.inherited_gas?.length ? x.summary.inherited_gas.join(", ") : "–"), text: true, cls: () => "wrapc" }]}
    foot={<span>Each bundle is sized or rated on its own design case and runs only its own cases. Molar mass is the range over every case and section of the bundle.
      “Inherited gas”: cases without a gas analysis on the datasheet, run with the composition of a base case of the same bundle (see the case's note).</span>} /> : null;
  const dw: Json[] = res.data_warnings ?? [];
  const results = () => <div className="ac-stack" style={{ display: "flex", flexDirection: "column", gap: 12, flex: "none" }}>
    {dw.length > 0 && <KNote kind="att" testid="ac-data-warnings"><b>Data warning{dw.length > 1 ? `s (${dw.length})` : ""}: a gas analysis does not match the stated molar mass</b>
      {" "}– the run uses the composition; check it on the Case book.
      <ul>{dw.map((w: Json) => <li key={`${w.bundle}-${w.case}-${w.section}`}>{allBundles.length > 1 ? <b>{w.bundle_name}: </b> : null}{w.text}</li>)}</ul>
      <KActs><button className="kbtn" onClick={() => c.open("cases")}>OPEN CASE BOOK ›</button></KActs></KNote>}
    {bundleTable}
    <KpiStrip items={[
      { label: "Cases feasible", value: `${sm.feasible} / ${sm.cases}`, sub: sm.skipped ? `${sm.skipped} not run (missing values)` : `${sm.sections} sections`,
        state: sm.feasible === sm.cases && !sm.skipped ? "ok" : "fail", calc: "" },
      { label: "Vendor values within limits", value: `${sm.within} / ${sm.compared}`, sub: sm.compared ? "CentriForge vs vendor, per value" : "no vendor values given",
        state: sm.compared ? (sm.within === sm.compared ? "ok" : "att") : undefined, calc: "" },
      { label: "Highest section power", value: sm.max_power_kw, unit: "kW", nd: 0, sub: "gas power + its share of the losses", calc: "" },
      { label: "Highest speed", value: sm.max_speed_rpm, unit: "rpm", nd: 0, calc: "" }]} />
    {bu?.cases?.length ? <ResultTable testid="ac-bundle" title={`Bundle · ${bu.bundle}`} sub="one speed per case for the whole bundle" rows={bu.cases} mark={caseMark} csvName="bundle_cases"
      cols={[{ key: "c", label: "Case", get: (r) => r.case, text: true }, { key: "n", label: "Bundle speed", sym: "N", get: (r) => r.speed_rpm, unit: "rpm", nd: 0 },
        { key: "p", label: "Speed", get: (r) => r.speed_pct, unit: "%", nd: 1 }, { key: "g", label: "Set by", get: (r) => r.governing_section ?? "–", text: true },
        { key: "gp", label: "Gas power", sym: "ΣP_g", get: (r) => r.losses?.gas_kw ?? null, unit: "kW", nd: 0 },
        { key: "lk", label: "Leakage", sym: "P_leak", get: (r) => r.losses?.leak_kw ?? null, unit: "kW", nd: 0 },
        { key: "sl", label: "Seals", sym: "P_seal", get: (r) => r.losses?.seal_kw ?? null, unit: "kW", nd: 1 },
        { key: "br", label: "Bearings", sym: "P_brg", get: (r) => r.losses?.bearing_kw ?? null, unit: "kW", nd: 0 },
        { key: "w", label: "Train power", sym: "P_sh", get: (r) => r.power_kw, unit: "kW", nd: 0 },
        ...(bu.train_power?.gear ? [{ key: "gr", label: "Gear", sym: "P_gear", get: (r: Json) => r.gear_kw, unit: "kW", nd: 0 },
          { key: "dr", label: "At the driver", sym: "P_drv", get: (r: Json) => r.driver_power_kw, unit: "kW", nd: 0 }] : []),
        { key: "s", label: "Status", get: (r) => (r.feasible ? "Feasible" : "Not feasible"), text: true }]}
      foot={<span>“Set by” is the section that needs the highest speed. Train power at the compressor coupling = gas power of the sections + the balance piston /
        division wall leakage compressed again (labyrinths at twice the design clearance{bu.train_power?.leak_scale && Math.abs(bu.train_power.leak_scale - 1) > 1e-6
          ? `, scaled ×${fmt(bu.train_power.leak_scale, 2)} to the vendor's stated leakage` : ""}) + dry gas seal losses + bearing losses (two journals and the thrust bearing; the
        design-basis loss fraction when the datasheet gives no journal size){bu.train_power?.gear ? "; at the driver adds the gear losses (1.5 % of the rated train power)" : ""}.
        It is compared with the vendor's train BHP, and the power at the driver with the vendor's less its commercial tolerance.</span>} /> : null}
    {s?.skipped?.length ? <KNote kind="att">Not run in {secLabel(s)}: {s.skipped.map((k: Json) => `${k.case} (missing ${k.missing.join(", ")})`).join(" · ")}. Fill the missing values on the Case book.</KNote> : null}
    {s.cases.length ? <ResultTable testid="ac-cases" title={`Cases · ${secLabel(s)}`} sub={m ? `${m.stages} of ${m.impellers_total ?? m.stages} impellers · ψ ${fmt(m.psi, 2)}` : undefined}
      rows={s.cases} mark={caseMark} sel={(r) => !!r.is_design && r.feasible} csvName={`cases_${secLabel(s)}`}
      cols={[{ key: "c", label: "Case", get: (r) => `${caseLabel(r)}${r.gas_note ? " · inherited gas" : ""}`, text: true },
        { key: "mw", label: "Molar mass", sym: "M", get: (r) => r.mw, unit: "kg/kmol", nd: 2 },
        { key: "k1", label: "Suction", sym: "k₁", get: (r) => r.k1, nd: 3 }, { key: "z1", label: "Suction", sym: "Z₁", get: (r) => r.z1, nd: 4 },
        { key: "ps", label: "Suction", sym: "p₁", get: (r) => r.suction_bara, unit: "bar(a)", nd: 2 }, { key: "ts", label: "Suction", sym: "T₁", get: (r) => r.suction_c, unit: "°C", nd: 1 },
        { key: "pd", label: "Discharge", sym: "p₂", get: (r) => r.discharge_bara ?? r.discharge_req_bara, unit: "bar(a)", nd: 2 },
        { key: "m", label: "Mass flow", sym: "ṁ", get: (r) => r.mass_flow_kg_h, unit: "kg/h", nd: 0 }, { key: "n", label: "Speed", get: (r) => r.speed_pct, unit: "%", nd: 1 },
        { key: "g", label: "Set by this section", get: (r) => (r.governs ? "yes" : r.own_speed_pct != null ? `no (alone ${fmt(r.own_speed_pct, 1)} %)` : "–"), text: true },
        { key: "x", label: "Excess pressure", sym: "Δp", get: (r) => r.excess_bar ?? "–", unit: "bar", nd: 2 },
        { key: "h", label: "Head", sym: "Hp", get: (r) => r.head_kj_kg, unit: "kJ/kg", nd: 1 }, { key: "e", label: "", sym: "ηp", get: (r) => r.eta_p_pct, unit: "%", nd: 1 },
        { key: "pg", label: "Gas power", sym: "P_g", get: (r) => r.gas_power_total_kw ?? r.gas_power_kw, unit: "kW", nd: 0 },
        { key: "p", label: "Section power", sym: "P", get: (r) => r.power_kw, unit: "kW", nd: 0 }, { key: "td", label: "Discharge", sym: "T₂", get: (r) => r.discharge_c, unit: "°C", nd: 1 },
        { key: "tu", label: "Turndown", get: (r) => r.turndown_pct, unit: "%", nd: 1 },
        { key: "cl", label: "Control line", get: (r) => (r.recycle_kg_h > 1 ? r.control_margin_pct : null), unit: "%", nd: 1 },
        { key: "rc", label: "Recycle", get: (r) => r.recycle_kg_h, unit: "kg/h", nd: 0 },
        { key: "rv", label: "Vendor recycle", get: (r) => r.vendor?.recycle_flow_kg_h ?? null, unit: "kg/h", nd: 0 },
        { key: "nf", label: "Net flow", get: (r) => r.net_flow_kg_h, unit: "kg/h", nd: 0 },
        { key: "s", label: "Status", get: (r) => (r.feasible ? "Feasible" : "Not feasible"), text: true }]}
      foot={<><span>M, k₁ = cp/cv and Z₁ are those of the case's own gas at its suction (real-gas model); a case without a gas analysis inherits the composition of a
        base case of the same bundle and says so in its note. p₂ is the discharge pressure reached (the required one when the case was not solved). “Set by this section” says whether this section sets the bundle speed
        (otherwise the speed it would need alone). Excess pressure is what a section run at the higher bundle speed throttles off. Turndown is the flow margin to surge at the case's
        speed; left of the anti-surge control line the machine runs on the line (control line: the vendor's turndown in its recycle cases, else the
        design basis) and the recycle is the flow the valve adds: the mass flow and the power are those through the machine (net flow + recycle). Each
        section has its own loop unless the datasheet shows one loop around the bundle. The design case is highlighted.</span>
        <span>Gas power P_g includes the internal leakage compressed again and the seal losses (as the vendor's gas power); section power P adds the section's
        share of the bearing losses.</span>
        {s.cases.filter((r: Json) => r.notes?.length || r.data_warning).map((r: Json) => <span key={r.case}><b>{r.case}:</b> {[r.data_warning, ...(r.notes ?? [])].filter(Boolean).join("; ")}</span>)}</>} />
      : <KNote kind="att">No case of this section could be run.</KNote>}
    {(res.notes ?? []).length > 0 && <KNote><ul style={{ margin: 0 }}>{res.notes.map((n: string) => <li key={n}>{n}</li>)}</ul></KNote>}
  </div>;

  const sideBySide = () => <div className="krow" data-testid="ac-bundle-maps" style={{ flexWrap: "wrap" }}>
    {allBundles.map((bu) => {
      const sx = sections.find((x) => x.bundle_index === bu.bundle_index && x.section_index === s.section_index)
        ?? sections.find((x) => x.bundle_index === bu.bundle_index);
      const d = sx?.cases.find((r: Json) => r.is_design) ?? sx?.cases[0];
      const mp = d?.map;
      if (!sx || !mp) return <KNote key={bu.bundle} kind="att">{bu.bundle}: no map.</KNote>;
      const ops = sx.cases.filter((r: Json) => r.q_am3_h != null);
      return <div key={bu.bundle} style={{ minWidth: 340 }}><ChartFrame testid={`ac-head-${bu.bundle_index}`} title={`Polytropic head · ${secLabel(sx)}`}
        sub={`design case ${d.case} · ${fmt(sx.machine?.speed_rpm, 0)} rpm`} height={340}
        legend={[{ label: "Speed lines", color: SERIES[0] }, { label: "Surge limit", color: SERIES[3], kind: "dash" as const }, { label: "Cases", color: SERIES[1], kind: "point" as const }]}
        data={[...mp.lines.map((l: Json) => ({ x: l.points.map((p: Json) => p.q_am3_h), y: l.points.map((p: Json) => p.head_kj_kg), mode: "lines",
          name: `${fmt(l.speed_frac * 100, 0)} %`, line: { color: SERIES[0], width: 1.2 } })),
          { x: mp.surge_line.map((p: Json) => p.q_am3_h), y: mp.surge_line.map((p: Json) => p.head_kj_kg), name: "Surge limit", mode: "lines", line: { color: SERIES[3], width: 2, dash: "dash" } },
          { x: ops.map((r: Json) => r.q_am3_h), y: ops.map((r: Json) => r.head_kj_kg), text: ops.map((r: Json) => r.case), mode: "markers", name: "Cases", marker: { color: SERIES[1], size: 8 } }]}
        layout={{ xaxis: { title: "Actual inlet flow Q₁ [m³/h]" }, yaxis: { title: "Polytropic head Hp [kJ/kg]" } }} /></div>;
    })}
    <KNote>The design-case map of the same section of every bundle, each on its own machine (impellers, diameter, speed) with its own cases. Hover a point for the case.</KNote>
  </div>;
  const curves = () => {
    if (view === "__bundles") return sideBySide();
    const shown = view ? s.cases.find((r: Json) => r.case === view) ?? design : design;
    const mp = shown?.map;
    if (!mp) return <KNote kind="att">No map for this case.</KNote>;
    const pts: Json[] = view ? [shown] : s.cases;
    const ops = pts.filter((r) => r.q_am3_h != null);
    const lines = (y: (p: Json) => number) => [
      ...mp.lines.map((l: Json, i: number) => ({ x: l.points.map((p: Json) => p.q_am3_h), y: l.points.map(y), mode: "lines",
        name: `${fmt(l.speed_frac * 100, 0)} % (${fmt(l.speed_rpm, 0)} rpm)`, line: { color: SERIES[0], width: 1.1 + 0.4 * (i % 2) } })),
      { x: mp.surge_line.map((p: Json) => p.q_am3_h), y: mp.surge_line.map(y), name: "Surge limit", mode: "lines", line: { color: SERIES[3], width: 2, dash: "dash" } },
      { x: mp.stonewall_line.map((p: Json) => p.q_am3_h), y: mp.stonewall_line.map(y), name: "Stonewall", mode: "lines", line: { color: SERIES[5], width: 1.6, dash: "dot" } },
    ];
    // 0.7.4: with many cases their full names drew over each other next to the points; above four points they are numbered in the order of
    // the Results table and the full name is in the hover readout
    const numbered = ops.length > 4;
    const opTrace = (y: (r: Json) => number | null) => ({ x: ops.map((r) => r.q_am3_h), y: ops.map(y), text: ops.map((r) => (numbered ? String(pts.indexOf(r) + 1) : r.case)),
      mode: "markers+text", textposition: "top right", name: view ? "Operating point" : "Operating cases", marker: { color: SERIES[1], size: 9 } });
    const readout = (unit: string, nd: number, label: string) => (q: PlotNear) => (q.i === lines(() => 0).length && ops[q.j]
      ? <Readout title={`${numbered ? `${pts.indexOf(ops[q.j]) + 1} · ` : ""}${ops[q.j].case}`} rows={[["Q₁", fmt(q.x, 0), "m³/h"], [label, fmt(q.y, nd), unit]]} /> : null);
    const legend = [{ label: "Speed lines", color: SERIES[0] }, { label: "Surge limit", color: SERIES[3], kind: "dash" as const }, { label: "Stonewall", color: SERIES[5], kind: "dot" as const },
      { label: view ? "Operating point" : "Operating cases", color: SERIES[1], kind: "point" as const }];
    const sub = (view ? `${shown.case}: its own gas and suction conditions` : `speed lines of the design case ${design?.case ?? ""}`)
      + (numbered ? " · points numbered as in Results" : "");
    return <>
      <ChartFrame testid="ac-head" title={`Polytropic head · ${secLabel(s)}`} sub={sub} legend={legend} height={400} readout={readout("kJ/kg", 1, "Hp")}
        data={[...lines((p) => p.head_kj_kg), opTrace((r) => r.head_kj_kg)]} layout={{ xaxis: { title: "Actual inlet flow Q₁ [m³/h]" }, yaxis: { title: "Polytropic head Hp [kJ/kg]" } }} />
      <ChartFrame testid="ac-eff" title={`Polytropic efficiency · ${secLabel(s)}`} sub={sub} legend={legend} height={320} readout={readout("%", 1, "ηp")}
        data={[...lines((p) => p.eta_p * 100), opTrace((r) => r.eta_p_pct)]} layout={{ xaxis: { title: "Actual inlet flow Q₁ [m³/h]" }, yaxis: { title: "Polytropic efficiency ηp [%]" } }} />
      <KNote>{view ? `The map of ${shown.case} with its own gas and suction conditions.`
        : "Speed lines of the design case. The other cases have their own gas and suction conditions, so their points sit only approximately on these lines: pick a case in Curves to see its own map."}
        {" "}Surge limit dashed, stonewall dotted.</KNote>
    </>;
  };

  const vendor = () => {
    if (!vRows.length) return <KNote>The datasheet gives no vendor values to compare with. Enter them on the Case book or the Performance datasheet.</KNote>;
    const pts = (x: Json) => (x.diff_unit === "%" ? "%" : x.diff_unit === "K" ? "K" : "points");
    const dp = (v: number | null, u: string) => (v == null ? "–" : fmt(v, u === "rpm" || u === "kg/h" || u === "kW" || u === "Am³/h" ? 0 : 1));
    const done = vShown.filter((x) => x.ratio != null);
    const worst = done.reduce((a: Json, x: Json) => (!a || x.ratio > a.ratio ? x : a), null);
    const within = vShown.filter((x) => x.status === "pass").length;
    const byQ = vc.tolerances.map((t: Json) => { const xs = vShown.filter((x) => x.key === t.key); const d = xs.filter((x) => x.diff != null);
      const w = d.reduce((a: Json, x: Json) => (!a || x.ratio > a.ratio ? x : a), null);
      return { ...t, n: xs.length, within: xs.filter((x) => x.status === "pass").length, mean: d.length ? d.reduce((a, x) => a + Math.abs(x.diff), 0) / d.length : null, worst: w,
        limit: tolOf(t.key) }; }).filter((q: Json) => q.n);
    const q = vc.tolerances.find((t: Json) => t.key === vQty) ?? vc.tolerances[0];
    const cr = vShown.filter((x) => x.key === q.key && x.diff != null);
    const cases: string[] = [...new Set(cr.map((x) => `${x.bundle} · ${x.case || "rotor"}`))];
    const secs: string[] = [...new Set(cr.map((x) => String(x.section)))];
    const tl = tolOf(q.key) ?? q.default;
    const shown = bySeverity(onlyDiff ? vShown.filter((x) => x.status !== "pass") : vShown);
    const where = `${vBundle === "" ? "every bundle" : allBundles.find((b) => String(b.bundle_index) === vBundle)?.bundle ?? ""}${vSec ? ` · ${vSec}` : ""}`;
    return <div className="ac-stack" style={{ display: "flex", flexDirection: "column", gap: 12, flex: "none" }}>
      <KpiStrip items={[
        { label: "Within tolerance", value: `${within} / ${vShown.length}`, sub: where, state: within === vShown.length ? "ok" : "att", calc: "" },
        { label: "Worst deviation", value: worst ? `${worst.diff >= 0 ? "+" : "−"}${fmt(Math.abs(worst.diff), 1)} ${pts(worst)}` : "–",
          sub: worst ? `${worst.item} · ${worst.case || "rotor"} · ${worst.section} (tolerance ±${fmt(worst.limit, 1)})` : "", state: worst && worst.ratio > 1 ? "att" : "ok", calc: "" },
        { label: "Beyond tolerance", value: String(vShown.filter((x) => x.status === "attention").length), sub: "worth asking the vendor about", calc: "" },
        { label: "Not compared", value: String(vShown.filter((x) => x.status === "review").length), sub: "no result of ours, or no matching critical", calc: "" }]} />
      <ResultTable testid="ac-vendor-sum" title={`Summary per quantity · ${where}`} rows={byQ} mark={(x) => (x.within === x.n ? "ok" : "att")} csvName="vendor_summary"
        onRow={(x) => setVQty(x.key)} sel={(x) => x.key === q.key}
        cols={[{ key: "i", label: "Quantity", get: (x) => x.item, text: true }, { key: "w", label: "Within", get: (x) => `${x.within} / ${x.n}`, text: true },
          { key: "t", label: "Tolerance", get: (x) => `±${fmt(x.limit, 1)} ${x.kind === "pct" ? "%" : x.kind === "K" ? "K" : "points"}`, text: true },
          { key: "m", label: "Mean |deviation|", get: (x) => (x.mean == null ? "–" : `${fmt(x.mean, 1)} ${x.kind === "pct" ? "%" : x.kind === "K" ? "K" : "points"}`), text: true },
          { key: "x", label: "Worst", get: (x) => (x.worst ? `${x.worst.diff >= 0 ? "+" : "−"}${fmt(Math.abs(x.worst.diff), 1)} · ${x.worst.case || "rotor"} · ${x.worst.section}` : "–"), text: true, cls: () => "wrapc" },
          { key: "b", label: "Basis of the tolerance", get: (x) => x.basis, text: true, cls: () => "wrapc" }]}
        foot={<span>Click a quantity to chart it; change the tolerances under Comparison tolerances. {(vc.notes ?? []).join(". ")}.</span>} />
      {cr.length > 0 && <ChartFrame testid="ac-vendor-chart" title={`Deviation from the vendor · ${q.item}`} sub={`CentriForge − vendor, ${q.kind === "pct" ? "% of the vendor value" : q.kind === "K" ? "K" : "points"} · cases numbered as listed below`}
        height={320} legend={[...secs.map((sx, i) => ({ label: sx, color: SERIES[i % SERIES.length], kind: "point" as const })), { label: `Tolerance ±${fmt(tl, 1)}`, color: SERIES[3], kind: "dash" as const }]}
        readout={(p: PlotNear) => { const x = cr.filter((r) => r.section === secs[p.i])[p.j]; return x ? <Readout title={`${x.case || "rotor"} · ${x.section}`}
          rows={[["CentriForge", dp(x.ours, x.unit), x.unit], ["Vendor", dp(x.vendor, x.unit), x.unit], ["Deviation", fmt(x.diff, 1), pts(x)]]} /> : null; }}
        data={[...secs.map((sx, i) => { const xs = cr.filter((r) => r.section === sx); return { x: xs.map((r) => cases.indexOf(`${r.bundle} · ${r.case || "rotor"}`) + 1), y: xs.map((r) => r.diff),
          mode: "markers", name: sx, marker: { color: SERIES[i % SERIES.length], size: 8 } }; }),
          { x: [0.5, cases.length + 0.5], y: [tl, tl], mode: "lines", name: "+tol", line: { color: SERIES[3], width: 1.4, dash: "dash" } },
          { x: [0.5, cases.length + 0.5], y: [-tl, -tl], mode: "lines", name: "-tol", line: { color: SERIES[3], width: 1.4, dash: "dash" } },
          { x: [0.5, cases.length + 0.5], y: [0, 0], mode: "lines", name: "zero", line: { color: SERIES[7], width: 0.8 } }]}
        layout={{ xaxis: { title: "Case number" }, yaxis: { title: `Deviation [${q.kind === "pct" ? "%" : q.kind === "K" ? "K" : "points"}]` } }} />}
      {cr.length > 0 && <KNote>{cases.map((k, i) => <span key={k} style={{ marginRight: 12 }}><b>{i + 1}</b> {k}</span>)}</KNote>}
      <ResultTable testid="ac-vendor" title={`CentriForge vs vendor · ${where}`} sub={onlyDiff ? "only differences beyond the tolerance" : `${vShown.length} values`} rows={shown}
        mark={(x) => markOf(x.status)} csvName="vendor_comparison"
        cols={[{ key: "b", label: "Bundle", get: (x) => x.bundle, text: true }, { key: "se", label: "Section", get: (x) => x.section, text: true },
          { key: "c", label: "Case", get: (x) => x.case || "–", text: true }, { key: "i", label: "Quantity", get: (x) => x.item, text: true },
          { key: "o", label: "CentriForge", get: (x) => `${dp(x.ours, x.unit)} ${x.unit}`, text: false }, { key: "v", label: "Vendor", get: (x) => `${dp(x.vendor, x.unit)} ${x.unit}`, text: false },
          { key: "d", label: "Deviation", get: (x) => (x.diff == null ? "–" : `${x.diff >= 0 ? "+" : "−"}${fmt(Math.abs(x.diff), 1)} ${pts(x)}`), text: false },
          { key: "l", label: "Tolerance", get: (x) => `±${fmt(x.limit, 1)} ${pts(x)}`, text: false },
          { key: "s", label: "Status", get: (x) => (x.status === "pass" ? "within" : x.status === "review" ? "not compared" : "beyond"), text: true },
          { key: "n", label: "Note", get: (x) => (x.source === "datasheet" ? "datasheet line" : x.status === "review" || x.section === "Rotor" ? x.basis : ""), text: true, cls: () => "wrapc" }]}
        foot={<span>Deviation = CentriForge minus vendor. Critical speeds come from the detailed analysis of the active bundle
          {detRot ? ` (${allBundles.find((b) => b.bundle_index === detRot.bundle_index)?.bundle ?? ""}: our lateral criticals ${(detRot.criticals_rpm ?? []).map((v: number) => fmt(v, 0)).join(", ") || "none"} rpm)` : ": run the analysis with the bundle analysis on to compare them"}.
          {detRot?.seal_case?.text ? ` Lateral analysis: ${detRot.seal_case.text}.` : ""}</span>} />
      {(vc.bundles ?? []).filter((b: Json) => b.surge_anchor?.length && (vBundle === "" || String(b.bundle_index) === vBundle)).map((b: Json) =>
        <KNote key={b.bundle}><b>Surge line, {b.bundle}:</b> {b.surge_anchor.map((a: Json) => `${a.section}: ${a.cases} cases anchored on the vendor's surge points, scale ${fmt(a.min, 3)}–${fmt(a.max, 3)} (map: median ${fmt(a.scale, 3)}); other cases ${a.fit?.text ?? "median"}`).join(" · ")}.
          Each case runs on its own surge line, through the vendor's surge point on our speed line for the vendor's operating point.</KNote>)}
    </div>;
  };

  const body = () => {
    if (tab === "report") return <div className="kscroll"><Panel title="Performance report of all cases" sub="Word, PDF, Excel">
      <p style={{ margin: 0 }}>The machine of each section, a table of every case, the maps with the operating points, the vendor comparison, the checks and the
        performance datasheet of every case. The cases are run again from the current inputs so the report matches them.</p>
      <ReportButtons project={c.project} /></Panel></div>;
    const right = tab === "curves" ? curves() : tab === "vendor" ? vendor()
      : tab === "checks" ? (checks.length ? <>
        {allBundles.length > 1 && <div style={{ maxWidth: 420 }}><Field label="Bundle" value={chkBundle} options={[["", "Every bundle"], ...allBundles.map((x) => [String(x.bundle_index), x.bundle] as [string, string])]}
          onChange={(v) => setChkBundle(String(v))} /></div>}
        <ResultTable testid="ac-checks" title={`Checks · ${chkBundle === "" ? "all bundles" : allBundles.find((x) => String(x.bundle_index) === chkBundle)?.bundle ?? ""}`}
          rows={bySeverity(chkBundle === "" ? checks : checks.filter((k) => String(k.bundle_index) === chkBundle))} cols={checkCols} mark={(i) => markOf(i.status)} csvName="all_cases_checks" /></>
        : <KNote kind="ok">No checks: every case ran and agrees with the vendor values within the limits.</KNote>) : results();
    return <SplitLayout page="allcases" left={inputs} right={<>{ra.err && <KNote kind="err">{ra.err}</KNote>}{right}</>} />;
  };
  return (
    <KitPage id="allcases">
      {header}
      <CheckBar items={runChecks(checks)} onShow={() => { setTab("checks"); return true; }} empty="No checks: every case ran and agrees with the vendor values within the limits." />
      {body()}
    </KitPage>
  );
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
  const tabs = [{ id: "sheet", label: "Datasheet" }, { id: "export", label: "Export" }];
  const [tab, setTab] = usePageTab("datasheet", tabs);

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

  const sheetChecks: Json[] = sheet?.checks ?? [];
  const nAtt = sheetChecks.filter((k) => k.status === "attention").length, nFail = sheetChecks.filter((k) => k.status === "fail").length;
  const header = <PageHeader crumb={["Aero"]} title="Performance datasheet" help="datasheet" tabs={ra.has ? tabs.map((t) => (t.id === "sheet" ? { ...t, n: nAtt + nFail || "" } : t)) : undefined}
    tab={tab} onTab={setTab} tools={ra.busy ? <KBusy text="Running all cases…" /> : loading ? <KBusy text="Updating…" /> : undefined}
    runLabel={ra.has ? "Run all cases again" : null} onRun={ra.run} />;
  if (!ra.has) return <NoBook c={c} id="datasheet" title="The performance datasheet" header={header} />;
  if (!res || !s) {
    return <KitPage id="datasheet">{header}<CheckBar items={[]} empty="The datasheet checks appear once every case has run." /><div className="kscroll">
      {ra.err && <KNote kind="err">{ra.err}</KNote>}
      {ra.busy ? <Skeleton caption="Running every case of every section for the datasheet… (usually 5 to 15 s)" />
        : <EmptyState title={res ? "No case could be run" : "Run all cases"} text={res ? "No case of the case book could be run: check the missing values on All cases."
          : "Run all cases to fill the CentriForge column of the datasheet."} actions={<button className="kbtn pri" onClick={ra.run}>▶ RUN ALL CASES</button>} />}</div></KitPage>;
  }

  const us = ds.units === "US";
  const vendors: string[] = ds.vendors.length ? ds.vendors : (sheet?.vendors ?? []);
  const current = !!sheet && sheet.bundle === s.bundle && sheet.section === s.section && (!caseOk || sheet.case === caseOk);
  const lines: Json[] = sheet?.lines ?? [];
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

  const inputs = (
    <InputsPanel page="datasheet">
      <Fold id="case" title="Case" help="c1-ds-case" meta={<span>{s.cases.length} case{s.cases.length === 1 ? "" : "s"}</span>}>
        <Field label="Bundle and section" value={String(si)} options={sections.map((x, i) => [String(i), secLabel(x)])} onChange={(v) => setSec(Number(v))} />
        <Field label="Case" value={caseOk || s.cases[0]?.case} options={s.cases.map((r: Json) => [r.case, caseLabel(r)])} onChange={(v) => setKase(String(v))} />
        {sheet?.machine_from && <p className="kc1-txt">Machine sized on <b>{sheet.machine_from}</b>.</p>}
      </Fold>
      <Fold id="vendors" title="Vendors" help="c1-ds-vendors" meta={<span>{vendors.length} of 4</span>}>
        {vendors.map((v, j) => <Field key={j} label={`Vendor ${j + 1}`} value={v} kind="text" wide onChange={(t) => renameVendor(j, String(t))}
          hint={<>{filled[j] ?? 0} of {lines.length} lines filled · <button className="klnk" title={`Remove ${v}`} aria-label={`Remove ${v || `vendor ${j + 1}`}`} onClick={() => removeVendor(j)}>remove</button></>} />)}
        {!vendors.length && <p>Add a vendor column to type the vendor's offer next to CentriForge.</p>}
        <KActs><button className="kbtn" disabled={vendors.length >= 4} onClick={addVendor}>+ ADD VENDOR</button></KActs>
      </Fold>
      <Fold id="lines" title="Lines" help="c1-ds-lines" meta={<span>{ds.custom.length} added · {ds.hidden.length} hidden</span>}>
        <Field label="New line" value={add.label} kind="text" wide placeholder="e.g. Noise at 1 m" onChange={(t) => setAdd({ ...add, label: String(t) })} />
        <Field label="Unit (SI)" value={add.unit} kind="text" wide placeholder={SI_UNITS.slice(1, 6).join(", ")} onChange={(t) => setAdd({ ...add, unit: String(t) })} />
        <Field label="Group" value={add.group} kind="select" options={groups.map((g) => [g, g])} onChange={(t) => setAdd({ ...add, group: String(t) })} />
        <KActs><button className="kbtn" disabled={!add.label.trim()} onClick={addLine}>+ ADD LINE</button></KActs>
        {ds.hidden.length > 0 && <><div className="kfsub">Hidden lines</div><div className="kc1-chips">{ds.hidden.map((k: string) =>
          <button key={k} onClick={() => unhide(k)} title={`Show ${STD[k] ?? k} again`}>Show {STD[k] ?? k}</button>)}</div></>}
      </Fold>
    </InputsPanel>
  );

  const table = (
    <KBox testid="ds-table" title={sheet?.case ?? "Datasheet"} sub={`${secLabel(s)}${sheet?.machine_from ? ` · machine sized on ${sheet.machine_from}` : ""}`}
      tools={loading ? <KBusy text="Updating…" /> : undefined}
      foot={<><span>Type vendor values in the units shown ({us ? "US: they are stored in SI" : "SI"}); text such as “later” or “n/a” is kept as typed.
        Specified comes from the case book, CentriForge from the run of all cases. A tinted cell differs from CentriForge by more than the check limit.
        The first vendor column starts with the vendor values read from the client datasheet. Lines added here are the same for every case.</span>
        <span>CentriForge layout – covers the data of the API 617 datasheet; it is not the API form.</span></>}>
      {!sheet ? <Skeleton caption="Building the datasheet…" rows={8} /> : <table className="krt">
        <thead><tr><th className="q">Line</th><th className="l">Unit</th><th>Specified</th><th>CentriForge</th>
          {vendors.map((v, j) => <th key={j}>{v || `Vendor ${j + 1}`}</th>)}<th /></tr></thead>
        {byGroup.map(([g, ls]) => <tbody key={g}>
          <tr className="grp"><th colSpan={5 + vendors.length}>{g}</th></tr>
          {ls.map((ln) => <tr key={ln.key} className={ln.custom ? "ds-custom" : ""}>
            <th scope="row" className="q">{ln.label}</th>
            <td className="l mut">{unitOf(ln) || "–"}</td>
            <td>{toShow(ln.specified, ln)}</td>
            <td className="ds-ours">{ln.custom ? <span className="mut">–</span> : toShow(ln.ours, ln)}</td>
            {vendors.map((v, j) => <td key={j} className={tint(ln, v)} title={hitText(ln, v)}>
              <VendorCell value={cellText(ln, j)} disabled={!current} label={`${v || `Vendor ${j + 1}`} ${ln.label}${unitOf(ln) ? ` ${unitOf(ln)}` : ""}`}
                onChange={(t) => setCell(ln, j, t)} />
              {tint(ln, v) && <span className={`ds-flag ${tint(ln, v) === "ds-fail" ? "fail" : "attention"}`}>{tint(ln, v) === "ds-fail" ? "fail" : "check"}</span>}</td>)}
            <td className="l">{ln.custom
              ? <button className="kbtn" title={`Remove line ${ln.label}`} aria-label={`Remove line ${ln.label}`} onClick={() => removeLine(ln.key)}>REMOVE</button>
              : <button className="klnk" title={`Hide ${ln.label}`} aria-label={`Hide line ${ln.label}`} onClick={() => hide(ln.key)}>Hide</button>}</td>
          </tr>)}
        </tbody>)}
      </table>}
    </KBox>
  );

  const right = <>
    {ra.err && <KNote kind="err">{ra.err}</KNote>}{err && <KNote kind="err">{err}</KNote>}
    <KpiStrip items={[{ label: "Vendors", value: String(vendors.length), sub: vendors.length ? vendors.join(", ") : "none yet", calc: "" },
      ...vendors.map((v, j) => ({ label: `Lines filled · ${v || `Vendor ${j + 1}`}`, value: `${filled[j]} / ${lines.length}`, calc: "" })),
      { label: "Checks needing attention", value: String(nAtt), state: nAtt ? "att" as const : "ok" as const, calc: "" },
      { label: "Checks failed", value: String(nFail), state: nFail ? "fail" as const : "ok" as const, calc: "" }]} />
    {table}
    {sheetChecks.length ? <ResultTable testid="ds-checks" title={`Checks · ${sheet?.case ?? ""}`} rows={bySeverity(sheetChecks)} mark={(k) => markOf(k.status)} csvName="datasheet_checks"
      cols={[{ key: "t", label: "Check", get: (k) => k.text, text: true, cls: () => "wrapc" }, { key: "v", label: "Vendor", get: (k) => k.vendor || "–", text: true }]} />
      : sheet ? <KNote kind="ok">No checks for this case.</KNote> : null}
  </>;
  return (
    <KitPage id="datasheet">
      {header}
      <CheckBar items={sheetChecks.map((k) => ({ status: k.status, check: [k.vendor, k.line].filter(Boolean).join(" · ") || "Datasheet", value: k.text, criterion: "CentriForge within the check limit", reference: "Performance datasheet" }))}
        empty={sheet ? "No checks for this case." : "Building the datasheet…"} />
      {tab === "export" ? <div className="kscroll"><Panel title="Export the datasheet" sub="Word, PDF, Excel">
        <p style={{ margin: 0 }}>The report contains the datasheet of every case, with the vendor columns typed here, together with the results of all cases.</p>
        <ReportButtons project={c.project} /></Panel></div>
        : <SplitLayout page="datasheet" left={inputs} right={right} />}
    </KitPage>
  );
}
