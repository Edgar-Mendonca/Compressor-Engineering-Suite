// 0.7.10: the API 614 lube oil console (Lube oil & piping › Lube oil system tab): KPIs, the system schematic (drawn here, from the
// results), consumers, console summary, pumps and valves, coolers and filters, reservoir and heater, coast-down, set points.
import type { Json } from "../api";
import { KpiStrip, Panel, ResultTable, useKit } from "../kit/kit";
import { show } from "../kit/units";
import { ncol, tcol } from "./kc2";

const f = (v: unknown, nd = 0) => (typeof v === "number" && isFinite(v) ? v.toFixed(nd) : "–");

/** Simple process schematic of the console: reservoir with heater, main and standby pumps with relief valves, spill-back PCV,
 *  accumulator, twin coolers with the TCV bypass, twin filters, header with the rundown tank, consumers and the drain. */
export function LubeSchematic({ l }: { l: Json }) {
  const pu = l.pumps ?? {}, va = l.valves ?? {}, co = l.coolers ?? {}, fi = l.filters ?? {}, rs = l.reservoir ?? {}, cd = l.coastdown ?? {};
  const cons: Json[] = l.consumers ?? [];
  const acc = cd.accumulator, rt = (l.rundown_tank_l ?? 0) > 0;
  const sup = "var(--c1)", drn = "var(--c2)", wat = "var(--c3)", ink = "var(--ink, #222)";
  const txt = { fontSize: 11, fill: ink } as const, sm = { fontSize: 9.5, fill: ink, opacity: 0.75 } as const;
  const bubble = (x: number, y: number, t: string, key: string) => <g key={key}><circle cx={x} cy={y} r={13} fill="var(--panel, #fff)" stroke={ink} />
    <text x={x} y={y + 3.5} textAnchor="middle" style={{ fontSize: 8, fill: ink }}>{t}</text></g>;
  const valve = (x: number, y: number, vert = false) => vert
    ? <path d={`M${x - 6},${y - 8} L${x + 6},${y + 8} L${x - 6},${y + 8} L${x + 6},${y - 8} Z`} fill="var(--panel, #fff)" stroke={ink} />
    : <path d={`M${x - 8},${y - 6} L${x + 8},${y + 6} L${x + 8},${y - 6} L${x - 8},${y + 6} Z`} fill="var(--panel, #fff)" stroke={ink} />;
  const shown = cons.slice(0, 8);
  const hx = 820, cx = 850;
  return (
    <svg viewBox="0 0 1040 440" role="img" aria-label="Lube oil system schematic" data-testid="lube-schematic" style={{ width: "100%", maxHeight: 470, background: "var(--panel, #fff)" }}>
      {/* legend */}
      <g transform="translate(30,20)" style={sm}>
        <line x1={0} y1={0} x2={22} y2={0} stroke={sup} strokeWidth={2} /><text x={28} y={3}>supply oil</text>
        <line x1={0} y1={14} x2={22} y2={14} stroke={drn} strokeWidth={2} /><text x={28} y={17}>drain oil</text>
        <line x1={0} y1={28} x2={22} y2={28} stroke={wat} strokeWidth={2} /><text x={28} y={31}>{co.medium === "air" ? "cooling air" : "cooling water"}</text>
      </g>
      {/* reservoir with heater and levels */}
      <rect x={30} y={270} width={200} height={120} fill="none" stroke={ink} strokeWidth={1.5} />
      <rect x={31} y={315} width={198} height={74} fill={sup} opacity={0.12} />
      <line x1={30} y1={315} x2={230} y2={315} stroke={sup} strokeDasharray="6 3" /><text x={226} y={312} textAnchor="end" style={sm}>max op. level</text>
      <line x1={30} y1={350} x2={230} y2={350} stroke={sup} strokeDasharray="2 3" /><text x={226} y={347} textAnchor="end" style={sm}>min op. level</text>
      <path d="M50,378 q8,-12 16,0 t16,0 t16,0 t16,0" fill="none" stroke={drn} strokeWidth={1.5} />
      <text x={122} y={382} style={sm}>heater {f(rs.heater_kw, 1)} kW</text>
      <text x={40} y={288} style={txt}>Reservoir {f(rs.total_l)} L</text>
      <text x={40} y={301} style={sm}>retention {f(rs.retention_l)} · working {f(rs.working_l)} L</text>
      {bubble(48, 250, "LIT", "lit")}{bubble(84, 250, "TIT", "tit-r")}
      <line x1={48} y1={263} x2={48} y2={270} stroke={ink} /><line x1={84} y1={263} x2={84} y2={270} stroke={ink} />
      {/* main and standby pumps with relief valves */}
      <path d="M230,370 L250,370 L250,180 L274,180 M250,250 L274,250" fill="none" stroke={sup} strokeWidth={1.4} />
      {[180, 250].map((y, k) => <g key={k}>
        <circle cx={290} cy={y} r={16} fill="var(--panel, #fff)" stroke={ink} strokeWidth={1.4} />
        <path d={`M280,${y - 9} L304,${y} L280,${y + 9}`} fill="none" stroke={ink} />
        <text x={290} y={y + 30} textAnchor="middle" style={sm}>{k === 0 ? `main (${pu.main_drive ?? "motor"})` : "standby (motor)"}</text>
        <line x1={306} y1={y} x2={350} y2={y} stroke={sup} strokeWidth={1.4} />
        <line x1={328} y1={y - 18} x2={328} y2={y} stroke={sup} />
        <rect x={322} y={y - 30} width={12} height={12} fill="var(--panel, #fff)" stroke={ink} />
        <text x={337} y={y - 21} style={{ fontSize: 8, fill: ink }}>RV</text>
      </g>)}
      <text x={250} y={100} style={txt}>2 × {pu.type ?? "screw"} pump</text>
      <text x={250} y={113} style={sm}>{f(pu.rated_flow_l_min)} L/min · {f(pu.discharge_pressure_barg, 1)} barg · {f(pu.motor_kw, 1)} kW motors</text>
      <text x={250} y={126} style={sm}>relief valves {f(pu.relief_set_barg, 2)} barg → reservoir</text>
      <line x1={350} y1={180} x2={350} y2={250} stroke={sup} strokeWidth={1.6} />
      <line x1={350} y1={215} x2={445} y2={215} stroke={sup} strokeWidth={1.6} />
      {/* spill-back pressure control valve to the reservoir */}
      <path d="M350,250 L350,254 M350,270 L350,300 L230,300" stroke={sup} fill="none" />{valve(350, 262, true)}
      <text x={362} y={265} style={sm}>PCV spill-back</text><text x={362} y={277} style={sm}>Cv {f(va.pcv?.cv_max, 1)} (both pumps)</text>
      {acc && <g><rect x={395} y={150} width={22} height={40} rx={10} fill="var(--panel, #fff)" stroke={ink} /><line x1={406} y1={190} x2={406} y2={215} stroke={sup} />
        <text x={406} y={142} textAnchor="middle" style={sm}>accumulator {f(acc.gas_volume_l)} L gas</text></g>}
      {/* twin coolers, TCV with the bypass */}
      <path d="M445,215 L445,165 L470,165" fill="none" stroke={sup} strokeWidth={1.4} />
      <path d="M445,215 L445,225 L470,225 M562,225 L575,225 L575,165" fill="none" stroke={sup} strokeDasharray="4 3" />
      {[165, 225].map((y, k) => <g key={`c${k}`}><rect x={470} y={y - 20} width={92} height={40} rx={18} fill="none" stroke={ink} strokeWidth={1.3} strokeDasharray={k ? "4 3" : undefined} />
        <path d={`M482,${y} l10,-10 l10,20 l10,-20 l10,20 l10,-20 l10,20 l10,-10`} fill="none" stroke={wat} /></g>)}
      <text x={516} y={138} textAnchor="middle" style={txt}>2 × cooler {f(co.area_m2, 1)} m²</text>
      <text x={516} y={265} textAnchor="middle" style={sm}>{f(co.duty_kw)} kW · {co.medium === "air" ? `air ${f(co.air_kg_s, 1)} kg/s` : `water ${f(co.water_m3_h, 1)} m³/h`}</text>
      <text x={516} y={278} textAnchor="middle" style={sm}>transfer valve; spare dashed</text>
      <path d="M445,165 L445,80 L600,80 L600,155" stroke={sup} fill="none" />
      <text x={522} y={75} textAnchor="middle" style={sm}>cooler bypass</text>
      <line x1={562} y1={165} x2={590} y2={165} stroke={sup} strokeWidth={1.4} />
      <circle cx={600} cy={165} r={10} fill="var(--panel, #fff)" stroke={ink} />
      <text x={600} y={168} textAnchor="middle" style={{ fontSize: 7.5, fill: ink }}>TCV</text>
      <text x={600} y={192} textAnchor="middle" style={sm}>Cv {f(va.tcv?.cv, 0)}</text>
      {bubble(636, 128, "TIT", "tit-h")}<line x1={636} y1={141} x2={636} y2={165} stroke={ink} />
      {/* twin filters */}
      <line x1={610} y1={165} x2={660} y2={165} stroke={sup} strokeWidth={1.4} />
      {[165, 225].map((y, k) => <g key={`f${k}`}><rect x={660} y={y - 20} width={36} height={40} fill="none" stroke={ink} strokeWidth={1.3} strokeDasharray={k ? "4 3" : undefined} />
        <line x1={678} y1={y - 17} x2={678} y2={y + 17} stroke={ink} strokeDasharray="2 2" /></g>)}
      <text x={678} y={265} textAnchor="middle" style={txt}>2 × filter {f(fi.rating_um)} µm</text>
      <text x={678} y={278} textAnchor="middle" style={sm}>clean {f(fi.clean_dp_bar, 2)} · alarm {f(fi.dirty_dp_bar, 1)} bar</text>
      {bubble(726, 225, "PDIT", "pdit")}<line x1={696} y1={195} x2={713} y2={220} stroke={ink} />
      {/* header with the rundown tank */}
      <line x1={696} y1={165} x2={hx} y2={165} stroke={sup} strokeWidth={2} />
      {bubble(752, 128, "PIT", "pit")}<line x1={752} y1={141} x2={752} y2={165} stroke={ink} />
      <text x={752} y={104} textAnchor="middle" style={sm}>header {f(l.supply_pressure_barg, 1)} barg</text>
      {rt && <g><rect x={770} y={22} width={60} height={42} fill="none" stroke={ink} strokeWidth={1.3} /><line x1={800} y1={64} x2={800} y2={165} stroke={sup} />
        <text x={838} y={38} style={txt}>rundown tank {f(l.rundown_tank_l)} L</text><text x={838} y={52} style={sm}>coast-down {f(cd.time_s)} s</text></g>}
      {/* consumers and the drain */}
      <line x1={hx} y1={165} x2={hx} y2={177 + (shown.length - 1) * 26} stroke={sup} strokeWidth={1.6} />
      {shown.map((c, i) => <g key={i}>
        <line x1={hx} y1={177 + i * 26} x2={cx} y2={177 + i * 26} stroke={sup} />
        <rect x={cx} y={167 + i * 26} width={160} height={20} fill="none" stroke={ink} />
        <text x={cx + 6} y={181 + i * 26} style={{ fontSize: 9.5, fill: ink }}>{String(c.consumer).replace(/^Compressor · /, "").replace(/\s*\(.*$/, "").slice(0, 24)}</text>
        <text x={cx + 154} y={181 + i * 26} textAnchor="end" style={sm}>{f(c.flow_l_min)} L/min</text>
        <line x1={cx + 160} y1={177 + i * 26} x2={1020} y2={177 + i * 26} stroke={drn} />
      </g>)}
      {cons.length > shown.length && <text x={cx + 6} y={181 + shown.length * 26} style={sm}>+ {cons.length - shown.length} more (table below)</text>}
      <path d="M1020,177 L1020,410 L200,410 L200,390" fill="none" stroke={drn} strokeWidth={1.6} />
      <text x={610} y={426} textAnchor="middle" style={sm}>drains {f(l.return_temperature_c, 1)} °C → reservoir · total {f(l.normal_flow_l_min)} L/min</text>
      {bubble(1020, 380, "TIT", "tit-d")}
    </svg>
  );
}

const kv = (rows: [string, unknown, string, number?][]) => rows.map(([q, v, u, nd]) => ({ q, v, u, nd: nd ?? 1 }));

export function LubeConsole({ l }: { l: Json }) {
  const { sys } = useKit();
  const pu = l.pumps ?? {}, va = l.valves ?? {}, co = l.coolers ?? {}, fi = l.filters ?? {}, rs = l.reservoir ?? {}, cd = l.coastdown ?? {}, oil = l.oil ?? {};
  const vcols = [tcol("q", "Quantity", (x) => x.q), { key: "v", label: "Value", get: (x: Json) => (typeof x.v === "number" ? show(x.v, x.u, sys, x.nd)[0] : String(x.v ?? "–")), text: false },
    tcol("u", "Unit", (x) => (typeof x.v === "number" ? show(x.v, x.u, sys, x.nd)[1] : x.u), { cls: () => "mut" })];
  const acc = cd.accumulator;
  return <>
    <KpiStrip items={[{ label: "Normal oil flow", value: l.normal_flow_l_min, unit: "L/min", nd: 0 }, { label: "Cooler duty", value: l.cooler_duty_kw, unit: "kW", nd: 0 },
      { label: "Pump rated flow", value: l.pump_rated_flow_l_min, unit: "L/min", nd: 0 }, { label: "Pump motor", value: l.pump_motor_kw, unit: "kW", nd: 1, calc: "Pump power at relief setting" },
      { label: "Cooler area (incl. fouling)", value: l.cooler_area_m2, unit: "m²", nd: 1 }, { label: "Reservoir volume", value: l.reservoir_total_l, unit: "L", nd: 0 },
      { label: "Coast-down time", value: l.coastdown_s, unit: "s", nd: 0 }]} />
    <Panel title="System schematic" sub="API 614 Part 2 special-purpose console (simplified; one of each twin item shown dashed)"><LubeSchematic l={l} /></Panel>
    <ResultTable title="Oil consumers" sub="Flow, heat and outlet temperature of each consumer at the maximum continuous speed" testid="lube-consumers" rows={l.consumers ?? []}
      cols={[tcol("c", "Consumer", (x) => x.consumer), ncol("l", "Heat", (x) => x.loss_kw, "kW", 2), ncol("q", "Oil flow", (x) => x.flow_l_min, "L/min", 1),
        ncol("t", "Outlet", (x) => x.oil_out_c, "°C", 1), tcol("s", "Source", (x) => x.source, { cls: () => "mut" })]}
      foot={<span>Total {f(l.normal_flow_l_min)} L/min and {f(l.total_loss_kw, 1)} kW; mixed return {f(l.return_temperature_c, 1)} °C. Pump rated
        flow {f(l.pump_rated_flow_l_min)} L/min (margin {f(pu.rated_flow_l_min / l.normal_flow_l_min, 2)}).</span>} />
    <ResultTable title="Console summary" sub="Package data" testid="lube-console" rows={(l.console ?? []).map((c: Json) => ({ q: c.item, v: c.value, u: c.unit, nd: 1 }))} cols={vcols} />
    <ResultTable title="Pumps and valves" sub="Pressure budget, relief, spill-back and temperature control" testid="lube-pumps" cols={vcols} rows={kv([
      ["Pump type / main drive", `${pu.type} / ${pu.main_drive}`, ""], ["Rated flow (each)", pu.rated_flow_l_min, "L/min", 0],
      ["Rated discharge pressure", pu.discharge_pressure_barg, "barg", 2], ["Least discharge pressure (budget)", pu.required_discharge_barg, "barg", 2],
      ["Shaft power at rated point", pu.shaft_kw, "kW", 2], ["Power at relief setting", pu.power_at_relief_kw, "kW", 2], ["Motor (standard size)", pu.motor_kw, "kW", 1],
      ["Relief valve set pressure", pu.relief_set_barg, "barg", 2], ["PCV Cv, both pumps / one pump", `${f(va.pcv?.cv_max, 1)} / ${f(va.pcv?.cv_min, 1)}`, ""],
      ["TCV Cv (three-way)", va.tcv?.cv, "", 1], ["TCV set point", va.tcv?.setpoint_c, "°C", 1]])} />
    <ResultTable title="Coolers and filters" sub="Twin 100 % with transfer valves" testid="lube-coolers" cols={vcols} rows={kv([
      ["Cooler duty (consumers + pump)", co.duty_kw, "kW", 1], ["Oil in / out", `${f(co.oil_in_c, 1)} / ${f(co.oil_out_c, 1)}`, "°C"],
      ["Coolant in / out", `${f(co.coolant_in_c, 1)} / ${f(co.coolant_out_c, 1)}`, "°C"], ["LMTD (counter-flow)", co.lmtd_c, "K", 1], ["Correction F (1-2)", co.f_correction, "", 3],
      ["U clean / fouled", `${f(co.u_clean_w_m2k)} / ${f(co.u_fouled_w_m2k)}`, "W/(m² K)"], ["Area (each)", co.area_m2, "m²", 2], ["Approach", co.approach_k, "K", 1],
      co.medium === "air" ? ["Cooling air", co.air_kg_s, "kg/s", 2] : ["Cooling water", co.water_m3_h, "m³/h", 1],
      ["Filter rating", fi.rating_um, "µm", 0], ["Clean dp at 38 °C / in service / cold start", `${f(fi.clean_dp_38c_bar, 2)} / ${f(fi.clean_dp_bar, 2)} / ${f(fi.clean_dp_start_bar, 2)}`, "bar"],
      ["High dp alarm, change-over", fi.dirty_dp_bar, "bar", 2], ["Element collapse rating, at least", fi.collapse_dp_min_bar, "bar", 1]])} />
    <ResultTable title="Reservoir, heater and coast-down" sub={`${oil.grade}; ν ${f(oil.viscosity_supply_cst, 1)} cSt supply, ${f(oil.viscosity_return_cst, 1)} cSt return`} testid="lube-reservoir" cols={vcols} rows={kv([
      ["Retention capacity", rs.retention_l, "L", 0], ["Working capacity", rs.working_l, "L", 0], ["Rundown capacity", rs.rundown_l, "L", 0], ["Total volume", rs.total_l, "L", 0],
      ["Free surface (least)", `${f(rs.free_surface_m2, 2)} (${f(rs.free_surface_min_m2, 2)})`, "m²"], ["Plan", `${f(rs.length_m, 2)} × ${f(rs.width_m, 2)}`, "m"],
      ["Max / min operating level", `${f(rs.max_operating_level_mm)} / ${f(rs.min_operating_level_mm)}`, "mm"], ["Least start temperature", rs.start_temperature_c, "°C", 1],
      ["Heater", rs.heater_kw, "kW", 2], ["Heater sheath area, at least", rs.heater_sheath_cm2, "cm²", 0],
      ["Train inertia at compressor speed", cd.train_inertia_kgm2, "kg·m²", 2], ["Coast-down time (to 5 % speed)", cd.time_s, "s", 0],
      ["Rundown tank", l.rundown_tank_l || "none", l.rundown_tank_l ? "L" : "", 0],
      ["Accumulator gas volume", acc ? acc.gas_volume_l : "none", acc ? "L" : "", 0]])} />
    <ResultTable title="Instruments, alarms and trips" sub="Set points and the logic behind them" testid="lube-instruments" rows={l.instruments ?? []}
      cols={[tcol("i", "Instrument", (x) => x.instrument), tcol("s", "Service", (x) => x.service), ncol("n", "Normal", (x) => x.normal, "", 2),
        ncol("p", "Set point", (x) => x.setpoint, "", 2), tcol("u", "Unit", (x) => x.unit, { cls: () => "mut" }), tcol("a", "Action", (x) => x.action),
        tcol("g", "Logic", (x) => x.logic, { cls: () => "mut" })]} />
  </>;
}
