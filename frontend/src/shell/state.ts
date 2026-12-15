// The store (../store.ts) as Solid signals, and what the shell derives from it: stages, view dots, check counts.
import { createMemo, createRoot, createSignal } from "solid-js";
import type { Json } from "../api";
import { MODULES } from "../modules";
import { checksFor, counts } from "../pages/common";
import { geometryDot } from "../pages/drawings";
import { onRunAll, runAllHeld } from "../pages/allcases";
import { stagesOf, stageOfPage, type StageInfo } from "../workflow";
import { caseNames, isStale, store, type State } from "../store";
import { viewOf } from "./views";

// A tiny adapter: one signal that follows the store (Solid's `from` would do the same inside a root).
const [st, setSt] = createSignal<State>(store.get());
store.subscribe(() => setSt(() => store.get()));
/** The whole store state (a new object on every change). */
export const S = (): State => st();

const [raTick, setRaTick] = createSignal(0);
onRunAll(() => setRaTick((x) => x + 1));

export const D = createRoot(() => {
  const project = createMemo(() => S().project);
  const results = createMemo(() => S().results);
  const stale = createMemo(() => isStale(S()));
  const names = createMemo(() => caseNames(S()));
  const stages = createMemo((): Record<string, StageInfo> => { raTick(); return project() ? stagesOf(project(), results(), stale(), runAllHeld(project())) : {}; });
  /** Check counts of the whole checklist. */
  const total = createMemo(() => counts(checksFor(results(), ["*"])));
  return { project, results, stale, names, stages, total };
});

export type Dot = "ok" | "warn" | "fail" | "none";
const WORD: Record<Dot, string> = { ok: "All checks pass", warn: "Needs attention, provisional or out of date", fail: "A check fails", none: "Not run yet or no checks" };
export const dotWord = (d: Dot) => WORD[d];
const fromState = (s?: string): Dot => (s === "done" ? "ok" : s === "attention" || s === "provisional" || s === "outdated" ? "warn" : "none");
const fromCounts = (n: { fail: number; attention: number; total: number }): Dot => (!n.total ? "none" : n.fail ? "fail" : n.attention ? "warn" : "ok");

/** Status dot of a view: its checks (the checklist, or the geometry checks for Drawings and the 3D model), amber while
 *  the stage is provisional or out of date; input views take their stage's state. */
export function viewDot(id: string): Dot {
  const r = D.results(), v = viewOf(id);
  if (!D.project()) return "none";
  if (id === "setup") return fromState(D.stages().requirements?.state);
  if (v.page === "drawings") {
    const g = geometryDot(r);
    return !g ? "none" : D.stale() ? "warn" : g === "fail" ? "fail" : g === "attention" || D.stages().drawings?.state === "provisional" ? "warn" : "ok";
  }
  const m = MODULES.find((x) => x.id === v.page);
  const stage = stageOfPage(v.page);
  if (m && m.checks.length) {
    if (!r) return "none";
    const d = fromCounts(counts(checksFor(r, m.checks)));
    if (d === "fail") return d;
    const s = stage && D.stages()[stage.id]?.state;
    return d !== "none" && (D.stale() || s === "provisional") ? "warn" : d;
  }
  if (stage && ["requirements", "screening", "performance"].includes(stage.id)) return fromState(D.stages()[stage.id]?.state);
  return "none";
}

export const machineWord = (p: Json) => ({ between_bearing: "Between bearings", overhung: "Overhung", integrally_geared: "Integrally geared" } as Record<string, string>)[p?.geometry?.machine_type ?? "between_bearing"] ?? "–";
