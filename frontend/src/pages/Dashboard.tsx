import { useMemo } from "react";
import { fmt, type Json } from "../api";
import { MODULES } from "../modules";
import { checksFor, counts, Kpis, Table, type Ctx, type Kpi } from "./common";
import { StageOverview, type StageInfo } from "../workflow";
import { CASING_WORD, MACHINE_WORD } from "./drawings";

/** The page for each checklist module id, from the module list. */
export function pageForCheck(mod: string): string | undefined {
  return MODULES.find((m) => m.checks.some((c) => c !== "*" && (mod === c || mod.startsWith(c + "."))))?.id;
}

const filled = (v: unknown) => v !== null && v !== undefined && v !== "" && !(Array.isArray(v) && v.length === 0);
const tidy = (s: string) => String(s ?? "").replace(/degC/g, "°C").replace(/<=/g, "≤").replace(/>=/g, "≥");

export function DashboardPage(c: Ctx & { open: (id: string) => void; stale: boolean; stages?: Record<string, StageInfo> }) {
  const { project, schema, results: r, open } = c;
  const inputs = useMemo(() => {
    const keys = Object.keys(schema?.properties ?? {});
    const n = keys.filter((k) => filled(project?.[k])).length;
    return keys.length ? Math.round((100 * n) / keys.length) : 0;
  }, [project, schema]);
  const all = checksFor(r, ["*"]);
  const n = counts(all);
  const ops: Json[] = r?.operating_points ?? [];
  const pw = ops.map((o) => o.power_kw).filter((x) => x != null);
  const sm = ops.map((o) => o.surge_margin).filter((x) => x != null);
  const sp = ops.map((o) => o.speed_rpm).filter((x) => x != null);
  const s = r?.summary;
  const items: Kpi[] = [
    ["Inputs filled %", `${inputs}`, `${(project?.cases ?? []).length} operating cases`],
    r ? (n.fail ? ["Checks failing", `${n.fail}`, `${n.attention} attention · ${n.pass} pass of ${n.total}`, "fail"]
      : ["Checks needing attention", `${n.attention}`, `0 fail · ${n.pass} pass of ${n.total}`, n.attention ? "attention" : "pass"]) : ["Checks", "not run"],
    ...(r ? ([
      ["Highest shaft power kW", fmt(Math.max(...pw), 0), s ? `driver rating ${fmt(s.driver_rating_kw, 0)} kW` : undefined],
      ["Smallest surge margin %", fmt(100 * Math.min(...sm), 1), `limit ${fmt(100 * (project?.criteria?.surge_margin_min ?? 0.1), 0)} %`,
        Math.min(...sm) < (project?.criteria?.surge_margin_min ?? 0.1) ? "fail" : "pass"],
      ["Speed range rpm", `${fmt(Math.min(...sp), 0)}–${fmt(Math.max(...sp), 0)}`, s && `rated ${fmt(s.speed_rpm, 0)} rpm`],
      ["Configuration", s?.configuration ?? "–"],
      ...(r.geometry ? [(r.geometry.machine_type ?? "between_bearing") === "between_bearing"
        ? ["Casing bore × length mm", `${fmt(r.geometry.casing?.inner_diameter_mm, 0)} × ${fmt(r.geometry.casing?.length_mm, 0)}`,
          `${CASING_WORD[r.geometry.casing?.type] ?? r.geometry.casing?.type} · total mass ${fmt(r.geometry.masses?.total_kg / 1000, 1)} t`]
        : ["Machine type", MACHINE_WORD[r.geometry.machine_type] ?? String(r.geometry.machine_type),
          `${r.geometry.pinions?.length ? `${r.geometry.pinions.length} pinion${r.geometry.pinions.length > 1 ? "s" : ""} · ` : ""}${String(r.geometry.casing?.type ?? "").replace(/^./, (x) => x.toUpperCase())} · total mass ${fmt(r.geometry.masses?.total_kg / 1000, 1)} t${r.geometry.analysis_note ? " · rotor analysis not valid for this type (see Drawings)" : ""}`]] : []),
    ] as Kpi[]) : []),
  ];
  const attn = all.filter((i) => i.status === "fail" || i.status === "attention").sort((a, b) => (a.status === "fail" ? -1 : 1) - (b.status === "fail" ? -1 : 1));
  const next: [string, string | null][] = [];
  if (!r) next.push(["Check the design basis and the gas and cases, then press Run all.", "project"]);
  else {
    if (c.stale) next.push(["Inputs changed since the last run: press Run all to update the results.", null]);
    if (n.fail) next.push([`Fix the ${n.fail} failed check${n.fail > 1 ? "s" : ""} listed below.`, null]);
    if (n.attention) next.push([`Review the ${n.attention} check${n.attention > 1 ? "s" : ""} that need attention.`, null]);
    next.push(["Open the 3D impeller FEA to confirm the stresses at MCS and overspeed.", "impfea"]);
    next.push(["Export the report and data package.", "reports"]);
  }

  return (
    <div className="dash">
      <div className="phead"><h2>Project dashboard</h2></div>
      <p className="lead">The state of the whole project on one page: the workflow stages, inputs, results per case, and what still needs work.</p>
      {c.stages && <StageOverview stages={c.stages} open={open} project={project} />}
      <Kpis items={items} />
      <div className="grid">
        <div className="card"><h3>Next steps</h3>
          <ol className="attn">{next.map(([t, p]) => <li key={t}>{p ? <button onClick={() => open(p)}>{t}</button> : t}</li>)}</ol></div>
        <div className="card"><h3>Needs attention {attn.length > 0 && <span className="pill attention">{attn.length}</span>}</h3>
          {!r ? <p className="muted">Run the analysis to see the checks.</p> : !attn.length ? <p className="status pass">Every check passes.</p> :
            <ul className="attn">{attn.slice(0, 12).map((i, k) => {
              const p = pageForCheck(i.module);
              return <li key={k}><span className={`status ${i.status}`}>{i.status === "fail" ? "Fail" : "Attention"}</span>{" "}
                {p ? <button onClick={() => open(p)}>{tidy(i.check)}</button> : tidy(i.check)} <span className="muted small">{tidy(i.value)} (limit {tidy(i.criterion)})</span></li>;
            })}{attn.length > 12 && <li><button onClick={() => open("verify")}>All {attn.length} items in Verification ›</button></li>}</ul>}
        </div>
      </div>
      {r && <div className="card" style={{ marginTop: 14 }}><h3>Operating cases</h3>
        <Table rows={ops} rowClass={(o) => (o.feasible ? "" : "fail")} cols={[
          ["Case", (o) => <button className="chip" onClick={() => { c.setCaseIdx(ops.indexOf(o)); open("compressor"); }}>{o.case}</button>],
          ["Speed rpm", (o) => o.speed_rpm, 0], ["Flow Am³/h", (o) => o.q_am3_h, 0], ["Discharge bara", (o) => o.discharge_bara, 2],
          ["Discharge °C", (o) => o.discharge_c, 1], ["Head kJ/kg", (o) => o.head_kj_kg, 1], ["Polytropic efficiency %", (o) => 100 * o.eta_p, 1],
          ["Power kW", (o) => o.power_kw, 0], ["Surge margin %", (o) => 100 * o.surge_margin, 1],
          ["Status", (o) => (o.feasible ? (o.notes?.length ? o.notes.join("; ") : "OK") : "Not reachable")],
        ]} /></div>}
    </div>
  );
}
