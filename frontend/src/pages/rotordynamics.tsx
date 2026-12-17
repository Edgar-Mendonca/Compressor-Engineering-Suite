// 0.7.3: Lateral analysis and Torsional train (views Lateral and Torsional, under Dynamics) on the page kit, like mock-up 02-rotordynamics:
// inputs left (cases, speeds, rotor, bearings), the API 617-2022 lateral / stability and API 617 / 684 / 671 torsional results right.
import { useState, type ReactNode } from "react";
import { fmt, type Json } from "../api";
import { Register } from "../components/Calc";
import { safeName, saveFrom } from "../files";
import { RotorModel } from "../components/RotorModel";
import { TrainModel } from "../components/TrainModel";
import { CheckBar, colsOf, EmptyState, Field, Fold, foldMeta, InputsPanel, KitPage, KpiStrip, PageHeader, Panel, ResultTable, Seg, Skeleton, SplitLayout,
  usePageTab, type KItem, type Mark } from "../kit/kit";
import { SchemaFields } from "../kit/schema";
import { MODULES } from "../modules";
import { cas, sub, checksFor, type Ctx } from "./common";
import { Chart, ChecksTable, HowTab, ncol, passMark, pc, pfw, tcol, vlabels, vline } from "./kc2";

const REPORT_NOTE = "Report layout: cover and summary, contents, references and assumptions, data, results per bearing case, conclusion, appendices, " +
  "legend and sign-off (document data on the test pages' Tags & glossary tab).";

/** Download buttons for the lateral / stability / torsional analysis reports (full-level run on the server). */
function RDReports({ c, kinds }: { c: Ctx; kinds: [string, string][] }) {
  const [busy, setBusy] = useState("");
  return <>{kinds.map(([k, l]) => <button key={k} className="kbtn" disabled={!!busy || !c.results} title={REPORT_NOTE}
    onClick={async () => { setBusy(k); try { await saveFrom(`/api/${k}/analysis-report.pdf`, { project: c.project, casing: c.casing ?? 0 }, `${safeName(c.project.name)}_${k}_analysis.pdf`); } finally { setBusy(""); } }}>
    <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M6 1v7M3 4l3-3 3 3M1.5 8v2.5h9V8" stroke="currentColor" fill="none" strokeWidth="1.2" /></svg>
    {busy === k ? "BUILDING…" : l}</button>)}</>;
}
function Casings({ c }: { c: Ctx }) {
  const casings: Json[] = c.results?.casings ?? [];
  return casings.length > 1 ? <Seg value={String(c.casing)} items={casings.map((x, i) => [String(i), x.label ?? `Casing ${i + 1}`] as [string, string])} onChange={(v) => c.setCasing(Number(v))} label="Casing" /> : null;
}

const checksOf = (id: string) => MODULES.find((m) => m.id === id)?.checks ?? [];
const st = (ok: boolean | null | undefined): KItem["state"] => (ok == null ? undefined : ok ? "ok" : "fail");
const Note = ({ children }: { children: ReactNode }) => <p className="muted" style={{ margin: 0, fontSize: 11.5, lineHeight: 1.45 }}>{children}</p>;
const Dark = ({ children }: { children: ReactNode }) => <div className="darkable">{children}</div>;
/** Text of a 0.6 header ("Speed rpm") as a kit column via colsOf. */
const cols = colsOf;

// ------------------------------------------------------------------ lateral
export function LateralPage(c: Ctx) {
  const k = cas(c);
  const [stab, setStab] = useState("level1");
  const [bc, setBc] = useState(0);
  const [ucase, setUcase] = useState(0);
  const [brg, setBrg] = useState(0);
  const checks = checksFor(c.results, checksOf("lateral"));
  const tabs = [{ id: "campbell", label: "Campbell & modes" }, { id: "response", label: "Unbalance response" }, { id: "margins", label: "Separation margins" },
    { id: "stability", label: "Stability" }, { id: "model", label: "Rotor & bearings" }, { id: "checks", label: "Checks", n: checks.length || "" }, { id: "how", label: "How it is calculated" }];
  const [tab, setTab] = usePageTab("lateral", tabs);
  const header = <PageHeader crumb={["Dynamics"]} title="Lateral analysis" help="c2-lateral" tabs={tabs} tab={tab} onTab={setTab}
    tools={<><Casings c={c} /><RDReports c={c} kinds={[["lateral", "LATERAL PDF"], ["stability", "STABILITY PDF"]]} /></>} />;
  const brgFold = <Fold id="brg" title="Bearings" help="c2-brg-in" meta={<span>also on Bearings</span>}>
    <SchemaFields schema={c.schema} def="BearingDesign" value={c.project.bearings} onChange={(v) => sub(c, "bearings", v)}
      only={["journal_type", "length_to_diameter", "radial_clearance_ratio", "pads", "preload", "pivot_offset", "oil_supply_temperature_c", "clearance_tolerance_fraction",
        "oil_supply_tolerance_c", "lateral_cases", "support_model", "support_stiffness_n_m", "support_mass_kg", "support_damping_n_s_m", "include_seals_in_lateral"]} />
  </Fold>;
  const lat = k?.lateral;
  if (!k || !lat?.campbell) return <KitPage id="lateral">{header}<CheckBar items={checks} />
    <SplitLayout page="lateral" left={<InputsPanel page="lateral">{brgFold}</InputsPanel>} right={c.running ? <Skeleton caption="Running the analysis · lateral and stability" />
      : <EmptyState text={k ? "The lateral analysis is not available for this run level: run the full analysis." : "This page shows the Campbell diagram, unbalance response, separation margins and the stability of the rotor once the analysis has run."} />} /></KitPage>;
  const sp = lat.speeds;
  const camp = lat.campbell;
  const cases: Json[] = lat.bearing_cases ?? [];
  const bcase = cases[Math.min(bc, cases.length - 1)];
  const ucs: Json[] = bcase?.unbalance ?? [];
  const uc = ucs[Math.min(ucase, ucs.length - 1)];
  const stb = lat.stability;
  const s2 = lat.stability_api617;
  const z = lat.z_m as number[];
  const vlines = [sp.min_rpm, sp.mcs_rpm, sp.trip_rpm].map((v: number) => vline(v));
  const brgLines = k.rotor.bearing_z_m.map((zb: number) => vline(zb, pc(5)));
  const pts = (kind: string, damped: boolean) => {
    const x: number[] = [];
    const y: number[] = [];
    camp.speeds_rpm.forEach((s: number, i: number) => camp.modes[i].forEach((m: Json) => {
      if ((m.whirl === kind || (kind === "backward" && m.whirl === "mixed")) && (m.logdec > 1) === damped) { x.push(s); y.push(m.freq_hz * 60); }
    }));
    return { x, y };
  };
  const dmin = s2?.level2?.length ? Math.min(...s2.level2.map((r: Json) => r.delta_f)) : null;
  const campMax = Math.max(...camp.speeds_rpm) * 2;
  const crit: Json[] = cases.flatMap((x) => x.unbalance.flatMap((u: Json) => u.criticals.map((p: Json) => ({ ...p, case: u.case, bcase: x.label }))));
  const kpis = <KpiStrip items={[
    { label: "First critical, rigid supports", value: stb.first_critical_rigid_rpm, unit: "rpm", nd: 0, sub: "FCSR", calc: "First critical speed on rigid supports (rpm)" },
    { label: "Critical speed ratio", value: stb.critical_speed_ratio, nd: 2, sub: "CSR = MCS / FCSR" },
    s2 ? { label: "Total cross-coupling", value: s2.qa_total_kn_mm, unit: "kN/mm", nd: 2, sub: "QA = Σ qA", calc: "Total cross-coupling (kN/mm)" }
      : { label: "Total cross-coupling", value: stb.qa_n_m / 1e6, unit: "MN/m", nd: 2, sub: "QA", calc: "Total cross-coupling (MN/m)" },
    { label: "Lowest final log decrement", value: dmin ?? "–", nd: 3, sub: s2 ? `Level II, limit > ${s2.logdec_min_api}` : "Level II not run", state: dmin == null ? undefined : st(dmin > s2.logdec_min_api) },
    { label: "Vibration limit", value: lat.amplitude_limit_um, unit: "µm", nd: 1, sub: "Avl pk-pk, running test" },
    { label: "Overall result", value: lat.conclusion ? (lat.conclusion.pass ? "Pass" : "Review") : "–", sub: "API 617-2022 lateral checks",
      state: lat.conclusion ? (lat.conclusion.pass ? "ok" : "att") : undefined }]} />;

  const inputs = <InputsPanel page="lateral">
    <Fold id="cases" title="Cases" help="c2-lat-case" meta={<span>{cases.length} bearing cases</span>}>
      {cases.length ? <Field label="Bearing case" value={String(Math.min(bc, cases.length - 1))} options={cases.map((x, i) => [String(i), `${x.label} (oil ${fmt(x.oil_inlet_c, 1)} °C)`])} onChange={(v) => setBc(Number(v))} />
        : <p>The API 617-2022 bearing cases are not available for this run.</p>}
      {ucs.length > 0 && <Field label="Unbalance case" value={String(Math.min(ucase, ucs.length - 1))} options={ucs.map((u, i) => [String(i), `Case ${u.case}: ${u.label}`])} onChange={(v) => setUcase(Number(v))} />}
      {bcase && <Field label="Bearing stiffness at MCS" sym="K" value={bcase.k_at_mcs_n_m / 1e6} unit="MN/m" nd={0} calc hint={bcase.label} />}
    </Fold>
    <Fold id="speeds" title="Speeds" help="c2-lat-speeds" meta={<span>linked</span>}>
      <Field label="Min. operating" sym={<>N<sub>ma</sub></>} value={sp.min_rpm} unit="rpm" nd={0} calc hint="Design basis" />
      {sp.rated_rpm != null && <Field label="Rated" sym={<>N<sub>r</sub></>} value={sp.rated_rpm} unit="rpm" nd={0} calc />}
      <Field label="MCS" sym={<>N<sub>mc</sub></>} value={sp.mcs_rpm} unit="rpm" nd={0} calc hint="Maximum continuous" />
      <Field label="Trip" value={sp.trip_rpm} unit="rpm" nd={0} calc />
    </Fold>
    <Fold id="rotor" title="Rotor" help="c2-lat-rotor" meta={<span>from Rotor</span>}>
      <Field label="Rotor mass" sym="m" value={lat.mass_properties.mass_kg} unit="kg" nd={1} calc hint="From the rotor model" />
      <Field label="Rotor length" value={lat.mass_properties.length_m * 1e3} unit="mm" nd={0} calc />
      <Field label="Bearing span" sym="L" value={k.rotor.bearing_span_m * 1e3} unit="mm" nd={0} calc hint="Centre to centre" />
      {Object.entries(lat.bearing_static_loads_n).map(([l, v]) => <Field key={l} label={`Static load ${l}`} value={v} unit="N" nd={0} calc />)}
    </Fold>
    {brgFold}
    <Fold id="seals" title="Seal coefficients" open={false} help="k-seal" meta={<span>from Seals</span>}>
      <SchemaFields schema={c.schema} def="SealDesign" value={c.project.seals} onChange={(v) => sub(c, "seals", v)} only={["pre_swirl_ratio", "swirl_brakes", "balance_piston_swirl_brake", "labyrinth_clearance_tolerance_mm", "seal_cross_coupling_n_m"]} />
    </Fold>
  </InputsPanel>;

  const campbell = <>
    {kpis}
    <Chart title="Campbell diagram" sub="Damped natural frequencies; forward modes crossing 1X are the expected critical speeds" height={400} testid="lat-campbell" data={[
      { ...pts("forward", false), name: "Forward whirl", mode: "markers", marker: { color: pc(0), size: 6 } },
      { ...pts("backward", false), name: "Backward whirl", mode: "markers", marker: { color: pc(5), size: 6, symbol: "square" } },
      { ...pts("forward", true), name: "Forward, well damped (δ > 1)", mode: "markers", marker: { color: pc(0), size: 5, opacity: 0.25 } },
      { x: camp.speeds_rpm, y: camp.speeds_rpm, name: "1X running speed", mode: "lines", line: { color: pc(3) } }]}
      layout={{ xaxis: { title: "Rotor speed N [rpm]" }, yaxis: { title: "Damped natural frequency [cpm]", range: [0, campMax] }, shapes: vlines,
        annotations: vlabels([[sp.min_rpm, "min"], [sp.mcs_rpm, "MCS"], [sp.trip_rpm, "trip"]], campMax * 0.96) }} />
    {bcase && <>
      <Chart title="Undamped critical speed map" sub={bcase.label} height={340} data={[...[0, 1, 2, 3].map((j) => ({ x: lat.undamped_critical_map.k_n_m,
          y: lat.undamped_critical_map.critical_speeds_rpm.map((r: number[]) => r[j]), name: `Mode ${j + 1}`, mode: "lines", line: { color: pc(j) } })),
          ...(["kxx", "kyy"] as const).map((kk, i) => ({ x: bcase.stiffness_curve[kk], y: bcase.stiffness_curve.speeds_rpm, name: kk === "kxx" ? "Kxx" : "Kyy",
            mode: "lines+markers", line: { color: pc(6), dash: i ? "dash" : "solid" }, marker: { color: pc(6) } }))]}
          layout={{ xaxis: { title: "Bearing stiffness K [N/m]", type: "log" }, yaxis: { title: "Speed N [rpm]", type: "log" },
            shapes: [sp.mcs_rpm, sp.min_rpm].map((v: number) => ({ type: "line", xref: "paper", x0: 0, x1: 1, y0: v, y1: v, line: { color: pc(2), dash: "dot" } })) }} />
        <Chart title="Undamped mode shapes" sub={`K = ${fmt(bcase.k_at_mcs_n_m / 1e6, 0)} MN/m at MCS`} height={340}
          data={bcase.undamped_modes.map((m: Json, j: number) => ({ x: z, y: m.shape, name: `Mode ${j + 1}: ${fmt(m.freq_rpm, 0)} rpm`, mode: "lines", line: { color: pc(j) } }))}
          layout={{ xaxis: { title: "Axial position z [m]" }, yaxis: { title: "Normalised deflection [–]" }, shapes: brgLines }} />
      <ResultTable title="Undamped critical speeds" sub={bcase.label} rows={bcase.undamped_criticals}
        cols={cols([["Mode", (r) => String(r.mode)], ["Speed at Kxx (rpm)", (r) => r.kxx_rpm ?? "–", 0], ["Speed at Kyy (rpm)", (r) => r.kyy_rpm ?? "–", 0]])} />
      <Panel title="Undamped mode shapes on the rotor model" sub={`${bcase.label} · animated; open circles are nodal points, dashed the opposite half-cycle`}>
        <Dark><div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))", gap: 8 }}>{bcase.undamped_modes.map((m: Json, j: number) =>
          <RotorModel key={j} rotor={k.rotor} z={z} h={190} labels={false} modes={[{ shape: m.shape, label: `Mode ${j + 1}: ${fmt(m.freq_rpm, 0)} rpm`, color: pc(j) }]} />)}</div></Dark>
      </Panel>
    </>}
  </>;

  const response = !uc ? <EmptyState title="No unbalance response" text="The API 617-2022 bearing cases are not available for this run." actions={<span />} /> : <>
    <div className="krow">
      <Chart title="Unbalance response · amplitude" sub={`${bcase.label}, case ${uc.case}: ${uc.label}`} height={320} testid="lat-bode"
        data={Object.entries(uc.bode).map(([l, d]: [string, Json], i) => ({ x: uc.speeds_rpm, y: d.amp_pp_um, name: l, mode: "lines", line: { color: pc(i) } }))}
        layout={{ xaxis: { title: "Rotor speed N [rpm]" }, yaxis: { title: "Amplitude [µm pk-pk]" }, shapes: vlines }} />
      <Chart title="Phase" sub="At the bearing probes" height={320}
        data={Object.entries(uc.bode).map(([l, d]: [string, Json], i) => ({ x: uc.speeds_rpm, y: d.phase_deg, name: l, mode: "lines", line: { color: pc(i) } }))}
        layout={{ xaxis: { title: "Rotor speed N [rpm]" }, yaxis: { title: "Phase [°]", range: [-180, 180] }, shapes: vlines,
          annotations: vlabels([[sp.min_rpm, "min"], [sp.mcs_rpm, "MCS"], [sp.trip_rpm, "trip"]], 170) }} />
    </div>
    <ResultTable title={`Unbalance applied, case ${uc.case}`} sub={`${uc.label} (API 617-2022 6.8.2.7)`} rows={uc.unbalances}
      cols={cols([["Node", (r) => String(r.node)], ["Axial position z mm", (r) => r.z * 1e3, 0], ["Station mass W kg", (r) => r.W_kg, 1],
        ["Unbalance g·mm", (r) => r.g_mm, 1], ["Phase °", (r) => r.phase_deg, 0], ["Basis", (r) => r.basis]])}
      foot={<span>Ur = 6350 W / Nmc g·mm (3937 above 25 000 rpm), Ua = 2 Ur; coupling unbalance = 2 × max(63 500 W / Nmc, 12.7 W, 72) with W the coupling-half mass.</span>} />
    <Chart title="Deflected shapes" sub={`Case ${uc.case} · at each critical speed and at MCS`} height={300}
      data={uc.deflected_shapes.map((d: Json, i: number) => ({ x: z, y: d.shape_um, name: `${d.label === "Nmc" ? "MCS" : "Critical"} ${fmt(d.speed_rpm, 0)} rpm`, mode: "lines", line: { color: pc(i) } }))}
      layout={{ xaxis: { title: "Axial position z [m]" }, yaxis: { title: "Response major semi-axis [µm]" }, shapes: brgLines }} />
    <Panel title="Deflected shapes on the rotor model" sub={`Case ${uc.case}`}>
      <Dark><RotorModel rotor={k.rotor} z={z} h={230} modes={uc.deflected_shapes.map((d: Json, i: number) => ({ shape: d.shape_um, label: `${d.label === "Nmc" ? "MCS" : "Critical"} ${fmt(d.speed_rpm, 0)} rpm`, color: pc(i) }))} /></Dark>
    </Panel>
  </>;

  const margins = <>
    <ResultTable title="Separation margins" sub="Every bearing and unbalance case · API 617-2022 amplification factor and separation margin" testid="lat-sm"
      rows={crit} mark={passMark("pass")} sel={(p) => p.bcase === bcase?.label && p.case === uc?.case}
      cols={[tcol("b", "Bearing case", (p) => p.bcase), tcol("c", "Case", (p) => String(p.case)), tcol("l", "Location", (p) => p.location),
        ncol("n", "Critical speed", (p) => p.speed_rpm, "rpm", 0, { sym: "Nc", calc: "Critical speed (rpm)" }), ncol("af", "Amplification factor", (p) => p.af ?? "N/A", "-", 2, { sym: "AF" }),
        ncol("sm", "SM actual", (p) => p.sm_actual_pct, "%", 2, { calc: "Separation margin (%)" }), ncol("smr", "SM required", (p) => p.sm_required_pct ?? "not required", "%", 2),
        tcol("r", "Result", (p) => pfw(p.pass))]} />
    {uc && <div className="krow">
      <ResultTable title="Close clearances" sub={`Largest response ${fmt(uc.amax_um, 2)} µm · Avl ${fmt(uc.avl_um, 1)} µm · Scc ${fmt(uc.scc, 2)}`} rows={uc.clearance}
        mark={(s) => (s.qualified ? "ok" : "fail")}
        cols={[tcol("s", "Station", (s) => s.label), tcol("n", "Node", (s) => String(s.node)), ncol("ap", "Largest response", (s) => s.ap_um, "µm", 2, { sym: "Ap" }),
          ncol("sc", "Scaled", (s) => s.corrected_um, "µm", 2, { sym: "Scc·Ap" }), ncol("l", "Clearance limit", (s) => s.limit_um, "µm", 1),
          tcol("r", "Result", (s) => (s.qualified ? "qualified" : "not qualified"))]}
        foot={<span>Clearance limit = 75 % of the minimum diametral running clearance. Scc = min(6, Avl / Amax), Amax = largest probe response over Nma–Nmc, Avl = 25.4 √(12000 / Nmc) µm capped at 25.4 µm.</span>} />
      <Chart title="Scaled amplitude against 75 % of clearance" sub={`${bcase.label}, case ${uc.case}`} height={300}
        data={[{ x: uc.clearance.map((s: Json) => s.z_m), y: uc.clearance.map((s: Json) => s.corrected_um), name: "Scc × Ap", mode: "markers", marker: { color: pc(0), size: 8 } },
          { x: uc.clearance.map((s: Json) => s.z_m), y: uc.clearance.map((s: Json) => s.limit_um), name: "75 % of minimum clearance", mode: "markers", marker: { color: pc(1), size: 8, symbol: "square" } }]}
        layout={{ xaxis: { title: "Axial position z [m]" }, yaxis: { title: "Amplitude [µm pk-pk]" } }} />
    </div>}
  </>;

  const fwd = (lat.modes_at_mcs ?? []).find((q: Json) => q.shape && q.whirl !== "backward");
  const stability = !s2 ? <EmptyState title="No stability analysis" text="The API 617-2022 stability analysis is not available for this run." actions={<span />} /> : <>
    <div style={{ display: "flex", gap: 10, alignItems: "center" }}><Seg value={stab} items={[["level1", "Level I screening"], ["level2", "Level II final log decrement"]]} onChange={setStab} label="Stability level" />
      <Note>{stab === "level1" ? "Margin between the cross-coupling that would destabilise the rotor (Q0) and the aerodynamic cross-coupling expected (QA)."
        : "Final log decrement of the first forward mode with bearings, eye seals and balance-piston seal: a positive damping margin proves stability."}</Note></div>
    {stab === "level1" ? <>
      <KpiStrip items={[{ label: "Total cross-coupling", value: s2.qa_total_kn_mm, unit: "kN/mm", nd: 2, sub: "QA = Σ qA", calc: "Total cross-coupling (kN/mm)" },
        { label: "Average gas density", value: s2.avg_gas_density_kg_m3, unit: "kg/m³", nd: 2 }, { label: "First critical, rigid supports", value: s2.fcsr_rpm, unit: "rpm", nd: 0, sub: "FCSR" },
        { label: "Critical speed ratio", value: s2.csr, nd: 2, sub: "CSR = MCS / FCSR" }]} />
      <ResultTable title="Anticipated cross-coupling per impeller" sub="API 617-2022 6.8.4.7" rows={s2.qa_table}
        cols={cols([["Impeller", (r) => String(r.impeller)], ["Power kW", (r) => r.power_kw, 1], ["Impeller diameter Dc mm", (r) => r.dc_mm, 0],
          ["Flow-path width Hc mm", (r) => r.hc_mm, 1], ["Suction density ρs kg/m³", (r) => r.rho_s, 2], ["Discharge density ρd kg/m³", (r) => r.rho_d, 2],
          ["Impeller cross-coupling (kN/mm)", (r) => r.qa_kn_mm, 3]])}
        foot={<span>qA = HP·Bc·C / (Dc·Hc·Nr) · (ρd / ρs), Bc = 3, C = 9.55, Nr = {fmt(sp.rated_rpm, 0)} rpm; applied at mid-span.</span>} />
      <ResultTable title="Level I screening" rows={s2.level1} mark={(r) => (r.level2_required ? "att" : "ok")}
        cols={cols([["Bearing case", (r) => r.label], ["Cross-coupling for zero damping (kN/mm)", (r) => r.q0_kn_mm, 2],
          ["Total cross-coupling (kN/mm)", (r) => r.qa_kn_mm, 2], ["Stability ratio", (r) => r.q0_over_qa ?? "–", 2],
          ["Log decrement with QA", (r) => r.delta_a, 3], ["Screening region", (r) => r.region],
          ["Level II", (r) => (r.level2_required ? `required (${r.reasons.join(", ")})` : "not required")]])}
        foot={<span>Stability ratio = Q0 / QA. Level I failing only means a Level II analysis is required; Level II governs the stability verdict.</span>} />
      <div className="krow">
        <Chart title="Stability sensitivity" sub="Log decrement against applied cross-coupling" height={320}
          data={[...s2.level1.map((r: Json, i: number) => ({ x: r.sweep_kn_mm.map((p: number[]) => p[0]), y: r.sweep_kn_mm.map((p: number[]) => p[1]), name: r.label, mode: "lines+markers", line: { color: pc(i) }, marker: { color: pc(i) } })),
            { x: s2.level1.map(() => s2.qa_total_kn_mm), y: s2.level1.map((r: Json) => r.delta_a), name: "δA at QA", mode: "markers", marker: { size: 10, color: pc(3) } }]}
          layout={{ xaxis: { title: "Applied cross-coupling Q [kN/mm]" }, yaxis: { title: "Log decrement δ, first forward mode [–]" },
            shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 0, y1: 0, line: { color: "#000" } }, vline(s2.qa_total_kn_mm, pc(3))] }} />
        <Chart title="Level I screening chart" sub="Boundary digitised from the API 617 chart: verify against the licensed edition" height={320}
          data={[{ x: s2.screening_boundary.map((p: number[]) => p[0]), y: s2.screening_boundary.map((p: number[]) => p[1]), name: "Region A / B boundary", mode: "lines", line: { color: pc(6) } },
            { x: [s2.avg_gas_density_kg_m3], y: [s2.csr], name: "This rotor", mode: "markers", marker: { size: 12, color: pc(1) } }]}
          layout={{ xaxis: { title: "Average gas density ρ [kg/m³]", range: [0, Math.max(80, s2.avg_gas_density_kg_m3 * 1.3)] }, yaxis: { title: "Critical speed ratio CSR [–]", range: [1, 4] },
            annotations: [{ x: 5, y: 3.8, text: "Region B" }, { x: 5, y: 1.3, text: "Region A" }] }} />
      </div>
    </> : <>
      {fwd && <Panel title="First forward damped mode at MCS" sub={`${fmt(fwd.freq_cpm, 0)} cpm · log decrement ${fmt(fwd.logdec, 3)}`}>
        <Dark><RotorModel rotor={k.rotor} z={z} h={220} modes={[{ shape: fwd.shape, label: "Forward whirl", color: "#30a46c" }]} /></Dark></Panel>}
      <ResultTable title="Final log decrement" sub="API 617-2022 6.8.4.14" rows={s2.level2} mark={passMark("pass_api")}
        cols={cols([["Bearing case", (r) => r.label], ["δ rotor and bearings", (r) => r.delta_b, 3], ["Frequency, bearings only cpm", (r) => r.freq_b_cpm, 0],
          ["δ with seals, min seal clearance", (r) => r.delta_f_min_seal ?? "–", 3], ["Frequency, min seal clearance cpm", (r) => r.freq_f_min_seal_cpm ?? "–", 0],
          ["δ with seals, max seal clearance", (r) => r.delta_f_max_seal ?? "–", 3], ["Frequency, max seal clearance cpm", (r) => r.freq_f_max_seal_cpm ?? "–", 0],
          ["δ with seals and QA, min seal clearance", (r) => r.delta_f_qa_min_seal ?? "–", 3], [`API 617: δf > ${s2.logdec_min_api}`, (r) => pfw(r.pass_api)],
          ...(s2.logdec_min_dep != null ? [[`Owner spec: δf > ${s2.logdec_min_dep}`, (r: Json) => pfw(r.pass_dep)] as [string, (r: Json) => unknown]] : [])])} />
      {(["min", "max"] as const).filter((x) => s2.seal_coefficients[x]).map((x) =>
        <ResultTable key={x} title={`Seal dynamic coefficients, ${x} seal clearance`} sub="At MCS · one-control-volume bulk-flow estimate" rows={s2.seal_coefficients[x]}
          cols={cols([["Seal", (r) => r.label], ["Radial clearance mm", (r) => r.radial_clearance_mm, 3], ["Pre-swirl ratio", (r) => r.pre_swirl_ratio, 2],
            ["Direct stiffness K MN/m", (r) => r.K / 1e6, 3], ["Cross-coupled stiffness k MN/m", (r) => r.k / 1e6, 3],
            ["Direct damping C kN·s/m", (r) => r.C / 1e3, 3], ["Cross-coupled damping c kN·s/m", (r) => r.c / 1e3, 3]])}
          foot={<span>Swirl brakes set pre-swirl to 0; replace with vendor seal data for design.</span>} />)}
      {s2.level2[0]?.vs_speed_min_seal && <Chart title="First forward mode against speed" sub="With seals, min seal clearance" height={320}
        data={[...s2.level2.map((r: Json, i: number) => ({ x: r.vs_speed_min_seal.map((p: Json) => p.speed_rpm), y: r.vs_speed_min_seal.map((p: Json) => p.logdec), name: `δ, ${r.label}`, mode: "lines+markers", line: { color: pc(i) }, marker: { color: pc(i) } })),
          ...s2.level2.map((r: Json, i: number) => ({ x: r.vs_speed_min_seal.map((p: Json) => p.speed_rpm), y: r.vs_speed_min_seal.map((p: Json) => p.freq_cpm), name: `frequency, ${r.label}`, mode: "lines", yaxis: "y2", line: { color: pc(i), dash: "dash" } }))]}
        layout={{ xaxis: { title: "Rotor speed N [rpm]" }, yaxis: { title: "Log decrement δ [–]" }, yaxis2: { title: "Damped frequency [cpm]" }, shapes: [vline(sp.mcs_rpm)] }} />}
    </>}
  </>;

  const coefCase = cases[Math.min(bc, cases.length - 1)];
  const brgs = Object.entries(coefCase?.bearing_coefficients ?? {}) as [string, Json][];
  const [brgName, coef] = brgs[Math.min(brg, brgs.length - 1)] ?? ["", null];
  const model = <div className="kscroll">
    <Note>Rotor geometry is edited on Rotor and the bearings on Bearings; this tab shows the model the lateral analysis uses.</Note>
    <Panel title="Rotor model" sub="Sections to scale (radius exaggerated), impellers, added masses, bearings, close clearances, stations">
      <Dark><RotorModel rotor={k.rotor} z={z} cg={lat.mass_properties.cg_m} h={280} /></Dark>
      <Note>Rotor mass {fmt(lat.mass_properties.mass_kg, 1)} kg · length {fmt(lat.mass_properties.length_m * 1e3, 0)} mm · bearing span {fmt(k.rotor.bearing_span_m * 1e3, 0)} mm ·
        bearing loads {Object.entries(lat.bearing_static_loads_n).map(([l, v]) => `${l} ${fmt(v, 0)} N`).join(", ")}</Note>
    </Panel>
    <div className="krow">
      <ResultTable title="Shaft sections" rows={k.rotor.sections} max={360} cols={cols([["Section", (s) => s.label], ["Start z mm", (s) => s.z0_m * 1e3, 1], ["End z mm", (s) => s.z1_m * 1e3, 1],
        ["OD mm", (s) => s.od_m * 1e3, 1], ["ID mm", (s) => s.id_m * 1e3, 1]])} />
      <ResultTable title="Added masses" rows={k.rotor.masses} max={360} cols={cols([["Added mass", (m) => m.label], ["Position z mm", (m) => m.z_m * 1e3, 1], ["Mass kg", (m) => m.mass_kg, 2],
        ["Polar inertia Ip kg·m²", (m) => m.ip_kgm2, 3], ["Transverse inertia It kg·m²", (m) => m.it_kgm2, 3], ["Mass source", (m) => m.source ?? "–"],
        ["Inertia source", (m) => m.inertia_source ?? "–"]])} foot={<span>Stated: from the impeller data or the rotor mass table; estimated: the rule shown.</span>} />
    </div>
    {lat.supports && <ResultTable title="Bearing supports (pedestals)" sub={lat.supports.model === "rigid" ? "rigid supports" : "1-DOF mass-spring-damper in series with each oil film, reduced at the running speed"}
      rows={[["Stiffness k_s", lat.supports.k_n_m / 1e6, "MN/m", lat.supports.k_source], ["Participating mass m_s", lat.supports.m_kg, "kg", lat.supports.m_source],
        ["Damping c_s", lat.supports.c_n_s_m ? lat.supports.c_n_s_m / 1e3 : null, "kN·s/m", lat.supports.c_source], ["Structural loss factor η", lat.supports.eta, "-", lat.supports.c_n_s_m ? "-" : "estimated"]]
        .map(([q, v, u, src]) => ({ q, v, u, src }))}
      cols={[tcol("q", "Item", (x) => x.q), ncol("v", "Value", (x) => x.v, "", 3), tcol("u", "Unit", (x) => x.u), tcol("src", "Source", (x) => x.src)]}
      foot={<span>Support (pedestal) stiffness matters when it is below about 3.5 times the bearing stiffness; set it from the vendor or a housing FE model where known.</span>} />}
    {coef && <ResultTable title="Bearing coefficients" sub={`${coefCase.label} (oil inlet ${fmt(coefCase.oil_inlet_c, 1)} °C) · ${brgName}: radial clearance ${fmt(coef.geometry.radial_clearance_um, 1)} µm${coef.geometry.preload != null ? `, preload ${fmt(coef.geometry.preload, 3)}` : ""}`}
      tools={<><Seg value={String(Math.min(bc, cases.length - 1))} items={cases.map((x, i) => [String(i), x.label] as [string, string])} onChange={(v) => setBc(Number(v))} label="Bearing case" />
        <Seg value={String(Math.min(brg, brgs.length - 1))} items={brgs.map(([b], i) => [String(i), b] as [string, string])} onChange={(v) => setBrg(Number(v))} label="Bearing" /></>}
      rows={coef.rows} cols={cols([["Speed rpm", (r) => r.speed_rpm, 0], ["Kxx MN/m", (r) => r.kxx / 1e6, 1], ["Kxy MN/m", (r) => r.kxy / 1e6, 2], ["Kyx MN/m", (r) => r.kyx / 1e6, 2],
        ["Kyy MN/m", (r) => r.kyy / 1e6, 1], ["Cxx kN·s/m", (r) => r.cxx / 1e3, 1], ["Cxy kN·s/m", (r) => r.cxy / 1e3, 2], ["Cyx kN·s/m", (r) => r.cyx / 1e3, 2], ["Cyy kN·s/m", (r) => r.cyy / 1e3, 1]])} />}
  </div>;

  const checksTab = <div className="kscroll">
    {lat.conclusion && <ResultTable title="API 617-2022 lateral conclusion" sub={lat.conclusion.pass ? "all checks met" : "items need review"} rows={lat.conclusion.items} mark={passMark("pass")}
      cols={[tcol("i", "Check", (i) => i.item, { cls: () => "wrap" }), tcol("r", "Result", (i) => pfw(i.pass))]}
      foot={<span>Level I failing only means a Level II analysis is required; Level II governs the stability verdict.</span>} />}
    <ChecksTable items={checks} sub="Rotordynamics, from the verification checklist" />
  </div>;

  const split = (right: ReactNode) => <SplitLayout page="lateral" left={inputs} right={right} />;
  return (
    <KitPage id="lateral">
      <Register traces={[lat.trace]} />
      {header}
      <CheckBar items={checks} onShow={(i) => { setTab(/stab|log dec|cross/i.test(i.check) ? "stability" : /separation|amplification|clearance/i.test(i.check) ? "margins" : "checks"); return true; }} />
      {tab === "campbell" ? split(campbell) : tab === "response" ? split(response) : tab === "margins" ? split(margins) : tab === "stability" ? split(stability)
        : tab === "model" ? model : tab === "checks" ? checksTab : <HowTab traces={[lat.trace]} note={REPORT_NOTE} />}
    </KitPage>
  );
}

// ------------------------------------------------------------------ torsional
/** Train torsional analysis: motor → coupling → bull gear / pinion → coupling → compressor (or direct drive). */
export function TorsionalPage(c: Ctx) {
  const r = c.results;
  const [m, setM] = useState(0);
  const [ssi, setSsi] = useState(0);
  const checks = checksFor(r, checksOf("torsional"));
  const t = r?.torsional;
  const tr = c.project.train ?? {};
  const danger0 = t?.separation_table ? t.separation_table.flatMap((row: Json) => row.cells).filter((q: Json) => q.dangerous).length : 0;
  const tabs = [{ id: "results", label: "Results" }, { id: "campbell", label: "Campbell & interference", n: danger0 || "" }, { id: "transients", label: "Start-up / short circuit" },
    { id: "model", label: "Train model" }, { id: "checks", label: "Checks", n: checks.length || "" }, { id: "how", label: "How it is calculated" }];
  const [tab, setTab] = usePageTab("torsional", tabs);
  const header = <PageHeader crumb={["Dynamics"]} title="Torsional train" help="c2-torsional" tabs={tabs} tab={tab} onTab={setTab}
    tools={<RDReports c={c} kinds={[["torsional", "TORSIONAL PDF"]]} />} />;
  const setTrain = (k: string, v: Json) => sub(c, "train", { ...tr, [k]: v });
  const trainFold = <Fold id="train" title="Train inputs" help="c2-tq-in" meta={<span>blank = estimated</span>}>
    <p>Vendor station tables (motor / bull gear / pinion elements), coupling data and harmonic tables can be entered in the project file (train section).</p>
    <SchemaFields schema={c.schema} def="TrainDesign" value={tr} onChange={(v) => sub(c, "train", v)} />
  </Fold>;
  if (!t?.model) return <KitPage id="torsional">{header}<CheckBar items={checks} />
    <SplitLayout page="torsional" left={<InputsPanel page="torsional">{trainFold}</InputsPanel>} right={c.running ? <Skeleton caption="Running the analysis · torsional train" />
      : <EmptyState text={r ? "Re-run the analysis to see the torsional report." : "This page shows the train's natural frequencies, Campbell diagram, separation margins, resonant stresses and transients once the analysis has run."} />} /></KitPage>;
  const md = t.model, modes: Json[] = t.tnf, cb = t.campbell;
  const comps = md.components.filter((x: Json) => x.kind !== "mesh");
  const stationRotor = md.stations.map((s: Json) => s.rotor);
  const rotorNames = [...new Set<string>(stationRotor)];
  const maxCpm = Math.max(...cb.excitations.map((e: Json) => Math.max(...e.cpm))) * 1.1;
  const tline = (x: number, col: string, dash = "solid") => ({ type: "line", x0: x, x1: x, yref: "paper", y0: 0, y1: 1, line: { color: col, dash, width: 1 } });
  const rangeShapes = [...cb.operating_pct.map((x: number) => tline(x, pc(2))), ...cb.margin_pct.map((x: number) => tline(x, pc(2), "dash"))];
  const rangeLabels = (y: number) => vlabels([[cb.operating_pct[0], "min"], [cb.operating_pct[cb.operating_pct.length - 1], "max"]], y);
  const tnfLines = (x1: number) => modes.map((q: Json, i: number) => ({ x: [0, x1], y: [q.freq_cpm, q.freq_cpm], mode: "lines", name: "Natural frequencies",
    showlegend: i === 0, line: { color: "#555555", width: 1 } }));
  const ss = t.steady_state[Math.min(ssi, Math.max(t.steady_state.length - 1, 0))];
  const exNames: string[] = t.separation_table[0]?.cells.map((x: Json) => x.excitation) ?? [];
  const scEdit = (key: string) => (tr[key] ?? []).map((row: Json, i: number) => (
    <tr key={i}>{["mk_pu", "alpha_1_s", "omega_x_line", "phase_rad"].map((f) => (
      <td key={f}><input type="number" step="any" value={row[f] ?? 0} aria-label={`${key} term ${i + 1} ${f}`}
        onChange={(e) => setTrain(key, tr[key].map((x: Json, j: number) => (j === i ? { ...x, [f]: Number(e.target.value) } : x)))} /></td>))}</tr>));
  const co = t.conclusion;
  const traces = [t.trace];

  // key numbers (presentation only: counts and minima of values already computed)
  const cells = t.separation_table.flatMap((row: Json) => row.cells.map((q: Json) => ({ ...q, mode: row.mode })));
  const inter = cells.filter((q: Json) => q.interferes), danger = inter.filter((q: Json) => q.dangerous);
  const closest = cells.reduce((a: Json, q: Json) => (a == null || Math.abs(q.margin_pct) < Math.abs(a.margin_pct) ? q : a), null);
  const sfs = t.steady_state.flatMap((x: Json) => x.couplings);
  const sfMin = sfs.reduce((a: Json, q: Json) => (a == null || q.sf < a.sf ? q : a), null);
  const scList = Object.values(t.short_circuit) as Json[];
  const scPass = scList.length ? scList.every((v) => [...v.rotors, ...v.couplings].every((x: Json) => x.pass !== false)) : null;
  const kpis = <KpiStrip items={[
    { label: "First natural frequency", value: modes[0]?.freq_cpm ?? "–", unit: "cpm", nd: 0, sub: modes[0] ? `mode ${modes[0].mode} · ${fmt(modes[0].freq_hz, 2)} Hz` : "", calc: "Torsional natural frequency (cpm)" },
    { label: "Interferences in range", value: String(inter.length), sub: `${danger.length} dangerous`, state: danger.length ? "fail" : inter.length ? "att" : "ok" },
    { label: "Closest separation margin", value: closest ? closest.margin_pct : "–", unit: "%", nd: 1, sub: closest ? `mode ${closest.mode} to ${closest.excitation}` : "" },
    { label: "Lowest coupling SF", value: sfMin ? sfMin.sf : "not required", nd: 2, sub: sfMin ? `${sfMin.coupling}, minimum ${fmt(sfMin.sf_min, 2)}` : "no interference point", state: sfMin ? st(sfMin.pass) : undefined },
    { label: "Short-circuit transients", value: scPass == null ? "–" : scPass ? "Pass" : "Fail", sub: "shaft stress and coupling torque", state: st(scPass) },
    { label: "Overall result", value: co.acceptable ? "Acceptable" : "Not acceptable", sub: "API 617 torsional requirements", state: st(co.acceptable) }]} />;
  const modePick = <Seg value={String(m)} items={modes.slice(0, 8).map((q, i) => [String(i), `${q.mode}`] as [string, string])} onChange={(v) => setM(Number(v))} label="Mode" />;

  const inputs = <InputsPanel page="torsional">
    <Fold id="sum" title="Train" help="c2-tq-in" meta={foldMeta(co.acceptable ? 1 : 0, 0, co.acceptable ? 0 : 1)}>
      {Object.entries(md.rated_torque_nm).map(([kk, v]: [string, Json]) => <Field key={kk} label={`Rated torque, ${md.lines[kk].label}`} sym="M" value={v / 1e3} unit="kN·m" nd={2} calc hint="M = 9549 P / N" />)}
      {md.gear && <Field label="Gear ratio" value={md.gear.ratio} unit="-" nd={4} calc />}
      <Field label="Modes computed" value={modes.length} unit="-" kind="int" calc />
    </Fold>
    {trainFold}
  </InputsPanel>;

  const results = <>
    {kpis}
    <Panel title={`Conclusion: ${co.acceptable ? "acceptable" : "not acceptable"}`} sub="Whether the train meets the API 617 torsional requirements with the data used">
      <ul style={{ margin: 0, paddingLeft: 18 }}>{co.text.map((x: string) => <li key={x}>{x}</li>)}</ul></Panel>
    <ResultTable title="Undamped torsional natural frequencies" sub="Which components store the vibration energy in each mode" rows={modes} sel={(x) => x === modes[m]} onRow={(_, i) => setM(i)}
      cols={[...cols([["Mode", (x) => String(x.mode)], ["Natural frequency cpm", (x) => x.freq_cpm, 0], ["Natural frequency Hz", (x) => x.freq_hz, 2], ["Main vibrating components", (x) => x.main.join(", ")]]),
        ...Object.keys(md.lines).map((kk) => ncol(`se${kk}`, `SE share ${md.lines[kk].label}`, (x) => (x.line_strain_energy[kk] ?? 0) * 100, "%", 0))]}
      foot={<span>SE share = share of the mode's strain energy held by that shaft line.</span>} />
    <Chart title="Campbell diagram" sub="Speed in % of rated; solid = operating range, dashed = margin" height={340} data={[...tnfLines(120),
      ...cb.excitations.map((e: Json, i: number) => ({ x: cb.speed_pct, y: e.cpm, name: e.name, mode: "lines", line: { color: pc(i), width: 1.5 } }))]}
      layout={{ xaxis: { title: "Speed [% of rated]", range: [0, 120] }, yaxis: { title: "Frequency [cpm]", range: [0, maxCpm] }, annotations: rangeLabels(maxCpm * 0.96),
        shapes: [...rangeShapes, ...cb.excitations.filter((e: Json) => e.band_cpm).map((e: Json) => ({ type: "rect", x0: 0, x1: 120, y0: e.band_cpm[0], y1: e.band_cpm[1], fillcolor: pc(2), opacity: 0.12 }))] }} />
  </>;

  const campbell = <div className="kscroll">
    <Chart title="Campbell diagram" sub="Natural frequencies (horizontal) against shaft-speed and line-frequency excitations; solid = operating range, dashed = ±10 % margin" height={400} testid="tq-campbell"
      data={[...tnfLines(120), ...cb.excitations.map((e: Json, i: number) => ({ x: cb.speed_pct, y: e.cpm, name: e.name, mode: "lines", line: { color: pc(i), width: 1.5 } }))]}
      layout={{ xaxis: { title: "Speed [% of rated]", range: [0, 120] }, yaxis: { title: "Frequency [cpm]", range: [0, maxCpm] }, annotations: rangeLabels(maxCpm * 0.96),
        shapes: [...rangeShapes, ...cb.excitations.filter((e: Json) => e.band_cpm).map((e: Json) => ({ type: "rect", x0: 0, x1: 120, y0: e.band_cpm[0], y1: e.band_cpm[1], fillcolor: pc(2), opacity: 0.12 }))] }} />
    <Chart title="Campbell diagram in absolute values" sub="Against compressor speed in rpm and frequency in Hz; dashed grey = natural frequencies" height={380}
      data={[...cb.tnf_cpm.map((fq: number, i: number) => ({ x: [0, 1.2 * r.sizing.speed_rpm], y: [fq / 60, fq / 60], name: "Natural frequencies", showlegend: i === 0,
        line: { color: "#2b3440", dash: "dash", width: 1 }, mode: "lines" })),
        ...cb.excitations.map((e: Json, i: number) => ({ x: cb.speed_pct.map((p: number) => p / 100 * r.sizing.speed_rpm), y: e.cpm.map((v: number) => v / 60), name: e.name, mode: "lines", line: { color: pc(i), width: 1.5 } }))]}
      layout={{ xaxis: { title: "Compressor speed N [rpm]" }, yaxis: { title: "Frequency f [Hz]", range: [0, maxCpm / 60] },
        annotations: vlabels([[cb.operating_pct[0] / 100 * r.sizing.speed_rpm, "min"], [cb.operating_pct[cb.operating_pct.length - 1] / 100 * r.sizing.speed_rpm, "max"]], maxCpm / 60 * 0.96),
        shapes: cb.operating_pct.map((p: number) => ({ type: "line", x0: p / 100 * r.sizing.speed_rpm, x1: p / 100 * r.sizing.speed_rpm, yref: "paper", y0: 0, y1: 1, line: { color: pc(2), dash: "dot" } })) }} />
    <div className="krow">
      <Chart title={`Mode shape ${modes[m]?.mode ?? ""}`} sub={`${fmt(modes[m]?.freq_cpm, 0)} cpm · across the gear mesh the signs are opposite`} height={300} tools={modePick}
        data={rotorNames.map((n, i) => {
          const idx = stationRotor.map((s: string, kk: number) => (s === n ? kk : -1)).filter((kk: number) => kk >= 0);
          return { x: idx.map((kk: number) => kk + 1), y: idx.map((kk: number) => modes[m]?.shape[kk]), name: n, mode: "lines+markers", line: { color: pc(i) }, marker: { size: 3, color: pc(i) } };
        })} layout={{ xaxis: { title: "Station [–]" }, yaxis: { title: "Normalised angle [–]", range: [-1.1, 1.1] } }} />
      <Panel title="Mode shape on the train" sub={`Strain energy: ${Object.entries(modes[m]?.strain_energy ?? {}).filter(([, v]: [string, Json]) => v > 0.01).map(([kk, v]: [string, Json]) => `${kk} ${fmt(v * 100, 0)} %`).join(" · ")}`}>
        {modes[m] && <TrainModel model={md} shape={modes[m].shape} label={`Mode ${modes[m].mode}: ${fmt(modes[m].freq_cpm, 0)} cpm`} />}</Panel>
    </div>
    <ResultTable title="Interference and separation margins" testid="tq-sep"
      sub={`Margin = (natural frequency − excitation at rated speed) / excitation; inside ${fmt(cb.margin_pct[0] - 100, 1)} % … +${fmt(cb.margin_pct[1] - 100, 1)} % a mode interferes`}
      rows={t.separation_table} mark={(x): Mark => (x.cells.some((q: Json) => q.dangerous) ? "fail" : x.cells.some((q: Json) => q.interferes) ? "att" : "ok")}
      cols={[tcol("m", "Mode", (x) => String(x.mode)), ncol("f", "Natural frequency", (x) => x.freq_cpm, "cpm", 0),
        ...exNames.map((n, j) => ({ key: `e${j}`, label: n, unit: "%", text: false, get: (x: Json) => { const q = x.cells[j]; const s = fmt(q.margin_pct, 2);
          return q.interferes ? <span className={q.dangerous ? "xf" : "x"} title={q.dangerous ? "dangerous" : "interferes, safe"}>{s} · {q.dangerous ? "dangerous" : "interferes, safe"}</span> : s; } })),
        tcol("c", "Main components", (x) => x.main.join(", "))]}
      foot={<span>A mode is dangerous only when the exciting shaft line participates in its strain energy.</span>} />
    <Panel title="Steady-state resonant response and coupling Goodman check"
      sub={`Excited at resonance by ${fmt(tr.steady_excitation_pct ?? 1, 1)} % of rated torque (ζ = ${tr.steady_state_damping_ratio ?? 0.01}); coupling SF = OB / OA ≥ ${tr.coupling_min_safety ?? 1.25}`}
      tools={t.steady_state.length > 1 ? <Seg value={String(Math.min(ssi, t.steady_state.length - 1))} items={t.steady_state.map((x: Json, i: number) => [String(i), `Mode ${x.mode} · ${x.excitation}`] as [string, string])} onChange={(v) => setSsi(Number(v))} label="Interference point" /> : undefined}>
      {t.steady_state.length === 0 ? <Note>No interference point: the steady-state stress analysis is not required.</Note> : <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <div className="krow">
          <ResultTable title="Shaft alternating stress" sub={t.steady_state.length === 1 ? `Mode ${ss.mode} · ${ss.excitation}` : undefined} rows={ss.rotors} mark={passMark("pass")}
            cols={[...cols([["Rotor", (x) => x.rotor], ["Alternating shear stress (MPa)", (x) => x.max_shear_mpa, 3], ["Allowable MPa", (x) => x.allowable_mpa, 1], ["Station", (x) => String(x.station)]]), tcol("r", "Result", (x) => pfw(x.pass))]} />
          <ResultTable title="Coupling alternating torque" rows={ss.couplings} mark={passMark("pass")}
            cols={[...cols([["Coupling", (x) => x.coupling], ["Alternating torque N·m", (x) => x.alt_torque_nm, 1], ["Allowable alternating torque N·m", (x) => x.allowable_alt_nm, 0],
              ["Safety factor", (x) => x.sf, 2], ["Minimum safety factor", (x) => x.sf_min, 2]]), tcol("r", "Result", (x) => pfw(x.pass))]} />
        </div>
        <Chart title="Coupling Goodman diagram" sub="O–B through the operating point A" height={300} data={ss.couplings.flatMap((q: Json, i: number) => [
          { x: q.goodman.line.map((p: number[]) => p[0] / 1e3), y: q.goodman.line.map((p: number[]) => p[1] / 1e3), mode: "lines", name: `${q.coupling} Goodman line`, line: { color: pc(i) } },
          { x: [0, (q.goodman.B?.[0] ?? 0) / 1e3], y: [0, (q.goodman.B?.[1] ?? 0) / 1e3], mode: "lines", name: `O–B (SF ${fmt(q.sf, 2)})`, line: { color: pc(i), dash: "dot" } },
          { x: [q.goodman.A[0] / 1e3], y: [q.goodman.A[1] / 1e3], mode: "markers", name: `A ${q.coupling}`, marker: { color: pc(i), size: 7 } }])}
          layout={{ xaxis: { title: "Mean torque [kN·m]" }, yaxis: { title: "Alternating torque [kN·m]" } }} />
        <Note>Allowable τ = τe·(1 − τm/τu)/SF with τe = 0.577·Se·Cs·Cz/Kt (Cs {tr.shaft_surface_factor ?? 0.8}, Cz {tr.shaft_size_factor ?? 0.75}, Kt {tr.shaft_stress_concentration ?? 2}, SF {tr.shaft_fatigue_safety ?? 2}), τu = 0.577·UTS.</Note>
      </div>}
    </Panel>
  </div>;

  const hasVsd = !!t.vsd, hasSc = Object.keys(t.short_circuit).length > 0;
  const transients = <div className="kscroll">
    {!hasVsd && !hasSc && <EmptyState title="Nothing to evaluate" text="No VSD drive and no short-circuit cases in this train." actions={<span />} />}
    {hasVsd && <>
      {(() => { const ymax = (modes[Math.min(5, modes.length - 1)]?.freq_cpm ?? 1e4) * 1.1; return (
        <Chart title="VSD harmonic excitation during start-up" sub={`Integer harmonics of the motor electrical frequency (${fmt(t.vsd.electrical_hz_rated, 1)} Hz at rated) over the acceleration schedule`} height={380}
          data={[...tnfLines(120), ...t.vsd.lines.map((h: Json, i: number) => ({ x: cb.speed_pct, y: h.cpm, name: `${h.order}× (${h.pct} %)`, mode: "lines", line: { color: pc(i), width: 1 } }))]}
          layout={{ xaxis: { title: `Motor speed [% of rated; 0 → ${fmt(t.vsd.schedule.speed_pct[1], 0)} % in ${fmt(t.vsd.schedule.t_s[1], 0)} s]`, range: [0, 120] },
            yaxis: { title: "Frequency [cpm]", range: [0, ymax] }, shapes: rangeShapes, annotations: rangeLabels(ymax * 0.96) }} />); })()}
      <div className="krow">
        <ResultTable title="Crossings" sub="In the operating range or evaluated" rows={t.vsd.crossings.filter((x: Json) => x.in_operating_range || x.evaluated)}
          cols={cols([["Mode", (x) => String(x.mode)], ["Harmonic order", (x) => String(x.order)], ["Harmonic content %", (x) => x.content_pct, 2], ["Crossing speed %", (x) => x.speed_pct, 1],
            ["In operating range", (x) => (x.in_operating_range ? "yes" : "no")], ["Evaluated", (x) => (x.evaluated ? "yes" : "no")]])} />
        <ResultTable title="Harmonic response" rows={t.vsd.responses.flatMap((v: Json) => v.rotors.map((q: Json) => ({ ...q, order: v.order, acc: v.acceleration_envelope.rotors.find((a: Json) => a.rotor === q.rotor)?.max_shear_mpa })))}
          mark={passMark("pass")} cols={[...cols([["Harmonic order", (x) => String(x.order)], ["Rotor", (x) => x.rotor], ["Max shear in operating range MPa", (x) => x.max_shear_mpa, 3],
            ["Max shear during acceleration MPa", (x) => x.acc, 3], ["Allowable MPa", (x) => x.allowable_mpa, 1]]), tcol("r", "Result", (x) => pfw(x.pass))]}
          foot={t.vsd.responses.length === 0 ? <span>No harmonic above {fmt(tr.steady_excitation_pct ?? 1, 1)} % of rated torque: covered by the steady-state analysis.</span> : undefined} />
      </div>
    </>}
    {hasSc && <>
      <Note>Air-gap torque M(t) = Σ Mk·e^(−αk t)·sin(ωk t + φk) at the motor core; peak shaft stress (incl. rated torque) must stay below {tr.transient_yield_fraction ?? 0.7}·Sy/√3 and coupling torque below its maximum transient rating. The torque terms are edited on the Train model tab.</Note>
      {Object.entries(t.short_circuit).map(([name, v]: [string, Json]) => <div key={name} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <div className="krow">
          <Chart title={`${name}: torque`} sub="Exciting torque and coupling torques" height={280}
            data={[{ x: v.t_s, y: v.excitation_nm.map((y: number) => y / 1e3), name: "Exciting torque", mode: "lines", line: { color: "#555555" } },
              ...v.couplings.map((q: Json, i: number) => ({ x: v.t_s, y: v.series[q.coupling].map((y: number) => y / 1e3), name: q.coupling, mode: "lines", line: { color: pc(i) } }))]}
            layout={{ xaxis: { title: "Time t [s]" }, yaxis: { title: "Torque [kN·m]" } }} />
          <Chart title={`${name}: shaft stress`} sub="Dynamic shear stress per rotor" height={280}
            data={v.rotors.map((q: Json, i: number) => ({ x: v.t_s, y: v.series[q.rotor], name: `${q.rotor} (station ${q.station})`, mode: "lines", line: { color: pc(i) } }))}
            layout={{ xaxis: { title: "Time t [s]" }, yaxis: { title: "Dynamic shear stress τ [MPa]" } }} />
        </div>
        <div className="krow">
          <ResultTable title={`${name}: rotors`} rows={v.rotors} mark={passMark("pass")} cols={[...cols([["Rotor", (x) => x.rotor], ["Max dynamic shear MPa", (x) => x.max_shear_mpa, 1], ["Peak shear incl. rated torque MPa", (x) => x.max_total_shear_mpa, 1],
            ["Allowable MPa", (x) => x.allowable_mpa, 1], ["Alternating shear MPa", (x) => x.alternating_shear_mpa, 1], ["Endurance shear MPa", (x) => x.endurance_shear_mpa, 1]]), tcol("r", "Result", (x) => pfw(x.pass))]} />
          <ResultTable title={`${name}: couplings`} rows={v.couplings} mark={passMark("pass")} cols={[...cols([["Coupling", (x) => x.coupling], ["Max dynamic torque kN·m", (x) => x.max_torque_nm / 1e3, 2], ["Peak torque incl. rated kN·m", (x) => x.max_total_torque_nm / 1e3, 2],
            ["Max transient rating kN·m", (x) => x.allowable_nm / 1e3, 1]]), tcol("r", "Result", (x) => pfw(x.pass))]} />
        </div>
      </div>)}
    </>}
  </div>;

  const model = <div className="kscroll">
    <Panel title="Train model" sub="Rotors, couplings and gear mesh with the inertias and stiffnesses that set every result"><TrainModel model={md} /></Panel>
    <div className="krow">
      <ResultTable title="Components" rows={comps} cols={cols([["Component", (x) => x.name], ["Speed rpm", (x) => x.speed_rpm, 0], ["Polar inertia (kg·m²)", (x) => x.ip_kgm2, 3],
        ["Torsional stiffness MN·m/rad", (x) => (x.stiffness_nm_rad ?? 0) / 1e6, 3], ["Max transient torque kN·m", (x) => (x.max_transient_torque_nm ? x.max_transient_torque_nm / 1e3 : "–"), 1],
        ["Allowable alternating torque kN·m", (x) => (x.allowable_alternating_torque_nm ? x.allowable_alternating_torque_nm / 1e3 : "–"), 2]])}
        foot={<span>Rated torque M = 9549·P/N: {Object.entries(md.rated_torque_nm).map(([kk, v]: [string, Json]) => `${md.lines[kk].label} ${fmt(v / 1e3, 2)} kN·m`).join(" · ")}.
          Coupling stiffness per API 671 with {fmt(tr.coupling_penetration_factor ?? 1 / 3, 2)} shaft penetration.</span>} />
      {md.gear && <ResultTable title="Gear" rows={[["Teeth pinion / bull", `${md.gear.pinion_teeth ?? "–"} / ${md.gear.bull_gear_teeth ?? "–"}`], ["Ratio", fmt(md.gear.ratio, 4)],
        ["Module", md.gear.module_mm ? `${md.gear.module_mm} mm` : "estimated"], ["Pressure / helix angle", `${md.gear.pressure_angle_deg}° / ${md.gear.helix_angle_deg}°`],
        ["Pitch Ø pinion / bull", `${fmt(md.gear.pinion_pitch_diameter_mm, 1)} / ${fmt(md.gear.bull_pitch_diameter_mm, 1)} mm`],
        ["Mesh stiffness", `${fmt(md.gear.mesh_stiffness_n_mm / 1e6, 2)}×10⁶ N/mm`], ["Torsional mesh stiffness (bull / pinion)",
          `${fmt(md.gear.mesh_k_bull_nm_rad / 1e6, 0)} / ${fmt(md.gear.mesh_k_pinion_nm_rad / 1e6, 1)} MN·m/rad`]]}
        cols={[tcol("g", "Gear", (x) => x[0]), { key: "v", label: "Value", get: (x) => x[1], text: false }]} />}
    </div>
    {r.gear && <ResultTable title="Gear meshes (integrally geared)" sub={`Bull gear Ø ${fmt(r.gear.bull_gear_mm, 0)} mm at ${fmt(r.gear.bull_gear_rpm, 0)} rpm, face width ${fmt(r.gear.face_width_mm, 0)} mm`}
      rows={r.gear.meshes} cols={cols([["Pinion", (x) => String(x.pinion)], ["Speed rpm", (x) => x.speed_rpm, 0], ["Ratio", (x) => x.ratio, 3],
        ["Power kW", (x) => x.power_kw, 0], ["Pitch Ø mm", (x) => x.pitch_diameter_mm, 1], ["Tangential kN", (x) => x.tangential_kn, 1],
        ["Separating kN", (x) => x.separating_kn, 1], ["Axial kN", (x) => x.axial_kn, 1], ["Unit load N/mm", (x) => x.unit_load_n_mm, 0],
        ["K-factor N/mm²", (x) => x.k_factor_n_mm2, 2], ["Status", (x) => x.status]])}
      foot={<span>K-factor K = Ft/(b·dp)·(u+1)/u against the usual limit {fmt(r.gear.k_allow_n_mm2, 1)} N/mm²; mesh and windage loss {fmt(r.gear.loss_kw, 0)} kW goes to the oil system.</span>} />}
    <ResultTable title="Station table" sub={`${md.stations.length} stations`} rows={md.stations} max={360}
      cols={cols([["Station", (x) => String(x.station)], ["Rotor", (x) => x.rotor], ["Position x mm", (x) => x.x_mm, 1], ["Length mm", (x) => x.length_mm ?? "–", 1],
        ["OD mm", (x) => x.od_mm ?? "–", 1], ["ID mm", (x) => x.id_mm ?? "–", 1], ["Polar inertia kg·m²", (x) => x.ip_kgm2, 4], ["Stiffness N·m/rad", (x) => (x.k_nm_rad ? x.k_nm_rad.toExponential(3) : "–")]])} />
    {hasSc && <section className="ktw" data-testid="tq-scterms">
      <div className="tb"><h3>Short-circuit torque terms</h3><small>Mk in × rated torque, α in 1/s, ω in × 2π·line frequency, φ in rad; run again to apply</small></div>
      <div className="krow" style={{ padding: 8 }}>{(["short_circuit_3ph", "short_circuit_2ph"] as const).map((kk) => (
        <div key={kk} className="ktsc"><table className="krt">
          <thead><tr><th className="l" colSpan={4}>{kk === "short_circuit_3ph" ? "Three-phase" : "Two-phase"}</th></tr>
            <tr className="un"><th>Mk [pu]</th><th>α [1/s]</th><th>ω / 2πf [–]</th><th>φ [rad]</th></tr></thead><tbody>{scEdit(kk)}</tbody></table></div>))}</div>
    </section>}
  </div>;

  return (
    <KitPage id="torsional">
      <Register traces={traces} />
      {header}
      <CheckBar items={checks} onShow={(i) => { setTab(/short|transient|vsd/i.test(i.check) ? "transients" : "campbell"); return true; }} />
      {tab === "results" ? <SplitLayout page="torsional" left={inputs} right={results} />
        : tab === "campbell" ? campbell : tab === "transients" ? transients : tab === "model" ? model
          : tab === "checks" ? <div className="kscroll"><ChecksTable items={checks} sub="Torsional, from the verification checklist" /></div>
            : <HowTab traces={traces} note={REPORT_NOTE} />}
    </KitPage>
  );
}

