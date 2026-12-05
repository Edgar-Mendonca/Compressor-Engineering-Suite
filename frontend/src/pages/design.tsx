import { useEffect, useState } from "react";
import { api, fmt, type Json } from "../api";
import { Plot, SERIES } from "../components/Plot";
import { SchemaForm } from "../components/SchemaForm";
import { Checks, checksFor, Disclaimer, ModulePage, NeedRun, Spinner, sub, Kpis, Table, Trace, type Ctx } from "./common";
import { Register } from "../components/Calc";
import { FixMachineCard } from "../workflow";
import { MachineEditor } from "./casebook";
import { machineState } from "./fingerprint";

export function ProjectPage(c: Ctx) {
  const p = c.project;
  return (
    <ModulePage title="Design basis"
      lead={<>Define the project, the design limits and the acceptance criteria every later check uses. Fields left blank (“auto”)
        are estimated by the relevant module and reported in its trace.</>}
      tabs={[
        { id: "basis", label: "Design basis & limits", body: () => <>
          <Disclaimer />
          <div className="card">
            <h3>Project</h3>
            <label className="muted" style={{ display: "flex", flexDirection: "column", gap: 4 }}>Description
              <input className="inp" style={{ width: "100%" }} value={p.description ?? ""} onChange={(e) => sub(c, "description", e.target.value)} /></label>
          </div>
          <div className="card" style={{ marginTop: 14 }}>
            <h3>Design basis and limits</h3>
            <SchemaForm schema={c.schema} def="DesignBasis" value={p.design_basis} onChange={(v) => sub(c, "design_basis", v)} />
          </div>
        </> },
        { id: "criteria", label: "Acceptance criteria", body: () => (
          <div className="card">
            <h3>Acceptance criteria</h3>
            <p className="muted small">Version-controlled: verify each value against the specified edition of the standard.</p>
            <SchemaForm schema={c.schema} def="Criteria" value={p.criteria} onChange={(v) => sub(c, "criteria", v)} />
          </div>) },
      ]} />
  );
}

const FLOW_UNITS = ["kg/s", "kg/h", "Am3/h", "Nm3/h", "Sm3/h", "MMSCFD"];
const unitLabel = (u: string) => u.replace("m3", "m³");
const small = { height: 26, padding: "0 8px", minWidth: 0 } as const;
const mid = { verticalAlign: "middle" } as const;

export function GasCasesPage(c: Ctx) {
  const p = c.project;
  const [comps, setComps] = useState<Json[]>([]);
  const [add, setAdd] = useState("");
  useEffect(() => { api.components().then(setComps).catch(() => undefined); }, []);
  const gas = p.gas.components as Record<string, number>;
  const total = Object.values(gas).reduce((a, b) => a + Number(b || 0), 0);
  const setGas = (g: Record<string, number>) => sub(c, "gas", { ...p.gas, components: g });
  const setCase = (i: number, k: string, v: unknown) => {
    const cases = p.cases.map((x: Json, j: number) => (j === i ? { ...x, [k]: v } : k === "is_design" && v ? { ...x, is_design: false } : x));
    sub(c, "cases", cases);
  };
  const unused = comps.filter((x) => !(x.key in gas));
  const num = (v: string) => (v === "" ? null : parseFloat(v));
  const nameOf = (k: string) => comps.find((x) => x.key === k)?.name ?? k;
  const cases = (
    <div className="card">
      <h3>Operating cases</h3>
      <div className="scroll">
        <table className="t">
          <thead><tr><th>Design case</th><th>Name</th><th>Suction pressure<span className="u">bara</span></th>
            <th>Suction temperature<span className="u">°C</span></th><th>Discharge pressure<span className="u">bara</span></th>
            <th>Flow<span className="u">in the unit at right</span></th><th>Flow unit</th>
            <th>ηp<span className="u">blank = auto</span></th><th>Measured Td<span className="u">°C (optional)</span></th><th /></tr></thead>
          <tbody>
            {p.cases.map((x: Json, i: number) => (
              <tr key={i} className={i === c.caseIdx ? "sel" : ""}>
                <td style={mid}><input type="radio" checked={x.is_design} onChange={() => setCase(i, "is_design", true)} aria-label={`Design case: ${x.name}`} /></td>
                <td style={mid}><input className="inp" style={{ width: 120 }} value={x.name} aria-label="Case name" onChange={(e) => setCase(i, "name", e.target.value)} /></td>
                {[["suction_pressure_bara", "Suction pressure bara"], ["suction_temperature_c", "Suction temperature °C"],
                  ["discharge_pressure_bara", "Discharge pressure bara"], ["flow_value", "Flow"]].map(([k, l]) => (
                  <td key={k} style={mid}><input className="inp" style={{ width: 90 }} type="number" step="any" value={x[k]} aria-label={`${x.name} ${l}`}
                    onChange={(e) => setCase(i, k, parseFloat(e.target.value || "0"))} /></td>
                ))}
                <td style={mid}><select className="inp" value={x.flow_unit} aria-label={`${x.name} flow unit`} onChange={(e) => setCase(i, "flow_unit", e.target.value)}>
                  {FLOW_UNITS.map((u) => <option key={u} value={u}>{unitLabel(u)}</option>)}
                </select></td>
                <td style={mid}><input className="inp" style={{ width: 76 }} type="number" step="any" placeholder="auto" value={x.polytropic_efficiency ?? ""}
                  aria-label={`${x.name} polytropic efficiency`} onChange={(e) => setCase(i, "polytropic_efficiency", num(e.target.value))} /></td>
                <td style={mid}><input className="inp" style={{ width: 84 }} type="number" step="any" placeholder="–" value={x.measured_discharge_temperature_c ?? ""}
                  aria-label={`${x.name} measured discharge temperature °C`} onChange={(e) => setCase(i, "measured_discharge_temperature_c", num(e.target.value))} /></td>
                <td style={mid}><button className="btn" style={small} disabled={p.cases.length < 2} title={`Remove ${x.name}`} aria-label={`Remove ${x.name}`}
                  onClick={() => sub(c, "cases", p.cases.filter((_: Json, j: number) => j !== i))}>×</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button className="btn" style={{ marginTop: 10 }}
        onClick={() => sub(c, "cases", [...p.cases, { ...p.cases[p.cases.length - 1], name: `Case ${p.cases.length + 1}`, is_design: false }])}>
        Add case</button>
      <p className="muted small">The design case sizes the machine. ηp left blank is estimated from the stage design; a measured discharge temperature
        back-calculates the efficiency for that case.</p>
    </div>
  );
  const composition = (
    <div className="grid">
      <div className="card">
        <h3>Composition · total {fmt(total, 2)} mol %</h3>
        <table className="t">
          <thead><tr><th>Component</th><th className="n">Mole fraction<span className="u">mol %</span></th><th /></tr></thead>
          <tbody>
            {Object.entries(gas).map(([k, v]) => (
              <tr key={k}>
                <td style={mid}>{nameOf(k)}</td>
                <td className="n" style={mid}><input className="inp" style={{ width: 100, textAlign: "right" }} type="number" step="any" value={v} aria-label={`${k} mol %`}
                  onChange={(e) => setGas({ ...gas, [k]: parseFloat(e.target.value || "0") })} /></td>
                <td style={{ ...mid, width: 1 }}><button className="btn" style={small} title={`Remove ${nameOf(k)}`} aria-label={`Remove ${nameOf(k)}`}
                  onClick={() => { const g = { ...gas }; delete g[k]; setGas(g); }}>×</button></td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="row" style={{ marginTop: 10 }}>
          <select className="inp" value={add} onChange={(e) => setAdd(e.target.value)} aria-label="Component to add">
            <option value="" disabled>Add component…</option>
            {unused.map((x) => <option key={x.key} value={x.key}>{x.name}</option>)}
          </select>
          <button className="btn" disabled={!add} onClick={() => { if (add) { setGas({ ...gas, [add]: 1 }); setAdd(""); } }}>Add</button>
        </div>
        <p className="muted small">The composition is normalised to 100 % automatically.</p>
      </div>
      <div className="card">
        <h3>Property model</h3>
        <label className="muted" style={{ display: "flex", flexDirection: "column", gap: 4 }}>Equation of state
          <select className="inp" value={p.gas.backend} onChange={(e) => sub(c, "gas", { ...p.gas, backend: e.target.value })}>
            <option value="pr">Peng-Robinson (built-in)</option>
            <option value="coolprop">CoolProp HEOS (reference)</option>
          </select>
        </label>
        <p className="muted small">Peng-Robinson is fast and used for every module; CoolProp HEOS is the reference multi-parameter model.</p>
      </div>
    </div>
  );
  return (
    <ModulePage title="Gas composition & operating cases"
      lead={<>Mole composition (normalised automatically), property model and all operating cases. The case marked “design” sizes the
        machine; every case is located on the performance map.</>}
      tabs={[
        { id: "cases", label: "Operating cases", badge: p.cases.length, body: () => cases },
        { id: "gas", label: "Gas composition", badge: Object.keys(gas).length, body: () => composition },
      ]} />
  );
}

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

const MAP_VIEWS = ["head", "pressure_ratio", "eta_p", "power_kw"] as const;

/** The bundle machine inputs (also on Cases & bundles), for the Machine stage. */
function BundleMachineTab({ c }: { c: Ctx }) {
  const book = c.project.case_book;
  const bi = Math.min(book.active_bundle ?? 0, book.bundles.length - 1);
  const b = book.bundles[bi];
  const setBundle = (nb: Json) => c.setProject({ ...c.project, case_book: { ...book, bundles: book.bundles.map((x: Json, i: number) => (i === bi ? nb : x)) } });
  return <>
    <MachineEditor b={b} setBundle={setBundle} fixed={machineState(c.project, bi)} used={c.results?.bundle?.index === bi ? c.results.sizing : undefined} />
    <p className="muted small">Changes are used at the next Run all. The cases and the gas of each section are on Cases & bundles.</p>
  </>;
}

export function CompressorPage(c: Ctx) {
  const r = c.results;
  const [view, setView] = useState<(typeof MAP_VIEWS)[number]>("head");
  const [tabReq, setTabReq] = useState<[string | undefined, number]>([undefined, 0]);
  const checks = checksFor(r, ["aero"]);
  const bundleMode = !!c.project?.case_book?.bundle_analysis && (c.project.case_book.bundles?.length ?? 0) > 0;
  const machineTab = bundleMode ? [{ id: "machine", label: "Bundle machine", body: () => <BundleMachineTab c={c} /> }] : [];
  if (!r) return <ModulePage key={`n${tabReq[1]}`} initial={tabReq[0]} title="Selection & performance" tabs={[{ id: "r", label: "Results", body: () => <>
    <FixMachineCard c={c} onEdit={() => setTabReq(["machine", tabReq[1] + 1])} /><NeedRun results={r} /></> }, ...machineTab]} />;
  const sz = r.sizing;
  const pm = r.performance_map;
  const key = view === "head" ? "head_kj_kg" : view;
  const ylab: Record<string, string> = { head: "Polytropic head (kJ/kg)", pressure_ratio: "Pressure ratio", eta_p: "Polytropic efficiency ηp", power_kw: "Power (kW)" };
  const opKey: Record<string, string> = { head: "head_kj_kg", pressure_ratio: "", eta_p: "eta_p", power_kw: "power_kw" };
  const ops = r.operating_points.filter((o: Json) => o.q_am3_h);
  const results = () => <>
    {bundleMode && <FixMachineCard c={c} onEdit={() => setTabReq(["machine", tabReq[1] + 1])} />}
    <Kpis items={[["Configuration", sz.configuration], ["Recommended type", sz.type_selection.recommended],
      ["Speed", `${fmt(sz.speed_rpm, 0)} rpm`], ["Impeller D2", `${fmt(sz.impeller_diameter_m * 1e3, 0)} mm`],
      ["Tip speed", `${fmt(sz.tip_speed_m_s, 1)} m/s`], ["Machine Mach", fmt(sz.machine_mach, 3)],
      ["Polytropic head", `${fmt(sz.polytropic_head_total_j_kg / 1e3, 1)} kJ/kg`], ["ηp overall", fmt(sz.polytropic_efficiency_overall, 3)],
      ["Shaft power", `${fmt(sz.shaft_power_kw, 0)} kW`], ["Driver rating", `${fmt(sz.driver_rating_kw, 0)} kW`],
      ["Specific speed Ns", fmt(sz.specific_speed, 3)], ["Specific diameter Ds", fmt(sz.specific_diameter, 2)]]} />
    <div className="card">
      <h3>Performance map</h3>
      <div className="chips">{MAP_VIEWS.map((v) =>
        <button key={v} className={`chip ${view === v ? "on" : ""}`} onClick={() => setView(v)}>{ylab[v]}</button>)}</div>
      <Plot height={420} data={[
        ...pm.lines.map((l: Json, i: number) => ({ x: l.points.map((p: Json) => p.q_am3_h), y: l.points.map((p: Json) => p[key]),
          mode: "lines", name: `${fmt(l.speed_frac * 100, 0)} % (${fmt(l.speed_rpm, 0)} rpm)`, line: { color: SERIES[0], width: 1.2 + 0.4 * (i % 2) } })),
        { x: pm.surge_line.map((p: Json) => p.q_am3_h), y: pm.surge_line.map((p: Json) => p[key]), name: "Surge limit", mode: "lines",
          line: { color: SERIES[3], width: 2.2 } },
        { x: pm.stonewall_line.map((p: Json) => p.q_am3_h), y: pm.stonewall_line.map((p: Json) => p[key]), name: "Stonewall", mode: "lines",
          line: { color: SERIES[5], dash: "dash" } },
        ...(opKey[view] ? [{ x: ops.map((o: Json) => o.q_am3_h), y: ops.map((o: Json) => o[opKey[view]]), text: ops.map((o: Json) => o.case),
          mode: "markers+text", textposition: "top right", name: "Operating cases", marker: { color: SERIES[1], size: 10 } }] : []),
      ]} layout={{ legend_pos: "outside", xaxis: { title: "Suction volume flow (Am³/h)" }, yaxis: { title: ylab[view] } }} />
      {!opKey[view] && <p className="muted small">Operating cases are shown on the head, efficiency and power views.</p>}
    </div>
    <div className="card" style={{ marginTop: 14 }}>
      <h3>Operating cases on the map</h3>
      <Table rows={r.operating_points}
        rowClass={(o) => (r.operating_points.indexOf(o) === c.caseIdx ? "sel" : o.feasible === false ? "attention" : "")}
        cols={[["Case", (o) => o.case], ["Speed %", (o) => (o.speed_frac ?? NaN) * 100],
          ["Speed rpm", (o) => o.speed_rpm, 0], ["ηp", (o) => o.eta_p, 3], ["Discharge pressure bara", (o) => o.discharge_bara, 2],
          ["Discharge T °C", (o) => o.discharge_c], ["Power kW", (o) => o.power_kw, 0], ["Surge margin %", (o) => (o.surge_margin ?? NaN) * 100],
          ["Notes", (o) => (o.notes ?? []).join("; ") || (o.feasible === false ? "Outside the map" : "–")]]} />
      <p className="muted small">The case picked in the top bar is highlighted; cases outside the map are tinted.</p>
    </div>
  </>;
  const stages = () => <>
    <div className="card">
      <h3>Stage-by-stage design</h3>
      <Table rows={sz.stages} cols={[["Stage", (s) => String(s.index + 1)], ["Section", (s) => String(s.section + 1)],
        ["Flow coefficient φ", (s) => s.phi, 4], ["Head coefficient ψ", (s) => s.psi, 3], ["ηp", (s) => s.eta, 3],
        ["Inlet flow m³/s", (s) => s.Q_in_m3_s, 3], ["Inlet pressure bara", (s) => s.P_in_bara, 2], ["Outlet pressure bara", (s) => s.P_out_bara, 2],
        ["Inlet T °C", (s) => s.T_in_c], ["Outlet T °C", (s) => s.T_out_c], ["Power kW", (s) => s.power_kw, 0]]} />
    </div>
    <div className="card" style={{ marginTop: 14, maxWidth: 720 }}>
      <h3>Compressor type screening</h3>
      <p>Suction flow {fmt(sz.type_selection.suction_flow_am3_h, 0)} Am³/h → <strong>{sz.type_selection.recommended}</strong></p>
      <Table rows={Object.entries(sz.type_selection.ranges_am3_h)} cols={[["Type", (x) => x[0]],
        ["From Am³/h", (x) => x[1][0], 0], ["To Am³/h", (x) => x[1][1], 0]]} />
      {sz.type_selection.notes.map((n: string) => <p key={n} className="muted">{n}</p>)}
    </div>
  </>;
  return (
    <>
      <Register traces={[sz.trace, pm.trace]} />
      <ModulePage key={`r${tabReq[1]}`} initial={tabReq[0]} title="Selection & performance" checks={checks}
        lead={<>Type selection, preliminary sizing (stages, speed, diameter, sections and casings), stage design and the stage-stacked
          performance map with surge and stonewall limits. Design limits are set on Design basis.</>}
        tabs={[
          { id: "results", label: "Results", body: results },
          { id: "stages", label: "Stages & type", badge: sz.stages.length, body: stages },
          { id: "checks", label: "Checks", badge: checks.length || "", body: () => <Checks items={checks} /> },
          { id: "how", label: "How it is calculated", body: () => <><Trace trace={sz.trace} /><Trace trace={pm.trace} /></> },
          ...machineTab,
        ]} />
    </>
  );
}

// ------------------------------------------------------------------ mechanical
