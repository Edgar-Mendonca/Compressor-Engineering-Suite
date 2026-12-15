import { useEffect, useRef, useState } from "react";
import { fmt, type Json } from "../api";
import { safeName, saveFrom } from "../files";
import { LiveChart } from "../components/LiveChart";
import { Pid, type Sel } from "../components/Pid";
import { svgToPng } from "../components/testTags";
import { Register } from "../components/Calc";
import { CheckBar, EmptyState, Field, Fold, InputsPanel, KitPage, KpiStrip, PageHeader, Panel, ResultTable, Seg, Skeleton, SplitLayout, usePageTab } from "../kit/kit";
import { splitUnit, type Ctx } from "./common";
import { ChecksTable, HowTab, tcol } from "./kc2";

// Compressor-system dynamics (0.7.3 page kit): editable P&ID (nodes, valves, controllers), study presets with editable events, time-domain run
// (backend dynamics/engine.py), animated P&ID and map, live trends and the report.

const ACTIONS: Record<string, string> = { trip: "Driver trip", valve: "Set valve opening", release: "Release valve to its controller",
  controller: "Controller on / off", speed: "Speed set-point", speed_step: "Speed set-point step" };
const C = ["#0b5cad", "#d55e00", "#009e73", "#cc79a7", "#e69f00", "#56b4e9", "#7f7f7f", "#000"];
const NEW: Record<string, Json> = {
  volume: { type: "volume", label: "New volume", V_m3: 2, P_bara: 30, T_c: 35 },
  cooler: { type: "cooler", label: "New cooler", V_m3: 2, P_bara: 30, T_c: 35, T_out_c: 35, tau_s: 2 },
  valve: { type: "valve", label: "New valve", Cv: 300, open: 0, stroke_s: 2, char: "linear" },
  check: { type: "check", label: "New check valve", Cv: 1000, open: 1, stroke_s: 0.3 },
  pipe: { type: "pipe", label: "New pipe", Cv: 3000, open: 1 },
};
const NEW_LABEL: Record<string, string> = { volume: "Volume", cooler: "Cooler", valve: "Valve", check: "Check valve", pipe: "Pipe" };

// Plain labels (with units) for the model's parameters. Values marked % are stored as fractions and shown as %.
const LABELS: Record<string, string> = {
  from: "From", to: "To", label: "Name", V_m3: "Volume m³", P_bara: "Initial pressure bara", T_c: "Initial temperature °C",
  T_out_c: "Outlet temperature °C", tau_s: "Thermal time constant s", Cv: "Flow coefficient Cv (US)", open: "Opening %", stroke_s: "Stroke time s",
  char: "Trim characteristic", xT: "Pressure drop ratio factor xT", rated_rpm: "Rated speed rpm", design_kg_s: "Design mass flow kg/s",
  L_m: "Equivalent duct length m", A_m2: "Duct flow area m²", compressor: "Compressor", valve: "Valve", margin: "Control line margin %",
  kp: "Proportional gain Kp", ti_s: "Integral time s", trip_line: "Trip line margin %", open_on_trip: "Open on driver trip", enabled: "In service",
  action: "Action (direct / reverse)", setpoint_bara: "Set-point bara",
};
const DRIVER_LABELS: Record<string, string> = {
  type: "Driver type", rated_kw: "Rated power kW", J_kgm2: "Train inertia kg·m²", speed_setpoint: "Speed set-point %",
  ramp_frac_s: "Speed ramp rate %/s", kp: "Speed controller gain Kp", ti_s: "Speed controller integral time s",
  max_torque: "Torque limit (× rated)", loss_frac: "Mechanical losses (% of rated power)",
};
const PCT = new Set(["open", "margin", "trip_line", "speed_setpoint", "ramp_frac_s", "loss_frac"]);
const nice = (k: string) => k.replace(/_/g, " ").replace(/^./, (x) => x.toUpperCase());
/** Kit unit of a label unit (bara -> bar(a), converted in US; s, m³ stay). */
const kunit = (u: string) => (u === "bara" ? "bar(a)" : u === "%/s" ? "%/s" : u);

/** The parameters of one model item as kit fields (the 0.6 property table). */
function Props({ obj, nodes, set, labels = LABELS }: { obj: Json; nodes: string[]; set: (o: Json) => void; labels?: Record<string, string> }) {
  const skip = ["id", "type", "x", "y", "from", "to", "P_settle_bara"];
  const lab = (k: string) => labels[k] ?? LABELS[k] ?? nice(k);
  return <>
    {"from" in obj && (["from", "to"] as const).map((k) => <Field key={k} label={lab(k)} value={obj[k]} options={nodes.map((n) => [n, n])} onChange={(v) => set({ ...obj, [k]: v })} />)}
    {Object.entries(obj).filter(([k, v]) => !skip.includes(k) && ["number", "string", "boolean"].includes(typeof v)).map(([k, v]) => {
      if (typeof v === "boolean") return <Field key={k} label={lab(k)} value={v} kind="bool" onChange={(x) => set({ ...obj, [k]: x })} />;
      if (k === "char") return <Field key={k} label={lab(k)} value={v} options={["linear", "equal%", "quick"].map((x) => [x, x])} onChange={(x) => set({ ...obj, [k]: x })} />;
      if (typeof v === "string") return <Field key={k} label={lab(k)} value={v} kind="text" wide onChange={(x) => set({ ...obj, [k]: x })} />;
      const [name, u0] = splitUnit(lab(k));
      const pct = PCT.has(k);
      const u = pct ? "%" : kunit(u0);
      const shown = pct ? Number(((v as number) * 100).toPrecision(6)) : v;
      const nd = Math.abs(shown as number) >= 100 || Number.isInteger(shown) ? 0 : Math.abs(shown as number) >= 1 ? 2 : 3;
      return <Field key={k} label={u0 || pct ? name : lab(k)} value={shown} unit={u || "-"} nd={nd} title={lab(k)}
        onChange={(x) => set({ ...obj, [k]: pct ? (x as number) / 100 : x })} />;
    })}
  </>;
}

export function DynamicsPage(c: Ctx) {
  const [net, setNet] = useState<Json>(c.project?.dynamics?.network ?? null);
  const [scs, setScs] = useState<Json>(null);
  const [key, setKey] = useState("esd");
  const [sc, setSc] = useState<Json>(null);
  const [res, setRes] = useState<Json>(null);
  const [stale, setStale] = useState(false);
  const [f, setF] = useState(0);
  const [play, setPlay] = useState(false);
  const [rate, setRate] = useState(1);
  const [sel, setSel] = useState<Sel>(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const pidRef = useRef<SVGSVGElement>(null);
  const seq = useRef(0);
  const sm = res?.summary;
  const checkItems = sm && sc ? [{ check: `No surge during the study: ${sc.title}`, criterion: "operating point stays on the right of the surge line at speed",
    value: sm.surge ? `${sm.surge_cycles} surge cycle(s)` : `min. margin ${sm.min_surge_margin_pct != null ? fmt(sm.min_surge_margin_pct, 1) : "–"} %`,
    status: sm.verdict === "pass" ? "pass" : "fail", reference: "Dynamic study" }] : [];
  const tabs = [{ id: "results", label: "Study" }, { id: "inputs", label: "Model & events" }, { id: "checks", label: "Checks", n: checkItems.length || "" }, { id: "how", label: "How it is calculated" }];
  const [tab, setTab] = usePageTab("dynamics", tabs);

  const post = async (url: string, body: Json) => {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ project: c.project, ...body }) });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? r.statusText);
    return r.json();
  };
  const store = (n: Json) => { setNet(n); c.setProject({ ...c.project, dynamics: { ...(c.project.dynamics ?? {}), network: n } }); };
  const save = (n: Json) => { store(n); if (res) setStale(true); };
  /** Simulate a study; only the latest request may update the page. */
  const simulate = async (n: Json, s: Json, title: string) => {
    const id = ++seq.current;
    setBusy(`Simulating: ${title}…`); setErr(""); setPlay(false);
    try {
      const r = await post("/api/dynamics/run", { network: n, scenario: s });
      if (id === seq.current) { setRes(r); setStale(false); setF(0); setPlay(true); }
    } catch (e) { if (id === seq.current) setErr(String(e)); }
    if (id === seq.current) setBusy("");
  };
  const load = async (reset = false) => {
    setBusy("Building the dynamic model from the design…"); setErr("");
    try {
      const m = await post("/api/dynamics/model", { network: reset ? null : net, reset });
      const n = reset || !net ? m.network : net;
      setScs(m.scenarios); setSc(m.scenarios[key]);
      // the network built from the design stays on the page until the user edits or resets it: opening the page must not
      // change the project (0.7.2 fix: it set the unsaved mark after every run)
      if (reset) store(n); else if (!net) setNet(n);
      setBusy("");
      await simulate(n, m.scenarios[key], m.scenarios[key]?.title ?? key);   // show a result on open: one study takes a few seconds
    } catch (e) { setErr(String(e)); setBusy(""); }
  };
  useEffect(() => { if (c.results) load(); }, [c.results]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {          // playback: real time x rate
    if (!play || !res) return;
    let raf = 0, last = performance.now();
    const dt = res.t[1] - res.t[0];
    const tick = (now: number) => {
      const steps = ((now - last) / 1000) * rate / dt;
      if (steps >= 1) { last = now; setF((x) => { const y = Math.min(x + Math.floor(steps), res.t.length - 1); if (y === res.t.length - 1) setPlay(false); return y; }); }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [play, res, rate]);

  const header = <PageHeader crumb={["Dynamics"]} title="Transients" help="c2-dynamics" tabs={tabs} tab={tab} onTab={setTab} />;
  if (!c.results || !net || !sc) return <KitPage id="dynamics">{header}<CheckBar items={[]} empty="Run a study to see its verdict." /><div className="kscroll">
    {!c.results ? (c.running ? <Skeleton caption="Running the analysis" /> : <EmptyState text="Run the analysis first: the dynamic model is built from the design (map, gas, volumes, valves, driver and train inertia)." />)
      : err ? <Panel title="The dynamic model could not be built"><p style={{ margin: 0, color: "var(--err-fg)" }}>{err}</p></Panel> : <Skeleton caption={busy || "Loading…"} />}</div></KitPage>;

  const run = () => simulate(net, sc, sc.title ?? key);
  const pickStudy = (k: string) => { setKey(k); setSc(scs[k]); setRes(null); simulate(net, scs[k], scs[k]?.title ?? k); };
  const editSc = (s: Json) => { setSc(s); if (res) setStale(true); };
  const report = async (all: boolean) => {
    setBusy(all ? "Running every study for the report…" : "Building the report…");
    try { await saveFrom("/api/dynamics/report.pdf", { project: c.project, network: net, scenario: sc, all, images: { pid: await svgToPng(pidRef.current) } }, `${safeName(c.project.name)}_dynamics_${key}.pdf`); }
    catch (e) { setErr(String(e)); }
    setBusy("");
  };
  const nodeIds = net.nodes.map((n: Json) => n.id);
  const list = sel?.kind === "node" ? "nodes" : sel?.kind === "link" ? "links" : "controllers";
  const obj = sel ? net[list]?.find((x: Json) => x.id === sel.id) : null;
  const upd = (o: Json) => save({ ...net, [list]: net[list].map((x: Json) => (x.id === o.id ? o : x)) });
  const add = (t: string) => {
    const isNode = t === "volume" || t === "cooler", arr = isNode ? net.nodes : net.links;
    const pre = { volume: "V", cooler: "E", valve: "XV", check: "NRV", pipe: "L" }[t]!;
    let n = 1; while (arr.some((x: Json) => x.id === `${pre}-${200 + n}`)) n++;
    const id = `${pre}-${200 + n}`;
    if (isNode) save({ ...net, nodes: [...net.nodes, { id, ...NEW[t], x: 560, y: 120 }] });
    else save({ ...net, links: [...net.links, { id, ...NEW[t], from: nodeIds[1], to: nodeIds[2] }] });
    setSel({ kind: isNode ? "node" : "link", id });
  };
  const del = () => {
    if (!sel || (sel.kind === "link" && obj?.type === "compressor")) return;
    if (sel.kind === "node") save({ ...net, nodes: net.nodes.filter((x: Json) => x.id !== sel.id), links: net.links.filter((l: Json) => l.from !== sel.id && l.to !== sel.id) });
    else save({ ...net, [list]: net[list].filter((x: Json) => x.id !== sel.id) });
    setSel(null);
  };
  const ids = [...net.links.filter((l: Json) => l.type === "valve").map((l: Json) => l.id), ...(net.controllers ?? []).map((x: Json) => x.id)];
  const setEv = (i: number, e: Json) => editSc({ ...sc, events: sc.events.map((x: Json, j: number) => (j === i ? e : x)) });

  const t = res?.t ?? [], tf = t[f] ?? 0, cm = res?.compressor;
  const mg = (net.controllers ?? []).find((x: Json) => x.type === "antisurge")?.margin ?? 0.1;
  const map = res?.map, sl = [0.3, 0.5, 0.7, 0.9, 1, 1.05];
  const ev = (sc.events ?? []).map((e: Json) => ({ x: e.t, color: "#9aa3ab", dash: true }));
  const part = (y: number[]) => y.slice(0, f + 1);
  const pid = <Pid ref={pidRef} net={net} res={res} f={f} sel={sel} onSel={setSel}
    onMove={(id, x, y) => store({ ...net, nodes: net.nodes.map((n: Json) => (n.id === id ? { ...n, x, y } : n)) })} />;
  const running = busy.startsWith("Simulating");
  const runBtn = <button className="kbtn pri" disabled={!!busy} onClick={run} data-testid="dyn-run">{running ? "SIMULATING…" : res && !stale ? "RUN AGAIN" : "RUN STUDY"}</button>;
  const status = <>
    {busy && <div className="kskcap" style={{ padding: "4px 0" }}><i className="kspin" />{busy}</div>}
    {err && <p style={{ color: "var(--err-fg)", fontSize: 11.5 }}>{err}</p>}
    {stale && !busy && <p style={{ color: "var(--warn-fg)", fontSize: 11.5 }}>The model or the events changed since this result: press Run study to update it.</p>}
    {!res && !busy && !err && <p>No result for this study yet: press Run study (a few seconds).</p>}
  </>;
  const studyFold = <Fold id="study" title="Study" help="c2-dyn-study" meta={<span>{sm ? (sm.verdict === "pass" ? "✓ pass" : "× fail") : ""}</span>}>
    <Field label="Study" value={key} options={Object.entries(scs ?? {}).map(([k, v]: [string, Json]) => [k, v.title])} onChange={(v) => pickStudy(String(v))} />
    <Field label="Duration" value={sc.duration_s} unit="s" nd={0} range={[1, 3600]} onChange={(v) => editSc({ ...sc, duration_s: Number(v) || 1 })} />
    <div style={{ display: "flex", gap: 6, flexWrap: "wrap", padding: "8px 0 4px" }}>{runBtn}
      <button className="kbtn" disabled={!!busy} onClick={() => report(false)}>REPORT PDF</button>
      <button className="kbtn" disabled={!!busy} onClick={() => report(true)}>ALL STUDIES PDF</button></div>
    {status}
  </Fold>;

  const kpis = sm ? <KpiStrip items={[
    { label: "Verdict", value: sm.verdict === "pass" ? "Pass" : "Fail", sub: "no surge during the study", state: sm.verdict === "pass" ? "ok" : "fail" },
    { label: "Surge cycles", value: String(sm.surge_cycles ?? 0), sub: sm.surge ? "the compressor surged" : "no surge", state: sm.surge ? "fail" : "ok" },
    { label: "Minimum surge margin", value: sm.min_surge_margin_pct ?? "–", unit: "%", nd: 1, sub: `control line at ${fmt(mg * 100, 0)} %` },
    { label: "Peak discharge temperature", value: sm.max_discharge_c, unit: "°C", nd: 0 },
    { label: "Peak pressure", value: sm.max_pressure_bara, unit: "bar(a)", nd: 1 },
    { label: "Settle-out pressure", value: sm.settle_out_bara || "–", unit: "bar(a)", nd: 1 },
    { label: "Speed now", value: cm.speed_frac[f] * 100, unit: "%", nd: 1, sub: `at t = ${fmt(tf, 1)} s` },
    { label: "Surge margin now", value: cm.surge_margin[f], unit: "%", nd: 1, sub: `at t = ${fmt(tf, 1)} s` }]} /> : null;
  const pidPanel = (sub: string, tools?: React.ReactNode, foot?: React.ReactNode) => <Panel title={`P&ID · ${sc.title}`} sub={sub} tools={tools}>
    <div data-testid="dyn-pid">{pid}</div>{foot}</Panel>;
  const playback = res && <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 8 }}>
    <button className="kbtn pri" onClick={() => { if (f >= t.length - 1) setF(0); setPlay(!play); }}>{play ? "PAUSE" : "PLAY"}</button>
    <Seg value={String(rate)} items={[0.5, 1, 2, 5].map((x) => [String(x), `${x}×`] as [string, string])} onChange={(v) => setRate(Number(v))} label="Playback rate" />
    <input type="range" min={0} max={t.length - 1} value={f} onChange={(e) => { setPlay(false); setF(Number(e.target.value)); }} style={{ flex: 1, accentColor: "var(--blue)" }} aria-label="Time" />
    <span style={{ font: "11px var(--mono)", color: "var(--text2)", whiteSpace: "nowrap" }}>{fmt(tf, 2)} / {fmt(t[t.length - 1], 1)} s</span>
  </div>;
  const lc = (title: string, el: React.ReactNode) => <Panel title={title}>{el}</Panel>;

  const results = <>
    {kpis}
    {pidPanel("Animated with the result; select an item on the Model & events tab to edit it", undefined, playback)}
    {res && <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
      {lc("Operating point on the map", <LiveChart xl="Actual suction flow [m³/h]" yl="Head [kJ/kg]" h={300}
        xr={[Math.min(0, ...cm.q_am3_h), Math.max(...map.q) * 1.12]} yrange={[0, Math.max(...map.h) * 1.25]}
        series={[...sl.map((s) => ({ x: map.q.map((q: number) => q * s), y: map.h.map((h: number) => h * s * s), color: "#c3ccd6", width: 1 })),
          { x: sl.map((s) => map.q_surge * s), y: sl.map((s) => map.h_surge * s * s), color: "#c0392b", width: 1.8, name: "surge line" },
          { x: sl.map((s) => map.q_surge * s * (1 + mg)), y: sl.map((s) => map.h_surge * s * s), color: "#e69f00", width: 1.2, name: "control line" },
          { x: part(cm.q_am3_h), y: part(cm.head_kj_kg), color: "#0b5cad", width: 1.4, name: "path" }]}
        markers={[{ x: cm.q_am3_h[f], y: cm.head_kj_kg[f], color: cm.surge_margin[f] < 0 ? "#c0392b" : "#30a46c", label: "now" }]} />)}
      {lc("Surge margin and speed", <LiveChart xl="Time [s]" yl="[%]" h={300} xr={[0, t[t.length - 1]]} yrange={[-120, 110]} cursor={tf} vlines={ev}
        hlines={[{ y: mg * 100, color: "#e69f00", label: "control line" }, { y: 0, color: "#c0392b", label: "surge" }]}
        series={[{ x: part(t), y: part(cm.surge_margin), color: C[0], name: "surge margin", width: 1.4 }, { x: part(t), y: part(cm.speed_frac.map((v: number) => v * 100)), color: C[1], name: "speed", width: 1.4 }]} />)}
      {lc("Pressures", <LiveChart xl="Time [s]" yl="Pressure [bar(a)]" h={240} xr={[0, t[t.length - 1]]} cursor={tf} vlines={ev}
        series={net.nodes.filter((n: Json) => n.type !== "source" && n.type !== "sink").map((n: Json, i: number) => ({ x: part(t), y: part(res.nodes[n.id].P_bara), color: C[i % 8], name: n.id, width: 1.3 }))} />)}
      {lc("Flows (negative = reverse)", <LiveChart xl="Time [s]" yl="Mass flow [kg/s]" h={240} xr={[0, t[t.length - 1]]} cursor={tf} vlines={ev}
        series={net.links.filter((l: Json) => l.type !== "pipe").map((l: Json, i: number) => ({ x: part(t), y: part(res.links[l.id].mdot_kg_s), color: C[i % 8], name: l.id, width: 1.3 }))} />)}
      {lc("Valve openings", <LiveChart xl="Time [s]" yl="Opening [%]" h={220} xr={[0, t[t.length - 1]]} yrange={[0, 105]} cursor={tf} vlines={ev}
        series={net.links.filter((l: Json) => l.type === "valve").map((l: Json, i: number) => ({ x: part(t), y: part(res.links[l.id].open.map((v: number) => v * 100)), color: C[i % 8], name: l.id, width: 1.3 }))} />)}
      {lc("Power and discharge temperature", <LiveChart xl="Time [s]" yl="Power [kW]" yr="Temperature [°C]" h={220} xr={[0, t[t.length - 1]]} cursor={tf} vlines={ev}
        series={[{ x: part(t), y: part(cm.power_kw), color: C[0], name: "gas power", width: 1.3 }, { x: part(t), y: part(cm.Td_kw), color: C[2], name: "driver", width: 1.1 },
          { x: part(t), y: part(cm.T_out_c), color: C[1], name: "discharge temperature", width: 1.3, right: true }]} />)}
    </div>}
  </>;

  const modelInputs = <InputsPanel page="dynamics-model">
    {studyFold}
    <Fold id="item" title={sel ? `${sel.id}${obj?.label ? ` · ${obj.label}` : ""}` : "Selected item"} help="c2-dyn-item">
      <div className="kaddrow" style={{ flexWrap: "wrap" }}>{Object.keys(NEW).map((k) => <button key={k} className="kbtn" onClick={() => add(k)}>+ {NEW_LABEL[k].toUpperCase()}</button>)}
        {sel && <button className="kbtn" onClick={del} disabled={sel.kind === "link" && obj?.type === "compressor"}>DELETE {sel.id}</button>}</div>
      {obj ? <Props obj={obj} nodes={nodeIds} set={upd} /> : <p>Select an item on the P&amp;ID to edit it. Valves: flow coefficient Cv (US), opening, stroke time, trim. Volumes: m³ and initial
        pressure / temperature. Controller: control line margin, trip line, gain, integral time.</p>}
    </Fold>
    <Fold id="driver" title="Driver and train" help="c2-dyn-driver"><Props obj={net.driver} nodes={[]} labels={DRIVER_LABELS} set={(d) => save({ ...net, driver: d })} /></Fold>
  </InputsPanel>;

  const evRows: Json[] = (sc.events ?? []).map((e: Json, i: number) => ({ ...e, _i: i }));
  const model = <>
    {pidPanel("Drag the equipment; select a vessel, valve, the compressor or a controller bubble to edit it", <button className="kbtn" disabled={!!busy}
      onClick={() => { if (confirm("Rebuild the P&ID from the design? Your edits are lost.")) load(true); }}>RESET P&amp;ID</button>)}
    <ResultTable title={`Events · ${sc.title}`} sub="Timed actions of the study" rows={evRows} testid="dyn-events"
      tools={<button className="kbtn" onClick={() => editSc({ ...sc, events: [...(sc.events ?? []), { t: 2, action: "valve", id: ids[0], open: 0 }] })}>+ EVENT</button>}
      cols={[tcol("t", "Time", (e) => <input value={e.t} aria-label="Time s" onChange={(x) => setEv(e._i, { ...strip(e), t: Number(x.target.value) || 0 })} />, { unit: "s", csv: (e) => String(e.t) }),
        tcol("a", "Action", (e) => <select value={e.action} onChange={(x) => setEv(e._i, { ...strip(e), action: x.target.value })}>
          {Object.entries(ACTIONS).filter(([a]) => a !== "speed_step" || e.action === a).map(([a, l]) => <option key={a} value={a}>{l}</option>)}</select>, { csv: (e) => ACTIONS[e.action] ?? e.action }),
        tcol("i", "Item", (e) => (["valve", "release", "controller"].includes(e.action) ? <select value={e.id ?? ""} onChange={(x) => setEv(e._i, { ...strip(e), id: x.target.value })}>
          <option value="" />{ids.map((v: string) => <option key={v}>{v}</option>)}</select> : "–"), { csv: (e) => e.id ?? "" }),
        tcol("v", "Value", (e) => (e.action === "valve" ? <input value={e.open} aria-label="Opening 0–1" onChange={(x) => setEv(e._i, { ...strip(e), open: Number(x.target.value) })} />
          : e.action === "speed" || e.action === "speed_step" ? <input value={e.value} aria-label="Speed fraction" onChange={(x) => setEv(e._i, { ...strip(e), value: Number(x.target.value) })} />
            : e.action === "controller" ? <select value={e.on ? "on" : "off"} onChange={(x) => setEv(e._i, { ...strip(e), on: x.target.value === "on" })}><option>on</option><option>off</option></select> : "–"),
        { csv: (e) => String(e.open ?? e.value ?? (e.on == null ? "" : e.on ? "on" : "off")) }),
        tcol("x", "", (e) => <button className="kbtn" aria-label="Remove event" onClick={() => editSc({ ...sc, events: sc.events.filter((_: Json, j: number) => j !== e._i) })}>×</button>, { csv: () => "" })]}
      foot={<span>Set valve opening: value 0–1 (overrides the controller) · Release: back to its controller · Controller: on / off · Speed set-point: fraction of rated speed (step: change of that fraction).</span>} />
  </>;

  return (
    <KitPage id="dynamics">
      {res?.trace && <Register traces={[res.trace]} />}
      {header}
      <CheckBar items={checkItems} empty="Run a study to see its verdict." onShow={() => { setTab("results"); return true; }} />
      {tab === "results" ? <SplitLayout page="dynamics" left={<InputsPanel page="dynamics">{studyFold}
        <Fold id="driver" title="Driver and train" help="c2-dyn-driver" open={false}><Props obj={net.driver} nodes={[]} labels={DRIVER_LABELS} set={(d) => save({ ...net, driver: d })} /></Fold></InputsPanel>} right={results} />
        : tab === "inputs" ? <SplitLayout page="dynamics" left={modelInputs} right={model} />
          : tab === "checks" ? <div className="kscroll"><ChecksTable items={checkItems} empty="Run a study to see its verdict." sub={checkItems.length ? "This study" : undefined} /></div>
            : res?.trace ? <HowTab traces={[res.trace]} /> : <div className="kscroll"><EmptyState title="No study yet" text="Run a study to see how it is calculated." actions={<span />} /></div>}
    </KitPage>
  );
}
/** An event without the table's row index. */
const strip = (e: Json) => { const { _i, ...rest } = e; void _i; return rest; };
