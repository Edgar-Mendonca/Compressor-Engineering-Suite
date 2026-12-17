import { useMemo } from "react";
import { fmt, type Json } from "../api";
import { MODULES } from "../modules";
import { checksFor, counts, type Ctx } from "./common";
import { CheckBar, EmptyState, KitPage, KpiStrip, MarkGlyph, markOf, PageHeader, Panel, ResultTable, kfmt, type KItem, type Mark } from "../kit/kit";
import { StageOverview, type StageInfo } from "../workflow";
import { CASING_WORD, MACHINE_WORD } from "./drawings";
import { useRunAllHeld } from "./allcases";
import { applyScope, store } from "../store";
import { OpenInSchema } from "../components/OpenInSchema";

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
  const book = project?.case_book;
  const held = useRunAllHeld(project);
  const bundles: Json[] = held.res?.bundles ?? [];
  const activeB = book?.bundle_analysis ? Math.min(book.active_bundle ?? 0, (book.bundles?.length ?? 1) - 1) : -1;
  const mwOf = (name: string) => (r?.case_gas ?? []).find((q: Json) => q.case === name)?.mw;
  const geo: [string, string, string] | null = r?.geometry ? ((r.geometry.machine_type ?? "between_bearing") === "between_bearing"
    ? ["Casing bore × length, mm", `${fmt(r.geometry.casing?.inner_diameter_mm, 0)} × ${fmt(r.geometry.casing?.length_mm, 0)}`,
      `${CASING_WORD[r.geometry.casing?.type] ?? r.geometry.casing?.type} · total mass ${fmt(r.geometry.masses?.total_kg / 1000, 1)} t`]
    : ["Machine type", MACHINE_WORD[r.geometry.machine_type] ?? String(r.geometry.machine_type),
      `${r.geometry.pinions?.length ? `${r.geometry.pinions.length} pinion${r.geometry.pinions.length > 1 ? "s" : ""} · ` : ""}${String(r.geometry.casing?.type ?? "").replace(/^./, (x) => x.toUpperCase())} · total mass ${fmt(r.geometry.masses?.total_kg / 1000, 1)} t${r.geometry.analysis_note ? " · rotor analysis not valid for this type (see Drawings)" : ""}`]) : null;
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

  const sm0 = sm.length ? Math.min(...sm) : null;
  const tgt = (project?.targets?.surge_margin_target_pct ?? 15) / 100;
  const smLim = project?.criteria?.surge_margin_min ?? 0.1;
  const opMark = (o: Json): Mark => (!o.feasible ? "fail" : o.surge_margin < smLim ? "fail" : o.surge_margin < tgt || o.notes?.length ? "att" : "ok");
  return (
    <KitPage id="dashboard">
      <PageHeader crumb={["Home"]} title="Project dashboard" help="dashboard" runLabel="Run all" tools={<OpenInSchema project={project} />} />
      <CheckBar items={all} onShow={(i) => { const p = pageForCheck(i.module); if (p) { open(p); return true; } }} />
      <div className="kscroll" data-testid="dash">
        <div style={{ flex: "none", display: "flex", flexDirection: "column", gap: 12 }}>
        {c.stages && <div className="content-06 kdash-stages"><StageOverview stages={c.stages} open={open} project={project} /></div>}
        <KpiStrip items={[
          { label: "Inputs filled", value: inputs, unit: "%", nd: 0, sub: `${(project?.cases ?? []).length} operating cases` },
          r ? { label: n.fail ? "Checks failing" : "Checks needing attention", value: String(n.fail || n.attention), state: n.fail ? "fail" : n.attention ? "att" : "ok",
            sub: `${n.fail ? `${n.attention} attention · ` : "0 fail · "}${n.pass} pass of ${n.total}` } : { label: "Checks", value: "not run" },
          ...(r ? [
            { label: "Highest shaft power", value: pw.length ? Math.max(...pw) : null, unit: "kW", nd: 0, sub: s ? `driver rating ${fmt(s.driver_rating_kw, 0)} kW` : undefined },
            { label: "Smallest surge margin", value: sm0 == null ? null : 100 * sm0, unit: "%", nd: 1, state: (sm0 == null ? undefined : sm0 < smLim ? "fail" : sm0 < tgt ? "att" : "ok") as KItem["state"],
              sub: `limit ${fmt(100 * smLim, 0)} % · target ${fmt(100 * tgt, 0)} %` },
            { label: "Speed range", value: sp.length ? `${kfmt(Math.min(...sp), 0)} – ${kfmt(Math.max(...sp), 0)}` : "–", unit: "rpm", sub: s && `rated ${fmt(s.speed_rpm, 0)} rpm` },
            { label: "Configuration", value: String(s?.configuration ?? "–").split(",")[0], sub: String(s?.configuration ?? "").split(",").slice(1).join(",").trim() || undefined },
            ...(geo ? [{ label: geo[0], value: geo[1], sub: geo[2] }] : []),
          ] as KItem[] : []),
        ]} />
        <div className="krow">
          <Panel title="Next steps" sub={`${next.length} item${next.length === 1 ? "" : "s"}`}>
            <ul className="klist">{next.map(([t, p], k) => <li key={t}><span className="kmg rev">{k + 1}</span>{p ? <button className="klnk" onClick={() => open(p)}>{t}</button> : <span>{t}</span>}</li>)}</ul>
          </Panel>
          <Panel title="Needs attention" sub={r ? `${attn.length} item${attn.length === 1 ? "" : "s"}` : undefined}>
            {!r ? <p className="muted" style={{ margin: 0, fontSize: 12 }}>Run the analysis to see the checks.</p> : !attn.length ? <p style={{ margin: 0, color: "var(--ok-fg)" }}>Every check passes.</p> :
              <ul className="klist">{attn.slice(0, 12).map((i, k) => {
                const p = pageForCheck(i.module);
                return <li key={k}><MarkGlyph m={markOf(i.status)} /><span>{p ? <button className="klnk" onClick={() => open(p)}>{tidy(i.check)}</button> : tidy(i.check)}{" "}
                  <small>{tidy(i.value)} (limit {tidy(i.criterion)})</small></span></li>;
              })}{attn.length > 12 && <li><button className="klnk" onClick={() => open("verify")}>All {attn.length} items in Verification ›</button></li>}</ul>}
          </Panel>
        </div>
        {(book?.bundles?.length ?? 0) > 1 && <ResultTable testid="dash-bundles" title="Bundles" rows={bundles.length ? bundles : book.bundles.map((b: Json, i: number) => ({ bundle: b.name, bundle_index: i }))}
          sub={bundles.length ? `from the run of all cases${held.outdated ? " (out of date: run all cases again)" : ""} · click a bundle to analyse it in detail` : "Run all cases (Aero › All cases) for the figures of every bundle · click a bundle to analyse it in detail"}
          sel={(x) => x.bundle_index === activeB} onRow={(x) => { applyScope(x.bundle_index, 0).catch((e) => store.set({ error: `Not applied: ${(e as Error).message}` })); }}
          mark={(x) => (!x.summary ? undefined : x.summary.feasible === x.summary.cases && !x.summary.skipped ? "ok" : "fail")}
          cols={[{ key: "b", label: "Bundle", get: (x) => `${x.bundle}${x.bundle_index === activeB ? " (in the analysis)" : ""}`, text: true },
            { key: "m", label: "Machine", get: (x) => x.machine?.configuration?.replace(`${x.bundle}: `, "") ?? "–", text: true },
            { key: "c", label: "Cases feasible", get: (x) => (x.summary ? `${x.summary.feasible} / ${x.summary.cases}` : "–"), text: true },
            { key: "mw", label: "Molar mass", sym: "M", get: (x) => (x.summary?.mw_min == null ? "–" : `${fmt(x.summary.mw_min, 2)} – ${fmt(x.summary.mw_max, 2)}`), unit: "kg/kmol", text: true },
            { key: "p", label: "Highest total power", sym: "P", get: (x) => x.summary?.max_power_kw ?? null, unit: "kW", nd: 0 },
            { key: "n", label: "Highest speed", sym: "N", get: (x) => x.summary?.max_speed_rpm ?? null, unit: "rpm", nd: 0 },
            { key: "k", label: "Checks", get: (x) => { const k = (held.res?.checks ?? []).filter((q: Json) => q.bundle_index === x.bundle_index && (q.status === "fail" || q.status === "attention"));
              return held.res ? (k.length ? `${k.filter((q: Json) => q.status === "fail").length} fail · ${k.filter((q: Json) => q.status === "attention").length} attention` : "all pass") : "–"; }, text: true }]} />}
        {r ? <ResultTable testid="dash-cases" title="Operating cases" sub="Click a case to open it on the performance map" rows={ops} mark={opMark}
          sel={(_, i) => i === c.caseIdx} onRow={(_, i) => { c.setCaseIdx(i); open("compressor"); }} cols={[
            { key: "c", label: "Case", get: (o) => o.case, text: true },
            { key: "mw", label: "Molar mass", sym: "M", get: (o) => mwOf(o.case) ?? null, unit: "kg/kmol", nd: 2 },
            { key: "n", label: "Speed", sym: "N", get: (o) => o.speed_rpm, unit: "rpm", nd: 0 }, { key: "q", label: "Flow", sym: "Q₁", get: (o) => o.q_am3_h, unit: "m³/h", nd: 0 },
            { key: "p2", label: "Discharge", sym: "p₂", get: (o) => o.discharge_bara, unit: "bar(a)", nd: 2 }, { key: "t2", label: "Discharge", sym: "T₂", get: (o) => o.discharge_c, unit: "°C", nd: 1 },
            { key: "h", label: "Head", sym: "Hp", get: (o) => o.head_kj_kg, unit: "kJ/kg", nd: 1 }, { key: "e", label: "Efficiency", sym: "ηp", get: (o) => (o.eta_p == null ? null : 100 * o.eta_p), unit: "%", nd: 1 },
            { key: "pw", label: "Power", sym: "P", get: (o) => o.power_kw, unit: "kW", nd: 0 },
            { key: "rc", label: "Recycle", get: (o) => (o.recycle_kg_h > 1 ? o.recycle_kg_h : null), unit: "kg/h", nd: 0 },
            { key: "sm", label: "Surge margin", get: (o) => (o.surge_margin == null ? null : 100 * o.surge_margin), unit: "%", nd: 1, cls: (o) => (opMark(o) === "att" ? "x" : opMark(o) === "fail" ? "xf" : "") },
            { key: "st", label: "Status", get: (o) => (o.feasible ? (o.notes?.length ? o.notes.join("; ") : "OK") : "Not reachable"), text: true, cls: () => "mut wrap" },
          ]} /> : <EmptyState text="The dashboard fills once the analysis has run: checks, key numbers and every operating case." />}
        </div>
      </div>
    </KitPage>
  );
}
