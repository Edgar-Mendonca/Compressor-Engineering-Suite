// 0.7.3: Rotor, shaft & thrust and Bearings (views Rotor and Bearings, under Mechanical) on the page kit.
import { useState } from "react";
import { fmt, type Json } from "../api";
import { Register } from "../components/Calc";
import { RotorModel } from "../components/RotorModel";
import { CheckBar, colsOf, EmptyState, Field, Fold, foldMeta, InputsPanel, KitPage, KpiStrip, PageHeader, Panel, ResultTable, Seg, Skeleton, SplitLayout,
  usePageTab, type KItem } from "../kit/kit";
import { SchemaFields } from "../kit/schema";
import { MODULES } from "../modules";
import { Lazy, cas, sub, RotorView, checksFor, type Ctx } from "./common";
import { Chart, ChecksTable, HowTab, ncol, nz, pc, tcol } from "./kc2";

const mod = (id: string) => MODULES.find((m) => m.id === id)!;
/** Format without a "-0" for values that round to zero. */
const f = (v: number, nd = 1) => nz(fmt(v, nd));
const st = (ok: boolean): KItem["state"] => (ok ? "ok" : "fail");

function Casings({ c }: { c: Ctx }) {
  const casings: Json[] = c.results?.casings ?? [];
  return casings.length > 1 ? <Seg value={String(c.casing)} items={casings.map((x, i) => [String(i), x.label ?? `Casing ${i + 1}`] as [string, string])} onChange={(v) => c.setCasing(Number(v))} label="Casing" /> : null;
}

// ------------------------------------------------------------------ rotor
export function RotorPage(c: Ctx) {
  const k = cas(c);
  const [mode, setMode] = useState(-1);
  const checks = checksFor(c.results, mod("rotor").checks);
  const tabs = [{ id: "results", label: "Results" }, { id: "geometry", label: "Sections & masses" }, { id: "3d", label: "3D model" },
    { id: "checks", label: "Checks", n: checks.length || "" }, { id: "how", label: "How it is calculated" }];
  const [tab, setTab] = usePageTab("rotor", tabs);
  const header = <PageHeader crumb={["Mechanical"]} title="Rotor, shaft & thrust" help="c2-rotor" tabs={tabs} tab={tab} onTab={setTab} tools={<Casings c={c} />} />;
  const shaftFold = <Fold id="shaft" title="Shaft design" help="c2-rot-in" meta={<span>blank = sized</span>}>
    <p>Leave a field blank to let the app size it. Run the analysis again to apply.</p>
    <SchemaFields schema={c.schema} def="ShaftDesign" value={c.project.shaft} onChange={(v) => sub(c, "shaft", v)} />
  </Fold>;
  if (!k) return <KitPage id="rotor">{header}<CheckBar items={checks} />
    <SplitLayout page="rotor" left={<InputsPanel page="rotor">{shaftFold}</InputsPanel>} right={c.running ? <Skeleton caption="Running the analysis · rotor and shaft" />
      : <EmptyState text="This page shows the rotor layout, mass properties, thrust balance, shaft stresses, fatigue and deflection once the analysis has run." />} /></KitPage>;
  const rot = k.rotor;
  const sh = k.shaft;
  const lat = k.lateral;
  const fw = (lat.modes_at_mcs ?? []).filter((m: Json) => m.shape).slice(0, 6);
  const modeShape = mode >= 0 && fw[mode] ? { z: lat.z_m, shape: fw[mode].shape, whirl: fw[mode].whirl } : null;
  const scene = c.results.scene;
  const mp = k.mass_properties;
  const cr = c.project.criteria ?? {};
  const sfMin = cr.shaft_fatigue_safety_min ?? 1.5, syMin = cr.shaft_yield_safety_min ?? 1.5;
  const traces = [rot.trace, sh.trace];
  const zMax = Math.max(...sh.points.map((p: Json) => p.z_m));
  // impeller i is stage i of the machine; stages of a back-to-back section have direction -1 and are drawn mirrored
  const stagesAll: Json[] = c.results.sizing?.stages ?? [];
  const mirrored = new Set<string>(stagesAll.map((s: Json, i: number) => (s.direction === -1 ? `Impeller ${(s.index ?? i) + 1}` : "")).filter(Boolean));
  const wall = (rot.sections ?? []).some((s: Json) => s.label === "Division wall");
  const nSec = new Set(stagesAll.map((s: Json) => s.section ?? 0)).size;
  const fOk = sh.min_fatigue_safety >= sfMin, yOk = sh.min_yield_safety >= syMin;

  const inputs = (
    <InputsPanel page="rotor">
      <Fold id="rotor" title="Rotor model" help="c2-rot-layout" meta={<span>calculated</span>}>
        <Field label="Rotor mass" sym="m" value={mp.mass_kg} unit="kg" nd={0} calc hint="Mass properties" />
        <Field label="Centre of gravity" sym={<>z<sub>CG</sub></>} value={mp.cg_m * 1e3} unit="mm" nd={0} calc />
        <Field label="Polar inertia" sym="Ip" value={mp.ip_kgm2} unit="kg·m²" nd={2} calc />
        <Field label="Transverse inertia at CG" sym="It" value={mp.it_cg_kgm2} unit="kg·m²" nd={1} calc />
        <Field label="Bearing span" sym="L" value={rot.bearing_span_m * 1e3} unit="mm" nd={0} calc hint="Centre to centre" />
        <Field label="Span / diameter" sym="L/D" value={rot.span_to_diameter} unit="-" nd={2} calc />
        <Field label="Shaft at impellers" sym="d" value={rot.shaft_diameter_impellers_m * 1e3} unit="mm" nd={0} calc />
        <Field label="Journal diameter" sym={<>D<sub>j</sub></>} value={rot.journal_diameter_m * 1e3} unit="mm" nd={0} calc />
        {rot.centre_drum
          ? <Field label="Centre drum" sym={<>D<sub>cd</sub></>} value={rot.centre_drum.diameter_m * 1e3} unit="mm" nd={0} calc hint="Back-to-back: no end piston, the drum balances the thrust" />
          : <Field label="Balance piston" sym={<>D<sub>bp</sub></>} value={rot.balance_piston_diameter_m * 1e3} unit="mm" nd={0} calc />}
        <Field label="Casing torque" sym="T" value={rot.casing_torque_nm} unit="N·m" nd={0} calc />
      </Fold>
      {shaftFold}
    </InputsPanel>
  );

  const results = <>
    <KpiStrip items={[{ label: "Rotor mass", value: mp.mass_kg, unit: "kg", nd: 0 }, { label: "Bearing span", value: rot.bearing_span_m * 1e3, unit: "mm", nd: 0, sub: `span / D ${f(rot.span_to_diameter, 2)}` },
      { label: "Residual thrust", value: rot.thrust.residual_n / 1e3, unit: "kN", nd: 1 },
      { label: "Min fatigue SF", value: sh.min_fatigue_safety, nd: 2, state: st(fOk), sub: `limit ≥ ${sfMin}` },
      { label: "Min yield SF", value: sh.min_yield_safety, nd: 2, state: st(yOk), sub: `transient torque · limit ≥ ${syMin}` },
      { label: "Mid-span sag", value: sh.midspan_sag_um, unit: "µm", nd: 1 }]} />
    <Panel title="Rotor layout" sub="To scale, radius exaggerated">
      <div className="darkable"><RotorModel rotor={rot} z={lat.z_m} cg={mp.cg_m} h={250} mirrored={mirrored} /></div>
      <p className="muted" style={{ margin: "6px 0 0", fontSize: 11 }}>{nSec > 1 && <>{stagesAll.length} impellers in {nSec} sections on one shaft
        {mirrored.size > 0 ? `; impellers ${[...mirrored].map((x) => x.replace("Impeller ", "")).join(", ")} face the other way (back-to-back section, drawn mirrored)` : ""}
        {wall ? "; the division wall separates the sections" : ""}. </>}The 3D model with the mode shapes at MCS is in the 3D model tab.</p>
    </Panel>
    <div className="krow">
      <Chart title="Bending moment and torque" sub="Gravity bending moment, rated torque" height={280} data={[
        { x: sh.moment_diagram.z_m, y: sh.moment_diagram.moment_nm, name: "Gravity bending moment", mode: "lines", line: { color: pc(0) } },
        { x: sh.moment_diagram.z_m, y: sh.moment_diagram.torque_nm, name: "Torque", mode: "lines", yaxis: "y2", line: { color: pc(1) } }]}
        layout={{ xaxis: { title: "Axial position z [m]" }, yaxis: { title: "Bending moment M [N·m]" }, yaxis2: { overlaying: "y", side: "right", title: "Torque T [N·m]" } }} />
      <Chart title="Shaft safety factors" sub={`Dashed: minimum ${sfMin} (project criteria); yield above 100 drawn at 100`} height={280} data={[
        { x: sh.points.map((p: Json) => p.z_m), y: sh.points.map((p: Json) => p.fatigue_safety), name: "Fatigue (DE-Goodman)", mode: "markers+lines", line: { color: pc(0) }, marker: { color: pc(0) } },
        { x: sh.points.map((p: Json) => p.z_m), y: sh.points.map((p: Json) => Math.min(p.yield_safety, 100)), name: "Yield (transient torque)", mode: "markers+lines", line: { color: pc(1) }, marker: { color: pc(1) } }]}
        layout={{ xaxis: { title: "Axial position z [m]" }, yaxis: { title: "Safety factor SF [–]", type: "log" },
          shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: sfMin, y1: sfMin, line: { color: pc(3), dash: "dash" } }],
          annotations: [{ x: zMax, y: sfMin * 1.08, text: `limit ${sfMin}`, align: "right", color: pc(3) }] }} />
    </div>
    <ResultTable title="Stress at shoulders and sections" sub="Rows below the limit are marked" rows={sh.points} testid="rotor-stress"
      mark={(p) => (p.fatigue_safety < sfMin || p.yield_safety < syMin ? "fail" : "ok")}
      cols={colsOf([["z mm", (p) => p.z_m * 1e3, 0], ["Type", (p) => p.kind], ["d mm", (p) => p.d_mm, 0], ["Kt b", (p) => p.kt_bending, 2],
        ["Kf", (p) => p.kf, 2], ["M N·m", (p) => p.moment_nm, 0], ["T N·m", (p) => p.torque_nm, 0], ["σb MPa", (p) => p.bending_mpa, 2],
        ["τ MPa", (p) => p.torsion_mpa, 1], ["σvm MPa", (p) => p.von_mises_mpa, 1], ["Se MPa", (p) => p.Se_mpa, 0],
        ["SF fatigue", (p) => p.fatigue_safety, 2], ["SF yield", (p) => p.yield_safety, 2]])}
      foot={<span>z axial position · d shaft diameter · Kt b bending stress concentration · Kf fatigue notch factor · M bending moment · T torque ·
        σb bending stress · τ torsional shear stress · σvm von Mises stress · Se endurance limit · SF safety factor.</span>} />
  </>;

  const geometry = <div className="kscroll"><div className="krow">
    <ResultTable title="Shaft sections" rows={rot.sections} cols={colsOf([["Section", (s) => s.label], ["z0 mm", (s) => s.z0_m * 1e3, 0], ["z1 mm", (s) => s.z1_m * 1e3, 0],
      ["OD mm", (s) => s.od_m * 1e3, 0], ["ID mm", (s) => s.id_m * 1e3, 0]])} />
    <ResultTable title="Attached masses" rows={rot.masses} cols={colsOf([["Item", (m) => m.label], ["z mm", (m) => m.z_m * 1e3, 0], ["Mass kg", (m) => m.mass_kg],
      ["Ip kg·m²", (m) => m.ip_kgm2, 3], ["It kg·m²", (m) => m.it_kgm2, 3]])} />
  </div></div>;

  const model3d = <div className="kscroll">
    <Panel title="3D rotor" sub="Drag to orbit, scroll to zoom" tools={<Seg value={String(mode)} label="Mode" onChange={(v) => setMode(Number(v))}
      items={[["-1", "Static"], ...fw.map((m: Json, i: number) => [String(i), `${m.whirl === "backward" ? "Bwd" : "Fwd"} ${f(m.freq_cpm, 0)} cpm · δ ${f(m.logdec, 2)}`] as [string, string])]} />}>
      {scene && <Lazy><RotorView scene={scene} mode={modeShape} /></Lazy>}
      <p className="muted" style={{ fontSize: 11 }}>Mode animation shows the whirl orbits (green forward, orange backward) and the deflected centreline of the damped mode at MCS (amplitude exaggerated).</p>
      <div className="darkable"><RotorModel rotor={rot} z={lat.z_m} cg={mp.cg_m} h={250} mirrored={mirrored} modes={modeShape ? [{ shape: modeShape.shape, whirl: modeShape.whirl, label: `${fw[mode].whirl} ${f(fw[mode].freq_cpm, 0)} cpm`, color: modeShape.whirl === "backward" ? "#e5732e" : "#30a46c" }] : []} /></div>
    </Panel>
  </div>;

  return (
    <KitPage id="rotor">
      <Register traces={traces} />
      {header}
      <CheckBar items={checks} onShow={() => { setTab("results"); setTimeout(() => document.querySelector("[data-testid=rotor-stress]")?.scrollIntoView({ block: "start" }), 50); return true; }} />
      {tab === "results" ? <SplitLayout page="rotor" left={inputs} right={results} />
        : tab === "geometry" ? geometry : tab === "3d" ? model3d
          : tab === "checks" ? <div className="kscroll"><ChecksTable items={checks} sub="Shaft, thrust and rotor" /></div> : <HowTab traces={traces} />}
    </KitPage>
  );
}

// ------------------------------------------------------------------ bearings
const COEF: Record<"k" | "c", { keys: string[]; label: string; unit: string; scale: number }> = {
  k: { keys: ["kxx", "kyy", "kxy", "kyx"], label: "Stiffness", unit: "MN/m", scale: 1e-6 },
  c: { keys: ["cxx", "cyy", "cxy", "cyx"], label: "Damping", unit: "kN·s/m", scale: 1e-3 },
};
const cap = (kk: string) => kk.toUpperCase()[0] + kk.slice(1);

export function BearingsSealsPage(c: Ctx) {
  const k = cas(c);
  const [coef, setCoef] = useState<"k" | "c">("k");
  const [bSel, setBSel] = useState(0);
  const [prof, setProf] = useState<"t_c" | "p_mpa" | "h_um">("t_c");
  const checks = checksFor(c.results, mod("bearings").checks);
  const tabs = [{ id: "results", label: "Bearings" }, { id: "seals", label: "Seals & cross-coupling" }, { id: "checks", label: "Checks", n: checks.length || "" },
    { id: "how", label: "How it is calculated" }];
  const [tab, setTab] = usePageTab("bearings", tabs);
  const header = <PageHeader crumb={["Mechanical"]} title="Bearings & seals" help="c2-bearings" tabs={tabs} tab={tab} onTab={setTab} tools={<Casings c={c} />} />;
  const inFolds = <>
    <Fold id="brg" title="Bearing inputs" help="c2-brg-in"><SchemaFields schema={c.schema} def="BearingDesign" value={c.project.bearings} onChange={(v) => sub(c, "bearings", v)} /></Fold>
    <Fold id="seal" title="Seal inputs" help="k-seal" open={false}><SchemaFields schema={c.schema} def="SealDesign" value={c.project.seals} onChange={(v) => sub(c, "seals", v)} /></Fold>
  </>;
  if (!k) return <KitPage id="bearings">{header}<CheckBar items={checks} />
    <SplitLayout page="bearings" left={<InputsPanel page="bearings">{inFolds}</InputsPanel>} right={c.running ? <Skeleton caption="Running the analysis · bearings and seals" />
      : <EmptyState text="This page shows the bearing coefficients, film thickness, losses, the thrust bearing and the seals once the analysis has run." />} /></KitPage>;
  const brg = k.bearings.bearings;
  const seals = k.seals;
  const cond = seals.end_seals.conditioning;
  const names = Object.keys(brg);
  const bn = names[Math.min(bSel, names.length - 1)];
  const b = brg[bn];
  const co = COEF[coef];
  const mcs = k.lateral?.speeds?.mcs_rpm;
  const near = mcs ? b.speeds_rpm.reduce((bi: number, s: number, i: number) => (Math.abs(s - mcs) < Math.abs(b.speeds_rpm[bi] - mcs) ? i : bi), 0) : -1;
  const cr = c.project.criteria ?? {};
  const film = cr.bearing_min_film_um ?? 15, bab = cr.bearing_max_babbitt_c ?? 110, bpMax = cr.seal_balance_piston_leakage_max_pct ?? 3;
  const rated = Object.entries(k.bearing_rated) as [string, Json][];
  const hmin = rated.reduce((a, x) => (x[1].h_min_m < a[1].h_min_m ? x : a));
  const tb = rated.reduce((a, x) => (x[1].babbitt_temperature_est_c > a[1].babbitt_temperature_est_c ? x : a));
  const thd = (r: Json) => r?.model === "thd";
  const babLbl = (r: Json) => (thd(r) ? "THD · RTD at 75/75" : "screening estimate");
  const rb = k.bearing_rated[bn];
  const thr: Json | undefined = k.thrust?.film;
  const PROF = { t_c: ["Film temperature", "°C"], p_mpa: ["Pressure (centre line)", "MPa"], h_um: ["Film thickness", "µm"] } as const;
  const tr = [k.bearings.trace, seals.trace];
  const filmOk = hmin[1].h_min_m * 1e6 >= film;
  const nOk = rated.filter((x) => x[1].h_min_m * 1e6 >= film).length;

  const inputs = <InputsPanel page="bearings">
    <Fold id="sel" title={`Bearing · ${bn}`} help="c2-brg-coef" meta={foldMeta(nOk, 0, rated.length - nOk)}>
      <Field label="Bearing" value={String(Math.min(bSel, names.length - 1))} options={names.map((n, i) => [String(i), n])} onChange={(v) => setBSel(Number(v))} />
      {k.bearing_rated[bn] && <>
        <Field label="Load" sym="W" value={k.bearing_rated[bn].load_n} unit="N" nd={0} calc hint="Static, at MCS" />
        <Field label="Unit load" sym="p" value={k.bearing_rated[bn].unit_load_mpa} unit="MPa" nd={2} calc />
        <Field label="Eccentricity ratio" sym="ε" value={k.bearing_rated[bn].eccentricity} unit="-" nd={3} calc />
        <Field label="Minimum film" sym={<>h<sub>min</sub></>} value={k.bearing_rated[bn].h_min_m * 1e6} unit="µm" nd={1} calc hint={`Limit ≥ ${film} µm`}
          state={k.bearing_rated[bn].h_min_m * 1e6 < film ? "error" : undefined} msg={k.bearing_rated[bn].h_min_m * 1e6 < film ? "Below the minimum film thickness." : undefined} />
        <Field label={thd(rb) ? "Babbitt temperature 75/75" : "Babbitt temperature"} value={rb.babbitt_temperature_est_c} unit="°C" nd={0} calc
          hint={`${thd(rb) ? `pad ${rb.babbitt_pad} · peak ${f(rb.babbitt_peak_c, 0)} °C` : "Screening estimate"} · ≤ ${bab} °C`}
          state={rb.babbitt_temperature_est_c > bab ? "attention" : undefined} msg={rb.babbitt_temperature_est_c > bab ? `Above the criterion (${babLbl(rb)}).` : undefined} />
        {thd(rb) && <>
          <Field label="Oil flow" sym="Q" value={rb.oil_flow_l_min} unit="L/min" nd={1} calc hint={`pads draw ${f(rb.oil_flow_required_l_min, 1)} L/min`} />
          <Field label="Oil drain temperature" value={rb.oil_out_c} unit="°C" nd={1} calc />
          <Field label="Film Reynolds number" sym="Re" value={rb.reynolds_number} unit="-" nd={0} calc hint="laminar model valid below about 1000" />
        </>}
      </>}
    </Fold>
    {inFolds}
  </InputsPanel>;

  const results = <>
    <KpiStrip items={[
      { label: "Lowest film thickness", value: hmin[1].h_min_m * 1e6, unit: "µm", nd: 1, state: st(filmOk), sub: `${hmin[0]} at MCS · limit ≥ ${film} µm` },
      { label: "Highest babbitt temperature", value: tb[1].babbitt_temperature_est_c, unit: "°C", nd: 0, state: tb[1].babbitt_temperature_est_c > bab ? "att" : "ok", sub: `${tb[0]} · ${babLbl(tb[1])} · ≤ ${bab} °C` },
      { label: "Bearing power loss", value: rated.reduce((a, x) => a + x[1].power_loss_kw, 0), unit: "kW", nd: 1, sub: "journal bearings, total at MCS" },
      { label: "Residual thrust", value: k.rotor.thrust.residual_n / 1e3, unit: "kN", nd: 1, sub: `design load ${f(k.rotor.thrust.thrust_bearing_load_n / 1e3, 1)} kN` },
      ...(seals.balance_piston.present !== false ? [{ label: "Balance piston leakage", value: seals.balance_piston.leakage_pct, unit: "%", nd: 2, state: st(seals.balance_piston.leakage_pct <= bpMax), sub: `limit ≤ ${bpMax} %` }] : []),
      ...(cond ? [{ label: "Superheat margin", value: cond.superheat_margin_c, unit: "Δ°C", nd: 1, state: st(!cond.heater_required), sub: cond.heater_required ? "seal gas heater required" : "no seal gas heater needed" }] : [])]} />
    <Chart title={`${co.label} coefficients against speed`} sub={`${bn} · direct xx, yy and cross-coupled xy, yx`} height={300}
        tools={<><Seg value={bn} items={names.map((n) => [n, n] as [string, string])} onChange={(v) => setBSel(names.indexOf(v))} label="Bearing" />
          <Seg value={coef} items={[["k", "K"], ["c", "C"]]} onChange={(v) => setCoef(v as "k" | "c")} label="Coefficient" /></>}
        data={co.keys.map((kk, j) => ({ x: b.speeds_rpm, y: b.rows.map((r: Json) => r[kk] * co.scale), name: cap(kk), mode: "lines+markers", line: { color: pc(j) }, marker: { color: pc(j) } }))}
        layout={{ xaxis: { title: "Speed N [rpm]" }, yaxis: { title: `${co.label} [${co.unit}]` } }} />
      <ResultTable title={`${co.label} coefficients, ${bn}`} sub={near >= 0 ? `highlighted: the speed nearest MCS (${f(mcs, 0)} rpm)` : undefined}
        rows={b.speeds_rpm.map((s: number, i: number) => ({ s, i, ...b.rows[i] }))} sel={(r) => r.i === near}
        cols={[ncol("s", "Speed", (r) => r.s, "rpm", 0), ...co.keys.map((kk) => ncol(kk, cap(kk), (r) => r[kk] * co.scale, co.unit, coef === "k" ? 1 : 2, { calc: `${cap(kk)} ${co.unit}` }))]} />
    <ResultTable title="Journal bearing performance at MCS" rows={rated} mark={(x) => (x[1].h_min_m * 1e6 < film ? "fail" : "ok")} sel={(x) => x[0] === bn} onRow={(x) => setBSel(names.indexOf(x[0]))}
      cols={colsOf([["Bearing", (x) => x[0]], ["Load N", (x) => x[1].load_n, 0], ["Unit load MPa", (x) => x[1].unit_load_mpa, 2], ["U m/s", (x) => x[1].surface_speed_m_s, 0],
        ["ε", (x) => x[1].eccentricity, 3], ["hmin µm", (x) => x[1].h_min_m * 1e6, 1], ["Loss kW", (x) => x[1].power_loss_kw, 1], ["Oil L/min", (x) => x[1].oil_flow_l_min, 0],
        ["Babbitt 75/75 °C", (x) => x[1].babbitt_temperature_est_c, 0], ["Peak °C", (x) => x[1].babbitt_peak_c ?? null, 0], ["Oil out °C", (x) => x[1].oil_out_c, 1]])}
      foot={<span>U journal surface speed · ε eccentricity ratio · hmin minimum film thickness · tilting pads: pad-by-pad THD model, babbitt
        temperature at the 75/75 RTD (75 % of the arc, axial centre line) and peak; plain bearings: screening estimate.</span>} />
    {thd(rb) && rb.pads && <ResultTable title={`Pad results, ${bn}`} sub={`hot-oil carry-over λ ${f(c.project.bearings.hot_oil_carryover ?? 0.7, 2)} · supply ${f(c.project.bearings.oil_supply_temperature_c, 0)} °C`}
      rows={rb.pads} sel={(p) => p.pad === rb.babbitt_pad} mark={(p) => (p.t_75_75_c > bab || p.h_min_um < film ? "fail" : "ok")}
      cols={colsOf([["Pad", (p) => String(p.pad)], ["Pivot °", (p) => p.pivot_deg, 0], ["Load N", (p) => p.load_n, 0], ["hmin µm", (p) => p.h_min_um, 1],
        ["pmax MPa", (p) => p.p_max_mpa, 2], ["T inlet °C", (p) => p.t_inlet_c, 1], ["T 75/75 °C", (p) => p.t_75_75_c, 1], ["T peak °C", (p) => p.t_max_c, 1],
        ["T trailing °C", (p) => p.t_trailing_c, 1], ["κ", (p) => p.kappa, 2], ["Loss kW", (p) => p.loss_kw, 2], ["Fresh oil L/min", (p) => p.q_fresh_l_min, 1]])}
      foot={<span>Pivot angle from the horizontal, rotation positive · κ hot-oil share of the pad inlet flow · highlighted: the pad with the highest 75/75 temperature.</span>} />}
    {thd(rb) && rb.film_profiles && <Chart title={`${PROF[prof][0]} along the pads`} sub={`${bn} at MCS · axial centre line`} height={280}
      tools={<Seg value={prof} items={[["t_c", "T"], ["p_mpa", "p"], ["h_um", "h"]]} onChange={(v) => setProf(v as typeof prof)} label="Quantity" />}
      data={rb.film_profiles.map((p: Json, j: number) => ({ x: p.angle_deg, y: p[prof], name: `Pad ${p.pad}`, mode: "lines", line: { color: pc(j) } }))}
      layout={{ xaxis: { title: "Angle θ [°]" }, yaxis: { title: `${PROF[prof][0]} [${PROF[prof][1]}]` } }} />}
    <ResultTable title="Thrust bearing" rows={[k.rotor.thrust]} cols={colsOf([["Gross kN", (t) => t.gross_impeller_n / 1e3, 1], [k.rotor.centre_drum ? "Drum kN" : "Piston kN", (t) => (k.rotor.centre_drum ? t.centre_drum_n : t.balance_piston_n) / 1e3, 1],
      ["Residual kN", (t) => t.residual_n / 1e3, 1], ["Design load kN", (t) => t.thrust_bearing_load_n / 1e3, 1], ["Collar mm", (t) => t.collar_diameter_m * 1e3, 0]])}
      foot={<span>Gross impeller thrust, {k.rotor.centre_drum ? "centre drum force (back-to-back: the drum between the sections balances the thrust, no end piston; positive toward the coupling)" : "balance piston force"}, residual thrust, thrust bearing design load and collar diameter.</span>} />
    {thr && <ResultTable title="Thrust bearing film (tilting pads, THD)" sub={`${thr.geometry.pads_active} + ${thr.geometry.pads_inactive} pads · ${f(thr.geometry.inner_diameter_mm, 0)} / ${f(thr.geometry.outer_diameter_mm, 0)} mm · pivot ${f(thr.geometry.pivot_offset, 2)} · float ${f(thr.geometry.axial_float_mm, 2)} mm`}
      rows={[thr.active, thr.reverse]} mark={(r) => (r.load_fraction != null && r.load_fraction > thr.limits.load_fraction_max ? "fail" : "ok")}
      cols={colsOf([["Load case", (r) => (r.case === "active" ? "Normal (active face)" : "Reverse / surge (inactive)")], ["Load kN", (r) => r.load_kn, 1],
        ["Capacity kN", (r) => r.capacity_kn, 1], ["Load / capacity", (r) => r.load_fraction, 2], ["Governs", (r) => r.governs], ["hmin µm", (r) => r.h_min_um ?? null, 1],
        ["T 75/75 °C", (r) => r.babbitt_75_75_c ?? null, 1], ["T peak °C", (r) => r.babbitt_peak_c ?? null, 1], ["Loss kW", (r) => r.loss_kw ?? null, 2]])}
      foot={<span>Capacity: the load at the film limit ({f(thr.limits.min_film_um, 0)} µm) or at the babbitt limit ({f(thr.limits.babbitt_c, 0)} °C), whichever is lower;
        API 617 asks for load ≤ {f(100 * thr.limits.load_fraction_max, 0)} % of it · bearing loss {f(thr.loss_kw, 2)} kW · oil {f(thr.oil_flow_lpm, 1)} L/min · drain {f(thr.oil_out_c, 1)} °C ·
        outer Ø {thr.geometry.sources.outer}; inner Ø {thr.geometry.sources.inner}.</span>} />}
  </>;

  const sealsTab = <div className="kscroll">
    <ResultTable title="Labyrinths and aerodynamic cross-coupling" rows={seals.labyrinths} cols={colsOf([["Stage", (x) => String(x.stage)], ["Eye Ø mm", (x) => x.eye_diameter_mm, 0],
      ["Clearance mm", (x) => x.eye_clearance_mm, 3], ["Eye leak %", (x) => x.eye_leakage_pct, 2], ["Interstage kg/s", (x) => x.interstage_leakage_kg_s, 3],
      ["Wachel q MN/m", (x) => x.wachel_q_n_m / 1e6, 3]])}
      foot={<span>{seals.balance_piston.present === false ? "No balance piston (impellers on shaft ends)" : <>Balance piston Ø {f(seals.balance_piston.diameter_mm, 0)} mm · leakage {f(seals.balance_piston.leakage_pct, 2)} %</>} ·
        interstage seals only behind impellers followed by another of the same section ·
        total cross-coupling Qa {f(seals.total_wachel_q_n_m / 1e6, 2)} MN/m. Every seal with its clearance is on Seals &amp; clearances.</span>} />
    <ResultTable title="Shaft-end seals" sub={String(seals.end_seals.type).replace(/_/g, " ")} rows={cond ? [
      ["Seal pressure", seals.end_seals.seal_pressure_bara, "bar(a)", 2], ["Primary leakage per seal", seals.end_seals.primary_leakage_nm3_h_per_seal, "Nm³/h", 1],
      ["Seal gas supply (total)", seals.end_seals.seal_gas_supply_nm3_h_total, "Nm³/h", 0], ["Hydrocarbon dew point at supply", cond.hydrocarbon_dew_point_c, "°C", 1],
      ["Supply temperature", cond.supply_temperature_c, "°C", 1], ["Temperature after expansion (JT)", cond.temperature_after_expansion_c, "°C", 1],
      ["Superheat margin", cond.superheat_margin_c, "Δ°C", 1], ["Heater required", cond.heater_required ? "yes" : "no", "", 0],
      ["Condensation risk after expansion", cond.condensation_risk_after_expansion ? "yes" : "no", "", 0]].map(([q, v, u, nd]) => ({ q, v, u, nd })) : []}
      cols={[tcol("q", "Item", (x) => x.q), { key: "v", label: "Value", get: (x) => (typeof x.v === "number" ? f(x.v, x.nd) : x.v ?? "–"), text: false }, tcol("u", "Unit", (x) => x.u, { cls: () => "mut" })]}
      foot={cond ? undefined : <span>No dry gas seal conditioning for this seal type.</span>} />
  </div>;

  return (
    <KitPage id="bearings">
      <Register traces={tr} />
      {header}
      <CheckBar items={checks} onShow={(i) => { setTab(/seal|leak|piston/i.test(i.check) ? "seals" : "results"); return true; }} />
      {tab === "results" ? <SplitLayout page="bearings" left={inputs} right={results} />
        : tab === "seals" ? sealsTab
          : tab === "checks" ? <div className="kscroll"><ChecksTable items={checks} sub="Bearings and seals" /></div> : <HowTab traces={tr} />}
    </KitPage>
  );
}
