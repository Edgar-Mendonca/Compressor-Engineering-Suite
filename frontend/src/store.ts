// 0.7.0: the one app store, framework-free (get / set / subscribe). The SolidJS shell reads it through signals
// (shell/state.ts), the React pages through useSyncExternalStore (islands.tsx). It holds what App.tsx held up to 0.6.7:
// schema, project, results, the run, the page, the saved id, the draft autosave, theme, text size, toasts and the file actions.
import { api, type Json } from "./api";
import { bridge, onToast, openProject, saveProject } from "./files";

/** The case book as far as it changes the results: in bundle analysis without the case picked and the machine decision;
 * otherwise only its pseudo-component definitions (case gases may use them). Mirrors core.trace.result_inputs on the server,
 * which decides (0.7.16, audit CF-023): this local key only answers until the server's hash arrives. */
const bookRunKey = (b: Json) => (b?.bundle_analysis ? { ...b, active_case: undefined, source: undefined,
  bundles: (b.bundles ?? []).map((x: Json) => ({ ...x, machine_fixed: undefined, fixed_inputs: undefined })) } : { pseudo: b?.pseudo ?? [] });
/** Project inputs that change results (report labels such as test tags and document data excluded). */
export const runKey = (p: Json) => JSON.stringify(p ? { ...p, test_tags: undefined, test_doc: undefined, dynamics: undefined, drawings: undefined, report: undefined, case_book: bookRunKey(p.case_book), datasheet: undefined } : p);

export type ToastItem = { id: number; text: string; path?: string; error?: boolean };
/** A recovery copy offered back at start-up (backend api/recovery.py). */
export type Recovered = { session: string; doc: string; name: string; path: string | null; saved: number; project: Json };
export type State = {
  schema: Json; project: Json; results: Json; ranWith: string; running: boolean; started: number; error: string;
  /** Stage of the running analysis, as the server reports it (0.7.16). */
  stage: string;
  /** The view in the window (a view id of shell/views.ts). */
  page: string;
  /** File page (backstage) section, or null when the window shows the views. */
  backstage: string | null;
  savedId: number | null; casing: number; caseIdx: number; filePath: string | null; dirty: boolean;
  /** Undo and redo stacks of the project (older states last). */
  undo: Json[]; redo: Json[];
  /** 0.7.2 document tabs: every open document (the active one's entry may lag: its live fields are the ones above). */
  docs: Doc[]; active: string;
  /** Unsaved projects left by a window that did not close cleanly (offered once at start-up). */
  recovery: Recovered[] | null;
  draft: Json; tour: number | null; toasts: ToastItem[];
  theme: string; size: string; zoom: number; autosave: boolean;
};
/** The fields of State that belong to one document (tab); the rest belong to the window. */
const DOC_KEYS = ["project", "results", "ranWith", "running", "started", "stage", "error", "page", "savedId", "casing", "caseIdx", "filePath", "dirty", "undo", "redo"] as const;
type DocFields = Pick<State, (typeof DOC_KEYS)[number]>;
export type Doc = DocFields & { id: string };

const DRAFT_KEY = "compsuite.draft.v1";
export const THEMES = ["auto", "light", "dark"] as const;
export const SIZES = ["normal", "large", "small"] as const;
export const ls = {
  get: (k: string) => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k: string, v: string) => { try { localStorage.setItem(k, v); } catch { /* storage unavailable */ } },
};

let docN = 0;
const newId = () => `d${Date.now().toString(36)}${(docN++).toString(36)}`;
const blank = (): DocFields => ({ project: null, results: null, ranWith: "", running: false, started: 0, stage: "", error: "", page: "dashboard", savedId: null,
  casing: 0, caseIdx: 0, filePath: null, dirty: false, undo: [], redo: [] });
const first = newId();

let state: State = {
  schema: null, ...blank(), backstage: "home", docs: [{ id: first, ...blank() }], active: first, recovery: null,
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
let staleMemo: [Json, Json, string, string | undefined, boolean] = [undefined, undefined, "", undefined, false];
/** The server's input hash of a project object (0.7.16, audit CF-023): the one definition of "inputs changed". */
const serverHash = new WeakMap<object, string>();
/** The inputs changed since the results were computed: the server's hash of the project against the hash the results carry;
 * until that answer arrives (or for results without a hash) the local key decides. */
export const isStale = (s: State = state) => {
  const [p, r, w, h0] = staleMemo;
  const h = s.project && typeof s.project === "object" ? serverHash.get(s.project) : undefined;
  if (p !== s.project || r !== s.results || w !== s.ranWith || h0 !== h) {
    const local = !!s.results && runKey(s.project) !== s.ranWith;
    const byServer = s.results?.input_hash && h ? h !== s.results.input_hash : undefined;
    staleMemo = [s.project, s.results, s.ranWith, h, !!s.results && (byServer ?? local)];
  }
  return staleMemo[4];
};
let hashT = 0;
let hashFor: Json = null;
/** Ask the server for the project's input hash once edits pause (only while there are results to compare with). */
const checkHash = () => {
  const p = state.project;
  if (!p || typeof p !== "object" || !state.results?.input_hash || serverHash.has(p) || hashFor === p) return;
  hashFor = p;
  window.clearTimeout(hashT);
  hashT = window.setTimeout(async () => {
    try {
      const r = await api.inputsHash(p);
      if (r?.hash) { serverHash.set(p, r.hash); if (state.project === p) store.set({}); }
    } catch { /* invalid project or no server: the local key keeps deciding */ } finally { if (hashFor === p) hashFor = null; }
  }, 400);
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

// ---- document tabs (0.7.2): each tab holds its own project, results, run, undo history, file path and unsaved state
const fields = (s: State): DocFields => Object.fromEntries(DOC_KEYS.map((k) => [k, s[k]])) as DocFields;
/** Every open document, the active one with its live fields. */
export const docList = (s: State = state): Doc[] => s.docs.map((d) => (d.id === s.active ? { ...d, ...fields(s) } : d));
export const docById = (id: string) => docList().find((d) => d.id === id);
/** Change one document: the live fields when it is the active one, else its entry in the list. */
const patchDoc = (id: string, patch: Partial<DocFields>) => {
  if (id === state.active) store.set(patch);
  else store.set({ docs: state.docs.map((d) => (d.id === id ? { ...d, ...patch } : d)) });
};
const setWindowTitle = () => {
  const p = state.project;
  const t = p ? `${state.dirty ? "● " : ""}${state.filePath?.split(/[\\/]/).pop() ?? p.name} — CentriForge` : "CentriForge";
  if (document.title !== t) { document.title = t; (window as Json).pywebview?.api?.set_title?.(t)?.catch?.(() => undefined); }
};
/** Show another open document; nothing of the one left is lost. */
export const switchDoc = (id: string) => {
  if (id === state.active || !state.docs.some((d) => d.id === id)) return;
  const docs = docList();
  const { id: _, ...t } = docs.find((d) => d.id === id)!;
  store.set({ ...t, docs, active: id, backstage: t.project ? null : "home", tour: null });
  document.querySelector(".pgscroll")?.scrollTo(0, 0);
};
/** A new empty tab (the File page opens on it to start or open a project). */
export const newDoc = () => {
  const id = newId(), docs = docList(), i = docs.findIndex((d) => d.id === state.active);
  store.set({ docs: [...docs.slice(0, i + 1), { id, ...blank() }, ...docs.slice(i + 1)] });
  switchDoc(id);
};
/** Close a tab without asking (the shell asks to save first). The last tab closes into an empty one. */
export const closeDoc = (id: string) => {
  aborts.get(id)?.abort();
  aborts.delete(id);
  stopJob(id);
  const docs = docList(), i = docs.findIndex((d) => d.id === id);
  if (i < 0) return;
  if (docs.length === 1) { const nid = newId(); store.set({ ...blank(), docs: [{ id: nid, ...blank() }], active: nid, backstage: "home", tour: null }); }
  else {
    if (id === state.active) switchDoc(docs[i + 1]?.id ?? docs[i - 1].id);
    store.set({ docs: state.docs.filter((d) => d.id !== id) });
  }
  scheduleRecovery(0);
};
/** Move a tab to position `to` (drag to reorder). */
export const moveDoc = (id: string, to: number) => {
  const docs = docList(), d = docs.find((x) => x.id === id);
  if (!d) return;
  const rest = docs.filter((x) => x.id !== id);
  store.set({ docs: [...rest.slice(0, to), d, ...rest.slice(to)] });
};

// ---- project and run
let draftT = 0, lastEdit = 0;
const UNDO_MAX = 100;
/** Change the open project (an undo step; keystrokes within half a second make one step; `step` = always its own step,
 *  as the AI Link's changes are). */
export const setProject = (p: Json, step = false) => {
  const now = Date.now(), merge = !step && now - lastEdit < 500 && state.undo.length > 0;
  lastEdit = step ? 0 : now;
  const undo = merge || !state.project ? state.undo : [...state.undo, state.project].slice(-UNDO_MAX);
  store.set({ project: p, dirty: true, undo, redo: [] });
  window.clearTimeout(draftT);   // the draft is written once typing pauses, not on every keystroke
  if (state.autosave) draftT = window.setTimeout(() => ls.set(DRAFT_KEY, JSON.stringify(p)), 800);
  scheduleRecovery();
};
export const undo = () => {
  if (!state.undo.length) return;
  lastEdit = 0;
  store.set({ project: state.undo[state.undo.length - 1], undo: state.undo.slice(0, -1), redo: [...state.redo, state.project], dirty: true });
  scheduleRecovery();
};
export const redo = () => {
  if (!state.redo.length) return;
  lastEdit = 0;
  store.set({ project: state.redo[state.redo.length - 1], redo: state.redo.slice(0, -1), undo: [...state.undo, state.project], dirty: true });
  scheduleRecovery();
};

/** Runs of each document (a run keeps going and lands in its own tab when another tab is shown). */
const aborts = new Map<string, AbortController>();
/** Server job of each document's run (0.7.16, audit CF-019): Cancel, or a newer run, stops the server's calculation too. */
const jobs = new Map<string, string>();
const stopJob = (doc: string) => { const j = jobs.get(doc); jobs.delete(doc); if (j) api.runCancel(j).catch(() => undefined); };
export async function run(p: Json, level: "full" | "fast" = "full") {
  const doc = state.active;
  aborts.get(doc)?.abort();
  stopJob(doc);
  const ac = new AbortController();
  const job = `${doc}-${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
  aborts.set(doc, ac);
  jobs.set(doc, job);
  store.set({ running: true, started: Date.now(), stage: "Starting", error: "" });
  const poll = setInterval(async () => {
    try { const s = await api.runStatus(job); if (jobs.get(doc) === job && s?.stage) patchDoc(doc, { stage: s.stage }); } catch { /* the next poll tries again */ }
  }, 1000);
  try {
    const r = await api.run(p, level, ac.signal, job);
    patchDoc(doc, { results: r, ranWith: runKey(p), casing: 0 });
  } catch (e) {
    if (!ac.signal.aborted) patchDoc(doc, { error: (e as Error).message });
  } finally {
    clearInterval(poll);
    if (jobs.get(doc) === job) jobs.delete(doc);
    if (aborts.get(doc) === ac) { aborts.delete(doc); patchDoc(doc, { running: false, stage: "" }); }
  }
}
export const cancel = () => { aborts.get(state.active)?.abort(); aborts.delete(state.active); stopJob(state.active); store.set({ running: false, stage: "" }); };

/** Open a project in the window (the defaults fill what it leaves out): in the active tab when it is empty, else in a new tab. */
export async function start(p: Json, id: number | null = null, page = "project", extra: Partial<DocFields> = {}) {
  const d = await api.defaults();
  if (state.project) newDoc();
  store.set({ project: { ...d, ...p }, caseIdx: p?.case_book?.bundle_analysis ? p.case_book.active_case ?? 0 : 0, savedId: id,
    results: null, ranWith: "", casing: 0, page, backstage: null, filePath: null, dirty: false, error: "", undo: [], redo: [], ...extra });
  if (state.autosave) ls.set(DRAFT_KEY, JSON.stringify(state.project));
  scheduleRecovery();
}

export const open = (id: string) => {
  store.set({ page: id, backstage: null });
  document.querySelector(".pgscroll")?.scrollTo(0, 0);
};

/** Save a document (the active one by default); false when the save was cancelled. */
export async function fileSave(as: boolean, id: string = state.active): Promise<boolean> {
  const d = docById(id);
  if (!d?.project) return false;
  const p = await saveProject(d.project, as ? null : d.filePath);
  if (!p && bridge()) return false;          // desktop: the Save As dialog was cancelled
  patchDoc(id, { dirty: false, ...(p ? { filePath: p } : {}) });
  scheduleRecovery(0);
  return true;
}
export async function fileOpen(path?: string) {
  const r = await openProject(path);
  if (!r) return;
  const same = r.path && docList().find((d) => d.filePath === r.path);
  if (same) { switchDoc(same.id); return; }    // already open: show its tab
  await start(r.project, null, "project", { filePath: r.path });
}
export const openExample = async (key: string) => { store.set({ tour: null }); await start(await api.example(key)); };
export const tutorial = async (firstPage: string) => { await start(await api.example("export_gas"), null, firstPage); store.set({ tour: 0 }); };
export const openSaved = async (id: number) => { const rec = await api.getProject(id); await start(rec.project, id); };
export const resumeDraft = () => state.draft && start(state.draft);

// ---- crash recovery: every open document with unsaved changes is copied to the app data folder (api/recovery.py)
const SESSION = `w${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;
const sent = new Map<string, string>();        // document -> the copy last written
let recT = 0;
const post = (url: string, method: string, body?: unknown) =>
  fetch(url, { method, headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
/** Bring the recovery copies in line with the open documents (written when changed, removed when saved or closed). */
export async function syncRecovery() {
  const want = new Map<string, string>();
  if (state.autosave) for (const d of docList()) if (d.project && d.dirty) want.set(d.id, JSON.stringify({ name: d.project.name, path: d.filePath, project: d.project }));
  const jobs: Promise<unknown>[] = [];
  for (const [id, body] of want) if (sent.get(id) !== body) {
    jobs.push(fetch(`/api/recovery/${SESSION}/${id}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body }).then((r) => { if (r.ok) sent.set(id, body); }));
  }
  for (const id of [...sent.keys()]) if (!want.has(id)) jobs.push(post(`/api/recovery/${SESSION}/${id}`, "DELETE").then((r) => { if (r.ok) sent.delete(id); }));
  if (!jobs.length) jobs.push(post(`/api/recovery/${SESSION}/alive`, "POST"));
  await Promise.all(jobs.map((j) => j.catch(() => undefined)));
}
/** Write the recovery copies once changes pause (5 s), or at once with ms = 0. */
export const scheduleRecovery = (ms = 5000) => { window.clearTimeout(recT); recT = window.setTimeout(() => { syncRecovery(); }, ms); };
/** Restore the projects offered at start-up, each in its own tab with its unsaved state. */
export async function restoreRecovered() {
  const items = state.recovery ?? [];
  store.set({ recovery: null });
  for (const x of items) await start(x.project, null, "dashboard", { filePath: x.path, dirty: true });
  await post("/api/recovery/discard", "POST", { sessions: [...new Set(items.map((x) => x.session))] }).catch(() => undefined);
  scheduleRecovery(0);
}
export async function discardRecovered() {
  const items = state.recovery ?? [];
  store.set({ recovery: null });
  await post("/api/recovery/discard", "POST", { sessions: [...new Set(items.map((x) => x.session))] }).catch(() => undefined);
}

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
  // Recovery copies: every minute and once changes pause; a clean close removes them, a crash leaves them for the next start.
  setInterval(() => { syncRecovery(); }, 60000);
  addEventListener("pagehide", () => navigator.sendBeacon?.(`/api/recovery/${SESSION}/clear`));
  fetch(`/api/recovery?session=${SESSION}`).then((r) => r.json()).then((d) => { if (d.items?.length) store.set({ recovery: d.items }); }).catch(() => undefined);
  store.subscribe(setWindowTitle);
  store.subscribe(checkHash);
  // Autosave every 2 minutes (recovered from File › Home after a crash).
  setInterval(() => {
    if (!state.project || !state.autosave) return;
    fetch("/api/autosave", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(state.project) }).catch(() => undefined);
  }, 120000);
}
