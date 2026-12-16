// KaTeX (about a third of the app's script) is loaded on first use instead of with the start-up bundle: formulas
// appear in step cards, "How it is calculated" tabs, the theory handbook and the printout, none of them on the
// first screen. The shell starts loading it when the browser is idle after start-up, so it is normally ready.
import type katexT from "katex";

type Katex = typeof katexT;
let K: Katex | null = null;
let P: Promise<Katex> | null = null;
const subs = new Set<() => void>();

/** KaTeX if it is loaded, else null (and loading starts). */
export function katexNow(): Katex | null {
  if (!K) void loadKatex();
  return K;
}
/** Load KaTeX once; resolves with the module. */
export function loadKatex(): Promise<Katex> {
  P ??= import("katex").then((m) => { K = m.default; subs.forEach((f) => f()); subs.clear(); return K; });
  return P;
}
/** Call `f` once KaTeX is loaded (at once if it already is). Returns the unsubscribe. */
export function onKatex(f: () => void): () => void {
  if (K) { f(); return () => undefined; }
  subs.add(f); void loadKatex();
  return () => { subs.delete(f); };
}
