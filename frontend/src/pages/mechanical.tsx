import { useState } from "react";
import { fmt, type Json } from "../api";
import { Register } from "../components/Calc";
import { Plot, SERIES } from "../components/Plot";
import { RotorModel } from "../components/RotorModel";
import { SchemaForm } from "../components/SchemaForm";
import { MODULES } from "../modules";
import { Lazy, NeedRun, cas, sub, RotorView, Kpis, Table, Trace, ModulePage, Checks, Toc, checksFor, type Ctx } from "./common";

const mod = (id: string) => MODULES.find((m) => m.id === id)!;
/** Format without a "-0" for values that round to zero. */
const f = (v: number, nd = 1) => { const t = fmt(v, nd); return /^-0([.,]0*)?$/.test(t) ? t.slice(1) : t; };
const pf = (ok: boolean) => (ok ? "pass" : "fail") as "pass" | "fail";

export function RotorPage(c: Ctx) {
  const k = cas(c);
  const [mode, setMode] = useState(-1);
  if (!k) return <NeedRun results={c.results} />;
  const rot = k.rotor;
  const sh = k.shaft;
  const lat = k.lateral;
  const fw = (lat.modes_at_mcs ?? []).filter((m: Json) => m.shape).slice(0, 6);
  const modeShape = mode >= 0 && fw[mode] ? { z: lat.z_m, shape: fw[mode].shape, whirl: fw[mode].whirl } : null;
  const scene = c.results.scene;
  const mp = k.mass_properties;
  const cr = c.project.criteria ?? {};
  const sfMin = cr.shaft_fatigue_safety_min ?? 1.5, syMin = cr.shaft_yield_safety_min ?? 1.5;
  const checks = checksFor(c.results, mod("rotor").checks);
  const traces = [rot.trace, sh.trace];
  const zMax = Math.max(...sh.points.map((p: Json) => p.z_m));
  // impeller i is stage i of the machine; stages of a back-to-back section have direction -1 and are drawn mirrored
  const stagesAll: Json[] = c.results.sizing?.stages ?? [];
  const mirrored = new Set<string>(stagesAll.map((s: Json, i: number) => (s.direction === -1 ? `Impeller ${(s.index ?? i) + 1}` : "")).filter(Boolean));
  const wall = (rot.sections ?? []).some((s: Json) => s.label === "Division wall");
  const nSec = new Set(stagesAll.map((s: Json) => s.section ?? 0)).size;

  const results = () => <>
    <Kpis items={[["Rotor mass", `${f(mp.mass_kg, 0)} kg`], ["Centre of gravity", `${f(mp.cg_m * 1e3, 0)} mm`],
      ["Polar inertia Ip", `${f(mp.ip_kgm2, 2)} kg·m²`], ["Transverse inertia It at CG", `${f(mp.it_cg_kgm2, 1)} kg·m²`], ["Bearing span", `${f(rot.bearing_span_m * 1e3, 0)} mm`],
      ["Span / D", f(rot.span_to_diameter, 2)], ["Shaft at impellers", `${f(rot.shaft_diameter_impellers_m * 1e3, 0)} mm`],
      ["Journal", `${f(rot.journal_diameter_m * 1e3, 0)} mm`], ["Torque", `${f(rot.casing_torque_nm, 0)} N·m`],
      ["Balance piston", `${f(rot.balance_piston_diameter_m * 1e3, 0)} mm`], ["Residual thrust", `${f(rot.thrust.residual_n / 1e3, 1)} kN`],
      ["Min fatigue SF", f(sh.min_fatigue_safety, 2), `limit ≥ ${sfMin}`, pf(sh.min_fatigue_safety >= sfMin)],
      ["Min yield SF", f(sh.min_yield_safety, 2), `transient torque · limit ≥ ${syMin}`, pf(sh.min_yield_safety >= syMin)],
      ["Mid-span sag", `${f(sh.midspan_sag_um, 1)} µm`]]} />
    <Toc items={[["rot-layout", "Rotor layout"], ["rot-plots", "Moments and safety factors"], ["rot-stress", "Stress table"]]} />
    <div className="card" id="rot-layout"><h3>Rotor layout</h3>
      <RotorModel rotor={rot} z={lat.z_m} cg={mp.cg_m} h={250} mirrored={mirrored} />
      <p className="muted small">{nSec > 1 && <>{stagesAll.length} impellers in {nSec} sections on one shaft
        {mirrored.size > 0 ? `; impellers ${[...mirrored].map((x) => x.replace("Impeller ", "")).join(", ")} face the other way (back-to-back section, drawn mirrored)` : ""}
        {wall ? "; the division wall separates the sections" : ""}. </>}The 3D model with the mode shapes at MCS is in the 3D model tab.</p></div>
    <div className="grid" style={{ marginTop: 14 }} id="rot-plots">
      <div className="card">
        <h3>Bending moment and torque</h3>
        <Plot data={[
          { x: sh.moment_diagram.z_m, y: sh.moment_diagram.moment_nm, name: "Gravity bending moment", mode: "lines" },
          { x: sh.moment_diagram.z_m, y: sh.moment_diagram.torque_nm, name: "Torque", mode: "lines", yaxis: "y2" },
        ]} layout={{ xaxis: { title: "Axial position z (m)" }, yaxis: { title: "Bending moment (N·m)" }, yaxis2: { overlaying: "y", side: "right", title: "Torque (N·m)" }, legend_pos: "below" }} />
      </div>
      <div className="card">
        <h3>Shaft safety factors</h3>
        <Plot data={[
          { x: sh.points.map((p: Json) => p.z_m), y: sh.points.map((p: Json) => p.fatigue_safety), name: "Fatigue (DE-Goodman)", mode: "markers+lines" },
          { x: sh.points.map((p: Json) => p.z_m), y: sh.points.map((p: Json) => Math.min(p.yield_safety, 100)), name: "Yield (transient torque)", mode: "markers+lines" },
        ]} layout={{ xaxis: { title: "Axial position z (m)" }, yaxis: { title: "Safety factor", type: "log" },
          shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: sfMin, y1: sfMin, line: { color: SERIES[3], dash: "dash" } }],
          legend_pos: "below", annotations: [{ x: zMax, y: sfMin * 1.08, text: `limit ${sfMin}`, align: "right", color: SERIES[3] }] }} />
        <p className="muted small">Dashed line: minimum safety factor {sfMin} (project criteria). Yield safety factors above 100 are drawn at 100.</p>
      </div>
    </div>
    <div className="card" style={{ marginTop: 14 }} id="rot-stress">
      <h3>Stress at shoulders and sections</h3>
      <Table rows={sh.points} rowClass={(p) => (p.fatigue_safety < sfMin || p.yield_safety < syMin ? "fail" : "")}
        cols={[["z mm", (p) => p.z_m * 1e3, 0], ["Type", (p) => p.kind], ["d mm", (p) => p.d_mm, 0], ["Kt b", (p) => p.kt_bending, 2],
        ["Kf", (p) => p.kf, 2], ["M N·m", (p) => p.moment_nm, 0], ["T N·m", (p) => p.torque_nm, 0], ["σb MPa", (p) => p.bending_mpa, 2],
        ["τ MPa", (p) => p.torsion_mpa, 1], ["σvm MPa", (p) => p.von_mises_mpa, 1], ["Se MPa", (p) => p.Se_mpa, 0],
        ["SF fatigue", (p) => p.fatigue_safety, 2], ["SF yield", (p) => p.yield_safety, 2]]} />
      <p className="muted small">z axial position · d shaft diameter · Kt b bending stress concentration · Kf fatigue notch factor · M bending moment · T torque ·
        σb bending stress · τ torsional shear stress · σvm von Mises stress · Se endurance limit · SF safety factor. Rows below the limit are tinted.</p>
    </div>
  </>;

  const geometry = () => <>
    <div className="grid" style={{ marginTop: 0 }}>
      <div className="card">
        <h3>Shaft sections</h3>
        <Table rows={rot.sections} cols={[["Section", (s) => s.label], ["z0 mm", (s) => s.z0_m * 1e3, 0], ["z1 mm", (s) => s.z1_m * 1e3, 0],
          ["OD mm", (s) => s.od_m * 1e3, 0], ["ID mm", (s) => s.id_m * 1e3, 0]]} />
      </div>
      <div className="card">
        <h3>Attached masses</h3>
        <Table rows={rot.masses} cols={[["Item", (m) => m.label], ["z mm", (m) => m.z_m * 1e3, 0], ["Mass kg", (m) => m.mass_kg],
          ["Ip kg·m²", (m) => m.ip_kgm2, 3], ["It kg·m²", (m) => m.it_kgm2, 3]]} />
      </div>
    </div>
  </>;

  const model3d = () => (
    <div className="card">
      <div className="row" style={{ marginBottom: 8 }}>
        <h3 style={{ margin: 0 }}>3D rotor</h3>
        <div className="chips" style={{ margin: 0 }}>
          <button className={`chip ${mode < 0 ? "on" : ""}`} onClick={() => setMode(-1)}>Static</button>
          {fw.map((m: Json, i: number) => <button key={i} className={`chip ${mode === i ? "on" : ""}`} onClick={() => setMode(i)}>
            {m.whirl === "backward" ? "Backward" : "Forward"} {f(m.freq_cpm, 0)} cpm, log dec {f(m.logdec, 2)}</button>)}
        </div>
      </div>
      {scene && <Lazy><RotorView scene={scene} mode={modeShape} /></Lazy>}
      <p className="muted">Drag to orbit, scroll to zoom. Mode animation shows the whirl orbits (green forward, orange backward) and the deflected centreline of the damped mode at MCS (amplitude exaggerated).</p>
      <RotorModel rotor={rot} z={lat.z_m} cg={mp.cg_m} h={250} mirrored={mirrored} modes={modeShape ? [{ shape: modeShape.shape, whirl: modeShape.whirl, label: `${fw[mode].whirl} ${f(fw[mode].freq_cpm, 0)} cpm`, color: modeShape.whirl === "backward" ? "#e5732e" : "#30a46c" }] : []} />
    </div>
  );

  return (
    <ModulePage title="Rotor assembly & shaft design" checks={checks} extra={<Register traces={traces} />}
      lead={<>Parametric stepped shaft with impellers, balance piston, seals, journals, thrust collar and coupling; mass properties, thrust balance, stresses,
        fatigue and deflection. Override the geometry in the Inputs tab.</>}
      tabs={[
        { id: "results", label: "Results", body: results },
        { id: "inputs", label: "Inputs", body: () => <div className="card"><h3>Shaft design inputs</h3>
          <p className="muted small">Leave a field blank to let the app size it. Run the analysis again to apply.</p>
          <SchemaForm schema={c.schema} def="ShaftDesign" value={c.project.shaft} onChange={(v) => sub(c, "shaft", v)} /></div> },
        { id: "checks", label: "Checks", badge: checks.length || "", body: () => <Checks items={checks} /> },
        { id: "how", label: "How it is calculated", body: () => <>{traces.map((t, i) => <Trace key={i} trace={t} />)}</> },
        { id: "geometry", label: "Sections & masses", body: geometry },
        { id: "3d", label: "3D model", body: model3d },
      ]} />
  );
}

const COEF: Record<"k" | "c", { keys: string[]; label: string; unit: string; scale: number }> = {
  k: { keys: ["kxx", "kyy", "kxy", "kyx"], label: "Stiffness", unit: "MN/m", scale: 1e-6 },
  c: { keys: ["cxx", "cyy", "cxy", "cyx"], label: "Damping", unit: "kN·s/m", scale: 1e-3 },
};

export function BearingsSealsPage(c: Ctx) {
  const k = cas(c);
  const [coef, setCoef] = useState<"k" | "c">("k");
  const [bSel, setBSel] = useState(0);
  if (!k) return <NeedRun results={c.results} />;
  const brg = k.bearings.bearings;
  const seals = k.seals;
  const cond = seals.end_seals.conditioning;
  const names = Object.keys(brg);
  const bn = names[Math.min(bSel, names.length - 1)];
  const b = brg[bn];
  const co = COEF[coef];
  const traces = co.keys.map((kk, j) => ({ x: b.speeds_rpm, y: b.rows.map((r: Json) => r[kk] * co.scale), name: kk.toUpperCase()[0] + kk.slice(1),
    mode: "lines+markers", line: { color: SERIES[j] } }));
  const mcs = k.lateral?.speeds?.mcs_rpm;
  const near = mcs ? b.speeds_rpm.reduce((bi: number, s: number, i: number) => (Math.abs(s - mcs) < Math.abs(b.speeds_rpm[bi] - mcs) ? i : bi), 0) : -1;
  const cr = c.project.criteria ?? {};
  const film = cr.bearing_min_film_um ?? 15, bab = cr.bearing_max_babbitt_c ?? 110, bpMax = cr.seal_balance_piston_leakage_max_pct ?? 3;
  const rated = Object.entries(k.bearing_rated) as [string, Json][];
  const hmin = rated.reduce((a, x) => (x[1].h_min_m < a[1].h_min_m ? x : a));
  const tb = rated.reduce((a, x) => (x[1].babbitt_temperature_est_c > a[1].babbitt_temperature_est_c ? x : a));
  const checks = checksFor(c.results, mod("bearings").checks);
  const tr = [k.bearings.trace, seals.trace];

  const results = () => <>
    <Kpis items={[
      ["Lowest film thickness", `${f(hmin[1].h_min_m * 1e6, 1)} µm`, `${hmin[0]} at MCS · limit ≥ ${film} µm`, pf(hmin[1].h_min_m * 1e6 >= film)],
      ["Highest babbitt temperature", `${f(tb[1].babbitt_temperature_est_c, 0)} °C`, `${tb[0]} · screening estimate · criterion ≤ ${bab} °C`, tb[1].babbitt_temperature_est_c > bab ? "attention" : "pass"],
      ["Bearing power loss", `${f(rated.reduce((a, x) => a + x[1].power_loss_kw, 0), 1)} kW`, "journal bearings, total at MCS"],
      ["Residual thrust", `${f(k.rotor.thrust.residual_n / 1e3, 1)} kN`, `design load ${f(k.rotor.thrust.thrust_bearing_load_n / 1e3, 1)} kN`],
      ["Balance piston leakage", `${f(seals.balance_piston.leakage_pct, 2)} %`, `limit ≤ ${bpMax} %`, pf(seals.balance_piston.leakage_pct <= bpMax)],
      ...(cond ? [["Superheat margin", `${f(cond.superheat_margin_c, 1)} °C`, cond.heater_required ? "seal gas heater required" : "no seal gas heater needed", pf(!cond.heater_required)] as [string, string, string, "pass" | "fail"]] : []),
    ]} />
    <Toc items={[["brg-coef", "Dynamic coefficients"], ["brg-perf", "Performance at MCS"], ["brg-seals", "Seals"]]} />
    <div className="grid" id="brg-coef">
      <div className="card">
        <h3>Bearing dynamic coefficients against speed</h3>
        <div className="toolbar">
          <div className="seg">{names.map((n, i) => <button key={n} className={bn === n ? "on" : ""} onClick={() => setBSel(i)}>{n}</button>)}</div>
          <div className="seg">{(["k", "c"] as const).map((q) => <button key={q} className={coef === q ? "on" : ""} onClick={() => setCoef(q)}>{COEF[q].label} ({COEF[q].unit})</button>)}</div>
        </div>
        <Plot data={traces} layout={{ title: bn, xaxis: { title: "Speed (rpm)" }, yaxis: { title: `${co.label} (${co.unit})` }, legend_pos: "below" }} />
      </div>
      <div className="card">
        <h3>{co.label} coefficients, {bn}</h3>
        <Table rows={b.speeds_rpm.map((s: number, i: number) => ({ s, i, ...b.rows[i] }))} rowClass={(r) => (r.i === near ? "sel" : "")}
          cols={[["Speed rpm", (r) => r.s, 0], ...co.keys.map((kk): [string, (r: Json) => unknown, number] => [`${kk.toUpperCase()[0]}${kk.slice(1)} ${co.unit}`, (r) => r[kk] * co.scale, coef === "k" ? 1 : 2])]} />
        {near >= 0 && <p className="muted small">Highlighted: the speed nearest MCS ({f(mcs, 0)} rpm).</p>}
      </div>
    </div>
    <div className="grid" style={{ marginTop: 14 }} id="brg-perf">
      <div className="card">
        <h3>Journal bearing performance at MCS</h3>
        <Table rows={rated} rowClass={(x) => (x[1].h_min_m * 1e6 < film ? "fail" : "")} cols={[["Bearing", (x) => x[0]], ["Load N", (x) => x[1].load_n, 0],
          ["Unit load MPa", (x) => x[1].unit_load_mpa, 2], ["U m/s", (x) => x[1].surface_speed_m_s, 0], ["ε", (x) => x[1].eccentricity, 3],
          ["hmin µm", (x) => x[1].h_min_m * 1e6, 1], ["Loss kW", (x) => x[1].power_loss_kw, 1], ["Oil L/min", (x) => x[1].oil_flow_l_min, 0],
          ["Babbitt °C (est.)", (x) => x[1].babbitt_temperature_est_c, 0]]} />
        <p className="muted small">U journal surface speed · ε eccentricity ratio · hmin minimum film thickness · babbitt temperature is a screening estimate.</p>
      </div>
      <div className="card">
        <h3>Thrust bearing</h3>
        <Table rows={[k.rotor.thrust]} cols={[["Gross kN", (t) => t.gross_impeller_n / 1e3, 1], ["Piston kN", (t) => t.balance_piston_n / 1e3, 1],
          ["Residual kN", (t) => t.residual_n / 1e3, 1], ["Design load kN", (t) => t.thrust_bearing_load_n / 1e3, 1],
          ["Collar mm", (t) => t.collar_diameter_m * 1e3, 0]]} />
        <p className="muted small">Gross impeller thrust, balance piston force, residual thrust, thrust bearing design load and collar diameter.</p>
      </div>
    </div>
    <div className="grid" style={{ marginTop: 14 }} id="brg-seals">
      <div className="card">
        <h3>Labyrinths and aerodynamic cross-coupling</h3>
        <Table rows={seals.labyrinths} cols={[["Stage", (x) => String(x.stage)], ["Eye Ø mm", (x) => x.eye_diameter_mm, 0],
          ["Clearance mm", (x) => x.eye_clearance_mm, 3], ["Eye leak %", (x) => x.eye_leakage_pct, 2], ["Interstage kg/s", (x) => x.interstage_leakage_kg_s, 3],
          ["Wachel q MN/m", (x) => x.wachel_q_n_m / 1e6, 3]]} />
        <p>Balance piston Ø {f(seals.balance_piston.diameter_mm, 0)} mm · leakage {f(seals.balance_piston.leakage_pct, 2)} % ·
          total cross-coupling Qa {f(seals.total_wachel_q_n_m / 1e6, 2)} MN/m</p>
      </div>
      <div className="card">
        <h3>Shaft-end seals: {String(seals.end_seals.type).replace(/_/g, " ")}</h3>
        {cond ? (
          <Table rows={[
            ["Seal pressure", `${f(seals.end_seals.seal_pressure_bara, 2)} bara`],
            ["Primary leakage per seal", `${f(seals.end_seals.primary_leakage_nm3_h_per_seal, 1)} Nm³/h`],
            ["Seal gas supply (total)", `${f(seals.end_seals.seal_gas_supply_nm3_h_total, 0)} Nm³/h`],
            ["Hydrocarbon dew point at supply", `${f(cond.hydrocarbon_dew_point_c)} °C`],
            ["Supply temperature", `${f(cond.supply_temperature_c)} °C`],
            ["Temperature after expansion (JT)", `${f(cond.temperature_after_expansion_c)} °C`],
            ["Superheat margin", `${f(cond.superheat_margin_c)} °C`],
            ["Heater required", cond.heater_required ? "yes" : "no"],
            ["Condensation risk after expansion", cond.condensation_risk_after_expansion ? "yes" : "no"],
          ]} cols={[["Item", (x) => x[0]], ["Value", (x) => x[1]]]} />
        ) : <p className="muted">No dry gas seal conditioning for this seal type.</p>}
      </div>
    </div>
  </>;

  return (
    <ModulePage title="Bearings & seals" checks={checks} extra={<Register traces={tr} />}
      lead={<>Hydrodynamic journal bearings (short-bearing Reynolds solution with pad equilibrium), thrust bearing, labyrinths, balance piston,
        aerodynamic cross-coupling and dry-gas-seal gas conditioning.</>}
      tabs={[
        { id: "results", label: "Results", body: results },
        { id: "inputs", label: "Inputs", body: () => <div className="grid">
          <div className="card"><h3>Bearing inputs</h3>
            <SchemaForm schema={c.schema} def="BearingDesign" value={c.project.bearings} onChange={(v) => sub(c, "bearings", v)} /></div>
          <div className="card"><h3>Seal inputs</h3>
            <SchemaForm schema={c.schema} def="SealDesign" value={c.project.seals} onChange={(v) => sub(c, "seals", v)} /></div></div> },
        { id: "checks", label: "Checks", badge: checks.length || "", body: () => <Checks items={checks} /> },
        { id: "how", label: "How it is calculated", body: () => <>{tr.map((t, i) => <Trace key={i} trace={t} />)}</> },
      ]} />
  );
}

// ------------------------------------------------------------------ dynamics
/** Download buttons for the lateral / stability / torsional analysis reports (full-level run on the server). */
