// 0.6.2: the inputs a machine decision ("Fix machine") was made with, as a short stable fingerprint.
import type { Json } from "../api";

/** JSON with sorted keys; null, undefined and empty-string values are left out so a saved and reloaded project gives the same text. */
export function stable(v: Json): string {
  if (v === null || v === undefined) return "null";
  if (Array.isArray(v)) return `[${v.map(stable).join(",")}]`;
  if (typeof v === "object") {
    return `{${Object.keys(v).sort().filter((k) => v[k] !== null && v[k] !== undefined && v[k] !== "")
      .map((k) => `${JSON.stringify(k)}:${stable(v[k])}`).join(",")}}`;
  }
  return JSON.stringify(v);
}

/** 53-bit string hash (cyrb53) as hex. */
export function hash(s: string): string {
  let h1 = 0xdeadbeef, h2 = 0x41c6ce57;
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    h1 = Math.imul(h1 ^ c, 2654435761);
    h2 = Math.imul(h2 ^ c, 1597334677);
  }
  h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
  h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
  return (4294967296 * (2097151 & h2) + (h1 >>> 0)).toString(16).padStart(14, "0");
}

/** Section machines padded to one per section, with the defaults written out (an empty list and a list of blanks mean the same). */
const machines = (b: Json) => (b.section_names ?? []).map((_: string, i: number) => {
  const m = b.machine?.[i] ?? {};
  return { impellers: m.impellers ?? null, impeller_diameters_mm: m.impeller_diameters_mm ?? [], vanes: m.vanes ?? [] };
});

/** Fingerprint of what the machine of bundle bi depends on: its arrangement, mode, section machines, rated speed, design case,
 *  construction data (without the source positions), its cases and the project's design basis. */
export function machineFingerprint(project: Json, bi: number): string {
  const b = project?.case_book?.bundles?.[bi];
  if (!b) return "";
  const { source: _src, ...construction } = b.construction ?? {};
  return `m1-${hash(stable({
    arrangement: b.arrangement ?? null, mode: b.mode ?? "design", machine: machines(b), speed_rated_rpm: b.speed_rated_rpm ?? null,
    design_case: b.design_case ?? null, construction, sections: b.section_names, cases: b.cases, design_basis: project.design_basis,
  }))}`;
}

export type MachineState = "none" | "open" | "fixed" | "outdated";
/** The machine decision of the active bundle: none (no case book), open (not fixed), fixed, or outdated (fixed with other inputs). */
export function machineState(project: Json, bi?: number): MachineState {
  const book = project?.case_book;
  if (!book?.bundles?.length) return "none";
  const i = Math.min(bi ?? book.active_bundle ?? 0, book.bundles.length - 1);
  const b = book.bundles[i];
  if (!b.machine_fixed) return "open";
  return b.fixed_inputs === machineFingerprint(project, i) ? "fixed" : "outdated";
}
