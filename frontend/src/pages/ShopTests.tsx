// API 617 shop-test simulator (backend testing/shoptest.py): balancing limits, residual unbalance check, high-speed
// (influence-coefficient) balancing, impeller overspeed test record and rotor thrust, with animations. The mechanical running
// test is its own module (MechRunTest.tsx). 0.7.3: built with the page kit – one tab per record sheet, readings left, result right.
import { useEffect, useRef, useState } from "react";
import { type Json } from "../api";
import { Register } from "../components/Calc";
import { CheckBar, EmptyState, Field, Fold, foldMeta, InputsPanel, KitPage, KpiStrip, markOf, PageHeader, Panel, ResultTable, Skeleton, SplitLayout, kfmt,
  usePageTab, type Mark } from "../kit/kit";
import { EditGrid, ErrLine, KvTable, StatusMark, Steps } from "./kc3";
import { HowTab } from "./kc2";

type Ctx = { project: Json; results: Json; casing: number; setProject: (p: Json) => void; running?: boolean };
const post = async (url: string, body: unknown) => {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? r.statusText);
  return r.json();
};

/** Rotating rotor face: heavy spot, trial / correction weights, vibration vector. */
function RotorFace({ heavy, weights, vib, speed = 1, label }: { heavy?: number; weights: { angle: number; color: string; size: number; label?: string }[];
  vib?: { amp: number; phase: number }; speed?: number; label?: string }) {
  const [t, setT] = useState(0);
  useEffect(() => { let raf = 0; const s = performance.now(); const f = () => { setT((performance.now() - s) / 1000); raf = requestAnimationFrame(f); }; raf = requestAnimationFrame(f); return () => cancelAnimationFrame(raf); }, []);
  const rot = (t * 120 * speed) % 360;
  const pt = (deg: number, r: number) => [100 + r * Math.cos(((deg + rot) * Math.PI) / 180), 100 - r * Math.sin(((deg + rot) * Math.PI) / 180)];
  return (
    <svg viewBox="-12 -12 224 224" className="kc3face" role="img" aria-label="Rotor face">
      <circle cx="100" cy="100" r="78" className="disc" />
      <circle cx="100" cy="100" r="22" className="hub" />
      {[0, 60, 120, 180, 240, 300].map((a) => { const [x, y] = pt(a, 70); return <circle key={a} cx={x} cy={y} r="2" className="bolt" />; })}
      {heavy !== undefined && (() => { const [x, y] = pt(heavy, 55); return <g><circle cx={x} cy={y} r="8" fill="#C0392B" /><text x={x} y={y + 3.5} textAnchor="middle" fontSize="10" fill="#fff">H</text></g>; })()}
      {weights.map((w, i) => { const [x, y] = pt(w.angle, 66); return <g key={i}><rect x={x - w.size / 2} y={y - w.size / 2} width={w.size} height={w.size} fill={w.color} stroke="#000" />
        {w.label && (() => { const [lx, ly] = pt(w.angle, 93); return <text x={lx} y={ly + 4} textAnchor="middle" fontSize="11" className="lab">{w.label}</text>; })()}</g>; })}
      {vib && (() => { const [x, y] = [100 + vib.amp * Math.cos(((vib.phase + rot) * Math.PI) / 180), 100 - vib.amp * Math.sin(((vib.phase + rot) * Math.PI) / 180)];
        return <line x1="100" y1="100" x2={x} y2={y} stroke="var(--c1)" strokeWidth="3" markerEnd="url(#kc3ah)" />; })()}
      <defs><marker id="kc3ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0L10 5L0 10z" fill="var(--c1)" /></marker></defs>
      {label && <text x="100" y="208" textAnchor="middle" fontSize="11" className="cap">{label}</text>}
    </svg>
  );
}

/** Polar plot of amplitude vs trial-weight angle with the fitted curve. */
function Polar({ pts, fit, maxv }: { pts: [number, number][]; fit?: { angle_deg: number[]; amplitude: number[] }; maxv: number }) {
  const P = (a: number, v: number) => [110 + (v / maxv) * 90 * Math.cos((a * Math.PI) / 180), 110 - (v / maxv) * 90 * Math.sin((a * Math.PI) / 180)];
  return (
    <svg viewBox="0 0 220 220" className="kc3face" role="img" aria-label="Polar plot">
      {[0.25, 0.5, 0.75, 1].map((f) => <circle key={f} cx="110" cy="110" r={90 * f} className="grid" />)}
      {[0, 30, 60, 90, 120, 150].map((a) => { const [x1, y1] = P(a, maxv), [x2, y2] = P(a + 180, maxv); return <line key={a} x1={x1} y1={y1} x2={x2} y2={y2} className="grid" />; })}
      {fit && <polyline fill="none" stroke="var(--c1)" strokeWidth="2" points={fit.angle_deg.map((a, i) => P(a, fit.amplitude[i]).join(",")).join(" ")} />}
      {pts.map(([a, v], i) => { const [x, y] = P(a, v); return <g key={i}><circle cx={x} cy={y} r="4" fill="var(--c2)" stroke="var(--text)" /><text x={x + 5} y={y - 5} fontSize="10" className="lab">{a}°</text></g>; })}
      <text x="110" y="216" textAnchor="middle" fontSize="11" className="cap">amplitude vs trial-weight angle</text>
    </svg>
  );
}

const PROBES_IB = (ib: Json) => ib.initial.map((p: Json) => p.probe as string);

export function ShopTestsPage(c: Ctx) {
  const [d, setD] = useState<Json>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [rc, setRc] = useState({ trial_g_mm: 0, rows: [0, 60, 120, 180, 240, 300].map((a) => ({ angle: a as number | string, amp: "" as string | number })) });
  const [ib, setIb] = useState<Json>({ initial: [{ probe: "Bearing 1", amp: 30, phase: 40 }, { probe: "Bearing 2", amp: 22, phase: 160 }],
    trials: [{ plane: "Plane 1", weight_g_mm: 500, angle_deg: 0, readings: [{ probe: "Bearing 1", amp: 18, phase: 70 }, { probe: "Bearing 2", amp: 25, phase: 150 }] },
      { plane: "Plane 2", weight_g_mm: 500, angle_deg: 0, readings: [{ probe: "Bearing 1", amp: 26, phase: 30 }, { probe: "Bearing 2", amp: 12, phase: 200 }] }] });
  const [osm, setOsm] = useState<Json[]>(["Bore", "Eye", "Tip", "Shroud OD"].map((l) => ({ location: l, before_mm: "", after_mm: "" })));
  const tabs = [{ id: "results", label: "Balancing & thrust" }, { id: "residual", label: "Residual unbalance" }, { id: "highspeed", label: "High-speed balance" },
    { id: "overspeed", label: "Overspeed test" }, { id: "how", label: "How it is calculated" }];
  const [tab, setTab] = usePageTab("shoptest", tabs);

  const seq = useRef(0);
  const load = async (extra: Json = {}) => {
    const id = ++seq.current;                       // only the latest request may update the page
    setBusy(true); setErr("");
    try {
      const r = await post("/api/shoptest", { project: c.project, casing: c.casing, ...extra });
      if (id === seq.current) setD(r);
    } catch (e) { if (id === seq.current) setErr((e as Error).message); } finally { if (id === seq.current) setBusy(false); }
  };
  useEffect(() => { if (c.results) load(); }, [c.results, c.casing]); // eslint-disable-line react-hooks/exhaustive-deps

  const res = d?.residual_check, inf = d?.influence, th = d?.thrust, os = d?.overspeed;
  const checkItems: Json[] = [
    ...(th?.checks ?? []).map((q: Json) => ({ check: q.check, criterion: q.criterion, value: kfmt(q.value, 2), status: q.status, reference: "API 617 thrust", tab: "results" })),
    ...(res ? [{ check: "Residual unbalance check", criterion: `≤ ${kfmt(res.allowable_g_mm, 1)} g·mm`, value: `${kfmt(res.residual_g_mm, 1)} g·mm`, status: res.status, reference: "API 617 residual unbalance", tab: "residual" }] : []),
    ...(os?.rows ?? []).map((q: Json) => ({ check: `Overspeed growth, ${q.location}`, criterion: `≤ ${os.allowable_um?.[q.location] ?? "–"} µm`, value: `${kfmt(q.radial_change_um, 1)} µm`, status: q.status, reference: "Overspeed test record", tab: "overspeed" })),
  ];
  const header = <PageHeader crumb={["Mechanical", "Tests"]} title="Shop tests: balancing & overspeed" help="shoptest" tabs={tabs} tab={tab} onTab={setTab} />;
  const bar = <CheckBar items={checkItems} empty={c.results ? "The thrust checks appear once the page has calculated; the test checks once readings are evaluated." : undefined}
    onShow={(i) => { if (i.tab) { setTab(i.tab); return true; } }} />;
  if (!c.results || !d) return <KitPage id="shoptest">{header}{bar}<div className="kscroll"><ErrLine text={err} />
    {busy || c.running ? <Skeleton caption="Calculating the balancing limits and thrust…" />
      : <EmptyState text="This page shows the API 617 balancing limits, the rotor thrust and the record sheets for the residual unbalance check, at-speed balancing and the overspeed test once the analysis has run (the rotor class and thrust come from the design)." />}</div></KitPage>;

  const allow = d.rotor_balance?.[0]?.governing_g_mm ?? 0;
  const trial = rc.trial_g_mm || Math.round(allow * 1.5);
  const nums = (rows: Json[]) => rows.filter((q) => q.amp !== "" && !Number.isNaN(Number(q.amp)));
  const runResidual = () => {
    const rows = nums(rc.rows);
    if (rows.length < 4) { setErr("Enter at least 4 amplitude readings"); return; }
    load({ residual: { angles_deg: rows.map((q) => Number(q.angle)), amplitudes: rows.map((q) => Number(q.amp)), trial_g_mm: trial, allowable_g_mm: allow } });
  };
  const thMark: Mark = markOf((th?.checks ?? []).some((q: Json) => q.status === "fail") ? "fail" : (th?.checks ?? []).some((q: Json) => q.status === "attention") ? "attention" : th ? "pass" : undefined);
  const kpis = <KpiStrip items={[
    { label: "Rotor class", value: d.rotor_class.class, sub: `MCS / first critical = ${kfmt(d.rotor_class.ratio_mcs_to_first_critical, 2)}` },
    { label: "Allowable unbalance per plane", value: allow, unit: "g·mm", nd: 1, sub: "API 617, governing plane", calc: "Allowable unbalance / plane (g·mm)" },
    { label: "Maximum continuous speed", value: d.speeds.mcs_rpm, unit: "rpm", nd: 0 },
    { label: "Thrust bearing load ratio", value: th ? th.load_ratio : "–", nd: 2, sub: "load / rating", state: thMark === "ok" ? "ok" : thMark === "att" ? "att" : thMark === "fail" ? "fail" : undefined }]} />;
  const busyLine = busy ? <div className="kc3busy"><i className="kspin" />Calculating…</div> : null;

  // ---------------------------------------------------------------- tab: balancing & thrust
  const results = () => <div className="kscroll">
    {kpis}{busyLine}
    <div className="krow">
      <ResultTable title="Component balance" sub="Each impeller · U = 6350 W / N" rows={d.component_balance} csvName="component_balance" cols={[
        { key: "c", label: "Component", get: (q) => q.component, text: true }, { key: "m", label: "Mass", get: (q) => q.mass_kg, unit: "kg", nd: 1 },
        { key: "a", label: "API 617", sym: "U", get: (q) => q.api617_g_mm, unit: "g·mm", nd: 1 }, { key: "h", label: "Handbook 4W/N", get: (q) => q.handbook_g_mm, unit: "g·mm", nd: 1 },
        { key: "e", label: "Eccentricity", get: (q) => q.eccentricity_um, unit: "µm", nd: 3 }]} />
      <ResultTable title="Rotor assembly" sub="Per correction plane / journal" rows={d.rotor_balance} csvName="rotor_balance" cols={[
        { key: "p", label: "Plane", get: (q) => q.plane, text: true }, { key: "s", label: "Static load", get: (q) => q.static_load_kg, unit: "kg", nd: 1 },
        { key: "g", label: "Allowable", sym: "U", get: (q) => q.governing_g_mm, unit: "g·mm", nd: 1 }]} foot={<span>{d.rotor_class.recommendation}.</span>} />
    </div>
    <div className="krow">
      <Panel title="Balancing sequence" sub={d.rotor_class.class === "flexible" ? "Flexible rotor" : "Rigid rotor"}>
        <div className="kc3pair">
          <RotorFace heavy={40} weights={[{ angle: 220, color: "#009E73", size: 12, label: "correction" }]} vib={{ amp: 30, phase: 40 }} label="Heavy spot H; correction weight opposite" />
          <Steps items={["Balance each impeller (component) to the allowable above.", "Stack impellers on the shaft, balancing after each addition (sequential stacking).",
            "Final assembly balance in two planes; then the residual unbalance check (Residual unbalance tab).",
            d.rotor_class.class === "flexible" ? "Flexible rotor: at-speed balance (High-speed balance tab) if the running test requires it." : "Rigid rotor: low-speed balance is sufficient."]} />
        </div>
      </Panel>
      {th && <ResultTable title="Impeller thrust" sub="Δp on the eye-seal annulus + momentum" rows={th.impellers} csvName="impeller_thrust" cols={[
        { key: "i", label: "Impeller", get: (q) => String(q.impeller), text: true }, { key: "dp", label: "Δp", get: (q) => q.dp_bar, unit: "bar", nd: 2 },
        { key: "e", label: "Eye seal", sym: "D", get: (q) => q.eye_seal_mm, unit: "mm", nd: 0 }, { key: "t", label: "Thrust", sym: "F", get: (q) => q.thrust_kn, unit: "kN", nd: 1 }]} />}
    </div>
    {th && <div className="krow">
      <KvTable title="Balance and thrust bearing" rows={[
        ["Gross impeller thrust, simple", th.gross_simple_kn, "kN", 1], ["Gross impeller thrust, model", th.gross_model_kn, "kN", 1], th.balance_element === "centre_drum" ? ["Centre drum", th.centre_drum_kn, "kN", 1] : ["Balance piston", th.balance_piston_kn, "kN", 1],
        ["Residual", th.residual_kn, "kN", 1], ["Design swing", th.swing_kn, "kN", 1],
        [`Coupling friction (${th.coupling_type})`, `${kfmt(th.coupling_friction_kn[0], 1)} – ${kfmt(th.coupling_friction_kn[1], 1)}`, "kN"],
        ["Bearing load", th.bearing_load_kn, "kN", 1], ["Bearing rating", th.bearing_rating_kn, "kN", 1], ["Collar speed", th.collar_speed_m_s, "m/s", 0],
        ["Max diaphragm Δp", th.max_diaphragm_dp_bar, "bar", 2]]}
        foot={<span>The coupling type is set in the Torsional train inputs (gear couplings add friction thrust).</span>} />
      <ResultTable title="Thrust checks" rows={th.checks} mark={(q) => markOf(q.status)} cols={[
        { key: "c", label: "Check", get: (q) => q.check, text: true, cls: () => "wrap" }, { key: "l", label: "Limit", get: (q) => q.criterion, text: true },
        { key: "v", label: "Value", get: (q) => q.value, nd: 2 }]} />
    </div>}
  </div>;

  // ---------------------------------------------------------------- tab: residual unbalance check
  const residual = () => <SplitLayout page="shoptest-res" left={
    <InputsPanel page="shoptest-res" title="Readings">
      <Fold id="trial" title="Trial weight" help="c3-residual" meta={foldMeta(res?.status === "pass" ? 1 : 0, 0, res?.status === "fail" ? 1 : 0)}>
        <Field label="Trial weight" value={rc.trial_g_mm || null} unit="g·mm" nd={0} nullable placeholder={kfmt(allow * 1.5, 0).replace(/ /g, "")}
          hint={`1–2 × allowable (suggested ${kfmt(allow * 1.5, 0)} g·mm)`} range={[0, 1e9]} onChange={(v) => setRc({ ...rc, trial_g_mm: Number(v ?? 0) })} />
        <Field label="Allowable" sym="U" value={allow} unit="g·mm" nd={1} calc hint="API 617, governing plane" />
      </Fold>
      <Fold id="rows" title="Amplitude at each angle" help="c3-residual" meta={<span>{nums(rc.rows).length} readings</span>}>
        <EditGrid title="Readings" sub="trial weight at each angle" rows={rc.rows} onCell={(i, k, v) => setRc({ ...rc, rows: rc.rows.map((x, j) => (j === i ? { ...x, [k]: v } : x)) })}
          cols={[{ key: "angle", label: "Angle", unit: "°", w: 70 }, { key: "amp", label: "Amplitude", unit: "µm or mm/s", w: 90 }]} />
        <div className="kc3acts">
          <button className="kbtn" onClick={() => setRc({ ...rc, rows: [...rc.rows, { angle: (Number(rc.rows[rc.rows.length - 1]?.angle) || 0) + 30, amp: "" }] })}>ADD ANGLE</button>
          <button className="kbtn" onClick={() => { const U0 = allow * 0.4, h = 0.02; setRc({ trial_g_mm: trial, rows: rc.rows.map((q) => ({ ...q, amp: Number((h * Math.hypot(U0 * Math.cos(1.2) + trial * Math.cos(Number(q.angle) * Math.PI / 180), U0 * Math.sin(1.2) + trial * Math.sin(Number(q.angle) * Math.PI / 180))).toFixed(3)) })) }); }}>FILL EXAMPLE</button>
          <button className="kbtn pri" onClick={runResidual} data-testid="st-evaluate">EVALUATE</button>
        </div>
      </Fold>
    </InputsPanel>} right={<>
    <ErrLine text={err} />{busyLine}
    <KpiStrip items={res ? [{ label: "Residual unbalance", value: res.residual_g_mm, unit: "g·mm", nd: 1, state: res.status === "pass" ? "ok" : "fail", sub: `at ${kfmt(res.residual_angle_deg, 0)}°` },
      { label: "Allowable", value: res.allowable_g_mm, unit: "g·mm", nd: 1 }, { label: "Ratio", value: res.ratio, nd: 2, sub: "residual / allowable" },
      { label: "Trial weight in 1–2.5 × allowable", value: res.trial_ok ? "yes" : "no", state: res.trial_ok ? "ok" : "att", sub: res.trial_ok ? undefined : "repeat with a suitable trial weight" }]
      : [{ label: "Result", value: "not evaluated", sub: "enter at least 4 readings, then Evaluate" }]} />
    <div className="krow">
      <Panel title="Polar plot" sub={res ? <StatusMark s={res.status} /> : "readings and fitted curve"}>
        <div className="kc3fig"><Polar pts={nums(rc.rows).map((q) => [Number(q.angle), Number(q.amp)])} fit={res?.fit} maxv={Math.max(...nums(rc.rows).map((q) => Number(q.amp)), 1) * 1.2} /></div></Panel>
      <Panel title="Rotor face" sub="Trial-weight positions and the fitted heavy spot">
        <div className="kc3fig"><RotorFace heavy={res?.residual_angle_deg} weights={nums(rc.rows).map((q) => ({ angle: Number(q.angle), color: "#E69F00", size: 7 }))} label="Trial-weight positions and fitted heavy spot" /></div></Panel>
    </div>
  </>} />;

  // ---------------------------------------------------------------- tab: high-speed (influence-coefficient) balancing
  const setInit = (j: number, k: string, v: string) => setIb({ ...ib, initial: ib.initial.map((q: Json, m: number) => (m === j ? { ...q, [k]: Number(v) } : q)) });
  const setTrial = (i: number, k: string, v: string) => setIb({ ...ib, trials: ib.trials.map((q: Json, m: number) => (m === i ? { ...q, [k]: Number(v) } : q)) });
  const setRead = (i: number, j: number, k: string, v: string) => setIb({ ...ib, trials: ib.trials.map((q: Json, m: number) => (m === i ? { ...q, readings: q.readings.map((x: Json, n: number) => (n === j ? { ...x, [k]: Number(v) } : x)) } : q)) });
  const probes: string[] = PROBES_IB(ib);
  const ibRows = [{ run: "Initial", w: null, a: null, r: ib.initial }, ...ib.trials.map((t: Json, i: number) => ({ run: `${t.plane} trial`, i, w: t.weight_g_mm, a: t.angle_deg, r: t.readings }))];
  const highspeed = () => <SplitLayout page="shoptest-hs" left={
    <InputsPanel page="shoptest-hs" title="Readings">
      <Fold id="runs" title="Runs: amplitude ∠ phase" help="c3-highspeed" meta={<span>{ib.trials.length} trial runs</span>}>
        <section className="ktw"><div className="ktsc"><table className="krt kc3grid">
          <thead><tr><th className="l">Run</th><th>Weight</th><th>Angle</th>{probes.flatMap((p) => [<th key={p}>{p}</th>, <th key={`${p}p`}>∠</th>])}</tr>
            <tr className="un"><th className="l" /><th>g·mm</th><th>°</th>{probes.flatMap((p) => [<th key={p}>µm</th>, <th key={`${p}p`}>°</th>])}</tr></thead>
          <tbody>{ibRows.map((row: Json, ri: number) => <tr key={ri}><td className="l">{row.run}</td>
            <td>{row.i === undefined ? "–" : <input style={{ width: 62 }} aria-label={`${row.run} weight`} value={row.w} onChange={(e) => setTrial(row.i, "weight_g_mm", e.target.value)} />}</td>
            <td>{row.i === undefined ? "–" : <input style={{ width: 44 }} aria-label={`${row.run} angle`} value={row.a} onChange={(e) => setTrial(row.i, "angle_deg", e.target.value)} />}</td>
            {row.r.flatMap((p: Json, j: number) => [
              <td key={`a${j}`}><input style={{ width: 44 }} aria-label={`${row.run} ${p.probe} amplitude`} value={p.amp} onChange={(e) => (row.i === undefined ? setInit(j, "amp", e.target.value) : setRead(row.i, j, "amp", e.target.value))} /></td>,
              <td key={`p${j}`}><input style={{ width: 44 }} aria-label={`${row.run} ${p.probe} phase`} value={p.phase} onChange={(e) => (row.i === undefined ? setInit(j, "phase", e.target.value) : setRead(row.i, j, "phase", e.target.value))} /></td>])}
          </tr>)}</tbody></table></div></section>
        <div className="kc3acts"><button className="kbtn pri" onClick={() => load({ influence: ib })}>CALCULATE CORRECTIONS</button></div>
        <p>Enter the initial run and one trial run per plane (trial weight at its angle), then calculate.</p>
      </Fold>
    </InputsPanel>} right={<>
    <ErrLine text={err} />{busyLine}
    {inf ? <>
      <div className="krow">
        <ResultTable title="Correction weights" rows={inf.corrections} cols={[{ key: "p", label: "Plane", get: (q) => q.plane, text: true },
          { key: "w", label: "Correction", sym: "U", get: (q) => q.weight_g_mm, unit: "g·mm", nd: 0 }, { key: "a", label: "Angle", get: (q) => q.angle_deg, unit: "°", nd: 0 }]} />
        <ResultTable title="Vibration before and predicted after" rows={inf.initial.map((q: Json, i: number) => ({ ...q, after: inf.predicted[i].amp }))} cols={[
          { key: "p", label: "Probe", get: (q) => q.probe, text: true }, { key: "b", label: "Before", get: (q) => q.amp, unit: "µm", nd: 1 },
          { key: "a", label: "Predicted after", get: (q) => q.after, unit: "µm", nd: 2 }]} />
      </div>
      <Panel title="Correction weights on the rotor" sub="Each plane, with the predicted vibration vector">
        <div className="kc3faces">{inf.corrections.map((q: Json, i: number) => <RotorFace key={i} weights={[{ angle: q.angle_deg, color: "#009E73", size: 12, label: `${kfmt(q.weight_g_mm, 0)}` }]}
          vib={{ amp: Math.min(60, inf.predicted[i]?.amp ?? 0), phase: inf.predicted[i]?.phase ?? 0 }} label={q.plane} />)}</div></Panel>
    </> : <EmptyState title="No corrections yet" text="Enter the initial run and one trial run per plane in the readings, then Calculate corrections." actions={<button className="kbtn pri" onClick={() => load({ influence: ib })}>CALCULATE CORRECTIONS</button>} />}
  </>} />;

  // ---------------------------------------------------------------- tab: overspeed test record
  const overspeed = () => <SplitLayout page="shoptest-os" left={
    <InputsPanel page="shoptest-os" title="Record sheet">
      <Fold id="os" title="Diameters before and after" help="c3-overspeed" meta={foldMeta((os?.rows ?? []).filter((q: Json) => q.status === "pass").length, 0, (os?.rows ?? []).filter((q: Json) => q.status === "fail").length)}>
        <p>Overspeed test at 115 % MCS for at least 1 min; measure each diameter before and after.</p>
        <EditGrid title="Diameters" rows={osm} onCell={(i, k, v) => setOsm(osm.map((x, j) => (j === i ? { ...x, [k]: v } : x)))}
          cols={[{ key: "location", label: "Location", text: true, ro: (q) => q.location }, { key: "before_mm", label: "Before", unit: "mm", w: 80 }, { key: "after_mm", label: "After", unit: "mm", w: 80 }]} />
        <div className="kc3acts"><button className="kbtn pri" onClick={() => load({ overspeed_measured: osm.filter((q) => q.before_mm !== "" && q.after_mm !== "").map((q) => ({ location: q.location, before_mm: Number(q.before_mm), after_mm: Number(q.after_mm) })) })}>EVALUATE</button></div>
      </Fold>
    </InputsPanel>} right={<>
    <ErrLine text={err} />{busyLine}
    <ResultTable title="Overspeed test record" sub="115 % MCS, ≥ 1 min" rows={osm.map((q) => ({ ...q, row: os?.rows?.find((x: Json) => x.location === q.location) }))}
      mark={(q) => markOf(q.row?.status)} cols={[{ key: "l", label: "Location", get: (q) => q.location, text: true },
        { key: "b", label: "Diameter before", get: (q) => (q.before_mm === "" ? "–" : Number(q.before_mm)), unit: "mm", nd: 3 },
        { key: "a", label: "After", get: (q) => (q.after_mm === "" ? "–" : Number(q.after_mm)), unit: "mm", nd: 3 },
        { key: "c", label: "Change, radial", get: (q) => q.row?.radial_change_um ?? "–", unit: "µm", nd: 1 },
        { key: "al", label: "Allowable", get: (q) => os?.allowable_um?.[q.location] ?? "–", unit: "µm", nd: 0 }]} />
    {Object.keys(os?.predicted_um ?? {}).length
      ? <ResultTable title="Predicted by the 3D FEA" sub={os?.status ? <StatusMark s={os.status} /> : undefined} rows={Object.entries(os.predicted_um).map(([k, x]) => ({ k, x }))}
        cols={[{ key: "k", label: "Location", get: (q) => q.k, text: true }, { key: "x", label: "Permanent growth, radial", get: (q) => q.x, unit: "µm", nd: 2 }]} />
      : <EmptyState title="No FEA prediction" text="Run the 3D FEA (Impeller FEA validation) to predict the permanent growth; its Spin test tab animates the test." actions={<span />} />}
  </>} />;

  return (
    <KitPage id="shoptest">
      {d?.trace && <Register traces={[d.trace]} />}
      {header}{bar}
      {tab === "results" ? results() : tab === "residual" ? residual() : tab === "highspeed" ? highspeed() : tab === "overspeed" ? overspeed()
        : (d?.trace ? <HowTab traces={[d.trace]} /> : <div className="kscroll content-06"><p className="muted">Calculating…</p></div>)}
    </KitPage>
  );
}
