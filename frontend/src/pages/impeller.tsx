import { useState } from "react";
import { fmt, type Json } from "../api";
import { FIELDS } from "../components/feaFields";
import { MeridionalSketch, VelocityTriangles } from "../components/ImpellerSketches";
import { Register } from "../components/Calc";
import { MODULES } from "../modules";
import { Lazy, cas, sub, ImpellerFEAView, SectionPlot, Kpis, Trace, checksFor, splitUnit, type Ctx } from "./common";
import { CheckBar, ChartFrame, colsOf, EmptyState, Field, Fold, foldMeta, InputsPanel, KitPage, KpiStrip, markOf, PageHeader, Panel, ResultTable, Seg, Skeleton,
  SplitLayout, kfmt, usePageTab, useSys, type Mark } from "../kit/kit";
import { digitsIn, show, toShown, toSI, unitIn } from "../kit/units";

export function ImpellerFEA({ fea }: { fea: Json }) {
  const [sel, setSel] = useState(0);
  const [field, setField] = useState("von_mises_mpa");
  const f = fea.impellers[Math.min(sel, fea.impellers.length - 1)];
  return (
    <section className="card accent" style={{ marginTop: 14 }}>
      <div className="row"><h3 style={{ margin: 0 }}>Impeller FEA — axisymmetric model, 3D result view</h3>
        <div className="chips" style={{ margin: 0 }}>{fea.impellers.map((x: Json, i: number) =>
          <button key={i} className={`chip ${sel === i ? "on" : ""}`} onClick={() => setSel(i)}>Impeller {x.impeller}</button>)}</div></div>
      <Kpis items={[["Peak σvm at MCS", `${fmt(f.max_vm_mcs_mpa, 0)} MPa`], ["Peak σvm at 115 %", `${fmt(f.max_vm_overspeed_mpa, 0)} MPa`],
        ["Yield use MCS / 115 %", `${fmt(f.yield_utilisation_mcs, 2)} / ${fmt(f.yield_utilisation_overspeed, 2)}`],
        ["Tip radial growth", `${fmt(f.tip_radial_growth_um, 0)} µm`], ["Eye growth / axial shift", `${fmt(f.eye_radial_growth_um, 0)} / ${fmt(f.eye_axial_shift_um, 0)} µm`],
        ["Mesh", `${f.elements} elements · ${f.nodes} nodes`]]} />
      <div className="grid">
        <Lazy><ImpellerFEAView key={sel} fea={f} /></Lazy>
        <div>
          <div className="chips">{FIELDS.slice(0, 5).map(([k, l]) => <button key={k} className={`chip ${field === k ? "on" : ""}`} onClick={() => setField(k)}>{l}</button>)}</div>
          <Lazy><SectionPlot model={f.model} field={field} caseName="MCS" /></Lazy>
          <p className="muted">Meridional section at MCS ({f.elements} quads; hover an element for its value). Range {fmt(Math.min(...f.model.cases.MCS[field]), 0)}–{fmt(Math.max(...f.model.cases.MCS[field]), 0)}.</p>
          <p className="muted">Eye growth and axial shift feed the eye-seal clearance check; blade stresses need a 3D cyclic-sector model.</p>
        </div>
      </div>
    </section>
  );
}

const VENDOR_FIELDS: [string, string, number][] = [["D2_mm", "D2 mm", 1], ["bore_mm", "Bore mm", 1], ["b2_mm", "b2 mm", 0.1], ["blades", "Blades", 1],
  ["mass_kg", "Mass kg", 0.01], ["cg_mm", "CG mm", 0.1], ["ip_kgm2", "Ip kg·m²", 0.001], ["it_kgm2", "It kg·m²", 0.001], ["yield_mpa", "Yield MPa", 1],
  ["uts_mpa", "UTS MPa", 1], ["E_gpa", "E GPa", 1], ["poisson", "Poisson ratio ν", 0.01], ["density_kg_m3", "Density ρ kg/m³", 1], ["temperature_c", "Operating temperature °C", 1],
  ["min_radial_interference_mm", "Min radial interference mm", 0.001]];

const VENDOR_LABEL: Record<string, string> = Object.fromEntries(VENDOR_FIELDS.map(([k, l]) => [k, l]));
const MODULE = MODULES.find((m) => m.id === "impellers")!;
type Col = [string, (r: Json) => unknown, number?];
const imp: Col = ["Impeller", (i) => String(i.index + 1)];
/** The velocity-triangle table split into three readable groups instead of one 22-column table. */
const VT_GROUPS: [string, string, Col[]][] = [
  ["inlet", "Inlet (eye)", [imp, ["cm1 m/s", (i) => i.triangles.inlet.tip.cm, 0], ["U1 tip m/s", (i) => i.triangles.inlet.tip.U, 0],
    ["w1 tip m/s", (i) => i.triangles.inlet.tip.w, 0], ["β1 hub °", (i) => i.triangles.inlet.hub.beta_deg], ["β1 mean °", (i) => i.triangles.inlet.mean.beta_deg],
    ["β1 tip °", (i) => i.triangles.inlet.tip.beta_deg], ["β1b tip °", (i) => i.triangles.inlet.tip.beta_blade_deg], ["Incidence °", (i) => i.triangles.inlet.tip.incidence_deg],
    ["Mrel1", (i) => i.triangles.inlet.tip.relative_mach, 3]]],
  ["outlet", "Outlet (tip)", [imp, ["U2 m/s", (i) => i.triangles.outlet.U, 0], ["cm2 m/s", (i) => i.triangles.outlet.cm, 0],
    ["cu2 m/s", (i) => i.triangles.outlet.cu, 0], ["w2 m/s", (i) => i.triangles.outlet.w, 0], ["β2 flow °", (i) => i.triangles.outlet.beta_deg],
    ["β2 blade °", (i) => i.triangles.outlet.beta_blade_deg, 0], ["Slip σ", (i) => i.slip_factor, 3],
    ["de Haller", (i) => (i.de_haller < 0.55 ? `${fmt(i.de_haller, 2)} – below 0.55` : fmt(i.de_haller, 2))]]],
  ["coef", "Coefficients", [imp, ["b2/D2", (i) => i.b2_D2, 4], ["Flow coefficient φ", (i) => i.flow_coefficient, 4],
    ["Head coefficient ψ", (i) => i.head_coefficient, 3], ["Work μ", (i) => i.work_coefficient, 3]]],
];

const unitOfLabel = (l: string) => splitUnit(l);

/** The impeller design page (0.7.2 page kit): the impeller picked, its vendor values on the left; velocity triangles, meridional
 *  section, aero table, speeds, mass properties, material, disk stress and the vendor validation on the right. */
export function ImpellerPage(c: Ctx) {
  const k = cas(c);
  const sys = useSys();
  const [sel, setSel] = useState(0);
  const [grp, setGrp] = useState("inlet");
  const checks = checksFor(c.results, MODULE.checks);
  const tabs = [{ id: "results", label: "Results" }, { id: "vendor", label: "Vendor data", n: (c.project.impeller_vendor ?? []).length || "" },
    { id: "checks", label: "Checks", n: checks.length || "" }, { id: "how", label: "How it is calculated" }];
  const [tab, setTab] = usePageTab("impellers", tabs);
  const header = <PageHeader crumb={["Mechanical"]} title="Impeller design" help="impellers" tabs={tabs} tab={tab} onTab={setTab} />;
  if (!k) return <KitPage id="impellers">{header}<CheckBar items={checks} /><div className="kscroll">
    {c.running ? <Skeleton caption="Running the analysis · impellers" /> : <EmptyState text="This page shows the impellers once the analysis has run: velocity triangles, geometry, mass properties and the disk stress." />}</div></KitPage>;
  const imps: Json[] = k.impellers.impellers;
  const st = k.impeller_stress.impellers;
  const i0 = Math.min(sel, imps.length - 1);
  const g = imps[i0];
  const d = st[Math.min(sel, st.length - 1)].mcs;
  const sp = k.lateral.speeds;
  const mcs = sp.mcs_rpm;
  const tip = (n: number) => n * Math.PI / 30 * g.D2_mm / 2000;
  const vend: Json[] = c.project.impeller_vendor ?? [];
  const setV = (n: number, key: string, val: number | null) => {
    const cur = vend.find((v) => v.impeller === n) ?? { impeller: n };
    const nv = { ...cur, [key]: val };
    const rest = vend.filter((v) => v.impeller !== n);
    sub(c, "impeller_vendor", Object.entries(nv).some(([q, x]) => q !== "impeller" && x != null) ? [...rest, nv].sort((a, b) => a.impeller - b.impeller) : rest);
  };
  const dhMin = Math.min(...imps.map((q) => q.de_haller));
  const mMax = Math.max(...imps.map((q) => q.triangles.inlet.tip.relative_mach));
  const m = g.material;
  const traces = [k.impellers.trace, k.impeller_stress.trace];
  const vt = VT_GROUPS.find((x) => x[0] === grp) ?? VT_GROUPS[0];
  const vg = vend.find((x) => x.impeller === g.index + 1) ?? {};
  const estOf = (q: Json, f: string) => (q.estimate?.[f] != null ? q.estimate[f] : typeof q[f] === "number" ? q[f] : null);
  const impMark = (s: Json): Mark => (s.overspeed_average_ratio > 1 ? "fail" : s.overspeed_yield_ratio > 1 ? "att" : "ok");

  const inputs = (
    <InputsPanel page="impellers">
      <Fold id="imp" title={`Impeller ${g.index + 1} of ${imps.length}`} help="k-impeller" meta={foldMeta(imps.length)}>
        <Field label="Impeller" value={String(i0)} options={imps.map((q, i) => [String(i), `Impeller ${q.index + 1}${q.vendor ? " · vendor data" : ""}`])} onChange={(v) => setSel(Number(v))} />
        <Field label="Tip diameter" sym="D₂" value={g.D2_mm} unit="mm" nd={1} calc hint={g.vendor?.D2_mm != null ? "Vendor" : "Sizing"} />
        <Field label="Tip width" sym="b₂" value={g.b2_mm} unit="mm" nd={2} calc hint={`b₂/D₂ ${kfmt(g.b2_D2, 4)}`} />
        <Field label="Eye diameter" sym="D₁" value={g.D1_eye_mm} unit="mm" nd={1} calc hint={`Eye/tip ${kfmt(g.eye_tip_ratio, 3)}`} />
        <Field label="Hub diameter" sym="dₕ" value={g.hub_mm} unit="mm" nd={1} calc hint={`Hub/tip ${kfmt(g.hub_tip_ratio, 3)}`} />
        <Field label="Blades" sym="z" value={g.blades} unit="-" nd={0} calc />
        <Field label="De Haller" sym="w₂/w₁" value={g.de_haller} unit="-" nd={2} calc state={g.de_haller < 0.55 ? "error" : g.de_haller < 0.7 ? "attention" : undefined}
          msg={g.de_haller < 0.55 ? "Below 0.55: excessive relative diffusion." : g.de_haller < 0.7 ? "0.55 – 0.7: normal for shroud tip, check." : undefined} hint="Limit ≥ 0.55" />
        <Field label="Inlet relative Mach" sym="Mrel₁" value={g.triangles.inlet.tip.relative_mach} unit="-" nd={2} calc hint="Limit ≤ 0.9"
          state={g.triangles.inlet.tip.relative_mach > 0.9 ? "error" : g.triangles.inlet.tip.relative_mach > 0.81 ? "attention" : undefined}
          msg={g.triangles.inlet.tip.relative_mach > 0.9 ? "Above 0.9." : g.triangles.inlet.tip.relative_mach > 0.81 ? "Within 90 % of the 0.9 limit." : undefined} />
      </Fold>
      <Fold id="vendor" title={`Vendor data, impeller ${g.index + 1}`} help="k-impeller" meta={<span>{Object.keys(vg).filter((q) => q !== "impeller" && vg[q] != null).length} entered</span>}>
        <p>Blank = the estimate (grey). Vendor values replace the estimates in the rotor model and the FEA at the next run.</p>
        {VENDOR_FIELDS.map(([f, l, stp]) => { const [name, u] = unitOfLabel(l); return (
          <Field key={f} label={name} value={vg[f] ?? null} unit={u === "kg·m²" ? "kg·m²" : u || "-"} nd={stp >= 1 ? 0 : stp >= 0.1 ? 1 : stp >= 0.01 ? 2 : 3}
            kind={f === "blades" ? "int" : "num"} nullable placeholder={estOf(g, f) != null ? kfmt(toShown(estOf(g, f), u, sys), digitsIn(2, u, sys)) : "–"}
            hint={vg[f] != null ? "Vendor" : "Estimate"} onChange={(v) => setV(g.index + 1, f, v)} />); })}
      </Fold>
    </InputsPanel>
  );

  const results = () => <>
    <KpiStrip items={[{ label: "Impellers in casing", value: String(imps.length) }, { label: `D2 (impeller ${g.index + 1})`, value: g.D2_mm, unit: "mm", nd: 0 },
      { label: "Tip speed at MCS", value: tip(mcs), unit: "m/s", nd: 0, sub: `${kfmt(mcs, 0)} rpm` },
      { label: "Min de Haller w2/w1,tip", value: dhMin, nd: 2, state: dhMin >= 0.7 ? "ok" : dhMin >= 0.55 ? "att" : "fail", sub: "limit ≥ 0.55" },
      { label: "Max inlet relative Mach", value: mMax, nd: 2, state: mMax <= 0.9 ? "ok" : "fail", sub: "limit ≤ 0.9" },
      { label: "Impellers with vendor data", value: String(vend.length), sub: "Vendor data tab or the inputs" }]} />
    <div className="krow">
      <Panel title={`Velocity triangles, impeller ${g.index + 1}`} sub="Inlet tip and outlet, one velocity scale"><VelocityTriangles g={g} /></Panel>
      <Panel title="Meridional section" sub={`b2/D2 ${kfmt(g.b2_D2, 4)} · φ ${kfmt(g.flow_coefficient, 4)} · ψ ${kfmt(g.head_coefficient, 3)}`}><MeridionalSketch g={g} /></Panel>
    </div>
    <ResultTable title="Velocity triangles and aero checks" sub="Angles from tangential" rows={imps} cols={colsOf(vt[2])}
      sel={(i) => i.index === g.index} onRow={(_, i) => setSel(i)} mark={(i) => (i.de_haller < 0.55 ? "fail" : i.de_haller < 0.7 || i.triangles.inlet.tip.relative_mach > 0.81 ? "att" : "ok")}
      tools={<Seg value={grp} items={VT_GROUPS.map(([id, l]) => [id, l] as [string, string])} onChange={setGrp} label="Group" />}
      foot={<span>β1b = flow angle + design incidence; β2 blade = 90° − backsweep. De Haller w2/w1,tip below 0.55 (diffusion ratio above 1.8) flags excessive relative diffusion; 0.55–0.7 is normal for shroud-tip ratios.</span>} />
    <div className="krow">
      <ResultTable title={`Speeds, impeller ${g.index + 1}`} rows={[["Rated", sp.rated_rpm ?? mcs / 1.05], ["Maximum continuous (MCS)", mcs], ["Trip (1.10 × MCS)", 1.1 * mcs], ["Overspeed test (1.15 × MCS)", 1.15 * mcs]].map(([l, n]) => ({ l, n }))}
        cols={[{ key: "l", label: "Speed", get: (q) => q.l, text: true }, { key: "n", label: "Speed", sym: "N", get: (q) => q.n, unit: "rpm", nd: 0 },
          { key: "r", label: "Ratio to MCS", get: (q) => q.n / mcs, nd: 3 }, { key: "u", label: "Tip speed", sym: "u₂", get: (q) => tip(q.n), unit: "m/s", nd: 1 }]} />
      <ResultTable title={`Basic parameters, impeller ${g.index + 1}`} rows={([["D2", "mm", g.D2_mm, 1, "D2_mm"], ["Bore", "mm", g.bore_mm, 1, "bore_mm"], ["Mass", "kg", g.mass_kg, 2, "mass_kg"],
        ["CG from back face", "mm", g.cg_mm, 1, "cg_mm"], ["Ip", "kg·m²", g.ip_kgm2, 3, "ip_kgm2"], ["It", "kg·m²", g.it_kgm2, 3, "it_kgm2"]] as [string, string, number, number, string][])
        .map(([l, u, v, n, f]) => ({ l, u, v, n, src: g.vendor && g.vendor[f] != null ? "vendor" : "estimate" }))}
        cols={[{ key: "l", label: "Parameter", get: (q) => q.l, text: true }, { key: "v", label: "Value", get: (q) => (q.v == null ? "–" : kfmt(toShown(q.v, q.u, sys), digitsIn(q.n, q.u, sys))), text: true },
          { key: "u", label: "Unit", get: (q) => unitIn(q.u, sys), text: true, cls: () => "mut" }, { key: "s", label: "Source", get: (q) => q.src, text: true, cls: () => "mut" }]} />
    </div>
    <ResultTable title={`Material, impeller ${g.index + 1}`} rows={[m]} cols={[{ key: "n", label: "Material", get: (q) => q.name, text: true },
      { key: "e", label: "Young's modulus", sym: "E", get: (q) => q.E_gpa, unit: "GPa", nd: 0 }, { key: "nu", label: "Poisson", sym: "ν", get: (q) => q.poisson, nd: 2 },
      { key: "rho", label: "Density", sym: "ρ", get: (q) => q.density_kg_m3, unit: "kg/m³", nd: 0 }, { key: "y", label: "Yield", get: (q) => q.yield_mpa, unit: "MPa", nd: 0 },
      { key: "u", label: "UTS", get: (q) => q.uts_mpa, unit: "MPa", nd: 0 },
      { key: "t", label: "Operating temperature", get: (q) => `${show(q.T_in_c, "°C", sys, 0)[0]} – ${show(q.temperature_c ?? q.T_out_c, "°C", sys, 0)[0]}`, text: true, unit: unitIn("°C", sys) },
      { key: "s", label: "Source", get: (q) => q.source, text: true, cls: () => "mut wrap" }]} />
    <ResultTable title="Geometry and mass properties" sub="Every impeller" rows={imps} sel={(i) => i.index === g.index} onRow={(_, i) => setSel(i)}
      cols={[{ key: "i", label: "Impeller", get: (i) => String(i.index + 1), text: true }, { key: "d2", label: "D2", get: (i) => i.D2_mm, unit: "mm", nd: 0 },
        { key: "b2", label: "b2", get: (i) => i.b2_mm, unit: "mm", nd: 1 }, { key: "eye", label: "Eye", get: (i) => i.D1_eye_mm, unit: "mm", nd: 0 },
        { key: "hub", label: "Hub", get: (i) => i.hub_mm, unit: "mm", nd: 0 }, { key: "bore", label: "Bore", get: (i) => i.bore_mm, unit: "mm", nd: 0 },
        { key: "z", label: "Blades", get: (i) => String(i.blades), text: false }, { key: "m", label: "Mass", get: (i) => i.mass_kg, unit: "kg", nd: 1 },
        { key: "ip", label: "Ip", get: (i) => i.ip_kgm2, unit: "kg·m²", nd: 3 }, { key: "it", label: "It", get: (i) => i.it_kgm2, unit: "kg·m²", nd: 3 },
        { key: "th", label: "Thrust", get: (i) => i.thrust_n / 1e3, unit: "kN", nd: 2 }, { key: "um", label: "Umax mat.", get: (i) => i.max_tip_speed_for_material_m_s, unit: "m/s", nd: 0 }]}
      foot={<span>Umax mat. is the tip speed the material allows (centre stress of a solid spinning disk at the allowed stress).</span>} />
    <div className="krow">
      <ChartFrame title={`Disk stress at MCS, impeller ${g.index + 1}`} sub="Rotating-disk estimate" height={300}
        legend={[{ label: "Tangential σθ", color: "#0072B2" }, { label: "Radial σr", color: "#D55E00" }, { label: "von Mises", color: "#009E73" }]}
        data={[
          { x: d.r_m.map((x: number) => x * 1e3), y: d.sigma_t_pa.map((x: number) => x / 1e6), name: "Tangential", mode: "lines", line: { color: "#0072B2" } },
          { x: d.r_m.map((x: number) => x * 1e3), y: d.sigma_r_pa.map((x: number) => x / 1e6), name: "Radial", mode: "lines", line: { color: "#D55E00" } },
          { x: d.r_m.map((x: number) => x * 1e3), y: d.von_mises_pa.map((x: number) => x / 1e6), name: "von Mises", mode: "lines", line: { color: "#009E73" } },
        ]} layout={{ xaxis: { title: "Radius r [mm]" }, yaxis: { title: "Stress σ [MPa]" } }} />
      <ResultTable title="Stress summary" sub="Design-level estimate" rows={st} mark={impMark} sel={(s) => s.impeller === g.index + 1}
        cols={[{ key: "i", label: "Impeller", get: (s) => String(s.impeller), text: true }, { key: "a", label: "σvm MCS", get: (s) => s.max_vm_mcs_mpa, unit: "MPa", nd: 0 },
          { key: "b", label: "σvm 115 %", get: (s) => s.max_vm_overspeed_mpa, unit: "MPa", nd: 0 }, { key: "c", label: "σθ avg 115 %", get: (s) => s.avg_tangential_overspeed_mpa, unit: "MPa", nd: 0 },
          { key: "r", label: "avg / 0.9 Sy", get: (s) => s.overspeed_average_ratio, nd: 2 }, { key: "bu", label: "Burst", get: (s) => s.burst_speed_rpm, unit: "rpm", nd: 0 },
          { key: "bm", label: "Burst margin", get: (s) => s.burst_margin, nd: 2 }, { key: "tg", label: "Tip growth", get: (s) => s.tip_growth_um, unit: "µm", nd: 0 }]}
        foot={<span>σθ avg / 0.9 Sy must be 1 or less. The 3D cyclic-sector validation (MCS, overspeed, bore contact, acceptance) is in the Impeller FEA module.</span>} />
    </div>
    {imps.some((q) => q.validation?.length) && <ResultTable title="Validation: app estimate against vendor data" rows={imps.flatMap((q) => (q.validation ?? []).map((v: Json) => ({ ...v, imp: q.index + 1 })))}
      mark={(v) => markOf(v.status)} cols={[{ key: "i", label: "Impeller", get: (v) => String(v.imp), text: true }, { key: "q", label: "Quantity", get: (v) => VENDOR_LABEL[v.key] ?? v.key, text: true },
        { key: "e", label: "App estimate", get: (v) => v.estimate, nd: 3 }, { key: "v", label: "Vendor", get: (v) => v.vendor, nd: 3 }, { key: "d", label: "Difference", get: (v) => v.diff_pct, unit: "%", nd: 1 },
        { key: "l", label: "Limit ±", get: (v) => v.limit_pct, unit: "%", nd: 0 }, { key: "s", label: "Status", get: (v) => v.status, text: true }]} />}
  </>;

  const vendorTab = () => (
    <div className="kscroll">
      <section className="ktw">
        <div className="tb"><h3>Vendor impeller data (optional)</h3><small>Blank = the estimate (grey); run again to apply</small></div>
        <div className="ktsc"><table className="krt">
          <thead><tr><th className="l">Parameter</th><th className="l">Unit</th>{imps.map((q) => <th key={q.index}>Impeller {q.index + 1}</th>)}</tr></thead>
          <tbody>{VENDOR_FIELDS.map(([f, l, stp]) => { const [name, u] = unitOfLabel(l); return <tr key={f}><td className="l">{name}</td><td className="l mut">{unitIn(u, sys)}</td>{imps.map((q) => {
            const v = vend.find((x) => x.impeller === q.index + 1) ?? {};
            const est = estOf(q, f);
            return <td key={q.index}><input type="number" step={stp} aria-label={`${l}, impeller ${q.index + 1}`} value={v[f] == null ? "" : toShown(v[f], u, sys)}
              placeholder={est != null ? kfmt(toShown(est, u, sys), digitsIn(2, u, sys)).replace(/ /g, "") : ""}
              onChange={(e) => setV(q.index + 1, f, e.target.value === "" ? null : toSI(Number(e.target.value), u, sys))} /></td>; })}</tr>; })}</tbody></table></div>
        <div className="tf">Values entered here replace the correlation estimates in the rotor model and the FEA (the FE wheel is scaled to the vendor mass and Ip).</div>
      </section>
    </div>
  );

  return (
    <KitPage id="impellers">
      <Register traces={traces} />
      {header}
      <CheckBar items={checks} onShow={(i) => { const mm = /imp (\d+)/.exec(i.check); if (mm) { setSel(Number(mm[1]) - 1); setTab("results"); return true; } }} />
      {tab === "results" ? <SplitLayout page="impellers" left={inputs} right={results()} />
        : tab === "vendor" ? vendorTab()
          : tab === "checks" ? <div className="kscroll"><ResultTable title="Checks" sub="Impellers and disk stress" rows={checks} mark={(i) => markOf(i.status)}
            cols={[{ key: "c", label: "Check", get: (i) => i.check, text: true, cls: () => "wrap" }, { key: "l", label: "Limit", get: (i) => String(i.criterion).replace(/<=/g, "≤").replace(/>=/g, "≥"), text: true },
              { key: "v", label: "Value", get: (i) => i.value }, { key: "r", label: "Reference", get: (i) => i.reference, text: true, cls: () => "mut" }]} /></div>
            : <div className="kscroll content-06">{traces.map((t, i) => <Trace key={i} trace={t} />)}</div>}
    </KitPage>
  );
}
