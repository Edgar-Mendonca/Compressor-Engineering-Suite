import { useEffect, useRef, useState } from "react";
import { fmt, type Json } from "../api";
import { safeName, saveFrom } from "../files";
import { LiveChart } from "../components/LiveChart";
import { Pid, type Sel } from "../components/Pid";
import { svgToPng } from "../components/testTags";
import { Register } from "../components/Calc";
import { Checks, Kpis, ModulePage, Spinner, Trace, type Ctx, type Kpi } from "./common";

// Compressor-system dynamics: editable P&ID (nodes, valves, controllers), study presets with editable
// events, time-domain run (backend dynamics/engine.py), animated P&ID and map, live trends and the report.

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
const shown = (k: string, v: unknown) => (PCT.has(k) && typeof v === "number" ? Number((v * 100).toPrecision(6)) : v);

function Props({ obj, nodes, set, labels = LABELS }: { obj: Json; nodes: string[]; set: (o: Json) => void; labels?: Record<string, string> }) {
  const skip = ["id", "type", "x", "y", "from", "to", "P_settle_bara"];
  const lab = (k: string) => labels[k] ?? LABELS[k] ?? nice(k);
  const parse = (k: string, raw: string, old: unknown) => {
    if (typeof old !== "number" || raw === "" || isNaN(Number(raw))) return raw;
    return PCT.has(k) ? Number(raw) / 100 : Number(raw);
  };
  return <table className="t"><tbody>
    {"from" in obj && (["from", "to"] as const).map((k) => <tr key={k}><td className="muted">{lab(k)}</td><td>
      <select className="inp" value={obj[k]} onChange={(e) => set({ ...obj, [k]: e.target.value })}>{nodes.map((n) => <option key={n}>{n}</option>)}</select></td></tr>)}
    {Object.entries(obj).filter(([k, v]) => !skip.includes(k) && ["number", "string", "boolean"].includes(typeof v)).map(([k, v]) =>
      <tr key={k}><td className="muted">{lab(k)}</td><td>
        {typeof v === "boolean" ? <input type="checkbox" checked={v} onChange={(e) => set({ ...obj, [k]: e.target.checked })} />
          : k === "char" ? <select className="inp" value={v as string} onChange={(e) => set({ ...obj, [k]: e.target.value })}>{["linear", "equal%", "quick"].map((x) => <option key={x}>{x}</option>)}</select>
            : <input className="inp" value={String(shown(k, v))} onChange={(e) => set({ ...obj, [k]: parse(k, e.target.value, v) })} />}
      </td></tr>)}
  </tbody></table>;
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

  const title = "Dynamics & anti-surge";
  const lead = <>Time-domain simulation of the compressor system: ESD and driver trip, anti-surge control, blocked discharge, start-up, normal stop and
    settle-out. The P&amp;ID is built from the design; edit it on the Model &amp; events tab, then run a study.{res?.trace && <Register traces={[res.trace]} />}</>;
  if (!c.results) return <><h2>{title}</h2><p className="muted">Run the analysis first: the dynamic model is built from the design (map, gas, volumes, valves, driver and train inertia).</p></>;
  if (!net || !sc) return <><h2>{title}</h2><p className="lead">{lead}</p>{err ? <p className="error">{err}</p> : <Spinner text={busy || "Loading…"} />}</>;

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

  const t = res?.t ?? [], tf = t[f] ?? 0, cm = res?.compressor, sm = res?.summary;
  const mg = (net.controllers ?? []).find((x: Json) => x.type === "antisurge")?.margin ?? 0.1;
  const map = res?.map, sl = [0.3, 0.5, 0.7, 0.9, 1, 1.05];
  const ev = (sc.events ?? []).map((e: Json) => ({ x: e.t, color: "#9aa3ab", dash: true }));
  const part = (y: number[]) => y.slice(0, f + 1);
  const pid = <Pid ref={pidRef} net={net} res={res} f={f} sel={sel} onSel={setSel}
    onMove={(id, x, y) => store({ ...net, nodes: net.nodes.map((n: Json) => (n.id === id ? { ...n, x, y } : n)) })} />;
  const studyPick = <select className="inp" value={key} onChange={(e) => pickStudy(e.target.value)} aria-label="Study">
    {Object.entries(scs ?? {}).map(([k, v]: [string, Json]) => <option key={k} value={k}>{v.title}</option>)}</select>;
  const running = busy.startsWith("Simulating");
  const runBtn = <button className="btn primary" disabled={!!busy} onClick={run}>{running ? "Simulating…" : res && !stale ? "Run again" : "Run study"}</button>;

  const kpis: Kpi[] = sm ? [
    ["Verdict", sm.verdict === "pass" ? "Pass" : "Fail", "no surge during the study", sm.verdict === "pass" ? "pass" : "fail"],
    ["Surge cycles", String(sm.surge_cycles ?? 0), sm.surge ? "the compressor surged" : "no surge", sm.surge ? "fail" : "pass"],
    ["Minimum surge margin (%)", sm.min_surge_margin_pct != null ? fmt(sm.min_surge_margin_pct, 1) : "–", `control line at ${fmt(mg * 100, 0)} %`],
    ["Peak discharge temperature (°C)", fmt(sm.max_discharge_c, 0)],
    ["Peak pressure (bara)", fmt(sm.max_pressure_bara, 1)],
    ["Settle-out pressure (bara)", sm.settle_out_bara ? fmt(sm.settle_out_bara, 1) : "–"],
    ["Speed now (%)", fmt(cm.speed_frac[f] * 100, 1), `at t = ${fmt(tf, 1)} s`],
    ["Surge margin now (%)", fmt(cm.surge_margin[f], 1), `at t = ${fmt(tf, 1)} s`],
  ] : [];

  const results = () => <>
    <div className="row" style={{ flexWrap: "wrap", gap: 8, marginBottom: 10, alignItems: "center" }}>
      <label className="muted">Study {studyPick}</label>{runBtn}
      <button className="btn" disabled={!!busy} onClick={() => report(false)}>Report, this study (PDF)</button>
      <button className="btn" disabled={!!busy} onClick={() => report(true)}>Report, all studies (PDF)</button>
    </div>
    {err && <p className="error">{err}</p>}
    {busy && <Spinner text={busy} />}
    {stale && !busy && <div className="notice">The model or the events changed since this result: press <b>Run study</b> to update it.</div>}
    {!res && !busy && !err && <div className="notice">No result for this study yet: press <b>Run study</b> (a few seconds).</div>}
    {sm && <Kpis items={kpis} />}
    <div className="card">
      {pid}
      {res && <div className="row" style={{ gap: 8, marginTop: 8, alignItems: "center" }}>
        <button className="btn primary" onClick={() => { if (f >= t.length - 1) setF(0); setPlay(!play); }}>{play ? "Pause" : "Play"}</button>
        {[0.5, 1, 2, 5].map((r) => <button key={r} className={`chip ${rate === r ? "on" : ""}`} onClick={() => setRate(r)}>{r}×</button>)}
        <input type="range" min={0} max={t.length - 1} value={f} onChange={(e) => { setPlay(false); setF(Number(e.target.value)); }} style={{ flex: 1 }} aria-label="Time" />
        <span className="mono">{fmt(tf, 2)} / {fmt(t[t.length - 1], 1)} s</span>
      </div>}
    </div>
    {res && <div className="grid" style={{ gridTemplateColumns: "1fr 1fr", marginTop: 12 }}>
      <LiveChart title="Operating point on the map" xl="Actual suction flow (m³/h)" yl="Head (kJ/kg)" h={300}
        xr={[Math.min(0, ...cm.q_am3_h), Math.max(...map.q) * 1.12]} yrange={[0, Math.max(...map.h) * 1.25]}
        series={[...sl.map((s) => ({ x: map.q.map((q: number) => q * s), y: map.h.map((h: number) => h * s * s), color: "#c3ccd6", width: 1 })),
          { x: sl.map((s) => map.q_surge * s), y: sl.map((s) => map.h_surge * s * s), color: "#c0392b", width: 1.8, name: "surge line" },
          { x: sl.map((s) => map.q_surge * s * (1 + mg)), y: sl.map((s) => map.h_surge * s * s), color: "#e69f00", width: 1.2, name: "control line" },
          { x: part(cm.q_am3_h), y: part(cm.head_kj_kg), color: "#0b5cad", width: 1.4, name: "path" }]}
        markers={[{ x: cm.q_am3_h[f], y: cm.head_kj_kg[f], color: cm.surge_margin[f] < 0 ? "#c0392b" : "#30a46c", label: "now" }]} />
      <LiveChart title="Surge margin and speed (%)" xl="Time (s)" yl="%" h={300} xr={[0, t[t.length - 1]]} yrange={[-120, 110]} cursor={tf} vlines={ev}
        hlines={[{ y: mg * 100, color: "#e69f00", label: "control line" }, { y: 0, color: "#c0392b", label: "surge" }]}
        series={[{ x: part(t), y: part(cm.surge_margin), color: C[0], name: "surge margin", width: 1.4 }, { x: part(t), y: part(cm.speed_frac.map((v: number) => v * 100)), color: C[1], name: "speed", width: 1.4 }]} />
      <LiveChart title="Pressures (bara)" xl="Time (s)" yl="bara" h={240} xr={[0, t[t.length - 1]]} cursor={tf} vlines={ev}
        series={net.nodes.filter((n: Json) => n.type !== "source" && n.type !== "sink").map((n: Json, i: number) => ({ x: part(t), y: part(res.nodes[n.id].P_bara), color: C[i % 8], name: n.id, width: 1.3 }))} />
      <LiveChart title="Flows (kg/s, negative = reverse)" xl="Time (s)" yl="kg/s" h={240} xr={[0, t[t.length - 1]]} cursor={tf} vlines={ev}
        series={net.links.filter((l: Json) => l.type !== "pipe").map((l: Json, i: number) => ({ x: part(t), y: part(res.links[l.id].mdot_kg_s), color: C[i % 8], name: l.id, width: 1.3 }))} />
      <LiveChart title="Valve openings (%)" xl="Time (s)" yl="%" h={220} xr={[0, t[t.length - 1]]} yrange={[0, 105]} cursor={tf} vlines={ev}
        series={net.links.filter((l: Json) => l.type === "valve").map((l: Json, i: number) => ({ x: part(t), y: part(res.links[l.id].open.map((v: number) => v * 100)), color: C[i % 8], name: l.id, width: 1.3 }))} />
      <LiveChart title="Power (kW) and discharge temperature (°C)" xl="Time (s)" yl="kW" yr="°C" h={220} xr={[0, t[t.length - 1]]} cursor={tf} vlines={ev}
        series={[{ x: part(t), y: part(cm.power_kw), color: C[0], name: "gas power", width: 1.3 }, { x: part(t), y: part(cm.Td_kw), color: C[2], name: "driver", width: 1.1 },
          { x: part(t), y: part(cm.T_out_c), color: C[1], name: "discharge temperature", width: 1.3, right: true }]} />
    </div>}
  </>;

  const inputs = () => <>
    <div className="row" style={{ flexWrap: "wrap", gap: 8, marginBottom: 10, alignItems: "center" }}>
      <label className="muted">Study {studyPick}</label>
      <label className="muted">Duration s <input className="inp" style={{ width: 70 }} value={sc.duration_s} onChange={(e) => editSc({ ...sc, duration_s: Number(e.target.value) || 1 })} /></label>
      {runBtn}
      <button className="btn" disabled={!!busy} onClick={() => { if (confirm("Rebuild the P&ID from the design? Your edits are lost.")) load(true); }}>Reset P&amp;ID</button>
      {busy && <Spinner text={busy} />}
    </div>
    {err && <p className="error">{err}</p>}
    <p className="muted small">Drag the equipment; select a vessel, valve, the compressor or a controller bubble to edit it below.</p>
    <div className="card">{pid}</div>
    <div className="grid" style={{ gridTemplateColumns: "1fr 1fr", marginTop: 12 }}>
      <div className="card"><h3>{sel ? `${sel.id} — ${obj?.label ?? ""}` : "Edit the model"}</h3>
        <div className="chips">{Object.keys(NEW).map((k) => <button key={k} className="chip" onClick={() => add(k)}>+ {NEW_LABEL[k]}</button>)}
          {sel && <button className="chip" onClick={del}>Delete {sel.id}</button>}</div>
        {obj ? <Props obj={obj} nodes={nodeIds} set={upd} /> : <p className="muted small">Select an item on the P&amp;ID to edit it.
          Valves: flow coefficient Cv (US), opening, stroke time, trim. Volumes: m³ and initial pressure / temperature. Controller: control line margin, trip line, gain, integral time.</p>}
        <h3 style={{ marginTop: 10 }}>Driver and train</h3>
        <Props obj={net.driver} nodes={[]} labels={DRIVER_LABELS} set={(d) => save({ ...net, driver: d })} />
      </div>
      <div className="card"><h3>Events — {sc.title}</h3>
        <table className="t"><thead><tr><th>Time (s)</th><th>Action</th><th>Item</th><th>Value</th><th /></tr></thead><tbody>
          {(sc.events ?? []).map((e: Json, i: number) => <tr key={i}>
            <td><input className="inp" style={{ width: 60 }} value={e.t} onChange={(x) => setEv(i, { ...e, t: Number(x.target.value) || 0 })} aria-label="Time s" /></td>
            <td><select className="inp" value={e.action} onChange={(x) => setEv(i, { ...e, action: x.target.value })}>
              {Object.entries(ACTIONS).filter(([a]) => a !== "speed_step" || e.action === a).map(([a, l]) => <option key={a} value={a}>{l}</option>)}</select></td>
            <td>{["valve", "release", "controller"].includes(e.action) && <select className="inp" value={e.id ?? ""} onChange={(x) => setEv(i, { ...e, id: x.target.value })}>
              <option value="" />{ids.map((v: string) => <option key={v}>{v}</option>)}</select>}</td>
            <td>{e.action === "valve" ? <input className="inp" style={{ width: 60 }} value={e.open} onChange={(x) => setEv(i, { ...e, open: Number(x.target.value) })} aria-label="Opening 0–1" />
              : e.action === "speed" || e.action === "speed_step" ? <input className="inp" style={{ width: 60 }} value={e.value} onChange={(x) => setEv(i, { ...e, value: Number(x.target.value) })} aria-label="Speed fraction" />
                : e.action === "controller" ? <select className="inp" value={e.on ? "on" : "off"} onChange={(x) => setEv(i, { ...e, on: x.target.value === "on" })}><option>on</option><option>off</option></select> : null}</td>
            <td><button className="chip" aria-label="Remove event" onClick={() => editSc({ ...sc, events: sc.events.filter((_: Json, j: number) => j !== i) })}>×</button></td></tr>)}
        </tbody></table>
        <button className="chip" onClick={() => editSc({ ...sc, events: [...(sc.events ?? []), { t: 2, action: "valve", id: ids[0], open: 0 }] })}>+ Event</button>
        <p className="muted small">Set valve opening: value 0–1 (overrides the controller) · Release: back to its controller · Controller: on / off ·
          Speed set-point: fraction of rated speed (step: change of that fraction).</p>
      </div>
    </div>
  </>;

  const checkItems = sm ? [{ check: `No surge during the study: ${sc.title}`, criterion: "operating point stays on the right of the surge line at speed",
    value: sm.surge ? `${sm.surge_cycles} surge cycle(s)` : `min. margin ${sm.min_surge_margin_pct != null ? fmt(sm.min_surge_margin_pct, 1) : "–"} %`,
    status: sm.verdict === "pass" ? "pass" : "fail", reference: "Dynamic study" }] : [];

  return <ModulePage title={title} checks={checkItems} lead={lead}
    tabs={[
      { id: "results", label: "Results", body: results },
      { id: "inputs", label: "Model & events", body: inputs },
      { id: "checks", label: "Checks", body: () => <Checks items={checkItems} empty="Run a study to see its verdict." /> },
      { id: "how", label: "How it is calculated", body: () => (res?.trace ? <Trace trace={res.trace} /> : <p className="muted">Run a study to see how it is calculated.</p>) },
    ]} />;
}
