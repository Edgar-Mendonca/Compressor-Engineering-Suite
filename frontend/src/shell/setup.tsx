/** @jsxImportSource solid-js */
// 0.7.2: the Setup step panel (mock072 00-kit G). Eight steps down the left with a tick / warning / fail / missing mark worked out
// from the project and the last results; the right shows the step: what it sets, the first open point, the page that holds its
// inputs (opened on its inputs tab) and Back / Next. Each step can be skipped; clicking a step jumps to it.
import { For, Show, createMemo, createSignal } from "solid-js";
import { fmt, type Json } from "../api";
import { checksFor, counts } from "../pages/common";
import { open, run } from "../store";
import { helpCard } from "./helpui";
import { ReactPage } from "./ReactPage";
import { TitleBlockFields } from "./print";
import { D, S, machineWord } from "./state";
import { Help, Icon } from "./ui";

export type Mark = "ok" | "att" | "fail" | "miss" | "todo";
type Step = {
  id: string; label: string; desc: string;
  /** The view that holds the inputs, the module page shown here and its tab, and the field to bring into view. */
  view: string; page: string; tab?: string; field?: string;
  /** Checklist modules of this step. */
  checks: string[];
  /** A required input that is not there (blocks the run), or null. */
  missing?: (p: Json) => string | null;
  /** True when the step only has a result after a run. */
  needsRun?: boolean;
  /** One line: what the step holds now. */
  sum: (p: Json, r: Json) => string;
};

const n0 = (v: unknown) => fmt(v, 0);
const SEAL: Record<string, string> = { dry_gas_tandem: "Tandem dry gas seals", dry_gas_double: "Double dry gas seals", oil_film: "Oil film seals", labyrinth: "Labyrinth end seals" };
const BRG: Record<string, string> = { tilting_pad: "tilting pad", plain_cylindrical: "plain cylindrical", user: "user coefficients" };
const nCases = (p: Json) => Math.max(p?.cases?.length ?? 0, (p?.case_book?.bundles ?? []).reduce((a: number, b: Json) => a + (b.cases?.length ?? 0), 0));

export const SETUP_STEPS: Step[] = [
  { id: "gas", label: "Gas & duty", view: "gas", page: "gas", tab: "cases", field: "Operating cases", checks: ["compression"],
    desc: "The gas composition and the operating cases: suction pressure and temperature, discharge pressure and flow. Import a client datasheet instead to fill the case book.",
    missing: (p) => (!Object.keys(p?.gas?.components ?? {}).length ? "No gas composition" : !nCases(p) ? "No operating case" : null),
    sum: (p, r) => `${Object.keys(p?.gas?.components ?? {}).length} components${r?.gas?.mw ? `, M ${fmt(r.gas.mw, 2)}` : ""} · ${nCases(p)} case${nCases(p) === 1 ? "" : "s"}` },
  { id: "machine", label: "Machine type", view: "drawings", page: "drawings", tab: "inputs", field: "Machine type", checks: [],
    desc: "Between bearings, overhung or integrally geared. The geometry, the drawings and the 3D model follow the type; rotordynamics uses the between-bearing rotor.",
    sum: (p, r) => `${machineWord(p)}${r?.geometry?.arrangement ? ` · ${String(r.geometry.arrangement).replace(/_/g, " ")}` : ""}` },
  { id: "stages", label: "Stages", view: "compressor", page: "compressor", tab: "stages", checks: ["aero", "impeller", "structural.disk"], needsRun: true,
    desc: "Impellers, sections and speed from the selection: head per stage within the tip-speed and Mach limits of the design basis. Change the limits on Basis.",
    sum: (_p, r) => (r?.summary ? `${r.summary.stages} impeller${r.summary.stages === 1 ? "" : "s"} in ${r.summary.casings} casing${r.summary.casings === 1 ? "" : "s"} · ${n0(r.summary.speed_rpm)} rpm` : "Set by the run") },
  { id: "casing", label: "Casing & nozzles", view: "drawings", page: "drawings", tab: "inputs", field: "Casing,", checks: ["drawings", "piping"], needsRun: true,
    desc: "Casing type, design pressure and the nozzle velocities. Blank fields take the automatic value; the nozzle sizes follow the flow of each section.",
    sum: (_p, r) => {
      const g = r?.geometry, nz: Json[] = g?.nozzles ?? [];
      if (!g) return "Set by the run";
      return `${String(g.casing?.type ?? "casing").replace(/^./, (x: string) => x.toUpperCase())} · ${nz.map((x) => `${x.nps_in}″ ${n0(x.velocity_m_s)} m/s`).join(", ")}`;
    } },
  { id: "rotor", label: "Rotor & bearings", view: "rotor", page: "rotor", tab: "inputs", field: "Shaft design inputs", checks: ["mechanical", "bearings", "rotordynamics", "torsional"],
    desc: "Shaft material and sizes, journal and thrust bearings, and the train. Rotordynamics (lateral and torsional) checks the rotor that comes out.",
    sum: (p, r) => `${p?.bearings?.journal_type === "tilting_pad" ? `${p.bearings.pads}-pad ` : ""}${BRG[p?.bearings?.journal_type] ?? "bearings"}${r?.summary?.bearing_span_mm ? ` · span ${n0(r.summary.bearing_span_mm)} mm` : ""}` },
  { id: "seals", label: "Seals", view: "bearings", page: "bearings", tab: "inputs", field: "Seal inputs", checks: ["seals"],
    desc: "Shaft-end seals, eye and interstage labyrinths and the balance piston. The labyrinth clearances feed the leakage, the thrust and the cross-coupling of the lateral analysis.",
    sum: (p) => `${SEAL[p?.seals?.shaft_end_seal] ?? "Seals"} · ${p?.seals?.labyrinth_teeth ?? "–"}-tooth labyrinths` },
  { id: "materials", label: "Materials", view: "materials", page: "materials", tab: "inputs", field: "Assessment inputs", checks: ["materials"],
    desc: "Casing, shaft and impeller materials and the service conditions they are checked against: sour service (ISO 15156), CO₂ corrosion, low temperature.",
    missing: (p) => (!p?.casing_material ? "No casing material" : !p?.shaft?.material ? "No shaft material" : !p?.shaft?.impeller_material ? "No impeller material" : null),
    sum: (p, r) => `${p?.shaft?.impeller_material ?? "–"} impellers${r?.materials?.shaft?.sour ? " · sour service" : ""}` },
  { id: "run", label: "Run", view: "dashboard", page: "dashboard", checks: [],
    desc: "Run everything with these inputs: every view, its checks and the drawings. Then work down the views from the dashboard; the dots in the view bar show what needs attention.",
    sum: (_p, r) => (r?.summary ? `${r.summary.checklist.pass} of ${Object.values(r.summary.checklist as Record<string, number>).reduce((a, b) => a + b, 0)} checks pass · ${n0(r.elapsed_s)} s` : "All views · about 30 s") },
];

export type StepState = { mark: Mark; sum: string; note: string; items: Json[] };
const tidy = (s: string) => String(s ?? "").replace(/degC/g, "°C").replace(/<=/g, "≤").replace(/>=/g, "≥");
/** The mark of a step and the open point it quotes. */
export function stepState(st: Step, p: Json, r: Json, stale: boolean): StepState {
  const sum = st.sum(p, r);
  const miss = st.missing?.(p);
  if (miss) return { mark: "miss", sum, note: `Missing: ${miss}`, items: [] };
  if (st.id === "run") {
    if (!r) return { mark: "todo", sum, note: "", items: [] };
    if (stale) return { mark: "att", sum, note: "Inputs changed since the last run: run again", items: [] };
    const nf = r.summary?.checklist?.fail ?? 0;   // the other steps quote the open points; the run itself is done or not
    return { mark: nf ? "fail" : "ok", sum, note: nf ? `${nf} check${nf === 1 ? "" : "s"} fail` : "", items: nf ? checksFor(r, ["*"]).filter((i) => i.status === "fail") : [] };
  }
  if (st.needsRun && !r) return { mark: "todo", sum, note: "", items: [] };
  const items = st.checks.length && r ? checksFor(r, st.checks) : [];
  const n = counts(items);
  const worst = items.find((i) => i.status === "fail") ?? items.find((i) => i.status === "attention");
  const note = worst ? `${tidy(worst.check)}: ${tidy(worst.value)} (${tidy(worst.criterion)})` : "";
  return { mark: n.fail ? "fail" : n.attention ? "att" : "ok", sum, note, items };
}
const GLYPH: Record<Mark, string> = { ok: "✓", att: "!", fail: "×", miss: "?", todo: "" };
const WORD: Record<Mark, string> = { ok: "Done", att: "Done, needs attention", fail: "A check fails", miss: "Required value missing", todo: "Not started" };

/** The step shown for each document (tab). */
const [cur, setCur] = createSignal<Record<string, number>>({});

/** Bring the step's field into view and mark it for a moment (the page loads lazily: try for a few seconds). */
const showField = (text?: string, tries = 20) => {
  if (!text) return;
  const host = document.querySelector("[data-testid=setup-body] .island");
  const el = host && [...host.querySelectorAll<HTMLElement>("label > span, label, h3, h4, .ptabs button")].find((x) => (x.textContent ?? "").trim().startsWith(text));
  if (!el) { if (tries > 0) setTimeout(() => showField(text, tries - 1), 200); return; }
  const box = (el.closest("label") ?? el) as HTMLElement;
  box.scrollIntoView({ block: "center", behavior: "smooth" });
  box.classList.add("flash");
  setTimeout(() => box.classList.remove("flash"), 1800);
  box.querySelector<HTMLElement>("input, select")?.focus({ preventScroll: true });
};

export const SetupPanel = () => {
  const p = () => S().project, r = () => S().results;
  const states = createMemo(() => SETUP_STEPS.map((st) => stepState(st, p(), r(), D.stale())));
  const i = () => cur()[S().active] ?? 0;
  const go = (k: number) => { const j = Math.max(0, Math.min(SETUP_STEPS.length - 1, k)); setCur({ ...cur(), [S().active]: j }); setTimeout(() => showField(SETUP_STEPS[j].field), 50); };
  const step = () => SETUP_STEPS[i()];
  const st = () => states()[i()];
  const tally = () => { const m = states().map((x) => x.mark); return { done: m.filter((x) => x === "ok" || x === "att").length, warn: m.filter((x) => x === "att" || x === "fail").length, miss: m.filter((x) => x === "miss").length }; };
  const runNow = async () => { if (S().project) await run(S().project); };
  return (
    <div class="stp" data-testid="setup-panel">
      <div class="sl">
        <div class="sh"><b><Icon n="v-setup" />Setup · {p()?.name}</b>
          <small>{tally().done} of {SETUP_STEPS.length} done{tally().warn ? ` · ${tally().warn} warning${tally().warn === 1 ? "" : "s"}` : ""}{tally().miss ? ` · ${tally().miss} missing` : ""}</small>
          <div class="pbar"><i style={{ width: `${(100 * (tally().done - tally().warn)) / SETUP_STEPS.length}%` }} /><i class="w" style={{ width: `${(100 * tally().warn) / SETUP_STEPS.length}%` }} /></div></div>
        <ol data-testid="setup-steps"><For each={SETUP_STEPS}>{(s, k) => (
          <li classList={{ on: k() === i(), w: states()[k()].mark === "att", f: states()[k()].mark === "fail", mi: states()[k()].mark === "miss" }} data-step={s.id} data-mark={states()[k()].mark}>
            <button onClick={() => go(k())} title={`${s.label}: ${WORD[states()[k()].mark]}`}>
              <span class={`mg ${states()[k()].mark}`} aria-label={WORD[states()[k()].mark]}>{GLYPH[states()[k()].mark]}</span>
              <b><i>{k() + 1} · </i>{s.label}</b>
              <small>{states()[k()].mark === "miss" || (states()[k()].note && states()[k()].mark !== "ok") ? states()[k()].note : states()[k()].sum}</small>
            </button></li>)}</For></ol>
        <details class="stbk" data-testid="setup-titleblock"><summary>Project · title block of the printouts</summary><TitleBlockFields /></details>
        <p class="sfoot">Every step can be skipped and reopened at any time.</p>
      </div>
      <div class="sbd" data-testid="setup-body">
        <div class="shd">
          <h3>{i() + 1} · {step().label}<Help k="setup" open={helpCard} /></h3>
          <span class={`mg ${st().mark}`}>{GLYPH[st().mark]}</span><span class="sw">{WORD[st().mark]}</span>
          <span class="grow" />
          <Show when={step().id !== "run"}><button class="lnk" onClick={() => { open(step().view); }} title="Open the full view in the window">Open {step().label.toLowerCase()} view ›</button></Show>
        </div>
        <p class="sdesc">{step().desc}</p>
        <p class="ssum"><b>Now:</b> {st().sum}</p>
        <Show when={st().note && st().mark !== "ok"}>
          <div class="snote" classList={{ fail: st().mark === "fail" || st().mark === "miss" }}><span>{st().mark === "att" ? "▲" : st().mark === "miss" ? "?" : "×"}</span>{st().note}
            <Show when={st().items.length}><button class="lnk" onClick={() => open("verify")}>Show checks</button></Show></div></Show>
        <div class="sft">
          <button class="skip" onClick={() => go(i() + 1)} disabled={i() === SETUP_STEPS.length - 1}>Skip for now</button>
          <button class="fb" disabled={i() === 0} onClick={() => go(i() - 1)}>← Back</button>
          <Show when={i() < SETUP_STEPS.length - 1} fallback={<button class="fb pri" data-testid="setup-run" disabled={S().running} onClick={async () => { await runNow(); open("dashboard"); }}>
            <Icon n="run" />{S().running ? "Running…" : S().results && !D.stale() ? "Run again" : "Run all"}</button>}>
            <button class="fb pri" data-testid="setup-next" onClick={() => go(i() + 1)}>Next: {SETUP_STEPS[i() + 1].label} →</button></Show>
        </div>
        <Show when={step().id !== "run"} fallback={<div class="srun">
          <For each={SETUP_STEPS.slice(0, -1)}>{(s, k) => <button class="srow" onClick={() => go(k())}><span class={`mg ${states()[k()].mark}`}>{GLYPH[states()[k()].mark]}</span><b>{s.label}</b><span class="muted">{states()[k()].sum}</span></button>}</For>
          <Show when={S().results}><button class="lnk" onClick={() => open("dashboard")}>Open the dashboard ›</button></Show></div>}>
          <Show when={`${S().active}:${step().id}`} keyed>{(k) =>
            <div class="content" style={{ zoom: S().zoom / 100 }}><ReactPage id={`view:${step().view}:${step().page}:${k}`} tab={step().tab} /></div>}</Show>
        </Show>
      </div>
    </div>
  );
};
