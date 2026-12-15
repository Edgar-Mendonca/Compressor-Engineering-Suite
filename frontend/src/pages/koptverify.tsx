// 0.7.3: Optimise (view Optimise, under Test) and Verify (view Verify, under Output) on the page kit. They replace OptimizePage and
// VerificationPage of systems.tsx (Pages.tsx exports these). Everything of the 0.6 pages is kept: the metrics picked, the parametric
// study, the sensitivity, the constrained optimisation with its history and the traces; every check grouped by module page with the
// status filter, the text filter, Open <page> and the criteria basis.
import { useEffect, useMemo, useState } from "react";
import { api, fmt, type Json } from "../api";
import { SERIES } from "../components/Plot";
import { MODULES } from "../modules";
import { pageForCheck } from "./Dashboard";
import { counts, Disclaimer, Trace, type Ctx } from "./common";
import { CheckBar, ChartFrame, EmptyState, Field, Fold, foldMeta, InputsPanel, KitPage, KpiStrip, markOf, PageHeader, Panel, ResultTable, Skeleton, SplitLayout,
  usePageTab, type Col } from "../kit/kit";
import { KActs, KNote } from "./kc1";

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
/** "Shaft diameter at impellers (mm)" -> ["Shaft diameter at impellers", "mm"]. */
const nameUnit = (s: string): [string, string] => { const m = /^(.*) \(([^()]+)\)$/.exec(s); return m ? [m[1], m[2]] : [s, ""]; };
const axis = (s: string) => { const [n, u] = nameUnit(s); return `${n} [${u || "–"}]`; };
const mAxis = (m: string) => `${mName(m)} [${METRIC[m]?.unit ?? "–"}]`;

// ------------------------------------------------------------------ Optimise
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
  const tabs = [{ id: "param", label: "Parametric study" }, { id: "sens", label: "Sensitivity" }, { id: "opt", label: "Optimise" }, { id: "how", label: "How it is calculated" }];
  const [tab, setTab] = usePageTab("optimize", tabs);
  useEffect(() => { api.metrics().then(setMetrics).catch(() => undefined); }, []);
  const go = async (what: string, f: () => Promise<void>) => {
    if (busy) return;
    setBusy(what); setErr("");
    try { await f(); } catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
  };
  const toggle = (m: string) => setChosen(chosen.includes(m) ? chosen.filter((x) => x !== m) : [...chosen, m]);
  const film = c.project.criteria.bearing_min_film_um;
  const runParam = () => chosen.length && go("p", async () => {
    setStudy(await api.parametric({ project: c.project, variable, values: values.split(",").map(Number).filter(Number.isFinite), metrics: chosen }));
  });
  const runSens = () => chosen.length && go("s", async () => { setSens(await api.sensitivity({ project: c.project, variables: SENS_VARS, metrics: chosen })); });
  const runOpt = () => go("o", async () => {
    const [lo, hi] = bounds.split(",").map(Number);
    setOpt(await api.optimize({ project: c.project, variables: [{ path: variable, lower: lo, upper: hi }], objective: obj, sense: "max",
      constraints: [{ metric: "min_film_um", op: ">=", value: film }], max_evals: 12 }));
  });
  const act: Record<string, [string, () => unknown]> = { param: ["Run study", runParam], sens: ["Run sensitivity", runSens], opt: ["Optimise", runOpt] };
  const checks: Json[] = opt ? [{ status: opt.feasible ? "pass" : "fail", check: "Minimum oil film (constraint of the optimisation)", value: opt.feasible ? "met" : "not met",
    criterion: `≥ ${fmt(film, 0)} µm`, reference: "Acceptance criteria" }] : [];

  const varOpts = VARIABLES.map(([v, l]) => [v, l] as [string, string]);
  const inputs = (
    <InputsPanel page="optimize">
      <Fold id="metrics" title="Metrics to report" help="c1-opt-metrics" meta={<span>{chosen.length} of {metrics.length}</span>}>
        <div className="kc1-chips" role="group" aria-label="Metrics to report">{metrics.map((m) =>
          <button key={m} className={chosen.includes(m) ? "on" : ""} aria-pressed={chosen.includes(m)} onClick={() => toggle(m)}>{mLabel(m)}</button>)}</div>
        <p>Each study reports the metrics picked here (one chart each).</p>
      </Fold>
      <Fold id="param" title="Parametric study" help="c1-opt-param" meta={<span>{values.split(",").filter((x) => x.trim()).length} values</span>}>
        <Field label="Variable" value={variable} options={varOpts} onChange={(v) => setVariable(String(v))} />
        <Field label="Values" value={values} kind="text" wide hint="Comma separated, in the variable's unit" onChange={(v) => setValues(String(v))} />
        <KActs><button className="kbtn" disabled={!!busy || !chosen.length} onClick={() => { setTab("param"); runParam(); }}>{busy === "p" ? "RUNNING…" : "RUN STUDY"}</button></KActs>
      </Fold>
      <Fold id="sens" title="Sensitivity" help="c1-opt-sens" meta={<span>{SENS_VARS.length} variables</span>} open={false}>
        <p>Around the current design, % change of each metric per % change of: {SENS_VARS.map(vName).join(", ")}. Auto-estimated variables are skipped.</p>
        <KActs><button className="kbtn" disabled={!!busy || !chosen.length} onClick={() => { setTab("sens"); runSens(); }}>{busy === "s" ? "RUNNING…" : "RUN SENSITIVITY"}</button></KActs>
      </Fold>
      <Fold id="opt" title="Optimise one variable" help="c1-opt-opt" meta={opt ? foldMeta(opt.feasible ? 1 : 0, 0, opt.feasible ? 0 : 1) : undefined}>
        <Field label="Variable" value={variable} options={varOpts} onChange={(v) => setVariable(String(v))} />
        <Field label="Objective (maximise)" value={obj} options={metrics.map((m) => [m, mLabel(m)])} onChange={(v) => setObj(String(v))} />
        <Field label="Bounds" value={bounds} kind="text" wide hint="Lower, upper" onChange={(v) => setBounds(String(v))} />
        <Field label="Constraint: min. oil film" value={film} unit="µm" nd={0} calc hint="≥ the acceptance criterion" />
        <Field label="Workflow runs, max." value={12} kind="int" unit="-" calc />
        <KActs><button className="kbtn" disabled={!!busy} onClick={() => { setTab("opt"); runOpt(); }}>{busy === "o" ? "OPTIMISING…" : "OPTIMISE"}</button></KActs>
      </Fold>
    </InputsPanel>
  );
  const empty = (what: string, text: string, run: () => unknown, dis = false) => <EmptyState title={what} text={text}
    actions={<button className="kbtn pri" disabled={!!busy || dis} onClick={run}>▶ {act[tab]?.[0].toUpperCase()}</button>} />;

  const param = () => {
    if (busy === "p") return <Skeleton caption="Running the workflow once per value (a few seconds each)…" />;
    if (!study) return empty("Parametric study", "Pick the metrics and a variable, then run the study: one chart per metric appears here.", runParam, !chosen.length);
    const cols: Col[] = [{ key: "v", label: vName(study.variable), get: (r) => r.value, nd: 3 },
      ...study.metrics.map((m: string): Col => ({ key: m, label: mName(m), unit: METRIC[m]?.unit ?? "-", nd: 3, get: (r) => mVal(m, r[m]) ?? "–" }))];
    return <>
      <div className="kc1-charts">{study.metrics.map((m: string, i: number) => (
        <ChartFrame key={m} testid={`opt-param-${m}`} title={mName(m)} sub={`against ${nameUnit(vName(study.variable))[0].toLowerCase()}`} height={240}
          data={[{ x: study.rows.map((r: Json) => r.value), y: study.rows.map((r: Json) => mVal(m, r[m])), mode: "lines+markers", name: mName(m), line: { color: SERIES[i % 8] } }]}
          layout={{ xaxis: { title: axis(vName(study.variable)) }, yaxis: { title: mAxis(m) } }} />))}</div>
      <ResultTable title="Study results" sub={`${study.rows.length} workflow runs`} rows={study.rows} cols={cols} csvName="parametric_study" />
    </>;
  };
  const sensitivity = () => {
    if (busy === "s") return <Skeleton caption="Running the sensitivity (about 1 min)…" />;
    if (!sens) return empty("Sensitivity", "Normalised sensitivity of the metrics picked to the bearing and aero variables, around the current design.", runSens, !chosen.length);
    return <ResultTable title="Sensitivity" sub="% change of the metric per % change of the variable" rows={sens.sensitivities} csvName="sensitivity"
      cols={[{ key: "v", label: "Variable", get: (r) => vName(r.variable), text: true },
        ...sens.metrics.map((m: string): Col => ({ key: m, label: mName(m), unit: "%/%", nd: 2, get: (r) => r[m] ?? "–" }))]}
      foot={<span>Normalised around the current design; a positive value means the metric rises with the variable. Auto-estimated variables are skipped.</span>} />;
  };
  const optimise = () => {
    if (busy === "o") return <Skeleton caption="Optimising (up to 12 workflow runs)…" />;
    if (!opt) return empty("Optimise one variable", `Maximise the objective within the bounds, with the minimum oil film kept ≥ ${fmt(film, 0)} µm (the acceptance criterion).`, runOpt);
    const [vn, vu] = nameUnit(vName(variable));
    return <>
      <KpiStrip items={[{ label: `Best ${vn.toLowerCase()}`, value: opt.best.x[variable], unit: vu === "mm" ? "mm" : "", nd: 4, sub: vu && vu !== "mm" ? vu : undefined, calc: "" },
        { label: mName(obj), value: mVal(obj, opt.best[obj]) ?? "–", nd: 4, sub: METRIC[obj]?.unit, calc: "" },
        { label: "Constraint", value: opt.feasible ? "met" : "not met", state: opt.feasible ? "ok" : "fail", sub: `minimum oil film ≥ ${fmt(film, 0)} µm`, calc: "" },
        { label: "Workflow runs", value: String(opt.evaluations), calc: "" }]} />
      <ChartFrame testid="opt-history" title="Evaluations" sub={`${mName(obj)} against ${vn.toLowerCase()}`} height={280}
        legend={[{ label: "Evaluations", color: SERIES[0], kind: "point" }]}
        data={[{ x: opt.history.map((h: Json) => h.x[variable]), y: opt.history.map((h: Json) => mVal(obj, h[obj])), mode: "markers", name: "Evaluations", marker: { color: SERIES[0] } }]}
        layout={{ xaxis: { title: axis(vName(variable)) }, yaxis: { title: mAxis(obj) } }} />
      <ResultTable title="History" rows={opt.history} csvName="optimisation_history" sel={(h) => h.x[variable] === opt.best.x[variable]}
        cols={[{ key: "n", label: "Run", get: (_h, i) => String(i + 1), text: true }, { key: "x", label: vn, unit: vu === "mm" ? "mm" : "-", nd: 4, get: (h) => h.x[variable] },
          { key: "o", label: mName(obj), unit: METRIC[obj]?.unit ?? "-", nd: 4, get: (h) => mVal(obj, h[obj]) ?? "–" },
          { key: "f", label: "Min. oil film", unit: "µm", nd: 1, get: (h) => h.min_film_um ?? "–" }]} />
    </>;
  };
  const traces = [study, sens, opt].filter((x) => x?.trace);
  const right = () => <>{err && <KNote kind="err">{err}</KNote>}{tab === "sens" ? sensitivity() : tab === "opt" ? optimise() : param()}
    <KNote>Parametric studies, sensitivity analysis and constrained optimisation with the full workflow in the loop (fast level: coarser bearing tables,
      damped modes and Level I stability). Each evaluation takes a few seconds.</KNote></>;
  return (
    <KitPage id="optimize">
      <PageHeader crumb={["Test"]} title="Optimisation" help="optimize" tabs={tabs} tab={tab} onTab={setTab}
        runLabel={act[tab]?.[0] ?? null} onRun={() => act[tab]?.[1]()} />
      <CheckBar items={checks} empty="The constraint of an optimisation is checked here once it has run; studies have no checks of their own." />
      {tab === "how" ? <div className="kscroll content-06">{traces.length ? traces.map((x, i) => <Trace key={i} trace={x.trace} />)
        : <p className="muted">Run a study, a sensitivity or an optimisation to see how it is calculated.</p>}</div>
        : <SplitLayout page="optimize" left={inputs} right={right()} />}
    </KitPage>
  );
}

// ------------------------------------------------------------------ Verify
const tidy = (s: string) => String(s ?? "").replace(/degC/g, "°C").replace(/<=/g, "≤").replace(/>=/g, "≥");

/** Verification: every check grouped by module page, groups with failures / attention first and open; a link to each page. */
export function VerificationPage(c: Ctx & { open?: (id: string) => void }) {
  const r = c.results;
  const [filter, setFilter] = useState<string>("all");
  const [q, setQ] = useState("");
  const [shown, setShown] = useState<Record<string, boolean>>({});
  const [full, setFull] = useState<Record<string, boolean>>({});
  const tabs = [{ id: "modules", label: "Checks by module" }, { id: "basis", label: "Criteria basis" }];
  const [tab, setTab] = usePageTab("verify", tabs);
  const all: Json[] = r?.checklist?.items ?? [];
  const groups = useMemo(() => {
    const by = new Map<string, Json[]>();
    for (const i of all) { const k = pageForCheck(i.module) ?? "general"; by.set(k, [...(by.get(k) ?? []), i]); }
    const pos = (k: string) => { const n = MODULES.findIndex((m) => m.id === k); return n < 0 ? 999 : n; };
    return [...by.entries()].map(([id, items]) => ({ id, label: MODULES.find((m) => m.id === id)?.label ?? "General", items, n: counts(items) }))
      .sort((a, b) => (b.n.fail - a.n.fail) || (b.n.attention - a.n.attention) || pos(a.id) - pos(b.id));
  }, [all]);
  const header = <PageHeader crumb={["Output"]} title="Verification" help="verify" tabs={tabs.map((t) => (t.id === "modules" && groups.length ? { ...t, n: groups.length } : t))} tab={tab} onTab={setTab} />;
  if (!r) return <KitPage id="verify">{header}<CheckBar items={[]} /><div className="kscroll">
    {c.running ? <Skeleton caption="Running the analysis · every module's checks" /> : <EmptyState text="This page lists every check of every module against the acceptance criteria, grouped by page, once the analysis has run." />}</div></KitPage>;
  const n = r.checklist.counts;
  const needle = q.trim().toLowerCase();
  const match = (i: Json) => (filter === "all" || i.status === filter) &&
    (!needle || [i.check, i.category, i.criterion, i.reference, i.note].some((t) => String(t ?? "").toLowerCase().includes(needle)));
  const isOpen = (g: { id: string; n: ReturnType<typeof counts> }) => shown[g.id] ?? (g.n.fail + g.n.attention > 0 || filter !== "all" || !!needle);
  const visible = groups.map((g) => ({ ...g, rows: g.items.filter(match) })).filter((g) => g.rows.length);
  const cols: Col[] = [
    { key: "c", label: "Check", text: true, cls: () => "wrapc", get: (i) => <>{tidy(i.check)}{i.note && <span className="kmini">{tidy(i.note)}</span>}</>, csv: (i) => tidy(i.check) },
    { key: "v", label: "Value", text: true, get: (i) => tidy(i.value) },
    { key: "l", label: "Limit", text: true, get: (i) => tidy(i.criterion) },
    { key: "r", label: "Reference", text: true, cls: () => "mut", get: (i) => i.reference ?? "–" },
  ];
  const cnt = (x: ReturnType<typeof counts>) => <span className="cnt">{x.fail > 0 && <span className="f">× {x.fail} </span>}{x.attention > 0 && <span className="a">▲ {x.attention} </span>}
    {x.review > 0 && <span>? {x.review} </span>}<span className="p">✓ {x.pass}</span></span>;

  const inputs = (
    <InputsPanel page="verify" title="Filter">
      <Fold id="filter" title="Show" help="c1-ver-filter" meta={<span>{visible.reduce((a, g) => a + g.rows.length, 0)} of {all.length}</span>}>
        <Field label="Status" value={filter} options={[["all", `All ${all.length}`], ["fail", `Fail ${n.fail}`], ["attention", `Attention ${n.attention}`],
          ["review", `Review ${n.review}`], ["pass", `Pass ${n.pass}`]]} onChange={(v) => setFilter(String(v))} />
        <Field label="Text" value={q} kind="text" wide placeholder="check, limit, reference…" onChange={(v) => setQ(String(v))} />
        <KActs><button className="kbtn" onClick={() => setShown(Object.fromEntries(groups.map((g) => [g.id, true])))}>EXPAND ALL</button>
          <button className="kbtn" onClick={() => setShown(Object.fromEntries(groups.map((g) => [g.id, false])))}>COLLAPSE ALL</button>
          {(filter !== "all" || q) && <button className="klnk" onClick={() => { setFilter("all"); setQ(""); }}>Clear the filter</button>}</KActs>
      </Fold>
      <Fold id="groups" title="Pages" help="c1-ver-groups" meta={<span>{groups.length}</span>}>
        <ul className="kc1-glist">{groups.map((g) => <li key={g.id}>
          <button className="klnk" onClick={() => { setShown({ ...shown, [g.id]: true }); setTab("modules"); setTimeout(() => document.getElementById(`ver-${g.id}`)?.scrollIntoView({ block: "start" }), 50); }}>{g.label}</button>
          {cnt(g.n)}</li>)}</ul>
      </Fold>
    </InputsPanel>
  );
  const byModule = () => <>
    <KpiStrip items={[{ label: "Fail", value: String(n.fail), state: n.fail ? "fail" : "ok", calc: "" }, { label: "Attention", value: String(n.attention), state: n.attention ? "att" : undefined, calc: "" },
      { label: "For review", value: String(n.review), sub: "outside the software's scope", calc: "" }, { label: "Pass", value: String(n.pass), state: "ok", calc: "" },
      { label: "Checks", value: String(all.length), sub: `${groups.length} pages`, calc: "" }]} />
    {!visible.length && <KNote>No checks match the filter.</KNote>}
    {visible.map((g) => {
      const o = isOpen(g);
      const tone = g.n.fail ? "fail" : g.n.attention ? "attention" : "";
      const issues = g.rows.filter((i: Json) => i.status === "fail" || i.status === "attention");
      const trim = filter === "all" && !needle && !full[g.id] && issues.length > 0 && issues.length < g.rows.length;
      const toggle = () => setShown({ ...shown, [g.id]: !o });
      const tools = <>{cnt(g.n)}
        {c.open && g.id !== "general" && <button className="kbtn" onClick={(e) => { e.stopPropagation(); c.open!(g.id); }}>OPEN {g.label.toUpperCase()} ›</button>}
        <button className="kbtn" aria-expanded={o} onClick={(e) => { e.stopPropagation(); toggle(); }}>{o ? "HIDE" : "SHOW"}</button></>;
      const sub = g.rows.length === g.items.length ? `${g.items.length} checks` : `${g.rows.length} of ${g.items.length} checks`;
      return <div key={g.id} id={`ver-${g.id}`} className={`kc1-grp ${tone}`} data-testid={`verify-group-${g.id}`}>
        {o ? <ResultTable title={g.label} sub={sub} rows={trim ? issues : g.rows} cols={cols} mark={(i) => markOf(i.status)} tools={tools} csvName={`checks_${g.id}`}
          foot={trim ? <button className="klnk" onClick={() => setFull({ ...full, [g.id]: true })}>Show all {g.rows.length} checks (incl. {g.rows.length - issues.length} pass / review)</button> : undefined} />
          : <section className="ktw"><div className="tb" role="button" tabIndex={0} onClick={toggle} onKeyDown={(e) => e.key === "Enter" && toggle()}>
            <h3>{g.label}</h3><small>{sub}</small><span className="grow" />{tools}</div></section>}
      </div>;
    })}
  </>;
  const basis = () => <div className="kscroll">
    <Panel title="Criteria basis" sub="version-controlled acceptance criteria">
      <p style={{ margin: "0 0 6px" }}>{r.checklist.criteria_edition}</p>
      {r.checklist.disclaimer && <p className="muted" style={{ margin: "0 0 6px" }}>{tidy(r.checklist.disclaimer)}</p>}
      <p className="muted" style={{ margin: 0, fontSize: 11.5 }}>“Review” items are outside the software's scope and need qualified engineering review. Acceptance criteria are edited on Basis (Acceptance criteria tab).</p>
      <KActs><button className="kbtn" onClick={() => c.open?.("project")}>OPEN BASIS ›</button></KActs>
    </Panel>
    <div className="content-06"><Disclaimer /></div>
  </div>;
  return (
    <KitPage id="verify">
      {header}
      <CheckBar items={all} onShow={(i) => { setTab("modules"); setFilter(i.status); const k = pageForCheck(i.module) ?? "general"; setShown({ ...shown, [k]: true });
        setTimeout(() => document.getElementById(`ver-${k}`)?.scrollIntoView({ block: "start" }), 50); return true; }} />
      {tab === "basis" ? basis() : <SplitLayout page="verify" left={inputs} right={byModule()} />}
    </KitPage>
  );
}
