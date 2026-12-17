// 0.7.3: Lube oil & piping (view Lube oil, under Auxiliaries) on the page kit: lube oil and piping inputs left; oil system, line sizing,
// recycle valve, flow meter and the system curve right. 0.7.10: the Lube oil system tab (klube.tsx) with the API 614 console.
import type { Json } from "../api";
import { Register } from "../components/Calc";
import { CheckBar, EmptyState, Fold, InputsPanel, KitPage, KpiStrip, PageHeader, ResultTable, Skeleton, SplitLayout, useKit, usePageTab } from "../kit/kit";
import { show } from "../kit/units";
import { SchemaFields } from "../kit/schema";
import { checksFor, sub, type Ctx } from "./common";
import { Chart, ChecksTable, HowTab, ncol, pc, tcol } from "./kc2";
import { LubeConsole } from "./klube";

export function AuxPage(c: Ctx) {
  const r = c.results;
  const { sys } = useKit();
  const checks = checksFor(r, ["auxiliary", "piping", "conditioning"]);
  const tabs = [{ id: "results", label: "Results" }, { id: "lube", label: "Lube oil system" }, { id: "checks", label: "Checks", n: checks.length || "" }, { id: "how", label: "How it is calculated" }];
  const [tab, setTab] = usePageTab("aux", tabs);
  const inputs = (
    <InputsPanel page="aux">
      <Fold id="lube" title="Lube oil system" help="c2-aux-lube"><SchemaFields schema={c.schema} def="LubeDesign" value={c.project.lube} onChange={(v) => sub(c, "lube", v)} /></Fold>
      <Fold id="pipe" title="Process piping" help="c2-aux-pipe"><SchemaFields schema={c.schema} def="PipingDesign" value={c.project.piping} onChange={(v) => sub(c, "piping", v)} /></Fold>
    </InputsPanel>
  );
  const header = <PageHeader crumb={["Auxiliaries"]} title="Lube oil & piping" help="c2-aux" tabs={tabs} tab={tab} onTab={setTab} />;
  if (!r?.lube) return <KitPage id="aux">{header}<CheckBar items={checks} />
    <SplitLayout page="aux" left={inputs} right={c.running ? <Skeleton caption="Running the analysis · lube oil and piping" />
      : <EmptyState text="This page shows the oil flow, pump, cooler and reservoir, the line sizing, the recycle valve, the flow meter and the system curve once the analysis has run." />} /></KitPage>;
  const l = r.lube, p = r.piping;
  const curve: Json[] = p.system_curve ?? [];
  const lines = ["suction", "discharge"].map((s) => ({ side: s === "suction" ? "Suction" : "Discharge", ...p[s] }));

  const results = <>
    <KpiStrip items={[{ label: "Journal losses", value: l.journal_loss_kw, unit: "kW", nd: 1 }, { label: "Thrust loss", value: l.thrust_loss_kw, unit: "kW", nd: 1 },
      { label: "Normal oil flow", value: l.normal_flow_l_min, unit: "L/min", nd: 0 }, { label: "Pump rated flow", value: l.pump_rated_flow_l_min, unit: "L/min", nd: 0 },
      { label: "Pump shaft power", value: l.pump_shaft_kw, unit: "kW", nd: 1 }, { label: "Reservoir volume", value: l.reservoir_total_l, unit: "L", nd: 0 }]} />
    <ResultTable title="Lube oil system" sub="API 614 console: the Lube oil system tab has the full sizing" testid="aux-lube" rows={[
      ["Journal bearing losses", l.journal_loss_kw, "kW", 1], ["Thrust bearing loss", l.thrust_loss_kw, "kW", 1], ["Normal oil flow", l.normal_flow_l_min, "L/min", 0],
      ["Pump rated flow", l.pump_rated_flow_l_min, "L/min", 0], ["Pump shaft power", l.pump_shaft_kw, "kW", 1], ["Cooler duty", l.cooler_duty_kw, "kW", 1],
      ["Cooler LMTD", l.cooler_lmtd_c, "Δ°C", 1], ["Cooler area (incl. fouling)", l.cooler_area_m2, "m²", 2], ["Cooling water", l.cooling_water_m3_h, "m³/h", 1],
      ["Reservoir working capacity", l.reservoir_working_l, "L", 0], ["Reservoir volume", l.reservoir_total_l, "L", 0], ["Coast-down time", l.coastdown_s, "s", 0], ["Oil viscosity at drain", l.oil_viscosity_cst_at_drain, "cSt", 1]].map(([q, v, u, nd]) => ({ q, v, u, nd }))}
      cols={[tcol("q", "Quantity", (x) => x.q), { key: "v", label: "Value", get: (x) => show(x.v, x.u, sys, x.nd)[0], text: false }, tcol("u", "Unit", (x) => show(x.v, x.u, sys, x.nd)[1], { cls: () => "mut" })]} />
    <ResultTable title="Process piping" sub="Line sizing and compressible pressure drop" rows={lines} testid="aux-pipe"
      cols={[tcol("l", "Line", (x) => x.side), tcol("n", "NPS", (x) => String(x.nps_in)), ncol("d", "Inside diameter", (x) => x.id_m * 1e3, "mm", 0, { calc: "Inside diameter mm" }),
        ncol("v", "Velocity", (x) => x.velocity_m_s, "m/s", 1, { calc: "Velocity m/s" }), ncol("r", "Momentum flux", (x) => x.rho_v2_pa, "Pa", 0, { sym: "ρv²", calc: "Momentum flux ρv² Pa" }),
        ncol("m", "Mach", (x) => x.mach, "-", 3, { calc: "Mach" }), ncol("re", "Reynolds", (x) => x.reynolds, "-", 0, { calc: "Reynolds number" }),
        ncol("f", "Friction factor", (x) => x.friction_factor, "-", 4, { calc: "Friction factor" }), ncol("dp", "Pressure drop", (x) => x.dp_bar, "bar", 3, { sym: "Δp", calc: "Pressure drop bar" })]} />
    <KpiStrip items={[{ label: "Recycle valve Cv", value: p.recycle_valve.cv, nd: 0, sub: p.recycle_valve.choked ? "choked flow" : "not choked" },
      { label: "Pressure drop ratio x", value: p.recycle_valve.x, nd: 2 }, { label: "Orifice β", value: p.flowmeter.beta, nd: 2 },
      { label: "Orifice discharge coefficient C", value: p.flowmeter.C, nd: 4 }, { label: "Orifice differential pressure", value: p.flowmeter.dp_pa / 1e3, unit: "kPa", nd: 1 }]} />
    {curve.length > 0 && <Chart title="Compressor and system curves" sub="At rated speed" height={300} data={[
      { x: curve.map((q) => q.q_am3_h), y: curve.map((q) => q.compressor_head_kj_kg), name: "Compressor (100 % speed)", mode: "lines", line: { color: pc(0) } },
      { x: curve.map((q) => q.q_am3_h), y: curve.map((q) => q.system_head_kj_kg), name: "System", mode: "lines", line: { color: pc(1), dash: "dash" } }]}
      layout={{ xaxis: { title: "Suction flow Q [Am³/h]" }, yaxis: { title: "Head H [kJ/kg]" } }} />}
  </>;

  return (
    <KitPage id="aux">
      <Register traces={[l.trace, p.trace]} />
      {header}
      <CheckBar items={checks} onShow={() => { setTab("checks"); return true; }} />
      {tab === "results" ? <SplitLayout page="aux" left={inputs} right={results} />
        : tab === "lube" ? <SplitLayout page="aux" left={inputs} right={<LubeConsole l={l} />} />
        : tab === "checks" ? <div className="kscroll"><ChecksTable items={checks} sub="Lube oil, piping and conditioning" /></div>
          : <HowTab traces={[l.trace, p.trace]} />}
    </KitPage>
  );
}
