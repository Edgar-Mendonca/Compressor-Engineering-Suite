// 0.7.3: Thermodynamics (view Thermo, under Aero) on the page kit. Everything of the 0.6 page is kept: the real-gas suction state,
// every operating case on the property model, the property chart, the phase envelope with the compression paths, the checks of
// the compression module and the calculation traces.
import { useEffect, useState } from "react";
import { api, type Json } from "../api";
import { SERIES } from "../components/Plot";
import { Register } from "../components/Calc";
import { checksFor, type Ctx } from "./common";
import { CheckBar, ChartFrame, EmptyState, Field, Fold, foldMeta, InputsPanel, KitPage, KpiStrip, PageHeader, ResultTable, Skeleton, SplitLayout,
  usePageTab, type Col } from "../kit/kit";
import { KActs, KBusy, KNote } from "./kc1";
import { HowTab } from "./kc2";

// ------------------------------------------------------------------ process & aero
const PROPS: [string, string, string][] = [["Z", "Compressibility Z", "–"], ["rho", "Density ρ", "kg/m³"], ["cp", "Heat capacity cp", "J/(kg·K)"], ["k", "Ratio cp/cv", "–"],
  ["sound", "Speed of sound a", "m/s"], ["mu", "Viscosity μ", "Pa·s"], ["h_kj_kg", "Enthalpy h", "kJ/kg"]];
const PHASE: Record<string, string> = { vapor: "Vapour", supercritical: "Supercritical", liquid: "Liquid", "two-phase": "Two-phase", unknown: "Not identified" };
const PRESSURES = [10, 30, 60, 90, 120];
const BACKEND: Record<string, string> = { peng_robinson: "Peng-Robinson", coolprop: "CoolProp HEOS", coolprop_heos: "CoolProp HEOS" };

export function ThermoPage(c: Ctx) {
  const r = c.results;
  const [chart, setChart] = useState<Json>(null);
  const [env, setEnv] = useState<Json>(null);
  const [prop, setProp] = useState("Z");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const comps = c.project.gas.components;
  const pseudo = c.project.gas.pseudo;   // stable reference for the effects below (undefined when the gas has none)
  const tabs = [{ id: "results", label: "Operating cases", n: r?.cases?.length }, { id: "charts", label: "Property charts" }, { id: "how", label: "How it is calculated" }];
  const [tab, setTab] = usePageTab("thermo", tabs);
  useEffect(() => {
    setChart(null);
    api.thermoChart({ components: comps, pseudo: pseudo ?? [], backend: c.project.gas.backend, t_min_c: -20, t_max_c: 200,
      pressures_bara: PRESSURES }).then(setChart).catch(() => setChart(false));
  }, [comps, pseudo, c.project.gas.backend]);
  useEffect(() => { setEnv(null); }, [comps, pseudo]);
  const checks = checksFor(r, ["compression"]);
  const header = <PageHeader crumb={["Aero"]} title="Thermodynamics" help="thermo" tabs={tabs} tab={tab} onTab={setTab} />;
  if (!r) return <KitPage id="thermo">{header}<CheckBar items={[]} /><div className="kscroll">
    {c.running ? <Skeleton caption="Running the analysis · real-gas properties and compression of every case" />
      : <EmptyState text="This page shows the real-gas suction state, the compression of every operating case on the property model, the property charts and the phase envelope once the analysis has run." />}</div></KitPage>;
  const g = r.gas;
  const st = g.suction_state;
  const computeEnv = async () => {
    setBusy(true); setErr("");
    try { setEnv(await api.envelope({ components: comps, pseudo: pseudo ?? [], p_min_bara: 1, p_max_bara: 150, points: 22 })); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const design = c.project.cases?.find((x: Json) => x.is_design) ?? c.project.cases?.[0];
  const cmp = Object.entries(comps as Record<string, number>).filter(([, v]) => v > 0).length;

  const inputs = (
    <InputsPanel page="thermo">
      <Fold id="gas" title="Gas and property model" help="c1-thermo-gas" meta={<span>{cmp} components</span>}>
        <Field label="Property model" value={BACKEND[c.project.gas.backend] ?? c.project.gas.backend} kind="text" calc wide hint="Set on the Gas page" />
        <Field label="Molar mass" sym="M" value={g.mw} unit="kg/kmol" nd={2} calc hint="From the composition" />
        <Field label="Components" value={cmp} kind="int" unit="-" calc hint="Non-zero, normalised to 100 %" />
        <KActs><button className="kbtn" onClick={() => c.open?.("gas")}>OPEN GAS ›</button></KActs>
      </Fold>
      <Fold id="suction" title={`Suction state · ${design?.name ?? "design case"}`} help="c1-thermo-state" meta={st.phase && st.phase !== "vapor" && st.phase !== "supercritical" ? foldMeta(8, 0, 1) : foldMeta(9)}>
        <Field label="Suction pressure" sym="p₁" value={design?.suction_pressure_bara ?? null} unit="bar(a)" nd={2} calc hint="Design case, Gas page" />
        <Field label="Suction temperature" sym="T₁" value={design?.suction_temperature_c ?? null} unit="°C" nd={1} calc hint="Design case, Gas page" />
        <Field label="Phase" value={PHASE[st.phase] ?? st.phase ?? "–"} kind="text" calc
          hint={st.phase === "vapor" || st.phase === "supercritical" ? "As the property model finds it at p₁, T₁" : "Not a gas: the compression results are not valid"} />
        <Field label="Compressibility" sym="Z₁" value={st.Z} unit="-" nd={4} calc hint="At p₁, T₁" />
        <Field label="Density" sym="ρ₁" value={st.rho} unit="kg/m³" nd={2} calc />
        <Field label="Ratio cp/cv" sym="κ" value={st.k} unit="-" nd={3} calc />
        <Field label="Isentropic exponent" sym="nₛ" value={st.n_s} unit="-" nd={3} calc hint="Real-gas, at p₁, T₁" />
        <Field label="Speed of sound" sym="a₁" value={st.sound} unit="m/s" nd={0} calc />
        <Field label="Hydrocarbon dew point at p₁" value={g.hydrocarbon_dew_point_c ?? "none found"} unit={g.hydrocarbon_dew_point_c == null ? "" : "°C"} nd={1} calc />
        <Field label="H₂S partial pressure" sym="pH₂S" value={g.ph2s_suction_bar} unit="bar" nd={3} calc hint="At suction (sour service, materials)" />
      </Fold>
      <Fold id="chart" title="Property chart" help="c1-thermo-chart" meta={<span>{PRESSURES.length} isobars</span>}>
        <Field label="Property" value={prop} options={PROPS.map(([k, l]) => [k, l])} onChange={(v) => { setProp(String(v)); if (tab !== "charts") setTab("charts"); }} />
        <Field label="Isobars" value={PRESSURES.join(" / ")} kind="text" calc wide unit="bar(a)" hint="−20 to 200 °C" />
        <KActs>{env ? <span className="muted">Phase envelope computed.</span>
          : <button className="kbtn" disabled={busy} onClick={() => { setTab("charts"); computeEnv(); }}>{busy ? "COMPUTING…" : "PHASE ENVELOPE (≈ 10 S)"}</button>}</KActs>
      </Fold>
    </InputsPanel>
  );

  const cols: Col[] = [
    { key: "c", label: "Case", get: (x) => x.case, text: true },
    { key: "pr", label: "Pressure ratio", sym: "p₂/p₁", get: (x) => x.pressure_ratio, unit: "-", nd: 3 },
    { key: "m", label: "Mass flow", sym: "ṁ", get: (x) => x.mass_flow_kg_s, unit: "kg/s", nd: 2, calc: "Mass flow kg/s" },
    { key: "q", label: "Suction flow", sym: "Q₁", get: (x) => x.suction_volume_flow_m3_s * 3600, unit: "Am³/h", nd: 0, calc: "Suction flow Am³/h" },
    { key: "hp", label: "Polytropic head", sym: "Hp", get: (x) => x.polytropic_head_j_kg / 1e3, unit: "kJ/kg", nd: 1, calc: "Polytropic head kJ/kg" },
    { key: "hs", label: "Isentropic head", sym: "Hs", get: (x) => x.isentropic_head_j_kg / 1e3, unit: "kJ/kg", nd: 1, calc: "Isentropic head kJ/kg" },
    { key: "ep", label: "", sym: "ηp", get: (x) => x.polytropic_efficiency, unit: "-", nd: 3, calc: "ηp" },
    { key: "es", label: "", sym: "ηs", get: (x) => x.isentropic_efficiency, unit: "-", nd: 3, calc: "ηs" },
    { key: "sc", label: "Schultz", sym: "ηp", get: (x) => x.schultz.eta_p, unit: "-", nd: 3, calc: "ηp Schultz" },
    { key: "td", label: "Discharge", sym: "T₂", get: (x) => x.discharge.T - 273.15, unit: "°C", nd: 1, calc: "Discharge T °C" },
    { key: "ts", label: "Isentropic", sym: "T₂ₛ", get: (x) => x.isentropic_discharge_temperature_c, unit: "°C", nd: 1, calc: "Isentropic discharge T °C" },
    { key: "z2", label: "Discharge", sym: "Z₂", get: (x) => x.discharge.Z, unit: "-", nd: 4, calc: "Z discharge" },
    { key: "pg", label: "Gas power", get: (x) => x.gas_power_kw, unit: "kW", nd: 0, calc: "Gas power kW" },
    { key: "ps", label: "Shaft power", get: (x) => x.shaft_power_kw, unit: "kW", nd: 0, calc: "Shaft power kW" },
  ];
  const kpis = <KpiStrip items={[
    { label: "Molar mass", value: g.mw, unit: "kg/kmol", nd: 2, calc: "Molecular weight" }, { label: "Z suction", value: st.Z, nd: 4 },
    { label: "Density suction", value: st.rho, unit: "kg/m³", nd: 2 }, { label: "cp/cv suction", value: st.k, nd: 3 },
    { label: "Isentropic exponent", value: st.n_s, nd: 3 }, { label: "Speed of sound", value: st.sound, unit: "m/s", nd: 0 },
    { label: "HC dew point at p₁", value: g.hydrocarbon_dew_point_c ?? "none found", unit: g.hydrocarbon_dew_point_c == null ? "" : "°C", nd: 1, calc: "Hydrocarbon dew point at Ps" },
    { label: "pH₂S suction", value: g.ph2s_suction_bar, unit: "bar", nd: 3 }]} />;
  const caseTable = <ResultTable testid="thermo-cases" title="Operating cases on the real-gas model" sub={`${BACKEND[c.project.gas.backend] ?? c.project.gas.backend} · numerical polytropic path`}
    rows={r.cases} cols={cols} sel={(_x, i) => i === c.caseIdx} onRow={(_x, i) => c.setCaseIdx(i)} csvName="thermo_cases"
    foot={<span>ηp polytropic and ηs isentropic efficiency; the Schultz value is the classical check of the numerical path. Click a case to pick it (the top bar shows the same case).</span>} />;

  const propChart = () => {
    const [, pl, pu] = PROPS.find((x) => x[0] === prop) ?? PROPS[0];
    if (chart === false) return <KNote kind="att">The property chart could not be computed for this gas.</KNote>;
    if (!chart) return <Skeleton caption="Computing the properties on the isobars…" rows={2} />;
    return <ChartFrame testid="thermo-props" title={`${pl} against temperature`} sub={`${BACKEND[c.project.gas.backend] ?? ""} · isobars in bar(a)`} height={340}
      legend={chart.map((s: Json, i: number) => ({ label: `${s.P_bara} bar(a)`, color: SERIES[i % 8] }))}
      data={chart.map((s: Json, i: number) => ({ x: s.rows.map((q: Json) => q.T_c), y: s.rows.map((q: Json) => q[prop]), name: `${s.P_bara} bar(a)`, mode: "lines", line: { color: SERIES[i % 8] } }))}
      layout={{ xaxis: { title: "Temperature T [°C]" }, yaxis: { title: `${pl} [${pu}]` } }} />;
  };
  const envChart = () => {
    if (!env && !busy) return <EmptyState title="Phase envelope" text="Dew and bubble points of the gas with the compression path of every case. It takes about 10 s."
      actions={<button className="kbtn pri" onClick={computeEnv}>COMPUTE PHASE ENVELOPE</button>} />;
    if (!env) return <Skeleton caption="Computing the phase envelope (about 10 s)…" rows={2} />;
    return <ChartFrame testid="thermo-envelope" title="Phase envelope and compression paths" sub={env.model} height={380}
      legend={[{ label: "Dew points", color: SERIES[0], kind: "point" }, { label: "Bubble points", color: SERIES[3], kind: "point" },
        ...r.cases.map((cs: Json, i: number) => ({ label: `${cs.case} path`, color: SERIES[(i + 1) % 8], kind: "dot" as const }))]}
      data={[
        { x: env.dew.map((q: Json) => q.T_c), y: env.dew.map((q: Json) => q.P_bara), name: "Dew points", mode: "markers", marker: { color: SERIES[0], size: 6 } },
        { x: env.bubble.map((q: Json) => q.T_c), y: env.bubble.map((q: Json) => q.P_bara), name: "Bubble points", mode: "markers", marker: { color: SERIES[3], size: 6 } },
        ...r.cases.map((cs: Json, i: number) => ({ x: cs.path.map((q: number[]) => q[0]), y: cs.path.map((q: number[]) => q[1]),
          name: `${cs.case} compression path`, mode: "lines", line: { color: SERIES[(i + 1) % 8], dash: "dot" } })),
      ]} layout={{ xaxis: { title: "Temperature T [°C]" }, yaxis: { title: "Pressure p [bar(a)]" } }} />;
  };

  const traces = r.cases.map((x: Json) => x.trace).filter(Boolean);
  const body = () => {
    if (tab === "how") return <HowTab traces={r.cases.map((x: Json) => x.trace)} />;
    if (tab === "charts") return <SplitLayout page="thermo" left={inputs} right={<>
      {busy && <KBusy text="Computing the phase envelope…" />}{err && <KNote kind="err">{err}</KNote>}
      {propChart()}{envChart()}</>} />;
    return <SplitLayout page="thermo" left={inputs} right={<>{kpis}{caseTable}</>} />;
  };
  return (
    <KitPage id="thermo">
      <Register traces={traces} />
      {header}
      <CheckBar items={checks} />
      {body()}
    </KitPage>
  );
}
