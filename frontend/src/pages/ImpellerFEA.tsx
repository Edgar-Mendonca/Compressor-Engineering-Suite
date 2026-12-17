import { useEffect, useRef, useState } from "react";
import { fmt, type Json } from "../api";
import { Register } from "../components/Calc";
import { MODULES } from "../modules";
import { checksFor } from "./common";
import { FeaExplorer, Viewer, type View } from "../components/Fea3D";
import { safeName, saveBlob, saveFrom, toast } from "../files";
import { CheckBar, EmptyState, Field, Fold, foldMeta, InputsPanel, KitPage, KpiStrip, markOf, PageHeader, Panel, ResultTable, Seg, Skeleton, SplitLayout,
  usePageTab, type KItem } from "../kit/kit";
import type { Ctx } from "./common";
import { ImpellerFEA } from "./impeller";
import { Chart, ChecksTable, HowTab, ncol, nz, pc, tcol } from "./kc2";

// Impeller FEA validation (0.7.3 page kit): a step-by-step report in the order of a vendor 3D FEA report
// (inputs, model, validation, results, bore contact, overspeed, acceptance, all impellers, export).

const MEANING: Record<string, string> = {
  von_mises_mpa: "von Mises equivalent stress — compare with yield; the hottest spot is where the wheel would yield first.",
  hoop_mpa: "Hoop (tangential) stress — drives bore growth, burst margin and the loss of shrink-fit contact.",
};
const VIEWS: [View["cam"], string][] = [["sector", "Sector close-up"], ["front", "Front (eye side)"], ["back", "Back (disk side)"]];
const st = (ok: boolean): KItem["state"] => (ok ? "ok" : "fail");
const pf = (ok: boolean) => (ok ? "pass" : "fail");
/** Number without a "-0" sign for values that round to zero. */
const fz = (v: number, nd = 1) => nz(fmt(v, nd));
const MODULE = MODULES.find((m) => m.id === "impfea")!;
/** Results of solved impellers, kept while the app is open so a revisit does not solve again. */
const CACHE = new Map<string, Json>();
/** Datum Mesh results (0.7.9), kept like CACHE. */
const MCACHE = new Map<string, Json>();
type Solver = "centriforge" | "datum_mesh" | "both";
const SOLVERS: [Solver, string][] = [["centriforge", "CentriForge"], ["datum_mesh", "Datum Mesh"], ["both", "Both"]];
const SOLVER_NAME: Record<Solver, string> = { centriforge: "CentriForge", datum_mesh: "Datum Mesh", both: "both solvers" };
/** The acceptance rows judged by the chosen solver (as mesh_link.with_solver on the server): Datum Mesh's value where it
 * gives one (ours elsewhere), or both (a row passes only when every solver with a value passes it). */
export function judged(rows: Json[], solver: Solver): Json[] {
  return rows.map((a) => {
    const sm = a.status_datum_mesh;
    if (solver === "datum_mesh" && sm) return { ...a, status: sm, judged_by: "Datum Mesh" };
    if (solver === "both" && sm) return { ...a, status: sm === "pass" && a.status_centriforge === "pass" ? "pass" : "fail", judged_by: "both" };
    return { ...a, status: a.status_centriforge ?? a.status, judged_by: "CentriForge" };
  });
}
const Note = ({ children }: { children: React.ReactNode }) => <p className="muted" style={{ margin: 0, fontSize: 11.5, lineHeight: 1.45 }}>{children}</p>;

/** Meridional projection of the FE nodes with the restraints and loads drawn on. */
function ModelSketch({ r }: { r: Json }) {
  const N: number[][] = r.mesh.nodes_mm;
  const P = N.map(([x, y, z]) => [Math.hypot(x, y), z]);
  const rb = r.mesh.r_bore_mm, rt = r.mesh.r_tip_mm, zmax = Math.max(...P.map((p) => p[1]));
  const W = rt * 1.25, H = zmax * 1.35, pad = rt * 0.08;
  const bore = P.filter((p) => Math.abs(p[0] - rb) < 0.05);
  const X = (q: number) => q, Y = (q: number) => zmax - q;
  return (
    <svg viewBox={`${-pad} ${-pad} ${W + pad} ${H + pad}`} style={{ width: "100%", maxHeight: 340, background: "var(--panel)" }} role="img" aria-label="Model restraints and loads">
      {P.map((p, i) => <circle key={i} cx={X(p[0])} cy={Y(p[1])} r={rt / 260} fill="var(--c1)" opacity={0.55} />)}
      {[0, 1, 2].map((k) => <path key={k} d={`M${rb + k * rt * 0.02} ${Y(0)} l${-rt * 0.012} ${rt * 0.03} h${rt * 0.024} z`} fill="var(--err-fg)" />)}
      <text x={rb} y={Y(0) + rt * 0.07} fontSize={rt * 0.035} fill="var(--err-fg)">axial restraint (bore ring, back face)</text>
      {bore.filter((_, i) => i % Math.max(1, Math.floor(bore.length / 6)) === 0).map((p, i) =>
        <path key={i} d={`M${rb - rt * 0.07} ${Y(p[1])} h${rt * 0.06}`} stroke="var(--c2)" strokeWidth={rt / 200} markerEnd="url(#ar)" />)}
      <text x={rb - rt * 0.07} y={Y(zmax * 0.5)} fontSize={rt * 0.035} fill="var(--c2)" textAnchor="end">fit pressure</text>
      <path d={`M${rt * 0.98} ${Y(zmax * 0.25)} h${rt * 0.14}`} stroke="var(--c3)" strokeWidth={rt / 150} markerEnd="url(#ar)" />
      <text x={rt * 0.9} y={Y(zmax * 0.25) - rt * 0.03} fontSize={rt * 0.035} fill="var(--c3)">ω² r</text>
      <line x1={0} y1={Y(0) + rt * 0.1} x2={0} y2={-pad} stroke="var(--muted)" strokeDasharray="4 3" strokeWidth={rt / 400} />
      <text x={rt * 0.01} y={Y(0) + rt * 0.09} fontSize={rt * 0.03} fill="var(--muted)">axis</text>
      <defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0 L10 5 L0 10 z" fill="context-stroke" /></marker></defs>
    </svg>
  );
}

export function ImpellerFEAPage(c: Ctx) {
  const k = c.results?.casings?.[c.casing] ?? c.results?.casings?.[0];
  const [imp, setImp] = useState(0);
  const [opts, setOpts] = useState<Json>({ level: 2, interference_um_per_mm: 0, min_radial_interference_mm: 0, diffuser_vanes: 0, starts_per_year: 300 });
  const [r, setR] = useState<Json>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [t0, setT0] = useState(0);
  const [tick, setTick] = useState(0);
  const [caseName, setCaseName] = useState("MCS combined");
  const [field, setField] = useState("von_mises_mpa");
  const [rows, setRows] = useState<Json[]>([]);
  const [prog, setProg] = useState<[number, number] | null>(null);
  const req = useRef(0);
  // 0.7.9: Datum Mesh as a second solver (status of datum-mesh-cli, the chosen solver, its job and result)
  const [ms, setMs] = useState<Json>(null);
  const [solver, setSolver] = useState<Solver | null>(null);
  const [mres, setMres] = useState<Json>(null);
  const [mjob, setMjob] = useState<Json>(null);
  const [merr, setMerr] = useState("");
  const [opening, setOpening] = useState(false);
  const mreq = useRef(0);
  useEffect(() => { fetch("/api/datum/mesh").then((x) => (x.ok ? x.json() : null)).then(setMs).catch(() => setMs(null)); }, []);
  const sol: Solver = solver ?? (ms?.available ? "both" : "centriforge");
  const meshOn = sol !== "centriforge" && !!ms?.available;
  const checks = checksFor(c.results, MODULE.checks);
  const mOk = !!mres?.available && meshOn;
  const acc: Json[] = mOk ? judged(mres.acceptance, sol) : r?.acceptance ?? [];
  const fail = acc.filter((a) => a.status !== "pass").length;
  const tabs = [{ id: "results", label: "Results" }, { id: "model", label: "Model & validation" }, { id: "explorer", label: "Detailed explorer" },
    { id: "solver", label: "Solver comparison", n: mOk ? (mres.agree ? "agree" : `${mres.n_rows - mres.n_agree} differ`) : "" },
    { id: "all", label: "All impellers", n: rows.length || "" }, { id: "data", label: "Data used" },
    { id: "checks", label: "Checks", n: r ? (fail ? `${fail} fail` : acc.length) : checks.length || "" }, { id: "how", label: "How it is calculated" }, { id: "export", label: "Export" }];
  const [tab, setTab] = usePageTab("impfea", tabs);
  useEffect(() => { if (!busy && !prog) return; const t = setInterval(() => setTick(Date.now()), 500); return () => clearInterval(t); }, [busy, prog]);
  const imps: Json[] = k?.impellers?.impellers ?? [];
  const o = { ...opts, min_radial_interference_mm: opts.min_radial_interference_mm || undefined };
  const body = { project: c.project, casing: c.casing, impeller: imp, opts: o };
  const post = async (url: string, b: Json) => {
    const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) });
    if (!res.ok) throw new Error((await res.json()).detail ?? res.statusText);
    return res.json();
  };
  const run = async () => {
    const id = ++req.current;
    const key = JSON.stringify(body);
    const hit = CACHE.get(key);
    if (hit) { setR(hit); setErr(""); setBusy(false); return; }
    setBusy(true); setErr(""); setT0(Date.now());
    try { const x = await post("/api/fea3d", body); CACHE.set(key, x); if (id === req.current) setR(x); }
    catch (e) { if (id === req.current) setErr((e as Error).message); }
    finally { if (id === req.current) setBusy(false); }
  };
  const runMesh = async () => {
    const id = ++mreq.current;
    const key = JSON.stringify(body);
    const hit = MCACHE.get(key);
    if (hit) { setMres(hit); setMerr(""); return; }
    setMres(null); setMerr(""); setMjob({ state: "running", step: 0, steps: 0, message: "building the Datum Mesh models", elapsed: 0 });
    try {
      const { job } = await post("/api/fea3d/mesh", body);
      for (;;) {
        await new Promise((ok) => setTimeout(ok, 1000));
        if (id !== mreq.current) return;
        const res = await fetch(`/api/fea3d/mesh/${job}`);
        const g = await res.json();
        if (!res.ok) throw new Error(g.detail ?? res.statusText);
        if (id !== mreq.current) return;
        if (g.state === "done") { MCACHE.set(key, g.result); setMres(g.result); break; }
        if (g.state === "error") throw new Error(g.error);
        setMjob(g);
      }
    } catch (e) { if (id === mreq.current) setMerr((e as Error).message); }
    finally { if (id === mreq.current) setMjob(null); }
  };
  // Datum Mesh solves after ours, for the same impeller and options, when it is chosen and installed.
  useEffect(() => { mreq.current++; setMres(null); setMjob(null); setMerr(""); if (r && meshOn) void runMesh(); }, [r, meshOn]); // eslint-disable-line react-hooks/exhaustive-deps
  const openMesh = async () => {
    setOpening(true);
    try {
      const x = await post("/api/fea3d/mesh/open", body);
      const file = String(x.path ?? "").split(/[\\/]/).pop();
      toast(x.opened ? { text: "Opened in Datum Mesh", path: x.path } : { text: `Saved ${file} – open it in Datum Mesh`, path: x.path });
    } catch (e) { toast({ text: `Datum Mesh: ${(e as Error).message}`, error: true }); }
    finally { setOpening(false); }
  };
  // Solve on open (and after a new analysis or another impeller), so the page is never empty.
  useEffect(() => { setR(null); setRows([]); if (k) void run(); }, [c.results, c.casing, imp]); // eslint-disable-line react-hooks/exhaustive-deps
  const runAll = async () => {
    setErr(""); setRows([]); setT0(Date.now());
    const accu: Json[] = [];
    try {
      for (let i = 0; i < imps.length; i++) {
        setProg([i, imps.length]);
        accu.push(...(await post("/api/fea3d/batch", { project: c.project, casing: c.casing, impellers: [i], opts: o })).rows);
        setRows([...accu]);
      }
    } catch (e) { setErr((e as Error).message); } finally { setProg(null); }
  };
  const secs = Math.round((tick - t0) / 1000) || 0;
  const meshName = ["coarse", "medium", "fine"][opts.level - 1] ?? "";

  const settings = <Fold id="set" title="FEA settings" help="c2-fea-set" meta={<span>{meshName} mesh</span>}>
    <Field label="Impeller" value={String(imp)} options={imps.map((q, i) => [String(i), `Impeller ${q.index + 1} · D2 ${fmt(q.D2_mm, 0)} mm${q.vendor ? " · vendor data" : ""}`])} onChange={(v) => setImp(Number(v))} />
    <Field label="Mesh" value={String(opts.level)} options={[["1", "Coarse"], ["2", "Medium"], ["3", "Fine"]]} onChange={(v) => setOpts({ ...opts, level: Number(v) })} />
    <Field label="Shrink fit" value={opts.interference_um_per_mm} unit="µm/mm" nd={2} hint="Per mm of bore · 0 = automatic" range={[0, 10]} onChange={(v) => setOpts({ ...opts, interference_um_per_mm: Number(v) })} />
    <Field label="Min radial interference" value={opts.min_radial_interference_mm} unit="mm" nd={3} hint="0 = vendor value or automatic" range={[0, 2]} onChange={(v) => setOpts({ ...opts, min_radial_interference_mm: Number(v) })} />
    <Field label="Diffuser vanes" value={opts.diffuser_vanes} kind="int" unit="-" hint="0 = vaneless" range={[0, 60]} onChange={(v) => setOpts({ ...opts, diffuser_vanes: Number(v) })} />
    <Field label="Solver" value={sol} options={SOLVERS.map(([v, l]) => [v, v !== "centriforge" && !ms?.available ? `${l} (not installed)` : l] as [string, string])}
      hint={ms?.available ? `Datum Mesh ${ms.version ?? ""}: acceptance judged by ${SOLVER_NAME[sol]}` : "Datum Mesh not found: CentriForge only"}
      onChange={(v) => setSolver(v as Solver)} />
    <Field label="Starts per year" value={opts.starts_per_year} kind="int" unit="-" range={[0, 100000]} onChange={(v) => setOpts({ ...opts, starts_per_year: Number(v) })} />
    <div style={{ display: "flex", gap: 8, alignItems: "center", padding: "8px 0 2px" }}>
      <button className="kbtn pri" disabled={busy || !!prog || !k} onClick={run} data-testid="fea-solve">{busy ? `SOLVING… ${secs} S` : "SOLVE 3D FEA"}</button>
      <span className="muted" style={{ fontSize: 11 }}>{r ? `Impeller ${r.impeller} solved` : busy ? "10–30 s at the medium mesh" : ""}</span></div>
    <p>Centrifugal, gas pressure, thermal and shrink-fit cases, the elastic-plastic overspeed, modes with stress stiffening and the fatigue checks. Vendor data entered on Impeller design are used automatically.</p>
  </Fold>;

  const header = <PageHeader crumb={["Mechanical"]} title="Impeller FEA validation" help="c2-impfea" tabs={tabs} tab={tab} onTab={setTab}
    tools={imps.length > 1 ? <Seg value={String(imp)} items={imps.map((q, i) => [String(i), `Imp ${q.index + 1}`] as [string, string])} onChange={(v) => setImp(Number(v))} label="Impeller" /> : undefined} />;
  if (!k) return <KitPage id="impfea">{header}<CheckBar items={checks} /><div className="kscroll">
    {c.running ? <Skeleton caption="Running the analysis · impellers" /> : <EmptyState text="The 3D FEA uses the impeller design, speeds and material of the analysed casing: run the analysis, then the selected impeller is solved here." />}</div></KitPage>;

  const s = r?.summary;
  const name = r ? `${safeName(c.project.name)}_impeller${r.impeller}` : "";
  const Sy = r?.material.yield_mpa;
  const passAll = acc.every((a) => a.status === "pass");
  const vbase: View = { field, caseName, scale: 150, full: true, cut: 100, wire: false, mode: null, spin: false };
  const bp = r?.bore_path;
  const fr: Json[] = r?.overspeed_frames ?? [];
  const solving = <Skeleton caption={`Solving impeller ${imp + 1} (3D cyclic sector, ${meshName} mesh)… ${secs} s · about 10–30 s at the medium mesh`} />;
  const errBox = err ? <Panel title="The FEA did not solve"><p style={{ margin: 0, color: "var(--err-fg)" }}>{err}</p></Panel> : null;
  const need = (f: () => React.ReactNode) => (r ? f() : <div className="kscroll">{busy ? solving : errBox ?? <EmptyState title="No result yet" text="Press Solve 3D FEA in the inputs (Results tab)." actions={<span />} />}</div>);

  const inputs = <InputsPanel page="impfea">
    {settings}
    {r && <Fold id="sum" title={`Impeller ${r.impeller}`} meta={foldMeta(acc.length - fail, 0, fail)}>
      <Field label="Yield strength" sym="Sy" value={Sy} unit="MPa" nd={0} calc hint={r.material.name} />
      <Field label="Tensile strength" sym="Su" value={r.material.uts_mpa} unit="MPa" nd={0} calc />
      <Field label="FE mass" value={s.fe_mass_kg} unit="kg" nd={2} calc />
      <Field label="Sector elements" value={r.model.elements} kind="int" unit="-" calc hint={`${r.model.nodes} nodes`} />
    </Fold>}
  </InputsPanel>;

  const results = () => <>
    {busy && solving}
    {errBox}
    {r && <>
      <KpiStrip items={[
        { label: "Verdict", value: passAll ? "Qualified" : "Not qualified", state: st(passAll), sub: passAll ? `all ${acc.length} acceptance criteria met` : `${fail} of ${acc.length} criteria not met` },
        { label: "Max σvm at MCS", value: s.peak_vm_mcs_mpa, unit: "MPa", nd: 0, state: st(s.peak_vm_mcs_mpa < Sy), sub: `yield ${fmt(Sy, 0)} MPa` },
        { label: "Max σvm overspeed, scaled", value: s.peak_vm_overspeed_scaled_mpa, unit: "MPa", nd: 0, state: st(s.peak_vm_overspeed_scaled_mpa < Sy), sub: `yield ${fmt(Sy, 0)} MPa`, calc: "Max σvm at overspeed, scaled" },
        { label: "Max hoop at MCS", value: s.peak_hoop_mcs_mpa, unit: "MPa", nd: 0, calc: "Max hoop stress at MCS" },
        { label: "Max bore radial deformation", value: s.max_bore_ur_mm, unit: "mm", nd: 3, sub: `min interference ${fmt(s.min_radial_interference_mm, 3)} mm` },
        { label: "Contact length at MCS", value: s.contact_length_pct, unit: "%", nd: 0, state: st(s.contact_length_pct >= 50), sub: "limit ≥ 50 %" },
        { label: "Permanent bore growth", value: s.permanent_bore_growth_um, unit: "µm", nd: 1, sub: "after the 115 % overspeed test" },
        { label: "FE mass", value: s.fe_mass_kg, unit: "kg", nd: 2, sub: `impeller ${r.impeller}` }]} />
      {meshOn && (mjob || mOk || merr) && <div style={{ margin: "6px 0" }}>{mbar}
        {mOk && <Note><b>Datum Mesh:</b> {mres.agree ? `agrees with CentriForge on all ${mres.n_rows} compared quantities` : `${mres.n_rows - mres.n_agree} of ${mres.n_rows} compared quantities differ by more than the tolerance`};
          peak σvm at MCS {fmt(mres.cases.datum_mesh["MCS mechanical (centrifugal, fit, gas)"].vm_max_mpa, 0)} MPa against {fmt(mres.cases.centriforge["MCS mechanical (centrifugal, fit, gas)"].vm_max_mpa, 0)} MPa
          (mechanical loads) · <a href="#" onClick={(e) => { e.preventDefault(); setTab("solver"); }}>solver comparison</a></Note>}
        {merr && <Note><span style={{ color: "var(--err-fg)" }}>Datum Mesh did not solve: {merr}</span></Note>}</div>}
      <Panel title="Results per load case" sub="Click a view to probe; drag to rotate"
        tools={<><Seg value={caseName} items={Object.keys(r.cases).map((q) => [q, q] as [string, string])} onChange={setCaseName} label="Load case" />
          <Seg value={field} items={[["von_mises_mpa", "von Mises"], ["hoop_mpa", "Hoop"]]} onChange={setField} label="Result" /></>}>
        {r.cases[caseName] && <KpiStrip items={[{ label: "Max stress", value: Math.max(...r.cases[caseName][field]), unit: "MPa", nd: 0 },
          { label: "Min stress", value: Math.min(...r.cases[caseName][field]), unit: "MPa", nd: 0 },
          { label: "Max / yield", value: Math.max(...r.cases[caseName][field]) / Sy, nd: 2, sub: "limit < 1", state: st(Math.max(...r.cases[caseName][field]) < Sy) }]} />}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: 8, marginTop: 8 }}>
          {VIEWS.map(([cam, l]) => <div key={cam}><b style={{ fontSize: 11.5 }}>{l}</b>
            <Viewer r={r} v={{ ...vbase, cam }} setProbe={() => undefined} anim={null} h={280} /></div>)}
        </div>
        <Note><b>What this means:</b> {MEANING[field]}</Note>
      </Panel>
      <div className="krow">
        <Chart title="Bore radial deformation and contact length" sub="Free bore growth at MCS against the minimum radial interference" height={300} data={[
          { x: bp.z_mm, y: bp.ur_mm, name: "Bore radial deformation", mode: "lines+markers", line: { color: pc(0) }, marker: { color: pc(0) } },
          { x: bp.z_mm, y: bp.ur_mm.map((u: number) => u - bp.shaft_growth_mm), name: "Relative to shaft growth", mode: "lines", line: { color: pc(0), dash: "dash" } },
          { x: [Math.min(...bp.z_mm), Math.max(...bp.z_mm)], y: [bp.min_radial_interference_mm, bp.min_radial_interference_mm], name: "Min radial interference", mode: "lines", line: { color: pc(1) } }]}
          layout={{ xaxis: { title: "Axial position from back face [mm]" }, yaxis: { title: "Radial u_r [mm]" } }} />
        <Panel title="Bore contact" sub="Contact kept where growth relative to the shaft stays below the interference">
          <KpiStrip items={[{ label: "Max bore radial deformation", value: s.max_bore_ur_mm, unit: "mm", nd: 4 },
            { label: "Min radial interference", value: bp.min_radial_interference_mm, unit: "mm", nd: 4, sub: `source: ${bp.interference_source}` }]} />
          <div style={{ height: 8 }} />
          <KpiStrip items={[{ label: "Contact length at MCS", value: bp.contact_length_pct, unit: "%", nd: 0, state: st(bp.contact_length_pct >= 50), sub: `of ${fmt(bp.axial_length_mm, 0)} mm bore · ≥ 50 %` },
            { label: "Lift-off speed / MCS", value: s.lift_off_ratio, nd: 2, state: st(s.lift_off_ratio >= 1.15), sub: `at ${fmt(s.lift_off_rpm, 0)} rpm · ≥ 1.15` }]} />
          <div style={{ height: 8 }} />
          <Note><b>What this means:</b> {bp.contact_length_pct >= 50 ? "the impeller stays clamped on the shaft over at least half of the bore at MCS, so torque transfer and centring are kept." : "the bore loses contact over more than half of its length at MCS: increase the interference or stiffen the hub."}</Note>
        </Panel>
      </div>
      <ResultTable title="Overspeed" sub="MCS stress scaled with the speed ratio squared (vendor practice) and the elastic-plastic FE solution" rows={[
        { m: `Scaled σ(MCS) × (Nos / Nmcs)² = × ${fmt(s.overspeed_ratio_sq, 3)}`, v: s.peak_vm_overspeed_scaled_mpa, ok: s.peak_vm_overspeed_scaled_mpa < Sy },
        { m: "Elastic-plastic FE (bilinear), against UTS", v: s.peak_vm_overspeed_mpa, ok: s.peak_vm_overspeed_mpa < r.material.uts_mpa }]}
        mark={(x) => (x.ok ? "ok" : "fail")}
        cols={[tcol("m", "Method", (x) => x.m), ncol("v", "Peak σvm", (x) => x.v, "MPa", 0), ncol("y", "Yield", () => Sy, "MPa", 0), ncol("r", "Ratio to yield", (x) => x.v / Sy, "-", 3),
          tcol("s", "Result", (x) => pf(x.ok))]}
        foot={<span>Yielded volume {fmt(s.plastic_volume_overspeed_pct, 2)} % · permanent growth bore {fz(s.permanent_bore_growth_um, 1)} · eye {fz(s.permanent_eye_growth_um, 1)} · tip {fz(s.permanent_tip_growth_um, 1)} µm.</span>} />
      <Chart title="Peak stress against speed" sub="FE (fit + centrifugal) and scaled σ(MCS)·(N/Nmcs)²" height={280} data={[
        { x: fr.map((q) => q.speed_frac * 100), y: fr.map((q) => q.max_vm_mpa), name: "Peak σvm (FE, fit + centrifugal)", mode: "lines+markers", line: { color: pc(0) }, marker: { color: pc(0) } },
        { x: fr.map((q) => q.speed_frac * 100), y: fr.map((q) => s.peak_vm_mcs_mpa * q.speed_frac ** 2), name: "Scaled σ(MCS)·(N/Nmcs)²", mode: "lines", line: { color: pc(2), dash: "dash" } },
        { x: [0, 115], y: [Sy, Sy], name: "Yield", mode: "lines", line: { color: pc(1) } }]}
        layout={{ xaxis: { title: "Speed [% MCS]" }, yaxis: { title: "Stress σ [MPa]" } }} />
    </>}
  </>;

  const data = () => <div className="kscroll">
    <Note>Speeds, basic impeller parameters (FE model against vendor) and material data used in the analysis.</Note>
    <div className="krow">
      <ResultTable title="Speeds" rows={r.inputs.speeds} cols={[tcol("s", "Speed", (q) => q.speed), ncol("n", "Speed", (q) => q.rpm, "rpm", 0, { sym: "N" }), ncol("r", "Ratio to MCS", (q) => q.ratio_mcs, "-", 3),
        ncol("u", "Tip speed", (q) => q.tip_speed_m_s, "m/s", 1)]} />
      <ResultTable title="Basic parameters" sub="FE model against vendor" rows={r.inputs.basic} mark={(q) => (q.diff_pct == null ? undefined : Math.abs(q.diff_pct) <= 10 ? "ok" : "att")}
        cols={[tcol("p", "Parameter", (q) => q.parameter), tcol("u", "Unit", (q) => q.unit, { cls: () => "mut" }), { key: "v", label: "FE model", get: (q) => q.value, nd: 3 },
          { key: "vd", label: "Vendor", get: (q) => q.vendor ?? "–", nd: 3 }, ncol("d", "Difference", (q) => (q.diff_pct == null ? "–" : q.diff_pct), "%", 1)]}
        foot={<span>Marked when the difference is over ±10 %.</span>} />
    </div>
    <ResultTable title="Material" rows={[r.inputs.material]} cols={[tcol("n", "Material", (m) => m.name), ncol("e", "E", (m) => m.E_gpa, "GPa", 0), ncol("nu", "Poisson", (m) => m.poisson, "-", 2, { sym: "ν" }),
      ncol("rho", "Density", (m) => m.density_kg_m3, "kg/m³", 0, { sym: "ρ" }), ncol("y", "Yield", (m) => m.yield_mpa, "MPa", 0), ncol("u", "UTS", (m) => m.uts_mpa, "MPa", 0),
      ncol("a", "Expansion", (m) => m.expansion_um_mk, "µm/m·K", 1), tcol("t", "Temperature", (m) => `${fmt(m.temperature_range_c[0], 0)} – ${fmt(m.temperature_range_c[1], 0)}`, { unit: "°C" }),
      tcol("s", "Source", (m) => m.source, { cls: () => "mut wrap" })]} />
  </div>;

  const model = () => <div className="kscroll">
    <KpiStrip items={[{ label: "Element", value: "8-node hexahedron, incompatible modes" }, { label: "Sector elements / nodes", value: `${r.model.elements} / ${r.model.nodes}` },
      { label: "Full wheel elements", value: String(r.model.elements_full) }, { label: "DOF (sector)", value: String(r.model.dof) }, { label: "Sector angle", value: r.model.sector_deg, unit: "°", nd: 2 },
      { label: "Thickness factors", value: Array.isArray(r.model.thickness_factor) ? r.model.thickness_factor.map((x: number) => fmt(x, 2)).join(" / ") : fmt(r.model.thickness_factor, 2) }]} />
    <div className="krow">
      <Panel title="Finite-element model" sub="One blade passage (hub, blade, shroud) in hexahedra, tied by cyclic symmetry">
        <Viewer r={r} v={{ ...vbase, caseName: "Standstill (fit only)", wire: true, plain: true, cam: "sector", scale: 0 }} setProbe={() => undefined} anim={null} h={340} /></Panel>
      <Panel title="Restraints and loads" sub="Meridional projection of the nodes">
        <ModelSketch r={r} />
        <div className="krow" style={{ marginTop: 6 }}><div><b style={{ fontSize: 11.5 }}>Restraints</b><ul style={{ margin: "2px 0", paddingLeft: 18, fontSize: 11.5 }}>{r.model.restraints.map((x: string) => <li key={x}>{x}</li>)}</ul></div>
          <div><b style={{ fontSize: 11.5 }}>Loads</b><ul style={{ margin: "2px 0", paddingLeft: 18, fontSize: 11.5 }}>{r.model.loads.map((x: string) => <li key={x}>{x}</li>)}</ul></div></div>
      </Panel>
    </div>
    <div className="krow">
      <ResultTable title="Model validation" sub="Element, mesh and solver checked before the results are used" mark={(x) => markOf(x.s)} rows={[
        { c: "Constant-strain patch test (impeller mesh)", v: `${r.validation.patch.constant_strain_error_pct.toExponential(1)} %`, l: "< 1e-6 %", s: pf(r.validation.patch.pass) },
        { c: "Free thermal expansion, 100 K", v: `${r.validation.patch.free_thermal_vm_mpa.toExponential(1)} MPa`, l: "≈ 0", s: pf(r.validation.patch.free_thermal_vm_mpa < 1e-3) },
        { c: "Rotating disc: bore hoop FE / exact", v: `${fmt(r.validation.disc.hoop_bore_fe_mpa, 0)} / ${fmt(r.validation.disc.hoop_bore_exact_mpa, 0)} MPa (${fmt(r.validation.disc.hoop_error_pct, 1)} %)`, l: "± 5 %",
          s: pf(Math.abs(r.validation.disc.hoop_error_pct) <= 5) },
        { c: "Rotating disc: bore growth FE / exact", v: `${fmt(r.validation.disc.ur_bore_fe_um, 1)} / ${fmt(r.validation.disc.ur_bore_exact_um, 1)} µm (${fmt(r.validation.disc.ur_error_pct, 1)} %)`, l: "± 5 %",
          s: pf(Math.abs(r.validation.disc.ur_error_pct) <= 5) },
        ...(r.validation.axi_vs_3d ? [{ c: "2D axisymmetric vs 3D: peak σvm at MCS", v: `${fmt(r.validation.axi_vs_3d.vm_mcs_2d_mpa, 0)} / ${fmt(r.validation.axi_vs_3d.vm_mcs_3d_mpa, 0)} MPa`, l: "information", s: "review" },
          { c: "2D vs 3D: tip growth (centrifugal)", v: `${fmt(r.validation.axi_vs_3d.tip_growth_2d_um, 0)} / ${fmt(r.validation.axi_vs_3d.tip_growth_3d_um, 0)} µm`, l: "information", s: "review" }] : []),
        ...(mOk && mres.disc?.datum_mesh ? [
          { c: "Rotating disc in Datum Mesh: bore hoop FE / exact", v: `${fmt(mres.disc.datum_mesh.hoop_bore_mpa, 0)} / ${fmt(mres.disc.exact.hoop_bore_mpa, 0)} MPa (${fmt(mres.disc.error_pct.datum_mesh.hoop_bore_mpa, 1)} %)`,
            l: "± 5 %", s: pf(Math.abs(mres.disc.error_pct.datum_mesh.hoop_bore_mpa) <= 5) },
          { c: "Rotating disc in Datum Mesh: bore growth FE / exact", v: `${fmt(mres.disc.datum_mesh.ur_bore_um, 1)} / ${fmt(mres.disc.exact.ur_bore_um, 1)} µm (${fmt(mres.disc.error_pct.datum_mesh.ur_bore_um, 1)} %)`,
            l: "± 5 %", s: pf(Math.abs(mres.disc.error_pct.datum_mesh.ur_bore_um) <= 5) },
          { c: "Impeller: CentriForge against Datum Mesh", v: `${mres.n_agree} of ${mres.n_rows} quantities agree`, l: "within tolerance", s: pf(mres.agree) }] : []),
        ...(s.convergence_error_pct != null ? [{ c: "Mesh convergence (average hoop, medium vs fine)", v: `${fmt(s.convergence_error_pct, 2)} %`, l: "≤ 5 %", s: pf(s.convergence_error_pct <= 5) }] : [])]}
        cols={[tcol("c", "Check", (x) => x.c, { cls: () => "wrap" }), { key: "v", label: "Result", get: (x) => x.v, text: false }, tcol("l", "Limit", (x) => x.l), tcol("s", "Status", (x) => (x.s === "review" ? "info" : x.s))]} />
      {r.convergence.length > 0 && <Chart title="Mesh convergence" sub="Centrifugal, MCS" height={280} data={[
        { x: r.convergence.map((q: Json) => q.dof), y: r.convergence.map((q: Json) => q.peak_vm_mpa), name: "Peak von Mises", mode: "lines+markers", line: { color: pc(0) }, marker: { color: pc(0) } },
        { x: r.convergence.map((q: Json) => q.dof), y: r.convergence.map((q: Json) => q.avg_hoop_mpa), name: "Average hoop", mode: "lines+markers", line: { color: pc(1) }, marker: { color: pc(1) } }]}
        layout={{ xaxis: { title: "DOF (sector) [–]", type: "log" }, yaxis: { title: "Stress σ [MPa]" } }} />}
    </div>
    {k.impeller_fea && <details className="kfold" style={{ border: "1px solid var(--line)" }}><summary>2D axisymmetric model (all impellers)</summary>
      <div className="content-06" style={{ padding: "0 12px 12px" }}><ImpellerFEA fea={k.impeller_fea} /></div></details>}
  </div>;

  const mbar = mjob && <div style={{ display: "flex", gap: 8, alignItems: "center" }} data-testid="mesh-progress">
    <div style={{ flex: "0 1 360px", height: 8, background: "var(--panel2)", border: "1px solid var(--line)" }}>
      <div style={{ width: `${mjob.steps ? (mjob.step / mjob.steps) * 100 : 3}%`, height: "100%", background: "var(--blue)" }} /></div>
    <span className="muted" style={{ fontSize: 11.5 }}>Datum Mesh {mjob.steps ? `step ${mjob.step} of ${mjob.steps}` : ""} · {mjob.message} · {Math.round(mjob.elapsed ?? 0)} s</span></div>;
  const openBtn = <button className="kbtn" data-testid="open-mesh" disabled={opening || !r} onClick={openMesh}
    title="The impeller as a Datum Mesh model (.dmesh, 10-node tetrahedra, full wheel, loads and restraints); written to the hand-off folder when Datum Mesh is not installed">
    {opening ? "WRITING…" : "OPEN IN DATUM MESH"}</button>;
  const pct = (x: number) => `${x >= 0 ? "+" : ""}${fmt(x, 1)}`;
  const solverTab = () => <div className="kscroll">
    {!ms?.available ? <Panel title="Datum Mesh is not installed" sub="The results on this page are CentriForge's own">
      <Note>Datum Mesh (datum-mesh-cli) was not found{ms?.error ? ` (${ms.error})` : ""} in File › Options, in the Windows installs or on the PATH. With it, the impeller is also solved
        as a full 360° wheel of 10-node tetrahedra and compared with CentriForge's cyclic sector of 8-node bricks, quantity by quantity.</Note>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 8 }}>{openBtn}
        <a className="kbtn" href={ms?.download ?? "https://github.com/Edgar-Mendonca/Datum-Mesh/releases/latest"} target="_blank" rel="noreferrer">DOWNLOAD DATUM MESH</a></div>
    </Panel>
      : sol === "centriforge" ? <Panel title="Datum Mesh" sub={`datum-mesh-cli ${ms.version ?? ""} found (${ms.found_in ?? ""})`}>
        <Note>The solver is set to CentriForge only. Choose Datum Mesh or Both in the FEA settings to solve this impeller in Datum Mesh as well.</Note>
        <div style={{ display: "flex", gap: 8, marginTop: 8 }}><button className="kbtn pri" onClick={() => setSolver("both")}>SOLVE WITH BOTH</button>{openBtn}</div></Panel>
        : <>
          {mjob && <Panel title="Solving in Datum Mesh" sub="Full wheel, about a minute">{mbar}</Panel>}
          {merr && <Panel title="Datum Mesh did not solve"><p style={{ margin: 0, color: "var(--err-fg)" }}>{merr}</p>
            <div style={{ display: "flex", gap: 8, marginTop: 8 }}><button className="kbtn" onClick={() => void runMesh()}>TRY AGAIN</button>{openBtn}</div></Panel>}
          {mres && !mres.available && <Panel title="Datum Mesh is not available"><Note>{mres.message}</Note></Panel>}
          {mOk && <>
            <KpiStrip items={[
              { label: "Agreement", value: mres.agree ? "Agree" : "Differ", state: mres.agree ? "ok" : "fail", sub: `${mres.n_agree} of ${mres.n_rows} quantities within tolerance` },
              { label: "Acceptance judged by", value: SOLVER_NAME[sol] },
              { label: "Datum Mesh model", value: `${mres.model.elements} / ${mres.model.nodes}`, sub: "10-node tetrahedra / nodes, full wheel" },
              { label: "Datum Mesh solve", value: mres.seconds, unit: "s", nd: 0, sub: `datum-mesh-cli ${mres.solver.version ?? ""}` },
              { label: "Mass of the Datum Mesh model", value: mres.loads_check.mass_kg, unit: "kg", nd: 2, sub: `ours ${fmt(s.fe_mass_kg, 2)} kg` }]} />
            <ResultTable title="CentriForge against Datum Mesh" sub="Same impeller, material, restraints and loads; CentriForge: cyclic sector of 8-node bricks, Datum Mesh: full wheel of 10-node tetrahedra"
              rows={mres.rows} mark={(x) => (x.agree ? "ok" : "fail")} testid="mesh-compare"
              cols={[tcol("c", "Load case", (x) => x.case, { cls: () => "wrap" }), tcol("q", "Quantity", (x) => x.quantity, { cls: () => "wrap" }),
                tcol("u", "Unit", (x) => x.unit, { cls: () => "mut" }), { key: "a", label: "CentriForge", get: (x) => x.centriforge, nd: 2 },
                { key: "b", label: "Datum Mesh", get: (x) => x.datum_mesh, nd: 2 }, tcol("d", "Difference", (x) => pct(x.diff_pct), { unit: "%" }),
                tcol("t", "Tolerance", (x) => `± ${fmt(x.tolerance_pct, 0)}`, { unit: "%" }), tcol("s", "Agree", (x) => (x.agree ? "yes" : "no"))]}
              foot={<span>Difference = (Datum Mesh − CentriForge) / larger. A value near zero (below 10 % of the case's largest) is judged on that largest value. Peak stresses sit at re-entrant
                corners (blade roots) and depend on the mesh, hence the wider tolerance.</span>} />
            <div className="krow">
              <Panel title="Datum Mesh model" sub={mres.model.native_centrifugal ? "Native centrifugal load" : "Centrifugal load by superposition of three gravity solves"}>
                <ul style={{ margin: "2px 0", paddingLeft: 18, fontSize: 11.5 }}>{mres.assumptions.map((x: string) => <li key={x}>{x}</li>)}</ul>
                <div style={{ display: "flex", gap: 8, marginTop: 8 }}>{openBtn}</div>
              </Panel>
              <ResultTable title="Load check" sub="Equivalent nodal body forces against m ω² r_cg" rows={[
                { c: "Mass (Datum Mesh model)", v: `${fmt(mres.loads_check.mass_kg, 3)} kg` },
                { c: "m ω² r_cg (should be ≈ 0, balanced wheel)", v: `${fmt(Math.hypot(...mres.loads_check.m_w2_rcg_N), 3)} N` },
                { c: "Resultant force of the consistent centrifugal load", v: `${fmt(Math.hypot(...mres.loads_check.consistent.slice(0, 3)), 3)} N` },
                { c: "Resultant moment of the consistent centrifugal load", v: `${fmt(Math.hypot(...mres.loads_check.consistent.slice(3)), 3)} N m` },
                { c: "Resultant force applied in Datum Mesh (all parts)", v: `${fmt(Math.hypot(...mres.loads_check.applied.slice(0, 3)), 3)} N` },
                { c: "Sum of the radial body forces", v: `${fmt(mres.loads_check.radial_sum_N / 1e3, 1)} kN` },
                ...Object.entries(mres.parts as Json).map(([k, v]: [string, Json]) => ({ c: `Part ${k}: imbalance / residual`, v: `${Number(v.imbalance).toExponential(1)} N / ${Number(v.residual).toExponential(1)}` }))]}
                cols={[tcol("c", "Check", (x) => x.c, { cls: () => "wrap" }), { key: "v", label: "Value", get: (x) => x.v, text: false }]} />
            </div>
          </>}
        </>}
  </div>;

  const checksTab = <div className="kscroll">
    {mbar}
    {r ? <ResultTable title={`Acceptance criteria, impeller ${r.impeller}`} sub={mOk ? `This 3D run · judged by ${SOLVER_NAME[sol]}` : "This 3D run"}
      rows={[...acc].sort((a, b) => (a.status === "pass" ? 1 : 0) - (b.status === "pass" ? 1 : 0))} testid="acceptance"
      mark={(a) => markOf(a.status)} cols={mOk ? [tcol("c", "Criterion", (a) => a.criterion, { cls: () => "wrap" }), { key: "v", label: "CentriForge", get: (a) => a.centriforge, nd: 2 },
        { key: "m", label: "Datum Mesh", get: (a) => a.datum_mesh ?? "–", nd: 2 }, { key: "l", label: "Limit", get: (a) => a.limit, nd: 2 }, tcol("u", "Unit", (a) => a.unit, { cls: () => "mut" }),
        tcol("s", "Result", (a) => a.status), tcol("j", "Judged by", (a) => a.judged_by, { cls: () => "mut" })]
        : [tcol("c", "Criterion", (a) => a.criterion, { cls: () => "wrap" }), { key: "v", label: "Value", get: (a) => a.value, nd: 2 },
          { key: "l", label: "Limit", get: (a) => a.limit, nd: 2 }, tcol("u", "Unit", (a) => a.unit, { cls: () => "mut" }), tcol("s", "Result", (a) => a.status)]}
      foot={mOk ? <span>Datum Mesh gives the peak stress at MCS and its scaled overspeed (mechanical loads: no thermal stress in its model), the bore contact length and the lift-off;
        the elastic-plastic overspeed, permanent growth, SAFE and fatigue are CentriForge's only.</span> : undefined} /> : busy ? solving : null}
    <ChecksTable items={checks} title="Project checklist" sub="From the analysis run" />
  </div>;

  const all = <div className="kscroll">
    <Panel title="All impellers" sub="The same 3D analysis for every impeller of the casing, one at a time"
      tools={<button className="kbtn pri" disabled={!!prog || busy} onClick={runAll}>{prog ? `IMPELLER ${prog[0] + 1} OF ${prog[1]}… ${secs} S` : "RUN ALL IMPELLERS"}</button>}>
      {prog ? <div style={{ display: "flex", gap: 8, alignItems: "center" }}><div style={{ flex: "0 1 360px", height: 8, background: "var(--panel2)", border: "1px solid var(--line)" }}>
        <div style={{ width: `${(prog[0] / prog[1]) * 100}%`, height: "100%", background: "var(--blue)" }} /></div><span className="muted">{Math.round((prog[0] / prog[1]) * 100)} %</span></div>
        : <Note>{rows.length ? `${rows.length} impellers solved with the current settings.` : "Press Run all impellers; each takes 10–30 s at the medium mesh."}</Note>}
      {err && <p style={{ color: "var(--err-fg)" }}>{err}</p>}
    </Panel>
    {rows.length > 0 && <ResultTable title="Qualification summary" rows={rows} mark={(q) => (q.qualified ? "ok" : "fail")}
      cols={[tcol("i", "Impeller", (q) => String(q.impeller)), ncol("a", "σvm MCS", (q) => q.max_vm_mcs_mpa, "MPa", 0), ncol("b", "σvm overspeed, scaled", (q) => q.max_vm_overspeed_scaled_mpa, "MPa", 0),
        ncol("c", "σvm overspeed, elastic-plastic", (q) => q.max_vm_overspeed_ep_mpa, "MPa", 0), ncol("y", "Yield", (q) => q.yield_mpa, "MPa", 0), ncol("g", "Bore growth", (q) => q.max_bore_ur_mm, "mm", 4),
        ncol("mi", "Min interference", (q) => q.min_radial_interference_mm, "mm", 4), ncol("cl", "Contact length", (q) => q.contact_length_pct, "%", 0),
        tcol("q", "Qualified", (q) => <span title={q.fails.join("; ")}>{q.qualified ? "yes" : `no · ${q.fails.join("; ")}`}</span>, { csv: (q) => (q.qualified ? "yes" : "no"), cls: () => "wrap" })]} />}
  </div>;

  const exp = () => <div className="kscroll"><Panel title="Export" sub={`Impeller ${r.impeller}`}>
    <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
      <button className="kbtn pri" onClick={() => saveFrom("/api/fea3d/export/pdf", body, `${name}_fea.pdf`)}>FEA REPORT PDF</button>
      <button className="kbtn" onClick={() => saveFrom("/api/fea3d/export/vtu", body, `${name}.vtu`)}>PARAVIEW .VTU, FULL 360°</button>
      <button className="kbtn" onClick={() => saveFrom("/api/fea3d/export/inp", body, `${name}_ccx.inp`)}>CALCULIX DECK .INP</button>
      <button className="kbtn" onClick={() => saveBlob(new Blob([JSON.stringify({ summary: r.summary, inputs: r.inputs, acceptance: r.acceptance, validation: r.validation, bore_path: r.bore_path, all_impellers: rows }, null, 1)], { type: "application/json" }), `${name}_results.json`)}>RESULTS JSON</button>
    </div>
    <div style={{ height: 8 }} />
    <Note>The PDF follows the report order (inputs, model, validation, results, bore contact, overspeed, acceptance); impellers already solved with the same options are added to its summary table.</Note>
  </Panel></div>;

  return (
    <KitPage id="impfea">
      {r?.trace && <Register traces={[r.trace]} />}
      {header}
      <CheckBar items={checks} onShow={() => { setTab("checks"); return true; }} />
      {tab === "results" ? <SplitLayout page="impfea" left={inputs} right={results()} />
        : tab === "model" ? need(model) : tab === "explorer" ? need(() => <div className="kscroll content-06"><FeaExplorer r={r} body={body} name={name} /></div>)
          : tab === "solver" ? need(solverTab) : tab === "all" ? all : tab === "data" ? need(data) : tab === "checks" ? checksTab
            : tab === "how" ? need(() => <HowTab traces={[r.trace]} />) : need(exp)}
    </KitPage>
  );
}
