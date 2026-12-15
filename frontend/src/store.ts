// 0.7.0: the one app store, framework-free (get / set / subscribe). The SolidJS shell reads it through signals
// (shell/state.ts), the React pages through useSyncExternalStore (islands.tsx). It holds what App.tsx held up to 0.6.7:
// schema, project, results, the run, the page, the saved id, the draft autosave, theme, text size, toasts and the file actions.
import { api, type Json } from "./api";
import { onToast, openProject, saveProject } from "./files";

/** The case book as far as it changes the results: only in bundle analysis, without the case picked and the machine decision. */
const bookRunKey = (b: Json) => (b?.bundle_analysis ? { ...b, active_case: undefined, source: undefined,
  bundles: (b.bundles ?? []).map((x: Json) => ({ ...x, machine_fixed: undefined, fixed_inputs: undefined })) } : undefined);
/** Project inputs that change results (report labels such as test tags and document data excluded). */
export const runKey = (p: Json) => JSON.stringify(p ? { ...p, test_tags: undefined, test_doc: undefined, dynamics: undefined, drawings: undefined, case_book: bookRunKey(p.case_book), datasheet: undefined } : p);

export type ToastItem = { id: number; text: string; path?: string; error?: boolean };
export type State = {
  schema: Json; project: Json; results: Json; ranWith: string; running: boolean; started: number; error: string;
  /** The view in the window (a view id of shell/views.ts). */
  page: string;
  /** File page (backstage) section, or null when the window shows the views. */
  backstage: string | null;
  savedId: number | null; casing: number; caseIdx: number; filePath: string | null; dirty: boolean;
  draft: Json; tour: number | null; toasts: ToastItem[];
  theme: string; size: string; zoom: number; autosave: boolean;
};

const DRAFT_KEY = "compsuite.draft.v1";
export const THEMES = ["auto", "light", "dark"] as const;
export const SIZES = ["normal", "large", "small"] as const;
export const ls = {
  get: (k: string) => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k: string, v: string) => { try { localStorage.setItem(k, v); } catch { /* storage unavailable */ } },
};

let state: State = {
  schema: null, project: null, results: null, ranWith: "", running: false, started: 0, error: "",
  page: "dashboard", backstage: "home", savedId: null, casing: 0, caseIdx: 0, filePath: null, dirty: false,
  draft: null, tour: null, toasts: [],
  theme: ls.get("centriforge.theme") ?? "auto", size: ls.get("centriforge.size") ?? "normal",
  zoom: Number(ls.get("centriforge.zoom")) || 100, autosave: ls.get("centriforge.autosave") !== "off",
};
const subs = new Set<() => void>();

export const store = {
  get: (): State => state,
  set: (patch: Partial<State>) => { state = { ...state, ...patch }; subs.forEach((f) => f()); },
  subscribe: (f: () => void) => { subs.add(f); return () => { subs.delete(f); }; },
};

// ---- derived values (cached on the objects they come from)
let staleMemo: [Json, Json, string, boolean] = [undefined, undefined, "", false];
/** The inputs changed since the results were computed. */
export const isStale = (s: State = state) => {
  const [p, r, w] = staleMemo;
  if (p !== s.project || r !== s.results || w !== s.ranWith) staleMemo = [s.project, s.results, s.ranWith, !!s.results && runKey(s.project) !== s.ranWith];
  return staleMemo[3];
};
export const caseNames = (s: State = state): string[] =>
  (s.results?.operating_points ?? s.project?.cases ?? []).map((x: Json, i: number) => x.case ?? x.name ?? `Case ${i + 1}`);
export const hasBook = (s: State = state) => (s.project?.case_book?.bundles?.length ?? 0) > 0;

// ---- theme, text size, zoom
const applyLook = () => {
  const r = document.documentElement;
  if (state.theme === "auto") r.removeAttribute("data-theme"); else r.setAttribute("data-theme", state.theme);
  if (state.size === "normal") r.removeAttribute("data-size"); else r.setAttribute("data-size", state.size);
};
export const setTheme = (theme: string) => { store.set({ theme }); ls.set("centriforge.theme", theme); applyLook(); };
export const setSize = (size: string) => { store.set({ size }); ls.set("centriforge.size", size); applyLook(); };
export const setZoom = (z: number) => { const zoom = Math.max(50, Math.min(200, Math.round(z))); store.set({ zoom }); ls.set("centriforge.zoom", String(zoom)); };
export const setAutosave = (on: boolean) => { store.set({ autosave: on }); ls.set("centriforge.autosave", on ? "on" : "off"); };

// ---- project and run
let draftT = 0;
export const setProject = (p: Json) => {
  store.set({ project: p, dirty: true });
  window.clearTimeout(draftT);   // the draft is written once typing pauses, not on every keystroke
  if (state.autosave) draftT = window.setTimeout(() => ls.set(DRAFT_KEY, JSON.stringify(p)), 800);
};

let abort: AbortController | null = null;
export async function run(p: Json) {
  abort?.abort();
  const ac = new AbortController();
  abort = ac;
  store.set({ running: true, started: Date.now(), error: "" });
  try {
    const r = await api.run(p, "full", ac.signal);
    store.set({ results: r, ranWith: runKey(p), casing: 0 });
  } catch (e) {
    if (!ac.signal.aborted) store.set({ error: (e as Error).message });
  } finally {
    if (abort === ac) store.set({ running: false });
  }
}
export const cancel = () => { abort?.abort(); store.set({ running: false }); };

/** Open a project in the window (the defaults fill what it leaves out). */
export async function start(p: Json, id: number | null = null, page = "project") {
  const d = await api.defaults();
  store.set({ project: { ...d, ...p }, caseIdx: p?.case_book?.bundle_analysis ? p.case_book.active_case ?? 0 : 0, savedId: id,
    results: null, ranWith: "", casing: 0, page, backstage: null, filePath: null, dirty: false, error: "" });
  if (state.autosave) ls.set(DRAFT_KEY, JSON.stringify(state.project));
}

export const open = (id: string) => {
  store.set({ page: id, backstage: null });
  document.querySelector(".pgscroll")?.scrollTo(0, 0);
};

export async function fileSave(as: boolean) {
  if (!state.project) return;
  const p = await saveProject(state.project, as ? null : state.filePath);
  store.set({ dirty: false, ...(p ? { filePath: p } : {}) });
}
export async function fileOpen(path?: string) {
  const r = await openProject(path);
  if (r) { await start(r.project); store.set({ filePath: r.path }); }
}
export const openExample = async (key: string) => { store.set({ tour: null }); await start(await api.example(key)); };
export const tutorial = async (firstPage: string) => { await start(await api.example("export_gas"), null, firstPage); store.set({ tour: 0 }); };
export const openSaved = async (id: number) => { const rec = await api.getProject(id); await start(rec.project, id); };
export const resumeDraft = () => state.draft && start(state.draft);

/** Bundle › Section from the case book: hands it to the analysis and runs it (the 0.6.2 scope switcher). */
export async function applyScope(nb: number, ns: number) {
  const r = await api.casebookApply(state.project, nb, ns);
  const p = { ...r.project, case_book: { ...r.project.case_book, active_case: 0 } };
  setProject(p); store.set({ caseIdx: 0 }); run(p);
}
/** The operating case picked (in bundle analysis also the case book's active case). */
export const pickCase = (i: number) => {
  store.set({ caseIdx: i });
  const book = state.project?.case_book;
  if (book?.bundle_analysis) setProject({ ...state.project, case_book: { ...book, active_case: i } });
};

// ---- start-up: schema, draft, toasts, server autosave
let started = false;
export function init() {
  if (started) return;
  started = true;
  applyLook();
  api.schema().then((schema) => store.set({ schema })).catch((e) => store.set({ error: `Engineering server not reachable: ${(e as Error).message}.` }));
  try { const d = ls.get(DRAFT_KEY); if (d) store.set({ draft: JSON.parse(d) }); } catch { /* ignore */ }
  onToast((t) => {
    const id = Date.now() + Math.random();
    store.set({ toasts: [...state.toasts, { ...t, id }] });
    setTimeout(() => store.set({ toasts: state.toasts.filter((q) => q.id !== id) }), t.path ? 12000 : 5000);
  });
  // Autosave every 2 minutes (recovered from File › Home after a crash).
  setInterval(() => {
    if (!state.project || !state.autosave) return;
    fetch("/api/autosave", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(state.project) }).catch(() => undefined);
  }, 120000);
}
