// 0.6.2: the stage-by-stage workflow – stage bar with states, scope switcher (bundle › section › case), Back / Next,
// the provisional banner and the "Fix machine" decision. The Drawings page (0.6.3 geometry) is in pages/drawings.tsx.
import { useState } from "react";
import { api, fmt, type Json } from "./api";
import { GROUPS, MODULES } from "./modules";
import { useRunAllHeld, nextTab } from "./pages/allcases";
import { bookChecks, hasCompleteCase, importAttention } from "./pages/casebook";
import { checksFor, counts, type Ctx } from "./pages/common";
import { machineFingerprint, machineState } from "./pages/fingerprint";

export const STAGES = GROUPS.filter((g) => g.n);
/** Module pages in workflow order (Back / Next follow it across the stage borders). */
export const FLOW = MODULES.filter((m) => STAGES.some((s) => s.id === m.group)).map((m) => m.id);
const modsOf = (stage: string) => MODULES.filter((m) => m.group === stage);
export const stageOfPage = (page: string) => STAGES.find((s) => s.id === MODULES.find((m) => m.id === page)?.group);
/** Pages that belong to a stage but are a tab of a page of another stage. */
const EXTRA: Record<string, { label: string; page: string; tab: string }[]> = {
  performance: [{ label: "Curves of all cases", page: "allcases", tab: "curves" }],
};
export const openExtra = (x: { page: string; tab: string }, open: (id: string) => void) => { if (x.page === "allcases") nextTab.allcases = x.tab; open(x.page); };

export type StageState = "todo" | "done" | "attention" | "outdated" | "provisional";
export const STATE_WORD: Record<StageState, string> = { todo: "Not started", done: "Done", attention: "Needs attention", outdated: "Out of date", provisional: "Provisional" };
export const STATE_ICON: Record<StageState, string> = { todo: "○", done: "✓", attention: "!", outdated: "↻", provisional: "≈" };
export type StageInfo = { state: StageState; note: string; page: string };

const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;

/** State of every stage from the project, the results and the run of all cases held in memory. */
export function useStages(project: Json, results: Json, stale: boolean): Record<string, StageInfo> {
  return stagesOf(project, results, stale, useRunAllHeld(project));
}
/** The same without a hook: `ra` is the run of all cases held (pages/allcases runAllHeld). */
export function stagesOf(project: Json, results: Json, stale: boolean, ra: { res: Json; outdated: boolean }): Record<string, StageInfo> {
  const out: Record<string, StageInfo> = {};
  const book = project?.case_book;
  const hasBook = (book?.bundles?.length ?? 0) > 0;
  const bundleMode = hasBook && !!book.bundle_analysis;
  const ms = machineState(project);
  const first = (stage: string) => modsOf(stage)[0]?.id ?? "dashboard";

  // ① Requirements
  {
    const complete = hasBook ? hasCompleteCase(book) : (project?.cases?.length ?? 0) > 0;
    const bad = bookChecks(book).filter((k) => k.status === "fail" || k.status === "attention").length + importAttention();
    out.requirements = !complete
      ? { state: bad ? "attention" : "todo", note: hasBook ? "No case of the case book is complete yet" : "Import a datasheet or enter the cases", page: hasBook ? "cases" : "import" }
      : bad ? { state: "attention", note: `${plural(bad, "check")} of the cases need attention`, page: hasBook ? "cases" : "gas" }
        : { state: "done", note: hasBook ? "The case book has complete cases" : "Operating cases entered", page: first("requirements") };
  }
  // ② Case screening
  {
    const fails = ra.res ? (ra.res.checks ?? []).filter((k: Json) => k.status === "fail").length : 0;
    out.screening = !hasBook ? { state: "todo", note: "Needs a case book (import a datasheet)", page: "allcases" }
      : ra.res ? (fails ? { state: "attention", note: `${plural(fails, "case check")} fail`, page: "allcases" } : { state: "done", note: "Every case run", page: "allcases" })
        : ra.outdated ? { state: "outdated", note: "The cases changed since the last run of all cases", page: "allcases" }
          : { state: "todo", note: "Run all cases", page: "allcases" };
  }
  // per-stage check counts (the sidebar dots)
  const fromChecks = (stage: string, provisional: boolean): StageInfo => {
    const mods = modsOf(stage);
    const keys = mods.flatMap((m) => m.checks.filter((k) => k !== "*"));
    const items = keys.length ? checksFor(results, keys) : [];
    const n = counts(items);
    const worst = mods.find((m) => m.checks.length && !m.checks.includes("*") && counts(checksFor(results, m.checks)).fail)
      ?? mods.find((m) => m.checks.length && !m.checks.includes("*") && counts(checksFor(results, m.checks)).attention);
    const tally = n.total ? [n.fail ? `${n.fail} fail` : "", n.attention ? `${n.attention} need attention` : "", `${n.pass} pass`].filter(Boolean).join(" · ") : "";
    if (!results) return { state: "todo", note: "Run the analysis (Run all)", page: mods[0].id };
    if (stale) return { state: "outdated", note: "Inputs changed since the last run: press Run all", page: mods[0].id };
    if (provisional) return { state: "provisional", note: `Machine not fixed: results are provisional${tally ? ` (${tally})` : ""}`, page: "compressor" };
    if (n.fail || n.attention) return { state: "attention", note: tally, page: worst?.id ?? mods[0].id };
    return { state: "done", note: tally || "Results available", page: mods[0].id };
  };
  // ③ Machine
  if (hasBook) {
    out.machine = ms === "fixed" ? { state: "done", note: "Machine fixed", page: "compressor" }
      : ms === "outdated" ? { state: "outdated", note: "The machine was fixed with other inputs – check and fix it again", page: "compressor" }
        : { state: "todo", note: bundleMode ? "Check the machine and fix it" : "Pick the bundle and section in the top bar, then fix the machine", page: bundleMode ? "compressor" : "cases" };
  } else out.machine = fromChecks("machine", false);
  const prov = bundleMode && ms !== "fixed";
  out.performance = !hasBook ? fromChecks("performance", false)
    : ra.res ? { state: prov ? "provisional" : "done", note: prov ? "Machine not fixed: curves are provisional" : "Curves and datasheet of every case", page: "datasheet" }
      : { state: ra.outdated ? "outdated" : "todo", note: "Run all cases for the curves and the datasheet", page: "datasheet" };
  for (const s of ["mechanical", "rotordynamics", "auxiliaries", "report"]) out[s] = fromChecks(s, prov);
  // ⑧ Drawings: the geometry model (0.6.3) and the drawing set (0.6.4)
  {
    const gc: Json[] = results?.geometry?.checks ?? [];
    const gf = gc.filter((k) => k.status === "fail").length, ga = gc.filter((k) => k.status === "attention").length;
    out.drawings = !results ? { state: "todo", note: "Run the analysis (Run all) to build the geometry model", page: "drawings" }
      : stale ? { state: "outdated", note: "Inputs changed since the last run: press Run all", page: "drawings" }
        : !results.geometry ? { state: "todo", note: "Press Run all to build the geometry model", page: "drawings" }
          : prov ? { state: "provisional", note: `Machine not fixed: the geometry is provisional${gf || ga ? ` (${[gf ? `${gf} fail` : "", ga ? `${ga} need attention` : ""].filter(Boolean).join(" · ")})` : ""}`, page: "drawings" }
            : gf || ga ? { state: "attention", note: [gf ? `${gf} fail` : "", ga ? `${ga} need attention` : ""].filter(Boolean).join(" · ") + " (geometry checks)", page: "drawings" }
              : { state: "done", note: "Geometry model and drawings ready: DXF, DWG and PDF in the Drawings tab", page: "drawings" };
  }
  return out;
}

/** The next step: the first stage not started or out of date, else the first that needs attention or is provisional. */
export function nextStep(stages: Record<string, StageInfo>): { stage: (typeof STAGES)[number]; info: StageInfo } | null {
  const open = STAGES.filter((g) => stages[g.id]);
  const s = open.find((g) => ["todo", "outdated"].includes(stages[g.id].state)) ?? open.find((g) => stages[g.id].state !== "done");
  return s ? { stage: s, info: stages[s.id] } : null;
}
const label = (id: string) => MODULES.find((m) => m.id === id)?.label ?? id;

function StateWord({ state }: { state: StageState }) {
  return <span className={`wf-s ${state}`}><i aria-hidden="true">{STATE_ICON[state]}</i>{STATE_WORD[state]}</span>;
}

/** Compact stage bar under the top bar: one button per stage with its state as a word and an icon. Never wraps. */
export function StageBar({ stages, page, open }: { stages: Record<string, StageInfo>; page: string; open: (id: string) => void }) {
  const cur = stageOfPage(page)?.id;
  return (
    <nav className="wf-bar" aria-label="Workflow stages" data-testid="stage-bar">
      {STAGES.map((g, i) => { const st = stages[g.id]?.state ?? "todo"; return (
        <span key={g.id} className="wf-item">{i > 0 && <span className="wf-sep" aria-hidden="true">›</span>}
          <button className={`wf-st ${st} ${cur === g.id ? "on" : ""}`} aria-current={cur === g.id ? "step" : undefined}
            title={`${g.n} ${g.label}: ${STATE_WORD[st]}${stages[g.id]?.note ? ` – ${stages[g.id].note}` : ""}`} onClick={() => open(modsOf(g.id)[0].id)}>
            <span className="wf-n">{g.n}</span>{g.label}<StateWord state={st} /></button></span>); })}
    </nav>
  );
}

/** Back / Next at the foot of a stage page: the previous and next page in the workflow order. */
export function StageFoot({ page, open }: { page: string; open: (id: string) => void }) {
  const i = FLOW.indexOf(page);
  if (i < 0) return null;
  const st = stageOfPage(page)!;
  const prev = FLOW[i - 1], next = FLOW[i + 1];
  const tag = (id: string) => { const s = stageOfPage(id)!; return s.id === st.id ? label(id) : `${s.n} ${s.label} – ${label(id)}`; };
  const inStage = modsOf(st.id);
  return (
    <nav className="wf-foot" aria-label="Workflow navigation">
      {prev ? <button className="btn" onClick={() => open(prev)}>‹ Back: {tag(prev)}</button> : <span />}
      <span className="wf-where muted">{st.n} {st.label} · page {inStage.findIndex((m) => m.id === page) + 1} of {inStage.length}
        {(EXTRA[st.id] ?? []).map((x) => <button key={x.label} className="chip wf-extra" onClick={() => openExtra(x, open)}>{x.label} ›</button>)}</span>
      {next ? <button className="btn primary" onClick={() => open(next)}>Next: {tag(next)} ›</button> : <span />}
    </nav>
  );
}

/** Pages whose results depend on the machine: shown as provisional while it is not fixed. */
export const PROVISIONAL_STAGES = ["mechanical", "rotordynamics", "report"];
export function ProvisionalBanner({ project, open }: { project: Json; open: (id: string) => void }) {
  if (!project?.case_book?.bundle_analysis) return null;
  const ms = machineState(project);
  if (ms === "fixed" || ms === "none") return null;
  return (
    <div className="wf-banner" role="status" data-testid="provisional-banner">
      <span className="wf-s provisional"><i aria-hidden="true">≈</i>Provisional</span>
      <span>{ms === "outdated" ? "Provisional – the machine was fixed with other inputs. Results use the current machine; fix it again in ③ Machine."
        : "Provisional – machine not fixed. Results use the current machine; fix it in ③ Machine."}</span>
      <button className="btn" onClick={() => open("compressor")}>Open ③ Machine</button>
    </div>
  );
}

/** 0.6.5: overhung and integrally geared machines – the rotor, bearing and mechanical analysis still uses the between-bearing model. */
export const ANALYSIS_NOTE_STAGES = ["mechanical", "rotordynamics"];
export function AnalysisBanner({ results }: { results: Json }) {
  const note: string | undefined = results?.geometry?.analysis_note;
  if (!note) return null;
  return (
    <div className="wf-banner geo-analysis" role="status" data-testid="analysis-banner">
      <span className="wf-s attention"><i aria-hidden="true">!</i>Attention</span>
      <span><b>Analysis: between-bearing methods – not valid for this machine type.</b> {note}</span>
    </div>
  );
}

/** Bundle › Section › Case in the top bar (projects with a case book). Changing the bundle or section hands it to the analysis and runs it. */
export function ScopeSwitcher({ project, setProject, run, caseIdx, setCaseIdx, caseNames }: { project: Json; setProject: (p: Json) => void;
  run: (p: Json) => Promise<void>; caseIdx: number; setCaseIdx: (n: number) => void; caseNames: string[] }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const book = project.case_book;
  const on = !!book.bundle_analysis;
  const bi = Math.min(book.active_bundle ?? 0, book.bundles.length - 1);
  const b = book.bundles[bi];
  const si = Math.min(book.active_section ?? 0, b.section_names.length - 1);
  const apply = async (nb: number, ns: number) => {
    setBusy(true); setErr("");
    try {
      const r = await api.casebookApply(project, nb, ns);
      const p = { ...r.project, case_book: { ...r.project.case_book, active_case: 0 } };
      setProject(p); setCaseIdx(0); run(p);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const ci = Math.min(caseIdx, Math.max(0, caseNames.length - 1));
  return (
    <span className="scope" data-testid="scope">
      <label className="small muted">Bundle{" "}
        <select className="inp" value={on ? bi : ""} disabled={busy} aria-label="Bundle" onChange={(e) => apply(Number(e.target.value), 0)}>
          {!on && <option value="" disabled>Pick…</option>}
          {book.bundles.map((x: Json, i: number) => <option key={i} value={i}>{x.name}</option>)}</select></label>
      <span className="scope-sep" aria-hidden="true">›</span>
      <label className="small muted">Section{" "}
        <select className="inp" value={on ? si : ""} disabled={busy || !on} aria-label="Section" onChange={(e) => apply(bi, Number(e.target.value))}>
          {!on && <option value="" disabled>–</option>}
          {b.section_names.map((n: string, i: number) => <option key={i} value={i}>{n}</option>)}</select></label>
      <span className="scope-sep" aria-hidden="true">›</span>
      <label className="small muted">Case{" "}
        <select className="inp" value={ci} disabled={busy || !caseNames.length} aria-label="Operating case"
          onChange={(e) => { const i = Number(e.target.value); setCaseIdx(i); if (on) setProject({ ...project, case_book: { ...book, active_case: i } }); }}>
          {caseNames.map((n, i) => <option key={i} value={i}>{n}</option>)}</select></label>
      {busy && <span className="muted small"><span className="spin" />Applying…</span>}
      {err && <span className="status fail small" title={err}>Not applied: {err.slice(0, 80)}</span>}
    </span>
  );
}

/** "Machine of <bundle>": configuration, impellers per section, speed and where it came from, ψ per section, the construction checks,
 *  and the decision: Fix machine / Unfix. */
export function FixMachineCard({ c, onEdit }: { c: Ctx; onEdit?: () => void }) {
  const book = c.project?.case_book;
  if (!book?.bundle_analysis || !book.bundles?.length) return null;
  const bi = Math.min(book.active_bundle ?? 0, book.bundles.length - 1);
  const b = book.bundles[bi];
  const ms = machineState(c.project, bi);
  const r = c.results;
  const bu = r?.bundle?.index === bi ? r.bundle : null;
  const sz = r?.sizing;
  const ready = !!bu && !c.stale;
  const setB = (patch: Json) => c.setProject({ ...c.project, case_book: { ...book, bundles: book.bundles.map((x: Json, i: number) => (i === bi ? { ...x, ...patch } : x)) } });
  const fix = () => setB({ machine_fixed: true, fixed_inputs: machineFingerprint(c.project, bi) });
  const unfix = () => setB({ machine_fixed: false, fixed_inputs: "" });
  const st: StageState = ms === "fixed" ? "done" : ms === "outdated" ? "outdated" : "todo";
  const checks: Json[] = bu?.checks ?? [];
  const order: Record<string, number> = { fail: 0, attention: 1, review: 2, pass: 3 };
  return (
    <div className="card wf-machine" data-testid="fix-machine">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h3 style={{ margin: 0 }}>Machine of {b.name}</h3>
        <span className={`wf-s ${st}`}><i aria-hidden="true">{STATE_ICON[st]}</i>{ms === "fixed" ? "Fixed" : ms === "outdated" ? "Out of date" : "Not fixed"}</span>
      </div>
      {ms === "outdated" && <div className="wf-banner out">The machine was fixed with other inputs – check and fix it again.</div>}
      {!bu ? <p className="muted">Press Run all to build the machine of {b.name} from the current inputs.</p> : <>
        {c.stale && <p className="status attention">The inputs changed since the last run: press Run all before fixing the machine.</p>}
        <dl className="wf-dl">
          <dt>Configuration</dt><dd>{sz.configuration}</dd>
          <dt>Machine</dt><dd>{bu.mode === "vendor" ? "Vendor machine, rated" : "CentriForge design"} on {bu.design_case}</dd>
          <dt>Impellers per section</dt><dd>{bu.fit.map((f: Json) => `${f.section}: ${f.impellers}`).join(" · ")} <span className="muted">({bu.how})</span></dd>
          <dt>Speed</dt><dd>{fmt(sz.speed_rpm, 0)} rpm <span className="muted">from {bu.speed_from}</span> · impeller diameter {fmt(sz.impeller_diameter_m * 1e3, 0)} mm · tip speed {fmt(sz.tip_speed_m_s, 0)} m/s</dd>
        </dl>
        <div className="scroll"><table className="t">
          <thead><tr><th>Section</th><th className="n">Impellers</th><th className="n">Head<span className="u">kJ/kg</span></th><th className="n">Head coefficient ψ</th><th>Fit</th></tr></thead>
          <tbody>{bu.fit.map((f: Json) => <tr key={f.section} className={f.fits ? "" : "attention"}><td>{f.section}</td><td className="n">{f.impellers}</td>
            <td className="n">{fmt(f.head_kj_kg, 1)}</td><td className="n">{fmt(f.psi, 3)}</td>
            <td><span className={`status ${f.fits ? "pass" : "attention"}`}>{f.fits ? "Fits (0.30–0.70)" : "Outside 0.30–0.70"}</span></td></tr>)}</tbody></table></div>
        <h4 className="mc-h4">Checks against the datasheet</h4>
        {checks.length ? <div className="scroll"><table className="t">
          <thead><tr><th>Item</th><th>Check</th><th>Result</th></tr></thead>
          <tbody>{[...checks].sort((a, x) => (order[a.status] ?? 9) - (order[x.status] ?? 9)).map((k, i) => <tr key={i} className={k.status}><td>{k.item}</td><td>{k.text}</td>
            <td><span className={`status ${k.status}`}>{({ pass: "Pass", fail: "Fail", attention: "Attention" } as Record<string, string>)[k.status] ?? k.status}</span></td></tr>)}</tbody>
        </table></div> : <p className="muted small">No construction data to check against (critical speeds, casing capacity, settle-out pressure).</p>}
      </>}
      <div className="row" style={{ marginTop: 12, marginBottom: 0 }}>
        {ms !== "fixed" && <button className="btn primary" disabled={!ready} onClick={fix} title={ready ? "" : "Run all first"}>{ms === "outdated" ? "Fix machine again" : "Fix machine"}</button>}
        {ms !== "open" && <button className="btn" onClick={unfix}>Unfix</button>}
        {onEdit && <button className="btn" onClick={onEdit}>Edit the machine</button>}
        <span className="muted small">{ms === "fixed" ? "The later stages use this machine. Unfix it to change it." :
          "Fixing records the inputs the machine was chosen with; later stages are provisional until then. Changing those inputs marks it out of date."}</span>
      </div>
    </div>
  );
}

/** Stage view for the dashboard: every stage with its state and the next step of the active bundle. */
export function StageOverview({ stages, open, project }: { stages: Record<string, StageInfo>; open: (id: string) => void; project: Json }) {
  const nx = nextStep(stages);
  const book = project?.case_book;
  return (
    <div className="card wf-over" data-testid="stage-overview">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h3 style={{ margin: 0 }}>Workflow{book?.bundles?.length ? ` · ${book.bundles[Math.min(book.active_bundle ?? 0, book.bundles.length - 1)].name}` : ""}</h3>
        {nx ? <button className="btn primary" onClick={() => open(nx.info.page)}>Next: {nx.stage.n} {nx.stage.label} – {label(nx.info.page)} ›</button>
          : <span className="wf-s done"><i aria-hidden="true">✓</i>Every stage done</span>}
      </div>
      {nx && <p className="small" style={{ margin: "6px 0 10px" }}>{nx.info.note}.</p>}
      <ol className="wf-list">{STAGES.map((g) => { const s = stages[g.id]; return (
        <li key={g.id} className={s.state}><button onClick={() => open(s.page)}><span className="wf-n">{g.n}</span><b>{g.label}</b></button>
          <StateWord state={s.state} /><span className="muted small">{s.note}</span></li>); })}</ol>
      {(book?.bundles?.length ?? 0) > 1 && <p className="muted small">Machine of each bundle: {book.bundles.map((b: Json, i: number) => {
        const m = machineState(project, i); return `${b.name} ${m === "fixed" ? "fixed" : m === "outdated" ? "out of date" : "not fixed"}`; }).join(" · ")}.</p>}
    </div>
  );
}
