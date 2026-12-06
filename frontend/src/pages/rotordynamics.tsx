import { useState, type ReactNode } from "react";
import { fmt, type Json } from "../api";
import { Plot, SERIES } from "../components/Plot";
import { Register } from "../components/Calc";
import { safeName, saveFrom } from "../files";
import { RotorModel } from "../components/RotorModel";
import { TrainModel } from "../components/TrainModel";
import { SchemaForm } from "../components/SchemaForm";
import { MODULES } from "../modules";
import { NeedRun, cas, sub, Kpis, Table, Trace, ModulePage, Checks, checksFor, Toc, type Ctx, type Kpi } from "./common";

const REPORT_NOTE = "Report layout: cover and summary, contents, references and assumptions, data, results per bearing case, conclusion, appendices, " +
  "legend and sign-off (document data on the test pages' Tags & glossary tab).";

function RDReports({ c, kinds }: { c: Ctx; kinds: [string, string][] }) {
  const [busy, setBusy] = useState("");
  return <>{kinds.map(([k, l]) => <button key={k} className="btn" disabled={!!busy} title={REPORT_NOTE}
    onClick={async () => { setBusy(k); try { await saveFrom(`/api/${k}/analysis-report.pdf`, { project: c.project, casing: c.casing ?? 0 }, `${safeName(c.project.name)}_${k}_analysis.pdf`); } finally { setBusy(""); } }}>
    {busy === k ? "Building report…" : l}</button>)}</>;
}

const checksOf = (id: string) => MODULES.find((m) => m.id === id)?.checks ?? [];
/** Pass / fail as a status word (never colour alone). */
const word = (p: boolean | null | undefined, yes = "Pass", no = "Fail") =>
  (p == null ? "–" : <span className={`status ${p ? "pass" : "fail"}`}>{p ? yes : no}</span>);
const failRow = (k: string) => (r: Json) => (r[k] === false ? "fail" : "");
const vline = (v: number, color = SERIES[2]) => ({ type: "line", x0: v, x1: v, yref: "paper", y0: 0, y1: 1, line: { color, dash: "dot", width: 1 } });

/** A segmented sub-selector (one row, inside a tab). */
function Seg({ items, value, set }: { items: [string, string][]; value: string; set: (v: string) => void }) {
  return <div className="seg" role="tablist" style={{ display: "inline-flex" }}>{items.map(([id, l]) =>
    <button key={id} role="tab" aria-selected={value === id} className={value === id ? "on" : ""} onClick={() => set(id)}>{l}</button>)}</div>;
}
/** A labelled drop-down picker. */
function Pick({ label, items, value, set }: { label: string; items: string[]; value: number; set: (i: number) => void }) {
  if (items.length < 2) return items.length ? <span className="muted">{label}: <b>{items[0]}</b></span> : null;
  return <label className="muted">{label}{" "}<select className="inp" value={value} onChange={(e) => set(Number(e.target.value))}>
    {items.map((l, i) => <option key={i} value={i}>{l}</option>)}</select></label>;
}
const Bar = ({ children }: { children: ReactNode }) => <div className="row" style={{ flexWrap: "wrap", gap: 12, alignItems: "center", margin: "0 0 12px" }}>{children}</div>;

/** Plot with its legend below the chart (backend layout option), so it never covers the data. */
const PlotLegendBelow = ({ data, layout, height }: { data: Json[]; layout: Json; height?: number }) =>
  <Plot height={height} data={data} layout={{ ...layout, legend_pos: "below" }} />;
/** Labels for vertical limit lines at the top of a plot with a known y range. */
const vlabels = (lines: [number, string][], y: number, color = SERIES[2]) => lines.map(([x, text]) => ({ x, y, text: ` ${text}`, color, scale: 0.8 }));

// ------------------------------------------------------------------ lateral

const VIEWS: [string, string, string][] = [
  ["campbell", "Campbell diagram", "Damped natural frequencies against rotor speed; where the forward modes cross 1X are the expected critical speeds."],
  ["map", "Critical speed map", "Where the undamped critical speeds sit against the real bearing stiffness: the intersections are the expected critical speeds."],
  ["response", "Unbalance response", "Synchronous response at the bearing probes to the API 617-2022 unbalance (Ua = 2 Ur at mode maxima, coupling unbalance at the overhang): peaks are the damped critical speeds."],
  ["afsm", "Amplification & separation", "Each response peak's amplification factor and its separation margin from the operating range against the API 617 requirement."],
  ["clearance", "Clearance check", "Response scaled by Scc stays below 75 % of the running clearance at every bearing and seal, so the rotor will not rub."],
  ["shapes", "Deflected shapes", "Rotor deflection along the shaft at each critical speed and at maximum continuous speed."],
];

export function LateralPage(c: Ctx) {
  const k = cas(c);
  const [view, setView] = useState("campbell");
  const [stab, setStab] = useState("level1");
  const [bc, setBc] = useState(0);
  const [ucase, setUcase] = useState(0);
  const [cc, setCc] = useState(0);
  const [brg, setBrg] = useState(0);
  if (!k) return <><h2>Lateral &amp; stability</h2><NeedRun results={c.results} /></>;
  const lat = k.lateral;
  if (!lat.campbell) return <><h2>Lateral &amp; stability</h2><p className="muted">Lateral analysis is not available for this run level: run the full analysis.</p></>;
  const sp = lat.speeds;
  const camp = lat.campbell;
  const cases: Json[] = lat.bearing_cases ?? [];
  const bcase = cases[Math.min(bc, cases.length - 1)];
  const ucs = bcase?.unbalance ?? [];
  const uc = ucs[Math.min(ucase, ucs.length - 1)];
  const st = lat.stability;
  const s2 = lat.stability_api617;
  const z = lat.z_m as number[];
  const vlines = [sp.min_rpm, sp.mcs_rpm, sp.trip_rpm].map((v: number) => vline(v));
  const brgLines = k.rotor.bearing_z_m.map((zb: number) => vline(zb, SERIES[5]));
  const pts = (kind: string, damped: boolean) => {
    const x: number[] = [];
    const y: number[] = [];
    camp.speeds_rpm.forEach((s: number, i: number) => camp.modes[i].forEach((m: Json) => {
      if ((m.whirl === kind || (kind === "backward" && m.whirl === "mixed")) && (m.logdec > 1) === damped) { x.push(s); y.push(m.freq_hz * 60); }
    }));
    return { x, y };
  };
  const checks = checksFor(c.results, checksOf("lateral"));
  const dmin = s2?.level2?.length ? Math.min(...s2.level2.map((r: Json) => r.delta_f)) : null;
  const kpis: Kpi[] = [
    ["Operating speed range (rpm)", `${fmt(sp.min_rpm, 0)}–${fmt(sp.mcs_rpm, 0)}`, "minimum – maximum continuous"],
    ["Trip speed (rpm)", fmt(sp.trip_rpm, 0)],
    ["First critical speed on rigid supports (rpm)", fmt(st.first_critical_rigid_rpm, 0), "FCSR"],
    ["Critical speed ratio", fmt(st.critical_speed_ratio, 2), "CSR = MCS / FCSR"],
    s2 ? ["Total cross-coupling (kN/mm)", fmt(s2.qa_total_kn_mm, 2), "QA = Σ qA"] : ["Total cross-coupling (MN/m)", fmt(st.qa_n_m / 1e6, 2), "QA"],
    ["Lowest final log decrement", dmin == null ? "–" : fmt(dmin, 3), s2 ? `Level II, limit > ${s2.logdec_min_api}` : "Level II not run",
      dmin == null ? "" : dmin > s2.logdec_min_api ? "pass" : "fail"],
    ["Vibration limit", `${fmt(lat.amplitude_limit_um, 1)} µm pk-pk`, "Avl, running test"],
    ["Overall result", lat.conclusion ? (lat.conclusion.pass ? "Pass" : "Review") : "–", "API 617-2022 lateral checks",
      lat.conclusion ? (lat.conclusion.pass ? "pass" : "attention") : ""],
  ];
  const casePick = <Pick label="Bearing case" items={cases.map((x) => x.label)} value={bc} set={setBc} />;
  const ucPick = <Pick label="Unbalance case" items={ucs.map((u: Json) => `Case ${u.case}: ${u.label}`)} value={ucase} set={setUcase} />;
  const info = VIEWS.find((t) => t[0] === view)!;
  const needCase = view !== "campbell";
  const campMax = Math.max(...camp.speeds_rpm) * 2;

  const results = () => <>
    <Kpis items={kpis} />
    <Bar><Seg items={VIEWS.map(([id, l]) => [id, l])} value={view} set={setView} />
      {["map", "response", "clearance", "shapes"].includes(view) && casePick}
      {["response", "clearance", "shapes"].includes(view) && ucPick}</Bar>
    <p className="muted">{info[2]}</p>
    {needCase && !bcase && <p className="muted">The API 617-2022 bearing cases are not available for this run.</p>}

    {view === "campbell" && <div className="card"><h3>Campbell diagram</h3>
      <PlotLegendBelow height={420} data={[
        { ...pts("forward", false), name: "Forward whirl", mode: "markers", marker: { color: SERIES[0], size: 6 } },
        { ...pts("backward", false), name: "Backward whirl", mode: "markers", marker: { color: SERIES[5], size: 6, symbol: "square" } },
        { ...pts("forward", true), name: "Forward, well damped (δ > 1)", mode: "markers", marker: { color: SERIES[0], size: 5, opacity: 0.25 } },
        { x: camp.speeds_rpm, y: camp.speeds_rpm, name: "1X running speed", mode: "lines", line: { color: SERIES[3] } },
      ]} layout={{ xaxis: { title: "Rotor speed (rpm)" }, yaxis: { title: "Damped natural frequency (cpm)", range: [0, campMax] }, shapes: vlines,
        annotations: vlabels([[sp.min_rpm, "min"], [sp.mcs_rpm, "MCS"], [sp.trip_rpm, "trip"]], campMax * 0.96) }} />
    </div>}

    {view === "map" && bcase && <>
      <div className="grid">
        <div className="card"><h3>Undamped critical speed map — {bcase.label}</h3>
          <Plot height={400} data={[...[0, 1, 2, 3].map((j) => ({ x: lat.undamped_critical_map.k_n_m,
            y: lat.undamped_critical_map.critical_speeds_rpm.map((r: number[]) => r[j]), name: `Mode ${j + 1}`, mode: "lines", line: { color: SERIES[j] } })),
            ...(["kxx", "kyy"] as const).map((kk, i) => ({ x: bcase.stiffness_curve[kk], y: bcase.stiffness_curve.speeds_rpm, name: kk === "kxx" ? "Kxx" : "Kyy",
              mode: "lines+markers", line: { color: SERIES[6], dash: i ? "dash" : "solid" } }))]}
            layout={{ xaxis: { title: "Bearing stiffness (N/m)", type: "log" }, yaxis: { title: "Speed (rpm)", type: "log" },
              shapes: [sp.mcs_rpm, sp.min_rpm].map((v: number) => ({ type: "line", xref: "paper", x0: 0, x1: 1, y0: v, y1: v, line: { color: SERIES[2], dash: "dot" } })) }} />
          <Table rows={bcase.undamped_criticals} cols={[["Mode", (r) => r.mode, 0], ["Speed at Kxx (rpm)", (r) => r.kxx_rpm ?? "–", 0], ["Speed at Kyy (rpm)", (r) => r.kyy_rpm ?? "–", 0]]} />
        </div>
        <div className="card"><h3>First four undamped mode shapes (K = {fmt(bcase.k_at_mcs_n_m / 1e6, 0)} MN/m at MCS)</h3>
          <Plot height={400} data={bcase.undamped_modes.map((m: Json, j: number) => ({ x: z, y: m.shape, name: `Mode ${j + 1}: ${fmt(m.freq_rpm, 0)} rpm`, mode: "lines", line: { color: SERIES[j] } }))}
            layout={{ xaxis: { title: "Axial position z (m)" }, yaxis: { title: "Normalised deflection" }, shapes: brgLines }} />
        </div>
      </div>
      <div className="card" style={{ marginTop: 14 }}><h3>Undamped mode shapes on the rotor model — {bcase.label}</h3>
        <div className="grid darkable">{bcase.undamped_modes.map((m: Json, j: number) => <RotorModel key={j} rotor={k.rotor} z={z} h={190} labels={false}
          modes={[{ shape: m.shape, label: `Mode ${j + 1}: ${fmt(m.freq_rpm, 0)} rpm`, color: SERIES[j] }]} />)}</div>
        <p className="muted small">Animated; open circles are nodal points. The dashed line is the opposite half-cycle.</p></div>
    </>}

    {view === "response" && uc && <>
      <div className="grid">
        <div className="card"><h3>Amplitude — {bcase.label}, case {uc.case}</h3>
          <Plot height={360} data={Object.entries(uc.bode).map(([l, d]: [string, Json], i) => ({ x: uc.speeds_rpm, y: d.amp_pp_um, name: l, mode: "lines", line: { color: SERIES[i] } }))}
            layout={{ xaxis: { title: "Speed (rpm)" }, yaxis: { title: "Amplitude (µm pk-pk)" }, shapes: vlines }} />
        </div>
        <div className="card"><h3>Phase</h3>
          <Plot height={360} data={Object.entries(uc.bode).map(([l, d]: [string, Json], i) => ({ x: uc.speeds_rpm, y: d.phase_deg, name: l, mode: "lines", line: { color: SERIES[i] } }))}
            layout={{ xaxis: { title: "Speed (rpm)" }, yaxis: { title: "Phase (°)", range: [-180, 180] }, shapes: vlines,
              annotations: vlabels([[sp.min_rpm, "min"], [sp.mcs_rpm, "MCS"], [sp.trip_rpm, "trip"]], 170) }} />
        </div>
      </div>
      <div className="card" style={{ marginTop: 14 }}><h3>Unbalance applied in case {uc.case}: {uc.label} (API 617-2022 6.8.2.7)</h3>
        <Table rows={uc.unbalances} cols={[["Node", (r) => r.node, 0], ["Axial position z mm", (r) => r.z * 1e3, 0], ["Station mass W kg", (r) => r.W_kg, 1],
          ["Unbalance g·mm", (r) => r.g_mm, 1], ["Phase °", (r) => r.phase_deg, 0], ["Basis", (r) => r.basis]]} />
        <p className="muted small">Ur = 6350 W / Nmc g·mm (3937 above 25 000 rpm), Ua = 2 Ur; coupling unbalance = 2 × max(63 500 W / Nmc, 12.7 W, 72) with W the coupling-half mass.</p>
      </div>
    </>}

    {view === "afsm" && bcase && <div className="grid">{cases.map((x) => <div className="card" key={x.key}>
      <h3>Critical speed evaluation — {x.label}</h3>
      <Table rows={x.unbalance.flatMap((u: Json) => u.criticals.map((p: Json) => ({ ...p, case: u.case })))} rowClass={failRow("pass")}
        cols={[["Case", (p) => p.case, 0], ["Location", (p) => p.location],
          ["Critical speed (rpm)", (p) => p.speed_rpm, 0], ["Amplification factor", (p) => p.af ?? "N/A", 2], ["Separation margin (%)", (p) => p.sm_actual_pct, 2],
          ["Required separation margin (%)", (p) => p.sm_required_pct ?? "not required", 2], ["Result", (p) => word(p.pass)]]} />
    </div>)}</div>}

    {view === "clearance" && uc && <>
      <div className="grid">
        <div className="card"><h3>Largest response {fmt(uc.amax_um, 2)} µm · limit Avl {fmt(uc.avl_um, 1)} µm · scale factor Scc {fmt(uc.scc, 2)}</h3>
          <Table rows={uc.clearance} rowClass={(s) => (s.qualified ? "" : "fail")} cols={[["Station", (s) => s.label], ["Node", (s) => s.node, 0],
            ["Largest response at the station (µm)", (s) => s.ap_um, 2], ["Scaled response (µm)", (s) => s.corrected_um, 2],
            ["Clearance limit (µm)", (s) => s.limit_um, 1], ["Result", (s) => word(s.qualified, "Qualified", "Not qualified")]]} />
          <p className="muted small">Clearance limit = 75 % of the minimum diametral running clearance.</p>
        </div>
        <div className="card"><h3>Scaled amplitude vs 75 % of clearance</h3>
          <Plot height={360} data={[{ x: uc.clearance.map((s: Json) => s.z_m), y: uc.clearance.map((s: Json) => s.corrected_um), name: "Scc × Ap", mode: "markers", marker: { color: SERIES[0], size: 8 } },
            { x: uc.clearance.map((s: Json) => s.z_m), y: uc.clearance.map((s: Json) => s.limit_um), name: "75 % of minimum clearance", mode: "markers", marker: { color: SERIES[1], size: 8, symbol: "square" } }]}
            layout={{ xaxis: { title: "Axial position z (m)" }, yaxis: { title: "Amplitude (µm pk-pk)" } }} />
        </div>
      </div>
      <p className="muted">Scc = min(6, Avl / Amax), Amax = largest probe response over Nma–Nmc, Avl = 25.4 √(12000 / Nmc) µm capped at 25.4 µm.</p>
    </>}

    {view === "shapes" && uc && <div className="card"><h3>Deflected shapes — case {uc.case}</h3>
      <Plot height={380} data={uc.deflected_shapes.map((d: Json, i: number) => ({ x: z, y: d.shape_um, name: `${d.label === "Nmc" ? "MCS" : "Critical"} ${fmt(d.speed_rpm, 0)} rpm`, mode: "lines", line: { color: SERIES[i % 8] } }))}
        layout={{ xaxis: { title: "Axial position z (m)" }, yaxis: { title: "Response major semi-axis (µm)" }, shapes: brgLines }} />
      <div className="darkable"><RotorModel rotor={k.rotor} z={z} h={230} modes={uc.deflected_shapes.map((d: Json, i: number) => ({ shape: d.shape_um, label: `${d.label === "Nmc" ? "MCS" : "Critical"} ${fmt(d.speed_rpm, 0)} rpm`, color: SERIES[i % 8] }))} /></div>
    </div>}
  </>;

  const fwd = (lat.modes_at_mcs ?? []).find((q: Json) => q.shape && q.whirl !== "backward");
  const stability = () => !s2 ? <p className="muted">The API 617-2022 stability analysis is not available for this run.</p> : <>
    <Bar><Seg items={[["level1", "Level I screening"], ["level2", "Level II final log decrement"]]} value={stab} set={setStab} /></Bar>
    {stab === "level1" && <>
      <p className="muted">Margin between the cross-coupling that would destabilise the rotor (Q0) and the aerodynamic cross-coupling expected (QA).</p>
      <Kpis items={[["Total cross-coupling (kN/mm)", fmt(s2.qa_total_kn_mm, 2), "QA = Σ qA"], ["Average gas density", `${fmt(s2.avg_gas_density_kg_m3, 2)} kg/m³`],
        ["First critical speed on rigid supports (rpm)", fmt(s2.fcsr_rpm, 0), "FCSR"], ["Critical speed ratio", fmt(s2.csr, 2), "CSR = MCS / FCSR"]]} />
      <div className="card"><h3>Anticipated cross-coupling per impeller (API 617-2022 6.8.4.7)</h3>
        <Table rows={s2.qa_table} cols={[["Impeller", (r) => r.impeller, 0], ["Power kW", (r) => r.power_kw, 1], ["Impeller diameter Dc mm", (r) => r.dc_mm, 0],
          ["Flow-path width Hc mm", (r) => r.hc_mm, 1], ["Suction density ρs kg/m³", (r) => r.rho_s, 2], ["Discharge density ρd kg/m³", (r) => r.rho_d, 2],
          ["Impeller cross-coupling (kN/mm)", (r) => r.qa_kn_mm, 3]]} />
        <p className="muted small">qA = HP·Bc·C / (Dc·Hc·Nr) · (ρd / ρs), Bc = 3, C = 9.55, Nr = {fmt(sp.rated_rpm, 0)} rpm; applied at mid-span.</p>
        <Table rows={s2.level1} cols={[["Bearing case", (r) => r.label], ["Cross-coupling for zero damping (kN/mm)", (r) => r.q0_kn_mm, 2],
          ["Total cross-coupling (kN/mm)", (r) => r.qa_kn_mm, 2], ["Stability ratio", (r) => r.q0_over_qa ?? "–", 2],
          ["Log decrement with QA", (r) => r.delta_a, 3], ["Screening region", (r) => r.region],
          ["Level II", (r) => (r.level2_required ? `required (${r.reasons.join(", ")})` : "not required")]]} />
        <p className="muted small">Stability ratio = Q0 / QA. Level I failing only means a Level II analysis is required; Level II governs the stability verdict.</p>
      </div>
      <div className="grid" style={{ marginTop: 14 }}>
        <div className="card"><h3>Stability sensitivity: log decrement vs applied cross-coupling</h3>
          <Plot height={360} data={[...s2.level1.map((r: Json, i: number) => ({ x: r.sweep_kn_mm.map((p: number[]) => p[0]), y: r.sweep_kn_mm.map((p: number[]) => p[1]), name: r.label, mode: "lines+markers", line: { color: SERIES[i] } })),
            { x: s2.level1.map(() => s2.qa_total_kn_mm), y: s2.level1.map((r: Json) => r.delta_a), name: "δA at QA", mode: "markers", marker: { size: 10, color: SERIES[3] } }]}
            layout={{ xaxis: { title: "Applied cross-coupling Q (kN/mm)" }, yaxis: { title: "Log decrement, first forward mode" },
              shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 0, y1: 0, line: { color: SERIES[7] } }, vline(s2.qa_total_kn_mm, SERIES[3])] }} />
        </div>
        <div className="card"><h3>Level I screening: critical speed ratio vs average gas density</h3>
          <Plot height={360} data={[{ x: s2.screening_boundary.map((p: number[]) => p[0]), y: s2.screening_boundary.map((p: number[]) => p[1]), name: "Region A / B boundary", mode: "lines", line: { color: SERIES[6] } },
            { x: [s2.avg_gas_density_kg_m3], y: [s2.csr], name: "This rotor", mode: "markers", marker: { size: 12, color: SERIES[1] } }]}
            layout={{ xaxis: { title: "Average gas density (kg/m³)", range: [0, Math.max(80, s2.avg_gas_density_kg_m3 * 1.3)] }, yaxis: { title: "Critical speed ratio", range: [1, 4] },
              annotations: [{ x: 5, y: 3.8, text: "Region B" }, { x: 5, y: 1.3, text: "Region A" }] }} />
          <p className="muted small">Boundary digitised from the API 617 Level I chart — verify against the licensed edition.</p>
        </div>
      </div>
    </>}
    {stab === "level2" && <>
      <p className="muted">Final log decrement of the first forward mode with bearings, eye seals and balance-piston seal: a positive damping margin proves stability.</p>
      {fwd && <div className="card" style={{ marginBottom: 14 }}><h3>First forward damped mode at MCS — {fmt(fwd.freq_cpm, 0)} cpm, log decrement {fmt(fwd.logdec, 3)}</h3>
        <div className="darkable"><RotorModel rotor={k.rotor} z={z} h={220} modes={[{ shape: fwd.shape, label: "Forward whirl", color: "#30a46c" }]} /></div></div>}
      <div className="card"><h3>Final log decrement (API 617-2022 6.8.4.14)</h3>
        <Table rows={s2.level2} rowClass={failRow("pass_api")} cols={[["Bearing case", (r) => r.label],
          ["Log decrement, rotor and bearings", (r) => r.delta_b, 3], ["Frequency, bearings only cpm", (r) => r.freq_b_cpm, 0],
          ["Log decrement with seals, min seal clearance", (r) => r.delta_f_min_seal ?? "–", 3], ["Frequency, min seal clearance cpm", (r) => r.freq_f_min_seal_cpm ?? "–", 0],
          ["Log decrement with seals, max seal clearance", (r) => r.delta_f_max_seal ?? "–", 3], ["Frequency, max seal clearance cpm", (r) => r.freq_f_max_seal_cpm ?? "–", 0],
          ["With seals and QA, min seal clearance", (r) => r.delta_f_qa_min_seal ?? "–", 3],
          [`API 617: δf > ${s2.logdec_min_api}`, (r) => word(r.pass_api)],
          ...(s2.logdec_min_dep != null ? [[`Owner spec: δf > ${s2.logdec_min_dep}`, (r: Json) => word(r.pass_dep)] as [string, (r: Json) => unknown]] : [])]} />
      </div>
      <div className="grid" style={{ marginTop: 14 }}>
        {(["min", "max"] as const).filter((x) => s2.seal_coefficients[x]).map((x) => <div className="card" key={x}>
          <h3>Seal dynamic coefficients — {x} seal clearance, at MCS</h3>
          <Table rows={s2.seal_coefficients[x]} cols={[["Seal", (r) => r.label], ["Radial clearance mm", (r) => r.radial_clearance_mm, 3], ["Pre-swirl ratio", (r) => r.pre_swirl_ratio, 2],
            ["Direct stiffness K MN/m", (r) => r.K / 1e6, 3], ["Cross-coupled stiffness k MN/m", (r) => r.k / 1e6, 3],
            ["Direct damping C kN·s/m", (r) => r.C / 1e3, 3], ["Cross-coupled damping c kN·s/m", (r) => r.c / 1e3, 3]]} />
        </div>)}
        {s2.level2[0]?.vs_speed_min_seal && <div className="card"><h3>First forward mode vs speed (with seals)</h3>
          <Plot height={340} data={[...s2.level2.map((r: Json, i: number) => ({ x: r.vs_speed_min_seal.map((p: Json) => p.speed_rpm), y: r.vs_speed_min_seal.map((p: Json) => p.logdec), name: `δ, ${r.label}`, mode: "lines+markers", line: { color: SERIES[i] } })),
            ...s2.level2.map((r: Json, i: number) => ({ x: r.vs_speed_min_seal.map((p: Json) => p.speed_rpm), y: r.vs_speed_min_seal.map((p: Json) => p.freq_cpm), name: `frequency, ${r.label}`, mode: "lines", yaxis: "y2", line: { color: SERIES[i], dash: "dash" } }))]}
            layout={{ xaxis: { title: "Speed (rpm)" }, yaxis: { title: "Log decrement" }, yaxis2: { title: "Damped frequency (cpm)" }, shapes: [vline(sp.mcs_rpm)] }} />
        </div>}
      </div>
      <p className="muted small">Seal coefficients are a one-control-volume bulk-flow estimate (swirl brakes set pre-swirl to 0); replace with vendor seal data for design.</p>
    </>}
  </>;

  const coefCase = cases[Math.min(cc, cases.length - 1)];
  const brgs = Object.entries(coefCase?.bearing_coefficients ?? {}) as [string, Json][];
  const [brgName, coef] = brgs[Math.min(brg, brgs.length - 1)] ?? ["", null];
  const inputs = () => <>
    <p className="muted">Rotor geometry is edited on Rotor, shaft &amp; thrust and the bearings on Bearings &amp; seals; this tab shows the model the lateral analysis uses.</p>
    <div className="card" style={{ marginBottom: 14 }}><h3>Rotor model — sections to scale (radius exaggerated), impellers, added masses, bearings, close clearances, stations</h3>
      <div className="darkable"><RotorModel rotor={k.rotor} z={z} cg={lat.mass_properties.cg_m} h={280} /></div>
      <p className="muted">Rotor mass {fmt(lat.mass_properties.mass_kg, 1)} kg · length {fmt(lat.mass_properties.length_m * 1e3, 0)} mm ·
        bearing span {fmt(k.rotor.bearing_span_m * 1e3, 0)} mm · bearing loads {Object.entries(lat.bearing_static_loads_n).map(([l, v]) => `${l} ${fmt(v, 0)} N`).join(", ")}</p></div>
    <div className="grid">
      <div className="card"><h3>Shaft sections</h3>
        <Table rows={k.rotor.sections} cols={[["Section", (s) => s.label], ["Start z mm", (s) => s.z0_m * 1e3, 1], ["End z mm", (s) => s.z1_m * 1e3, 1],
          ["OD mm", (s) => s.od_m * 1e3, 1], ["ID mm", (s) => s.id_m * 1e3, 1]]} /></div>
      <div className="card"><h3>Added masses</h3>
        <Table rows={k.rotor.masses} cols={[["Added mass", (m) => m.label], ["Position z mm", (m) => m.z_m * 1e3, 1], ["Mass kg", (m) => m.mass_kg, 2],
          ["Polar inertia Ip kg·m²", (m) => m.ip_kgm2, 3], ["Transverse inertia It kg·m²", (m) => m.it_kgm2, 3]]} /></div>
    </div>
    {coef && <div className="card" style={{ marginTop: 14 }}><h3>Bearing coefficients</h3>
      <Bar><Pick label="Bearing case" items={cases.map((x) => `${x.label} (oil inlet ${fmt(x.oil_inlet_c, 1)} °C)`)} value={cc} set={setCc} />
        <Pick label="Bearing" items={brgs.map(([b]) => b)} value={brg} set={setBrg} /></Bar>
      <p className="muted">{brgName}: radial clearance {fmt(coef.geometry.radial_clearance_um, 1)} µm{coef.geometry.preload != null ? `, preload ${fmt(coef.geometry.preload, 3)}` : ""}</p>
      <Table rows={coef.rows} cols={[["Speed rpm", (r) => r.speed_rpm, 0], ["Kxx MN/m", (r) => r.kxx / 1e6, 1], ["Kxy MN/m", (r) => r.kxy / 1e6, 2], ["Kyx MN/m", (r) => r.kyx / 1e6, 2],
        ["Kyy MN/m", (r) => r.kyy / 1e6, 1], ["Cxx kN·s/m", (r) => r.cxx / 1e3, 1], ["Cxy kN·s/m", (r) => r.cxy / 1e3, 2], ["Cyx kN·s/m", (r) => r.cyx / 1e3, 2], ["Cyy kN·s/m", (r) => r.cyy / 1e3, 1]]} />
    </div>}
  </>;

  return <ModulePage title="Lateral & stability" checks={checks}
    lead={<>Finite-element rotor (Timoshenko beams, gyroscopics, speed-dependent bearings) evaluated in the order of an API 617-2022 lateral and stability
      report, for the minimum / average / maximum bearing clearance and oil inlet temperature cases.<Register traces={[lat.trace]} /></>}
    extra={<RDReports c={c} kinds={[["lateral", "Lateral report (PDF)"], ["stability", "Stability report (PDF)"]]} />}
    tabs={[
      { id: "results", label: "Results", body: results },
      { id: "stability", label: "Stability", body: stability },
      { id: "inputs", label: "Model & bearings", body: inputs },
      { id: "checks", label: "Checks", badge: checks.length || "", body: () => <>
        {lat.conclusion && <div className="card" style={{ marginBottom: 14 }}>
          <h3>API 617-2022 lateral conclusion: {lat.conclusion.pass ? "all checks met" : "items need review"}</h3>
          <Table rows={lat.conclusion.items} rowClass={failRow("pass")} cols={[["Check", (i) => i.item], ["Result", (i) => word(i.pass)]]} />
          <p className="muted small">Level I failing only means a Level II analysis is required; Level II governs the stability verdict.</p></div>}
        <Checks items={checks} /></> },
      { id: "how", label: "How it is calculated", body: () => <><p className="muted">{REPORT_NOTE}</p><Trace trace={lat.trace} /></> },
    ]} />;
}

// ------------------------------------------------------------------ torsional

const Proves = ({ children }: { children: ReactNode }) => <p className="muted small">{children}</p>;

/** Train torsional analysis: motor → coupling → bull gear / pinion → coupling → compressor (or direct drive). */
export function TorsionalPage(c: Ctx) {
  const r = c.results;
  const [m, setM] = useState(0);
  const [ssi, setSsi] = useState(0);
  if (!r) return <><h2>Torsional train</h2><NeedRun results={r} /></>;
  const t = r.torsional;
  if (!t.model) return <><h2>Torsional train</h2><p className="muted">Re-run the analysis to see the torsional report.</p></>;
  const tr = c.project.train ?? {};
  const md = t.model, modes = t.tnf, cb = t.campbell;
  const comps = md.components.filter((x: Json) => x.kind !== "mesh");
  const stationRotor = md.stations.map((s: Json) => s.rotor);
  const rotorNames = [...new Set<string>(stationRotor)];
  const maxCpm = Math.max(...cb.excitations.map((e: Json) => Math.max(...e.cpm))) * 1.1;
  const tline = (x: number, col: string, dash = "solid") => ({ type: "line", x0: x, x1: x, yref: "paper", y0: 0, y1: 1, line: { color: col, dash, width: 1 } });
  const rangeShapes = [...cb.operating_pct.map((x: number) => tline(x, SERIES[2])), ...cb.margin_pct.map((x: number) => tline(x, SERIES[2], "dash"))];
  const rangeLabels = (y: number) => vlabels([[cb.operating_pct[0], "min"], [cb.operating_pct[cb.operating_pct.length - 1], "max"]], y);
  const tnfLines = (x1: number) => modes.map((q: Json, i: number) => ({ x: [0, x1], y: [q.freq_cpm, q.freq_cpm], mode: "lines", name: "Natural frequencies",
    showlegend: i === 0, line: { color: "#555", width: 1 } }));
  const ss = t.steady_state[Math.min(ssi, Math.max(t.steady_state.length - 1, 0))];
  const exNames: string[] = t.separation_table[0]?.cells.map((x: Json) => x.excitation) ?? [];
  const setTrain = (k: string, v: Json) => sub(c, "train", { ...tr, [k]: v });
  const scEdit = (key: string) => (tr[key] ?? []).map((row: Json, i: number) => (
    <tr key={i}>{["mk_pu", "alpha_1_s", "omega_x_line", "phase_rad"].map((f) => (
      <td key={f}><input type="number" step="any" value={row[f] ?? 0} style={{ width: 80 }}
        onChange={(e) => setTrain(key, tr[key].map((x: Json, j: number) => (j === i ? { ...x, [f]: Number(e.target.value) } : x)))} /></td>))}</tr>));
  const co = t.conclusion;
  const checks = checksFor(r, checksOf("torsional"));

  // key numbers (presentation only: counts and minima of values already computed)
  const cells = t.separation_table.flatMap((row: Json) => row.cells.map((q: Json) => ({ ...q, mode: row.mode })));
  const inter = cells.filter((q: Json) => q.interferes), danger = inter.filter((q: Json) => q.dangerous);
  const closest = cells.reduce((a: Json, q: Json) => (a == null || Math.abs(q.margin_pct) < Math.abs(a.margin_pct) ? q : a), null);
  const sfs = t.steady_state.flatMap((x: Json) => x.couplings);
  const sfMin = sfs.reduce((a: Json, q: Json) => (a == null || q.sf < a.sf ? q : a), null);
  const scList = Object.values(t.short_circuit) as Json[];
  const scPass = scList.length ? scList.every((v) => [...v.rotors, ...v.couplings].every((x: Json) => x.pass !== false)) : null;
  const kpis: Kpi[] = [
    ["Torsional natural frequency (cpm)", modes[0] ? fmt(modes[0].freq_cpm, 0) : "–", modes[0] ? `mode ${modes[0].mode} · ${fmt(modes[0].freq_hz, 2)} Hz` : ""],
    ["Interferences in the operating range", String(inter.length), `${danger.length} dangerous`, danger.length ? "fail" : inter.length ? "attention" : "pass"],
    ["Closest separation margin (%)", closest ? fmt(closest.margin_pct, 1) : "–", closest ? `mode ${closest.mode} to ${closest.excitation}` : ""],
    ["Lowest coupling safety factor", sfMin ? fmt(sfMin.sf, 2) : "not required", sfMin ? `${sfMin.coupling}, minimum ${fmt(sfMin.sf_min, 2)}` : "no interference point",
      sfMin ? (sfMin.pass ? "pass" : "fail") : ""],
    ["Short-circuit transients", scPass == null ? "–" : scPass ? "Pass" : "Fail", "shaft stress and coupling torque", scPass == null ? "" : scPass ? "pass" : "fail"],
    ["Overall result", co.acceptable ? "Acceptable" : "Not acceptable", "API 617 torsional requirements", co.acceptable ? "pass" : "fail"],
  ];

  const results = () => <>
    <Kpis items={kpis} />
    <div className="card"><h3>Conclusion: {word(co.acceptable, "acceptable", "not acceptable")}</h3>
      <Proves>Summarises whether the train meets the API 617 torsional requirements with the data used.</Proves>
      <ul>{co.text.map((x: string) => <li key={x}>{x}</li>)}</ul></div>
    <div className="card" style={{ marginTop: 14 }}><h3>Undamped torsional natural frequencies</h3>
      <Proves>The train's natural frequencies and which components store the vibration energy in each mode.</Proves>
      <Table rows={modes} cols={[["Mode", (x) => x.mode, 0], ["Natural frequency cpm", (x) => x.freq_cpm, 0], ["Natural frequency Hz", (x) => x.freq_hz, 2], ["Main vibrating components", (x) => x.main.join(", ")],
        ...Object.keys(md.lines).map((k) => [`SE share ${md.lines[k].label}`, (x: Json) => `${fmt((x.line_strain_energy[k] ?? 0) * 100, 0)} %`] as [string, (r: Json) => unknown])]} />
      <p className="muted small">SE share = share of the mode's strain energy held by that shaft line.</p>
    </div>
  </>;

  const campbell = () => <>
    <Toc items={[["tq-campbell", "Campbell diagram"], ["tq-campbell-abs", "Campbell in rpm and Hz"], ["tq-shapes", "Mode shapes"], ["tq-sep", "Separation margins"], ["tq-ss", "Resonant response and coupling check"]]} />
    <div className="card" id="tq-campbell"><h3>Campbell diagram</h3>
      <Proves>Where the natural frequencies (horizontal) cross shaft-speed and line-frequency excitations inside the operating range ±10 % (vertical lines: solid = operating range, dashed = margin).</Proves>
      <PlotLegendBelow height={420} data={[...tnfLines(120),
        ...cb.excitations.map((e: Json, i: number) => ({ x: cb.speed_pct, y: e.cpm, name: e.name, mode: "lines", line: { color: SERIES[i % 8], width: 1.5 } }))]}
        layout={{ xaxis: { title: "Speed (% of rated)", range: [0, 120] }, yaxis: { title: "Frequency (cpm)", range: [0, maxCpm] }, annotations: rangeLabels(maxCpm * 0.96),
          shapes: [...rangeShapes, ...cb.excitations.filter((e: Json) => e.band_cpm).map((e: Json) => ({ type: "rect", x0: 0, x1: 120, y0: e.band_cpm[0], y1: e.band_cpm[1], fillcolor: SERIES[2], opacity: 0.12 }))] }} />
    </div>
    <div className="card" id="tq-campbell-abs" style={{ marginTop: 14 }}><h3>Campbell diagram in absolute values</h3>
      <Proves>The same diagram against compressor speed in rpm and frequency in Hz, as asked for in reviews of vendor reports. Dashed grey lines are the natural frequencies.</Proves>
      <PlotLegendBelow height={400} data={[...cb.tnf_cpm.map((f: number, i: number) => ({ x: [0, 1.2 * r.sizing.speed_rpm], y: [f / 60, f / 60], name: "Natural frequencies", showlegend: i === 0,
        line: { color: "#2b3440", dash: "dash", width: 1 }, mode: "lines" })),
        ...cb.excitations.map((e: Json, i: number) => ({ x: cb.speed_pct.map((p: number) => p / 100 * r.sizing.speed_rpm), y: e.cpm.map((v: number) => v / 60), name: e.name, mode: "lines", line: { color: SERIES[i % 8], width: 1.5 } }))]}
        layout={{ xaxis: { title: "Compressor speed (rpm)" }, yaxis: { title: "Frequency (Hz)", range: [0, maxCpm / 60] },
          annotations: vlabels([[cb.operating_pct[0] / 100 * r.sizing.speed_rpm, "min"], [cb.operating_pct[cb.operating_pct.length - 1] / 100 * r.sizing.speed_rpm, "max"]], maxCpm / 60 * 0.96),
          shapes: cb.operating_pct.map((p: number) => ({ type: "line", x0: p / 100 * r.sizing.speed_rpm, x1: p / 100 * r.sizing.speed_rpm, yref: "paper", y0: 0, y1: 1, line: { color: SERIES[2], dash: "dot" } })) }} />
    </div>
    <div className="card" id="tq-shapes" style={{ marginTop: 14 }}><h3>Mode shapes</h3>
      <Proves>Normalised physical twist angles; across the gear mesh the signs are opposite and the pinion amplitude is about ratio × the bull gear's.</Proves>
      <Bar><Pick label="Mode" items={modes.map((q: Json) => `${q.mode}: ${fmt(q.freq_cpm, 0)} cpm`)} value={m} set={setM} /></Bar>
      <Plot data={rotorNames.map((n, i) => {
        const idx = stationRotor.map((s: string, k: number) => (s === n ? k : -1)).filter((k: number) => k >= 0);
        return { x: idx.map((k: number) => k + 1), y: idx.map((k: number) => modes[m]?.shape[k]), name: n, mode: "lines+markers", line: { color: SERIES[i % 8] }, marker: { size: 3 } };
      })} layout={{ xaxis: { title: "Station" }, yaxis: { title: "Normalised angle", range: [-1.1, 1.1] } }} />
      {modes[m] && <TrainModel model={md} shape={modes[m].shape} label={`Mode ${modes[m].mode}: ${fmt(modes[m].freq_cpm, 0)} cpm`} />}
      <p className="muted small">Strain energy: {Object.entries(modes[m]?.strain_energy ?? {}).filter(([, v]: [string, Json]) => v > 0.01).map(([k, v]: [string, Json]) => `${k} ${fmt(v * 100, 0)} %`).join(" · ")}</p>
    </div>
    <div className="card" id="tq-sep" style={{ marginTop: 14 }}><h3>Interference and separation margins</h3>
      <Proves>Separation margin = (natural frequency − excitation at rated speed) / excitation; inside {fmt(cb.margin_pct[0] - 100, 1)} % … +{fmt(cb.margin_pct[1] - 100, 1)} % a mode interferes,
        and it is dangerous only when the exciting shaft line participates in its strain energy.</Proves>
      <Table rows={t.separation_table} rowClass={(x) => (x.cells.some((q: Json) => q.dangerous) ? "fail" : x.cells.some((q: Json) => q.interferes) ? "attention" : "")}
        cols={[["Mode", (x) => x.mode, 0], ["Natural frequency cpm", (x) => x.freq_cpm, 0],
          ...exNames.map((n, j) => [n, (x: Json) => { const q = x.cells[j]; const s = `${fmt(q.margin_pct, 2)} %`;
            return q.interferes ? <span className={`status ${q.dangerous ? "fail" : "attention"}`}>{`${s} · ${q.dangerous ? "dangerous" : "interferes, safe"}`}</span> : s; }] as [string, (r: Json) => unknown]),
          ["Main components", (x) => x.main.join(", ")]]} />
    </div>
    <div className="card" id="tq-ss" style={{ marginTop: 14 }}><h3>Steady-state resonant response and coupling Goodman check</h3>
      <Proves>At each interference point the train is excited at resonance by {fmt(tr.steady_excitation_pct ?? 1, 1)} % of rated torque (ζ = {tr.steady_state_damping_ratio ?? 0.01}); shaft alternating
        stress must stay below the allowable and the coupling safety factor OB / OA ≥ {tr.coupling_min_safety ?? 1.25}.</Proves>
      {t.steady_state.length === 0 ? <p className="muted">No interference point: the steady-state stress analysis is not required.</p> : <>
        <Bar><Pick label="Interference point" items={t.steady_state.map((x: Json) => `Mode ${x.mode} · ${x.excitation}`)} value={ssi} set={setSsi} /></Bar>
        <div className="grid">
          <div>
            <Table rows={ss.rotors} rowClass={failRow("pass")} cols={[["Rotor", (x) => x.rotor], ["Alternating shear stress (MPa)", (x) => x.max_shear_mpa, 3], ["Allowable MPa", (x) => x.allowable_mpa, 1],
              ["Station", (x) => x.station, 0], ["Result", (x) => word(x.pass)]]} />
            <Table rows={ss.couplings} rowClass={failRow("pass")} cols={[["Coupling", (x) => x.coupling], ["Alternating torque N·m", (x) => x.alt_torque_nm, 1],
              ["Allowable alternating torque N·m", (x) => x.allowable_alt_nm, 0], ["Safety factor", (x) => x.sf, 2], ["Minimum safety factor", (x) => x.sf_min, 2], ["Result", (x) => word(x.pass)]]} />
            <p className="muted small">Allowable τ = τe·(1 − τm/τu)/SF with τe = 0.577·Se·Cs·Cz/Kt (Cs {tr.shaft_surface_factor ?? 0.8}, Cz {tr.shaft_size_factor ?? 0.75}, Kt {tr.shaft_stress_concentration ?? 2}, SF {tr.shaft_fatigue_safety ?? 2}), τu = 0.577·UTS.</p>
          </div>
          <PlotLegendBelow data={ss.couplings.flatMap((q: Json, i: number) => [
            { x: q.goodman.line.map((p: number[]) => p[0] / 1e3), y: q.goodman.line.map((p: number[]) => p[1] / 1e3), mode: "lines", name: `${q.coupling} Goodman line`, line: { color: SERIES[i] } },
            { x: [0, (q.goodman.B?.[0] ?? 0) / 1e3], y: [0, (q.goodman.B?.[1] ?? 0) / 1e3], mode: "lines", name: `O–B (SF ${fmt(q.sf, 2)})`, line: { color: SERIES[i], dash: "dot" } },
            { x: [q.goodman.A[0] / 1e3], y: [q.goodman.A[1] / 1e3], mode: "markers", name: `A ${q.coupling}`, marker: { color: SERIES[i], size: 7 } }])}
            layout={{ xaxis: { title: "Mean torque (kN·m)" }, yaxis: { title: "Alternating torque (kN·m)" } }} />
        </div>
      </>}
    </div>
  </>;

  const hasVsd = !!t.vsd, hasSc = Object.keys(t.short_circuit).length > 0;
  const transients = () => <>
    {hasVsd && hasSc && <Toc items={[["tq-vsd", "VSD start-up harmonics"], ["tq-sc", "Short-circuit transients"]]} />}
    {!hasVsd && !hasSc && <p className="muted">No VSD drive and no short-circuit cases in this train: nothing to evaluate.</p>}
    {hasVsd && <div className="card" id="tq-vsd"><h3>VSD harmonic excitation during start-up</h3>
      <Proves>Integer harmonics of the motor electrical frequency ({fmt(t.vsd.electrical_hz_rated, 1)} Hz at rated) swept over the acceleration schedule; crossings inside the operating range must give acceptable stress.</Proves>
      {(() => { const ymax = (modes[Math.min(5, modes.length - 1)]?.freq_cpm ?? 1e4) * 1.1; return (
        <PlotLegendBelow height={420} data={[...tnfLines(120), ...t.vsd.lines.map((h: Json, i: number) => ({ x: cb.speed_pct, y: h.cpm, name: `${h.order}× (${h.pct} %)`, mode: "lines", line: { color: SERIES[i % 8], width: 1 } }))]}
          layout={{ xaxis: { title: `Motor speed (% of rated; 0 → ${fmt(t.vsd.schedule.speed_pct[1], 0)} % in ${fmt(t.vsd.schedule.t_s[1], 0)} s)`, range: [0, 120] },
            yaxis: { title: "Frequency (cpm)", range: [0, ymax] }, shapes: rangeShapes, annotations: rangeLabels(ymax * 0.96) }} />); })()}
      <div className="grid">
        <Table rows={t.vsd.crossings.filter((x: Json) => x.in_operating_range || x.evaluated)} cols={[["Mode", (x) => x.mode, 0], ["Harmonic order", (x) => x.order, 0],
          ["Harmonic content %", (x) => x.content_pct, 2], ["Crossing speed %", (x) => x.speed_pct, 1], ["In operating range", (x) => (x.in_operating_range ? "yes" : "no")], ["Evaluated", (x) => (x.evaluated ? "yes" : "no")]]} />
        <Table rows={t.vsd.responses.flatMap((v: Json) => v.rotors.map((q: Json) => ({ ...q, order: v.order, acc: v.acceleration_envelope.rotors.find((a: Json) => a.rotor === q.rotor)?.max_shear_mpa })))}
          rowClass={failRow("pass")} cols={[["Harmonic order", (x) => x.order, 0], ["Rotor", (x) => x.rotor], ["Max shear in operating range MPa", (x) => x.max_shear_mpa, 3],
            ["Max shear during acceleration MPa", (x) => x.acc, 3], ["Allowable MPa", (x) => x.allowable_mpa, 1], ["Result", (x) => word(x.pass)]]} />
      </div>
      {t.vsd.responses.length === 0 && <p className="muted small">No harmonic above {fmt(tr.steady_excitation_pct ?? 1, 1)} % of rated torque: covered by the steady-state analysis.</p>}
    </div>}
    {hasSc && <div className="card" id="tq-sc" style={{ marginTop: 14 }}><h3>Motor short-circuit transients</h3>
      <Proves>Air-gap torque M(t) = Σ Mk·e^(−αk t)·sin(ωk t + φk) at the motor core; peak shaft stress (incl. rated torque) must stay below {tr.transient_yield_fraction ?? 0.7}·Sy/√3 and coupling torque below its maximum transient rating.</Proves>
      {Object.entries(t.short_circuit).map(([name, v]: [string, Json]) => (
        <div key={name} style={{ marginTop: 10 }}><h4>{name}</h4>
          <div className="grid">
            <Plot data={[{ x: v.t_s, y: v.excitation_nm.map((y: number) => y / 1e3), name: "Exciting torque", mode: "lines", line: { color: "#555" } },
              ...v.couplings.map((q: Json, i: number) => ({ x: v.t_s, y: v.series[q.coupling].map((y: number) => y / 1e3), name: q.coupling, mode: "lines", line: { color: SERIES[i] } }))]}
              layout={{ xaxis: { title: "Time (s)" }, yaxis: { title: "Torque (kN·m)" } }} />
            <Plot data={v.rotors.map((q: Json, i: number) => ({ x: v.t_s, y: v.series[q.rotor], name: `${q.rotor} (station ${q.station})`, mode: "lines", line: { color: SERIES[i % 8] } }))}
              layout={{ xaxis: { title: "Time (s)" }, yaxis: { title: "Dynamic shear stress (MPa)" } }} />
          </div>
          <div className="grid">
            <Table rows={v.rotors} rowClass={failRow("pass")} cols={[["Rotor", (x) => x.rotor], ["Max dynamic shear MPa", (x) => x.max_shear_mpa, 1], ["Peak shear incl. rated torque MPa", (x) => x.max_total_shear_mpa, 1],
              ["Allowable MPa", (x) => x.allowable_mpa, 1], ["Alternating shear MPa", (x) => x.alternating_shear_mpa, 1], ["Endurance shear MPa", (x) => x.endurance_shear_mpa, 1], ["Result", (x) => word(x.pass)]]} />
            <Table rows={v.couplings} rowClass={failRow("pass")} cols={[["Coupling", (x) => x.coupling], ["Max dynamic torque kN·m", (x) => x.max_torque_nm / 1e3, 2], ["Peak torque incl. rated kN·m", (x) => x.max_total_torque_nm / 1e3, 2],
              ["Max transient rating kN·m", (x) => x.allowable_nm / 1e3, 1], ["Result", (x) => word(x.pass)]]} />
          </div>
        </div>))}
      <p className="muted small">The short-circuit torque terms are edited on the Inputs tab.</p>
    </div>}
  </>;

  const inputs = () => <>
    <Toc items={[["tq-model", "Train model"], ["tq-form", "Train inputs"], ...(hasSc ? [["tq-scterms", "Short-circuit torque terms"] as [string, string]] : [])]} />
    <div className="card" id="tq-model"><h3>Train model</h3>
      <Proves>The rotors, couplings and gear mesh in the model, with the inertias and stiffnesses that set every result.</Proves>
      <TrainModel model={md} />
      <div className="grid">
        <Table rows={comps} cols={[["Component", (x) => x.name], ["Speed rpm", (x) => x.speed_rpm, 0], ["Polar inertia (kg·m²)", (x) => x.ip_kgm2, 3],
          ["Torsional stiffness (MN·m/rad)", (x) => (x.stiffness_nm_rad ?? 0) / 1e6, 3], ["Max transient torque kN·m", (x) => (x.max_transient_torque_nm ? x.max_transient_torque_nm / 1e3 : "–"), 1],
          ["Allowable alternating torque kN·m", (x) => (x.allowable_alternating_torque_nm ? x.allowable_alternating_torque_nm / 1e3 : "–"), 2]]} />
        {md.gear && <Table rows={[["Teeth pinion / bull", `${md.gear.pinion_teeth ?? "–"} / ${md.gear.bull_gear_teeth ?? "–"}`], ["Ratio", fmt(md.gear.ratio, 4)],
          ["Module", md.gear.module_mm ? `${md.gear.module_mm} mm` : "estimated"], ["Pressure / helix angle", `${md.gear.pressure_angle_deg}° / ${md.gear.helix_angle_deg}°`],
          ["Pitch Ø pinion / bull", `${fmt(md.gear.pinion_pitch_diameter_mm, 1)} / ${fmt(md.gear.bull_pitch_diameter_mm, 1)} mm`],
          ["Mesh stiffness", `${fmt(md.gear.mesh_stiffness_n_mm / 1e6, 2)}×10⁶ N/mm`], ["Torsional mesh stiffness (bull / pinion)",
            `${fmt(md.gear.mesh_k_bull_nm_rad / 1e6, 0)} / ${fmt(md.gear.mesh_k_pinion_nm_rad / 1e6, 1)} MN·m/rad`]]}
          cols={[["Gear", (x) => x[0]], ["Value", (x) => x[1]]]} />}
      </div>
      {c.results?.gear && <><h4>Gear meshes (integrally geared)</h4>
        <p className="muted small">Bull gear Ø {fmt(c.results.gear.bull_gear_mm, 0)} mm at {fmt(c.results.gear.bull_gear_rpm, 0)} rpm, face width {fmt(c.results.gear.face_width_mm, 0)} mm.
          K-factor K = F<sub>t</sub>/(b·d<sub>p</sub>)·(u+1)/u against the usual limit {fmt(c.results.gear.k_allow_n_mm2, 1)} N/mm²; mesh and windage loss {fmt(c.results.gear.loss_kw, 0)} kW goes to the oil system.</p>
        <Table rows={c.results.gear.meshes} cols={[["Pinion", (x) => x.pinion, 0], ["Speed rpm", (x) => x.speed_rpm, 0], ["Ratio", (x) => x.ratio, 3],
          ["Power kW", (x) => x.power_kw, 0], ["Pitch Ø mm", (x) => x.pitch_diameter_mm, 1], ["Tangential kN", (x) => x.tangential_kn, 1],
          ["Separating kN", (x) => x.separating_kn, 1], ["Axial kN", (x) => x.axial_kn, 1], ["Unit load N/mm", (x) => x.unit_load_n_mm, 0],
          ["K-factor N/mm²", (x) => x.k_factor_n_mm2, 2], ["Status", (x) => x.status]]} /></>}
      <p className="muted small">Rated torque M = 9549·P/N: {Object.entries(md.rated_torque_nm).map(([k, v]: [string, Json]) => `${md.lines[k].label} ${fmt(v / 1e3, 2)} kN·m`).join(" · ")}.
        Coupling stiffness per API 671 with {fmt(tr.coupling_penetration_factor ?? 1 / 3, 2)} shaft penetration.</p>
      <details><summary>Station table ({md.stations.length} stations)</summary>
        <Table rows={md.stations} cols={[["Station", (x) => x.station, 0], ["Rotor", (x) => x.rotor], ["Position x mm", (x) => x.x_mm, 1], ["Length mm", (x) => x.length_mm ?? "–", 1],
          ["OD mm", (x) => x.od_mm ?? "–", 1], ["ID mm", (x) => x.id_mm ?? "–", 1], ["Polar inertia kg·m²", (x) => x.ip_kgm2, 4], ["Stiffness N·m/rad", (x) => (x.k_nm_rad ? x.k_nm_rad.toExponential(3) : "–")]]} />
      </details>
    </div>
    <div className="card" id="tq-form" style={{ marginTop: 14 }}><h3>Train inputs</h3>
      <p className="muted small">Vendor station tables (motor / bull gear / pinion elements), coupling data and harmonic tables can be entered in the project file (train section).</p>
      <SchemaForm schema={c.schema} def="TrainDesign" value={tr} onChange={(v) => sub(c, "train", v)} /></div>
    {hasSc && <div className="card" id="tq-scterms" style={{ marginTop: 14 }}><h3>Short-circuit torque terms</h3>
      <p className="muted small">Mk in × rated torque, α in 1/s, ω in × 2π·line frequency, φ in rad.</p>
      <div className="grid">{(["short_circuit_3ph", "short_circuit_2ph"] as const).map((k) => (
        <table key={k} className="t"><thead><tr><th colSpan={4}>{k === "short_circuit_3ph" ? "Three-phase" : "Two-phase"}</th></tr>
          <tr><th>Mk (pu)</th><th>α (1/s)</th><th>ω / 2πf</th><th>φ (rad)</th></tr></thead><tbody>{scEdit(k)}</tbody></table>))}</div>
    </div>}
  </>;

  return <ModulePage title="Torsional train" checks={checks}
    lead={<>Train torsional analysis in the order of an API 617 / API 684 / API 671 vendor report: natural frequencies, Campbell diagram, mode shapes,
      separation margins, steady-state resonant stresses and coupling Goodman check, VSD harmonics and motor short-circuit transients.<Register traces={[t.trace]} /></>}
    extra={<RDReports c={c} kinds={[["torsional", "Torsional report (PDF)"]]} />}
    tabs={[
      { id: "results", label: "Results", body: results },
      { id: "campbell", label: "Campbell & interference", badge: danger.length || "", body: campbell },
      { id: "transients", label: "Start-up / short circuit", body: transients },
      { id: "inputs", label: "Inputs", body: inputs },
      { id: "checks", label: "Checks", badge: checks.length || "", body: () => <Checks items={checks} /> },
      { id: "how", label: "How it is calculated", body: () => <><p className="muted">{REPORT_NOTE}</p><Trace trace={t.trace} /></> },
    ]} />;
}

// ------------------------------------------------------------------ systems
