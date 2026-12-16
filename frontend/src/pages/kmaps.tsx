// 0.7.2: the performance map (view Maps) built with the page kit (mock-up 01-map). Everything of the 0.6 Selection & performance
// page is kept: the map in four quantities, the sizing numbers, the operating cases, stages and type screening, checks, the
// calculation traces and the bundle machine of a case book.
import { useMemo, useState } from "react";
import { fmt, type Json } from "../api";
import { Register } from "../components/Calc";
import { FixMachineCard } from "../workflow";
import { MachineEditor } from "./casebook";
import { machineState } from "./fingerprint";
import { checksFor, Trace, type Ctx } from "./common";
import { CheckBar, ChartFrame, EmptyState, Field, Fold, foldMeta, InputsPanel, KitPage, KpiStrip, markOf, PageHeader, Readout, ResultTable, Seg,
  Skeleton, SplitLayout, kfmt, usePageTab, useSys, type Col, type Mark } from "../kit/kit";
import { show } from "../kit/units";

type View = "head" | "pressure_ratio" | "eta_p" | "power_kw";
const VIEWS: [View, string][] = [["head", "Head"], ["pressure_ratio", "Pressure ratio"], ["eta_p", "Efficiency"], ["power_kw", "Power"]];
const Y: Record<View, [string, string, number]> = { head: ["Polytropic head Hp [kJ/kg]", "head_kj_kg", 1], pressure_ratio: ["Pressure ratio p₂/p₁ [–]", "pressure_ratio", 1],
  eta_p: ["Polytropic efficiency ηp [%]", "eta_p", 100], power_kw: ["Shaft power P [kW]", "power_kw", 1] };
const C = { line: "#0072B2", surge: "#C0392B", margin: "#D55E00", stone: "#5B6878", case: "#E69F00", design: "#0B5CAD" };

/** The design case of the project (index). */
const designIdx = (p: Json) => Math.max(0, (p.cases ?? []).findIndex((x: Json) => x.is_design));

/** The bundle machine inputs (also on Cases & bundles), for the Machine stage. */
function BundleMachine({ c }: { c: Ctx }) {
  const book = c.project.case_book;
  const bi = Math.min(book.active_bundle ?? 0, book.bundles.length - 1);
  const b = book.bundles[bi];
  const setBundle = (nb: Json) => c.setProject({ ...c.project, case_book: { ...book, bundles: book.bundles.map((x: Json, i: number) => (i === bi ? nb : x)) } });
  return <div className="content-06"><MachineEditor b={b} setBundle={setBundle} fixed={machineState(c.project, bi)} used={c.results?.bundle?.index === bi ? c.results.sizing : undefined} />
    <p className="muted small">Changes are used at the next Run all. The cases and the gas of each section are on Cases & bundles.</p></div>;
}

function MapInputs({ c }: { c: Ctx }) {
  const p = c.project, r = c.results;
  const di = designIdx(p);
  const dc = p.cases?.[di];
  const db = p.design_basis, cr = p.criteria, tg = p.targets ?? { surge_margin_target_pct: 15, leakage_limit_pct: 5, attention_fraction: 0.9 };
  const setCase = (k: string, v: Json) => c.setProject({ ...p, cases: p.cases.map((x: Json, i: number) => (i === di ? { ...x, [k]: v } : x)) });
  const setDb = (k: string, v: Json) => c.setProject({ ...p, design_basis: { ...db, [k]: v } });
  const setCr = (k: string, v: Json) => c.setProject({ ...p, criteria: { ...cr, [k]: v } });
  const setTg = (k: string, v: Json) => c.setProject({ ...p, targets: { ...tg, [k]: v } });
  const st = r?.gas?.suction_state;
  const rated = r?.sizing?.speed_rpm;
  const smMin = Math.min(...(r?.operating_points ?? []).map((o: Json) => o.surge_margin ?? Infinity));
  const smAtt = Number.isFinite(smMin) && smMin * 100 < tg.surge_margin_target_pct;
  return (
    <InputsPanel page="maps">
      <Fold id="gas" title="Gas & suction" help="k-cases" meta={foldMeta(5)}>
        <Field label="Molar mass" sym="M" value={r?.gas?.mw ?? null} unit="kg/kmol" nd={2} calc hint="From the gas page" />
        <Field label="Suction pressure" sym="p₁" value={dc?.suction_pressure_bara} unit="bar(a)" nd={2} range={[0.05, 1000]}
          hint={`Design case ${dc?.name ?? ""}`} onChange={(v) => setCase("suction_pressure_bara", v)} />
        <Field label="Suction temperature" sym="T₁" value={dc?.suction_temperature_c} unit="°C" nd={1} range={[-200, 400]} hint="Design case" onChange={(v) => setCase("suction_temperature_c", v)} />
        <Field label="Compressibility" sym="Z₁" value={st?.Z ?? null} unit="-" nd={3} calc hint="Calculated at p₁, T₁" />
        <Field label="Isentropic exponent" sym="κ" value={st?.n_s ?? null} unit="-" nd={3} calc hint="Calculated at p₁, T₁" />
      </Fold>
      <Fold id="speed" title="Speed" help="k-speed" meta={foldMeta(4)}>
        <Field label="Rated speed" sym="N" value={db.speed_rpm_override ?? null} unit="rpm" nd={0} nullable placeholder={rated ? kfmt(rated, 0) : "auto"}
          range={[100, 100000]} hint={db.speed_rpm_override ? "Override" : "Blank = from the sizing"} onChange={(v) => setDb("speed_rpm_override", v)} />
        <Field label="Minimum speed" value={db.min_operating_speed_pct} unit="%" nd={0} range={[10, 100]} hint={rated ? `= ${kfmt(rated * db.min_operating_speed_pct / 100, 0)} rpm` : "Of rated speed"}
          onChange={(v) => setDb("min_operating_speed_pct", v)} />
        <Field label="Max. continuous speed" value={db.max_continuous_speed_pct} unit="%" nd={0} range={[90, 130]}
          hint={rated ? `= ${kfmt(rated * db.max_continuous_speed_pct / 100, 0)} rpm` : "MCS, of rated"} onChange={(v) => setDb("max_continuous_speed_pct", v)} />
        <Field label="Trip speed" value={db.trip_speed_pct} unit="%" nd={0} range={[95, 140]} hint="Of rated speed" onChange={(v) => setDb("trip_speed_pct", v)} />
      </Fold>
      <Fold id="margins" title="Map & margins" help="k-targets" meta={foldMeta(smAtt ? 3 : 4, smAtt ? 1 : 0)}>
        <Field label="Min. surge margin" value={(cr.surge_margin_min ?? 0.1) * 100} unit="%" nd={1} range={[0, 50]} hint="Acceptance criterion: below it a case fails"
          onChange={(v) => setCr("surge_margin_min", v / 100)} />
        <Field label="Anti-surge control line" value={(db.surge_control_margin ?? 0.1) * 100} unit="%" nd={1} range={[0, 50]}
          hint="Flow margin from surge the recycle valve keeps; a case left of it runs on the line with the excess recycled"
          onChange={(v) => setDb("surge_control_margin", v / 100)} />
        <Field label="Surge-margin target" value={tg.surge_margin_target_pct} unit="%" nd={1} range={[0, 60]} hint="Project target: below it a case needs attention"
          state={smAtt ? "attention" : undefined} msg={smAtt ? <>Smallest surge margin {kfmt(smMin * 100, 1)} % is below the target.</> : undefined}
          onChange={(v) => setTg("surge_margin_target_pct", v)} />
        <Field label="Attention from" value={(tg.attention_fraction ?? 0.9) * 100} unit="%" nd={0} range={[50, 100]} hint="Share of a limit that is flagged"
          onChange={(v) => setTg("attention_fraction", v / 100)} />
      </Fold>
      <Fold id="limits" title="Sizing limits" help="k-basis" open={false} meta={foldMeta(4)}>
        <Field label="Max. tip speed" sym="u₂" value={db.max_tip_speed_m_s} unit="m/s" nd={0} range={[50, 600]} onChange={(v) => setDb("max_tip_speed_m_s", v)} />
        <Field label="Max. machine Mach" sym="Mu" value={db.max_machine_mach} unit="-" nd={2} range={[0.2, 1.6]} onChange={(v) => setDb("max_machine_mach", v)} />
        <Field label="Head coefficient" sym="ψ" value={db.head_coefficient} unit="-" nd={2} range={[0.2, 0.8]} onChange={(v) => setDb("head_coefficient", v)} />
        <Field label="Impellers per casing, max." value={db.max_impellers_per_casing} kind="int" unit="-" range={[1, 12]} onChange={(v) => setDb("max_impellers_per_casing", v)} />
      </Fold>
    </InputsPanel>
  );
}

export function MapPage(c: Ctx) {
  const r = c.results;
  const sys = useSys();
  const [view, setView] = useState<View>("head");
  const [pick, setPick] = useState<number | null>(null);
  const checks = checksFor(r, ["aero"]);
  const bundleMode = !!c.project?.case_book?.bundle_analysis && (c.project.case_book.bundles?.length ?? 0) > 0;
  const tabs = [{ id: "map", label: "Map" }, { id: "stages", label: "Stages & type", n: r?.sizing?.stages?.length },
    { id: "checks", label: "Checks", n: checks.length || "" }, { id: "how", label: "How it is calculated" }, ...(bundleMode ? [{ id: "machine", label: "Bundle machine" }] : [])];
  const [tab, setTab] = usePageTab("maps", tabs);
  const tg = c.project.targets?.surge_margin_target_pct ?? 15;
  const smMin = (c.project.criteria?.surge_margin_min ?? 0.1);
  const ops: Json[] = r?.operating_points ?? [];
  const caseMark = (o: Json): Mark => (o.feasible === false || o.surge_margin == null ? "fail" : o.surge_margin < smMin ? "fail" : o.surge_margin * 100 < tg ? "att" : "ok");

  const chart = useMemo(() => {
    if (!r) return null;
    const pm = r.performance_map;
    const [ylab, key, k] = Y[view];
    const yv = (p: Json) => (p[key] == null ? null : p[key] * k);
    const lines = pm.lines.map((l: Json) => ({ x: l.points.map((p: Json) => p.q_am3_h), y: l.points.map(yv), mode: "lines",
      name: `${fmt(l.speed_frac * 100, 0)} % (${fmt(l.speed_rpm, 0)} rpm)`, line: { color: C.line, width: l.speed_frac === 1 ? 2 : 1.4 } }));
    const surge = pm.surge_line;
    const marg = surge.map((p: Json) => ({ ...p, q_am3_h: p.q_am3_h * (1 + smMin) }));
    const data: Json[] = [...lines,
      { x: surge.map((p: Json) => p.q_am3_h), y: surge.map(yv), name: "Surge line", mode: "lines", line: { color: C.surge, width: 2 } },
      { x: marg.map((p: Json) => p.q_am3_h), y: marg.map(yv), name: `Min. surge margin ${fmt(smMin * 100, 0)} %`, mode: "lines", line: { color: C.surge, width: 1.2, dash: "dash" } },
      { x: pm.stonewall_line.map((p: Json) => p.q_am3_h), y: pm.stonewall_line.map(yv), name: "Stonewall", mode: "lines", line: { color: C.stone, width: 1.2, dash: "dot" } }];
    const opsOk = ops.filter((o) => o.q_am3_h && o[key === "pressure_ratio" ? "discharge_bara" : key] != null);
    const yo = (o: Json) => (key === "pressure_ratio" ? (o.discharge_bara && pm.suction_conditions?.P_bara ? o.discharge_bara / pm.suction_conditions.P_bara : null) : o[key] * k);
    const cases = opsOk.map((o) => ({ o, i: ops.indexOf(o), y: yo(o) })).filter((x) => x.y != null);
    data.push({ x: cases.map((x) => x.o.q_am3_h), y: cases.map((x) => x.y), text: cases.map((x) => x.o.case), name: "Operating cases", mode: "markers+text",
      marker: { color: C.case, size: 8, symbol: "diamond", line: { color: "#5B3A00" } } });
    const sel = cases.find((x) => x.i === c.caseIdx);
    if (sel) data.push({ x: [sel.o.q_am3_h], y: [sel.y], name: `Picked case ${sel.o.case}`, mode: "markers", marker: { color: "none", size: 15, symbol: "circle", line: { color: C.design } } });
    // the band between surge and the minimum surge margin
    const band = surge.length > 1 ? [...surge.map((p: Json) => [p.q_am3_h, yv(p)]), ...[...marg].reverse().map((p: Json) => [p.q_am3_h, yv(p)])].filter((q) => q[1] != null) : [];
    const layout = { xaxis: { title: "Actual inlet flow Q₁ [m³/h]" }, yaxis: { title: ylab },
      shapes: band.length > 2 ? [{ type: "polygon", points: band, fillcolor: C.surge, opacity: 0.1 }] : [] };
    return { data, layout, nLines: lines.length, cases };
  }, [r, view, c.caseIdx, smMin]); // eslint-disable-line react-hooks/exhaustive-deps

  const readout = (q: { i: number; j: number; x: number; y: number }) => {
    if (!chart || !r) return null;
    const pm = r.performance_map;
    if (q.i < chart.nLines) {
      const l = pm.lines[q.i], p = l.points[q.j];
      return <Readout title={`${fmt(l.speed_frac * 100, 0)} % speed · ${kfmt(l.speed_rpm, 0)} rpm`} rows={[
        ["Q₁", ...show(p.q_am3_h, "m³/h", sys, 0)] as [string, string, string], ["Hp", ...show(p.head_kj_kg, "kJ/kg", sys, 1)] as [string, string, string],
        ["ηp", kfmt(p.eta_p * 100, 1), "%"], ["p₂/p₁", kfmt(p.pressure_ratio, 3)], ["Power", ...show(p.power_kw, "kW", sys, 0)] as [string, string, string]]} />;
    }
    const caseSeries = chart.data.findIndex((d: Json) => d.name === "Operating cases");
    if (q.i === caseSeries || q.i === caseSeries + 1) {
      const o = q.i === caseSeries ? chart.cases[q.j]?.o : ops[c.caseIdx];
      if (!o) return null;
      return <Readout title={`${o.case} · ${kfmt(o.speed_rpm, 0)} rpm`} rows={[["Q₁", ...show(o.q_am3_h, "m³/h", sys, 0)] as [string, string, string],
        ["Hp", ...show(o.head_kj_kg, "kJ/kg", sys, 1)] as [string, string, string], ["ηp", kfmt(o.eta_p * 100, 1), "%"],
        ["Surge margin", kfmt((o.surge_margin ?? NaN) * 100, 1), "%"], ["Power", ...show(o.power_kw, "kW", sys, 0)] as [string, string, string]]} />;
    }
    return <Readout title={chart.data[q.i]?.name} rows={[["Q₁", ...show(q.x, "m³/h", sys, 0)] as [string, string, string], [Y[view][0].split(" [")[0], kfmt(q.y, 2)]]} />;
  };

  const caseCols: Col[] = [
    { key: "case", label: "Case", get: (o) => o.case, text: true },
    { key: "sp", label: "Speed", get: (o) => (o.speed_frac ?? NaN) * 100, unit: "%", nd: 1 },
    { key: "n", label: "Speed", sym: "N", get: (o) => o.speed_rpm, unit: "rpm", nd: 0, calc: "Speed rpm" },
    { key: "q", label: "Flow", sym: "Q₁", get: (o) => o.q_am3_h, unit: "m³/h", nd: 0 },
    { key: "m", label: "Mass flow", sym: "ṁ", get: (o) => o.mass_flow_kg_s, unit: "kg/s", nd: 2 },
    { key: "h", label: "Head", sym: "Hp", get: (o) => o.head_kj_kg, unit: "kJ/kg", nd: 1 },
    { key: "e", label: "Efficiency", sym: "ηp", get: (o) => (o.eta_p == null ? null : o.eta_p * 100), unit: "%", nd: 1, calc: "ηp" },
    { key: "p2", label: "Discharge", sym: "p₂", get: (o) => o.discharge_bara, unit: "bar(a)", nd: 2, calc: "Discharge pressure bara" },
    { key: "t2", label: "Discharge", sym: "T₂", get: (o) => o.discharge_c, unit: "°C", nd: 1, calc: "Discharge T °C" },
    { key: "pw", label: "Power", sym: "P", get: (o) => o.power_kw, unit: "kW", nd: 0, calc: "Power kW" },
    { key: "sm", label: "Surge margin", get: (o) => (o.surge_margin == null ? null : o.surge_margin * 100), unit: "%", nd: 1,
      cls: (o) => (caseMark(o) === "att" ? "x" : caseMark(o) === "fail" ? "xf" : "") },
    { key: "notes", label: "Notes", get: (o) => (o.notes ?? []).join("; ") || (o.feasible === false ? "Outside the map" : "–"), text: true, cls: () => "mut wrap" },
  ];

  const body = () => {
    if (tab === "machine" && bundleMode) return <div className="kscroll"><BundleMachine c={c} /></div>;
    if (!r) return <div className="kscroll">{bundleMode && <FixMachineCard c={c} onEdit={() => setTab("machine")} />}
      {c.running ? <Skeleton caption="Running the analysis · performance map" /> : <EmptyState text="This page shows the performance map once the analysis has run. The inputs on the left are used by the run." />}</div>;
    const sz = r.sizing, pm = r.performance_map;
    if (tab === "stages") return <div className="kscroll">
      <ResultTable title="Stage-by-stage design" sub={`${sz.stages.length} impellers · ${sz.n_sections} section${sz.n_sections > 1 ? "s" : ""}`} rows={sz.stages} cols={[
        { key: "i", label: "Stage", get: (s) => String(s.index + 1), text: true }, { key: "sec", label: "Section", get: (s) => String(s.section + 1), text: true },
        { key: "phi", label: "Flow coefficient", sym: "φ", get: (s) => s.phi, nd: 4 }, { key: "psi", label: "Head coefficient", sym: "ψ", get: (s) => s.psi, nd: 3 },
        { key: "eta", label: "Efficiency", sym: "ηp", get: (s) => s.eta, nd: 3 }, { key: "q", label: "Inlet flow", sym: "Q", get: (s) => s.Q_in_m3_s, unit: "m³/s", nd: 3 },
        { key: "pi", label: "Inlet", sym: "p", get: (s) => s.P_in_bara, unit: "bar(a)", nd: 2 }, { key: "po", label: "Outlet", sym: "p", get: (s) => s.P_out_bara, unit: "bar(a)", nd: 2 },
        { key: "ti", label: "Inlet", sym: "T", get: (s) => s.T_in_c, unit: "°C", nd: 1 }, { key: "to", label: "Outlet", sym: "T", get: (s) => s.T_out_c, unit: "°C", nd: 1 },
        { key: "pw", label: "Power", sym: "P", get: (s) => s.power_kw, unit: "kW", nd: 0 }]} />
      <div className="krow">
        <ResultTable title="Compressor type screening" sub={<>Suction flow {show(sz.type_selection.suction_flow_am3_h, "m³/h", sys, 0).join(" ")} → <b>{sz.type_selection.recommended}</b></>}
          rows={Object.entries(sz.type_selection.ranges_am3_h)} sel={(x) => x[0] === sz.type_selection.recommended} cols={[{ key: "t", label: "Type", get: (x) => x[0], text: true },
            { key: "a", label: "From", get: (x) => x[1][0], unit: "m³/h", nd: 0 }, { key: "b", label: "To", get: (x) => x[1][1], unit: "m³/h", nd: 0 }]}
          foot={sz.type_selection.notes.join(" ")} />
        <span style={{ flex: 0.6 }} />
      </div>
    </div>;
    if (tab === "checks") return <div className="kscroll"><ResultTable title="Checks" sub="Selection, sizing and the map" rows={checks} mark={(i) => markOf(i.status)}
      cols={[{ key: "c", label: "Check", get: (i) => i.check.replace(/<=/g, "≤").replace(/>=/g, "≥"), text: true, cls: () => "wrap" },
        { key: "l", label: "Limit", get: (i) => i.criterion.replace(/<=/g, "≤").replace(/>=/g, "≥"), text: true },
        { key: "v", label: "Value", get: (i) => i.value }, { key: "r", label: "Reference", get: (i) => i.reference, text: true, cls: () => "mut" }]} /></div>;
    if (tab === "how") return <div className="kscroll content-06"><Trace trace={sz.trace} /><Trace trace={pm.trace} /></div>;
    return (
      <SplitLayout page="maps" left={<MapInputs c={c} />} right={<>
        {bundleMode && <FixMachineCard c={c} onEdit={() => setTab("machine")} />}
        <KpiStrip items={[{ label: "Speed", value: sz.speed_rpm, unit: "rpm", nd: 0 }, { label: "Impeller D2", value: sz.impeller_diameter_m * 1e3, unit: "mm", nd: 0 },
          { label: "Tip speed", value: sz.tip_speed_m_s, unit: "m/s", nd: 1 }, { label: "Machine Mach", value: sz.machine_mach, nd: 3 },
          { label: "Polytropic head", value: sz.polytropic_head_total_j_kg / 1e3, unit: "kJ/kg", nd: 1 }, { label: "ηp overall", value: sz.polytropic_efficiency_overall, nd: 3 },
          { label: "Shaft power", value: sz.shaft_power_kw, unit: "kW", nd: 0 }, { label: "Driver rating", value: sz.driver_rating_kw, unit: "kW", nd: 0 }]} />
        {chart && <ChartFrame testid="map-chart" title="Performance map" height={430}
          sub={`${sz.configuration} · suction ${show(pm.suction_conditions?.P_bara ?? r.gas.suction_state.P / 1e5, "bar(a)", sys, 2).join(" ")}, ${show(pm.suction_conditions?.T_c ?? r.gas.suction_state.T - 273.15, "°C", sys, 1).join(" ")}`}
          tools={<Seg value={view} items={VIEWS} onChange={setView} label="Quantity" />}
          legend={[{ label: "Speed lines", color: C.line }, { label: "Surge", color: C.surge }, { label: `Min. margin ${fmt(smMin * 100, 0)} %`, color: C.surge, kind: "dash" },
            { label: "Stonewall", color: C.stone, kind: "dot" }, { label: "Operating cases", color: C.case, kind: "diamond" }, { label: "Picked case", color: C.design, kind: "ring" }]}
          data={chart.data} layout={chart.layout} readout={readout} />}
        <ResultTable testid="map-cases" title="Key results" sub={`${ops.length} case${ops.length === 1 ? "" : "s"} · surge-margin target ≥ ${fmt(tg, 0)} %`} rows={ops} cols={caseCols}
          mark={caseMark} sel={(_, i) => i === (pick ?? c.caseIdx)} onRow={(_, i) => { setPick(i); c.setCaseIdx(i); }}
          foot={<><span>Surge margin = (Q₁ − Q₁,surge) / Q₁ at the same speed.</span><span>Acceptance ≥ {fmt(smMin * 100, 0)} % (fail) · project target ≥ {fmt(tg, 0)} % (attention).</span>
            <span>Click a case to pick it for every page.</span></>} />
        <ResultTable title="Configuration" sub="Sizing summary" rows={[sz]} cols={[{ key: "c", label: "Configuration", get: (s) => s.configuration, text: true },
          { key: "t", label: "Recommended type", get: (s) => s.type_selection.recommended, text: true },
          { key: "ns", label: "Specific speed", sym: "Ns", get: (s) => s.specific_speed, nd: 3 }, { key: "ds", label: "Specific diameter", sym: "Ds", get: (s) => s.specific_diameter, nd: 2 },
          { key: "gp", label: "Gas power", get: (s) => s.gas_power_kw, unit: "kW", nd: 0 }]} />
      </>} />
    );
  };
  return (
    <KitPage id="maps">
      {r && <Register traces={[r.sizing.trace, r.performance_map.trace]} />}
      <PageHeader crumb={["Aero"]} title="Performance map" help="compressor" tabs={tabs} tab={tab} onTab={setTab} />
      <CheckBar items={checks} onShow={(i) => { const k = ops.findIndex((o) => i.check.endsWith(`- ${o.case}`)); if (k >= 0) { setPick(k); c.setCaseIdx(k); if (tab !== "map") setTab("map"); return true; } }} />
      {body()}
    </KitPage>
  );
}
