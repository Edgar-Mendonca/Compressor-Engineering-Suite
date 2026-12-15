import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { Trace } from "./common";
import { Register } from "../components/Calc";
import { fmt, type Json } from "../api";
import { LiveChart } from "../components/LiveChart";
import { SERIES } from "../components/Plot";
import { safeName, saveFrom, toast } from "../files";
import { svgToPng, TestPageStyle, tidy, useTags } from "../components/testTags";
import { CheckBar, EmptyState, Field, Fold, foldMeta, InputsPanel, KitPage, KpiStrip, markOf, PageHeader, Panel, ResultTable, Seg, Skeleton, SplitLayout, kfmt,
  usePageTab, type KItem } from "../kit/kit";
import { EditGrid, ErrLine, KChart, KTagsPanel, KvTable, StatusMark, Steps } from "./kc3";
import { layout, TagCard, TrainScene, type TrainSpec } from "../components/TrainScene";

// Mechanical running test (API 617 9th ed. 8.3.2 / 8.3.3), backend testing/mrt.py: test train,
// speed-time plan with the lube-oil sequences, predicted probe response along the plan, acceptance,
// unbalanced rotor response test, test log evaluation, assembled gas leak test and the PDF report.
// 0.7.3: built with the page kit (inputs and the test log on one tab, results, the animated train, plots).

type Ctx = { project: Json; results: Json; casing: number; setProject: (p: Json) => void; running?: boolean; stale?: boolean; run?: (p: Json) => Promise<void> };
const PROBES = ["V1-X", "V1-Y", "V2-X", "V2-Y"];
const LOGCOLS = ["time", "N1", ...PROBES, "V5-Z", "V6-Z", ...Array.from({ length: 12 }, (_, i) => `TA${i + 1}`), "TD1", "TD2", "T_oil", "P_oil", "SG_DE", "SG_NDE", "seq"];
type TFn = (k: string) => string;
const PHASE_COL: Record<string, string> = { startup: "#7F7F7F", warmup: "#E69F00", critical: "#C0392B", step: "#0B5CAD", trip: "#CC79A7",
  runout: "#56B4E9", run4h: "#009E73", coastdown: "#5b6878" };
const PHASE_LABEL: Record<string, string> = { startup: "Start-up", warmup: "Warm-up", critical: "Critical-speed pass", step: "Speed step", trip: "Trip test",
  runout: "Run-out", run4h: "4 h run", coastdown: "Coast-down" };
const OIL: Record<string, string> = { min: "minimum", nor: "normal", max: "maximum" };
type Card = { title: string; x: number; y: number; w: number; to: [number, number]; rows: [string, string, string?][] };
const MULS = [1, 10, 60, 120, 300, 600];
const MEM: Record<string, Json> = {};              // inputs kept per project while the app is open
const post = async (url: string, body: unknown) => {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? r.statusText);
  return r.json();
};
const num = (v: unknown) => (v === "" || v === null || v === undefined || Number.isNaN(Number(v)) ? undefined : Number(v));
const hhmm = (m: number) => `${Math.floor(m / 60)}:${String(Math.floor(m % 60)).padStart(2, "0")}`;
/** Index of the last element <= x in a sorted array. */
const bisect = (a: number[], x: number) => { let lo = 0, hi = a.length - 1; while (lo < hi) { const m = (lo + hi + 1) >> 1; if (a[m] <= x) lo = m; else hi = m - 1; } return lo; };
const lerp = (xs: number[], ys: number[], x: number) => { const i = bisect(xs, x); if (i >= xs.length - 1) return ys[ys.length - 1]; const f = (x - xs[i]) / ((xs[i + 1] - xs[i]) || 1); return ys[i] + (ys[i + 1] - ys[i]) * Math.max(0, Math.min(1, f)); };
const level = (r: number) => (r < 0.6 ? "#1f9d63" : r < 0.85 ? "#e0a020" : "#d6453a");
const tlevel = (v: number, lim: number) => level(((v - 40) / (lim - 40)) * 0.8);

function parseCSV(text: string): Json[] {
  const lines = text.split(/\r?\n/).filter((l) => l.trim());
  if (!lines.length) return [];
  const sep = [";", "\t", ","].find((s) => lines[0].includes(s)) ?? ",";
  const head = lines[0].split(sep).map((h) => h.trim().replace(/^"|"$/g, ""));
  return lines.slice(1).map((l) => { const v = l.split(sep); return Object.fromEntries(head.map((h, i) => [h, (v[i] ?? "").trim().replace(/^"|"$/g, "")])); });
}
const toCSV = (rows: Json[], cols: string[]) => [cols.join(","), ...rows.map((r) => cols.map((c) => r[c] ?? "").join(","))].join("\n");

// ---------------------------------------------------------------- animation
/** Horizontal cylinder with a vertical gradient. */
export const Cyl = ({ x, y, w, h, g, rx = 3 }: { x: number; y: number; w: number; h: number; g: string; rx?: number }) =>
  <rect x={x} y={y - h / 2} width={w} height={h} rx={rx} fill={`url(#${g})`} stroke="#1d2733" strokeWidth="1" />;
/** 2.5D box: front face, top and right side. */
export function Box({ x, y, w, h, c, d = 12, children }: { x: number; y: number; w: number; h: number; c: [string, string, string]; d?: number; children?: ReactNode }) {
  return <g>
    <polygon points={`${x},${y} ${x + d},${y - d * 0.7} ${x + w + d},${y - d * 0.7} ${x + w},${y}`} fill={c[0]} stroke="#1d2733" strokeWidth=".8" />
    <polygon points={`${x + w},${y} ${x + w + d},${y - d * 0.7} ${x + w + d},${y + h - d * 0.7} ${x + w},${y + h}`} fill={c[2]} stroke="#1d2733" strokeWidth=".8" />
    <rect x={x} y={y} width={w} height={h} fill={c[1]} stroke="#1d2733" strokeWidth=".8" />{children}</g>;
}
export function Gear({ cx, cy, r, teeth, ang, fill }: { cx: number; cy: number; r: number; teeth: number; ang: number; fill: string }) {
  const p: string[] = [];
  for (let i = 0; i < teeth * 2; i++) { const a = (i * Math.PI) / teeth; const rr = i % 2 ? r : r * 0.88; p.push(`${cx + rr * Math.cos(a)},${cy + rr * Math.sin(a)}`); }
  return <g transform={`rotate(${ang} ${cx} ${cy})`}><polygon points={p.join(" ")} fill={fill} stroke="#1d2733" strokeWidth=".8" />
    <circle cx={cx} cy={cy} r={r * 0.25} fill="#c9d1da" stroke="#1d2733" /><line x1={cx} y1={cy} x2={cx + r * 0.7} y2={cy} stroke="#1d2733" strokeWidth="2" /></g>;
}

function Tacho({ n, max, marks, crit, trip }: { n: number; max: number; marks: [string, number][]; crit: number[]; trip: number }) {
  const A = (v: number) => (-225 + 270 * Math.min(v / max, 1)) * Math.PI / 180;
  const P = (v: number, r: number) => `${100 + r * Math.cos(A(v))},${100 + r * Math.sin(A(v))}`;
  const arc = (a: number, b: number, r: number) => `M${P(a, r)} A${r} ${r} 0 ${A(b) - A(a) > Math.PI ? 1 : 0} 1 ${P(b, r)}`;
  return (
    <svg viewBox="-22 -16 244 190" className="tacho" role="img" aria-label="Tachometer">
      <path d={arc(0, max, 80)} stroke="var(--line-2)" strokeWidth="10" fill="none" />
      <path d={arc(0, Math.max(n, 1), 80)} stroke="var(--accent)" strokeWidth="10" fill="none" />
      <path d={arc(trip, max, 80)} stroke="#d6453a" strokeWidth="4" fill="none" />
      {crit.map((c) => <path key={c} d={arc(c * 0.9, c * 1.1, 92)} stroke="#d6453a" strokeOpacity=".55" strokeWidth="6" fill="none" />)}
      {Array.from({ length: 11 }, (_, i) => (i * max) / 10).map((v) => <g key={v}><line x1={P(v, 66).split(",")[0]} y1={P(v, 66).split(",")[1]} x2={P(v, 72).split(",")[0]} y2={P(v, 72).split(",")[1]} stroke="var(--muted)" />
        <text x={P(v, 56).split(",")[0]} y={P(v, 56).split(",")[1]} fontSize="11" textAnchor="middle" dominantBaseline="middle" fill="var(--muted)">{Math.round(v / 1000)}</text></g>)}
      {marks.map(([l, v]) => <text key={l} x={P(v, 103).split(",")[0]} y={P(v, 103).split(",")[1]} fontSize="11" textAnchor="middle" fill="var(--ink)">{l}</text>)}
      <line x1="100" y1="100" x2={P(n, 74).split(",")[0]} y2={P(n, 74).split(",")[1]} stroke="#d6453a" strokeWidth="3" strokeLinecap="round" />
      <circle cx="100" cy="100" r="6" fill="var(--ink)" />
      <text x="100" y="150" textAnchor="middle" className="tacho-v">{Math.round(n).toLocaleString()}</text>
      <text x="100" y="170" textAnchor="middle" fontSize="11" fill="var(--muted)">compressor rpm · dial × 1000</text>
    </svg>
  );
}

function TrainAnim({ d, T, still, svgRef }: { d: Json; T: TFn; still?: boolean; svgRef?: (e: SVGSVGElement | null) => void }) {
  const plan = d.plan, al = d.along, sp = d.speeds, tr = d.train, lim = d.limit_um;
  const crit: number[] = d.prediction.critical_speeds.filter((c: Json) => !(c.af < 2.5)).map((c: Json) => c.speed_rpm);
  const dur: number = plan.duration_min;
  const t0 = still ? (plan.segments.find((q: Json) => q.phase === "run4h" && q.n0_rpm === q.n1_rpm)?.t0_min ?? 0) + 20 : 0;
  const t = useRef(t0), phi = useRef(0.13), phiD = useRef(0.07), flow = useRef(0), last = useRef(0);
  const [mul, setMul] = useState(120);
  const [inst, setInst] = useState(false);       // tags on the drawing; the readable read-out sits under the charts
  const [playing, setPlaying] = useState(false);
  const [, setFrame] = useState(0);
  const st = useRef({ mul, playing }); st.current = { mul, playing };
  // Animation loop only while playing; about 30 frames per second so the page stays light.
  useEffect(() => {
    if (!playing) return;
    let raf = 0, acc = 0;
    const f = (now: number) => {
      const dt = last.current ? Math.min((now - last.current) / 1000, 0.1) : 0; last.current = now;
      t.current = Math.min(t.current + (dt * st.current.mul) / 60, dur); if (t.current >= dur) setPlaying(false);
      const n = lerp(plan.t_min, plan.speed_rpm, t.current);
      phi.current += dt * 1.6 * (n / sp.rated_rpm);                       // visual rev/s, proportional to speed
      phiD.current += (dt * 1.6 * (n / sp.rated_rpm)) / tr.gear_ratio;
      flow.current += dt * 30 * lerp(plan.t_min, plan.oil_p_barg, t.current);
      acc += dt;
      if (acc >= 1 / 30) { acc = 0; setFrame((k) => (k + 1) % 1e6); }
      raf = requestAnimationFrame(f);
    };
    raf = requestAnimationFrame(f);
    return () => { cancelAnimationFrame(raf); last.current = 0; };
  }, [playing, plan, sp, tr, dur]);

  const now = t.current;
  const n = lerp(plan.t_min, plan.speed_rpm, now);
  const seg = plan.segments[plan.segment[Math.min(bisect(plan.t_min, now), plan.segment.length - 1)]];
  const oilT = lerp(plan.t_min, plan.oil_t_c, now), oilP = lerp(plan.t_min, plan.oil_p_barg, now);
  const jit = (k: number) => 1 + 0.025 * Math.sin(now * 37 + k * 1.7) * (n > 50 ? 1 : 0);
  const vib = Object.fromEntries(PROBES.map((k, i) => [k, n > 50 ? lerp(al.t_min, al[k], now) * jit(i) : 0]));
  const btemp: [string, number][] = Object.keys(al).filter((k) => k.startsWith("Bearing") || k.startsWith("Thrust")).map((k) => [k, lerp(al.t_min, al[k], now)]);
  const nearCrit = crit.find((c) => Math.abs(n - c) < 0.12 * c && n > 100);
  const geared = tr.geared, ratio = tr.gear_ratio;
  const comps: Json[] = tr.components;
  const casings = comps.filter((c) => c.kind === "casing");
  const fr = Math.max(0, Math.min(n / sp.mcs_rpm, 1.2));
  const rise: number[] = Object.values(d.prediction.bearing_oil ?? {}).map((b: Json) => b.temp_rise_k ?? 15);
  const drain = [oilT + (rise[0] ?? 15) * fr ** 1.5, oilT + (rise[1] ?? rise[0] ?? 15) * fr ** 1.5];
  const axial = n > 50 ? 110 + 45 * fr + 4 * Math.sin(now * 3) : 0;
  const sgv = [0.35 + 0.9 * fr, 0.32 + 0.85 * fr], sgp = 3 + 2 * fr;

  const spec: TrainSpec = useMemo(() => ({ vfd: comps.some((c) => c.kind === "vfd"), geared, casings: Math.max(casings.length, 1), turbine: comps.some((c) => c.kind === "turbine"),
    names: { driver: comps.find((c) => c.kind === "motor" || c.kind === "turbine")?.name, gear: geared ? `i = ${fmt(ratio, 3)}` : undefined,
      casing: casings.map((c) => `${c.source} rotor`) } }), [comps, geared, ratio, casings]);
  const A = useMemo(() => layout(spec), [spec]);
  const mini = useMemo(() => {
    const k = Math.max(1, Math.floor(plan.t_min.length / 400));
    const pts = plan.t_min.filter((_: number, i: number) => i % k === 0).map((tt: number, i: number) => [tt, plan.speed_rpm[i * k]]);
    return pts;
  }, [plan]);
  const MX = (tt: number) => 8 + (tt / dur) * 344, MY = (v: number) => 88 - (v / (sp.trip_rpm * 1.08)) * 80;

  const c0 = A.casings[0], [gx] = A.dgs, [mx, mw] = A.motor;
  const pcol = (k: string) => (k.endsWith("Z") ? level(axial / 500) : level((vib[k] ?? 0) / lim));
  const cards: Card[] = [
    { title: "Driver", x: mx + 20, y: 16, w: 180, to: [mx + mw / 2, A.YD - 100], rows: [[T("N1"), `${fmt(n, 0)} rpm`, "#0b5cad"], ["VFD", `${fmt(n / ratio / 60, 1)} Hz`, "#5b6878"]] },
    { title: "Drive-end journal", x: c0.x - 16, y: 16, w: 180, to: [c0.de, A.Y - 52], rows: [[T("V1-X"), `${fmt(vib["V1-X"], 1)} µm`, level(vib["V1-X"] / lim)],
      [T("V1-Y"), `${fmt(vib["V1-Y"], 1)} µm`, level(vib["V1-Y"] / lim)], [T("Bearing 1"), `${fmt(btemp[0]?.[1], 0)} °C`, tlevel(btemp[0]?.[1] ?? 0, d.bearing_temp_limit_c)],
      [T("TD1"), `${fmt(n > 50 ? drain[0] : oilT, 1)} °C`, "#d17a2a"]] },
    { title: "Non-drive end + thrust", x: c0.x + c0.w / 2 + 12, y: 16, w: 180, to: [c0.nde, A.Y - 52], rows: [[T("V2-X"), `${fmt(vib["V2-X"], 1)} µm`, level(vib["V2-X"] / lim)],
      [T("V2-Y"), `${fmt(vib["V2-Y"], 1)} µm`, level(vib["V2-Y"] / lim)], [T("Bearing 2"), `${fmt(btemp[1]?.[1], 0)} °C`, tlevel(btemp[1]?.[1] ?? 0, d.bearing_temp_limit_c)],
      [T("Thrust (active)"), `${fmt(btemp[2]?.[1], 0)} °C`, tlevel(btemp[2]?.[1] ?? 0, d.bearing_temp_limit_c)], [T("V5-Z"), `${fmt(axial, 0)} µm`, level(axial / 500)]] },
    { title: "Seal gas", x: gx - 30, y: 16, w: 176, to: [gx + 60, A.Y - 110], rows: [[T("SG_DE"), `${fmt(n > 50 ? sgv[0] : 0.2, 2)} Nm³/h`, "#56b4e9"],
      [T("SG_NDE"), `${fmt(n > 50 ? sgv[1] : 0.2, 2)} Nm³/h`, "#56b4e9"], [T("SG_P"), `${fmt(sgp, 1)} barg`, "#e69f00"]] },
    { title: "Lube oil", x: A.console[0], y: A.console[1] - 120, w: 176, to: [A.console[0] + 90, A.console[1] - 6], rows: [[T("T_oil"), `${fmt(oilT, 1)} °C`, "#3d8fd6"],
      [T("P_oil"), `${fmt(oilP, 2)} barg`, "#3d8fd6"], [T("TD2"), `${fmt(n > 50 ? drain[1] : oilT, 1)} °C`, "#d17a2a"]] },
  ];
  const stage = (
    <TrainScene id={still ? "trc" : "tr"} t={spec} a={A} phiD={phiD.current} phiC={phi.current} flow={flow.current} running={n > 50} hz={n / ratio / 60}
      probe={pcol} svgRef={svgRef} over={!inst && !still ? undefined : <g>
        {cards.map((q) => <TagCard key={q.title} x={q.x} y={q.y} title={q.title} w={q.w} to={q.to} rows={q.rows} />)}
        {nearCrit && <g><rect x={c0.x + 70} y={A.Y + 96} width={c0.w - 140} height="22" rx="3" fill="#c0392b" opacity=".92" /><text x={c0.x + c0.w / 2} y={A.Y + 111} textAnchor="middle" className="ts-name">PASSING CRITICAL {Math.round(nearCrit)} RPM</text></g>}
      </g>} />);
  if (still) return stage;
  const orbits = (
        <div className="mrt-orbits">{["V1", "V2"].map((b) => { const ax = vib[`${b}-X`] / lim, ay = vib[`${b}-Y`] / lim, a = phi.current * 2 * Math.PI;
          return <svg key={b} viewBox="-50 -50 100 100" role="img" aria-label={`${b} orbit`}><circle r="15" fill="none" stroke="var(--line)" />
            <circle r="30" fill="none" stroke="#d6453a" strokeDasharray="3 3" /><line x1="-46" x2="46" stroke="var(--line)" /><line y1="-46" y2="46" stroke="var(--line)" />
            <ellipse rx={30 * ax + 0.5} ry={30 * ay + 0.5} fill="none" stroke="var(--accent)" strokeWidth="2" transform="rotate(-30)" />
            <circle cx={(30 * ax) * Math.cos(a) * Math.cos(-0.52) - (30 * ay) * Math.sin(a) * Math.sin(-0.52)} cy={(30 * ax) * Math.cos(a) * Math.sin(-0.52) + (30 * ay) * Math.sin(a) * Math.cos(-0.52)} r="3.5" fill="#d6453a" />
            <text x="-46" y="-38" fontSize="7" fill="var(--muted)">{b === "V1" ? "DE" : "NDE"} orbit</text><text x="46" y="46" fontSize="6" textAnchor="end" fill="#d6453a">dashed = limit</text></svg>; })}</div>
  );
  return (
    <div className="mrt-anim">
      <div className="mrt-stage-wrap">
        <div className={`mrt-banner ${nearCrit ? "crit" : ""}`} style={{ borderLeftColor: PHASE_COL[seg?.phase] }}>
          <b>{seg?.seq ? `4 h run · ${seg.seq}` : seg?.label}</b>
          <span className="mono small">{nearCrit ? `Passing critical ${Math.round(nearCrit)} rpm, keep accelerating` : seg?.critical ? "Critical-speed pass in this phase" : `${hhmm(now)} / ${hhmm(dur)}`}</span>
        </div>
        {stage}
        <div className="mrt-controls">
          <button className="kbtn pri" onClick={() => { if (t.current >= dur) t.current = 0; setPlaying(!playing); }}>{playing ? "PAUSE" : now > 0 && now < dur ? "RESUME" : "PLAY TEST"}</button>
          <button className="kbtn" onClick={() => { t.current = 0; setPlaying(false); setFrame((k) => k + 1); }}>RESET</button>
          <button className="kbtn" onClick={() => setInst(!inst)}>{inst ? "HIDE TAGS" : "SHOW TAGS ON THE DRAWING"}</button>
          <div className="kseg">{MULS.map((m) => <button key={m} className={mul === m ? "on" : ""} onClick={() => setMul(m)}>{m}×</button>)}</div>
          <input type="range" className="mrt-scrub" min={0} max={dur} step={0.25} value={now} onChange={(e) => { t.current = Number(e.target.value); setFrame((k) => k + 1); }} aria-label="Test time" />
          <span className="mono small">{hhmm(now)} of {hhmm(dur)} h:min</span>
        </div>
        <div className="mrt-read" aria-label="Instrument readings">{cards.map((q) => <div key={q.title}><b>{q.title}</b>
          <table className="t small"><tbody>{q.rows.map(([t, v, col]) => <tr key={t}><td><i className="dot" style={{ background: col }} /><span className="mono">{t}</span></td>
            <td className="n">{v}</td></tr>)}</tbody></table></div>)}</div>
        <LivePanel d={d} now={now} n={n} vib={vib} T={T} orbits={orbits} />
      </div>
      <aside className="mrt-side">
        <Tacho n={n} max={Math.ceil((sp.trip_rpm * 1.12) / 1000) * 1000} trip={sp.trip_rpm} crit={crit}
          marks={[["MSS", sp.min_rpm], ["MCS", sp.mcs_rpm], ["TRIP", sp.trip_rpm]]} />
        <div className="mrt-bars">
          {PROBES.map((k) => { const r = vib[k] / lim; return <div key={k} className="mrt-bar"><span className="mono">{T(k)}</span>
            <div><i style={{ width: `${Math.min(r, 1.2) / 1.2 * 100}%`, background: level(r) }} /><b style={{ left: `${100 / 1.2}%` }} /></div><span className="mono">{fmt(vib[k], 1)} µm</span></div>; })}
          {btemp.map(([k, v]) => { const r = v / d.bearing_temp_limit_c; return <div key={k} className="mrt-bar"><span className="mono">{T(k)}</span>
            <div><i style={{ width: `${Math.min(r, 1.2) / 1.2 * 100}%`, background: tlevel(v, d.bearing_temp_limit_c) }} /><b style={{ left: `${100 / 1.2}%` }} /></div><span className="mono">{fmt(v, 0)} °C</span></div>; })}
          <div className="muted small">Red marks = limits: {fmt(lim, 1)} µm pk-pk vibration, {fmt(d.bearing_temp_limit_c, 0)} °C bearing metal. Predicted values at the current speed.</div>
        </div>
        <div style={{ display: "grid", gap: 6 }}>
        <svg viewBox="0 0 360 112" className="mrt-mini" role="img" aria-label="Speed-time plan">
          {plan.segments.map((s: Json, i: number) => <rect key={i} x={MX(s.t0_min)} y={96} width={Math.max(MX(s.t1_min) - MX(s.t0_min), 0.5)} height={8} fill={PHASE_COL[s.phase]} opacity={s === seg ? 1 : 0.55} />)}
          {crit.map((c) => <g key={c}><line x1={8} x2={352} y1={MY(c)} y2={MY(c)} stroke="#d6453a" strokeDasharray="3 3" /><text x={350} y={MY(c) - 2} fontSize="10" textAnchor="end" fill="#d6453a">Nc {Math.round(c)} rpm</text></g>)}
          <line x1={8} x2={352} y1={MY(sp.mcs_rpm)} y2={MY(sp.mcs_rpm)} stroke="var(--line-2)" strokeDasharray="2 3" />
          <polyline fill="none" stroke="var(--accent)" strokeWidth="1.6" points={mini.map(([a, b]: number[]) => `${MX(a)},${MY(b)}`).join(" ")} />
          <line x1={MX(now)} x2={MX(now)} y1={4} y2={106} stroke="var(--ink)" /><circle cx={MX(now)} cy={MY(n)} r="3.5" fill="#d6453a" />
        </svg>
        <div className="mrt-legend">{Object.entries(PHASE_COL).map(([k, c]) => <span key={k}><i style={{ background: c }} />{PHASE_LABEL[k]}</span>)}</div>
        <div className="small">Oil supply {fmt(oilT, 1)} °C / {fmt(oilP, 2)} barg · sequence: {OIL[seg?.oil_t] ?? seg?.oil_t} temperature, {OIL[seg?.oil_p] ?? seg?.oil_p} pressure</div>
        </div>
      </aside>
    </div>
  );
}

// ---------------------------------------------------------------- live charts under the train
const PCOL: Record<string, string> = { "V1-X": "#0b5cad", "V1-Y": "#7b3fb5", "V2-X": "#2e9e6b", "V2-Y": "#d1782a" };

function LivePanel({ d, now, n, vib, T, orbits }: { d: Json; now: number; n: number; vib: Record<string, number>; T: TFn; orbits: ReactNode }) {
  const al = d.along, pr = d.prediction, sp = d.speeds, lim = d.limit_um;
  const [probe, setProbe] = useState("V1-X");
  const i = Math.max(bisect(al.t_min, now), 1);
  const th = al.t_min.slice(0, i + 1).map((v: number) => v / 60);
  const crit: number[] = pr.critical_speeds.map((c: Json) => c.speed_rpm);
  const a1 = vib[probe] || 0, f1 = n / 60, fm = (4 * sp.mcs_rpm) / 60;
  const comp = n > 50 ? [[1, a1, "1X"], [2, 0.06 * a1 + 0.25, "2X"], [3, 0.1 + 0.02 * a1, "3X"], [0.43, 0.25, "sub"]] as [number, number, string][] : [];
  return (
    <div className="mrt-live">
      <div className="mrt-live-head"><b>Live test charts</b>
        <div className="kseg">{PROBES.map((k) => <button key={k} className={probe === k ? "on" : ""} onClick={() => setProbe(k)}>{T(k)}</button>)}</div></div>
      <div className="mrt-live-row">
        <div>
          <LiveChart title="Trend · shaft vibration and speed" xl="Time (h)" yl="Vibration (µm pk-pk)" yr="Speed (rpm)" h={220}
            xr={[0, d.plan.duration_min / 60]} yrange={[0, lim * 1.25]} y2range={[0, sp.trip_rpm * 1.08]} cursor={now / 60} legend={false}
            hlines={[{ y: lim, color: "#c0392b", label: `limit ${fmt(lim, 1)} µm` }]}
            series={[...PROBES.map((k) => ({ x: th, y: al[k].slice(0, i + 1), color: PCOL[k], name: T(k), width: 1.4 })),
              { x: th, y: al.speed_rpm.slice(0, i + 1), color: "#8e9aa5", right: true, fill: true, width: 1.2, name: "speed" }]} />
          <div className="lc-legend">{PROBES.map((k) => <span key={k}><i style={{ background: PCOL[k] }} />{T(k)}</span>)}
            <span><i style={{ background: "#8e9aa5" }} />speed (right axis)</span><span><i className="dash" />vibration limit</span></div>
        </div>
        <LiveChart title={`Bode · ${T(probe)} 1X amplitude`} xl="Speed (rpm)" yl="1X (µm pk-pk)" h={220} xr={[0, sp.trip_rpm * 1.04]}
          vlines={crit.slice(0, 2).map((c, k) => ({ x: c, color: "#c0392b", label: k === 0 || Math.abs(c - crit[0]) > 0.15 * crit[0] ? `Nc ${Math.round(c)}` : undefined }))}
          series={[{ x: pr.speeds_rpm, y: pr.probes[probe].amp_1x_um, color: PCOL[probe], fill: true, width: 1.6 }]}
          markers={n > 50 ? [{ x: n, y: lerp(pr.speeds_rpm, pr.probes[probe].amp_1x_um, n), color: "#c0392b", label: `${Math.round(n)} rpm` }] : []} legend={false} />
      </div>
      <div className="mrt-live-row">
        <LiveChart title={`Spectrum · ${T(probe)} at ${Math.round(n)} rpm`} xl="Frequency (Hz)" yl="Amplitude (µm)" h={220} xr={[0, fm]}
          yrange={[0, Math.max(lim * 0.5, a1 * 1.25, 1)]} bars={comp.map(([o, a, l]) => ({ x: o * f1, y: a, color: l === "1X" ? PCOL[probe] : "#8e9aa5", label: l }))}
          series={[]} legend={false} />
        {orbits}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- waterfall and polar
function Waterfall({ wf: raw, mcs }: { wf: Json[]; mcs: number }) {
  const wf = [...raw].sort((a, b) => a.speed_rpm - b.speed_rpm);
  const fmax = (4 * mcs) / 60, amax = Math.max(...wf.flatMap((w) => w.components.map((q: Json) => q.amp_um)), 1);
  return (
    <svg viewBox="0 0 660 340" className="runup darkable" role="img" aria-label="Waterfall">
      {wf.map((w, i) => { const ox = 40 + i * 22, oy = 290 - i * 40; const X = (f: number) => ox + (f / fmax) * 340;
        const pts: string[] = [];
        for (let k = 0; k <= 300; k++) { const f = (k / 300) * fmax; let a = 0.05 + 0.04 * Math.abs(Math.sin(k * 1.3 + i));
          for (const q of w.components) a += q.amp_um * Math.exp(-(((f - q.freq_hz) / (fmax * 0.006)) ** 2));
          pts.push(`${X(f)},${oy - (a / amax) * 70}`); }
        return <g key={i}><line x1={ox} x2={ox + 340} y1={oy} y2={oy} stroke="#b9bfc2" />
          <polyline fill="none" stroke={SERIES[i % SERIES.length]} strokeWidth="1.4" points={pts.join(" ")} />
          <text x={ox + 346} y={oy + 4} fontSize="12" fill="#5b6878">{w.label} · {Math.round(w.speed_rpm)} rpm</text></g>; })}
      {[0, 1, 2, 3, 4].map((o) => <text key={o} x={40 + (o / 4) * 340} y={308} fontSize="12" textAnchor="middle" fill="#5b6878">{fmt((o * mcs) / 60, 0)}</text>)}
      <text x="220" y="330" fontSize="12.5" textAnchor="middle" fill="#0c1a2b">Frequency (Hz) · 1X dominant, small 2X / sub-synchronous residuals</text>
    </svg>
  );
}

// ---------------------------------------------------------------- page
const KST = (s?: string): KItem["state"] => (s === "pass" ? "ok" : s === "fail" ? "fail" : s === "attention" || s === "review" ? "att" : undefined);
const nul = (v: Json) => (v === null ? undefined : v);

export function MechRunTestPage(c: Ctx) {
  const key = c.project?.name ?? "project";
  const mem = MEM[key] ?? (MEM[key] = { log: [], cd: [], urt: { critical_rpm: "", amplitudes_um: {} }, leak: null, options: { urt_multiple: 4, runout_um: 4 } });
  const [sub, setSub] = useState("log");
  const [d, setD] = useState<Json>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [log, setLogS] = useState<Json[]>(mem.log);
  const [cd, setCdS] = useState<Json[]>(mem.cd);
  const [urt, setUrtS] = useState<Json>(mem.urt);
  const [leak, setLeakS] = useState<Json>(mem.leak);
  const [opt, setOptS] = useState<Json>(mem.options);
  const setLog = (v: Json[]) => { mem.log = v; setLogS(v); };
  const setCd = (v: Json[]) => { mem.cd = v; setCdS(v); };
  const setUrt = (v: Json) => { mem.urt = v; setUrtS(v); };
  const setLeak = (v: Json) => { mem.leak = v; setLeakS(v); };
  const setOpt = (v: Json) => { mem.options = v; setOptS(v); };
  const fileRef = useRef<HTMLInputElement>(null);
  const capRef = useRef<SVGSVGElement | null>(null);
  const { T } = useTags(c.project);
  const tabs = [{ id: "results", label: "Results" }, { id: "inputs", label: "Inputs & test log", n: log.length || "" }, { id: "train", label: "Test train" },
    { id: "plots", label: "Plots" }, { id: "how", label: "How it is calculated" }];
  const [tab, setTab] = usePageTab("mrt", tabs);

  const body = (o: Json = opt) => ({
    project: c.project, casing: c.casing, options: o,
    log: log.map((r) => Object.fromEntries(Object.entries(r).map(([k, v]) => [k, k === "time" || k === "seq" ? v : num(v) ?? ""]))).filter((r) => r.N1 !== ""),
    coastdown: cd.filter((q) => num(q.speed_rpm) !== undefined && num(q.amp_um) !== undefined).map((q) => ({ ...q, speed_rpm: Number(q.speed_rpm), amp_um: Number(q.amp_um), phase_deg: num(q.phase_deg) })),
    urt: { critical_rpm: num(urt.critical_rpm), amplitudes_um: Object.fromEntries(Object.entries(urt.amplitudes_um ?? {}).filter(([, v]) => num(v) !== undefined).map(([k, v]) => [k, Number(v)])) },
    leak: leak ? { ...leak, readings: leak.readings.map((r: Json) => ({ ...r, pressure_barg: num(r.pressure_barg) ?? null, dgs_de_nm3h: num(r.dgs_de_nm3h) ?? null, dgs_nde_nm3h: num(r.dgs_nde_nm3h) ?? null })) } : null,
  });
  const seq = useRef(0);
  const load = async (o: Json = opt) => {
    const id = ++seq.current;
    setBusy(true); setErr("");
    try { const r = await post("/api/mrt", body(o)); if (id === seq.current) { setD(r); if (!leak) setLeak({ gas: r.leak.gas, test_pressure_barg: r.leak.test_pressure_barg, dgs_primary_ref_nm3h: r.leak.dgs_primary_ref_nm3h, hold_min: r.leak.hold_min, readings: r.leak.readings }); } }
    catch (e) { if (id === seq.current) setErr((e as Error).message); } finally { if (id === seq.current) setBusy(false); }
  };
  // Plan and prediction start on open (the backend runs the rotor analysis itself when needed) and again after each analysis run.
  useEffect(() => { if (c.project) load(); }, [c.results, c.casing]); // eslint-disable-line react-hooks/exhaustive-deps

  const pr = d?.prediction;
  const plots = useMemo(() => {
    if (!d) return null;
    const s = pr.speeds_rpm, h = d.plan.t_min.map((t: number) => t / 60);
    const lim = { x: [s[0], s[s.length - 1]], y: [d.limit_um, d.limit_um], name: `Limit ${fmt(d.limit_um, 1)} µm`, mode: "lines", line: { dash: "dash", color: "#C0392B" } };
    return {
      speed: [{ x: h, y: d.plan.speed_rpm, name: "Speed", mode: "lines" }, ...pr.critical_speeds.map((q: Json, i: number) => ({ x: [0, h[h.length - 1]], y: [q.speed_rpm, q.speed_rpm],
        name: `Critical ${i + 1} (AF ${q.af == null ? "–" : fmt(q.af, 1)})`, mode: "lines", line: { dash: "dash", color: SERIES[1 + i] } })),
        { x: [0, h[h.length - 1]], y: [d.speeds.mcs_rpm, d.speeds.mcs_rpm], name: "MCS", mode: "lines", line: { dash: "dot", color: SERIES[2] } }],
      oil: [{ x: h, y: d.plan.oil_t_c, name: "Oil supply temperature", mode: "lines" }, { x: h, y: d.plan.oil_p_barg, name: "Oil supply pressure (right axis)", mode: "lines", yaxis: "y2" }],
      amp: [...PROBES.map((k) => ({ x: s, y: pr.probes[k].unfiltered_um, name: `${T(k)} unfiltered`, mode: "lines" })),
        ...PROBES.slice(0, 1).flatMap((k) => [{ x: s, y: pr.probes[k].amp_1x_um, name: `${T(k)} 1X compensated`, mode: "lines", line: { dash: "dot" } },
          { x: s, y: pr.probes[k].uncomp_1x_um, name: `${T(k)} 1X uncompensated`, mode: "lines", line: { dash: "dash" } }]), lim],
      phase: PROBES.map((k) => ({ x: s, y: pr.probes[k].phase_deg, name: T(k), mode: "lines" })),
      polar: ["V1-X", "V2-X"].map((k) => ({ x: pr.probes[k].amp_1x_um.map((a: number, i: number) => a * Math.cos((pr.probes[k].phase_deg[i] * Math.PI) / 180)),
        y: pr.probes[k].amp_1x_um.map((a: number, i: number) => a * Math.sin((pr.probes[k].phase_deg[i] * Math.PI) / 180)), name: `${T(k)} 1X`, mode: "lines" })),
      orbit: Object.entries(pr.orbits ?? {}).map(([k, v]: [string, Json]) => ({ x: v.x_um, y: v.y_um, name: `${k.replace("V1", "DE").replace("V2", "NDE")} ${fmt(v.speed_rpm, 0)} rpm`, mode: "lines" })),
      cl: Object.entries(pr.centreline).flatMap(([k, v]: [string, Json], i) => [{ x: v.x_um, y: v.y_um, name: k, mode: "lines+markers", line: { color: SERIES[i % 2 ? 1 : 0] } },
        { x: Array.from({ length: 73 }, (_, j) => v.clearance_um * Math.cos((j * 5 * Math.PI) / 180)), y: Array.from({ length: 73 }, (_, j) => v.clearance_um * Math.sin((j * 5 * Math.PI) / 180)),
          name: `${k} clearance`, mode: "lines", line: { dash: "dash", color: SERIES[6 + (i % 2)] } }]),
      temp: Object.entries(pr.bearing_temp_table).map(([k, v]: [string, Json]) => ({ x: v.speeds_rpm, y: v.temp_c, name: k, mode: "lines+markers" })),
      urt: [...PROBES.map((k, i) => ({ x: d.urt.speeds_rpm, y: d.urt.response[k].amp_um, name: `${T(k)} with trial`, mode: "lines", line: { color: SERIES[i] } })),
        ...PROBES.map((k, i) => ({ x: [d.speeds.mcs_rpm, d.speeds.mcs_rpm], y: [d.urt.predicted_range_um[k].mcs[0], d.urt.predicted_range_um[k].mcs[2]], name: `${T(k)} range at MCS`, mode: "lines+markers", showlegend: false, line: { color: SERIES[i] } }))],
    };
  }, [d, pr, T]);
  const logPlot = useMemo(() => d?.log ? [...PROBES.map((k) => ({ x: d.log.rows.map((r: Json) => r.t_min), y: d.log.rows.map((r: Json) => r.vib[k] ?? null), name: `${T(k)} measured`, mode: "lines+markers" })),
    { x: d.log.rows.map((r: Json) => r.t_min), y: d.log.rows.map((r: Json) => r.predicted["V1-X"]), name: `${T("V1-X")} predicted`, mode: "lines", line: { dash: "dash" } },
    { x: [d.log.rows[0]?.t_min ?? 0, d.log.rows[d.log.rows.length - 1]?.t_min ?? 1], y: [d.limit_um, d.limit_um], name: `Limit ${fmt(d.limit_um, 1)} µm`, mode: "lines", line: { dash: "dash", color: "#C0392B" } }] : null, [d, T]);

  const exampleLog = () => {
    if (!d) return;
    const mcs = d.speeds.mcs_rpm, at = (k: string) => d.along[k][d.along[k].length - 10] ?? 5;
    // 4 h at MCS, one row every 15 min: 60 min stabilisation, the five 30 min oil sequences, final readings
    const seqs = ["nor", "nor", "nor", "nor", "Seq 1", "Seq 1", "Seq 2", "Seq 2", "Seq 3", "Seq 3", "Seq 4", "Seq 4", "Seq 5", "Seq 5", "nor", "nor", "nor"];
    setLog(seqs.map((s, i) => { const o = d.oil, ot = s === "Seq 1" || s === "Seq 2" ? o.t.max : s === "Seq 4" || s === "Seq 5" ? o.t.min : o.t.nor;
      const op = s === "Seq 1" || s === "Seq 4" ? o.p.min : s === "Seq 2" || s === "Seq 5" ? o.p.max : o.p.nor;
      const row: Json = { time: hhmm(i * 15), N1: Math.round(mcs), seq: s, T_oil: fmt(ot, 1), P_oil: fmt(op, 2), "V5-Z": 120 + 3 * i, "V6-Z": 118 + 3 * i,
        SG_DE: (1.2 + 0.05 * Math.sin(i)).toFixed(2), SG_NDE: (1.1 + 0.05 * Math.cos(i)).toFixed(2) };
      PROBES.forEach((k, j) => { row[k] = (at(k) * (1 + 0.06 * Math.sin(i + j))).toFixed(1); });
      for (let j = 1; j <= 12; j++) row[`TA${j}`] = (((d.along[j <= 3 ? "Bearing 1" : j <= 6 ? "Bearing 2" : "Thrust (active)"] ?? [80]).slice(-10)[0] - (j > 9 ? 12 : 0)) + (ot - o.t.nor) + 0.5 * Math.sin(i * j)).toFixed(1);
      const rise: number[] = Object.values(d.prediction.bearing_oil ?? {}).map((b: Json) => b.temp_rise_k ?? 15);
      row.TD1 = (ot + (rise[0] ?? 14)).toFixed(1); row.TD2 = (ot + (rise[1] ?? 16)).toFixed(1); return row; }));
  };
  const importCSV = async (f: File) => { const byTag = Object.fromEntries(LOGCOLS.map((k) => [T(k), k]));
    const rows = parseCSV(await f.text()).map((r) => Object.fromEntries(Object.entries(r).map(([k, v]) => [byTag[k] ?? k, v]))); if (!rows.length) { toast({ text: "No rows in the CSV", error: true }); return; } setLog(rows); toast({ text: `Imported ${rows.length} log rows` }); };
  const exportCSV = () => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([toCSV(log, LOGCOLS)], { type: "text/csv" })); a.download = `${safeName(key)}_MRT_log.csv`; a.click(); };
  const acc: Json[] = d?.acceptance ?? [];
  const report = async () => saveFrom("/api/mrt/report.pdf", { ...body(), images: { setup: await svgToPng(capRef.current) } }, `${safeName(key)}_MRT.pdf`);
  const setO = (patch: Json) => setOpt({ ...opt, ...patch });

  // ------------------------------------------------------------ checks, KPIs
  const v1 = (v: unknown, u = "", nd = 1) => (v === null || v === undefined || v === "" ? "–" : typeof v === "boolean" ? (v ? "yes" : "no") : typeof v === "number" ? `${kfmt(v, nd)}${u ? ` ${u}` : ""}` : String(v));
  const ACC_UNIT: Record<string, string> = { "Critical-speed separation margin": "criticals", "Shaft vibration, unfiltered, MSS-MCS": "µm pk-pk", "Increase MCS -> trip": "µm",
    "Mechanical + electrical runout": "µm", "Non-synchronous components (0.05-8 x MCS)": "µm", "Bearing metal temperature": "°C", "Axial position change": "µm", "Noise at 1 m": "dBA",
    "4 h run at MCS": "min", "Lube-oil sequences": "sequences", "Oil temperature rise across the bearings": "K", "Dry gas seal primary vent flow": "Nm³/h", "Overspeed trip test": "rpm" };
  const unitOf = (a: Json) => a.unit || ACC_UNIT[a.check] || "";
  const accValue = (a: Json) => a.measured != null ? `${v1(a.measured, unitOf(a))} measured` : a.predicted != null ? `${v1(a.predicted, unitOf(a))} predicted` : "not measured yet";
  const checks: Json[] = d ? [
    ...acc.map((a) => ({ check: tidy(a.check), criterion: tidy(a.criterion), value: accValue(a), status: a.status, reference: a.reference, go: "results" })),
    ...d.urt.checks.map((q: Json) => ({ check: `Unbalanced rotor response test: ${tidy(q.check)}`, criterion: "API 617 8.3.3", value: v1(q.value, q.unit, 2), status: q.status, reference: "API 617 8.3.3", go: "results" })),
    ...(d.log ? [{ check: "Test log (4 h run at MCS)", criterion: "every row within the acceptance limits", value: `${d.log.rows.filter((r: Json) => r.status !== "pass").length} of ${d.log.rows.length} rows flagged`,
      status: d.log.status, reference: "API 617 8.3.2", go: "inputs", sub: "log" }] : []),
    ...Object.entries(d.coastdown ?? {}).map(([k, v]: [string, Json]) => ({ check: `Coast-down critical speed, ${T(k)}`, criterion: "measured within ±5 % of predicted",
      value: `${kfmt(v.measured_critical_rpm, 0)} rpm (${kfmt(v.deviation_pct, 1)} %)`, status: v.status, reference: "API 617 8.3.2", go: "inputs", sub: "coast" })),
    ...d.leak.checks.map((q: Json) => ({ check: `Gas leak test: ${tidy(q.check)}`, criterion: "API 617 8.3.4", value: v1(q.value, q.unit, 2), status: q.status, reference: "API 617 8.3.4", go: "inputs", sub: "leak" })),
  ] : [];
  const vibRow = acc.find((a) => a.check.startsWith("Shaft vibration"));
  const c1 = pr?.critical_speeds?.[0];
  const ncMeasured = num(urt.critical_rpm);

  const header = <PageHeader crumb={["Test"]} title="Mechanical running test" help="mrt" tabs={tabs} tab={tab} onTab={setTab}
    onRun={() => (c.results && !c.stale ? load() : c.run?.(c.project))}
    tools={<button className="kbtn" disabled={busy || !d} onClick={report} data-testid="mrt-pdf">DOWNLOAD PDF REPORT</button>} />;
  const bar = <CheckBar items={checks} empty={busy ? "Calculating the test plan, the predicted response and the acceptance…" : undefined}
    onShow={(i) => { if (i.go) { setTab(i.go); if (i.sub) setSub(i.sub); return true; } }} />;
  if (!d) return <KitPage id="mrt">{header}{bar}<div className="kscroll"><ErrLine text={err} />
    {busy || c.running ? <Skeleton caption="Calculating the test plan, the predicted response and the acceptance…" />
      : <EmptyState text="This page plans the API 617 mechanical running test from the project: the test train, the speed-time plan through the critical speeds, the predicted probe readings and the acceptance, then evaluates the test log, the unbalanced rotor response test and the gas leak test."
        actions={c.results ? <button className="kbtn pri" onClick={() => load()}>▶ CALCULATE THE TEST</button> : undefined} />}</div></KitPage>;

  const kpis: KItem[] = [
    { label: "Overall result", value: `${checks.filter((q) => q.status === "pass").length} of ${checks.length} pass`, state: KST(d.status),
      sub: d.status === "review" ? "open items: enter the results" : "acceptance, URT, log, leak test" },
    { label: "Vibration limit", value: d.limit_um, unit: "µm", nd: 1, sub: "pk-pk, from the MCS" },
    ...(vibRow ? [{ label: "Largest vibration", value: vibRow.measured ?? vibRow.predicted, unit: "µm", nd: 1, state: KST(vibRow.status),
      sub: `${vibRow.measured != null ? "measured" : "predicted"}, MSS–MCS · ≤ ${kfmt(vibRow.limit, 1)} µm` } as KItem] : []),
    { label: "1st critical (predicted)", value: c1 ? c1.speed_rpm : "–", unit: c1 ? "rpm" : undefined, nd: 0,
      sub: c1 ? `AF ${c1.af == null ? "not determinable" : kfmt(c1.af, 1)} · margin ${kfmt(c1.sm_actual_pct, 1)} %` : undefined },
    { label: "MCS", value: d.speeds.mcs_rpm, unit: "rpm", nd: 0, sub: `MSS ${kfmt(d.speeds.min_rpm, 0)} · trip ${kfmt(d.speeds.trip_rpm, 0)} rpm` },
    { label: "Test duration", value: hhmm(d.plan.duration_min), sub: `h:min · ${kfmt(d.plan.duration_min, 0)} min with the 4 h run` },
    { label: "Nameplate critical speed", value: d.urt.nameplate === "test" && ncMeasured ? ncMeasured : c1 ? c1.speed_rpm : "calculated", unit: "rpm", nd: 0,
      sub: d.urt.nameplate === "test" ? "stamped “test” (URT)" : "stamped “calc” until the URT" },
  ];
  const crits: Json[] = (pr?.critical_speeds ?? []).map((q: Json, i: number) => ({ ...q, i }));
  const busyLine = busy ? <div className="kc3busy"><i className="kspin" />Recalculating the test plan and prediction…</div> : null;

  // ------------------------------------------------------------ tab: results
  const results = () => <div className="kscroll">
    <ErrLine text={err} />{busyLine}
    <KpiStrip items={kpis} />
    <ResultTable testid="mrt-acceptance" title="Acceptance criteria" sub={`API 617 8.3.2 · ${d.log ? "with the test log" : "predicted; enter the test log for measured values"}`} rows={acc} mark={(a) => markOf(a.status)}
      csvName="mrt_acceptance" cols={[{ key: "c", label: "Check", get: (a) => tidy(a.check), text: true, cls: () => "wrap" }, { key: "l", label: "Limit", get: (a) => tidy(a.criterion), text: true, cls: () => "wrap" },
        { key: "p", label: "Predicted", get: (a) => (typeof a.predicted === "number" ? a.predicted : v1(a.predicted)), nd: 1, calc: "Predicted" },
        { key: "m", label: "Measured", get: (a) => (typeof a.measured === "number" ? a.measured : v1(a.measured)), nd: 1 },
        { key: "u", label: "Unit", get: (a) => unitOf(a), text: true, cls: () => "mut" }, { key: "r", label: "Result", get: (a) => <StatusMark s={a.status} />, text: true, csv: (a) => a.status }]}
      foot={<span>Measured values come from the test log and the acceptance inputs (Inputs &amp; test log tab). Click a predicted value to see how it is calculated.</span>} />
    <ResultTable title="Predicted critical speeds" rows={crits} mark={(q) => markOf(q.sm_status)} cols={[{ key: "i", label: "Critical", get: (q) => String(q.i + 1), text: true },
      { key: "n", label: "Speed", sym: "N", get: (q) => q.speed_rpm, unit: "rpm", nd: 0 }, { key: "af", label: "AF", get: (q) => q.af ?? "–", nd: 2 },
      { key: "p", label: "Position", get: (q) => q.position, text: true }, { key: "sa", label: "SM actual", get: (q) => q.sm_actual_pct, unit: "%", nd: 1 },
      { key: "sr", label: "SM required", get: (q) => (q.af == null ? "AF not determinable" : q.sm_required_pct == null ? "none" : q.sm_required_pct), unit: "%", nd: 1 },
      { key: "no", label: "Note", text: true, cls: () => "mut wrap", get: (q) => q.af == null ? "broad hump, no half-power band: confirm with the coast-down Bode" : q.af < 2.5 ? "critically damped (AF < 2.5)" : q.speed_rpm < d.speeds.min_rpm ? "pass quickly during run-up" : "inside the speed range: check separation" }]}
      foot={<span>AF = amplification factor, SM = separation margin from the operating speed range.</span>} />
    <div className="krow">
      <KvTable testid="mrt-urt" title="Unbalanced rotor response test" sub={<>API 617 8.3.3 · <StatusMark s={d.urt.status} /></>} rows={[
        ["Ur, coupling-end journal", d.urt.ur_g_mm, "g·mm", 1], ["Journal load", d.urt.journal_load_kg, "kg", 0], ["Coupling half mass", d.urt.coupling_half_mass_kg, "kg", 1],
        ["Trial radius", d.urt.radius_mm, "mm", 0], ["Allowed trial range 2–8 × Ur", `${kfmt(d.urt.range_g_mm[0], 0)} – ${kfmt(d.urt.range_g_mm[1], 0)}`, "g·mm"],
        ["Allowed trial mass", `${kfmt(d.urt.range_mass_g[0], 2)} – ${kfmt(d.urt.range_mass_g[1], 2)}`, "g"],
        [`Selected trial (${kfmt(d.urt.multiple, 1)} × Ur)`, d.urt.trial_g_mm, "g·mm", 0], ["Trial mass at the coupling", d.urt.trial_mass_g, "g", 2],
        ["Predicted critical with trial", d.urt.predicted_critical_rpm, "rpm", 0], ["Test speed (operating speed nearest the critical)", d.urt.test_speed_rpm, "rpm", 0],
        ["Nameplate critical speed stamp", d.urt.nameplate === "test" ? "test (confirmed by the URT)" : "calculated (“calc” until the URT confirms it)"]]}
        foot={<span>Enter the measured critical and the probe readings at MCS under Inputs &amp; test log, URT.</span>} />
      <ResultTable title="URT checks" rows={d.urt.checks} mark={(q) => markOf(q.status)} cols={[{ key: "c", label: "Check", get: (q) => tidy(q.check), text: true, cls: () => "wrap" },
        { key: "v", label: "Value", get: (q) => v1(q.value, "", 2), text: false }, { key: "u", label: "Unit", get: (q) => q.unit ?? "", text: true, cls: () => "mut" }]} />
    </div>
    <div className="krow">
      {d.coastdown ? <ResultTable title="Coast-down critical speed" rows={Object.entries(d.coastdown).map(([k, v]: [string, Json]) => ({ k, ...v }))} mark={(v) => markOf(v.status)}
        cols={[{ key: "p", label: "Probe", get: (v) => T(v.k), text: true }, { key: "m", label: "Measured critical", get: (v) => v.measured_critical_rpm, unit: "rpm", nd: 0 },
          { key: "pr", label: "Predicted", get: (v) => v.predicted_critical_rpm, unit: "rpm", nd: 0 }, { key: "d", label: "Deviation", get: (v) => v.deviation_pct, unit: "%", nd: 1 }]} />
        : <Panel title="Coast-down critical speed"><p className="kc3note">No coast-down Bode points yet: enter them under Inputs &amp; test log, Coast-down.</p></Panel>}
      <Panel title="Test log" sub={d.log ? <StatusMark s={d.log.status} /> : "not entered"}>
        {d.log ? <p className="kc3note">{d.log.rows.length} rows, {d.log.rows.filter((r: Json) => r.status !== "pass").length} flagged.</p>
          : <p className="kc3note">No test log yet. Enter or import it under Inputs &amp; test log (Fill example builds one from the prediction).</p>}
      </Panel>
    </div>
    {logPlot && <KChart title="Test log · shaft vibration" sub="Measured against predicted and the limit" data={logPlot} height={280}
      layout={{ xaxis: { title: "Time t [min]" }, yaxis: { title: "Vibration [µm pk-pk]" } }} />}
  </div>;

  // ------------------------------------------------------------ tab: inputs & test log
  const inputs = () => <SplitLayout page="mrt" left={
    <InputsPanel page="mrt">
      <Fold id="acc" title="Acceptance inputs" help="c3-mrt-acc" meta={foldMeta(acc.filter((a) => a.status === "pass").length, acc.filter((a) => a.status === "attention").length, acc.filter((a) => a.status === "fail").length)}>
        <Field label="Measured runout" value={opt.runout_measured_um ?? null} unit="µm" nd={1} nullable placeholder="not measured" hint="Mechanical + electrical, slow roll" onChange={(v) => setO({ runout_measured_um: nul(v) })} />
        <Field label="Predicted runout" value={opt.runout_um ?? 4} unit="µm" nd={1} hint="Added to the 1X response (unfiltered)" onChange={(v) => setO({ runout_um: nul(v) })} />
        <Field label="Noise at 1 m" value={opt.noise_dba ?? null} unit="dBA" nd={0} nullable placeholder="not measured" onChange={(v) => setO({ noise_dba: nul(v) })} />
        <Field label="Bearing metal limit" value={opt.bearing_temp_limit_c ?? 105} unit="°C" nd={0} onChange={(v) => setO({ bearing_temp_limit_c: nul(v) })} />
        <Field label="Trip set point" value={opt.trip_setpoint_rpm ?? null} unit="rpm" nd={0} nullable placeholder={kfmt(d.speeds.trip_rpm, 0).replace(/ /g, "")} hint="Blank: 1.10 × MCS" onChange={(v) => setO({ trip_setpoint_rpm: nul(v) })} />
        <Field label="Trip measured" value={opt.trip_measured_rpm ?? null} unit="rpm" nd={0} nullable placeholder="not measured" onChange={(v) => setO({ trip_measured_rpm: nul(v) })} />
        <Field label="Dry gas seal primary vent reference" value={opt.dgs_primary_ref_nm3h ?? 4.5} unit="Nm³/h" nd={2} onChange={(v) => setO({ dgs_primary_ref_nm3h: nul(v) })} />
        <div className="kc3acts"><button className="kbtn pri" onClick={() => load()}>RE-EVALUATE</button></div>
      </Fold>
      <Fold id="urt" title="Unbalanced rotor response test" help="c3-mrt-urt" meta={<StatusMark s={d.urt.status} />}>
        <Field label="Trial multiple of Ur" value={opt.urt_multiple ?? 4} unit="-" nd={1} range={[2, 8]} hint="API 617: 2–8 × Ur" onChange={(v) => setO({ urt_multiple: nul(v) })} />
        <Field label="Trial radius" value={opt.urt_radius_mm ?? null} unit="mm" nd={0} nullable placeholder={kfmt(d.urt.radius_mm, 0).replace(/ /g, "")} hint="Blank: coupling hub radius" onChange={(v) => setO({ urt_radius_mm: nul(v) })} />
        <Field label="Measured critical" value={num(urt.critical_rpm) ?? null} unit="rpm" nd={0} nullable placeholder="not measured" hint={`Predicted ${kfmt(d.urt.predicted_critical_rpm, 0)} rpm (±5 %)`}
          onChange={(v) => setUrt({ ...urt, critical_rpm: v == null ? "" : String(v) })} />
        <div className="kfsub">Probe readings at MCS</div>
        {PROBES.map((k) => <Field key={k} label={T(k)} value={num(urt.amplitudes_um?.[k]) ?? null} unit="µm" nd={1} nullable
          placeholder={`${kfmt(d.urt.predicted_range_um[k].mcs[0], 1)}–${kfmt(d.urt.predicted_range_um[k].mcs[2], 1)}`} hint="pk-pk; the placeholder is the predicted range"
          onChange={(v) => setUrt({ ...urt, amplitudes_um: { ...urt.amplitudes_um, [k]: v == null ? "" : String(v) } })} />)}
        <div className="kc3acts"><button className="kbtn pri" onClick={() => load()}>EVALUATE URT</button></div>
        <p>Range = trial response ± residual response (unknown relative phase). The measured critical must lie within ±5 % of the prediction and the probe response at MCS within the range; the nameplate then shows “test”, otherwise “calc”.</p>
      </Fold>
      {leak && <Fold id="leak" title="Assembled gas leak test" help="c3-mrt-leak" meta={<StatusMark s={d.leak.status} />}>
        <Field label="Test gas" value={leak.gas} kind="text" wide onChange={(v) => setLeak({ ...leak, gas: String(v ?? "") })} />
        <Field label="Test pressure" value={leak.test_pressure_barg} unit="barg" nd={2} hint="Maximum sealing pressure" onChange={(v) => setLeak({ ...leak, test_pressure_barg: nul(v) })} />
        <Field label="Hold time" value={leak.hold_min} unit="min" nd={0} onChange={(v) => setLeak({ ...leak, hold_min: nul(v) })} />
        <Field label="Dry gas seal primary leakage reference" value={leak.dgs_primary_ref_nm3h} unit="Nm³/h" nd={2} onChange={(v) => setLeak({ ...leak, dgs_primary_ref_nm3h: nul(v) })} />
      </Fold>}
      <Fold id="equip" title="Test equipment" help="c3-mrt-equip" open={false} meta={<span>{d.train.components.filter((q: Json) => q.source === "contract").length} contract</span>}>
        {d.train.components.map((q: Json) => <Field key={q.key} label={q.name} value={q.source} options={[["shop", "Shop equipment"], ["contract", "Contract item"]]} hint={q.note}
          onChange={(v) => { const o = { ...opt, equipment: { ...(opt.equipment ?? {}), [q.key]: v } }; setOpt(o); load(o); }} />)}
        <p>Shop equipment is used for the test unless a contract item is selected; the drawing, the plan and the report follow the choice.</p>
      </Fold>
      <Fold id="insp" title="Post-test inspection" open={false} meta={foldMeta(d.inspection.filter((q: Json) => opt.inspection?.[q.key]).length)}>
        {d.inspection.map((q: Json) => <Field key={q.key} label={q.item} value={!!opt.inspection?.[q.key]} kind="bool" onChange={(v) => setO({ inspection: { ...(opt.inspection ?? {}), [q.key]: !!v } })} />)}
      </Fold>
    </InputsPanel>} right={<>
    <div className="kc3tools"><Seg value={sub} label="Section" onChange={setSub} items={[["log", "Test log"], ["coast", "Coast-down"], ["leak", "Gas leak test"], ["report", "Report data"], ["tags", "Instrument tags"]]} />
      <span style={{ flex: 1 }} />{busyLine}</div>
    <ErrLine text={err} />
    {sub === "log" && <EditGrid testid="mrt-log" title="Log sheet · 4 h run at MCS" sub={d.log ? <StatusMark s={d.log.status} /> : "one row every 15 min"} rows={log} max={520}
      mark={(_, i) => d.log?.rows[i]?.status} onCell={(i, k, v) => setLog(log.map((x, j) => (j === i ? { ...x, [k]: v } : x)))}
      empty="No rows yet: add rows, import a CSV or fill the example."
      tools={<>
        <button className="kbtn" onClick={() => setLog([...log, { time: hhmm(log.length * 30), N1: Math.round(d.speeds.mcs_rpm) }])}>ADD ROW</button>
        <button className="kbtn" onClick={exampleLog}>FILL EXAMPLE</button>
        <button className="kbtn" onClick={() => fileRef.current?.click()}>IMPORT CSV</button>
        <input ref={fileRef} type="file" accept=".csv,.txt" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) importCSV(f); e.target.value = ""; }} />
        <button className="kbtn" onClick={exportCSV} disabled={!log.length}>EXPORT CSV</button>
        <button className="kbtn" onClick={() => setLog([])} disabled={!log.length}>CLEAR</button>
        <button className="kbtn pri" onClick={() => load()}>EVALUATE</button></>}
      cols={[...LOGCOLS.map((k) => ({ key: k, label: k === "time" ? "Time" : k === "seq" ? "Sequence" : T(k), text: k === "time" || k === "seq", w: k === "time" || k === "seq" ? 64 : 58,
        unit: k === "time" ? "h:min" : k === "N1" ? "rpm" : PROBES.includes(k) ? "µm pk-pk" : k.endsWith("-Z") ? "µm" : /^T/.test(k) ? "°C" : k === "P_oil" ? "barg" : k.startsWith("SG") ? "Nm³/h" : "" })),
        { key: "_r", label: "Result", text: true, ro: (_r: Json, i: number) => (d.log?.rows[i] ? <span title={d.log.rows[i].flags.join("; ")}><StatusMark s={d.log.rows[i].status} /></span> : "") }]}
      foot={<span>Columns: {T("N1")} speed, {T("V1-X")}/{T("V1-Y")}/{T("V2-X")}/{T("V2-Y")} shaft vibration, {T("V5-Z")}/{T("V6-Z")} axial position, {T("TA1")}…{T("TA12")} bearing metal,
        {" "}{T("TD1")}/{T("TD2")} oil drain, {T("T_oil")} / {T("P_oil")} oil supply, {T("SG_DE")}/{T("SG_NDE")} seal vents, sequence (Seq 1–5 or nor). CSV headers may be the tags or the internal keys. Values as recorded (not converted).</span>} />}
    {sub === "coast" && <EditGrid testid="mrt-coast" title="Coast-down Bode points" rows={cd} onCell={(i, k, v) => setCd(cd.map((x, j) => (j === i ? { ...x, [k]: v } : x)))} empty="No points yet."
      tools={<><button className="kbtn" onClick={() => setCd([...cd, { speed_rpm: "", probe: "V1-X", amp_um: "", phase_deg: "" }])}>ADD POINT</button>
        <button className="kbtn" onClick={() => { const s = pr.speeds_rpm; setCd(s.filter((_: number, i: number) => i % 12 === 0).map((x: number) => { const i = s.indexOf(x); return { speed_rpm: Math.round(x), probe: "V1-X", amp_um: (pr.probes["V1-X"].amp_1x_um[i] * 1.1).toFixed(2), phase_deg: Math.round(pr.probes["V1-X"].phase_deg[i]) }; })); }}>FILL EXAMPLE</button>
        <button className="kbtn pri" onClick={() => load()}>EVALUATE</button></>}
      cols={[{ key: "speed_rpm", label: "Speed", unit: "rpm" }, { key: "probe", label: "Probe", text: true, w: 70 }, { key: "amp_um", label: "Amplitude", unit: "µm pk-pk" }, { key: "phase_deg", label: "Phase", unit: "°" }]}
      foot={<span>The measured critical speed from these points is compared with the prediction (Results tab and the check bar).</span>} />}
    {sub === "leak" && leak && <>
      <EditGrid testid="mrt-leak" title="Gas leak test readings" sub={<StatusMark s={d.leak.status} />} rows={leak.readings}
        onCell={(i, k, v) => setLeak({ ...leak, readings: leak.readings.map((x: Json, j: number) => (j === i ? { ...x, [k]: v } : x)) })}
        tools={<><button className="kbtn" onClick={() => setLeak({ ...leak, readings: [...leak.readings, { t_min: (Number(leak.readings[leak.readings.length - 1]?.t_min) || 0) + 15, joint_leak: false }] })}>ADD READING</button>
          <button className="kbtn pri" onClick={() => load()}>EVALUATE</button></>}
        cols={[{ key: "t_min", label: "Time", unit: "min" }, { key: "pressure_barg", label: "Pressure", unit: "barg" }, { key: "dgs_de_nm3h", label: "Seal vent DE", unit: "Nm³/h" },
          { key: "dgs_nde_nm3h", label: "Seal vent NDE", unit: "Nm³/h" }, { key: "joint_leak", label: "Joint leakage", text: true,
            ro: (r: Json, i: number) => <input type="checkbox" aria-label="Joint leakage" checked={!!r.joint_leak} onChange={(e) => setLeak({ ...leak, readings: leak.readings.map((x: Json, j: number) => (j === i ? { ...x, joint_leak: e.target.checked } : x)) })} /> }]} />
      <ResultTable title="Gas leak test checks" rows={d.leak.checks} mark={(q) => markOf(q.status)} cols={[{ key: "c", label: "Check", get: (q) => tidy(q.check), text: true, cls: () => "wrap" },
        { key: "v", label: "Value", get: (q) => v1(q.value, "", 2), text: false }, { key: "u", label: "Unit", get: (q) => q.unit ?? "", text: true, cls: () => "mut" }]} />
      <div className="krow">
        <Panel title="Procedure"><Steps items={d.leak.procedure.map((s: string) => tidy(s))} /></Panel>
        <Panel title="Retest rules"><Steps ordered={false} items={d.retest_rules.map((s: string) => tidy(s))} /></Panel>
      </div></>}
    {sub === "report" && <>
      <div className="krow">
        <ResultTable title="Report" sub="Status of each part" rows={[["Acceptance", d.status], ["URT", d.urt.status], ["Test log", d.log?.status ?? "review"], ["Gas leak test", d.leak.status]].map(([k, s]) => ({ k, s }))}
          mark={(q) => markOf(q.s)} cols={[{ key: "k", label: "Part", get: (q) => q.k, text: true }, { key: "s", label: "Result", get: (q) => <StatusMark s={q.s} />, text: true, csv: (q) => q.s }]}
          tools={<button className="kbtn pri" disabled={busy} onClick={report}>DOWNLOAD PDF</button>}
          foot={<span>Cover with the 2.5D test-train picture and the result summary, contents, set-up and instrument list with calibration, procedure and plan, lube-oil variation tests,
            trend, slow-roll compensated Bode, polar, orbits and shaft centreline, critical speeds and separation margins, spectra / waterfall / sub-synchronous screening, bearings and oil,
            acceptance, trip test and URT, the 15-min log, seal and gas leak tests, inspection, deviations, legend and sign-off. Document number, client and sign-off names: Instrument tags.</span>} />
        <EditGrid title="Instrument calibration" rows={d.instruments.map((r: Json) => ({ ...r, cal: opt.calibration?.[r.key] ?? "" }))}
          onCell={(i, _k, v) => setO({ calibration: { ...(opt.calibration ?? {}), [d.instruments[i].key]: v } })}
          cols={[{ key: "t", label: "Tag", text: true, ro: (r: Json) => <span className="mono">{T(r.key)}</span> }, { key: "i", label: "Instrument", text: true, ro: (r: Json) => r.instrument },
            { key: "cal", label: "Calibration", unit: "date / certificate", text: true, w: 170 }]} />
      </div>
      <EditGrid title="Deviations and non-conformances" rows={opt.deviations ?? []} empty="None recorded."
        onCell={(i, k, v) => setO({ deviations: opt.deviations.map((y: Json, j: number) => (j === i ? { ...y, [k]: v } : y)) })}
        tools={<button className="kbtn" onClick={() => setO({ deviations: [...(opt.deviations ?? []), { item: "", description: "", disposition: "" }] })}>ADD DEVIATION</button>}
        cols={[{ key: "item", label: "Item", text: true, w: 90 }, { key: "description", label: "Description", text: true, w: 280 }, { key: "disposition", label: "Disposition", text: true, w: 180 },
          { key: "_x", label: "", text: true, ro: (_r: Json, i: number) => <button className="kbtn" aria-label="Remove" onClick={() => setO({ deviations: opt.deviations.filter((_: Json, j: number) => j !== i) })}>×</button> }]} />
      <EditGrid title="Inspection findings" rows={d.inspection.map((q: Json) => ({ ...q, note: opt.inspection_notes?.[q.key] ?? "" }))}
        onCell={(i, _k, v) => setO({ inspection_notes: { ...(opt.inspection_notes ?? {}), [d.inspection[i].key]: v } })}
        cols={[{ key: "item", label: "Item", text: true, ro: (q: Json) => q.item }, { key: "note", label: "Finding / remark", text: true, w: 320 }]} />
    </>}
    {sub === "tags" && <KTagsPanel project={c.project} setProject={c.setProject} groups={["vibration", "temperature", "lube oil", "seal gas", "speed"]} />}
  </>} />;

  // ------------------------------------------------------------ tab: test train
  const train = () => <div className="kscroll tpage mrtpage kc3anim">
    <Panel title="Test train" sub="Animated run of the speed-time plan"><TrainAnim key={`${d.plan.duration_min}-${d.train.components.length}`} d={d} T={T} /></Panel>
    <div className="krow">
      <Panel title="Procedure" sub="Driver type and gear ratio come from the Design basis and the Torsional train inputs"><Steps items={d.procedure.map((s: string) => tidy(s))} /></Panel>
    </div>
    <ResultTable title="Test sequence" rows={d.plan.segments} max={520} csvName="mrt_sequence" cols={[
      { key: "ph", label: "Phase", text: true, get: (s) => <span className="kc3st"><i style={{ display: "inline-block", width: 10, height: 10, background: PHASE_COL[s.phase] }} />{PHASE_LABEL[s.phase] ?? s.phase}</span>, csv: (s) => PHASE_LABEL[s.phase] ?? s.phase },
      { key: "a", label: "Activity", get: (s) => s.label, text: true, cls: () => "wrap" }, { key: "t0", label: "Start", get: (s) => s.t0_min, unit: "min", nd: 0 }, { key: "t1", label: "End", get: (s) => s.t1_min, unit: "min", nd: 0 },
      { key: "n0", label: "Speed from", get: (s) => s.n0_rpm, unit: "rpm", nd: 0 }, { key: "n1", label: "to", get: (s) => s.n1_rpm, unit: "rpm", nd: 0 },
      { key: "o", label: "Oil supply T / P", get: (s) => `${OIL[s.oil_t] ?? s.oil_t} / ${OIL[s.oil_p] ?? s.oil_p}`, text: true },
      { key: "c", label: "", get: (s) => (s.critical ? "passes a critical speed" : ""), text: true, cls: (s) => (s.critical ? "x" : "") }]}
      foot={<span>Oil supply: T {kfmt(d.oil.t.min, 0)} / {kfmt(d.oil.t.nor, 0)} / {kfmt(d.oil.t.max, 0)} °C, P {kfmt(d.oil.p.min, 2)} / {kfmt(d.oil.p.nor, 2)} / {kfmt(d.oil.p.max, 2)} barg (minimum / normal / maximum).</span>} />
  </div>;

  // ------------------------------------------------------------ tab: plots
  const plotsTab = () => plots && <div className="kscroll">
    <div className="kc3row2">
      <KChart title="Speed vs time" sub="Speed-time plan with the critical speeds" data={plots.speed} layout={{ xaxis: { title: "Time t [h]" }, yaxis: { title: "Speed N [rpm]" } }} />
      <KChart title="Lube-oil supply" sub="Temperature and pressure along the plan" data={plots.oil} layout={{ xaxis: { title: "Time t [h]" }, yaxis: { title: "Oil temperature T [°C]" }, yaxis2: { title: "Oil pressure p [barg]" } }} />
    </div>
    <p className="kc3note">Synchronous response to the allowable residual unbalance (6350 W/N per journal: {pr.residual_unbalance_g_mm.map((u: number) => kfmt(u, 0)).join(" / ")} g·mm, static at the
      centre of mass plus a couple) from the rotor FE model with speed-dependent bearing coefficients; unfiltered = 1X with {kfmt(pr.runout_um, 1)} µm runout and small residuals.</p>
    <div className="kc3row2">
      <KChart title="Bode · amplitude" data={plots.amp} layout={{ xaxis: { title: "Speed N [rpm]" }, yaxis: { title: "Amplitude [µm pk-pk]" } }} />
      <KChart title="Bode · 1X phase" data={plots.phase} layout={{ xaxis: { title: "Speed N [rpm]" }, yaxis: { title: "Phase lag φ [°]" } }} />
      <KChart title="Polar (1X)" data={plots.polar} height={320} layout={{ xaxis: { title: "Real [µm]" }, yaxis: { title: "Imaginary [µm]" } }} />
      <KChart title="Orbits (1X)" sub="At MCS and trip" data={plots.orbit} height={320} layout={{ xaxis: { title: "x [µm]" }, yaxis: { title: "y [µm]", scaleanchor: "x" } }} />
      <KChart title="Shaft centreline" sub="In the bearing clearance" data={plots.cl} height={320} layout={{ xaxis: { title: "x [µm]" }, yaxis: { title: "y [µm]" } }} />
      <Panel title="Waterfall" sub="At six speeds"><Waterfall wf={pr.waterfall} mcs={d.speeds.mcs_rpm} /></Panel>
      <KChart title="Bearing metal temperature" sub="Normal oil" data={plots.temp} layout={{ xaxis: { title: "Speed N [rpm]" }, yaxis: { title: "Babbitt temperature T [°C]" } }} />
      <KChart title="URT · predicted response" sub="With the trial unbalance; bars: range at MCS" data={plots.urt} layout={{ xaxis: { title: "Speed N [rpm]" }, yaxis: { title: "1X [µm pk-pk]" } }} />
    </div>
  </div>;

  return (
    <KitPage id="mrt">
      <TestPageStyle />
      {d?.trace && <Register traces={[d.trace]} />}
      {header}{bar}
      {tab === "inputs" ? inputs() : tab === "train" ? train() : tab === "plots" ? plotsTab() : tab === "how" ? <div className="kscroll content-06"><Trace trace={d.trace} /></div> : results()}
      <div className="capture" aria-hidden="true"><TrainAnim d={d} T={T} still svgRef={(e) => { capRef.current = e; }} /></div>
    </KitPage>
  );
}
