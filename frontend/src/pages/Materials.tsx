import { useEffect, useState } from "react";
import { api, fmt, type Json } from "../api";
import { Register } from "../components/Calc";
import { safeName, saveFrom } from "../files";
import { CheckBar, EmptyState, Field, Fold, foldMeta, InputsPanel, KitPage, KpiStrip, PageHeader, Panel, ResultTable, Seg, Skeleton, SplitLayout,
  useKit, usePageTab, type Mark } from "../kit/kit";
import { SchemaFields } from "../kit/schema";
import { show } from "../kit/units";
import { checksFor, splitUnit } from "./common";
import { Chart, ChecksTable, HowTab, ncol, pc, tcol, tidy } from "./kc2";

// Material assessment (0.7.3 page kit): per-location sour/wet service, SSC domains, corrosion acceptance, automatic selection, weld overlay,
// SOP and contaminants. Results from materials/assessment.py.

type Ctx = { schema: Json; project: Json; setProject: (p: Json) => void; results: Json; running?: boolean };

const VERDICT: Record<string, [string, string]> = { outside: ["fail", "Outside limits"], evidence: ["attention", "Evidence needed"],
  within: ["pass", "Within limits"] };
const DOMAIN_FILL: Record<string, string> = { D0: "#2E9E6B", D1: "#E6C229", D2: "#F28E1C", D3: "#C0392B" };
const LIMITS: [string, string][] = [["min_temp_c", "Min T °C"], ["max_temp_c", "Max T °C"], ["max_hardness_hrc", "Max HRC"],
  ["measured_hardness_hrc", "Meas. HRC"], ["max_wet_ph2s_bar", "Wet pH₂S bar"], ["max_pco2_bar", "pCO₂ bar"], ["min_ph", "Min pH"],
  ["max_chloride_ppm", "Cl⁻ ppm"], ["corrosion_allowance_mm", "CA mm"]];
const OVR: [string, string, number][] = [["P_bara", "Pressure bara", 2], ["T_c", "Temperature °C", 1], ["h2o_pct", "H₂O %", 3], ["co2_pct", "CO₂ %", 2], ["h2s_pct", "H₂S %", 1]];
const statusOf = (c: Json) => (c?.acceptance?.status === "fail" ? "outside" : c?.status ?? "evidence");
const vMark = (c: Json): Mark => ({ outside: "fail", evidence: "att", within: "ok" } as Record<string, Mark>)[statusOf(c)];
const sMark = (s: string): Mark => (["pass", "within", "compliant", "ok"].includes(s) ? "ok" : s === "fail" || s === "outside" ? "fail" : s === "review" ? "rev" : "att");
const unitFix = (u: string) => (u === "bara" ? "bar(a)" : u);

/** Schematic half-section of a straight-through casing; each part coloured by its verdict, click for details. */
function CrossSection({ comps, n, sel, setSel, mode }: { comps: Json[]; n: number; sel: string; setSel: (s: string) => void; mode: string }) {
  const by = Object.fromEntries(comps.map((c) => [c.component, c]));
  const fill = (name: string) => {
    const c = by[name];
    if (!c) return "#C9CED3";
    if (mode === "environment") return c.wet ? "#4C9BEA" : "#C9CED3";
    return ({ outside: "#E57368", evidence: "#F2C46D", within: "#7CC69B" } as Record<string, string>)[statusOf(c)] ?? "#C9CED3";
  };
  const part = (name: string, el: JSX.Element) => (
    <g key={name + el.key} className={`xpart ${sel === name ? "sel" : ""}`} fill={fill(name)} onClick={() => setSel(name)}>
      <title>{name}{by[name] ? ` · ${by[name].material}` : ""}</title>{el}</g>);
  const N = Math.max(1, Math.min(n, 10));
  const x0 = 250, x1 = 690, w = (x1 - x0) / N;
  const overlay = new Set<string>(comps.filter((c) => c.selection?.overlay).map((c) => c.component));
  return (
    <svg viewBox="0 0 1000 360" className="xsec" role="img" aria-label="Compressor cross-section" style={{ border: 0 }}>
      <line x1="20" y1="335" x2="980" y2="335" stroke="#5B6878" strokeDasharray="14 5 3 5" strokeWidth="1" />
      {part("Shaft", <rect key="s" x="30" y="300" width="940" height="32" />)}
      {part("Casing", <path key="c" d="M150 40 H850 V82 H820 V8 H760 V82 H262 V8 H202 V82 H150 Z" />)}
      {part("Inlet cover", <rect key="ic" x="112" y="40" width="40" height="252" />)}
      {part("Discharge cover", <rect key="dc" x="848" y="40" width="40" height="252" />)}
      {part("Inlet plenum", <path key="ip" d="M168 90 H240 Q252 150 246 214 H222 Q228 150 214 114 H168 Z" />)}
      {Array.from({ length: N - 1 }, (_, i) => part("Diaphragms", <rect key={`d${i}`} x={x0 + w * (i + 1) - 7} y="96" width="14" height="150" />))}
      {Array.from({ length: N }, (_, i) => {
        const a = x0 + w * i + 10, b = a + w - 26;
        return part(i === 0 ? "First impeller" : "Other impellers",
          <path key={`i${i}`} d={`M${a} 296 L${a} 190 Q${a + 4} 150 ${b - 6} 140 L${b} 140 L${b} 296 Z`} />);
      })}
      {part("Discharge scroll", <rect key="ds" x="704" y="100" width="70" height="96" rx="34" />)}
      {part("Balance drum", <rect key="bd" x="784" y="246" width="54" height="52" />)}
      {part("Shaft sleeve", <rect key="sl" x="168" y="288" width="72" height="11" />)}
      {Array.from({ length: N }, (_, i) => part("Labyrinths", <rect key={`l${i}`} x={x0 + w * i + 4} y="262" width="8" height="20" />))}
      {part("Labyrinths", <rect key="lb" x="790" y="236" width="42" height="9" />)}
      {(overlay.has("Casing") || overlay.has("Inlet cover")) &&
        <path d="M152 292 V44 M202 82 V8 M262 8 V82 H330" fill="none" stroke="#B5D334" strokeWidth="6" pointerEvents="none" opacity=".9" />}
      <text x="232" y="28" className="xlab">Inlet</text><text x="790" y="28" className="xlab">Discharge</text>
    </svg>
  );
}
const Sw = ({ c, l }: { c: string; l: string }) => <span className="li" style={{ ["--c" as string]: c }}><i className="dot" style={{ borderRadius: 2 }} />{l}</span>;
const List = ({ items, cls }: { items: string[]; cls?: string }) => <ul style={{ margin: "2px 0 8px", paddingLeft: 18 }}>{items.map((t) => <li key={t} className={cls}>{t}</li>)}</ul>;

export function MaterialsPage(c: Ctx) {
  const { sys } = useKit();
  const [db, setDb] = useState<Json>(null);
  const [sel, setSel] = useState("First impeller");
  const [mode, setMode] = useState("verdict");
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.materials().then(setDb).catch(() => undefined); }, []);
  const p = c.project, ma = p.material_assessment, res = c.results?.material_assessment;
  const setMA = (v: Json) => c.setProject({ ...p, material_assessment: v });
  const comps: Json[] = res?.components ?? [];
  const records: Json[] = ma.records.length ? ma.records : comps.map((x: Json) => {
    const keep = ["component", "material", "wetted_surface", "evidence_reference", "verified", "component_class", "overlay", ...LIMITS.map(([k]) => k),
      "max_dry_ph2s_bar", "corrosion_resistant"];
    return Object.fromEntries(keep.filter((k) => k in x).map((k) => [k, x[k]]));
  });
  const setRec = (i: number, k: string, v: unknown) => setMA({ ...ma, records: records.map((x, j) => (j === i ? { ...x, [k]: v } : x)) });
  const nval = (v: string) => (v === "" ? null : parseFloat(v));
  const cond: Json[] = res?.conditions ?? [];
  const ovr = (loc: string) => ma.stage_overrides.find((o: Json) => o.location === loc) ?? {};
  const setOvr = (loc: string, k: string, v: number | null) => {
    const rest = ma.stage_overrides.filter((o: Json) => o.location !== loc);
    const cur = { ...ovr(loc), location: loc, [k]: v };
    const any = Object.entries(cur).some(([kk, vv]) => kk !== "location" && vv !== null && vv !== undefined);
    setMA({ ...ma, stage_overrides: any ? [...rest, cur] : rest });
  };
  const n = c.results?.casings?.reduce((a: number, k: Json) => a + k.impellers.impellers.length, 0) ?? 6;
  const report = async () => {
    setBusy(true);
    try { await saveFrom("/api/export/material-selection.pdf", { project: p, level: "full" }, `${safeName(p.name)}_material_selection.pdf`); }
    finally { setBusy(false); }
  };
  const checks = checksFor(c.results, ["materials"]);
  const pd = c.results?.pressure_design, ss = c.results?.sour_service;
  const psChecks: Json[] = [...(pd?.checks ?? []), ...(ss?.checks ?? [])];
  const psBad = psChecks.filter((k) => k.status === "fail").length;
  const tabs = [{ id: "results", label: "Components" }, { id: "service", label: "Service conditions", n: cond.length || "" }, { id: "overlay", label: "Overlay & SOP" },
    { id: "pressure", label: "Pressure, MDMT & sour", n: psBad || "" }, { id: "db", label: "Database" }, { id: "checks", label: "Checks", n: checks.length || "" }, { id: "how", label: "How it is calculated" }];
  const [tab, setTab] = usePageTab("materials", tabs);

  const dp = res?.charts?.dew_point, ssc = res?.charts?.ssc;
  const pi = comps.findIndex((x) => x.component === sel);
  const picked = comps[pi];
  const rec = pi >= 0 ? records[pi] : null;
  const maxDomain = cond.reduce((a, x) => Math.max(a, x.domain_index ?? 0), 0);
  const accFails = comps.filter((x) => x.acceptance?.status === "fail").length;
  const nm = (m: Mark) => comps.filter((x) => vMark(x) === m).length;

  const header = <PageHeader crumb={["Mechanical"]} title="Material assessment" help="c2-materials" tabs={tabs} tab={tab} onTab={setTab}
    tools={<button className="kbtn" disabled={!res || busy} onClick={report} title="Material selection report (PDF)">
      <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M6 1v7M3 4l3-3 3 3M1.5 8v2.5h9V8" stroke="currentColor" fill="none" strokeWidth="1.2" /></svg>{busy ? "PREPARING…" : "REPORT PDF"}</button>} />;

  const inputs = (
    <InputsPanel page="materials">
      {picked && rec && <Fold id="rec" title={`Record · ${picked.component}`} help="c2-ma-rec" meta={foldMeta(vMark(picked) === "ok" ? 1 : 0, vMark(picked) === "att" ? 1 : 0, vMark(picked) === "fail" ? 1 : 0)}>
        <Field label="Component" value={picked.component} options={comps.map((x) => [x.component, x.component])} onChange={(v) => setSel(String(v))} />
        <Field label="Material" value={rec.material ?? ""} options={(db?.materials ?? [{ key: rec.material }]).map((m: Json) => [m.key, m.key])} onChange={(v) => setRec(pi, "material", v)} />
        <Field label="Evidence reference" value={rec.evidence_reference ?? ""} kind="text" placeholder="doc / cert ref" onChange={(v) => setRec(pi, "evidence_reference", v)} />
        <Field label="Verified" value={!!rec.verified} kind="bool" onChange={(v) => setRec(pi, "verified", v)}
          state={rec.verified ? undefined : "attention"} msg={rec.verified ? undefined : "Not verified: the component needs evidence."} />
        <div className="kfsub">Documented limits</div>
        {LIMITS.map(([k, l]) => { const [name, u] = splitUnit(l); return <Field key={k} label={name} value={rec[k] ?? null} unit={u === "HRC" ? "-" : u || "-"} nd={k.includes("ph2s") || k.includes("pco2") ? 3 : u === "mm" ? 2 : 1}
          nullable placeholder="–" hint={u === "HRC" ? "HRC" : undefined} onChange={(v) => setRec(pi, k, v)} />; })}
      </Fold>}
      <Fold id="crit" title="Acceptance criteria" help="c2-ma-crit" meta={<span>{res ? `blade ${fmt(res.blade_thickness_mm, 1)} mm` : ""}</span>}>
        {res && <p>Blade thickness used: {fmt(res.blade_thickness_mm, 1)} mm ({res.blade_thickness_basis}).</p>}
        {ma.acceptance_criteria.map((k: Json, i: number) => {
          const upd = (f: string, v: Json) => setMA({ ...ma, acceptance_criteria: ma.acceptance_criteria.map((q: Json, j: number) => (j === i ? { ...q, [f]: v } : q)) });
          const cls = `${k.component_class}${k.component_class === "impeller" ? ` > ${k.blade_min_mm ?? 0}${k.blade_max_mm ? ` ≤ ${k.blade_max_mm}` : ""} mm` : ""}`;
          return <div key={i}><div className="kfsub" style={{ textTransform: "none", letterSpacing: 0, fontFamily: "var(--sans)", fontSize: 11 }}>{cls}</div>
            <Field label="Max corrosion rate" value={k.max_cr_mm_y} unit="mm/y" nd={3} onChange={(v) => upd("max_cr_mm_y", v)} />
            <Field label="Max total loss" value={k.max_total_mm} unit="mm" nd={2} onChange={(v) => upd("max_total_mm", v)} /></div>;
        })}
      </Fold>
      <Fold id="in" title="Assessment inputs" help="c2-ma-in">
        <SchemaFields schema={c.schema} def="MaterialAssessment" value={ma} onChange={setMA} skip={["records", "weld_overlay", "sop", "contaminants"]} />
      </Fold>
      <Fold id="pd" title="Pressure, temperature & MDMT" help="c2-ma-pd" open={false}><p className="muted" style={{ margin: "0 0 6px", fontSize: 11 }}>
        Datasheet construction values (MAWP, relief, hydrotest, design temperatures, MDMT, materials) take precedence; these are the app's own assumptions.</p>
        <SchemaFields schema={c.schema} def="PressureDesign" value={p.pressure_design ?? {}} onChange={(v) => c.setProject({ ...p, pressure_design: v })} /></Fold>
      <Fold id="weld" title="Weld overlay" help="c2-ma-weld" open={false}><SchemaFields schema={c.schema} def="WeldOverlay" value={ma.weld_overlay} onChange={(v) => setMA({ ...ma, weld_overlay: v })} /></Fold>
      <Fold id="sop" title="Settle-out (SOP) and standstill" help="c2-ma-sop" open={false}><SchemaFields schema={c.schema} def="SOPSettings" value={ma.sop} onChange={(v) => setMA({ ...ma, sop: v })} /></Fold>
      <Fold id="cont" title="Contaminants" help="c2-ma-cont" open={false}><SchemaFields schema={c.schema} def="Contaminants" value={ma.contaminants} onChange={(v) => setMA({ ...ma, contaminants: v })} /></Fold>
    </InputsPanel>
  );

  if (!res) return <KitPage id="materials">{header}<CheckBar items={checks} />
    <SplitLayout page="materials" left={inputs} right={c.running ? <Skeleton caption="Running the analysis · material assessment" />
      : <EmptyState text="This page shows the sour and wet service at every location, the material selection and the corrosion acceptance of every component once the analysis has run." />} /></KitPage>;

  const results = <>
    <KpiStrip items={[{ label: "Wet locations", value: String(cond.filter((x) => x.wet).length), sub: cond.filter((x) => x.wet).map((x) => x.location).join(", ") || "none" },
      { label: "Highest SSC domain", value: cond.some((x) => x.sour) ? `Domain ${maxDomain}` : "not sour" },
      { label: "Corrosion acceptance", value: accFails ? `${accFails} fail` : "all within", state: accFails ? "fail" : "ok" },
      { label: "Evidence needed", value: String(res.counts.evidence), sub: "components without a verified record", state: res.counts.evidence ? "att" : "ok" },
      { label: "Outside limits", value: String(res.counts.outside), state: res.counts.outside ? "fail" : "ok" },
      { label: "Weld overlay", value: res.weld_overlay?.required ? `required · ${res.weld_overlay.alloy}` : "not required" },
      { label: "SOP trip setpoint", value: res.sop?.trip_setpoint_c ?? "–", unit: "°C", nd: 1 }]} />
    <ResultTable title="Components" sub="Automatic selection, corrosion acceptance and evidence · click a row" testid="ma-components" rows={comps} mark={vMark}
      sel={(x) => x.component === sel} onRow={(x) => setSel(x.component)} tools={<span className="mut" style={{ fontSize: 11 }}>{foldMeta(nm("ok"), nm("att"), nm("fail"))}</span>}
      cols={[tcol("c", "Component", (x) => x.component), tcol("s", "Service", (x) => `${x.wet ? "Wet" : "Dry"} ${x.domain}`, { cls: (x) => (x.wet ? "x" : "mut") }),
        tcol("m", "Proposed material", (x) => x.selection?.designation ?? x.material), tcol("o", "Overlay", (x) => x.selection?.overlay ?? "–"),
        tcol("n", "NACE", (x) => x.selection?.nace ?? "review"), ncol("h", "Max HRC", (x) => x.selection?.max_hrc ?? "–", "-", 0),
        ncol("t", "Min T", (x) => x.selection?.min_temp_c ?? "–", "°C", 0), { key: "cr", label: "Corrosion rate / limit", unit: "mm/y", text: false, get: (x) => `${fmt(x.cr_mm_y, 3)} / ${fmt(x.limit_cr, 3)}` },
        { key: "ls", label: "Loss / limit", unit: "mm", text: false, get: (x) => `${show(x.loss_mm, "mm", sys, 2)[0]} / ${show(x.limit_total, "mm", sys, 1)[0]}` },
        tcol("v", "Verdict", (x) => (VERDICT[statusOf(x)] ?? VERDICT.evidence)[1])]}
      foot={<span>Edit the record of the selected component (inputs, first group) from qualified documents, then run again.</span>} />
    <div className="krow">
      <Panel title="Cross-section" sub="Click a part" style={{ flex: "1.3 1 0" }}
        tools={<Seg value={mode} items={[["verdict", "Verdict"], ["environment", "Wet / dry"]]} onChange={setMode} label="Colour by" />}>
        <div className="darkable"><CrossSection comps={comps} n={n} sel={sel} setSel={setSel} mode={mode} /></div>
        <div className="klgd" style={{ justifyContent: "flex-start", marginTop: 6 }}>{mode === "verdict" ? <><Sw c="#7CC69B" l="Within" /><Sw c="#F2C46D" l="Evidence needed" /><Sw c="#E57368" l="Outside / acceptance fail" /></>
          : <><Sw c="#4C9BEA" l="Wet" /><Sw c="#C9CED3" l="Dry" /></>}<Sw c="#B5D334" l="Weld overlay" /></div>
      </Panel>
      <Panel title={picked ? picked.component : "Component"} sub={picked ? picked.selection?.designation ?? picked.material : undefined}>
        {picked ? <>
          <p className="muted" style={{ margin: "0 0 6px" }}>{picked.location} · {picked.wet ? "wet" : "dry"} · {picked.domain} · surface {picked.surface}</p>
          <table className="krt" style={{ marginBottom: 8 }}><tbody>
            {[["NACE", picked.selection?.nace ?? "–"], ["Max hardness", picked.selection?.max_hrc != null ? `${picked.selection.max_hrc} HRC` : "–"],
              ["Min temperature", `${picked.selection?.min_temp_c ?? "–"} °C (MDMT ${picked.selection?.mdmt_c ?? res.mdmt_c} °C)`],
              ["Corrosion rate", `${fmt(picked.cr_mm_y, 3)} mm/y (limit ${fmt(picked.limit_cr, 3)} mm/y)`],
              ["Loss over life", `${fmt(picked.loss_mm, 2)} mm (limit ${fmt(picked.limit_total, 1)} mm)`],
              ["Verdict", (VERDICT[statusOf(picked)] ?? VERDICT.evidence)[1]]].map(([k, v]) => <tr key={k}><td className="l mut">{k}</td><td className="l">{v}</td></tr>)}
          </tbody></table>
          <b>Why this material</b><List items={picked.selection?.rationale ?? []} />
          {picked.selection?.alternatives?.length > 0 && <><b>Alternatives</b><List items={picked.selection.alternatives} /></>}
          {picked.selection?.nace_note && <p className="muted" style={{ fontSize: 11 }}>{picked.selection.nace_note}</p>}
          <b>Checks</b>
          <ul className="klist" style={{ listStyle: "none", padding: 0, margin: "4px 0 0" }}>
            {picked.failures.map((t: string) => <li key={t} style={{ display: "flex", gap: 6 }}><span className="kmg fail">×</span>{t}</li>)}
            {picked.missing.map((t: string) => <li key={t} style={{ display: "flex", gap: 6 }}><span className="kmg att">!</span>{t}</li>)}
            {picked.checks.map((t: string) => <li key={t} style={{ display: "flex", gap: 6 }}><span className="kmg ok">✓</span>{t}</li>)}</ul>
        </> : <p className="muted">Click a part of the section or a row of the table.</p>}
      </Panel>
    </div>
  </>;

  const service = <div className="kscroll">
    <ResultTable title="Service conditions by location" sub="Type a value in the first five columns to override the process value (vendor or measured data)" rows={cond} testid="ma-service"
      mark={(x) => (x.wet ? "att" : undefined)}
      cols={[tcol("l", "Location", (x) => <>{x.location}{x.source === "override" && <span className="mut"> · override</span>}{x.sop && <span className="mut"> · SOP</span>}</>, { csv: (x) => x.location }),
        ...OVR.map(([k, l, nd]): ReturnType<typeof tcol> => { const [name, u] = splitUnit(l); return tcol(k, name, (x) => <input value={ovr(x.location)[k] ?? ""} aria-label={`${x.location} ${l}`}
          placeholder={fmt(x[k], nd)} onChange={(e) => setOvr(x.location, k, nval(e.target.value))} />, { unit: unitFix(u), csv: (x) => String(ovr(x.location)[k] ?? x[k] ?? "") }); }),
        ncol("ph2s", "pH₂S", (x) => x.ph2s_bar, "bar", 3, { calc: "pH₂S bar" }), ncol("pco2", "pCO₂", (x) => x.pco2_bar, "bar", 3, { calc: "pCO₂ bar" }), ncol("ph", "pH", (x) => x.ph, "-", 2, { calc: "pH" }),
        tcol("sev", "Severity", (x) => <span className="dom" style={{ background: DOMAIN_FILL[x.domain] ?? "#999", whiteSpace: "nowrap" }}>{x.sour ? `Domain ${x.domain_index}` : "Non-sour"}</span>, { csv: (x) => (x.sour ? `Domain ${x.domain_index}` : "Non-sour") }),
        tcol("mo", "Moisture", (x) => x.moisture, { cls: (x) => (x.wet ? "x" : "mut") }),
        ncol("dew", "Water dew point", (x) => x.water_dew_point_c, "°C", 1, { calc: "Dew °C" }), ncol("cr", "Corrosion rate", (x) => x.cr_mm_y, "mm/y", 3, { calc: "CR mm/y" }),
        ncol("loss", `Loss over ${res.design_life_years} y`, (x) => x.cumulative_loss_mm, "mm", 2, { calc: `Loss ${res.design_life_years} y mm` })]}
      foot={<span>Blank inputs use the compressor results. Carbon-steel corrosion rate from de Waard–Milliams × {ma.corrosion_factor} with the O₂ factor; SOP rows {ma.sop.protected
        ? "are protected by the dew-point trip and not counted in component loss" : "count towards component loss"}.</span>} />
    {dp && ssc && <div className="krow">
      <Chart title="Water partial pressure against temperature" sub={dp.note} height={360} data={[
        { x: dp.saturation.map((q: number[]) => q[0]), y: dp.saturation.map((q: number[]) => q[1]), mode: "lines", name: "Water saturation", line: { color: "#0C1A2B" } },
        { x: dp.margin.map((q: number[]) => q[0]), y: dp.margin.map((q: number[]) => q[1]), mode: "lines", name: `Margin curve (+${dp.margin_c} °C)`, line: { color: pc(5), dash: "dash" } },
        ...([["Wet", (q: Json) => q.wet && !q.sop, "#C0392B", "circle"], ["Dry", (q: Json) => !q.wet && !q.sop, pc(0), "circle"], ["SOP", (q: Json) => q.sop, pc(4), "square"]] as [string, (q: Json) => boolean, string, string][]).map(
          ([name, f, col, sym]) => {
            const pts = dp.points.filter(f);
            return { x: pts.map((q: Json) => q.x), y: pts.map((q: Json) => q.y), text: pts.map((q: Json) => q.location), mode: "markers+text", name, marker: { color: col, symbol: sym, size: 9 } };
          })]}
        layout={{ xaxis: { title: "Temperature T [°C]", range: [0, 200] }, yaxis: { title: "H₂O partial pressure [bar]", type: dp.y_type } }} />
      <Chart title="SSC severity domains" sub={ssc.note} height={360} data={[
        ...ssc.boundaries.map((b: Json) => ({ x: b.points.map((q: number[]) => q[0]), y: b.points.map((q: number[]) => q[1]), mode: "lines", name: b.name, line: { color: "#2C65B0" }, showlegend: false })),
        ...([["Locations", (q: Json) => !q.sop, "#C0392B", "circle"], ["SOP", (q: Json) => q.sop, pc(4), "square"]] as [string, (q: Json) => boolean, string, string][]).map(([name, f, col, sym]) => {
          const pts = ssc.points.filter(f);
          return { x: pts.map((q: Json) => Math.max(q.x, ssc.x_range[0])), y: pts.map((q: Json) => q.y), mode: "markers", name, marker: { color: col, symbol: sym, size: 8 } };
        })]}
        layout={{ xaxis: { title: "pH₂S [bar]", type: "log", range: [Math.log10(ssc.x_range[0]), Math.log10(ssc.x_range[1])] },
          yaxis: { title: "pH [–]", range: ssc.y_range },
          shapes: [...ssc.regions.map((r: Json) => ({ type: "polygon", points: r.polygon, fillcolor: DOMAIN_FILL[r.domain], opacity: 0.16 })),
            { type: "line", x0: ssc.sour_threshold_bar, x1: ssc.sour_threshold_bar, yref: "paper", y0: 0, y1: 1, line: { color: "#2C65B0", width: 1.6 } }],
          annotations: [...ssc.regions.map((r: Json) => ({ x: r.label_at[0], y: r.label_at[1], text: `Domain ${r.label}`, color: "#7A1F14", bold: true, align: "center" })),
            { x: ssc.sour_threshold_bar, y: ssc.y_range?.[1], text: "sour threshold", color: "#2C65B0", align: "left" }] }} />
    </div>}
  </div>;

  const wo = res.weld_overlay, sop = res.sop;
  const overlay = <div className="kscroll">
    <ResultTable title="Weld overlay" sub={`${wo.status} · ${wo.statement}`} rows={wo.checks} mark={(k) => sMark(k.status)}
      cols={[tcol("c", "Check", (k) => <>{k.check}{k.note && <span className="mut" style={{ display: "block", fontSize: 11 }}>{k.note}</span>}</>, { cls: () => "wrap", csv: (k) => k.check }),
        tcol("cr", "Criterion", (k) => tidy(k.criterion)), tcol("v", "Value", (k) => tidy(k.value ?? "–")), tcol("s", "Status", (k) => k.status)]}
      foot={<span><b>Process steps:</b> {wo.process_steps.map((t: string, i: number) => `${i + 1}. ${t}`).join("  ")}</span>} />
    <div className="krow">
      <Panel title="Settle-out (SOP) and standstill" sub={sop.status}>
        <KpiStrip items={[{ label: "SOP pressure", value: sop.pressure_bara, unit: "bar(a)", nd: 2 }, { label: "SOP water dew point", value: sop.dew_point_c, unit: "°C", nd: 1 },
          { label: "SOP trip setpoint", value: sop.trip_setpoint_c, unit: "°C", nd: 1 }, { label: "Max pressurised standstill", value: sop.standstill_hours_max, unit: "h", nd: 0 }]} />
        <List items={sop.statements} />
      </Panel>
      <ResultTable title="Contaminants" rows={res.contaminants} mark={(k) => sMark(k.status)}
        cols={[tcol("i", "Item", (k) => k.item), tcol("v", "Value", (k) => tidy(k.value ?? "–")), tcol("l", "Limit", (k) => tidy(k.limit)), tcol("s", "Status", (k) => k.status),
          tcol("n", "Note", (k) => k.note, { cls: () => "mut wrap" })]} />
    </div>
  </div>;

  const S = pd?.summary ?? {};
  const shv = (v: unknown, u: string, nd = 1) => (typeof v === "number" ? show(v, u, sys, nd).join(" ") : v == null ? "–" : String(v));
  const pressureTab = <div className="kscroll">
    {pd ? <>
      <KpiStrip items={[{ label: "MAWP", value: S.mawp_barg, unit: "barg", nd: 2, sub: S.mawp_source, calc: "MAWP" },
        { label: "Highest discharge", value: S.max_discharge_barg, unit: "barg", nd: 2 }, { label: "Settle-out", value: S.settle_out_barg, unit: "barg", nd: 2 },
        { label: "Relief set", value: S.relief_barg, unit: "barg", nd: 2, sub: S.relief_source },
        { label: "Hydrotest (required)", value: S.hydrotest_required_barg, unit: "barg", nd: 2, sub: S.hydrotest_barg != null ? `datasheet ${fmt(S.hydrotest_barg, 2)} barg` : "not stated", calc: "Hydrotest barg" },
        { label: "Design T / hottest discharge", value: `${fmt(S.design_temperature_c, 0)} / ${fmt(S.max_discharge_c, 1)}`, unit: "-", sub: "°C" },
        { label: "MDMT / governing low T", value: `${fmt(S.mdmt_c, 0)} / ${fmt(S.governing_low_c, 1)}`, unit: "-", sub: `°C · ${S.governing_low ?? ""}` },
        { label: "Blowdown temperature", value: S.blowdown_c ?? "–", unit: "°C", nd: 1, sub: `isentropic bound ${fmt(S.blowdown_isentropic_c, 1)} °C`, calc: "Blowdown °C" },
        { label: "Highest pH₂S", value: ss?.max_ph2s_kpa ?? "–", unit: "-", nd: 3, sub: `kPa · ${ss?.sour ? "sour" : "not sour"} (limit ${ss?.threshold_kpa ?? 0.3} kPa)`,
          state: ss?.sour ? "att" : "ok", calc: "pH₂S kPa" }]} />
      <ChecksTable items={psChecks} title="Pressure, temperature, MDMT and sour-service checks" sub="Datasheet values when stated, else the app's own; every case and section" />
      <div className="krow">
        <ResultTable title="Inputs and their source" testid="pd-inputs" rows={pd.inputs} cols={[tcol("i", "Item", (x) => x.item),
          tcol("v", "Value", (x) => shv(x.value, x.unit || "-", x.unit === "barg" ? 2 : 1)), tcol("s", "Source", (x) => x.source, { cls: () => "mut wrap" })]} />
        <ResultTable title="Wetted materials · ISO 15156" sub={ss?.sour ? `Sour: ${fmt(ss.max_ph2s_kpa, 3)} kPa at ${ss.worst?.where}` : "Not sour"} testid="ss-materials"
          rows={ss?.materials ?? []} mark={(x) => sMark(x.status)}
          cols={[tcol("c", "Component", (x) => x.component), tcol("m", "Material", (x) => <>{x.key ?? x.material}{x.key && x.material !== x.key && <span className="mut" style={{ display: "block", fontSize: 11 }}>{x.material}</span>}</>, { csv: (x) => x.key ?? x.material }),
            tcol("p", "ISO 15156", (x) => (x.part ? `Part ${x.part} · ${x.iso_status}` : x.iso_status ?? "–")), ncol("h", "Max HRC", (x) => x.max_hrc ?? "–", "-", 0),
            tcol("s", "Result", (x) => x.status), tcol("n", "Conditions", (x) => (x.notes ?? []).slice(0, 3).join("; "), { cls: () => "mut wrap" })]} />
      </div>
      <div className="krow">
        <ResultTable title="Cases and sections" sub="Pressures and temperatures the checks use" testid="pd-cases" rows={pd.cases}
          cols={[tcol("c", "Case / stage", (x) => x.case), tcol("s", "Section", (x) => x.section || "–"), ncol("pi", "Suction", (x) => x.P_in_bara, "bar(a)", 2),
            ncol("ti", "Suction T", (x) => x.T_in_c, "°C", 1), ncol("po", "Discharge", (x) => x.P_out_bara, "bar(a)", 2), ncol("to", "Discharge T", (x) => x.T_out_c, "°C", 1)]} />
        <ResultTable title="Blowdown from settle-out" sub={`to ${fmt(c.project.pressure_design?.blowdown_to_bara ?? c.project.case_book?.barometer_bara ?? 1.013, 3)} bar(a), gas model, vapour only`}
          testid="pd-blowdown" rows={pd.blowdown} cols={[tcol("c", "Gas of", (x) => `${x.case}${x.section ? `, ${x.section}` : ""}`), ncol("mw", "MW", (x) => x.mw, "-", 2),
            ncol("h", "Isenthalpic", (x) => x.isenthalpic_c, "°C", 1), ncol("s", "Isentropic", (x) => x.isentropic_c, "°C", 1)]} />
        <ResultTable title="Pressure-part MDMT ratings" testid="pd-mdmt" rows={pd.materials} mark={(x) => sMark(x.status)}
          cols={[tcol("c", "Part", (x) => x.component), tcol("m", "Grade", (x) => x.key ?? x.material), ncol("r", "Rated to", (x) => x.rating_c, "°C", 0),
            tcol("b", "Basis", (x) => x.impact_basis ?? "", { cls: () => "mut wrap" })]} />
      </div>
    </> : <EmptyState text="Run the analysis to check the casing MAWP, hydrotest, design temperatures, MDMT and sour service." />}
  </div>;

  const dbTab = <div className="kscroll">{db ? <ResultTable title="Material database" sub={db._notice} rows={db.materials}
    cols={[tcol("k", "Material", (m) => m.key), tcol("f", "Family", (m) => String(m.family).replace(/_/g, " ")), ncol("y", "Yield", (m) => m.yield_mpa, "MPa", 0, { sym: "Sy" }),
      ncol("u", "Tensile", (m) => m.uts_mpa, "MPa", 0, { sym: "Su" }), ncol("tn", "Min T", (m) => m.min_temp_c, "°C", 0), ncol("tx", "Max T", (m) => m.max_temp_c, "°C", 0),
      ncol("h", "Sour max hardness", (m) => m.sour_max_hrc ?? "–", "-", 0, { sym: "HRC" }),
      tcol("cv", "Impact test", (m) => (m.impact_test_c != null ? `${m.impact_test_c} °C` : "exempt"), { csv: (m) => String(m.impact_test_c ?? "") }),
      tcol("iso", "ISO 15156", (m) => (m.iso15156?.part ? `Part ${m.iso15156.part} · ${m.iso15156.status}` : m.iso15156?.status ?? "–")),
      tcol("c", "Corrosion", (m) => m.corrosion, { cls: () => "wrap" }), tcol("src", "Source", (m) => m.source ?? "", { cls: () => "mut wrap" })]} />
    : <Skeleton caption="Loading the material database" />}</div>;

  return (
    <KitPage id="materials">
      {res.trace && <Register traces={[res.trace, pd?.trace, ss?.trace].filter(Boolean)} />}
      {header}
      <CheckBar items={checks} onShow={(i) => { const m = comps.find((x) => String(i.check).includes(x.component)); if (m) { setSel(m.component); setTab("results"); return true; } }} />
      {tab === "results" ? <SplitLayout page="materials" left={inputs} right={results} />
        : tab === "service" ? service : tab === "overlay" ? overlay : tab === "pressure" ? pressureTab : tab === "db" ? dbTab
          : tab === "checks" ? <div className="kscroll"><ChecksTable items={checks} sub="Materials, from the verification checklist" /></div>
            : <HowTab traces={[res.trace, pd?.trace, ss?.trace]} />}
    </KitPage>
  );
}

