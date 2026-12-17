// 0.7.3: CFD-lite (view CFD-lite, under Mechanical) on the page kit. Everything of the 0.6 page is kept: the impeller picked, the
// inlet conditions used, the meridional field (seven quantities, animated particles), the blade-to-blade plan, the blade loading,
// vaneless diffuser / rotating stall / volute, the return-vane cascade, the checks, the PDF report and the CFD case export.
import { useEffect, useRef, useState } from "react";
import { fmt, type Json } from "../api";
import { Register } from "../components/Calc";
import { safeName, saveFrom } from "../files";
import { LiveChart } from "../components/LiveChart";
import { ramp } from "../components/feaFields";
import { svgToPng } from "../components/testTags";
import type { Ctx } from "./common";
import { CheckBar, EmptyState, Field, Fold, foldMeta, InputsPanel, KitPage, KpiStrip, PageHeader, Panel, ResultTable, Skeleton, SplitLayout, usePageTab, type Col } from "../kit/kit";
import { KActs, KNote } from "./kc1";
import { HowTab } from "./kc2";

// CFD-lite (backend aero/cfdlite.py): meridional streamline-curvature field, blade-to-blade loading and plan view,
// vaneless diffuser / stall / volute, return-vane cascade, checks, report and CFD export. Particles move along the
// streamlines at the local velocity (animated).

const FIELDS: [string, string][] = [["Mrel", "Relative Mach"], ["W", "Relative velocity W (m/s)"], ["Wm", "Meridional velocity (m/s)"], ["C", "Absolute velocity C (m/s)"],
  ["p_bara", "Static pressure (bara)"], ["T_c", "Static temperature (°C)"], ["beta_deg", "Relative flow angle β (°)"]];
const col = (t: number) => `rgb(${ramp(t).map((c) => Math.round(c * 255)).join(",")})`;

function useClock() {
  const [t, setT] = useState(0);
  useEffect(() => { let raf = 0; const t0 = performance.now(); const f = (n: number) => { setT((n - t0) / 1000); raf = requestAnimationFrame(f); }; raf = requestAnimationFrame(f); return () => cancelAnimationFrame(raf); }, []);
  return t;
}

// particle at fraction (0..1) of a polyline, with time spent per segment ~ 1 / speed
function along(pts: number[][], spd: number[], u: number) {
  const seg = pts.slice(1).map((p, i) => Math.hypot(p[0] - pts[i][0], p[1] - pts[i][1]) / Math.max(spd[i] ?? 1, 1));
  const tot = seg.reduce((a, b) => a + b, 0);
  let s = (u % 1) * tot;
  for (let i = 0; i < seg.length; i++) {
    if (s <= seg[i]) { const f = s / (seg[i] || 1); return [pts[i][0] + (pts[i + 1][0] - pts[i][0]) * f, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * f]; }
    s -= seg[i];
  }
  return pts[pts.length - 1];
}

function Bar({ lo, hi, label }: { lo: number; hi: number; label: string }) {
  return <div className="legend"><span>{fmt(lo, 2)}</span><div className="bar" style={{ background: `linear-gradient(90deg, ${[0, .2, .4, .6, .8, 1].map(col).join(",")})` }} /><span>{fmt(hi, 2)}</span><span className="muted">{label}</span></div>;
}

const Meridional = ({ m, field, t, svgRef }: { m: Json; field: string; t: number; svgRef?: React.Ref<SVGSVGElement> }) => {
  const R: number[][] = m.r_mm, Z: number[][] = m.z_mm, V: number[][] = m[field];
  const all = V.flat(), lo = Math.min(...all), hi = Math.max(...all);
  const zs = Z.flat(), rs = R.flat(), z0 = Math.min(...zs), z1 = Math.max(...zs), r0 = Math.min(...rs), r1 = Math.max(...rs);
  const W = 520, H = 520 * (r1 - r0 + 20) / (z1 - z0 + 20), X = (z: number) => 10 + ((z - z0) / (z1 - z0)) * (W - 20), Y = (r: number) => H - 10 - ((r - r0) / (r1 - r0)) * (H - 20);
  const nq = R.length, ns = R[0].length, quads = [];
  for (let i = 0; i < nq - 1; i++) for (let j = 0; j < ns - 1; j++) {
    const v = (V[i][j] + V[i + 1][j] + V[i][j + 1] + V[i + 1][j + 1]) / 4;
    quads.push(<path key={`${i}-${j}`} d={`M${X(Z[i][j])},${Y(R[i][j])} L${X(Z[i + 1][j])},${Y(R[i + 1][j])} L${X(Z[i + 1][j + 1])},${Y(R[i + 1][j + 1])} L${X(Z[i][j + 1])},${Y(R[i][j + 1])} Z`}
      fill={col((v - lo) / (hi - lo || 1))} stroke={col((v - lo) / (hi - lo || 1))} strokeWidth={0.6} />);
  }
  const lines = Array.from({ length: ns }, (_, j) => R.map((row, i) => [X(Z[i][j]), Y(row[j])]));
  const wall = (k: string) => m[k].map((p: number[], i: number) => `${i ? "L" : "M"}${X(p[1])},${Y(p[0])}`).join(" ");
  // 0.7.4: a 24-unit strip above the field holds the caption (it was drawn over the field's top edge)
  return <svg ref={svgRef} viewBox={`0 -24 ${W} ${H + 24}`} style={{ width: "100%", maxHeight: 560, background: "#fff" }}>
    {quads}
    {lines.map((l, j) => <path key={j} d={l.map((p, i) => `${i ? "L" : "M"}${p[0]},${p[1]}`).join(" ")} fill="none" stroke="#fff" strokeOpacity={0.6} strokeWidth={0.7} />)}
    <path d={wall("hub_mm")} fill="none" stroke="#0c1a2b" strokeWidth={2} /><path d={wall("shroud_mm")} fill="none" stroke="#0c1a2b" strokeWidth={2} />
    {[m.i_le, m.i_te].map((i: number) => <line key={i} x1={X(Z[i][0])} y1={Y(R[i][0])} x2={X(Z[i][ns - 1])} y2={Y(R[i][ns - 1])} stroke="#0c1a2b" strokeDasharray="4 3" />)}
    {lines.flatMap((l, j) => [0, 0.33, 0.66].map((o) => { const p = along(l, m.W.map((row: number[]) => row[j]), t * 0.18 + o + j * 0.07); return <circle key={`${j}${o}`} cx={p[0]} cy={p[1]} r={2.6} fill="#fff" stroke="#0c1a2b" strokeWidth={0.6} />; }))}
    <text x={W - 8} y={-8} fontSize={12} textAnchor="end" fill="#3b4652">side view · z →, r ↑ · dashed: impeller LE / TE</text>
  </svg>;
};

const Plan = ({ p, t }: { p: Json; t: number }) => {
  const x: number[] = p.x_mm, y0: number[] = p.y_ps_mm, s: number[] = p.pitch_mm, Wf: number[][] = p.W, K = Wf[0].length;
  const ys = [...y0, ...y0.map((v, i) => v + 2 * s[i])], xmin = Math.min(...x), xmax = Math.max(...x), ymin = Math.min(...ys), ymax = Math.max(...ys);
  const W = 520, H = Math.min(620, 520 * (ymax - ymin) / (xmax - xmin)), X = (v: number) => 10 + ((v - xmin) / (xmax - xmin)) * (W - 20), Y = (v: number) => H - 10 - ((v - ymin) / (ymax - ymin)) * (H - 20);
  const all = Wf.flat(), lo = Math.min(...all), hi = Math.max(...all), quads = [];
  for (let k2 = 0; k2 < 2; k2++) for (let i = 0; i < x.length - 1; i++) for (let k = 0; k < K - 1; k++) {
    const yy = (ii: number, kk: number) => y0[ii] + (k2 + kk / (K - 1)) * s[ii], v = (Wf[i][k] + Wf[i + 1][k] + Wf[i][k + 1] + Wf[i + 1][k + 1]) / 4;
    quads.push(<path key={`${k2}${i}-${k}`} d={`M${X(x[i])},${Y(yy(i, k))} L${X(x[i + 1])},${Y(yy(i + 1, k))} L${X(x[i + 1])},${Y(yy(i + 1, k + 1))} L${X(x[i])},${Y(yy(i, k + 1))} Z`}
      fill={col((v - lo) / (hi - lo || 1))} stroke={col((v - lo) / (hi - lo || 1))} strokeWidth={0.6} />);
  }
  return <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", maxHeight: 620, background: "#fff" }}>{quads}
    {[0, 1, 2].map((k) => <path key={k} d={x.map((v, i) => `${i ? "L" : "M"}${X(v)},${Y(y0[i] + k * s[i])}`).join(" ")} fill="none" stroke="#0c1a2b" strokeWidth={4} />)}
    {[0, 1].flatMap((k2) => [0.25, 0.5, 0.75].flatMap((f) => [0, 0.5].map((o) => { const kk = Math.round(f * (K - 1)); const l = x.map((v, i) => [X(v), Y(y0[i] + (k2 + f) * s[i])]);
      const q = along(l, Wf.map((r) => r[kk]), t * 0.25 + o + f); return <circle key={`${k2}${f}${o}`} cx={q[0]} cy={q[1]} r={3} fill="#fff" stroke="#0c1a2b" strokeWidth={0.6} />; })))}
    <text x={W - 8} y={-8} fontSize={12} textAnchor="end" fill="#3b4652">mid-span · relative frame · {fmt(lo, 0)}–{fmt(hi, 0)} m/s</text>
  </svg>;
};

const Cascade = ({ c, t }: { c: Json; t: number }) => {
  const W = 520, H = 460, X = (v: number) => 20 + ((v + 0.5) / 2.3) * (W - 40), Y = (v: number) => H - 20 - ((v + 0.6 * c.pitch) / (3.2 * c.pitch + 1)) * (H - 40);
  return <svg viewBox={`0 0 ${W} ${H}`} className="darkable" style={{ width: "100%", maxHeight: 480, background: "#fff" }}>
    {c.streamlines.map((ln: Json, i: number) => { const pts = ln.pts.map((p: number[]) => [X(p[0]), Y(p[1])]); const q = along(pts, pts.map(() => 1), t * 0.12 + i * 0.13);
      return <g key={i}><path d={pts.map((p: number[], k: number) => `${k ? "L" : "M"}${p[0]},${p[1]}`).join(" ")} fill="none" stroke="#0b5cad" strokeWidth={0.8} opacity={0.7} />
        <circle cx={q[0]} cy={q[1]} r={2.6} fill="#e5732e" /></g>; })}
    {[-1, 0, 1, 2].map((k) => <path key={k} d={c.camber.map((p: number[], i: number) => `${i ? "L" : "M"}${X(p[0])},${Y(p[1] + k * c.pitch)}`).join(" ")} fill="none" stroke="#0c1a2b" strokeWidth={4} strokeLinecap="round" />)}
  </svg>;
};

/** Readable label, limit text and display of each CFD-lite check (the backend check text is kept as the key). */
const CHECK_VIEW: Record<string, { label: string; limit: string; show: (v: Json, r: Json) => string }> = {
  "Max diffusion ratio W_ss,max / W2 <= 2.0 (Rodgers)": { label: "Max diffusion ratio", limit: "Wss,max / W2 · limit ≤ 2.0 (Rodgers)", show: (v) => fmt(v, 2) },
  "No pressure-side flow reversal": { label: "Pressure-side flow reversal", limit: "must be none", show: (v) => String(v ?? "–") },
  "Inducer throat choke margin >= 1.05": { label: "Inducer throat choke margin", limit: "limit ≥ 1.05", show: (v) => fmt(v, 2) },
  "Max relative Mach number < 0.9": { label: "Max relative Mach number", limit: "limit < 0.9", show: (v) => fmt(v, 2) },
  "Diffuser inlet angle above stall angle at design": { label: "Diffuser inlet flow angle", limit: "", show: (v) => `${fmt(v, 1)} °` },
  "Rotating-stall onset at or below 75 % of design flow": { label: "Rotating-stall onset flow", limit: "limit ≤ 75 % of design flow", show: (v) => (v == null ? "none found" : `${fmt(v * 100, 0)} %`) },
  // solver checks (0.7.4): convergence, mass balance and the grid convergence index
  "Meridional solution converged (dq <= 1e-05)": { label: "Meridional convergence", limit: "Δq ≤ 1e-5 (attention to 1e-3)", show: (v) => (typeof v === "number" ? v.toExponential(1) : "–") },
  "Meridional mass balance error <= 0.5 %": { label: "Meridional mass balance", limit: "limit ≤ 0.5 %", show: (v) => (typeof v === "number" ? (v < 1e-3 ? "< 0.001 %" : `${fmt(v, 3)} %`) : "–") },
  "Cascade panel solution converged (dVy <= 1e-06)": { label: "Cascade convergence", limit: "ΔVy ≤ 1e-6 (attention to 1e-4)", show: (v) => (typeof v === "number" ? v.toExponential(1) : "–") },
  "Grid convergence index (fine grid) <= 3 %": { label: "Grid convergence index", limit: "limit ≤ 3 % (fine grid)", show: (v) => `${fmt(v, 2)} %` },
};
const view = (x: Json, r: Json) => {
  const v = CHECK_VIEW[x.check] ?? { label: x.check, limit: "", show: (q: Json) => (typeof q === "number" ? fmt(q, 2) : String(q ?? "–")) };
  const limit = x.check.startsWith("Diffuser inlet angle") ? `must exceed the stall angle ${fmt(r.stator.stall.alpha_crit_deg, 1)} °` : v.limit;
  return { label: v.label, limit, value: v.show(x.value, r), status: (x.status === "pass" ? "pass" : x.status === "fail" ? "fail" : "attention") as "pass" | "attention" | "fail" };
};

export function CfdPage(c: Ctx) {
  const k = c.results?.casings?.[c.casing] ?? c.results?.casings?.[0];
  const [imp, setImp] = useState(0);
  const [r, setR] = useState<Json>(null);
  const [field, setField] = useState("Mrel");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const svgRef = useRef<SVGSVGElement>(null);
  const t = useClock();
  const tabs = [{ id: "results", label: "Flow field" }, { id: "loading", label: "Blade loading" }, { id: "diffuser", label: "Diffuser, stall & volute" },
    { id: "cascade", label: "Return channel" }, { id: "grid", label: "Grid convergence" }, { id: "export", label: "Report & export" }, { id: "how", label: "How it is calculated" }];
  const [tab, setTab] = usePageTab("cfd", tabs);
  const body = { project: c.project, casing: c.casing, impeller: imp };
  const ks: number = c.project?.geometry?.diffuser_wall_roughness_um ?? 10;
  useEffect(() => {
    if (!c.results) return;
    setBusy("Solving the stage flow…"); setErr("");
    fetch("/api/cfd", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then(async (x) => { if (!x.ok) throw new Error((await x.json()).detail); setR(await x.json()); }).catch((e) => setErr(String(e))).finally(() => setBusy(""));
  }, [c.results, imp, ks]); // eslint-disable-line react-hooks/exhaustive-deps
  const imps: Json[] = k?.impellers?.impellers ?? [];
  const views = r ? r.checks.map((x: Json) => view(x, r)) : [];
  const checks = views.map((v: Json, i: number) => ({ check: v.label, criterion: v.limit.replace(/^limit /, "") || "–", value: v.value, status: v.status, reference: r.checks[i].reference ?? "CFD-lite", module: r.checks[i].module ?? "cfd" }));
  const header = <PageHeader crumb={["Mechanical", "Impellers"]} title="CFD-lite" help="cfd" tabs={tabs} tab={tab} onTab={setTab} />;
  if (!c.results) return <KitPage id="cfd">{header}<CheckBar items={[]} /><div className="kscroll">
    {c.running ? <Skeleton caption="Running the analysis · the stage design CFD-lite starts from" />
      : <EmptyState text="CFD-lite uses the stage design (impeller geometry, velocity triangles, gas and flow) of the analysis: run it first, then the stage flow is solved here in seconds." />}</div></KitPage>;
  const name = `${safeName(c.project.name)}_impeller${imp + 1}`;
  const m = r?.meridional, b = r?.blade_to_blade, st = r?.stator, cs = r?.cascade;
  const V = m ? m[field].flat() : [0, 1];
  const g = r?.gas, q = imps[imp];
  const pickImp = (i: number) => { setImp(i); setR(null); };
  const nAtt = views.filter((v: Json) => v.status !== "pass").length;

  const inputs = (
    <InputsPanel page="cfd">
      <Fold id="imp" title="Impeller" help="c1-cfd-imp" meta={<span>{imps.length} in casing</span>}>
        <Field label="Impeller" value={String(imp)} options={imps.map((x, i) => [String(i), `Impeller ${i + 1} · D2 ${fmt(x.D2_mm, 0)} mm`])} onChange={(v) => pickImp(Number(v))} />
        {q && <>
          <Field label="Tip diameter" sym="D₂" value={q.D2_mm} unit="mm" nd={1} calc hint="Impeller design" />
          <Field label="Exit width" sym="b₂" value={q.b2_mm} unit="mm" nd={2} calc />
          <Field label="Eye diameter" sym="D₁" value={q.D1_eye_mm} unit="mm" nd={1} calc />
          <Field label="Blades" sym="z" value={q.blades} kind="int" unit="-" calc />
        </>}
      </Fold>
      <Fold id="inlet" title="Inlet conditions used" help="c1-cfd-inlet" meta={g ? foldMeta(8) : <span>after the solve</span>}>
        {g ? <>
          <Field label="Mass flow" sym="ṁ" value={g.mdot} unit="kg/s" nd={3} calc hint="Stage design point" />
          <Field label="Inlet total pressure" sym="p₀₁" value={g.p01 / 1e5} unit="bar(a)" nd={3} calc />
          <Field label="Inlet total temperature" sym="T₀₁" value={g.T01 - 273.15} unit="°C" nd={1} calc />
          <Field label="Inlet density" sym="ρ₁" value={g.rho1} unit="kg/m³" nd={3} calc />
          <Field label="Compressibility" sym="Z" value={g.Z} unit="-" nd={4} calc />
          <Field label="Isentropic exponent" sym="k" value={g.k} unit="-" nd={4} calc />
          <Field label="Gas constant" sym="R" value={g.R} unit="J/(kg·K)" nd={1} calc />
          <Field label="Stage efficiency" sym="η" value={g.eta * 100} unit="%" nd={1} calc />
        </> : <p>Shown once the stage flow is solved.</p>}
        <p>Everything else comes from the analysis run: change it on the Gas, Maps and Impellers pages and run again.</p>
      </Fold>
      <Fold id="wall" title="Diffuser wall" help="c1-cfd-inlet" meta={<span>{fmt(ks, 1)} µm</span>}>
        <Field label="Wall roughness" sym="kₛ" value={ks} unit="µm" nd={1} range={[0, 500]} testid="cfd-roughness"
          hint="Equivalent sand-grain roughness; 10 µm suits machined walls. Sets the wall friction (Colebrook on Re)"
          onChange={(v) => c.setProject({ ...c.project, geometry: { ...(c.project.geometry ?? {}), diffuser_wall_roughness_um: Number(v) } })} />
        {st?.friction?.mu && <p>Diffuser inlet Re {fmt(st.friction.re_in / 1e6, 2)} × 10⁶ · c_f {fmt(st.friction.cf_in, 4)} (inlet) to {fmt(st.friction.cf_out, 4)} (exit)</p>}
      </Fold>
      <Fold id="field" title="Meridional field" help="c1-cfd-field">
        <Field label="Quantity shown" value={field} options={FIELDS} onChange={(v) => { setField(String(v)); if (tab !== "results") setTab("results"); }} />
      </Fold>
    </InputsPanel>
  );

  const wait = busy ? <Skeleton caption={busy} rows={3} /> : err ? <KNote kind="err">{err}</KNote> : null;
  const kpis = r ? <KpiStrip items={views.map((v: Json) => ({ label: v.label, value: v.value, state: v.status === "pass" ? "ok" : v.status === "fail" ? "fail" : "att", sub: v.limit || undefined, calc: "" }))} /> : null;
  const results = () => <>{kpis}
    <div className="kc1-two">
      <Panel title="A · Meridional field" sub="hub to shroud">
        <div className="kc1-pic"><Meridional m={m} field={field} t={t} svgRef={svgRef} />
          <Bar lo={Math.min(...V)} hi={Math.max(...V)} label={FIELDS.find((f) => f[0] === field)?.[1] ?? ""} /></div></Panel>
      <Panel title="B · Blade-to-blade" sub="mid-span, relative velocity W">
        <div className="kc1-pic"><Plan p={b.plan} t={t} />
          <p>Throat {fmt(b.throat_area_mm2, 0)} mm² · choke margin {fmt(b.choke_margin, 2)} · max diffusion ratio {fmt(b.max_diffusion_ratio, 2)}</p></div></Panel>
    </div></>;
  const loading = () => <div className="kc1-two">
    {Object.entries(b.streamlines).map(([nm, sl]: [string, Json]) => <Panel key={nm} title={`${nm[0].toUpperCase()}${nm.slice(1)} streamline`} sub={`diffusion ratio ${fmt(sl.diffusion_ratio, 2)}`}>
      <LiveChart xl="Meridional position, leading edge → trailing edge" yl="W (m/s)" h={300}
        series={[{ x: sl.m_frac, y: sl.W_ss, color: "#c0392b", name: "suction side", width: 1.8 }, { x: sl.m_frac, y: sl.W_ps, color: "#0b5cad", name: "pressure side", width: 1.8 },
          { x: sl.m_frac, y: sl.W, color: "#7f7f7f", name: "mean", width: 1.2 }]} /></Panel>)}
    <Panel title="Reading the loading">
      <p style={{ margin: 0 }}>Relative velocity on the suction and pressure sides from the Stanitz blade loading. The diffusion ratio is the peak suction-side velocity over the exit velocity
        (limit ≤ 2.0); a pressure-side velocity at or below zero means flow reversal. Max diffusion ratio of this impeller: {fmt(b.max_diffusion_ratio, 2)}.</p></Panel>
  </div>;
  const diffuser = () => <div className="kc1-two">
    <Panel title="C · Vaneless diffuser" sub={`Cp ${fmt(st.cp_recovery, 2)} · loss ${fmt(st.loss_coefficient, 3)}`}>
      <LiveChart xl="Radius r (mm)" yl="Flow angle α (°)" yr="Pressure recovery Cp" h={300} xr={[st.diffuser[0].r_mm, st.diffuser[st.diffuser.length - 1].r_mm]}
        series={[{ x: st.diffuser.map((d: Json) => d.r_mm), y: st.diffuser.map((d: Json) => d.alpha_deg), color: "#0b5cad", name: "α", width: 1.8 },
          { x: st.diffuser.map((d: Json) => d.r_mm), y: st.diffuser.map((d: Json) => d.cp_recovery), color: "#d55e00", name: "Cp", width: 1.8, right: true }]} /></Panel>
    <Panel title="Rotating stall" sub={`onset at ${st.stall.stall_q_frac ? fmt(st.stall.stall_q_frac * 100, 0) + " %" : "–"} of design flow`}>
      <LiveChart xl="Flow (% of design)" yl="Diffuser inlet angle α2 (°)" h={300}
        hlines={[{ y: st.stall.alpha_crit_deg, color: "#c0392b", label: `critical angle ${fmt(st.stall.alpha_crit_deg, 1)}°` }]}
        vlines={st.stall.stall_q_frac ? [{ x: st.stall.stall_q_frac * 100, color: "#c0392b", dash: true, label: "stall onset" }] : []}
        series={[{ x: st.stall.q_frac.map((x: number) => x * 100), y: st.stall.alpha_deg, color: "#0b5cad", name: "α2", width: 1.8 }]} /></Panel>
    <Panel title="Volute radial force">
      <LiveChart xl="Flow (% of design)" yl="Radial force (kN)" h={300}
        series={[{ x: st.volute.map((v: Json) => v.q_frac * 100), y: st.volute.map((v: Json) => v.radial_force_n / 1e3), color: "#009e73", name: "radial force", width: 1.8 }]} /></Panel>
  </div>;
  const cascade = () => <div className="kc1-two">
    <Panel title="D · Return-channel vane cascade">
      <div className="kc1-pic"><Cascade c={cs} t={t} />
        <p>Inlet {fmt(cs.inlet_flow_deg, 1)}° → exit {fmt(cs.exit_flow_deg, 1)}° (deviation), turning {fmt(cs.turning_deg, 1)}°, solidity {cs.solidity}, Zweifel {fmt(cs.zweifel, 2)}</p></div></Panel>
    <Panel title="Vane loading ΔCp"><LiveChart xl="Position x / chord" yl="ΔCp" h={320} series={[{ x: cs.x_load, y: cs.dcp, color: "#0b5cad", name: "ΔCp", width: 1.8 }]} /></Panel>
  </div>;
  const gcv = r?.grid_convergence;
  const GCOLS: Col[] = [
    { key: "q", label: "Output", text: true, get: (o) => o.label },
    { key: "u", label: "Unit", text: true, get: (o) => o.unit },
    { key: "c", label: "Coarse ×1", nd: 4, unit: "-", get: (o) => o.coarse },
    { key: "m", label: "Medium ×1.5", nd: 4, unit: "-", get: (o) => o.medium },
    { key: "f", label: "Fine ×2.25", nd: 4, unit: "-", get: (o) => o.fine },
    { key: "p", label: "Order", sym: "p", nd: 2, unit: "-", get: (o) => o.order },
    { key: "x", label: "Extrapolated", sym: "φext", nd: 4, unit: "-", get: (o) => o.extrapolated },
    { key: "g", label: "GCI fine", unit: "%", nd: 2, get: (o) => o.gci_pct, calc: "Grid convergence index" },
    { key: "b", label: "Base grid off", unit: "%", nd: 2, get: (o) => o.base_error_pct },
    { key: "o", label: "Convergence", text: true, get: (o) => (o.oscillating ? "oscillatory" : "monotone") },
  ];
  const LCOLS: Col[] = [
    { key: "f", label: "Grid", text: true, get: (l) => `×${l.factor}` },
    { key: "g", label: "Stations × streamlines", text: true, get: (l) => `${l.grid[0]} × ${l.grid[1]}` },
    { key: "n", label: "Cells", nd: 0, unit: "-", get: (l) => l.cells },
    { key: "d", label: "Diffuser steps", nd: 0, unit: "-", get: (l) => l.diffuser_steps },
    { key: "c", label: "Cascade panels", nd: 0, unit: "-", get: (l) => l.panels },
    { key: "i", label: "Passes", nd: 0, unit: "-", get: (l) => l.iterations },
    { key: "r", label: "Residual Δq", text: true, get: (l) => l.residual.toExponential(1) },
    { key: "e", label: "Mass error", text: true, get: (l) => (l.mass_error_pct < 1e-3 ? "< 0.001 %" : `${fmt(l.mass_error_pct, 3)} %`) },
  ];
  const grid = () => <>
    {gcv ? <>
      <div style={{ flex: "none", display: "flex", flexDirection: "column", gap: 12 }}>
      <ResultTable testid="cfd-gci" title="Grid convergence index" sub={`fine grid · limit ${fmt(gcv.limit_pct, 0)} % · largest ${fmt(gcv.max_gci_pct, 2)} % (${gcv.governing})`}
        cols={GCOLS} rows={gcv.outputs} mark={(o) => (o.gci_pct > gcv.limit_pct ? "att" : "ok")} csvName={`${name}_gci`} />
      <ResultTable title="Grids" sub={`r21 ${fmt(gcv.r21, 3)} · r32 ${fmt(gcv.r32, 3)} · extra solves ${fmt(gcv.elapsed_s, 2)} s`} cols={LCOLS} rows={gcv.levels}
        mark={(l) => (l.converged && l.mass_error_pct <= 0.5 ? "ok" : "att")} />
      </div>
      <div className="kc1-two">
      <Panel title="Meridional solver history" sub={`base grid · ${m.iterations} passes · stop at Δq ≤ 1e-5`}>
        <LiveChart xl="Pass" yl="log₁₀ Δq (largest streamline shift)" h={260} fit hlines={[{ y: -5, color: "#c0392b", label: "tolerance 1e-5" }]}
          series={[{ x: m.history.map((h: Json) => h.pass), y: m.history.map((h: Json) => Math.log10(Math.max(h.dq, 1e-16))), color: "#0b5cad", name: "Δq", width: 1.8 }]} /></Panel>
      <Panel title="Reading the grid study">
        <p style={{ margin: 0 }}>CFD-lite is solved on the base grid (×1, the results on the other tabs) and again on grids refined ×1.5 and ×2.25 in every direction
          (stations, streamlines, diffuser steps, cascade panels). From the three values of each output the apparent order p, the value extrapolated to zero cell size
          (Richardson) and the grid convergence index of the fine grid follow (Roache; Celik et al. 2008, safety factor 1.25, p held between 0.5 and 2).
          A GCI above {fmt(gcv.limit_pct, 0)} % marks the check for attention: the result still depends on the grid. "Base grid off" is how far the value shown on
          the other tabs lies from the extrapolated one. Oscillatory convergence (values up then down) makes the band indicative only.</p></Panel>
      </div>
    </> : <Panel title="Grid convergence"><p style={{ margin: 0 }}>The grid study was not run for this result.</p></Panel>}
  </>;
  const exp = () => <Panel title="E · Report and CFD case export" sub={`Impeller ${imp + 1}`}>
    <KActs>
      <button className="kbtn pri" disabled={!r || !!busy} onClick={async () => { setBusy("Building the report…"); try { await saveFrom("/api/cfd/report.pdf", { ...body, images: { meridional: await svgToPng(svgRef.current) } }, `${name}_cfd_lite.pdf`); } catch (e) { setErr(String(e)); } setBusy(""); }}>REPORT (PDF)</button>
      <button className="kbtn" disabled={!r || !!busy} onClick={() => saveFrom("/api/cfd/export.zip", body, `${name}_cfd.zip`)}>EXPORT CFD CASE (.ZIP)</button>
    </KActs>
    <p style={{ margin: "8px 0 0" }}>The zip holds hub.curve, shroud.curve and profile.curve (TurboGrid-style point lists, mm), boundary_conditions.txt (inlet total pressure and temperature, mass flow per wheel
      and per passage, speed, gas, walls, periodicity) and meridional_field.csv for comparing with the 3D result.</p>
    {m && <div aria-hidden="true" style={{ position: "absolute", left: -10000, top: 0, width: 520 }}><Meridional m={m} field={field} t={0} svgRef={svgRef} /></div>}</Panel>;

  const right = () => {
    if (tab === "export") return <>{err && <KNote kind="err">{err}</KNote>}{exp()}</>;
    if (!r) return wait ?? <Skeleton caption="Solving the stage flow…" rows={3} />;
    const f = tab === "loading" ? loading : tab === "diffuser" ? diffuser : tab === "cascade" ? cascade : tab === "grid" ? grid : results;
    return <>{busy && <Skeleton caption={busy} rows={1} />}{err && <KNote kind="err">{err}</KNote>}{f()}
      <KNote kind={nAtt ? "att" : "info"}>Fast flow solvers for one stage at its design point: hub-to-shroud field by streamline curvature, blade-to-blade loading, vaneless diffuser with
        rotating-stall and volute checks, return-vane cascade (panel method). Seconds, not hours; confirm with 3D CFD.</KNote></>;
  };
  return (
    <KitPage id="cfd">
      {r?.trace && <Register traces={[r.trace]} />}
      {header}
      <CheckBar items={checks} empty={busy ? "Solving the stage flow…" : "The checks of CFD-lite appear once the stage flow is solved."} onShow={() => { setTab("results"); return false; }} />
      {tab === "how" ? (r ? <HowTab traces={[r.trace]} /> : <div className="kscroll content-06">{wait}</div>) : <SplitLayout page="cfd" left={inputs} right={right()} />}
    </KitPage>
  );
}
