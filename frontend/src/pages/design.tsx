import { useEffect, useState } from "react";
import { api, fmt, type Json } from "../api";
import { Plot, SERIES } from "../components/Plot";
import { Checks, checksFor, ModulePage, NeedRun, Spinner, Kpis, Table, Trace, type Ctx } from "./common";
import { Register } from "../components/Calc";

// ------------------------------------------------------------------ process & aero
const PROPS: [string, string][] = [["Z", "Compressibility Z"], ["rho", "Density (kg/m³)"], ["cp", "cp (J/kg K)"], ["k", "cp/cv"],
  ["sound", "Speed of sound (m/s)"], ["mu", "Viscosity (Pa s)"], ["h_kj_kg", "Enthalpy (kJ/kg)"]];

export function ThermoPage(c: Ctx) {
  const r = c.results;
  const [chart, setChart] = useState<Json>(null);
  const [env, setEnv] = useState<Json>(null);
  const [prop, setProp] = useState("Z");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const comps = c.project.gas.components;
  useEffect(() => {
    setChart(null);
    api.thermoChart({ components: comps, backend: c.project.gas.backend, t_min_c: -20, t_max_c: 200,
      pressures_bara: [10, 30, 60, 90, 120] }).then(setChart).catch(() => setChart(false));
  }, [comps, c.project.gas.backend]);
  useEffect(() => { setEnv(null); }, [comps]);
  const checks = checksFor(r, ["compression"]);
  if (!r) return <ModulePage title="Thermodynamics" tabs={[{ id: "r", label: "Results", body: () => <NeedRun results={r} /> }]} />;
  const g = r.gas;
  const st = g.suction_state;
  const computeEnv = async () => {
    setBusy(true); setErr("");
    try { setEnv(await api.envelope({ components: comps, p_min_bara: 1, p_max_bara: 150, points: 22 })); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const results = () => <>
    <Kpis items={[["Molecular weight", `${fmt(g.mw, 2)} kg/kmol`], ["Z suction", fmt(st.Z, 4)], ["Density suction", `${fmt(st.rho, 2)} kg/m³`],
      ["cp/cv suction", fmt(st.k, 3)], ["Isentropic exponent", fmt(st.n_s, 3)], ["Speed of sound", `${fmt(st.sound, 0)} m/s`],
      ["Hydrocarbon dew point at Ps", g.hydrocarbon_dew_point_c === null ? "none found" : `${fmt(g.hydrocarbon_dew_point_c)} °C`],
      ["pH₂S suction", `${fmt(g.ph2s_suction_bar, 3)} bar`]]} />
    <div className="card">
      <h3>Operating cases on the real-gas model</h3>
      <Table rows={r.cases} rowClass={(x) => (r.cases.indexOf(x) === c.caseIdx ? "sel" : "")}
        cols={[["Case", (x) => x.case], ["Pressure ratio", (x) => x.pressure_ratio, 3], ["Mass flow kg/s", (x) => x.mass_flow_kg_s, 2],
          ["Suction flow Am³/h", (x) => x.suction_volume_flow_m3_s * 3600, 0], ["Polytropic head kJ/kg", (x) => x.polytropic_head_j_kg / 1e3],
          ["Isentropic head kJ/kg", (x) => x.isentropic_head_j_kg / 1e3], ["ηp", (x) => x.polytropic_efficiency, 3], ["ηs", (x) => x.isentropic_efficiency, 3],
          ["ηp Schultz", (x) => x.schultz.eta_p, 3], ["Discharge T °C", (x) => x.discharge.T - 273.15],
          ["Isentropic discharge T °C", (x) => x.isentropic_discharge_temperature_c],
          ["Z discharge", (x) => x.discharge.Z, 4], ["Gas power kW", (x) => x.gas_power_kw, 0], ["Shaft power kW", (x) => x.shaft_power_kw, 0]]} />
      <p className="muted small">ηp polytropic and ηs isentropic efficiency; the Schultz value is the classical check of the numerical path.
        The case picked in the top bar is highlighted.</p>
    </div>
  </>;
  const charts = () => <>
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
        <h3 style={{ margin: 0 }}>Property chart</h3>
        {!env && <button className="btn" disabled={busy} onClick={computeEnv}>{busy ? "Computing…" : "Compute phase envelope (≈ 10 s)"}</button>}
      </div>
      <div className="chips" style={{ marginTop: 10 }}>{PROPS.map(([k, l]) => <button key={k} className={`chip ${prop === k ? "on" : ""}`} onClick={() => setProp(k)}>{l}</button>)}</div>
      {chart ? <Plot data={chart.map((s: Json, i: number) => ({ x: s.rows.map((q: Json) => q.T_c), y: s.rows.map((q: Json) => q[prop]),
          name: `${s.P_bara} bara`, mode: "lines", line: { color: SERIES[i] } }))}
          layout={{ xaxis: { title: "Temperature (°C)" }, yaxis: { title: PROPS.find((x) => x[0] === prop)?.[1] } }} />
        : chart === false ? <p className="muted">The property chart could not be computed for this gas.</p> : <Spinner text="Computing properties…" />}
    </div>
    {err && <div className="error">{err}</div>}
    {(busy || env) && <div className="card" style={{ marginTop: 14 }}>
      <h3>Phase envelope and compression paths</h3>
      {busy && !env ? <Spinner text="Computing the phase envelope (about 10 s)…" /> : <>
        <Plot data={[
          { x: env.dew.map((q: Json) => q.T_c), y: env.dew.map((q: Json) => q.P_bara), name: "Dew points", mode: "markers", marker: { color: SERIES[0], size: 6 } },
          { x: env.bubble.map((q: Json) => q.T_c), y: env.bubble.map((q: Json) => q.P_bara), name: "Bubble points", mode: "markers", marker: { color: SERIES[3], size: 6 } },
          ...r.cases.map((cs: Json, i: number) => ({ x: cs.path.map((q: number[]) => q[0]), y: cs.path.map((q: number[]) => q[1]),
            name: `${cs.case} compression path`, mode: "lines", line: { color: SERIES[(i + 1) % 8], dash: "dot" } })),
        ]} layout={{ xaxis: { title: "Temperature (°C)" }, yaxis: { title: "Pressure (bara)" } }} />
        <p className="muted">{env.model}</p></>}
    </div>}
  </>;
  const traces = r.cases.map((x: Json) => x.trace);
  return (
    <>
      <Register traces={traces} />
      <ModulePage title="Thermodynamics" checks={checks}
        lead={<>Real-gas properties on the selected equation of state, phase behaviour and compression of every operating case
          (numerical polytropic path, Schultz method for comparison). Gas and property model are set on Gas & operating cases.</>}
        tabs={[
          { id: "results", label: "Results", body: results },
          { id: "charts", label: "Property charts", body: charts },
          { id: "checks", label: "Checks", badge: checks.length || "", body: () => <Checks items={checks} /> },
          { id: "how", label: "How it is calculated", body: () => <>{r.cases.map((x: Json) => x.trace && <Trace key={x.case} trace={x.trace} />)}</> },
        ]} />
    </>
  );
}

// ------------------------------------------------------------------ mechanical
