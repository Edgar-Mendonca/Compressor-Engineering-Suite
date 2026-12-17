// 0.7.2: Basis (design basis, acceptance criteria, project targets) and Gas & duty (composition, property model, operating
// cases) built with the page kit. Every input of the 0.6 pages is kept.
import { useEffect, useState } from "react";
import { api, fmt, type Json } from "../api";
import { checksFor, Disclaimer, sub, type Ctx } from "./common";
import { CheckBar, EmptyState, Field, Fold, foldMeta, InputsPanel, KitPage, KpiStrip, markOf, PageHeader, Panel, ResultTable, SplitLayout, kfmt, usePageTab, useSys, type Mark } from "../kit/kit";
import { SchemaFields } from "../kit/schema";
import { OpenInSchema } from "../components/OpenInSchema";
import { digitsIn, kparse, toShown, toSI, unitIn } from "../kit/units";

const TARGETS0 = { surge_margin_target_pct: 15, leakage_limit_pct: 5, attention_fraction: 0.9 };
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** The project targets as kit fields (Basis page; the map and seal pages show the ones they use). */
export function TargetFields({ c }: { c: Ctx }) {
  const tg = { ...TARGETS0, ...(c.project.targets ?? {}) };
  const set = (k: string, v: Json) => sub(c, "targets", { ...tg, [k]: v });
  return <>
    <Field label="Surge-margin target" value={tg.surge_margin_target_pct} unit="%" nd={1} range={[0, 60]} hint="Below it a case needs attention" onChange={(v) => set("surge_margin_target_pct", v)} />
    <Field label="Leakage limit per stage" value={tg.leakage_limit_pct} unit="%" nd={1} range={[0.01, 20]} hint="Eye + interstage, worst stage, % of mass flow" onChange={(v) => set("leakage_limit_pct", v)} />
    <Field label="Attention from" value={tg.attention_fraction * 100} unit="%" nd={0} range={[50, 100]} hint="Share of a limit flagged" onChange={(v) => set("attention_fraction", v / 100)} />
  </>;
}

// ---------------------------------------------------------------- Basis
export function ProjectPage(c: Ctx) {
  const p = c.project, r = c.results;
  const sys = useSys();
  const all = checksFor(r, ["*"]);
  const tabs = [{ id: "basis", label: "Design basis & limits" }, { id: "criteria", label: "Acceptance criteria" }];
  const [tab, setTab] = usePageTab("basis", tabs);
  const db = p.design_basis;
  const sz = r?.sizing;
  const ops: Json[] = r?.operating_points ?? [];
  // the design limits against the current results
  const lim = (name: string, limit: number | null, value: number | null, unit: string, nd: number, max = true) => ({ name, limit, value, unit, nd,
    status: value == null || limit == null ? "" : (max ? value <= limit : value >= limit) ? (max ? value >= 0.9 * limit : value <= limit / 0.9) ? "attention" : "pass" : "fail" });
  const T2 = Math.max(...(r?.cases ?? []).map((x: Json) => (x.discharge?.T ?? NaN) - 273.15));
  const limits = r ? [
    lim("Tip speed", db.max_tip_speed_m_s, sz.tip_speed_m_s, "m/s", 1), lim("Machine Mach number", db.max_machine_mach, sz.machine_mach, "-", 3),
    lim("Discharge temperature", db.max_discharge_temperature_c, Number.isFinite(T2) ? T2 : null, "°C", 1),
    lim("Impellers per casing", db.max_impellers_per_casing, Math.max(...(sz.casings ?? [{ stages: sz.n_stages }]).map((x: Json) => x.stages ?? x.n_stages ?? sz.n_stages)), "-", 0),
    lim("Smallest surge margin", (p.criteria?.surge_margin_min ?? 0.1) * 100, Math.min(...ops.map((o) => (o.surge_margin ?? Infinity) * 100)), "%", 1, false),
    lim("Driver rating / shaft power", db.driver_rating_margin, sz.driver_rating_kw / sz.shaft_power_kw, "-", 2, false),
  ] : [];
  const cats = [...new Set(all.map((i) => i.category))].map((k) => { const it = all.filter((i) => i.category === k); const n = (s: string) => it.filter((i) => i.status === s).length;
    return { k, total: it.length, pass: n("pass"), attention: n("attention"), fail: n("fail"), review: n("review") }; });

  const inputs = (
    <InputsPanel page="basis">
      <Fold id="project" title="Project" meta={<span>rev {p.revision ?? 0}</span>}>
        <Field label="Name" value={p.name ?? ""} kind="text" wide onChange={(v) => sub(c, "name", v)} />
        <Field label="Description" value={p.description ?? ""} kind="text" wide onChange={(v) => sub(c, "description", v)} />
      </Fold>
      {tab === "basis" ? <>
        <Fold id="driver" title="Driver & speed" help="k-basis" meta={foldMeta(5)}>
          <SchemaFields schema={c.schema} def="DesignBasis" value={db} onChange={(v) => sub(c, "design_basis", v)}
            only={["driver_type", "min_operating_speed_pct", "max_continuous_speed_pct", "trip_speed_pct", "driver_rating_margin", "mechanical_loss_fraction"]} />
        </Fold>
        <Fold id="limits" title="Design limits" help="k-basis" meta={foldMeta(limits.filter((x) => x.status === "pass").length, limits.filter((x) => x.status === "attention").length, limits.filter((x) => x.status === "fail").length)}>
          <SchemaFields schema={c.schema} def="DesignBasis" value={db} onChange={(v) => sub(c, "design_basis", v)}
            only={["max_tip_speed_m_s", "max_machine_mach", "max_discharge_temperature_c", "max_impellers_per_casing", "head_coefficient", "first_stage_flow_coefficient"]} />
        </Fold>
        <Fold id="cooling" title="Intercooling" open={false}>
          <SchemaFields schema={c.schema} def="DesignBasis" value={db} onChange={(v) => sub(c, "design_basis", v)} only={["intercooler_outlet_temperature_c", "intercooler_pressure_drop_bar"]} />
        </Fold>
        <Fold id="override" title="Sizing overrides" open={false} meta={<span>blank = calculated</span>}>
          <SchemaFields schema={c.schema} def="DesignBasis" value={db} onChange={(v) => sub(c, "design_basis", v)} only={["speed_rpm_override", "stages_override", "impeller_diameter_mm_override"]} />
        </Fold>
        <Fold id="more" title="Other basis fields" open={false}>
          <SchemaFields schema={c.schema} def="DesignBasis" value={db} onChange={(v) => sub(c, "design_basis", v)}
            skip={["driver_type", "min_operating_speed_pct", "max_continuous_speed_pct", "trip_speed_pct", "driver_rating_margin", "mechanical_loss_fraction", "max_tip_speed_m_s",
              "max_machine_mach", "max_discharge_temperature_c", "max_impellers_per_casing", "head_coefficient", "first_stage_flow_coefficient", "intercooler_outlet_temperature_c",
              "intercooler_pressure_drop_bar", "speed_rpm_override", "stages_override", "impeller_diameter_mm_override"]} />
        </Fold>
      </> : <Fold id="criteria" title="Acceptance criteria" help="k-criteria" meta={<span>API 617</span>}>
        <SchemaFields schema={c.schema} def="Criteria" value={p.criteria} onChange={(v) => sub(c, "criteria", v)} />
      </Fold>}
      <Fold id="targets" title="Project targets" help="k-targets" meta={<span>0.7.2</span>}><TargetFields c={c} /></Fold>
    </InputsPanel>
  );
  const right = <>
    <div className="content-06"><Disclaimer /></div>
    {r ? <>
      <ResultTable testid="basis-limits" title="Design limits against the results" sub="The last run" rows={limits} mark={(x) => markOf(x.status) as Mark}
        cols={[{ key: "n", label: "Limit", get: (x) => x.name, text: true }, { key: "l", label: "Limit value", get: (x) => (x.limit == null ? "–" : kfmt(toShown(x.limit, x.unit === "-" ? "" : x.unit, sys), digitsIn(x.nd, x.unit, sys))) },
          { key: "v", label: "Result", get: (x) => (x.value == null ? "–" : kfmt(toShown(x.value, x.unit === "-" ? "" : x.unit, sys), digitsIn(x.nd, x.unit, sys))) },
          { key: "u", label: "Unit", get: (x) => (x.unit === "-" ? "–" : unitIn(x.unit, sys)), text: true, cls: () => "mut" }]}
        foot={<span>Attention from {fmt((p.targets?.attention_fraction ?? 0.9) * 100, 0)} % of a limit (Project targets).</span>} />
      <ResultTable title="Checks by category" sub={`${all.length} checks of the verification checklist`} rows={cats}
        mark={(x) => (x.fail ? "fail" : x.attention ? "att" : "ok")} onRow={() => c.open?.("verify")}
        cols={[{ key: "k", label: "Category", get: (x) => x.k, text: true }, { key: "t", label: "Checks", get: (x) => String(x.total) },
          { key: "p", label: "Pass", get: (x) => String(x.pass) }, { key: "a", label: "Attention", get: (x) => String(x.attention), cls: (x) => (x.attention ? "x" : "") },
          { key: "f", label: "Fail", get: (x) => String(x.fail), cls: (x) => (x.fail ? "xf" : "") }, { key: "r", label: "Review", get: (x) => String(x.review) }]}
        foot={<span>Click a row to open Verification.</span>} />
    </> : <EmptyState text="The design limits are compared with the results once the analysis has run." />}
    <Panel title="Criteria edition" sub="Verify each value against the specified edition of the standard">
      <span style={{ fontSize: 12 }}>{p.criteria?.edition}</span></Panel>
  </>;
  return (
    <KitPage id="basis">
      <PageHeader crumb={["Requirements"]} title="Design basis" help="project" tabs={tabs} tab={tab} onTab={setTab} />
      <CheckBar items={all} onShow={() => { c.open?.("verify"); return true; }} />
      <SplitLayout page="basis" left={inputs} right={right} />
    </KitPage>
  );
}

// ---------------------------------------------------------------- Gas & duty
const FLOW_UNITS = ["kg/s", "kg/h", "Am3/h", "Nm3/h", "Sm3/h", "MMSCFD"];
const unitLabel = (u: string) => u.replace("m3", "m³");

/** A number cell of the cases table: shows the unit system, stores SI. */
function NumCell({ v, unit, label, onChange, nullable, placeholder, nd = 2 }: { v: number | null; unit: string; label: string; onChange: (v: number | null) => void; nullable?: boolean; placeholder?: string; nd?: number }) {
  const sys = useSys();
  const shown = v == null ? "" : kfmt(toShown(v, unit, sys), digitsIn(nd, unit, sys)).replace(/ /g, "");
  const [t, setT] = useState<string | null>(null);
  return <input aria-label={label} value={t ?? shown} placeholder={placeholder} inputMode="decimal" onFocus={() => setT(shown)}
    onChange={(e) => { setT(e.target.value); const x = kparse(e.target.value); if (x !== null) onChange(toSI(x, unit, sys)); else if (e.target.value === "" && nullable) onChange(null); }}
    onBlur={() => setT(null)} />;
}

export function GasCasesPage(c: Ctx) {
  const p = c.project, r = c.results;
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
  const nameOf = (k: string) => comps.find((x) => x.key === k)?.name ?? k;
  const checks = checksFor(r, ["compression"]);
  const tabs = [{ id: "duty", label: "Gas & duty" }, { id: "model", label: "Cases on the real-gas model", n: r?.cases?.length ?? "" }];
  const [tab, setTab] = usePageTab("gas", tabs);
  const bad = (x: Json) => x.discharge_pressure_bara <= x.suction_pressure_bara;

  const inputs = (
    <InputsPanel page="gas">
      <Fold id="model" title="Property model" help="k-gas">
        <Field label="Equation of state" value={p.gas.backend} options={[["pr", "Peng-Robinson (built-in)"], ["coolprop", "CoolProp HEOS (reference)"]]}
          onChange={(v) => sub(c, "gas", { ...p.gas, backend: v })} />
        <p>Peng-Robinson is fast and used for every module; CoolProp HEOS is the reference multi-parameter model.</p>
      </Fold>
      <Fold id="comp" title="Composition" help="k-gas" meta={<span className={Math.abs(total - 100) > 0.01 ? "w" : "k"}>Σ {fmt(total, 2)} mol %</span>}>
        {Object.entries(gas).map(([k, v]) => (
          <Field key={k} label={nameOf(k)} sym={k.startsWith("PS:") ? undefined : k} value={v} unit="%" nd={3} range={[0, 100]}
            onChange={(nv) => setGas({ ...gas, [k]: nv })}
            after={<button className="kx" title={`Remove ${nameOf(k)}`} aria-label={`Remove ${nameOf(k)}`} onClick={() => { const g = { ...gas }; delete g[k]; setGas(g); }}>×</button>} />))}
        <div className="kaddrow">
          <select value={add} onChange={(e) => setAdd(e.target.value)} aria-label="Component to add">
            <option value="" disabled>Add component…</option>{unused.map((x) => <option key={x.key} value={x.key}>{x.name}</option>)}</select>
          <button className="kbtn" disabled={!add} onClick={() => { if (add) { setGas({ ...gas, [add]: 1 }); setAdd(""); } }}>ADD</button></div>
        <p>Mol % (or fractions); the composition is normalised to 100 % automatically.</p>
      </Fold>
    </InputsPanel>
  );
  const g = r?.gas, st = g?.suction_state;
  const cgn = (name: string): Json => (r?.case_gas ?? []).find((q: Json) => q.case === name);
  const gasMw = (gc: Json): number | null => {
    const e = Object.entries(gc?.components ?? {}) as [string, number][];
    const t = e.reduce((a, [, v]) => a + Number(v || 0), 0);
    let m = 0;
    for (const [k, v] of e) { const w = comps.find((q) => q.key === k)?.mw ?? (gc.pseudo ?? []).find((q: Json) => `PS:${q.name}` === k)?.mw; if (!w) return null; m += w * Number(v || 0); }
    return t > 0 ? m / t : null;
  };
  const caseRows: Json[] = p.cases;
  const casesTable = (
    <section className="ktw" data-testid="gas-cases">
      <div className="tb"><h3>Operating cases</h3><small>{caseRows.length} case{caseRows.length === 1 ? "" : "s"} · the design case sizes the machine</small><span className="grow" />
        <button className="kbtn" onClick={() => sub(c, "cases", [...p.cases, { ...p.cases[p.cases.length - 1], name: `Case ${p.cases.length + 1}`, is_design: false }])}>+ ADD CASE</button></div>
      <div className="ktsc"><table className="krt">
        <thead>
          <tr><th className="mk l" /><th className="l">Design</th><th className="l">Name</th><th>Suction<span className="sym">p₁</span></th><th>Suction<span className="sym">T₁</span></th>
            <th>Discharge<span className="sym">p₂</span></th><th>Flow</th><th className="l">Flow unit</th><th>Efficiency<span className="sym">ηp</span></th><th>Measured<span className="sym">T₂</span></th>
            <th className="l">Gas</th><th /></tr>
          <GasUnits />
        </thead>
        <tbody>{caseRows.map((x: Json, i: number) => (
          <tr key={i} className={[bad(x) ? "fail" : "ok", i === c.caseIdx ? "sel" : ""].join(" ")}>
            <td className="mk"><span className={`kmg ${bad(x) ? "fail" : "ok"}`}>{bad(x) ? "×" : "✓"}</span></td>
            <td className="l"><input type="radio" style={{ width: "auto" }} checked={x.is_design} onChange={() => setCase(i, "is_design", true)} aria-label={`Design case: ${x.name}`} /></td>
            <td className="l"><input className="txt" value={x.name} aria-label="Case name" onChange={(e) => setCase(i, "name", e.target.value)} /></td>
            <td><NumCell v={x.suction_pressure_bara} unit="bar(a)" label={`${x.name} suction pressure`} onChange={(v) => setCase(i, "suction_pressure_bara", v ?? 0)} /></td>
            <td><NumCell v={x.suction_temperature_c} unit="°C" nd={1} label={`${x.name} suction temperature`} onChange={(v) => setCase(i, "suction_temperature_c", v ?? 0)} /></td>
            <td><NumCell v={x.discharge_pressure_bara} unit="bar(a)" label={`${x.name} discharge pressure`} onChange={(v) => setCase(i, "discharge_pressure_bara", v ?? 0)} /></td>
            <td><NumCell v={x.flow_value} unit="" label={`${x.name} flow`} onChange={(v) => setCase(i, "flow_value", v ?? 0)} /></td>
            <td className="l"><select value={x.flow_unit} aria-label={`${x.name} flow unit`} onChange={(e) => setCase(i, "flow_unit", e.target.value)}>
              {FLOW_UNITS.map((u) => <option key={u} value={u}>{unitLabel(u)}</option>)}</select></td>
            <td><NumCell v={x.polytropic_efficiency} unit="" nd={3} nullable placeholder="auto" label={`${x.name} polytropic efficiency`} onChange={(v) => setCase(i, "polytropic_efficiency", v)} /></td>
            <td><NumCell v={x.measured_discharge_temperature_c} unit="°C" nd={1} nullable placeholder="–" label={`${x.name} measured discharge temperature °C`} onChange={(v) => setCase(i, "measured_discharge_temperature_c", v)} /></td>
            <td className="l" data-testid="case-gas">{x.gas ? <span title={x.gas_note || "This case's own composition (from the case book)"}>own{gasMw(x.gas) != null ? `, M ${fmt(gasMw(x.gas), 2)}` : ""}{x.gas_note ? " · inherited" : ""}
              {" "}<button className="klnk" title={`Use the project gas for ${x.name}`} aria-label={`Use the project gas for ${x.name}`} onClick={() => { setCase(i, "gas", null); }}>×</button></span>
              : <span className="mut">project gas</span>}</td>
            <td><button className="kx" style={{ fontSize: 15, color: "var(--muted)", padding: "0 4px" }} disabled={p.cases.length < 2} title={`Remove ${x.name}`} aria-label={`Remove ${x.name}`}
              onClick={() => sub(c, "cases", p.cases.filter((_: Json, j: number) => j !== i))}>×</button></td>
          </tr>))}</tbody>
      </table></div>
      <div className="tf"><span>ηp blank = estimated from the stage design (as a fraction, e.g. 0.80). A measured discharge temperature back-calculates the efficiency of that case.</span>
        <span>Gas: a case handed over from the case book carries its own composition (that case at that section's inlet); every module runs it with its own gas. × returns it to the project gas (the composition at left).</span>
        <span>Discharge must be above suction (× marks a case the run refuses).</span></div>
    </section>
  );
  const modelTable = r && <ResultTable title="Operating cases on the real-gas model" sub="Numerical polytropic path; Schultz for comparison" rows={r.cases} sel={(_, i) => i === c.caseIdx}
    onRow={(_, i) => c.setCaseIdx(i)} cols={[
      { key: "c", label: "Case", get: (x) => x.case, text: true }, { key: "mw", label: "Molar mass", sym: "M", get: (x) => cgn(x.case)?.mw, unit: "kg/kmol", nd: 2 }, { key: "k1", label: "Suction", sym: "k₁", get: (x) => cgn(x.case)?.k1, nd: 3 },
      { key: "z1", label: "Suction", sym: "Z₁", get: (x) => cgn(x.case)?.z1, nd: 4 }, { key: "pr", label: "Pressure ratio", get: (x) => x.pressure_ratio, nd: 3 },
      { key: "m", label: "Mass flow", sym: "ṁ", get: (x) => x.mass_flow_kg_s, unit: "kg/s", nd: 2 }, { key: "q", label: "Suction flow", sym: "Q₁", get: (x) => x.suction_volume_flow_m3_s * 3600, unit: "m³/h", nd: 0 },
      { key: "hp", label: "Polytropic head", sym: "Hp", get: (x) => x.polytropic_head_j_kg / 1e3, unit: "kJ/kg", nd: 1, calc: "Polytropic head kJ/kg" },
      { key: "hs", label: "Isentropic head", get: (x) => x.isentropic_head_j_kg / 1e3, unit: "kJ/kg", nd: 1 }, { key: "ep", label: "ηp", get: (x) => x.polytropic_efficiency, nd: 3 },
      { key: "es", label: "ηs", get: (x) => x.isentropic_efficiency, nd: 3 }, { key: "sch", label: "ηp Schultz", get: (x) => x.schultz?.eta_p, nd: 3 },
      { key: "t2", label: "Discharge", sym: "T₂", get: (x) => x.discharge.T - 273.15, unit: "°C", nd: 1, calc: "Discharge T °C" },
      { key: "z2", label: "Z discharge", get: (x) => x.discharge.Z, nd: 4 }, { key: "gp", label: "Gas power", get: (x) => x.gas_power_kw, unit: "kW", nd: 0 },
      { key: "sp", label: "Shaft power", get: (x) => x.shaft_power_kw, unit: "kW", nd: 0, calc: "Shaft power kW" }]}
    mark={(x) => { const it = checks.find((k) => k.check.endsWith(`- ${x.case}`)); return markOf(it?.status) ?? undefined; }} />;
  const right = <>
    {g ? <KpiStrip items={[{ label: "Molar mass", value: g.mw, unit: "kg/kmol", nd: 2 }, { label: "Z suction", value: st.Z, nd: 4 }, { label: "Density suction", value: st.rho, unit: "kg/m³", nd: 2 },
      { label: "Isentropic exponent", value: st.n_s, nd: 3 }, { label: "Speed of sound", value: st.sound, unit: "m/s", nd: 0 },
      { label: "Dew point at p₁", value: g.hydrocarbon_dew_point_c ?? "none found", unit: g.hydrocarbon_dew_point_c == null ? undefined : "°C", nd: 1 },
      { label: "pH₂S suction", value: g.ph2s_suction_bar, unit: "bar", nd: 3 }]} />
      : <EmptyState text="The gas properties and the compression of every case appear here once the analysis has run. The cases below are the inputs." />}
    {casesTable}
    {tab === "model" ? modelTable : r && <ResultTable title="Duty" sub="Every case from the last run" rows={r.cases} sel={(_, i) => i === c.caseIdx} onRow={(_, i) => c.setCaseIdx(i)}
      cols={[{ key: "c", label: "Case", get: (x) => x.case, text: true }, { key: "mw", label: "Molar mass", sym: "M", get: (x) => cgn(x.case)?.mw, unit: "kg/kmol", nd: 2 }, { key: "k1", label: "Suction", sym: "k₁", get: (x) => cgn(x.case)?.k1, nd: 3 },
      { key: "z1", label: "Suction", sym: "Z₁", get: (x) => cgn(x.case)?.z1, nd: 4 }, { key: "pr", label: "Pressure ratio", get: (x) => x.pressure_ratio, nd: 3 },
        { key: "m", label: "Mass flow", sym: "ṁ", get: (x) => x.mass_flow_kg_s, unit: "kg/s", nd: 2 }, { key: "hp", label: "Polytropic head", sym: "Hp", get: (x) => x.polytropic_head_j_kg / 1e3, unit: "kJ/kg", nd: 1 },
        { key: "t2", label: "Discharge", sym: "T₂", get: (x) => x.discharge.T - 273.15, unit: "°C", nd: 1 }, { key: "sp", label: "Shaft power", get: (x) => x.shaft_power_kw, unit: "kW", nd: 0 }]} />}
  </>;
  return (
    <KitPage id="gas">
      <PageHeader crumb={["Requirements"]} title={`${cap("gas")} & duty`} help="gas" tabs={tabs} tab={tab} onTab={setTab} tools={<OpenInSchema project={c.project} pick />} />
      <CheckBar items={checks} />
      <SplitLayout page="gas" left={inputs} right={right} />
    </KitPage>
  );
}
function GasUnits() {
  const sys = useSys();
  return <tr className="un"><th className="mk l" /><th className="l" /><th className="l" /><th>{unitIn("bar(a)", sys)}</th><th>{unitIn("°C", sys)}</th><th>{unitIn("bar(a)", sys)}</th>
    <th>at right</th><th className="l" /><th>blank = auto</th><th>{unitIn("°C", sys)}</th><th className="l">composition</th><th /></tr>;
}
