// The sidebar dot of the Drawings page, apart from the page itself: shell/state.ts reads it, and the page imports the kit, which
// imports the shell (a cycle when state.ts loads the whole page).
import type { Json } from "../api";

/** Geometry checks as the sidebar dot reads them: "fail", "attention", "pass" or "" (no geometry). */
export function geometryDot(results: Json): string {
  const ck: Json[] = results?.geometry?.checks ?? [];
  if (!ck.length) return "";
  return ck.some((k) => k.status === "fail") ? "fail" : ck.some((k) => k.status === "attention") ? "attention" : "pass";
}
