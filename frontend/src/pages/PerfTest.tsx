import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { Trace } from "./common";
import { Register, Val } from "../components/Calc";
import { fmt, type Json } from "../api";
import { LiveChart, type Series } from "../components/LiveChart";
import { safeName, saveFrom, toast } from "../files";
import { svgToPng, TestPageStyle, tidy, useTags } from "../components/testTags";
import { CheckBar, EmptyState, Field, Fold, InputsPanel, KitPage, KpiStrip, markOf, PageHeader, Panel, ResultTable, Seg, Skeleton, SplitLayout, kfmt,
  colsOf, usePageTab, type KItem } from "../kit/kit";
import { BlurText, EditGrid, ErrLine, KChart, KTagsPanel, KvTable, StatusMark, Steps, tracesOf } from "./kc3";
import { Arrow, Block, layout, TagCard, TrainScene, type TrainSpec } from "../components/TrainScene";

// Shop performance test to ASME PTC 10-2022, backend testing/ptc10.py: Type 1 / Type 2 test design with
// every test-gas combination screened, an animated 2.5D closed loop (gas flow, seal-gas system, surge),
// the test log (simulated example or measured), data reduction, conversion, uncertainty, curves, acceptance and the PDF.
// 0.7.3: built with the page kit (test design and log on one tab, results, the animated loop, curves).

type Ctx = { project: Json; results: Json; casing: number; setProject: (p: Json) => void; running?: boolean; stale?: boolean; run?: (p: Json) => Promise<void> };
const LINE = ["#0b5cad", "#2e9e6b", "#d1782a", "#7b3fb5", "#c0392b"];
// [field, tag key, unit]
const COLS: [string, string, string][] = [["point", "", "Point"], ["n_rpm", "N1", "rpm"], ["p1_bara", "p1", "bara"], ["t1_c", "t1", "°C"], ["p2_bara", "p2", "bara"], ["t2_c", "t2", "°C"],
  ["dp_kpa", "dp", "kPa"], ["pu_bara", "pu", "bara"], ["tu_c", "tu", "°C"], ["heat_loss_kw", "qloss", "kW (blank = estimate)"],
  ["fl_p1", "p1", "fluct %"], ["fl_t1", "t1", "fluct %"], ["fl_p2", "p2", "fluct %"], ["fl_q", "dp", "flow fluct %"], ["fl_n", "N1", "fluct %"], ["fl_eta", "", "η fluct %"]];
const METHODS: [string, string][] = [["sandberg_colby", "Sandberg-Colby"], ["schultz", "Schultz"], ["path", "Path integration"]];
const MEM: Record<string, Json> = {};
const post = async (url: string, body: unknown) => {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? r.statusText);
  return r.json();
};
const pct = (v: number) => `${v >= 0 ? "+" : ""}${fmt(v, 2)} %`;
const lerp = (a: number, b: number, f: number) => a + (b - a) * f;
const tcol = (f: number) => { const k = Math.max(0, Math.min(1, f)); return `rgb(${Math.round(lerp(43, 214, k))},${Math.round(lerp(123, 69, k))},${Math.round(lerp(214, 58, k))})`; };

// ---------------------------------------------------------------- animated closed loop
type Pt = [number, number];
type TFn = (k: string) => string;
/** Point at fraction s (0..1, wrapping) along a polyline, with the segment index and its local fraction. */
function along(P: Pt[], s: number): { p: Pt; seg: number; f: number } {
  const L = P.slice(1).map((p, i) => Math.hypot(p[0] - P[i][0], p[1] - P[i][1]));
  let d = ((s % 1) + 1) % 1 * L.reduce((x, y) => x + y, 0);
  for (let i = 0; i < L.length; i++) { if (d <= L[i]) { const f = d / L[i]; return { p: [lerp(P[i][0], P[i + 1][0], f), lerp(P[i][1], P[i + 1][1], f)], seg: i, f }; } d -= L[i]; }
  return { p: P[0], seg: 0, f: 0 };
}
const smooth = (f: number) => f * f * (3 - 2 * f);
const MULS = [10, 30, 60, 120, 300];
const FL: [string, string, number][] = [["fl_p1", "Inlet pressure", 2.0], ["fl_t1", "Inlet temperature", 0.3], ["fl_p2", "Discharge pressure", 2.0],
  ["fl_q", "Inlet volume flow", 0.5], ["fl_n", "Speed", 0.5], ["fl_eta", "Polytropic efficiency", 0.5]];

type Ev = { kind: string; label: string; t0: number; t1: number; li: number; k: number };
type Op = { q: number; h: number; eta: number; p1: number; t1: number; p2: number; t2: number; m: number; w: number; n: number; dp: number; valve: number; asv: number;
  fl: number; surge: boolean; loopP: number; rec: boolean };

/** Shop test sequence on a minutes timeline: charge, start-up, mechanical run, each speed line point by point
 * (throttle, stabilise, record; surge approach after the last point), vent and coast-down. */
function buildSeq(lines: Json[], coastS: number): Ev[] {
  const ev: Ev[] = []; let t = 0;
  const add = (kind: string, label: string, dur: number, li = 0, k = 0) => { ev.push({ kind, label, t0: t, t1: t + dur, li, k }); t += dur; };
  add("charge", "Purge and charge the loop with test gas", 15);
  add("start", "Start-up to the first test speed", 6);
  add("mech", "Mechanical run until bearing and seal readings are stable", 30);
  lines.forEach((ln, li) => {
    if (li) add("speed", `Change speed to the ${fmt(ln.speed_frac * 100, 0)} % line`, 4, li, 0);
    ln.rs.forEach((r: Json, k: number) => {
      add("throttle", `${fmt(ln.speed_frac * 100, 0)} % line · throttle to ${r.point}`, 3, li, k);
      add("stab", `${fmt(ln.speed_frac * 100, 0)} % line · ${r.point} stabilising (heat balance)`, 8, li, k);
      add("record", `${fmt(ln.speed_frac * 100, 0)} % line · recording ${r.point}`, 5, li, k);
      if (r.surge) { add("surge", `${fmt(ln.speed_frac * 100, 0)} % line · surge approach, anti-surge valve opens`, 1.5, li, k); add("recover", "Open the throttle valve, close the anti-surge valve", 2, li, k); }
    });
  });
  add("vent", "Open the outlet valve and vent to about 2 barg", 6, lines.length - 1, 0);
  add("coast", "Trip and coast-down", Math.max(coastS / 60, 2), lines.length - 1, 0);
  return ev;
}

function stateAt(t: number, seq: Ev[], lines: Json[], tm: number): { op: Op; ev: Ev; f: number } {
  let i = 0; while (i < seq.length - 1 && t >= seq[i].t1) i++;
  const ev = seq[i], f = Math.max(0, Math.min(1, (t - ev.t0) / (ev.t1 - ev.t0 || 1)));
  const P = (li: number, k: number): Op => { const ln = lines[li], r = ln.rs[Math.min(k, ln.rs.length - 1)], rd = r.reading ?? {}, n = ln.rs.length;
    return { q: r.test.qv_m3_h, h: r.test.head_kj_kg, eta: r.test.eta_p, p1: r.test.P01_bara, t1: r.test.T01_c, p2: r.test.P02_bara, t2: r.test.T02_c, m: r.test.m_kg_s,
      w: r.test.shaft_power_kw, n: r.test.n_rpm, dp: rd.dp_kpa ?? 0, valve: 100 - 72 * k / Math.max(n - 1, 1), asv: 0, fl: 0, surge: false, loopP: 1, rec: false }; };
  const mix = (A: Op, B: Op, g: number): Op => Object.fromEntries(Object.keys(A).map((k) => [k, typeof (A as Json)[k] === "number" ? lerp((A as Json)[k], (B as Json)[k], g) : (B as Json)[k]])) as Op;
  const first = P(0, 0);
  const amb: Op = { ...first, q: 0, h: 0, w: 0, n: 0, dp: 0, p2: first.p1, t2: first.t1, m: 0, valve: 100 };
  let op: Op;
  switch (ev.kind) {
    case "charge": op = { ...amb, p1: lerp(1.0, first.p1, smooth(f)), p2: lerp(1.0, first.p1, smooth(f)), loopP: f }; break;
    case "start": { const g = smooth(f); op = { ...first, n: first.n * g, q: first.q * g, h: first.h * g * g, w: first.w * g ** 3, m: first.m * g, dp: first.dp * g * g,
      p2: first.p1 + (first.p2 - first.p1) * g * g, t2: first.t1 + (first.t2 - first.t1) * g * g }; break; }
    case "mech": op = first; break;
    case "speed": { const A = P(ev.li - 1, lines[ev.li - 1].rs.length - 1), B = P(ev.li, 0); op = mix({ ...A, valve: 100 }, B, smooth(f)); break; }
    case "throttle": { const A = ev.k ? P(ev.li, ev.k - 1) : P(ev.li, 0); op = mix(A, P(ev.li, ev.k), smooth(f)); op.fl = 1; break; }
    case "stab": op = { ...P(ev.li, ev.k), fl: Math.exp(-3.2 * f) }; break;
    case "record": op = { ...P(ev.li, ev.k), fl: 0.04, rec: true }; break;
    case "surge": { const A = P(ev.li, ev.k), o = Math.sin(tm * 2 * Math.PI * 0.7); op = { ...A, q: A.q * (0.82 + 0.2 * o), h: A.h * (0.95 - 0.05 * Math.abs(o)), p2: A.p2 * (1 - 0.03 * Math.abs(o)),
      valve: A.valve - 6, asv: Math.min(100, 100 * f * 3), surge: true, fl: 1 }; break; }
    case "recover": { const A = P(ev.li, ev.k), B = P(Math.min(ev.li + 1, lines.length - 1), 0); op = mix({ ...A, asv: 100 }, { ...B, asv: 0, n: A.n, q: B.q * A.n / B.n, h: B.h * (A.n / B.n) ** 2 }, smooth(f)); break; }
    case "vent": { const A = P(ev.li, 0); op = { ...A, p1: lerp(A.p1, 3.0, f), p2: lerp(A.p2, 3.2, f), q: A.q * (1 - 0.3 * f), h: A.h * (1 - 0.6 * f), w: A.w * (1 - 0.8 * f), valve: 100, loopP: 1 - 0.7 * f }; break; }
    default: { const A = P(ev.li, 0), g = 1 - smooth(f); op = { ...A, n: A.n * g, q: A.q * g * 0.6, h: A.h * g * g * 0.3, w: 0, m: A.m * g * 0.4, dp: A.dp * g * g * 0.3, p1: 3.0, p2: 3.0 + 0.4 * g * g, valve: 100, loopP: 0.3 }; }
  }
  if (op.fl > 0.001) {   // process noise while the point settles
    const z = (k: number) => Math.sin(tm * (1.3 + k * 0.37) + k * 2.1) * 0.6 + Math.sin(tm * (3.1 + k * 0.53) + k) * 0.4;
    op = { ...op, p1: op.p1 * (1 + 0.012 * op.fl * z(1)), t1: op.t1 + 0.6 * op.fl * z(2), p2: op.p2 * (1 + 0.012 * op.fl * z(3)), q: op.q * (1 + (op.surge ? 0 : 0.008) * op.fl * z(4)), n: op.n * (1 + 0.003 * op.fl * z(5)) };
  }
  return { op, ev, f };
}

function LoopAnim({ s, d, T, spec, still, svgRef }: { s: Json; d: Json; T: TFn; spec: TrainSpec; still?: boolean; svgRef?: (e: SVGSVGElement | null) => void }) {
  const A = useMemo(() => layout(spec, 60), [spec]);
  const lines = useMemo(() => s.lines.filter((l: Json) => l.results?.some((r: Json) => r.test)).map((l: Json) => ({ ...l,
    rs: l.results.map((r: Json, i: number) => ({ ...r, reading: l.readings[i] })).filter((r: Json) => r.test) })), [s]);
  const seq = useMemo(() => buildSeq(lines, s.coastdown?.predicted_s ?? 300), [lines, s]);
  const dur = seq[seq.length - 1]?.t1 ?? 1;
  const tStill = useMemo(() => { const li = Math.max(0, lines.findIndex((l: Json) => Math.abs(l.speed_frac - 1) < 0.01));
    return seq.find((e) => e.kind === "record" && e.li === li && e.k === Math.floor((lines[li]?.rs.length ?? 1) / 2))?.t0 ?? 0; }, [seq, lines]);
  const t = useRef(still ? tStill + 1 : 0), tm = useRef(0.4), last = useRef(0), pos = useRef(Array.from({ length: 70 }, (_, i) => i / 70));
  const [mul, setMul] = useState(60);
  const [inst, setInst] = useState(false);       // tags on the drawing; the readings are listed beside the charts
  const [playing, setPlaying] = useState(false);
  const [, setFrame] = useState(0);
  const st = useRef({ mul }); st.current = { mul };
  useEffect(() => {
    if (!playing) return;
    let raf = 0, acc = 0;
    const f = (now: number) => {
      const dt = last.current ? Math.min((now - last.current) / 1000, 0.1) : 0; last.current = now;
      tm.current += dt;
      t.current = Math.min(t.current + dt * st.current.mul / 60, dur); if (t.current >= dur) setPlaying(false);
      const { op } = stateAt(t.current, seq, lines, tm.current);
      const qmax = lines[0]?.rs[0]?.test.qv_m3_h || 1;
      const spd = op.surge ? 0.16 * Math.sin(tm.current * 2 * Math.PI * 0.7) : 0.02 + 0.12 * Math.min(op.q / qmax, 1.4);
      pos.current = pos.current.map((p) => p + spd * dt);
      acc += dt; if (acc >= 1 / 30) { acc = 0; setFrame((k) => (k + 1) % 1e6); }
      raf = requestAnimationFrame(f);
    };
    raf = requestAnimationFrame(f);
    return () => { cancelAnimationFrame(raf); last.current = 0; };
  }, [playing, seq, lines, dur]);
  if (!lines.length) return <p className="muted">No test points to animate.</p>;

  const now = t.current;
  const { op, ev, f } = stateAt(now, seq, lines, tm.current);
  const ln = lines[ev.li], li = ev.li;
  const recorded: { li: number; r: Json }[] = seq.filter((e) => e.kind === "record" && e.t1 <= now).map((e) => ({ li: e.li, r: lines[e.li].rs[e.k] }));
  const gas = Object.keys(s.test_gas ?? {}).join("/") || "gas";
  const seal = s.seal_gas;
  const phi = tm.current * (op.n / 3000);
  const fl = (k: number) => op.fl * [0.9, 0.25, 0.95, 0.45, 0.25, 0.4][k] * 2.2;   // fluctuation % shown for the stability check
  const stableOk = FL.map(([, , lim], k) => fl(k) <= lim);
  const stabT = ev.kind === "stab" ? (ev.t1 - now) : 0;
  const hhmm = (m: number) => `${Math.floor(m / 60)}:${String(Math.floor(m % 60)).padStart(2, "0")}`;
  const purity = 95 + 4.6 * Math.min(1, now / 15);
  const sgv = op.n > 50 ? [0.4 + 1.1 * op.p1 / 10, 0.38 + 1.05 * op.p1 / 10] : [0.1, 0.1];
  // closed loop over the train: discharge -> throttle valve -> cooler -> orifice -> suction
  const c0 = A.casings[0], [gx] = A.dgs, [mx, mw] = A.motor;
  const [sx, sy] = c0.suction, [dx] = c0.discharge;
  const yA = 134, yT = 54, xR = gx + 96, xL = mx + 10, cx0 = (A.gear?.[0] ?? mx + mw) - 40, cx1 = cx0 + 230, fe = sx - 150;
  const LOOP: Pt[] = [[dx, sy], [dx, yA], [xR, yA], [xR, yT], [xL, yT], [xL, yA], [sx, yA], [sx, sy]];
  const hot = (seg: number, x: number) => seg <= 2 ? 1 : seg === 3 ? Math.max(0, Math.min(1, (x - cx0) / (cx1 - cx0))) : 0;
  const pts = LOOP.map((p) => p.join(",")).join(" ");
  const gid = still ? "ptc" : "pt";
  const loop = <g>
    <polyline points={pts} className="ts-pipe" stroke="#3b4652" strokeWidth="22" />
    <polyline points={pts} className="ts-pipe" stroke="#c9d1d8" strokeWidth="17" />
    <polyline points={pts} className="ts-pipe" stroke="#eef2f5" strokeWidth="4" opacity=".7" transform="translate(-3 -3)" />
    {/* gas flow coloured by temperature */}
    {op.loopP > 0.05 && pos.current.map((p, j) => { const q = along(LOOP, p); return <circle key={j} cx={q.p[0]} cy={q.p[1]} r="4.2" fill={tcol(hot(q.seg, q.p[0]))} opacity={0.95 * Math.min(1, op.loopP * 1.5)} />; })}
    {/* cooler on the return line, with cooling water */}
    <Block id="ptl" x={cx0} y={yT - 24} w={cx1 - cx0} h={48} d={14} f="comp">
      {Array.from({ length: Math.floor((cx1 - cx0 - 20) / 10) }, (_, j) => <line key={j} x1={cx0 + 10 + j * 10} x2={cx0 + 10 + j * 10} y1={yT - 20} y2={yT + 20} stroke="#33505f" strokeWidth="2" opacity=".7" />)}
      <rect x={(cx0 + cx1) / 2 - 58} y={yT - 9} width="116" height="18" rx="2" fill="#e8eef2" stroke="#455f72" strokeWidth=".6" />
      <text x={(cx0 + cx1) / 2} y={yT + 4} textAnchor="middle" className="ts-plate">{T("cooler")} {fmt(op.w * 0.92, 0)} kW</text></Block>
    <path d={`M${cx0 + 24} ${yT - 32} V${yT - 44} H${cx0 - 16}`} className="ts-flow" stroke="#3d8fd6" strokeDashoffset={-tm.current * 20} />
    <path d={`M${cx1 - 10} ${yT - 32} V${yT - 44} H${cx1 + 30}`} className="ts-flow" stroke="#d17a2a" strokeDashoffset={tm.current * 20} />
    {/* throttle valve on the riser and anti-surge recycle around it */}
    <path d={`M${xR} ${yA - 14} H${xR + 44} V${yT + 14} H${xR}`} className="ts-pipe" stroke={op.asv > 1 ? "#c0392b" : "#8e9aa5"} strokeWidth="7" strokeDasharray={op.asv > 1 ? "9 6" : undefined} strokeDashoffset={-tm.current * 40} />
    {([[xR, (yA + yT) / 2, op.valve, "#0b5cad"], [xR + 44, (yA + yT) / 2, op.asv, op.asv > 1 ? "#c0392b" : "#5b6878"]] as [number, number, number, string][]).map(([vx, vy, o, c], j) => <g key={j}>
      <polygon points={`${vx - 11},${vy - 11} ${vx + 11},${vy - 11} ${vx - 11},${vy + 11} ${vx + 11},${vy + 11}`} transform={`rotate(90 ${vx} ${vy})`} fill="#f4f6f8" stroke="#1f2a35" strokeWidth="1.3" />
      <line x1={vx} y1={vy} x2={vx - 20} y2={vy} stroke="#1f2a35" strokeWidth="2" /><rect x={vx - 34} y={vy - 8} width="14" height="16" rx="2" fill={c} />
      <rect x={vx - 34} y={vy + 10} width="14" height="3" fill="var(--line)" /><rect x={vx - 34} y={vy + 10} width={14 * o / 100} height="3" fill="#2e9e6b" /></g>)}
    {/* orifice flow element, gas analyser and gas charging */}
    {/* flow element as an in-line spool with flanges */}
    <rect x={fe - 30} y={yA - 15} width="60" height="30" rx="4" fill={`url(#${gid}-c-steel)`} stroke="#1f2a35" strokeWidth=".9" />
    <rect x={fe - 34} y={yA - 18} width="6" height="36" rx="1" fill="#9aa4ad" stroke="#1f2a35" strokeWidth=".7" /><rect x={fe + 28} y={yA - 18} width="6" height="36" rx="1" fill="#9aa4ad" stroke="#1f2a35" strokeWidth=".7" />
    <rect x={fe - 2} y={yA + 15} width="4" height="6" fill="#1f2a35" />
    <text x={fe} y={yA - 26} textAnchor="middle" className="ts-lab">FLOW ELEMENT</text><text x={fe} y={yA - 38} textAnchor="middle" className="ts-sub">orifice β {fmt(s.setup.beta, 3)}</text>
    {/* gas charging bottle with its valve */}
    <path d={`M${xL + 63} ${yA + 8} V${yA + 34}`} stroke="#6d757e" strokeWidth="3" />
    <polygon points={`${xL + 66},${yA + 22} ${xL + 80},${yA + 15} ${xL + 80},${yA + 29}`} fill="#f4f6f8" stroke="#1f2a35" strokeWidth=".9" />
    <polygon points={`${xL + 94},${yA + 22} ${xL + 80},${yA + 15} ${xL + 80},${yA + 29}`} fill="#f4f6f8" stroke="#1f2a35" strokeWidth=".9" />
    <rect x={xL + 47} y={yA + 34} width="32" height="62" rx="14" fill={`url(#${gid}-c-cab)`} stroke="#1f2a35" strokeWidth=".9" />
    <rect x={xL + 57} y={yA + 28} width="12" height="8" rx="2" fill="#9aa4ad" stroke="#1f2a35" strokeWidth=".6" />
    <text x={xL + 63} y={yA + 70} textAnchor="middle" className="ts-plate">{gas}</text><text x={xL + 40} y={yA + 56} textAnchor="end" className="ts-lab">GAS CHARGING</text>
    {/* labels and flow arrows */}
    <text x={(cx0 + cx1) / 2} y={yT - 38} textAnchor="middle" className="ts-lab">GAS COOLER</text>
    <text x={xR - 46} y={(yA + yT) / 2 - 4} textAnchor="end" className="ts-lab">CONTROL VALVE</text><text x={xR - 46} y={(yA + yT) / 2 + 9} textAnchor="end" className="ts-sub">with anti-surge bypass</text>
    {op.loopP > 0.05 && !op.surge && <g>
      <Arrow x={(cx1 + xR) / 2} y={yT} dir="l" c="#d6453a" /><Arrow x={(xL + cx0) / 2} y={yT} dir="l" c="#2f7fc9" /><Arrow x={(xL + fe) / 2} y={yA} dir="r" c="#2f7fc9" />
      <Arrow x={(dx + xR) / 2} y={yA} dir="r" c="#d6453a" /><Arrow x={sx} y={yA + 34} dir="d" c="#2f7fc9" /><Arrow x={dx} y={yA + 40} dir="u" c="#d6453a" /><Arrow x={xR} y={yT + 14} dir="u" c="#d6453a" /></g>}

  </g>;
  const over = <g>
    <TagCard x={xL + 120} y={yA + 18} title="Driver" w={140} to={[mx + mw / 2 - 5, A.YD - 100]} rows={[[T("N1"), `${fmt(op.n, 0)} rpm`], [T("power"), `${fmt(op.w, 0)} kW`]]} />
    <TagCard x={fe - 236} y={yA + 18} title="Flow element" w={156} rh={15} to={[fe, yA + 16]} rows={[[T("dp"), `${fmt(op.dp, 2)} kPa`], [T("tu"), `${fmt(op.t1, 1)} °C`], [T("gas"), `${fmt(purity, 1)} %`, "#a08f5c"]]} />
    <TagCard x={sx - 206} y={yA + 18} title="Compressor flanges" w={160} rh={15} to={[sx - 12, yA + 34]} rows={[[T("p1"), `${fmt(op.p1, 3)} bara`], [T("t1"), `${fmt(op.t1, 2)} °C`],
      [T("p2"), `${fmt(op.p2, 3)} bara`, "#c0392b"], [T("t2"), `${fmt(op.t2, 2)} °C`, "#c0392b"]]} />
    <TagCard x={xR - 214} y={yT + 18} title="Control valves" w={176} rh={15} to={[xR - 34, (yA + yT) / 2]} rows={[[T("valve"), `${fmt(op.valve, 0)} % open`, "#2e9e6b"], [T("asv"), `${fmt(op.asv, 0)} %`, op.asv > 1 ? "#c0392b" : "#5b6878"]]} />
    <TagCard x={gx - 30} y={yA + 18} title="Seal gas" w={176} rh={15} to={[gx + 60, A.Y - 110]} rows={[[T("SG_DE"), `${fmt(sgv[0], 2)} Nm³/h`, "#56b4e9"], [T("SG_NDE"), `${fmt(sgv[1], 2)} Nm³/h`, "#56b4e9"], [T("SG_P"), `${fmt(op.p1 + 1.5, 2)} bara`, "#e69f00"]]} />
    <TagCard x={A.console[0]} y={A.console[1] - 104} title="Lube oil" w={176} rh={15} to={[A.console[0] + 90, A.console[1] - 6]} rows={[[T("T_oil"), "45.0 °C", "#3d8fd6"], [T("P_oil"), `${fmt(op.n > 50 ? 1.6 : 0.2, 2)} barg`, "#3d8fd6"]]} />
    {op.rec && <g><rect x={c0.x + 70} y={A.Y + 96} width={c0.w - 140} height="22" rx="3" fill="#0b5cad" opacity=".92" /><text x={c0.x + c0.w / 2} y={A.Y + 111} textAnchor="middle" className="ts-name">● RECORDING {lines[li].rs[ev.k].point}</text></g>}
    {op.surge && <g><rect x={c0.x + 70} y={A.Y + 96} width={c0.w - 140} height="22" rx="3" fill="#c0392b" opacity=".95" className="blink" /><text x={c0.x + c0.w / 2} y={A.Y + 111} textAnchor="middle" className="ts-name">SURGE · ANTI-SURGE VALVE OPEN</text></g>}
  </g>;
  const stage = <TrainScene id={gid} t={spec} a={A} phiD={phi / Math.max(spec.ratio ?? 1, 1)} phiC={phi} flow={tm.current * 30} running={op.n > 50} hz={op.n / Math.max(spec.ratio ?? 1, 1) / 60}
    top={loop} over={inst || still ? over : undefined} svgRef={svgRef} />;
  if (still) return stage;

  const all: { l: Json; c: string }[] = lines.map((l: Json, j: number) => ({ l, c: LINE[j % 5] }));
  const recS = (key: string, sc = 1): Series[] => all.map(({ c }, j: number) => { const pts = recorded.filter((x) => x.li === j).map((x) => x.r.test).sort((a: Json, b: Json) => a.qv_m3_h - b.qv_m3_h);
    return { x: pts.map((p: Json) => p.qv_m3_h), y: pts.map((p: Json) => p[key] * sc), color: c, dots: true, width: 1.6, name: `${fmt(lines[j].speed_frac * 100, 0)} %` }; }).filter((x) => x.x.length);
  const predS = (key: string, sc = 1): Series[] => all.map(({ l, c }) => ({ x: l.predicted_test.map((p: Json) => p.qv_m3_h), y: l.predicted_test.map((p: Json) => p[key] * sc), color: c, dash: true, width: 1 }));
  // fluctuation trend over the last 10 test minutes
  const win = Array.from({ length: 61 }, (_, k) => now - 10 + k / 6).filter((x) => x >= 0);
  const hist = win.map((x) => stateAt(x, seq, lines, tm.current - (now - x) * 60 / Math.max(mul, 1)).op);
  const ref = { p1: op.p1, p2: op.p2, q: op.q || 1, n: op.n || 1 };
  return (
    <div className="mrt-anim">
      <div className="mrt-stage-wrap">
        <div className={`mrt-banner ${op.surge ? "crit" : ""}`} style={{ borderLeftColor: op.surge ? "#c0392b" : op.rec ? "#2e9e6b" : "#0b5cad" }}>
          <b>{ev.label}</b><span className="mono small">{hhmm(now)} / {hhmm(dur)} h:min · {gas} closed loop · Type {d.test_type}</span>
        </div>
        {stage}
        <div className="mrt-controls">
          <button className="kbtn pri" onClick={() => { if (t.current >= dur) t.current = 0; setPlaying(!playing); }}>{playing ? "PAUSE" : now > 0 && now < dur ? "RESUME" : "PLAY TEST"}</button>
          <button className="kbtn" onClick={() => { t.current = 0; setPlaying(false); setFrame((k) => k + 1); }}>RESET</button>
          <button className={`kbtn ${inst ? "pri" : ""}`} onClick={() => setInst(!inst)}>{inst ? "HIDE TAGS" : "SHOW TAGS ON THE DRAWING"}</button>
          <div className="kseg">{MULS.map((m) => <button key={m} className={mul === m ? "on" : ""} onClick={() => setMul(m)}>{m}×</button>)}</div>
          <div className="kseg">{lines.map((l: Json, j: number) => <button key={j} className={li === j ? "on" : ""} onClick={() => { t.current = seq.find((e) => e.li === j && e.kind === "throttle")?.t0 ?? 0; setFrame((k) => k + 1); }}>
            {fmt(l.speed_frac * 100, 0)} %</button>)}</div>
          <input type="range" className="mrt-scrub" min={0} max={dur} step={0.1} value={now} onChange={(e) => { t.current = Number(e.target.value); setFrame((k) => k + 1); }} aria-label="Test time" />
        </div>
        <div className="mrt-live-row" style={{ marginTop: 12 }}>
          <div>
          <LiveChart fit title={`Test map · ${gas} · ${fmt(ln.speed_frac * 100, 0)} % line ${fmt(op.n, 0)} rpm`} xl="Inlet volume flow (m³/h)" yl="Polytropic head (kJ/kg)" h={220} legend={false}
            series={[...predS("head_kj_kg"), ...recS("head_kj_kg")]}
            markers={op.n > 50 ? [{ x: op.q, y: op.h, color: op.surge ? "#c0392b" : "#0c1a2b", label: op.surge ? "surge" : "operating point" }] : []} />
          <div className="lc-legend">{all.map(({ l, c }, j) => <span key={j}><i style={{ background: c }} />{fmt(l.speed_frac * 100, 0)} % speed</span>)}<span>dashed = predicted, dots = recorded</span></div>
          </div>
          <LiveChart fit title="Polytropic efficiency" xl="Inlet volume flow (m³/h)" yl="ηp (%)" h={220} legend={false}
            series={[...predS("eta_p", 100), ...recS("eta_p", 100)]} markers={op.n > 50 && op.h > 1 ? [{ x: op.q, y: op.eta * 100, color: "#0c1a2b" }] : []} />
        </div>
        <div className="mrt-live-row" style={{ marginTop: 10 }}>
          <LiveChart fit title="Shaft power" xl="Inlet volume flow (m³/h)" yl="Shaft power (kW)" h={200} legend={false}
            series={recS("shaft_power_kw")} markers={op.n > 50 ? [{ x: op.q, y: op.w, color: "#0c1a2b" }] : []} />
          <div>
          <LiveChart title="Fluctuation over the last 10 min (deviation from the current reading)" xl="Test time (min)" yl="Deviation (%)" h={200} yrange={[-2.5, 2.5]} xr={[Math.max(now - 10, 0), Math.max(now, 10)]} legend={false}
            hlines={[{ y: 0.5, color: "#c0392b", label: "flow / speed limit ±0.5 %" }, { y: -0.5, color: "#c0392b" }]}
            series={[{ x: win, y: hist.map((h) => (h.p1 / ref.p1 - 1) * 100), color: "#0b5cad", name: T("p1"), width: 1.2 }, { x: win, y: hist.map((h) => (h.p2 / ref.p2 - 1) * 100), color: "#c0392b", name: T("p2"), width: 1.2 },
              { x: win, y: hist.map((h) => (h.q / ref.q - 1) * 100), color: "#2e9e6b", name: "flow", width: 1.2 }, { x: win, y: hist.map((h) => (h.n / ref.n - 1) * 100), color: "#7b3fb5", name: T("N1"), width: 1.2 }]} />
          <div className="lc-legend"><span><i style={{ background: "#0b5cad" }} />{T("p1")}</span><span><i style={{ background: "#c0392b" }} />{T("p2")}</span>
            <span><i style={{ background: "#2e9e6b" }} />flow</span><span><i style={{ background: "#7b3fb5" }} />{T("N1")} speed</span><span><i className="dash" />limit ±0.5 %</span></div>
          </div>
        </div>
      </div>
      <aside className="mrt-side">
        <div className="pt-phase"><b className="small">{ev.kind === "stab" ? `Stabilising · ${fmt(stabT, 1)} min to go` : ev.kind === "record" ? "Recording the point (scans averaged)" : ev.label}</b>
          <div className="bar"><i style={{ width: `${f * 100}%` }} /></div>
          <div className="pt-stab">{FL.map(([, lab, lim], k) => <Fragment key={k}><span>{lab}</span><span className="mono">{fmt(fl(k), 2)} % / {lim} %</span>
            <span className={stableOk[k] ? "ok" : "no"}>{stableOk[k] ? "stable" : "settling"}</span></Fragment>)}</div></div>
        <div className="pt-kpi">{([["Speed", `${fmt(op.n, 0)} rpm`], ["Inlet flow", `${fmt(op.q, 0)} m³/h`], ["Mass flow", `${fmt(op.m, 2)} kg/s`],
          ["p1 / p2", `${fmt(op.p1, 2)} / ${fmt(op.p2, 2)} bar`], ["t1 / t2", `${fmt(op.t1, 1)} / ${fmt(op.t2, 1)} °C`], ["Head", `${fmt(op.h, 1)} kJ/kg`],
          ["η polytropic", `${fmt(op.eta * 100, 2)} %`], ["Shaft power", `${fmt(op.w, 0)} kW`]] as [string, string][]).map(([l, x]) =>
          <div key={l}><b>{x}</b><span>{l}</span></div>)}</div>
        <div className="card"><h3>Recorded points ({recorded.length})</h3><div className="scroll" style={{ maxHeight: 170 }}><table className="t small"><thead><tr><th>Line</th><th>Pt</th><th className="n">Flow<span className="u">m³/h</span></th><th className="n">Head<span className="u">kJ/kg</span></th><th className="n">ηp<span className="u">%</span></th></tr></thead>
          <tbody>{recorded.slice().reverse().map((x, j) => <tr key={j}><td>{fmt(lines[x.li].speed_frac * 100, 0)} %</td><td>{x.r.point}</td><td className="n">{fmt(x.r.test.qv_m3_h, 0)}</td>
            <td className="n">{fmt(x.r.test.head_kj_kg, 1)}</td><td className="n">{fmt(x.r.test.eta_p * 100, 2)}</td></tr>)}</tbody></table></div></div>
        <div className="card"><h3>Gas temperature</h3>
          <svg viewBox="0 0 260 30"><defs><linearGradient id="tg"><stop offset="0" stopColor={tcol(0)} /><stop offset="1" stopColor={tcol(1)} /></linearGradient></defs>
            <rect x="10" y="4" width="240" height="10" rx="3" fill="url(#tg)" /><text x="10" y="27" className="lc-tick">{fmt(op.t1, 0)} °C suction</text>
            <text x="250" y="27" className="lc-tick" textAnchor="end">{fmt(op.t2, 0)} °C discharge</text></svg></div>
        <div className="card"><h3>Seal gas (dry gas seals)</h3><table className="t small"><tbody>
          {[["Primary", seal?.primary], ["Secondary", seal?.secondary], ["Buffer", seal?.buffer], ["Separation", seal?.separation]].map(([a, b]) => <tr key={a}><td>{a}</td><td>{b}</td></tr>)}
        </tbody></table></div>
        {s.valves?.length > 0 && <div className="card"><h3>Section valves</h3><table className="t small"><thead><tr><th>Valve</th><th>Sec 1</th><th>Sec 2</th></tr></thead>
          <tbody>{s.valves.map((q: Json) => <tr key={q.tag}><td>{q.name}</td><td>{q.s1}</td><td>{q.s2}</td></tr>)}</tbody></table></div>}
      </aside>
    </div>
  );
}

// ---------------------------------------------------------------- page
const KST = (s?: string): KItem["state"] => (s === "pass" ? "ok" : s === "fail" ? "fail" : s === "attention" || s === "review" ? "att" : undefined);
const und = (v: Json) => (v === null || v === "" ? undefined : v);

export function PerfTestPage(c: Ctx) {
  const key = c.project?.name ?? "project";
  const mem = MEM[key] ?? (MEM[key] = { opt: { test_type: 2, method: "sandberg_colby", speed_adjust_pct: 0, test_suction_temperature_c: 35, max_test_temperature_c: 200,
    critical_margin_pct: 10, reynolds_correction: true, balance_leak_pct: 0, selection: {} }, logs: {} });
  const [sub, setSub] = useState("design");
  const [lineSel, setLineSel] = useState<string | null>(null);
  const [opt, setOptS] = useState<Json>(mem.opt);
  const [logs, setLogsS] = useState<Json>(mem.logs);
  const [d, setD] = useState<Json>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [si, setSi] = useState(0);
  const [basis, setBasis] = useState("converted");
  const setOpt = (o: Json) => { mem.opt = o; setOptS(o); };
  const setLogs = (l: Json) => { mem.logs = l; setLogsS(l); };
  const seq = useRef(0);
  const fileRef = useRef<HTMLInputElement>(null);
  const capRef = useRef<SVGSVGElement | null>(null);
  const { T } = useTags(c.project);
  const tabs = [{ id: "results", label: "Results" }, { id: "inputs", label: "Test design & log" }, { id: "loop", label: "Test loop" }, { id: "curves", label: "Curves" },
    { id: "how", label: "How it is calculated" }];
  const [tab, setTab] = usePageTab("perftest", tabs);
  const db = c.project?.design_basis ?? {}, gr = Number(c.project?.train?.gear_ratio ?? 1);
  const turbine = /turbine/.test(db.driver_type ?? "");
  const spec: TrainSpec = useMemo(() => ({ vfd: !turbine, geared: gr > 1.0001 || db.driver_type === "fixed_speed_motor_gearbox", casings: 1, turbine,
    ratio: gr > 1.0001 ? gr : 1, names: { driver: turbine ? "test driver" : "shop motor", casing: ["contract rotor"] } }), [turbine, gr, db.driver_type]);
  const body = (o: Json = opt, l: Json = logs) => ({ project: c.project, options: o, logs: l });
  const load = async (o: Json = opt, l: Json = logs) => {
    const id = ++seq.current;
    setBusy(true); setErr("");
    try { const r = await post("/api/ptc10", body(o, l)); if (id === seq.current) setD(r); }
    catch (e) { if (id === seq.current) setErr((e as Error).message); } finally { if (id === seq.current) setBusy(false); }
  };
  // Starts on open (the backend runs the project analysis itself when needed) and again after each analysis run; it takes about 10 s.
  useEffect(() => { if (c.project) load(); }, [c.results]); // eslint-disable-line react-hooks/exhaustive-deps
  const upd = (patch: Json) => { const o = { ...opt, ...patch }; setOpt(o); load(o); };
  const s = d?.sections?.[Math.min(si, (d?.sections?.length ?? 1) - 1)];
  const sel = s?.selected;
  const secKey = String(s?.spec?.section ?? 1);
  const choose = (cmb: Json) => upd({ selection: { ...(opt.selection ?? {}), [secKey]: { gas: cmb.gas, P1_bara: cmb.P1_bara } } });
  const editable = () => {  // copy the simulated readings into the editable measured log
    const l = { ...logs };
    for (const ss of d.sections) l[String(ss.spec.section)] = Object.fromEntries((ss.lines ?? []).map((x: Json) => [x.speed_frac.toFixed(3), x.readings]));
    setLogs(l); load(opt, l); toast({ text: "Readings copied into the measured test log - edit them with the shop data" });
  };
  const setCell = (frac: string, i: number, k: string, val: string) => {
    const sec = { ...(logs[secKey] ?? {}) }, rows = [...(sec[frac] ?? [])];
    rows[i] = { ...rows[i], [k]: k === "point" ? val : val.trim() === "" ? null : Number(val) }; sec[frac] = rows;
    setLogs({ ...logs, [secKey]: sec });
  };
  const importCSV = async (f: File) => {
    const lines = (await f.text()).split(/\r?\n/).filter((x) => x.trim()); if (lines.length < 2) return;
    const sep = [";", "\t", ","].find((q) => lines[0].includes(q)) ?? ",", head = lines[0].split(sep).map((h) => h.trim());
    const sec: Json = {};
    for (const ln of lines.slice(1)) { const v = ln.split(sep); const r = Object.fromEntries(head.map((h, i) => [h, h === "point" ? v[i] : Number(v[i])]));
      const fr = Number(r.speed_frac).toFixed(3); (sec[fr] ??= []).push(r); }
    const l = { ...logs, [secKey]: sec }; setLogs(l); load(opt, l); toast({ text: `Imported ${lines.length - 1} readings` });
  };
  const exportCSV = () => {
    const rows = (s?.lines ?? []).flatMap((x: Json) => x.readings.map((r: Json) => ({ speed_frac: x.speed_frac, ...r })));
    const cols = ["speed_frac", ...COLS.map(([k]) => k), "surge"];
    const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([[cols.join(","), ...rows.map((r: Json) => cols.map((k) => r[k] ?? "").join(","))].join("\n")], { type: "text/csv" }));
    a.download = `${safeName(key)}_PTC10_log.csv`; a.click();
  };
  const curves = useMemo(() => {
    if (!s?.lines) return null;
    const pick = (key: string, q: string) => s.lines.flatMap((ln: Json, i: number) => {
      const pr = key === "test" ? ln.predicted_test : ln.predicted, rs = ln.results.filter((r: Json) => r[key]).map((r: Json) => r[key]).sort((a: Json, b: Json) => a.qv_m3_h - b.qv_m3_h);
      const f = (p: Json) => (q === "eta_p" ? p.eta_p * 100 : q === "shaft_power_kw" ? (p.shaft_power_kw ?? p.power_kw) : p[q]);
      const out: Series[] = pr.every((p: Json) => f(p) !== undefined) ? [{ x: pr.map((p: Json) => p.qv_m3_h), y: pr.map(f), color: LINE[i % 5], dash: true, width: 1.2 }] : [];
      if (rs.length) out.push({ x: rs.map((p: Json) => p.qv_m3_h), y: rs.map(f), color: LINE[i % 5], dots: true, name: `${fmt(ln.speed_frac * 100, 0)} % speed` });
      return out;
    });
    const sl = basis === "test" ? [] : (s.surge_line ?? []);
    const surge = (k: string): Series[] => sl.length > 1 ? [{ x: sl.map((x: Json) => x.qv_m3_h), y: sl.map((x: Json) => x[k]), color: "#c0392b", width: 1.6, name: "Surge line" }] : [];
    return { head: [...pick(basis, "head_kj_kg"), ...surge("head_kj_kg")], eta: pick(basis, "eta_p"), power: pick(basis, "shaft_power_kw"),
      p2: [...pick(basis, basis === "test" ? "P02_bara" : "P2_bara"), ...surge("P2_bara")] };
  }, [s, basis]);
  const g = s?.acceptance?.guarantee_qv_m3_h;
  const report = async () => saveFrom("/api/ptc10/report.pdf", { ...body(), images: { loop: await svgToPng(capRef.current) } }, `${safeName(key)}_PTC10.pdf`);

  // ------------------------------------------------------------ checks and KPIs
  const accUnit = (q: Json) => q.unit ?? (/^Head/.test(q.check) ? "kJ/kg" : /power/i.test(q.check) ? "kW" : /^Surge/.test(q.check) ? "m³/h" : /efficiency/i.test(q.check) ? "%" : "");
  const simUnit = (chk: string) => tidy(chk).replace(/ C$/, " °C");
  const checks: Json[] = d ? (d.sections ?? []).flatMap((x: Json, xi: number) => {
    const S = (d.sections.length > 1 ? `Section ${x.spec.section}: ` : "");
    const res: Json[] = (x.lines ?? []).flatMap((l: Json) => l.results).filter((r: Json) => r.test);
    return [
      ...(x.acceptance?.checks ?? []).map((q: Json) => ({ check: S + tidy(q.check.split(" (")[0]), criterion: tidy(q.check.match(/\((.*)\)/)?.[1] ?? ""),
        value: `${kfmt(q.test, 1)} ${accUnit(q)} (guarantee ${kfmt(q.guarantee, 1)}, ${pct(q.deviation_pct)})`, status: q.status, reference: "API 617 8.3.5 / PTC 10", si: xi, go: "results" })),
      ...((x.selected?.checks ?? []) as Json[]).map((q: Json) => ({ check: S + simUnit(q.check), criterion: tidy(q.limit), value: typeof q.value === "number" ? kfmt(q.value, 3) : String(q.value),
        status: q.pass ? "pass" : "fail", reference: d.test_type === 2 ? "PTC 10 Table 3-2 / test stand" : "PTC 10 Table 3-1", si: xi, go: "results" })),
      ...(res.length ? [{ check: S + "Point stability", criterion: "every reading within the PTC 10 fluctuation limits", value: `${res.filter((r) => r.stable).length} of ${res.length} points stable`,
        status: res.every((r) => r.stable) ? "pass" : "fail", reference: "PTC 10 Table 3-3", si: xi, go: "results" },
        { check: S + "Similarity per point", criterion: "volume ratio, Mach and Reynolds within the limits at every point", value: `${res.filter((r) => Object.values(r.similarity_ok ?? {}).every(Boolean)).length} of ${res.length} points`,
          status: res.every((r) => Object.values(r.similarity_ok ?? {}).every(Boolean)) ? "pass" : "fail", reference: "PTC 10 Table 3-2", si: xi, go: "results" }] : []),
      ...(x.coastdown ? [{ check: S + "Coast-down (rundown tank)", criterion: "measured coast-down covered by the rundown tank time",
        value: x.coastdown.measured_s != null ? `${kfmt(x.coastdown.measured_s, 0)} s measured, ${kfmt(x.coastdown.predicted_s, 0)} s predicted` : `${kfmt(x.coastdown.predicted_s, 0)} s predicted`,
        status: x.coastdown.status, reference: "API 614", si: xi, go: "inputs", sub: "coast" }] : []),
    ];
  }) : [];

  const header = <PageHeader crumb={["Test"]} title="Performance test (ASME PTC 10)" help="perftest" tabs={tabs} tab={tab} onTab={setTab}
    onRun={() => (c.results && !c.stale ? load() : c.run?.(c.project))}
    tools={<>{d?.sections?.length > 1 && <Seg value={String(si)} label="Section" onChange={(v) => setSi(Number(v))} items={d.sections.map((x: Json, i: number) => [String(i), `Section ${x.spec.section}`] as [string, string])} />}
      <button className="kbtn" disabled={busy || !d} onClick={report} data-testid="pt-pdf">DOWNLOAD PDF REPORT</button></>} />;
  const bar = <CheckBar items={checks} empty={busy ? "Calculating the test: test-gas screening, data reduction and uncertainty (about 10 s)…" : undefined}
    onShow={(i) => { if (i.go) { setSi(i.si ?? 0); setTab(i.go); if (i.sub) setSub(i.sub); return true; } }} />;
  if (!d || !s) return <KitPage id="perftest">{header}{bar}<div className="kscroll"><ErrLine text={err} />
    {busy || c.running ? <Skeleton caption="Calculating the test: test-gas screening, data reduction and uncertainty (about 10 s)…" />
      : <EmptyState text="This page designs the ASME PTC 10 shop performance test from the project (Type 1 on the specified gas or Type 2 on a substitute gas), animates the closed test loop, reduces the test log and checks it against the API 617 acceptance."
        actions={c.results ? <button className="kbtn pri" onClick={() => load()}>▶ CALCULATE THE TEST</button> : undefined} />}</div></KitPage>;

  const kpis: KItem[] = [
    { label: "Overall result", value: `${checks.filter((q) => q.status === "pass").length} of ${checks.length} pass`, state: KST(d.status),
      sub: s.simulated ? "simulated example log: replace it" : "measured log" },
    { label: "Test gas", value: sel ? (d.test_type === 2 ? sel.gas : "specified gas") : "–", sub: `Type ${d.test_type} · ${d.test_type === 1 ? "specified gas" : "substitute gas"}` },
    { label: "Test speed", value: sel ? sel.N_rpm : "–", unit: "rpm", nd: 0, sub: sel ? `suction ${kfmt(sel.P1_bara, 2)} bar(a), ${kfmt(sel.T1_c, 1)} °C` : `specified ${kfmt(s.spec.N, 0)} rpm` },
    ...((s.acceptance?.checks ?? []) as Json[]).map((q) => ({ label: q.check.split(" (")[0].replace(/ at guarantee flow$/, "").replace(/ not above predicted$/, ""), value: q.test, unit: accUnit(q), nd: 1, state: KST(q.status),
      sub: `guarantee ${kfmt(q.guarantee, 1)} · ${pct(q.deviation_pct)}` } as KItem)),
  ];
  const busyLine = busy ? <div className="kc3busy"><i className="kspin" />Recalculating the test…</div> : null;
  const lines: Json[] = s.lines ?? [];
  const rated = lines.length ? lines.reduce((a, b) => (Math.abs(b.speed_frac - 1) < Math.abs(a.speed_frac - 1) ? b : a)) : null;
  const ln = lines.find((l) => l.speed_frac.toFixed(3) === lineSel) ?? rated;
  const lnOk: Json[] = (ln?.results ?? []).filter((r: Json) => r.test);
  const resCols: [string, (r: Json) => unknown, number?][] = [["Point", (r) => `${r.point}${r.surge ? " · surge" : ""}`], ["q test m³/h", (r) => r.test.qv_m3_h, 0],
    ["Hp test kJ/kg", (r) => r.test.head_kj_kg, 2], ["η test %", (r) => r.test.eta_p * 100, 2], ["q conv m³/h", (r) => r.converted.qv_m3_h, 0], ["Hp conv kJ/kg", (r) => r.converted.head_kj_kg, 2],
    ["p2 conv bara", (r) => r.converted.P2_bara, 2], ["t2 conv °C", (r) => r.converted.T2_c, 1], ["Power kW", (r) => r.converted.shaft_power_kw, 0],
    ["Uncertainty q %", (r) => r.uncertainty_pct.qv_m3_h, 2], ["Uncertainty Hp %", (r) => r.uncertainty_pct.head_kj_kg, 2], ["Uncertainty η %", (r) => r.uncertainty_pct.eta_p, 2],
    ["Uncertainty power %", (r) => r.uncertainty_pct.shaft_power_kw, 2]];
  // the step-by-step calculation (clickable values) exists for the line nearest 100 % speed only
  const resK = colsOf(resCols).map((q, i) => (i === 0 ? { ...q, text: true } : ln === rated ? q : { ...q, calc: undefined }));

  // ------------------------------------------------------------ tab: results
  const condRows: [string, string, string][] = sel ? [["Gas", "process gas", d.test_type === 2 ? sel.gas : "process gas"], ["Molecular weight kg/kmol", kfmt(s.spec.mw, 2), kfmt(sel.mw, 2)],
    ["Inlet flow m³/h", kfmt(s.spec.qv * 3600, 0), kfmt(sel.qv_m3_h, 0)], ["p1 / p2 bara", `${kfmt(s.spec.P1 / 1e5, 2)} / ${kfmt(s.spec.P2 / 1e5, 2)}`, `${kfmt(sel.P1_bara, 2)} / ${kfmt(sel.P2_bara, 2)}`],
    ["t1 / t2 °C", `${kfmt(s.spec.T1 - 273.15, 1)} / ${kfmt(s.spec.T2 - 273.15, 1)}`, `${kfmt(sel.T1_c, 1)} / ${kfmt(sel.T2_c, 1)}`],
    ["Head kJ/kg", kfmt(s.spec.head / 1e3, 2), kfmt(sel.head_kj_kg, 2)], ["Power kW", kfmt(s.spec.power_kw, 0), kfmt(sel.power_kw, 0)], ["Speed rpm", kfmt(s.spec.N, 0), kfmt(sel.N_rpm, 0)],
    ["Machine Mach", kfmt(s.spec.mach, 4), kfmt(sel.mach, 4)], ["Machine Reynolds", Number(s.spec.reynolds).toExponential(2), Number(sel.reynolds).toExponential(2)],
    ["Flow coefficient", kfmt(s.spec.phi, 4), kfmt(sel.phi, 4)], ["Volume ratio", kfmt(s.spec.rv, 4), kfmt(sel.rv, 4)]] : [];
  const results = () => <div className="kscroll">
    <ErrLine text={err} />{busyLine}
    <KpiStrip items={kpis} />
    {s.acceptance?.checks?.length > 0 && <ResultTable testid="pt-acceptance" title="API 617 acceptance" sub={`${kfmt((s.acceptance.line ?? 1) * 100, 0)} % line (${s.acceptance.basis})`}
      rows={s.acceptance.checks} mark={(q) => markOf(q.status)} cols={[{ key: "c", label: "Check", get: (q) => q.check.split(" (")[0], text: true },
        { key: "cr", label: "Criterion", get: (q) => tidy(q.check.match(/\((.*)\)/)?.[1] ?? ""), text: true, cls: () => "wrap" },
        { key: "g", label: "Guarantee", get: (q) => q.guarantee, nd: 1, calc: "Guarantee" }, { key: "t", label: "Test", get: (q) => q.test, nd: 1, calc: "Test" },
        { key: "u", label: "Unit", get: (q) => accUnit(q), text: true, cls: () => "mut" }, { key: "d", label: "Deviation", get: (q) => q.deviation_pct, unit: "%", nd: 2, calc: "Deviation %" }]}
      foot={<span>Test values are the converted test points interpolated at the guarantee flow{g ? ` ${kfmt(g, 0)} m³/h` : ""}. Click a test value to see the calculation.</span>} />}
    <div className="krow">
      {sel ? <ResultTable title="Specified vs test conditions" sub={d.sections.length > 1 ? `Section ${s.spec.section}` : undefined} rows={condRows} cols={[
        { key: "a", label: "Item", get: (q) => q[0], text: true }, { key: "b", label: "Specified", get: (q) => q[1], text: false },
        { key: "c", label: "Test", get: (q, k) => <Val label={q[0]} row={k}>{q[2]}</Val>, text: false, csv: (q) => q[2] }]} />
        : <Panel title="Specified vs test conditions"><p className="kc3note">No feasible combination.</p></Panel>}
      {s.gas_properties && <ResultTable title="Gas properties at the inlet" rows={([["P / T", (g_: Json) => `${kfmt(g_.P_bara, 2)} bar(a) / ${kfmt(g_.T_c, 1)} °C`], ["Molecular weight kg/kmol", (g_: Json) => kfmt(g_.mw, 2)],
        ["Compressibility Z", (g_: Json) => kfmt(g_.z, 4)], ["Isentropic exponent k", (g_: Json) => kfmt(g_.k, 4)], ["cp kJ/(kg K)", (g_: Json) => kfmt(g_.cp / 1e3, 4)], ["Density kg/m³", (g_: Json) => kfmt(g_.rho, 3)],
        ["Speed of sound m/s", (g_: Json) => kfmt(g_.sound, 1)], ["Viscosity µPa s", (g_: Json) => kfmt(g_.mu * 1e6, 3)]] as [string, (g_: Json) => string][])}
        cols={[{ key: "l", label: "Property", get: (q) => q[0], text: true }, { key: "s", label: "Specified", get: (q) => q[1](s.gas_properties.specified), text: false },
          { key: "t", label: "Test", get: (q) => q[1](s.gas_properties.test), text: false }]} />}
    </div>
    {sel?.checks && <ResultTable title="Permissible deviations" sub={`PTC 10 ${d.test_type === 2 ? "Table 3-2.1-2 + stand limits" : "Table 3-1"}`} rows={sel.checks} mark={(q) => (q.pass ? "ok" : "fail")}
      cols={[{ key: "i", label: "Item", get: (q) => simUnit(q.check), text: true }, { key: "l", label: "Limit", get: (q) => tidy(q.limit), text: true }, { key: "v", label: "Value", get: (q) => q.value, nd: 3 }]} />}
    {lines.length > 0 && ln && <>
      <ResultTable testid="pt-points" title="Results and uncertainty per point" sub={`Test ${kfmt(ln.N_test_rpm, 0)} rpm (specified ${kfmt(ln.N_sp_rpm, 0)} rpm)${ln !== rated ? " · the step-by-step calculation is shown for the line nearest 100 % speed" : ""}`}
        rows={lnOk} cols={resK} tools={<Seg value={ln.speed_frac.toFixed(3)} label="Speed line" onChange={setLineSel} items={lines.map((l) => [l.speed_frac.toFixed(3), `${fmt(l.speed_frac * 100, 0)} %`] as [string, string])} />}
        foot={ln.results.some((r: Json) => r.error) ? <span className="x">{ln.results.filter((r: Json) => r.error).map((r: Json) => `${r.point}: ${r.error}`).join("; ")}</span> : undefined} />
      <ResultTable title="Similarity and stability" sub="Each point against its equivalent specified point" rows={lnOk}
        mark={(r) => (r.stable && Object.values(r.similarity_ok ?? {}).every(Boolean) ? "ok" : "fail")} cols={[
          { key: "p", label: "Point", get: (r) => `${r.point}${r.surge ? " · surge" : ""}`, text: true }, { key: "phi", label: "φ ratio", get: (r) => r.similarity.phi, nd: 3 },
          { key: "psi", label: "ψ ratio", get: (r) => r.similarity.psi, nd: 3 }, { key: "rv", label: "rv ratio", get: (r) => r.similarity.rv, nd: 4 }, { key: "m", label: "ΔMm", get: (r) => r.similarity.mach, nd: 4 },
          { key: "re", label: "Rem ratio", get: (r) => r.similarity.re, nd: 3 },
          { key: "sim", label: "Similarity", get: (r) => <StatusMark s={Object.values(r.similarity_ok ?? {}).every(Boolean) ? "pass" : "fail"} />, text: true, csv: (r) => (Object.values(r.similarity_ok ?? {}).every(Boolean) ? "pass" : "fail") },
          { key: "hl", label: "Heat loss", get: (r) => (r.test.heat_loss_estimated ? `${kfmt(r.test.heat_loss_kw, 2)} est.` : r.test.heat_loss_kw), unit: "kW", nd: 2 },
          { key: "rf", label: "Re correction factor", get: (r) => r.converted.re_factor, nd: 4 },
          { key: "st", label: "Stability", text: true, csv: (r) => (r.stable ? "pass" : "fail"),
            get: (r) => <span title={r.stability?.map((x: Json) => `${x.item} ${fmt(x.value, 2)} / ${x.limit} %`).join("\n")}><StatusMark s={r.stable ? "pass" : "fail"} /></span> }]}
        foot={<span>rv: test volume ratio over the converted (specified-gas) volume ratio; Mach and Reynolds against the specified machine at the equivalent speed. ψ: polytropic work coefficient Hp / U².
          Stability: fluctuation of each reading against the PTC 10 limits (hover).</span>} />
    </>}
    {s.deviation?.length > 0 && <ResultTable title="Deviation from prediction" sub="At each line's guarantee-equivalent flow" rows={s.deviation} cols={[
      { key: "l", label: "Line", get: (x) => `${fmt(x.speed_frac * 100, 0)} %`, text: true }, { key: "q", label: "Flow", get: (x) => x.qv_m3_h, unit: "m³/h", nd: 0 },
      { key: "ht", label: "Head test", get: (x) => x.head_kj_kg.test, unit: "kJ/kg", nd: 1 }, { key: "hp", label: "Head predicted", get: (x) => x.head_kj_kg.predicted, unit: "kJ/kg", nd: 1 },
      { key: "hd", label: "Head Δ", get: (x) => x.head_kj_kg.deviation_pct, unit: "%", nd: 2 }, { key: "et", label: "ηp test", get: (x) => x.eta_p.test, unit: "%", nd: 2 },
      { key: "ep", label: "ηp predicted", get: (x) => x.eta_p.predicted, unit: "%", nd: 2 }, { key: "ed", label: "ηp Δ", get: (x) => x.eta_p.test - x.eta_p.predicted, unit: "points", nd: 2 },
      { key: "wt", label: "Power test", get: (x) => x.shaft_power_kw.test, unit: "kW", nd: 0 }, { key: "wp", label: "Power predicted", get: (x) => x.shaft_power_kw.predicted, unit: "kW", nd: 0 },
      { key: "wd", label: "Power Δ", get: (x) => x.shaft_power_kw.deviation_pct, unit: "%", nd: 2 }, { key: "pd", label: "p2 Δ", get: (x) => x.P2_bara.deviation_pct, unit: "%", nd: 2 }]} />}
  </div>;

  // ------------------------------------------------------------ tab: test design & log
  const num = (k: string, label: string, unit: string, nd: number, hint?: string, nullable = true, placeholder?: string) =>
    <Field key={k} label={label} value={opt[k] ?? null} unit={unit} nd={nd} nullable={nullable} placeholder={placeholder} hint={hint} onChange={(v) => upd({ [k]: und(v) })} />;
  const t1 = (k: string, label: string, unit: string, nd: number) => <Field key={k} label={label} value={opt.type1?.[k] ?? null} unit={unit} nd={nd} nullable placeholder="specified"
    onChange={(v) => upd({ type1: { ...(opt.type1 ?? {}), [k]: und(v) } })} />;
  const inputs = () => <SplitLayout page="perftest" left={
    <InputsPanel page="perftest">
      <Fold id="basis" title="Test basis" help="c3-pt-basis" meta={<span>Type {d.test_type}</span>}>
        <Field label="Test type" value={String(opt.test_type)} options={[["1", "Type 1 · specified gas"], ["2", "Type 2 · substitute test gas"]]} onChange={(v) => upd({ test_type: Number(v) })} />
        <Field label="Head / efficiency method" value={opt.method} options={METHODS} onChange={(v) => upd({ method: v })} />
        <Field label="Reynolds-number correction" value={opt.reynolds_correction !== false} kind="bool" hint="PTC 10 RA / RB correction" onChange={(v) => upd({ reynolds_correction: !!v })} />
        {num("speed_adjust_pct", "Speed adjustment", "%", 1, "API 617 8.3.5.5", false)}
        {sel && d.test_type === 2 && <Field label="Test speed" value={sel.N_rpm} unit="rpm" nd={0} hint="Set your own speed; the volume ratio then follows and is re-checked"
          onChange={(v) => { const N = Number(v); if (v != null && Math.abs(N - sel.N_rpm) > 1) upd({ selection: { ...(opt.selection ?? {}), [secKey]: { gas: sel.gas, P1_bara: sel.P1_bara, N_rpm: N } } }); }} />}
      </Fold>
      <Fold id="stand" title="Test stand" help="c3-pt-basis">
        {num("test_suction_temperature_c", "Test suction temperature", "°C", 1, undefined, false)}
        {num("max_test_temperature_c", "Stand max discharge temperature", "°C", 0, undefined, false)}
        {num("test_driver_kw", "Test driver power", "kW", 0, "Blank: the contract driver", true, "contract")}
        {num("max_test_pressure_bara", "Loop max pressure", "bar(a)", 1, "Blank: the maximum discharge pressure", true, "max discharge")}
        {num("critical_margin_pct", "Critical-speed margin", "%", 0, undefined, false)}
        <BlurText label="Suction pressures to screen" value={(opt.test_suction_pressures_bara ?? [1.2, 3, 5, 8, 12]).join(", ")} hint="bar(a), separated by commas"
          onCommit={(v) => { const a = v.split(/[ ,;]+/).map(Number).filter((x) => x > 0); if (a.join() !== (opt.test_suction_pressures_bara ?? [1.2, 3, 5, 8, 12]).join()) upd({ test_suction_pressures_bara: a }); }} />
      </Fold>
      <Fold id="losses" title="Leakage and heat loss" help="c3-pt-basis" open={false}>
        {num("balance_leak_pct", "Balance-piston leakage", "%", 2, "Of the flow (vendor)", false)}
        {num("seal_leak_kg_s", "Dry gas seal primary vent leakage", "kg/s", 4)}
        {num("casing_od_m", "Casing OD", "m", 2, "Heat loss; blank = estimate", true, "estimate")}
        {num("casing_length_m", "Casing length", "m", 2, "Blank = estimate", true, "estimate")}
        {num("ambient_c", "Ambient temperature", "°C", 1)}
      </Fold>
      {d.test_type === 1 && <Fold id="type1" title="Type 1 test conditions" help="c3-pt-basis">
        {t1("P1_bara", "Test suction pressure", "bar(a)", 2)}{t1("T1_c", "Test suction temperature", "°C", 1)}{t1("N_rpm", "Test speed", "rpm", 0)}{t1("mw", "Test gas molecular weight", "kg/kmol", 2)}
      </Fold>}
      {s.coastdown && <Fold id="coast" title="Coast-down" help="c3-pt-coast" meta={<StatusMark s={s.coastdown.status} />}>
        <Field label="Predicted coast-down" value={s.coastdown.predicted_s} unit="s" nd={0} calc hint={`Train inertia ${kfmt(s.coastdown.inertia_kgm2, 2)} kg·m² at the compressor`} />
        {num("coastdown_measured_s", "Measured coast-down", "s", 0, undefined, true, "not measured")}
        {num("rundown_tank_s", "Rundown tank time", "s", 0, undefined, true, "not given")}
      </Fold>}
    </InputsPanel>} right={<>
    <div className="kc3tools"><Seg value={sub} label="Section" onChange={setSub} items={[["design", d.test_type === 2 ? "Test-gas combinations" : "Test design"], ["log", "Test log"], ["coast", "Coast-down"], ["tags", "Instrument tags & report data"]]} />
      <span style={{ flex: 1 }} />{busyLine}</div>
    <ErrLine text={err} />
    {sub === "design" && <>
      <KvTable title="Scope and test basis" rows={[["Scope", d.scope], ["Gas property method", d.property_method], ["Head / efficiency method", METHODS.find(([k]) => k === d.method)?.[1] ?? d.method],
        ["Reynolds correction", d.reynolds_correction ? "applied (PTC 10 RA / RB)" : "not applied"]]} />
      {d.test_type === 2 && <ResultTable testid="pt-combos" title="All test-gas combinations" sub="Click a row to use it" rows={s.combinations} max={520} csvName="ptc10_combinations"
        sel={(q) => !!sel && q.gas === sel.gas && q.P1_bara === sel.P1_bara} onRow={(q) => q.N_rpm && choose(q)} mark={(q) => (q.qualified ? "ok" : undefined)} dim={(q) => !q.qualified}
        cols={[{ key: "g", label: "Gas", get: (q) => q.gas, text: true }, { key: "p1", label: "p1", get: (q) => q.P1_bara, unit: "bar(a)", nd: 1 }, { key: "n", label: "Speed", get: (q) => q.N_rpm ?? "–", unit: "rpm", nd: 0 },
          { key: "p2", label: "p2", get: (q) => q.P2_bara ?? "–", unit: "bar(a)", nd: 2 }, { key: "t2", label: "t2", get: (q) => q.T2_c ?? "–", unit: "°C", nd: 0 }, { key: "w", label: "Power", get: (q) => q.power_kw ?? "–", unit: "kW", nd: 0 },
          { key: "m", label: "ΔMach", get: (q) => (q.mach !== undefined ? q.mach - s.spec.mach : "–"), nd: 3 }, { key: "re", label: "Re ratio", get: (q) => (q.reynolds ? q.reynolds / s.spec.reynolds : "–"), nd: 3 },
          { key: "r", label: "Result", get: (q) => (q.qualified ? "qualified" : q.reason), text: true, cls: (q) => (q.qualified ? "" : "mut wrap") }]}
        foot={<span>Each gas is matched to the specified volume ratio and flow coefficient; the speed follows from equal head coefficient. Rejected: Mach / Reynolds outside PTC 10 limits,
          discharge temperature, pressure or power beyond the stand, speed range near a critical, or two-phase at suction.</span>} />}
    </>}
    {sub === "log" && <>
      <Panel title={`Test log${d.sections.length > 1 ? ` · section ${s.spec.section}` : ""}`} sub={s.simulated ? <StatusMark s="review" word="simulated example" /> : <StatusMark s="pass" word="measured log in use" />}
        tools={<>{s.simulated ? <button className="kbtn pri" onClick={editable}>EDIT AS MEASURED LOG</button>
          : <><button className="kbtn pri" onClick={() => load()}>RECALCULATE</button><button className="kbtn" onClick={() => { const l = { ...logs }; delete l[secKey]; setLogs(l); load(opt, l); }}>BACK TO EXAMPLE</button></>}
          <button className="kbtn" onClick={exportCSV}>EXPORT CSV</button><button className="kbtn" onClick={() => fileRef.current?.click()}>IMPORT CSV</button>
          <input ref={fileRef} type="file" accept=".csv,.txt" hidden onChange={(e) => e.target.files?.[0] && importCSV(e.target.files[0])} /></>}>
        <p className="kc3note">{s.simulated ? "Simulated example readings (predicted curve on the test gas with a small machine deviation and instrument scatter). Edit as measured log copies them into an editable log." : "Edit a reading and leave the cell; Recalculate reduces the log again."}
          {" "}CSV columns: speed_frac, {COLS.map(([k]) => k).join(", ")}, surge · fluctuation = max − min over the reading period. Values as recorded (not converted).</p>
      </Panel>
      {lines.map((l: Json) => { const fr = l.speed_frac.toFixed(3); const rows = s.simulated ? l.readings : (logs[secKey]?.[fr] ?? l.readings);
        const cols = COLS.map(([k, tk, u]) => ({ key: k, label: k === "point" ? "Point" : tk ? T(tk) : "", unit: k === "point" ? "" : u, text: k === "point", w: k === "point" ? 60 : 70,
          ...(s.simulated ? { ro: (r: Json) => (k === "point" ? r[k] : r[k] == null ? "–" : kfmt(r[k], k.startsWith("p") ? 4 : 2)) } : {}) }));
        return <EditGrid key={fr} testid={`pt-log-${fr}`} title={`${fmt(l.speed_frac * 100, 0)} % speed`} sub={`test ${kfmt(l.N_test_rpm, 0)} rpm (specified ${kfmt(l.N_sp_rpm, 0)} rpm)`} rows={rows} onBlur
          onCell={(i, k, v) => setCell(fr, i, k, v)} cols={[...cols, { key: "surge", label: "Surge", text: true, ro: (r: Json) => (r.surge ? "yes" : "") }]} />; })}
    </>}
    {sub === "coast" && (s.coastdown ? <>
      <Panel title="Coast-down" sub={<>Rundown tank check · <StatusMark s={s.coastdown.status} /></>}>
        <LiveChart xl="Time (s)" yl="Speed (rpm)" h={200} legend={false} series={[{ x: s.coastdown.trace.map((p: number[]) => p[0]), y: s.coastdown.trace.map((p: number[]) => p[1]), color: "#0b5cad", fill: true }]} />
      </Panel>
      <KvTable title="Coast-down" rows={[["Predicted", s.coastdown.predicted_s, "s", 0], ["Train inertia at the compressor", s.coastdown.inertia_kgm2, "kg·m²", 2],
        ["Measured", s.coastdown.measured_s ?? "not entered", "s", 0], ["Rundown tank time", opt.rundown_tank_s ?? "not entered", "s", 0]]}
        foot={<span>Enter the measured coast-down and the rundown tank time in the inputs (Coast-down).</span>} />
    </> : <EmptyState title="No coast-down" text="This test has no coast-down prediction." actions={<span />} />)}
    {sub === "tags" && <KTagsPanel project={c.project} setProject={c.setProject} groups={["process", "seal gas", "speed", "lube oil"]} />}
  </>} />;

  // ------------------------------------------------------------ tab: test loop
  const loopTab = () => <div className="kscroll tpage ptpage kc3anim">
    {lines.length ? <Panel title="Closed test loop" sub="2.5D, gas coloured by temperature"><LoopAnim key={`${secKey}-${sel?.gas}-${sel?.N_rpm}`} s={s} d={d} T={T} spec={spec} /></Panel>
      : <EmptyState title="No test points" text="No test points to animate." actions={<span />} />}
    <div className="krow">
      <Panel title="Procedure"><Steps items={d.procedure.map((x: string) => tidy(x))} /></Panel>
      <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <ResultTable title="Instruments" rows={d.instruments} cols={[{ key: "i", label: "Instrument", get: (r) => tidy(r[0]), text: true }, { key: "p", label: "Parameter", get: (r) => tidy(r[1]), text: true },
          { key: "a", label: "Accuracy", get: (r) => tidy(r[2]), text: true }, { key: "q", label: "Quantity", get: (r) => tidy(r[3]), text: true }]} />
        <ResultTable title="Stability limits per point" rows={d.stability} cols={[{ key: "i", label: "Reading", get: (r) => r[0], text: true }, { key: "l", label: "Limit", get: (r) => tidy(r[1]), text: true }]} />
      </div>
    </div>
  </div>;

  // ------------------------------------------------------------ tab: curves
  const gm = (y: number) => ({ x: [g], y: [y], name: "Guarantee", mode: "markers", marker: { color: "#C0392B", size: 9, symbol: "diamond" } });
  const curvesTab = () => curves && <div className="kscroll">
    <div className="kc3tools"><Seg value={basis} label="Basis" onChange={setBasis} items={[["converted", "Converted to specified"], ...(d.speed_adjust_pct ? [["adjusted", `Adjusted speed ${fmt(d.speed_adjust_pct, 1)} %`] as [string, string]] : []), ["test", "As tested (test gas)"]]} />
      <span className="kc3note">Dashed: predicted{basis === "test" ? " on the test gas" : " on the specified gas"}. Dots: test points{basis === "test" ? " on the test gas" : " converted by similarity"}.</span></div>
    <div className="kc3row2">
      <KChart testid="pt-head" title="Polytropic head" data={[...tracesOf(curves.head), ...(g && basis !== "test" ? [gm(s.spec.head / 1e3)] : [])]} height={300}
        layout={{ xaxis: { title: "Inlet volume flow Q [m³/h]" }, yaxis: { title: "Polytropic head Hp [kJ/kg]" } }} />
      <KChart title="Polytropic efficiency" data={[...tracesOf(curves.eta), ...(g && basis !== "test" ? [gm(s.spec.eta * 100)] : [])]} height={300}
        layout={{ xaxis: { title: "Inlet volume flow Q [m³/h]" }, yaxis: { title: "Polytropic efficiency ηp [%]" } }} />
      <KChart title="Shaft power" data={[...tracesOf(curves.power), ...(g && basis !== "test" ? [gm(s.spec.power_kw),
        { x: [Math.min(...lines.flatMap((l: Json) => l.predicted.map((p: Json) => p.qv_m3_h))), Math.max(...lines.flatMap((l: Json) => l.predicted.map((p: Json) => p.qv_m3_h)))],
          y: [s.spec.power_kw * 1.04, s.spec.power_kw * 1.04], name: "104 % guarantee power", mode: "lines", line: { color: "#C0392B", dash: "dot" } }] : [])]} height={300}
        layout={{ xaxis: { title: "Inlet volume flow Q [m³/h]" }, yaxis: { title: "Shaft power P [kW]" } }} />
      <KChart title="Discharge pressure" data={[...tracesOf(curves.p2), ...(g && basis !== "test" ? [gm(s.spec.P2 / 1e5)] : [])]} height={300}
        layout={{ xaxis: { title: "Inlet volume flow Q [m³/h]" }, yaxis: { title: "Discharge pressure p2 [bar(a)]" } }} />
    </div>
  </div>;

  return (
    <KitPage id="perftest">
      <TestPageStyle />
      {(s.trace ?? d.trace) && <Register traces={[s.trace ?? d.trace]} />}
      {header}{bar}
      {tab === "inputs" ? inputs() : tab === "loop" ? loopTab() : tab === "curves" ? curvesTab() : tab === "how" ? <div className="kscroll content-06"><Trace trace={s.trace ?? d.trace} /></div> : results()}
      {s.lines && <div className="capture" aria-hidden="true"><LoopAnim key={`cap-${secKey}-${sel?.gas}-${sel?.N_rpm}`} s={s} d={d} T={T} spec={spec} still svgRef={(e) => { capRef.current = e; }} /></div>}
    </KitPage>
  );
}
