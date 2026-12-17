// 0.7.2: Seals & clearances (view Seals, under Mechanical), built like mock-up 03-seals from the real results: the seal module
// (labyrinth, balance piston and dry gas seal leakage, cross-coupling, seal gas conditioning) and the 0.7.1 geometry model's
// clearance table (res.geometry.clearances) and parts (the rotor–stator section).
import { useMemo, useState, type ReactNode } from "react";
import { fmt, type Json } from "../api";
import { Register } from "../components/Calc";
import { cas, checksFor, sub, type Ctx } from "./common";
import { CheckBar, ChartFrame, EmptyState, Field, Fold, foldMeta, InputsPanel, KitPage, KpiStrip, markOf, PageHeader, Panel, ResultTable, Seg, Skeleton,
  SplitLayout, kfmt, usePageTab, useSys, type Col, type Mark } from "../kit/kit";
import { SchemaFields } from "../kit/schema";
import { show } from "../kit/units";
import { TargetFields } from "./kbasis";
import { HowTab, pc, vline } from "./kc2";

export type Seal = {
  id: string; name: string; type: string; part?: string; d?: number; teeth?: number; cDesign?: number; cMin?: number; cCold?: number;
  pUp?: number; pDown?: number; leak?: number; share?: number; goes: string; path: "eye" | "inter" | "sec" | "bp" | "end" | "dgs" | "sep"; status?: string;
  leakText?: string; temp?: number;
};

/** 0.7.10 seal types (SealDesign.balance_piston_seal / interstage_seal / labyrinth_type). */
const STYPE: Record<string, string> = { labyrinth: "Labyrinth", hole_pattern: "Hole-pattern damper seal", honeycomb: "Honeycomb damper seal", pocket_damper: "Pocket damper seal" };
const LABY: Record<string, string> = { teeth_on_stator: "stator teeth", teeth_on_rotor: "rotor teeth", abradable: "abradable stator" };
const ROLE: Record<string, string> = { separate_piston: "separate piston at the rotor end", centre_drum: "centre drum (division wall)" };
const END: Record<string, string> = { dry_gas_tandem: "Tandem dry gas seal", dry_gas_double: "Double dry gas seal", oil_film: "Oil film seal", labyrinth: "Labyrinth" };

/** Every seal of the casing: the seal module's numbers joined with the geometry model's clearance rows (by part name). */
export function sealList(r: Json, k: Json): Seal[] {
  const se = k.seals;
  const m = se.leakage?.mass_flow_kg_s ?? r.sizing?.mass_flow_kg_s ?? 1;
  const rows: Json[] = r.geometry?.clearances ?? [];
  // Integrally geared: every pinion has its own parts (tagged with the pinion) and its own clearance rows under the same names
  // (listed pinion by pinion), so this casing takes its own parts and the n-th row of a repeated name.
  const pin: number | undefined = k.pinion ?? undefined;
  const parts: Json[] = (r.geometry?.parts ?? []).filter((p: Json) => pin == null || p.pinion == null || p.pinion === pin);
  const nth = pin == null ? 0 : Math.max(0, (r.casings ?? []).filter((c: Json) => c.pinion != null).findIndex((c: Json) => c.pinion === pin));
  const row = (loc: string) => { const m = rows.filter((x) => x.location === loc); return m[nth] ?? m[0]; };
  const part = (loc: string) => parts.find((p) => p.name === loc)?.id;
  const out: Seal[] = [];
  const add = (s: Omit<Seal, "id">) => out.push({ ...s, id: `S${out.length + 1}` });
  const geo = (loc: string) => { const g = row(loc); return g ? { cDesign: g.design_mm, cMin: g.minimum_mm, cCold: g.cold_mm, status: g.status, part: part(loc), d: g.diameter_mm } : { part: part(loc) }; };
  const lt = LABY[se.seal_types?.labyrinth ?? "teeth_on_stator"] ?? "stator teeth";
  const typeOf = (t: string | undefined, fallback: string) => (!t || t === "labyrinth" ? fallback : STYPE[t] ?? t);
  se.labyrinths.forEach((l: Json) => {
    const n = l.stage;
    add({ name: `Eye seal ${n}`, type: `Labyrinth, ${lt}`, teeth: l.teeth, d: l.eye_diameter_mm, cDesign: l.eye_clearance_mm, ...geo(`Eye labyrinth ${n}`),
      pUp: l.eye_p_up_bara, pDown: l.eye_p_down_bara, leak: l.eye_leakage_kg_s, share: 100 * l.eye_leakage_kg_s / m,
      goes: l.eye_reversed ? "Eye into the cover cavity (reversed)" : "Recirculates in the stage", path: "eye", temp: l.gas_temperature_c });
  });
  // 0.7.4: an interstage (diaphragm shaft) seal only where one exists — not behind the last impeller of a section, none on
  // overhung or integrally geared wheels. Its gas usually runs from the next eye back into the disc cavity (reversed).
  se.labyrinths.filter((l: Json) => l.interstage_leakage_kg_s != null).forEach((l: Json) => {
    const n = l.stage;
    add({ name: `Interstage ${n}`, type: typeOf(l.interstage_seal_type, `Shaft labyrinth, ${lt}`), teeth: l.teeth, d: l.interstage_diameter_mm, cDesign: l.interstage_clearance_mm, ...geo(`Interstage labyrinth ${n}`),
      pUp: l.interstage_p_up_bara, pDown: l.interstage_p_down_bara, leak: l.interstage_leakage_kg_s, share: 100 * l.interstage_leakage_kg_s / m,
      goes: l.interstage_reversed ? `From eye ${l.next_stage} round diffuser ${n} (reversed)` : `Bypasses the stator of stage ${n}`, path: "inter",
      temp: l.interstage_reversed ? undefined : l.gas_temperature_c });
  });
  (se.section_seals ?? []).forEach((x: Json) => {
    add({ name: x.name, type: typeOf(x.seal_type, "Labyrinth, between sections") + (x.role === "centre_drum" ? (x.balances_thrust ? " · centre drum (balances the thrust, no end piston)" : " · balance piston (centre drum)") : "") + (x.geometry_name ? "" : " (not drawn in the geometry model)"), teeth: x.teeth, d: x.diameter_mm,
      cDesign: x.clearance_mm, ...(x.geometry_name ? geo(x.geometry_name) : {}), pUp: x.p_up_bara, pDown: x.p_down_bara, leak: x.leakage_kg_s, share: x.leakage_pct,
      goes: x.goes, path: "sec", temp: x.gas_temperature_c });
  });
  const bp = se.balance_piston;
  if (bp.present !== false)
    add({ name: "Balance piston", type: typeOf(bp.seal_type, `Labyrinth, ${bp.teeth ?? ""} teeth`.replace(", teeth", "")), teeth: bp.teeth, d: bp.diameter_mm, cDesign: bp.clearance_mm, ...geo("Balance piston labyrinth"),
      pUp: bp.p_up_bara, pDown: bp.p_down_bara, leak: bp.mass_flow_kg_s, share: bp.leakage_pct, goes: "Back to suction", path: "bp", temp: bp.gas_temperature_c });
  const e = se.end_seals ?? {};
  // End seals as the geometry model has them: DE and NDE between bearings, DE only overhung, left / right on a pinion.
  const sideOf = (n: string) => /^(?:Process-side labyrinth|Shaft end labyrinth|Dry gas seal|Separation seal) (\S+)/.exec(n)?.[1];
  const sides = [...new Set(parts.map((p) => sideOf(p.name)).filter((x): x is string => !!x))];
  for (const side of sides.length ? sides : ["DE", "NDE"]) {
    if (e.type?.startsWith("dry_gas")) {
      add({ name: `Process-side labyrinth ${side}`, type: "Labyrinth, seal gas inward", ...geo(`Process-side labyrinth ${side}`), pUp: undefined, pDown: e.seal_pressure_bara,
        leak: e.process_labyrinth_flow_kg_s_per_seal, share: 100 * (e.process_labyrinth_flow_kg_s_per_seal ?? 0) / m, goes: "Seal gas into the process", path: "end" });
      add({ name: `Dry gas seal ${side}`, type: `${END[e.type] ?? e.type}, primary`, part: parts.find((p) => p.name.startsWith(`Dry gas seal ${side} (`))?.id ?? parts.find((p) => p.id === `dgs-${side}`)?.id,
        pUp: e.seal_pressure_bara, pDown: undefined, leak: undefined, leakText: `${fmt(e.primary_leakage_nm3_h_per_seal, 2)} Nm³/h`, goes: "Primary vent to flare", path: "dgs" });
      add({ name: `Separation seal ${side}`, type: "Seal ring (barrier gas)", ...geo(`Separation seal ${side}`), goes: "Separation gas to vent", path: "sep" });
    } else add({ name: `Shaft-end seal ${side}`, type: END[e.type] ?? String(e.type ?? "–"), ...geo(`Shaft end labyrinth ${side}`), goes: "–", path: "end" });
  }
  return out;
}
/** Keeps a block at its content height inside a flex column (.kscroll shrinks its children, which clipped the tables to one row). */
const Keep = ({ children }: { children: ReactNode }) => <div style={{ flex: "none", minWidth: 0 }}>{children}</div>;
const sealMark = (s: Seal): Mark => (s.status === "fail" ? "fail" : s.cDesign != null && s.cMin != null && s.cDesign < s.cMin ? "fail" : s.status ? "ok" : undefined);

/** The upper half of the meridional section from the geometry model's parts, to scale; seals clickable. */
function Section({ r, seals, sel, onSel }: { r: Json; seals: Seal[]; sel: string; onSel: (id: string) => void }) {
  const parts: Json[] = r.geometry?.parts ?? [];
  const shown = parts.filter((p) => !p.features?.nozzle && p.kind !== "fastener");
  const all = shown.flatMap((p) => p.profile.flat(2) as number[][]);
  if (!all.length) return <p className="muted" style={{ fontSize: 12 }}>No geometry model in these results.</p>;
  const z0 = Math.min(...all.map((q) => q[0])), z1 = Math.max(...all.map((q) => q[0]));
  const rotR = Math.max(...shown.filter((p) => p.kind === "rotating").flatMap((p) => (p.profile.flat(2) as number[][]).map((q) => q[1])), 100);
  const rMax = Math.min(Math.max(...all.map((q) => q[1])), 1.6 * rotR); // the casing above is cut off
  const W = z1 - z0, pad = W * 0.02, H = rMax + W * 0.07;
  const fs = W / 85;
  const y = (rr: number) => H - rr;
  const path = (p: Json) => p.profile.map((poly: number[][][]) => poly.map((ring) => `M${ring.map((q) => `${(q[0] - z0 + pad).toFixed(1)},${y(Math.min(q[1], rMax + 6)).toFixed(1)}`).join("L")}Z`).join("")).join("");
  const cls = (p: Json) => (p.kind === "rotating" ? "rot" : p.kind === "stationary" ? "sta" : p.kind === "bearing" ? "brg" : p.kind === "seal" ? "sl" : "cas");
  const byPart = new Map(seals.filter((s) => s.part).map((s) => [s.part!, s]));
  const box = (p: Json) => { const q = p.profile.flat(2) as number[][]; return [Math.min(...q.map((x) => x[0])), Math.max(...q.map((x) => x[0])), Math.min(...q.map((x) => x[1])), Math.max(...q.map((x) => x[1]))]; };
  const selS = seals.find((s) => s.id === sel);
  const selP = selS?.part ? parts.find((p) => p.id === selS.part) : undefined;
  const sb = selP ? box(selP) : null;
  return (
    <svg viewBox={`0 0 ${W + 2 * pad} ${H + fs * 2.2}`} role="img" aria-label="Rotor–stator section, upper half">
      <line className="ax" x1={0} x2={W + 2 * pad} y1={y(0)} y2={y(0)} />
      {shown.filter((p) => p.kind !== "seal").map((p) => <path key={p.id} d={path(p)} className={cls(p)} fillRule="evenodd" />)}
      {shown.filter((p) => p.kind === "seal").map((p) => { const s = byPart.get(p.id); const m = s ? sealMark(s) : undefined; return (
        <path key={p.id} d={path(p)} fillRule="evenodd" className={`sl ${m === "fail" ? "fail" : m === "att" ? "att" : ""} ${s && s.id === sel ? "on" : ""}`}
          onClick={() => s && onSel(s.id)}><title>{s ? `${s.id} · ${s.name}` : p.name}</title></path>); })}
      {seals.filter((s) => s.part).map((s) => { const p = parts.find((q) => q.id === s.part); if (!p) return null; const [a, b, , r1] = box(p);
        const cx = (a + b) / 2 - z0 + pad, cy = y(Math.min(r1, rMax)) - fs * 1.6;
        return <g key={s.id} className={`tag ${s.id === sel ? "on" : ""}`} onClick={() => onSel(s.id)} style={{ cursor: "pointer" }}>
          <circle cx={cx} cy={cy} r={fs * 0.95} /><text x={cx} y={cy + fs * 0.33} textAnchor="middle" fontSize={fs * 0.8}>{s.id}</text></g>; })}
      {selS && sb && (() => {
        const cx = (sb[0] + sb[1]) / 2 - z0 + pad, top = y(Math.min(sb[3], rMax));
        const bw = fs * 15, bh = fs * 3.4, bx = Math.min(Math.max(cx + fs * 3, pad), W + pad - bw), by = Math.max(fs * 0.5, top - fs * 9);
        return <g className="call"><path className="lead" d={`M${cx},${top - fs * 2.6} L${bx},${by + bh / 2}`} />
          <rect x={bx} y={by} width={bw} height={bh} /><text className="b" x={bx + fs * 0.6} y={by + fs * 1.3} fontSize={fs * 1.0}>{selS.id} · {selS.name}</text>
          <text x={bx + fs * 0.6} y={by + fs * 2.7} fontSize={fs * 0.85}>{selS.cDesign != null ? `c = ${fmt(selS.cDesign, 3)} mm` : "no radial clearance"}{selS.teeth ? ` · ${selS.teeth} teeth` : ""}</text></g>;
      })()}
      <text x={W + pad} y={H + fs * 1.6} textAnchor="end" fontSize={fs * 0.85}>Upper half, meridional section · to scale · cut at r = {fmt(rMax, 0)} mm · from the geometry model</text>
    </svg>
  );
}

export function SealsPage(c: Ctx) {
  const r = c.results;
  const k = cas(c);
  const sys = useSys();
  const tabs = [{ id: "clr", label: "Clearances" }, { id: "leak", label: "Leakage" }, { id: "rd", label: "Rotordynamic coefficients" }, { id: "dgs", label: "Dry gas seals" },
    { id: "how", label: "How it is calculated" }];
  const [tab, setTab] = usePageTab("seals", tabs);
  const seals = useMemo(() => (r && k?.seals ? sealList(r, k) : []), [r, k]);
  const [sel, setSel] = useState("S1");
  const [coefSeal, setCoefSeal] = useState(0);
  const s = seals.find((x) => x.id === sel) ?? seals[0];
  const geoChecks: Json[] = seals.filter((x) => x.status).map((x) => ({ category: "Seals", check: `Clearance ${x.id} ${x.name}`, module: "geometry.fit",
    criterion: `design ${fmt(x.cDesign, 3)} mm, ≥ ${fmt(x.cMin, 3)} mm`, value: `${fmt(x.cCold, 3)} mm`, status: x.status, reference: "Geometry model, rotor–stator fit (0.7.1)", sealId: x.id }));
  const checks = [...checksFor(r, ["seals"]), ...geoChecks];
  const casings: Json[] = r?.casings ?? [];
  const header = <PageHeader crumb={["Mechanical", "Rotor"]} title="Seals & clearances" help="seals" tabs={tabs} tab={tab} onTab={setTab}
    tools={casings.length > 1 ? <Seg value={String(c.casing)} items={casings.map((x, i) => [String(i), x.label ?? `Casing ${i + 1}`] as [string, string])} onChange={(v) => c.setCasing(Number(v))} label="Casing" /> : undefined} />;
  if (!r || !k?.seals) return <KitPage id="seals">{header}<CheckBar items={[]} /><div className="kscroll">
    {c.running ? <Skeleton caption="Running the analysis · seals and the geometry model" /> : <EmptyState text="This page shows every seal with its clearance, leakage and the rotor–stator section once the analysis has run." />}</div></KitPage>;
  const se = k.seals, lk = se.leakage, end = se.end_seals ?? {}, cond = end.conditioning;
  const m = lk?.mass_flow_kg_s ?? r.sizing.mass_flow_kg_s;
  const sd = c.project.seals;
  const setSd = (v: Json) => sub(c, "seals", v);
  const limit = lk?.limit_pct ?? c.project.targets?.leakage_limit_pct ?? 2;
  const leakMark: Mark = markOf(lk?.status);

  const cols: Col[] = [
    { key: "id", label: "Id", get: (x) => x.id, text: true, cls: () => "id" }, { key: "n", label: "Seal", get: (x) => x.name, text: true }, { key: "t", label: "Type", get: (x) => x.type, text: true },
    { key: "d", label: "D", get: (x) => x.d ?? "–", unit: "mm", nd: 0 }, { key: "z", label: "z teeth", get: (x) => (x.teeth ? String(x.teeth) : "–"), text: false },
    { key: "cd", label: "c", sym: "design", get: (x) => x.cDesign ?? "–", unit: "mm", nd: 3 }, { key: "cm", label: "c", sym: "min", get: (x) => x.cMin ?? "–", unit: "mm", nd: 3 },
    { key: "cc", label: "c", sym: "measured", get: (x) => x.cCold ?? "–", unit: "mm", nd: 3, cls: (x) => (x.status === "fail" ? "xf" : "") },
    { key: "cr", label: "c/D", get: (x) => (x.cDesign != null && x.d ? 1000 * x.cDesign / x.d : "–"), unit: "‰", nd: 2 },
    { key: "pu", label: "p", sym: "up", get: (x) => x.pUp ?? "–", unit: "bar(a)", nd: 1 }, { key: "pd", label: "p", sym: "down", get: (x) => x.pDown ?? "–", unit: "bar(a)", nd: 1 },
    { key: "ml", label: "ṁ", sym: "L", get: (x) => (x.leak != null ? x.leak * 1e3 : x.leakText ?? "–"), unit: "g/s", nd: 1 },
    { key: "sh", label: "Share", get: (x) => x.share ?? "–", unit: "%", nd: 2 },
  ];
  const clrTable = <ResultTable testid="seal-clearances" title="Clearances" sub={`${casings[c.casing]?.label ?? "Casing 1"} · eye, interstage, balance piston, shaft ends · cold, assembled`}
    rows={seals} cols={cols} mark={sealMark} sel={(x) => x.id === s?.id} onRow={(x) => setSel(x.id)} csvName="seal_clearances"
    foot={<><span>c measured on the geometry model (distance stator – rotor land); c min = half the design rule (labyrinths) or half the design value.</span>
      <span>Labyrinth leakage tooth by tooth (Neumann carry-over, Chaplygin contraction, last tooth may choke); damper seals by an isothermal bulk-flow model; cavity pressures with through-flow core rotation; ṁ = {show(m, "kg/s", sys, 2).join(" ")}.</span></>} />;

  const paths = [
    { n: "Eye seals", ids: seals.filter((x) => x.path === "eye"), goes: "Recirculates in the stage" },
    { n: "Interstage seals", ids: seals.filter((x) => x.path === "inter"), goes: lk?.reversed?.some((q: string) => q.startsWith("Interstage")) ? "Next eye → disc cavity → diffuser (reversed)" : "Bypasses a stator" },
    ...seals.filter((x) => x.path === "sec").map((x) => ({ n: x.name, ids: [x], goes: x.goes })),
    { n: "Balance piston", ids: seals.filter((x) => x.path === "bp"), goes: "Back to suction" },
  ].filter((p) => p.ids.length).map((p) => ({ ...p, leak: p.ids.reduce((a, x) => a + (x.leak ?? 0), 0) })).map((p) => ({ ...p, share: 100 * p.leak / m, range: p.ids.length > 1 ? `${p.ids[0].id}–${p.ids[p.ids.length - 1].id}` : p.ids[0]?.id ?? "" }));
  const maxShare = Math.max(...paths.map((p) => p.share), 0.001);
  const leakPanel = (
    <ResultTable testid="seal-leakage" title={`Leakage at ${c.project.cases?.find((x: Json) => x.is_design)?.name ?? "the design case"}`} sub={`ṁ = ${show(m, "kg/s", sys, 2).join(" ")}`}
      rows={[...paths, ...(end.type?.startsWith("dry_gas") ? [{ n: "Dry gas seals", range: "DE + NDE", leakText: `${fmt(end.primary_vent_total_nm3_h, 1)} Nm³/h`, goes: "Primary vent to flare" }] : [])]}
      mark={(p) => (p.n === "Eye seals" || p.n === "Interstage seals" ? leakMark : p.n === "Balance piston" || p.n === "Division wall" ? markOf(checksFor(r, ["seals"]).find((i) => i.check.startsWith(p.n))?.status) : "ok")}
      cols={[{ key: "n", label: "Path", get: (p) => `${p.n}${p.range ? ` ${p.range}` : ""}`, text: true },
        { key: "m", label: "ṁ", sym: "L", get: (p) => (p.leak != null ? p.leak * 1e3 : p.leakText), unit: "g/s", nd: 0 },
        { key: "s", label: "Share", get: (p) => (p.share != null ? p.share : "–"), unit: "%", nd: 2 },
        { key: "b", label: "", get: (p) => (p.share != null ? <i className="bar" style={{ width: `${Math.max(2, 90 * p.share / maxShare)}px` }} /> : ""), text: true },
        { key: "g", label: "Goes to", get: (p) => p.goes, text: true }]}
      foot={<span>Limit: eye + interstage per stage ≤ {fmt(limit, 1)} % of ṁ, worst stage {lk?.worst_stage} (project target, attention from {fmt((lk?.attention_fraction ?? 0.9) * 100, 0)} %) · now {fmt(lk?.eye_interstage_pct, 2)} % (all stages together {fmt(lk?.total_pct, 2)} %).</span>} />
  );

  const inputs = (
    <InputsPanel page="seals">
      {s && <Fold id="sel" title={`Selected seal · ${s.id} ${s.name}`} help="k-seal" meta={foldMeta(sealMark(s) === "ok" ? 1 : 0, sealMark(s) === "att" ? 1 : 0, sealMark(s) === "fail" ? 1 : 0)}>
        <Field label="Seal" value={s.id} options={seals.map((x) => [x.id, `${x.id} · ${x.name}`])} onChange={(v) => setSel(String(v))} />
        <Field label="Type" value={s.type} kind="text" calc wide />
        <Field label="Seal diameter" sym="D" value={s.d ?? null} unit="mm" nd={1} calc hint={s.path === "eye" ? "1.05 × impeller eye" : s.path === "inter" ? "Impeller hub land" : s.path === "sec" ? (s.type.includes("balances the thrust") ? "Centre drum, as the rotor's thrust balance has it" : "Sleeve / hub land, as drawn") : "Geometry model"} />
        {s.teeth != null && <Field label="Teeth" sym="z" value={s.teeth} unit="-" nd={0} calc hint="Seals group below" />}
        <Field label="Radial clearance" sym="c" value={s.cDesign ?? null} unit="mm" nd={3} calc hint={sd.labyrinth_clearance_mm ? "Set in the Seals group" : "Design rule (0.0025 D + 0.1 mm) / 2"}
          state={sealMark(s) === "fail" ? "error" : undefined} msg={sealMark(s) === "fail" ? "Measured clearance differs from the design value or is below the minimum." : undefined} />
        <Field label="Radial clearance, min." value={s.cMin ?? null} unit="mm" nd={3} calc hint="Half the design rule" />
        <Field label="Measured on the model" value={s.cCold ?? null} unit="mm" nd={3} calc hint="Cold, assembled" />
        <div className="kfsub">Pressures at the design case</div>
        <Field label="Upstream" sym="p_up" value={s.pUp ?? null} unit="bar(a)" nd={2} calc />
        <Field label="Downstream" sym="p_down" value={s.pDown ?? null} unit="bar(a)" nd={2} calc />
        {s.temp != null && <Field label="Gas temperature" value={s.temp} unit="°C" nd={1} calc />}
        <Field label="Leakage" sym="ṁ_L" value={s.leak != null ? s.leak * 1e3 : s.leakText ?? null} unit={s.leak != null ? "g/s" : ""} nd={1} calc
          hint={s.share != null ? `${kfmt(s.share, 2)} % of ṁ` : undefined} />
      </Fold>}
      <Fold id="laby" title="Labyrinths" help="k-seal" meta={<span>all labyrinths</span>}>
        <SchemaFields schema={c.schema} def="SealDesign" value={sd} onChange={setSd}
          only={["labyrinth_teeth", "labyrinth_clearance_mm", "labyrinth_pitch_mm", "labyrinth_tooth_height_mm", "labyrinth_clearance_tolerance_mm", "balance_piston_teeth",
            "pre_swirl_ratio", "swirl_brakes", "balance_piston_swirl_brake"]} />
      </Fold>
      <Fold id="stype" title="Seal types and damper seals" help="k-seal" meta={<span>{STYPE[sd.balance_piston_seal ?? "labyrinth"]} piston</span>}>
        <SchemaFields schema={c.schema} def="SealDesign" value={sd} onChange={setSd}
          only={["labyrinth_type", "balance_piston_seal", "interstage_seal", "balance_piston_role"]} />
        {(sd.balance_piston_seal && sd.balance_piston_seal !== "labyrinth") || (sd.interstage_seal && sd.interstage_seal !== "labyrinth") ? <>
          <div className="kfsub">Damper seal geometry</div>
          <SchemaFields schema={c.schema} def="SealDesign" value={sd} onChange={setSd}
            only={sd.balance_piston_seal === "pocket_damper" ? ["damper_clearance_mm", "damper_length_mm", "pocket_count", "pocket_clearance_ratio", "pocket_depth_mm",
              ...(sd.interstage_seal !== "labyrinth" ? ["damper_cell_depth_mm", "damper_hole_area_ratio", "damper_taper_ratio"] : [])]
              : ["damper_clearance_mm", "damper_length_mm", "damper_cell_depth_mm", "damper_hole_area_ratio", "damper_taper_ratio"]} /></> : null}
        <Field label="Vendor's balance piston is" value={ROLE[se.piston_role] ?? se.piston_role ?? "–"} kind="text" calc wide
          hint={sd.balance_piston_role === "auto" || !sd.balance_piston_role ? "auto: back-to-back → centre drum, in-line → separate piston" : "set in the construction"} />
      </Fold>
      <Fold id="dgs" title="Dry gas seals" open={false} meta={<span>{END[sd.shaft_end_seal] ?? sd.shaft_end_seal}</span>}>
        <SchemaFields schema={c.schema} def="SealDesign" value={sd} onChange={setSd}
          only={["shaft_end_seal", "seal_vent_pressure_bara", "dgs_reference_leakage_nm3_h", "dgs_reference_pressure_bara", "seal_gas_superheat_margin_c"]} />
      </Fold>
      <Fold id="other" title="Gas and cross-coupling" open={false}>
        <SchemaFields schema={c.schema} def="SealDesign" value={sd} onChange={setSd} only={["gas_viscosity_pa_s", "seal_cross_coupling_n_m"]} />
      </Fold>
      <Fold id="targets" title="Project targets" help="k-targets" meta={foldMeta(leakMark === "ok" ? 1 : 0, leakMark === "att" ? 1 : 0, leakMark === "fail" ? 1 : 0)}>
        <TargetFields c={c} />
      </Fold>
    </InputsPanel>
  );

  const kpis = <KpiStrip items={[
    { label: "Eye + interstage leakage", value: lk?.eye_interstage_kg_s, unit: "kg/s", nd: 2, state: leakMark === "ok" ? undefined : leakMark === "att" ? "att" : "fail" },
    { label: "Worst stage, share of flow", value: lk?.eye_interstage_pct, unit: "%", nd: 2, state: leakMark === "ok" ? "ok" : leakMark === "att" ? "att" : "fail", sub: `limit ${fmt(limit, 1)} %` },
    ...(se.balance_piston.present !== false ? [{ label: "Balance piston", value: se.balance_piston.leakage_pct, unit: "%", nd: 2, sub: `limit ${fmt(c.project.criteria?.seal_balance_piston_leakage_max_pct ?? 3, 1)} % of ṁ` }] : []),
    // 0.7.11: the centre drum (division wall) has its own limit, a share of the flow of the section it passes again
    ...(se.section_seals ?? []).filter((x: Json) => x.kind === "division_wall").map((x: Json) => ({ label: x.balances_thrust ? "Centre drum" : "Division wall", value: x.leakage_pct, unit: "%", nd: 2,
      state: x.limit_pct != null && x.leakage_pct > x.limit_pct ? "fail" as const : undefined,
      sub: `limit ${fmt(x.limit_pct ?? c.project.criteria?.seal_centre_drum_leakage_max_pct ?? 5, 1)} % of section ${x.basis_section ?? ""} flow` })),
    { label: "Internal recirculation", value: se.internal_recirculation_kg_s, unit: "kg/s", nd: 2 },
    { label: "Cross-coupling Qa", value: se.total_wachel_q_n_m / 1e6, unit: "MN/m", nd: 2, calc: "Total Qa" }]} />;

  const body = () => {
    if (tab === "clr") return <SplitLayout page="seals" left={inputs} right={<>
      <Keep>{clrTable}</Keep>
      <Keep><Panel title="Rotor–stator section" sub={`${s?.id ?? ""} selected · click a seal to select it`}
        tools={<span className="klgd" style={{ marginLeft: 0 }}><span className="li" style={{ ["--c" as string]: "var(--c1)" }}><i className="sw bd" />Rotor</span>
          <span className="li" style={{ ["--c" as string]: "var(--line3)" }}><i className="sw bd" />Stator</span><span className="li" style={{ ["--c" as string]: "var(--c4)" }}><i className="sw bd" />Seals</span></span>}>
        <div className="ksec" data-testid="seal-section"><Section r={r} seals={seals} sel={s?.id ?? ""} onSel={setSel} /></div></Panel></Keep>
      <div className="krow" style={{ flex: "none" }}><div style={{ display: "flex", flexDirection: "column", gap: 12, flex: "0 1 46%" }}>{kpis}</div>{leakPanel}</div>
    </>} />;
    const vp = se.vendor_piston;
    const vendorPanel = vp ? <Keep><ResultTable testid="seal-vendor-piston" title="Balance piston as the datasheet states it" sub={`seals.balance_piston_role = ${sd.balance_piston_role ?? "auto"} → ${ROLE[vp.role] ?? vp.role}`}
      rows={[vp]} cols={[{ key: "s", label: "Seal compared", get: (x) => x.seal, text: true }, { key: "m", label: "ṁ", sym: "normal", get: (x) => x.kg_s * 3600, unit: "kg/h", nd: 0 },
        { key: "m2", label: "ṁ", sym: "2× clearance", get: (x) => (x.kg_s_2x != null ? x.kg_s_2x * 3600 : "–"), unit: "kg/h", nd: 0 }]}
      foot={<span>A back-to-back rotor's "balance piston" is read by default as the centre drum (division wall): the rotor then has no separate piston at its end, the drum balances the thrust, the stated piston diameter / area and clearance are the drum's, and its flow is compared with the stated leakage (held to the centre drum limit, a share of the section it passes again). Set the role to "separate piston" to keep a piston at the rotor end.</span>} /></Keep> : null;
    if (tab === "leak") return <div className="kscroll"><Keep>{kpis}</Keep><Keep>{leakPanel}</Keep>{vendorPanel}
      <Keep><ResultTable title="Leakage per stage" sub="Eye and interstage labyrinths" rows={se.labyrinths} cols={[
        { key: "s", label: "Stage", get: (l) => String(l.stage), text: true }, { key: "ed", label: "Eye seal", sym: "D", get: (l) => l.eye_diameter_mm, unit: "mm", nd: 1 },
        { key: "ec", label: "Eye", sym: "c", get: (l) => l.eye_clearance_mm, unit: "mm", nd: 3, calc: "Clearance mm" }, { key: "el", label: "Eye leakage", get: (l) => l.eye_leakage_kg_s, unit: "kg/s", nd: 3 },
        { key: "ep", label: "Eye", get: (l) => l.eye_leakage_pct, unit: "%", nd: 2, calc: "Eye leak %" }, { key: "id", label: "Interstage", sym: "D", get: (l) => l.interstage_diameter_mm, unit: "mm", nd: 1 },
        { key: "ic", label: "Interstage", sym: "c", get: (l) => l.interstage_clearance_mm, unit: "mm", nd: 3 }, { key: "il", label: "Interstage leakage", get: (l) => l.interstage_leakage_kg_s, unit: "kg/s", nd: 3, calc: "Interstage kg/s" },
        { key: "ip", label: "Interstage", get: (l) => l.interstage_leakage_pct, unit: "%", nd: 2 },
        { key: "ke", label: "Core", sym: "K eye", get: (l) => l.core_rotation_eye ?? "–", unit: "-", nd: 3 }, { key: "kb", label: "Core", sym: "K back", get: (l) => l.core_rotation_back ?? "–", unit: "-", nd: 3 }]}
        foot={<span>Side cavities turn at K ω, K from the through-flow ({lk?.core_rotation_basis ?? "fixed"}; K = {fmt(lk?.core_rotation ?? 0.5, 3)} without flow, more with inward leakage): pressure falls inward from the impeller-exit static pressure. Eye seal: cover cavity at the seal radius to the eye static pressure.
          Interstage: disc cavity at the hub land to the next eye{lk?.reversed?.length ? ` — reversed (next eye higher) at ${lk.reversed.join(", ")}` : ""}. The last impeller of a section has no interstage seal.</span>} /></Keep>
      <Keep><ChartFrame title="Leakage by stage" sub="Share of the compressor mass flow" height={260}
        legend={[{ label: "Eye seal", color: "#0072B2", kind: "point" }, { label: "Interstage", color: "#D55E00", kind: "point" }]}
        data={[{ x: se.labyrinths.map((l: Json) => l.stage), y: se.labyrinths.map((l: Json) => l.eye_leakage_pct), name: "Eye seal", mode: "lines+markers", line: { color: "#0072B2" } },
          { x: se.labyrinths.map((l: Json) => l.stage), y: se.labyrinths.map((l: Json) => l.interstage_leakage_pct), name: "Interstage", mode: "lines+markers", line: { color: "#D55E00" } }]}
        layout={{ xaxis: { title: "Stage [–]" }, yaxis: { title: "Leakage share [% of ṁ]" } }} /></Keep></div>;
    const coefs: Json[] = se.coefficients ?? [];
    const cs = coefs[Math.min(coefSeal, Math.max(0, coefs.length - 1))];
    const crows: Json[] = cs?.rows ?? [];
    const negK = crows.filter((q) => q.K < 0);
    const coefPanel = cs ? <>
      <Keep><ChartFrame testid="seal-coef-chart" title={`Stiffness and damping against whirl frequency · ${cs.label}`}
        sub={`${STYPE[cs.seal_type] ?? cs.seal_type} · rated speed ${fmt(cs.running_hz, 1)} Hz · nominal clearance${negK.length ? ` · NEGATIVE direct stiffness below ${fmt(Math.max(...negK.map((q) => q.f_hz)), 0)} Hz` : ""}`}
        height={300} tools={coefs.length > 1 ? <Seg value={String(coefs.indexOf(cs))} items={coefs.map((q, i) => [String(i), q.label] as [string, string])} onChange={(v) => setCoefSeal(Number(v))} label="Seal" /> : undefined}
        legend={[{ label: "K direct stiffness", color: pc(0) }, { label: "k cross-coupled", color: pc(1), kind: "dash" }, { label: "C direct damping (right)", color: pc(2) },
          { label: "C_eff = C − k/Ω (right)", color: pc(3), kind: "dash" }]}
        data={[{ x: crows.map((q) => q.f_hz), y: crows.map((q) => q.K / 1e6), name: "K", mode: "lines+markers", line: { color: pc(0) } },
          { x: crows.map((q) => q.f_hz), y: crows.map((q) => q.k / 1e6), name: "k", mode: "lines", line: { color: pc(1), dash: "dash" } },
          { x: crows.map((q) => q.f_hz), y: crows.map((q) => q.C / 1e3), name: "C (right axis)", mode: "lines+markers", yaxis: "y2", line: { color: pc(2) } },
          { x: crows.map((q) => q.f_hz), y: crows.map((q) => q.C_eff / 1e3), name: "C_eff (right axis)", mode: "lines", yaxis: "y2", line: { color: pc(3), dash: "dash" } }]}
        layout={{ xaxis: { title: "Whirl frequency f [Hz]" }, yaxis: { title: "Stiffness K, k [MN/m]", zeroline: true }, yaxis2: { overlaying: "y", side: "right", title: "Damping C, C_eff [kN·s/m]" },
          shapes: [vline(cs.running_hz)] }} /></Keep>
      <Keep><ResultTable testid="seal-coef-table" title={`Coefficients · ${cs.label}`} sub="Forward whirl Ω = ratio × running speed" rows={crows} csvName="seal_coefficients"
        mark={(q) => (q.K < 0 ? "att" : undefined)} cols={[
          { key: "r", label: "Ω/ω", get: (q) => q.ratio, unit: "-", nd: 2 }, { key: "f", label: "f", get: (q) => q.f_hz, unit: "Hz", nd: 1 },
          { key: "K", label: "K", get: (q) => q.K / 1e6, unit: "MN/m", nd: 3 }, { key: "k", label: "k", get: (q) => q.k / 1e6, unit: "MN/m", nd: 3 },
          { key: "C", label: "C", get: (q) => q.C / 1e3, unit: "kN·s/m", nd: 3 }, { key: "c", label: "c", get: (q) => q.c / 1e3, unit: "kN·s/m", nd: 3 },
          { key: "ce", label: "C", sym: "eff", get: (q) => q.C_eff / 1e3, unit: "kN·s/m", nd: 3 }]}
        foot={<span>{cs.seal_type === "labyrinth" ? "Labyrinth: one-control-volume bulk flow per cavity (Childs & Scharrer), frequency-independent K, k, C."
          : cs.seal_type === "pocket_damper" ? "Pocket damper seal: partitioned pockets, gas stored isothermally in each pocket; damping from the diverging blade clearances, cross-coupling neglected."
            : "Hole-pattern / honeycomb: isothermal bulk flow with the cell volume added to the continuity equation (Kleynhans & Childs; Ha & Childs), Hirs friction; K and C depend on the whirl frequency, and K can be negative at low frequency."}
          {" "}The Level II stability on Lateral evaluates these at the first forward mode's frequency.</span>} /></Keep></> : null;
    if (tab === "rd") return <div className="kscroll">
      {coefPanel}
      <Keep><ResultTable title="Aerodynamic cross-coupling per stage" sub="Modified Wachel, Bc = 3 (API 617 Level I)" rows={se.labyrinths} cols={[
        { key: "s", label: "Stage", get: (l) => String(l.stage), text: true }, { key: "q", label: "Cross-coupled stiffness", sym: "q", get: (l) => l.wachel_q_n_m / 1e6, unit: "MN/m", nd: 3, calc: "Wachel q MN/m" }]}
        foot={<span>Total Qa = Σq + user seal cross-coupling ({fmt(sd.seal_cross_coupling_n_m / 1e6, 2)} MN/m) = {fmt(se.total_wachel_q_n_m / 1e6, 2)} MN/m; it feeds the Level I stability on Lateral.</span>} /></Keep>
      <ResultTable title="Swirl and seal settings" rows={[sd]} cols={[{ key: "p", label: "Pre-swirl ratio", get: (x) => x.pre_swirl_ratio, nd: 2 },
        { key: "b", label: "Swirl brakes, eye seals", get: (x) => (x.swirl_brakes ? "yes" : "no"), text: true }, { key: "bp", label: "Swirl brake, balance piston", get: (x) => (x.balance_piston_swirl_brake ? "yes" : "no"), text: true }]} /></div>;
    if (tab === "dgs") return <div className="kscroll">
      {end.type?.startsWith("dry_gas") ? <>
        <KpiStrip items={[{ label: "Seal pressure", value: end.seal_pressure_bara, unit: "bar(a)", nd: 1 }, { label: "Primary leakage per seal", value: end.primary_leakage_nm3_h_per_seal, unit: "Nm³/h", nd: 2 },
          { label: "Seal gas supply", value: end.seal_gas_supply_nm3_h_total, unit: "Nm³/h", nd: 1 },
          ...(cond ? [{ label: "Superheat margin", value: cond.superheat_margin_c, unit: "Δ°C", nd: 1, state: (cond.heater_required ? "fail" : "ok") as "fail" | "ok", sub: `required ${fmt(sd.seal_gas_superheat_margin_c, 0)} K` },
            { label: "After expansion", value: cond.temperature_after_expansion_c, unit: "°C", nd: 1 }] : [])]} />
        {cond && <ChartFrame title="Seal gas expansion across the faces" sub={`Supply ${show(cond.supply_pressure_bara, "bar(a)", sys, 1).join(" ")}, ${show(cond.supply_temperature_c, "°C", sys, 1).join(" ")} · isenthalpic to vent`} height={280}
          legend={[{ label: "Gas temperature", color: "#0072B2" }, { label: "Dew temperature", color: "#D55E00", kind: "dash" }]}
          data={[{ x: cond.expansion_path.map((q: Json) => q.P_bara), y: cond.expansion_path.map((q: Json) => q.T_c), name: "Gas temperature", mode: "lines+markers", line: { color: "#0072B2" } },
            { x: cond.expansion_path.map((q: Json) => q.P_bara), y: cond.expansion_path.map((q: Json) => q.dew_c), name: "Dew temperature", mode: "lines", line: { color: "#D55E00", dash: "dash" } }]}
          layout={{ xaxis: { title: "Pressure p [bar(a)]" }, yaxis: { title: "Temperature T [°C]" } }} />}
        {cond && <ResultTable title="Expansion path" rows={cond.expansion_path} cols={[{ key: "p", label: "Pressure", sym: "p", get: (q) => q.P_bara, unit: "bar(a)", nd: 2 },
          { key: "t", label: "Gas", sym: "T", get: (q) => q.T_c, unit: "°C", nd: 1 }, { key: "d", label: "Dew", sym: "T", get: (q) => q.dew_c ?? "none", unit: "°C", nd: 1 },
          { key: "m", label: "Margin", get: (q) => q.margin_c ?? "–", unit: "Δ°C", nd: 1 }]}
          foot={<span>{cond.heater_required ? "Seal gas heater required." : "No seal gas heater needed."} Hydrocarbon dew point {cond.hydrocarbon_dew_point_c == null ? "none found" : `${fmt(cond.hydrocarbon_dew_point_c, 1)} °C`}; water dew point {cond.water_dew_point_c == null ? "none" : `${fmt(cond.water_dew_point_c, 1)} °C`}.</span>} />}
      </> : <EmptyState title="No dry gas seals" text={`The shaft-end seals are ${END[end.type] ?? end.type}. Pick a dry gas seal in the inputs (Clearances tab) to see the seal gas checks.`} actions={<span />} />}
    </div>;
    return <HowTab traces={[se.trace]} />;
  };

  return (
    <KitPage id="seals">
      <Register traces={[se.trace]} />
      {header}
      <CheckBar items={checks} onShow={(i) => { if (i.sealId) { setSel(i.sealId); setTab("clr"); return true; } if (/leakage/i.test(i.check)) { setTab("leak"); return true; } }} />
      {body()}
    </KitPage>
  );
}
