import { useEffect, useMemo, useState } from "react";
import { api, download, fmt, type Json } from "../api";
import { Plot, SERIES } from "../components/Plot";
import { saveProject } from "../files";
import { SchemaForm } from "../components/SchemaForm";
import { Register } from "../components/Calc";
import { MODULES } from "../modules";
import { pageForCheck } from "./Dashboard";
import { Checks, checksFor, counts, Disclaimer, ModulePage, NeedRun, Spinner, StatusPills, sub, Kpis, Table, Trace, type Ctx } from "./common";

export function AuxPage(c: Ctx) {
  const r = c.results;
  const checks = checksFor(r, ["auxiliary", "piping", "conditioning"]);
  const inputs = () => <div className="grid">
    <div className="card"><h3>Lube oil system</h3><SchemaForm schema={c.schema} def="LubeDesign" value={c.project.lube} onChange={(v) => sub(c, "lube", v)} /></div>
    <div className="card"><h3>Process piping</h3><SchemaForm schema={c.schema} def="PipingDesign" value={c.project.piping} onChange={(v) => sub(c, "piping", v)} /></div>
  </div>;
  const lead = <>Oil flow from bearing losses, pump, cooler and reservoir sizing (API 614 considerations); suction and discharge line sizing,
    compressible pressure drop, recycle valve (IEC 60534) and flow meter (ISO 5167); system curve.</>;
  if (!r) return <ModulePage title="Lube oil & piping" lead={lead} tabs={[{ id: "results", label: "Results", body: () => <NeedRun results={r} /> },
    { id: "inputs", label: "Inputs", body: inputs }]} />;
  const l = r.lube;
  const p = r.piping;
  const curve: Json[] = p.system_curve ?? [];
  const results = () => <>
    <h3 style={{ font: "600 15px var(--sans)", margin: "0 0 4px" }}>Lube oil system</h3>
    <Kpis items={[["Journal losses", `${fmt(l.journal_loss_kw, 1)} kW`], ["Thrust loss", `${fmt(l.thrust_loss_kw, 1)} kW`],
      ["Normal oil flow", `${fmt(l.normal_flow_l_min, 0)} L/min`], ["Pump rated flow", `${fmt(l.pump_rated_flow_l_min, 0)} L/min`],
      ["Pump shaft power", `${fmt(l.pump_shaft_kw, 1)} kW`], ["Cooler duty", `${fmt(l.cooler_duty_kw, 1)} kW`],
      ["Cooler LMTD", `${fmt(l.cooler_lmtd_c, 1)} °C`], ["Cooler area (incl. fouling)", `${fmt(l.cooler_area_m2, 2)} m²`],
      ["Cooling water", `${fmt(l.cooling_water_m3_h, 1)} m³/h`], ["Reservoir working volume", `${fmt(l.reservoir_working_l, 0)} L`],
      ["Oil viscosity at drain", `${fmt(l.oil_viscosity_cst_at_drain, 1)} cSt`]]} />
    <div className="card">
      <h3>Process piping</h3>
      <Table rows={["suction", "discharge"].map((s) => ({ side: s === "suction" ? "Suction" : "Discharge", ...p[s] }))} cols={[["Line", (x) => x.side],
        ["NPS", (x) => String(x.nps_in)], ["Inside diameter mm", (x) => x.id_m * 1e3, 0], ["Velocity m/s", (x) => x.velocity_m_s],
        ["Momentum flux ρv² Pa", (x) => x.rho_v2_pa, 0], ["Mach", (x) => x.mach, 3], ["Reynolds number", (x) => x.reynolds, 0],
        ["Friction factor", (x) => x.friction_factor, 4], ["Pressure drop bar", (x) => x.dp_bar, 3]]} />
      <Kpis items={[["Recycle valve Cv", fmt(p.recycle_valve.cv, 0), p.recycle_valve.choked ? "choked flow" : "not choked"],
        ["Pressure drop ratio x", fmt(p.recycle_valve.x, 2)], ["Orifice β", fmt(p.flowmeter.beta, 2)],
        ["Orifice discharge coefficient C", fmt(p.flowmeter.C, 4)], ["Orifice differential pressure", `${fmt(p.flowmeter.dp_pa / 1e3, 1)} kPa`]]} />
    </div>
    {curve.length > 0 && <div className="card" style={{ marginTop: 14 }}><h3>Compressor and system curves at rated speed</h3>
      <Plot data={[{ x: curve.map((q: Json) => q.q_am3_h), y: curve.map((q: Json) => q.compressor_head_kj_kg), name: "Compressor (100 % speed)", mode: "lines", line: { color: SERIES[0] } },
        { x: curve.map((q: Json) => q.q_am3_h), y: curve.map((q: Json) => q.system_head_kj_kg), name: "System", mode: "lines", line: { color: SERIES[1], dash: "dash" } }]}
        layout={{ xaxis: { title: "Suction flow (Am³/h)" }, yaxis: { title: "Head (kJ/kg)" } }} /></div>}
  </>;
  return (
    <>
      <Register traces={[l.trace, p.trace]} />
      <ModulePage title="Lube oil & piping" checks={checks} lead={lead}
        tabs={[
          { id: "results", label: "Results", body: results },
          { id: "inputs", label: "Inputs", body: inputs },
          { id: "checks", label: "Checks", badge: checks.length || "", body: () => <Checks items={checks} /> },
          { id: "how", label: "How it is calculated", body: () => <><Trace trace={l.trace} /><Trace trace={p.trace} /></> },
        ]} />
    </>
  );
}


// ------------------------------------------------------------------ evaluate
/** Plain names (with units) for the study metrics; `scale` turns fractions into % for display. */
const METRIC: Record<string, { label: string; unit?: string; scale?: number }> = {
  efficiency: { label: "Overall polytropic efficiency ηp" }, shaft_power_kw: { label: "Shaft power", unit: "kW" },
  speed_rpm: { label: "Speed", unit: "rpm" }, stages: { label: "Number of stages" }, tip_speed_m_s: { label: "Tip speed", unit: "m/s" },
  rotor_mass_kg: { label: "Rotor mass", unit: "kg" }, bearing_span_mm: { label: "Bearing span", unit: "mm" },
  logdec_with_qa: { label: "Log decrement with cross-coupling Qa" }, logdec_no_qa: { label: "Log decrement without Qa" },
  q0_over_qa: { label: "Stability ratio Q0 / Qa" }, min_mode_separation: { label: "Smallest separation margin", unit: "%", scale: 100 },
  shaft_fatigue_safety: { label: "Shaft fatigue safety factor" }, impeller_overspeed_ratio: { label: "Impeller overspeed stress ratio" },
  bearing_loss_kw: { label: "Bearing power loss", unit: "kW" }, min_film_um: { label: "Minimum oil film", unit: "µm" },
  torsional_first_mode_hz: { label: "First torsional mode", unit: "Hz" }, min_surge_margin: { label: "Smallest surge margin", unit: "%", scale: 100 },
  checklist_fails: { label: "Failed checks" },
};
const mName = (m: string) => METRIC[m]?.label ?? m.replace(/_/g, " ");
const mLabel = (m: string) => (METRIC[m]?.unit ? `${mName(m)} (${METRIC[m].unit})` : mName(m));
const mVal = (m: string, v: number | null | undefined) => (v == null ? v : v * (METRIC[m]?.scale ?? 1));
const VARIABLES: [string, string][] = [["shaft.shaft_diameter_at_impellers_mm", "Shaft diameter at impellers (mm)"],
  ["shaft.journal_diameter_mm", "Journal diameter (mm)"], ["bearings.length_to_diameter", "Bearing length / diameter L/D"],
  ["bearings.radial_clearance_ratio", "Bearing radial clearance ratio Cr/R"], ["bearings.preload", "Bearing preload m"],
  ["bearings.pivot_offset", "Bearing pivot offset (fraction of arc)"], ["design_basis.head_coefficient", "Head coefficient ψ"],
  ["design_basis.first_stage_flow_coefficient", "First-stage flow coefficient φ"], ["design_basis.max_tip_speed_m_s", "Maximum tip speed (m/s)"],
  ["design_basis.speed_rpm_override", "Speed (rpm)"], ["seals.labyrinth_teeth", "Labyrinth teeth"],
  ["train.coupling_torsional_stiffness_nm_rad", "Coupling torsional stiffness (N·m/rad)"]];
const vName = (v: string) => VARIABLES.find(([k]) => k === v)?.[1] ?? v;
const SENS_VARS = ["bearings.length_to_diameter", "bearings.radial_clearance_ratio", "bearings.preload", "design_basis.head_coefficient", "design_basis.max_tip_speed_m_s"];

export function OptimizePage(c: Ctx) {
  const [metrics, setMetrics] = useState<string[]>([]);
  const [variable, setVariable] = useState("bearings.preload");
  const [values, setValues] = useState("0.05, 0.15, 0.25, 0.35, 0.45");
  const [chosen, setChosen] = useState<string[]>(["logdec_with_qa", "bearing_loss_kw", "min_film_um"]);
  const [study, setStudy] = useState<Json>(null);
  const [sens, setSens] = useState<Json>(null);
  const [opt, setOpt] = useState<Json>(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [obj, setObj] = useState("logdec_with_qa");
  const [bounds, setBounds] = useState("0.05, 0.5");
  useEffect(() => { api.metrics().then(setMetrics).catch(() => undefined); }, []);
  const go = async (what: string, f: () => Promise<void>) => {
    setBusy(what); setErr("");
    try { await f(); } catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
  };
  const toggle = (m: string) => setChosen(chosen.includes(m) ? chosen.filter((x) => x !== m) : [...chosen, m]);
  const metricPicker = <div className="card" style={{ marginBottom: 14 }}>
    <h3>Metrics to report</h3>
    <div className="chips">{metrics.map((m) => <button key={m} className={`chip ${chosen.includes(m) ? "on" : ""}`} aria-pressed={chosen.includes(m)} onClick={() => toggle(m)}>{mLabel(m)}</button>)}</div>
  </div>;
  const varSelect = <label>Variable<select value={variable} onChange={(e) => setVariable(e.target.value)}>
    {VARIABLES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>;
  const parametric = () => <>
    {metricPicker}
    <div className="card">
      <h3>Parametric study</h3>
      <div className="form">
        {varSelect}
        <label>Values (comma separated)<input value={values} onChange={(e) => setValues(e.target.value)} /></label>
      </div>
      <button className="btn primary" style={{ marginTop: 10 }} disabled={!!busy || !chosen.length} onClick={() => go("p", async () => {
        setStudy(await api.parametric({ project: c.project, variable, values: values.split(",").map(Number).filter(Number.isFinite), metrics: chosen }));
      })}>{busy === "p" ? "Running…" : "Run study"}</button>
      {busy === "p" && <Spinner text="Running the workflow once per value (a few seconds each)…" />}
      {!study && busy !== "p" && <p className="muted">Pick the metrics and a variable, then run the study: one chart per metric appears here.</p>}
      {study && <div className="grid" style={{ marginTop: 10 }}>
        {study.metrics.map((m: string, i: number) => (
          <Plot key={m} height={240} data={[{ x: study.rows.map((r: Json) => r.value), y: study.rows.map((r: Json) => mVal(m, r[m])), mode: "lines+markers",
            name: mName(m), line: { color: SERIES[i % 8] } }]} layout={{ xaxis: { title: vName(study.variable) }, yaxis: { title: mLabel(m) }, margin: { t: 10 } }} />
        ))}
      </div>}
    </div>
  </>;
  const sensitivity = () => <>
    {metricPicker}
    <div className="card">
      <h3>Sensitivity</h3>
      <p className="muted">Normalised: % change of the metric per % change of the variable, around the current design. Variables:
        {" "}{SENS_VARS.map(vName).join(", ")} (auto-estimated variables are skipped).</p>
      <button className="btn primary" disabled={!!busy || !chosen.length} onClick={() => go("s", async () => {
        setSens(await api.sensitivity({ project: c.project, variables: SENS_VARS, metrics: chosen }));
      })}>{busy === "s" ? "Running…" : "Run sensitivity"}</button>
      {busy === "s" && <Spinner text="Running the sensitivity (about 1 min)…" />}
      {sens && <Table rows={sens.sensitivities} cols={[["Variable", (r) => vName(r.variable)],
        ...sens.metrics.map((m: string) => [mName(m), (r: Json) => r[m], 2] as [string, (r: Json) => unknown, number])]} />}
    </div>
  </>;
  const optimise = () => <div className="card">
    <h3>Optimise one variable</h3>
    <div className="form">
      {varSelect}
      <label>Objective (maximise)<select value={obj} onChange={(e) => setObj(e.target.value)}>{metrics.map((m) => <option key={m} value={m}>{mLabel(m)}</option>)}</select></label>
      <label>Bounds (lower, upper)<input value={bounds} onChange={(e) => setBounds(e.target.value)} /></label>
    </div>
    <p className="muted small">Constraint: minimum oil film ≥ {c.project.criteria.bearing_min_film_um} µm (the acceptance criterion).</p>
    <button className="btn primary" disabled={!!busy} onClick={() => go("o", async () => {
      const [lo, hi] = bounds.split(",").map(Number);
      setOpt(await api.optimize({ project: c.project, variables: [{ path: variable, lower: lo, upper: hi }], objective: obj, sense: "max",
        constraints: [{ metric: "min_film_um", op: ">=", value: c.project.criteria.bearing_min_film_um }], max_evals: 12 }));
    })}>{busy === "o" ? "Optimising…" : "Optimise"}</button>
    {busy === "o" && <Spinner text="Optimising (up to 12 workflow runs)…" />}
    {opt && <>
      <Kpis items={[[`Best ${vName(variable)}`, fmt(opt.best.x[variable], 4)], [mLabel(obj), fmt(mVal(obj, opt.best[obj]) ?? NaN, 4)],
        ["Constraint", opt.feasible ? "met" : "not met", "minimum oil film", opt.feasible ? "pass" : "fail"], ["Workflow runs", String(opt.evaluations)]]} />
      <Plot height={240} data={[{ x: opt.history.map((h: Json) => h.x[variable]), y: opt.history.map((h: Json) => mVal(obj, h[obj])), mode: "markers", name: "Evaluations" }]}
        layout={{ xaxis: { title: vName(variable) }, yaxis: { title: mLabel(obj) }, margin: { t: 10 } }} /></>}
  </div>;
  const traces = [study, sens, opt].filter((x) => x?.trace);
  return (
    <ModulePage title="Engineering optimisation"
      lead={<>Parametric studies, sensitivity analysis and constrained optimisation with the full workflow in the loop (fast level: coarser
        bearing tables, damped modes and Level I stability). Each evaluation takes a few seconds.</>}
      extra={err ? <div className="error" style={{ margin: 0 }}>{err}</div> : undefined}
      tabs={[
        { id: "param", label: "Parametric study", body: parametric },
        { id: "sens", label: "Sensitivity", body: sensitivity },
        { id: "opt", label: "Optimise", body: optimise },
        { id: "how", label: "How it is calculated", body: () => traces.length ? <>{traces.map((x, i) => <Trace key={i} trace={x.trace} />)}</>
          : <p className="muted">Run a study, a sensitivity or an optimisation to see how it is calculated.</p> },
      ]} />
  );
}

const tidy = (s: string) => String(s ?? "").replace(/degC/g, "°C").replace(/<=/g, "≤").replace(/>=/g, "≥");

/** Verification: every check grouped by module page, groups with failures / attention first and open; a link to each page. */
export function VerificationPage(c: Ctx & { open?: (id: string) => void }) {
  const r = c.results;
  const [filter, setFilter] = useState<string>("all");
  const [q, setQ] = useState("");
  const [shown, setShown] = useState<Record<string, boolean>>({});
  const [full, setFull] = useState<Record<string, boolean>>({});
  const all: Json[] = r?.checklist?.items ?? [];
  const groups = useMemo(() => {
    const by = new Map<string, Json[]>();
    for (const i of all) { const k = pageForCheck(i.module) ?? "general"; by.set(k, [...(by.get(k) ?? []), i]); }
    const pos = (k: string) => { const n = MODULES.findIndex((m) => m.id === k); return n < 0 ? 999 : n; };
    return [...by.entries()].map(([id, items]) => ({ id, label: MODULES.find((m) => m.id === id)?.label ?? "General", items, n: counts(items) }))
      .sort((a, b) => (b.n.fail - a.n.fail) || (b.n.attention - a.n.attention) || pos(a.id) - pos(b.id));
  }, [all]);
  if (!r) return <ModulePage title="Engineering verification" tabs={[{ id: "r", label: "Checks by module", body: () => <NeedRun results={r} /> }]} />;
  const n = r.checklist.counts;
  const needle = q.trim().toLowerCase();
  const match = (i: Json) => (filter === "all" || i.status === filter) &&
    (!needle || [i.check, i.category, i.criterion, i.reference, i.note].some((t) => String(t ?? "").toLowerCase().includes(needle)));
  const isOpen = (g: { id: string; n: ReturnType<typeof counts> }) => shown[g.id] ?? (g.n.fail + g.n.attention > 0 || filter !== "all" || !!needle);
  const visible = groups.map((g) => ({ ...g, rows: g.items.filter(match) })).filter((g) => g.rows.length);
  const byModule = () => <>
    <div className="toolbar" style={{ gap: 12 }}>
      <div className="chips" style={{ margin: 0 }}>{[["all", `All ${all.length}`], ["fail", `Fail ${n.fail}`], ["attention", `Attention ${n.attention}`],
        ["review", `Review ${n.review}`], ["pass", `Pass ${n.pass}`]].map(([s, l]) =>
        <button key={s} className={`chip ${filter === s ? "on" : ""}`} aria-pressed={filter === s} onClick={() => setFilter(s)}>{l}</button>)}</div>
      <input className="inp" style={{ minWidth: 240 }} placeholder="Filter checks (text)…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Filter checks" />
      <span className="spacer" style={{ flex: 1 }} />
      <button className="chip" onClick={() => setShown(Object.fromEntries(groups.map((g) => [g.id, true])))}>Expand all</button>
      <button className="chip" onClick={() => setShown(Object.fromEntries(groups.map((g) => [g.id, false])))}>Collapse all</button>
    </div>
    {!visible.length && <p className="muted">No checks match the filter.</p>}
    {visible.map((g) => {
      const o = isOpen(g);
      const tone = g.n.fail ? "fail" : g.n.attention ? "attention" : "";
      return (
        <div key={g.id} className="card" style={{ marginTop: 10, padding: "10px 14px", borderLeft: tone ? `3px solid var(--${tone})` : undefined }}>
          <div className="row" style={{ alignItems: "center", gap: 10, cursor: "pointer" }} role="button" tabIndex={0} aria-expanded={o}
            onClick={() => setShown({ ...shown, [g.id]: !o })} onKeyDown={(e) => e.key === "Enter" && setShown({ ...shown, [g.id]: !o })}>
            <span aria-hidden style={{ width: 12, display: "inline-block" }}>{o ? "▾" : "▸"}</span>
            <b style={{ fontSize: 15 }}>{g.label}</b>
            <span className="muted small">{g.rows.length === g.items.length ? `${g.items.length} checks` : `${g.rows.length} of ${g.items.length} checks`}</span>
            <StatusPills items={g.items} />
            {g.n.review > 0 && <span className="pill review">{g.n.review} review</span>}
            <span style={{ flex: 1 }} />
            {c.open && g.id !== "general" && <button className="chip" onClick={(e) => { e.stopPropagation(); c.open!(g.id); }}>Open {g.label} ›</button>}
          </div>
          {o && (() => {
            const issues = g.rows.filter((i: Json) => i.status === "fail" || i.status === "attention");
            const trim = filter === "all" && !needle && !full[g.id] && issues.length > 0 && issues.length < g.rows.length;
            return <div style={{ marginTop: 8 }}><Checks items={trim ? issues : g.rows} />
              {trim && <button className="chip" style={{ marginTop: 8 }} onClick={() => setFull({ ...full, [g.id]: true })}>
                Show all {g.rows.length} checks (incl. {g.rows.length - issues.length} pass / review)</button>}</div>;
          })()}
        </div>
      );
    })}
  </>;
  const basis = () => <>
    <Disclaimer />
    <div className="card">
      <h3>Criteria basis</h3>
      <p>{r.checklist.criteria_edition}</p>
      {r.checklist.disclaimer && <p className="muted">{tidy(r.checklist.disclaimer)}</p>}
      <p className="muted small">“Review” items are outside the software's scope and need qualified engineering review. Acceptance criteria are edited on Design basis.</p>
    </div>
  </>;
  return (
    <ModulePage title="Engineering verification" checks={all}
      lead={<>Every module's checks against the version-controlled criteria, with source, reference and status, grouped by module. Groups with
        failures or attention items come first and are open.</>}
      tabs={[
        { id: "modules", label: "Checks by module", badge: groups.length, body: () => <>
          <Kpis items={[["Fail", String(n.fail), "", n.fail ? "fail" : "pass"], ["Attention", String(n.attention), "", n.attention ? "attention" : ""],
            ["For review", String(n.review)], ["Pass", String(n.pass)]]} />
          {byModule()}</> },
        { id: "basis", label: "Criteria basis", body: basis },
      ]} />
  );
}

/** Exports grouped by kind; each row downloads one file. */
const EXPORTS: [string, [string, string, string][]][] = [
  ["Reports", [["report.pdf", "Calculation report", "PDF"], ["report.html", "Calculation report, printable", "HTML"]]],
  ["Data", [["results.xlsx", "Results workbook", "Excel"], ["results.json", "Full results", "JSON"]]],
  ["CAD & FE models", [["rotor.stl", "Rotor CAD", "STL"], ["rotor.step", "Rotor CAD (needs CadQuery)", "STEP"],
    ["calculix-beam.inp", "CalculiX beam deck: frequency check", "INP"], ["calculix-axisymmetric.inp", "CalculiX axisymmetric deck: centrifugal stress", "INP"],
    ["scene.json", "3D scene", "JSON"]]],
];

export function ReportsPage(c: Ctx) {
  const [list, setList] = useState<Json[]>([]);
  const [revs, setRevs] = useState<Json[]>([]);
  const [hist, setHist] = useState<Json[]>([]);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const refresh = async () => {
    setList(await api.projects());
    if (c.savedId) { setRevs(await api.revisions(c.savedId)); setHist(await api.history(c.savedId)); }
  };
  useEffect(() => { refresh().catch(() => undefined); }, [c.savedId]); // eslint-disable-line react-hooks/exhaustive-deps
  const dl = async (kind: string) => {
    setBusy(kind); setErr("");
    try {
      await download(kind, c.project);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
  };
  const save = async () => {
    setErr("");
    try {
      const rec = c.savedId ? await api.updateProject(c.savedId, c.project, note) : await api.createProject(c.project, note || "Created");
      c.setSavedId(rec.id);
      c.setProject(rec.project);
      setNote("");
      await refresh();
    } catch (e) { setErr((e as Error).message); }
  };
  const exportsTab = () => (
    <div className="card" style={{ maxWidth: 860 }}>
      <h3>Documents & exports</h3>
      <table className="t">
        <thead><tr><th>Document</th><th>Format</th><th>File</th></tr></thead>
        {EXPORTS.map(([group, items]) => (
          <tbody key={group}>
            <tr><td colSpan={3} style={{ fontWeight: 600, paddingTop: 12 }}>{group}</td></tr>
            {items.map(([k, l, f]) => (
              <tr key={k}>
                <td><button className="calc-link" style={{ border: 0, background: "none", padding: 0, color: "var(--accent)", cursor: "pointer", font: "inherit", textAlign: "left" }}
                  disabled={!!busy} onClick={() => dl(k)} title={`Download ${k}`}>↓ {l}</button>
                  {busy === k && <span className="muted small" style={{ marginLeft: 8 }}><span className="spin" />Preparing…</span>}</td>
                <td>{f}</td><td className="muted small">{k}</td>
              </tr>))}
          </tbody>))}
      </table>
      <p className="muted small">Click a document to download it. Reports are made from the current inputs and results.</p>
    </div>
  );
  const revisionsTab = () => (
    <div className="card">
      <h3>Save project revision</h3>
      <div className="row"><input className="inp" style={{ flex: 1 }} placeholder="Revision note" value={note} onChange={(e) => setNote(e.target.value)} />
        <button className="btn primary" onClick={save}>{c.savedId ? "Save new revision" : "Save project"}</button></div>
      {revs.length > 0 && <div style={{ marginTop: 12 }}><Table rows={revs} cols={[["Revision", (r) => String(r.revision)], ["Saved", (r) => r.created], ["Note", (r) => r.note],
        ["Input hash", (r) => r.input_hash]]} /></div>}
      {c.savedId && <button className="btn" style={{ marginTop: 10 }} onClick={async () => {
        const res = await api.runSaved(c.savedId!); c.setResults(res, c.project); await refresh();
      }}>Run saved revision and record in history</button>}
      {!c.savedId && <p className="muted small" style={{ marginTop: 10 }}>Save the project on the server to keep revisions and a calculation history.</p>}
      {hist.length > 0 && <><h3 style={{ marginTop: 16 }}>Calculation history</h3>
        <Table rows={hist} cols={[["Run", (h) => String(h.id)], ["Revision", (h) => String(h.revision)], ["When", (h) => h.created],
          ["Version", (h) => h.software_version], ["Speed rpm", (h) => h.summary.speed_rpm, 0], ["Shaft power kW", (h) => h.summary.shaft_power_kw, 0],
          ["Failed checks", (h) => String(h.summary.checklist.fail)]]} /></>}
    </div>
  );
  const projectsTab = () => (
    <div className="card">
      <h3>Saved projects</h3>
      {list.length ? <Table rows={list} cols={[["#", (p) => String(p.id)], ["Name", (p) => p.name], ["Revision", (p) => String(p.current_revision)],
        ["Updated", (p) => p.updated], ["", (p) => <button className="chip" onClick={async () => {
          const rec = await api.getProject(p.id); c.setSavedId(p.id); c.setProject(rec.project);
        }}>Open #{p.id}</button>]]} />
        : <p className="muted">No projects are saved on the server yet. Use “Save project” on the Revisions tab, or export a project file.</p>}
      <div className="row" style={{ marginTop: 10 }}>
        <button className="btn" onClick={async () => { const d = await api.defaults(); c.setSavedId(null); c.setProject(d); }}>New from example</button>
        <button className="btn" onClick={() => saveProject(c.project, null)}>Export project file</button>
        <label className="btn">Import project file
          <input type="file" accept=".json,application/json" hidden onChange={async (e) => {
            const f = e.target.files?.[0];
            if (!f) return;
            try { const p = JSON.parse(await f.text()); c.setSavedId(null); c.setProject({ ...(await api.defaults()), ...p }); }
            catch (err) { alert(`Not a CentriForge project file: ${(err as Error).message}`); }
            e.target.value = "";
          }} />
        </label>
      </div>
    </div>
  );
  return (
    <ModulePage title="Reports, revisions & history"
      lead={<>Technical documentation with datasheet, figures, checklist and full traceability; CAD and FE exports; project revisions and
        calculation history stored on the server.</>}
      extra={err ? <div className="error" style={{ margin: 0 }}>{err}</div> : undefined}
      tabs={[
        { id: "exports", label: "Documents & exports", badge: EXPORTS.reduce((a, [, x]) => a + x.length, 0), body: exportsTab },
        { id: "revisions", label: "Revisions & history", badge: revs.length || "", body: revisionsTab },
        { id: "projects", label: "Saved projects", badge: list.length || "", body: projectsTab },
      ]} />
  );
}
