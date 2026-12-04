import { useEffect, useRef, useState } from "react";
import { fmt, type Json } from "../api";
import { Register } from "../components/Calc";
import { Checks, Kpis, ModulePage, Spinner, Table, Trace, type Kpi } from "./common";
import { safeName, saveFrom } from "../files";
import { LiveChart } from "../components/LiveChart";
import { ramp } from "../components/feaFields";
import { svgToPng } from "../components/testTags";
import type { Ctx } from "./Pages";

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
  return <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", maxHeight: 560, background: "#fff" }}>
    {quads}
    {lines.map((l, j) => <path key={j} d={l.map((p, i) => `${i ? "L" : "M"}${p[0]},${p[1]}`).join(" ")} fill="none" stroke="#fff" strokeOpacity={0.6} strokeWidth={0.7} />)}
    <path d={wall("hub_mm")} fill="none" stroke="#0c1a2b" strokeWidth={2} /><path d={wall("shroud_mm")} fill="none" stroke="#0c1a2b" strokeWidth={2} />
    {[m.i_le, m.i_te].map((i: number) => <line key={i} x1={X(Z[i][0])} y1={Y(R[i][0])} x2={X(Z[i][ns - 1])} y2={Y(R[i][ns - 1])} stroke="#0c1a2b" strokeDasharray="4 3" />)}
    {lines.flatMap((l, j) => [0, 0.33, 0.66].map((o) => { const p = along(l, m.W.map((row: number[]) => row[j]), t * 0.18 + o + j * 0.07); return <circle key={`${j}${o}`} cx={p[0]} cy={p[1]} r={2.6} fill="#fff" stroke="#0c1a2b" strokeWidth={0.6} />; }))}
    <text x={W - 8} y={16} fontSize={12} textAnchor="end" fill="#3b4652">side view · z →, r ↑ · dashed: impeller LE / TE</text>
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
    <text x={W - 8} y={16} fontSize={12} textAnchor="end" fill="#3b4652">mid-span · relative frame · {fmt(lo, 0)}–{fmt(hi, 0)} m/s</text>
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
};
const view = (x: Json, r: Json) => {
  const v = CHECK_VIEW[x.check] ?? { label: x.check, limit: "", show: (q: Json) => (typeof q === "number" ? fmt(q, 2) : String(q ?? "–")) };
  const limit = x.check.startsWith("Diffuser inlet angle") ? `must exceed the stall angle ${fmt(r.stator.stall.alpha_crit_deg, 1)} °` : v.limit;
  return { label: v.label, limit, value: v.show(x.value, r), status: (x.status === "pass" ? "pass" : "attention") as "pass" | "attention" };
};
// LiveChart draws in a 560-unit box: bigger text so the charts stay readable at half the page width.
const CHART_CSS = ".cfd-charts .lc-tick{font-size:12.5px}.cfd-charts .lc-label{font-size:13.5px}.cfd-charts .lc-title{font-size:14.5px}";
const two = { gridTemplateColumns: "repeat(auto-fit, minmax(440px, 1fr))", marginTop: 12 } as const;

export function CfdPage(c: Ctx) {
  const k = c.results?.casings?.[c.casing] ?? c.results?.casings?.[0];
  const [imp, setImp] = useState(0);
  const [r, setR] = useState<Json>(null);
  const [field, setField] = useState("Mrel");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const svgRef = useRef<SVGSVGElement>(null);
  const t = useClock();
  const body = { project: c.project, casing: c.casing, impeller: imp };
  useEffect(() => {
    if (!c.results) return;
    setBusy("Solving the stage flow…"); setErr("");
    fetch("/api/cfd", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then(async (x) => { if (!x.ok) throw new Error((await x.json()).detail); setR(await x.json()); }).catch((e) => setErr(String(e))).finally(() => setBusy(""));
  }, [c.results, imp]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!c.results) return <p className="muted">Run the analysis first: CFD-lite uses the stage design (impeller geometry, triangles, gas and flow).</p>;
  const imps: Json[] = k?.impellers?.impellers ?? [];
  const name = `${safeName(c.project.name)}_impeller${imp + 1}`;
  const m = r?.meridional, b = r?.blade_to_blade, st = r?.stator, cs = r?.cascade;
  const V = m ? m[field].flat() : [0, 1];
  const views = r ? r.checks.map((x: Json) => view(x, r)) : [];
  const checks = views.map((v: Json) => ({ check: v.label, criterion: v.limit, value: v.value, status: v.status, reference: "CFD-lite" }));
  const wait = busy ? <Spinner text={busy} /> : err ? <div className="error">{err}</div> : null;
  const need = (f: () => React.ReactNode) => () => <>{wait}{r && f()}</>;
  const g = r?.gas, q = imps[imp];

  const results = () => <>
    <Kpis items={views.map((v: Json): Kpi => [v.label, v.value, v.limit, v.status])} />
    <div className="grid" style={two}>
      <div className="card"><h3>A · Meridional field (hub to shroud)</h3>
        <div className="chips">{FIELDS.map(([f, l]) => <button key={f} className={`chip ${field === f ? "on" : ""}`} onClick={() => setField(f)}>{l.split(" (")[0]}</button>)}</div>
        <Meridional m={m} field={field} t={t} svgRef={svgRef} />
        <Bar lo={Math.min(...V)} hi={Math.max(...V)} label={FIELDS.find((f) => f[0] === field)?.[1] ?? ""} /></div>
      <div className="card"><h3>B · Blade-to-blade (mid-span, relative velocity W)</h3><Plan p={b.plan} t={t} />
        <p className="muted small">Throat {fmt(b.throat_area_mm2, 0)} mm² · choke margin {fmt(b.choke_margin, 2)} · max diffusion ratio {fmt(b.max_diffusion_ratio, 2)}</p></div>
    </div>
  </>;

  const loading = () => <div className="grid cfd-charts" style={two}><style>{CHART_CSS}</style>
    {Object.entries(b.streamlines).map(([nm, sl]: [string, Json]) => <div className="card" key={nm}>
      <LiveChart title={`${nm[0].toUpperCase()}${nm.slice(1)} streamline · diffusion ratio ${fmt(sl.diffusion_ratio, 2)}`} xl="Meridional position, leading edge → trailing edge" yl="W (m/s)" h={300}
        series={[{ x: sl.m_frac, y: sl.W_ss, color: "#c0392b", name: "suction side", width: 1.8 }, { x: sl.m_frac, y: sl.W_ps, color: "#0b5cad", name: "pressure side", width: 1.8 },
          { x: sl.m_frac, y: sl.W, color: "#7f7f7f", name: "mean", width: 1.2 }]} /></div>)}
    <div className="card"><h3>Reading the loading</h3>
      <p className="small">Relative velocity on the suction and pressure sides from the Stanitz blade loading. The diffusion ratio is the peak suction-side velocity over the exit velocity
        (limit ≤ 2.0); a pressure-side velocity at or below zero means flow reversal. Max diffusion ratio of this impeller: {fmt(b.max_diffusion_ratio, 2)}.</p></div>
  </div>;

  const diffuser = () => <div className="grid cfd-charts" style={two}><style>{CHART_CSS}</style>
    <div className="card"><LiveChart title={`C · Vaneless diffuser · Cp ${fmt(st.cp_recovery, 2)} · loss ${fmt(st.loss_coefficient, 3)}`} xl="Radius r (mm)" yl="Flow angle α (°)" yr="Pressure recovery Cp" h={300} xr={[st.diffuser[0].r_mm, st.diffuser[st.diffuser.length - 1].r_mm]}
      series={[{ x: st.diffuser.map((d: Json) => d.r_mm), y: st.diffuser.map((d: Json) => d.alpha_deg), color: "#0b5cad", name: "α", width: 1.8 },
        { x: st.diffuser.map((d: Json) => d.r_mm), y: st.diffuser.map((d: Json) => d.cp_recovery), color: "#d55e00", name: "Cp", width: 1.8, right: true }]} /></div>
    <div className="card"><LiveChart title={`Rotating stall: onset at ${st.stall.stall_q_frac ? fmt(st.stall.stall_q_frac * 100, 0) + " %" : "–"} of design flow`} xl="Flow (% of design)" yl="Diffuser inlet angle α2 (°)" h={300}
      hlines={[{ y: st.stall.alpha_crit_deg, color: "#c0392b", label: `critical angle ${fmt(st.stall.alpha_crit_deg, 1)}°` }]}
      vlines={st.stall.stall_q_frac ? [{ x: st.stall.stall_q_frac * 100, color: "#c0392b", dash: true, label: "stall onset" }] : []}
      series={[{ x: st.stall.q_frac.map((x: number) => x * 100), y: st.stall.alpha_deg, color: "#0b5cad", name: "α2", width: 1.8 }]} /></div>
    <div className="card"><LiveChart title="Volute radial force" xl="Flow (% of design)" yl="Radial force (kN)" h={300}
      series={[{ x: st.volute.map((v: Json) => v.q_frac * 100), y: st.volute.map((v: Json) => v.radial_force_n / 1e3), color: "#009e73", name: "radial force", width: 1.8 }]} /></div>
  </div>;

  const cascade = () => <div className="grid cfd-charts" style={two}><style>{CHART_CSS}</style>
    <div className="card"><h3>D · Return-channel vane cascade</h3><Cascade c={cs} t={t} />
      <p className="muted small">Inlet {fmt(cs.inlet_flow_deg, 1)}° → exit {fmt(cs.exit_flow_deg, 1)}° (deviation), turning {fmt(cs.turning_deg, 1)}°, solidity {cs.solidity}, Zweifel {fmt(cs.zweifel, 2)}</p></div>
    <div className="card"><LiveChart title="Vane loading ΔCp" xl="Position x / chord" yl="ΔCp" h={320} series={[{ x: cs.x_load, y: cs.dcp, color: "#0b5cad", name: "ΔCp", width: 1.8 }]} /></div>
  </div>;

  const inputs = () => <>
    <div className="card"><h3>Impeller and inlet conditions used</h3>
      <div className="form" style={{ marginTop: 8, maxWidth: 520 }}>
        <label>Impeller<select value={imp} onChange={(e) => { setImp(Number(e.target.value)); setR(null); }}>{imps.map((x, i) => <option key={i} value={i}>Impeller {i + 1} · D2 {fmt(x.D2_mm, 0)} mm</option>)}</select></label>
      </div>
      <p className="muted small">CFD-lite takes everything else from the analysis run: stage design point, impeller geometry and gas properties at the suction state. Change them on the
        Gas & operating cases, Selection and Impeller design pages and run the analysis again.</p>
      {g && <Table rows={[
        ["Mass flow", g.mdot, "kg/s", 3], ["Inlet total pressure", g.p01 / 1e5, "bara", 3], ["Inlet total temperature", g.T01 - 273.15, "°C", 1], ["Inlet density", g.rho1, "kg/m³", 3],
        ["Compressibility Z", g.Z, "–", 4], ["Isentropic exponent k", g.k, "–", 4], ["Gas constant R", g.R, "J/(kg·K)", 1], ["Stage efficiency", g.eta * 100, "%", 1],
        ...(q ? [["Tip diameter D2", q.D2_mm, "mm", 1], ["Exit width b2", q.b2_mm, "mm", 2], ["Eye diameter D1", q.D1_eye_mm, "mm", 1], ["Blades", q.blades, "–", 0]] : []),
      ].map(([l, v, u, n]) => ({ l, v, u, n }))} cols={[["Quantity", (x) => x.l], ["Value", (x) => fmt(x.v, x.n)], ["Unit", (x) => x.u]]} />}
    </div>
  </>;

  const exp = () => <div className="card"><h3>E · Report and CFD case export</h3>
    <div className="row" style={{ gap: 8, flexWrap: "wrap", margin: "8px 0" }}>
      <button className="btn primary" disabled={!r || !!busy} onClick={async () => { setBusy("Building the report…"); try { await saveFrom("/api/cfd/report.pdf", { ...body, images: { meridional: await svgToPng(svgRef.current) } }, `${name}_cfd_lite.pdf`); } catch (e) { setErr(String(e)); } setBusy(""); }}>Report (PDF)</button>
      <button className="btn" disabled={!r || !!busy} onClick={() => saveFrom("/api/cfd/export.zip", body, `${name}_cfd.zip`)}>Export CFD case (.zip)</button>
    </div>
    <p className="small">The zip holds hub.curve, shroud.curve and profile.curve (TurboGrid-style point lists, mm), boundary_conditions.txt (inlet total pressure and temperature, mass flow per wheel
      and per passage, speed, gas, walls, periodicity) and meridional_field.csv for comparing with the 3D result.</p></div>;

  return (
    <ModulePage title="CFD-lite flow analysis" checks={checks}
      extra={<>{r?.trace && <Register traces={[r.trace]} />}
        <select className="inp" value={imp} onChange={(e) => { setImp(Number(e.target.value)); setR(null); }} aria-label="Impeller">{imps.map((x, i) => <option key={i} value={i}>Impeller {i + 1} · D2 {fmt(x.D2_mm, 0)} mm</option>)}</select></>}
      lead={<>Fast flow solvers for one stage at its design point: hub-to-shroud field by streamline curvature, blade-to-blade loading, vaneless diffuser with
        rotating-stall and volute checks, return-vane cascade (panel method), and a CFD case export. Seconds, not hours; confirm with 3D CFD.</>}
      tabs={[
        { id: "results", label: "Results", body: need(results) },
        { id: "inputs", label: "Inputs", body: inputs },
        { id: "checks", label: "Checks", badge: checks.length || "", body: need(() => <Checks items={checks} />) },
        { id: "how", label: "How it is calculated", body: need(() => <Trace trace={r.trace} />) },
        { id: "loading", label: "Blade loading", body: need(loading) },
        { id: "diffuser", label: "Diffuser, stall & volute", body: need(diffuser) },
        { id: "cascade", label: "Return channel", body: need(cascade) },
        { id: "export", label: "Report & export", body: exp },
      ]} />
  );
}
