/** @jsxImportSource solid-js */
// 0.7.8 AI Link (Datum Plan's ai.tsx): the user's own AI assistant (Claude Desktop, Claude Code) works on the project open in
// this window through MCP. The engine process listens on 127.0.0.1 while the link is on (backend compsuite/ai/link.py); this
// module asks it for the next tool call (a long poll), runs the call on the open project and posts the answer. Every change
// goes through the store's Undo as its own step, is shown at once and named in a note. Tools that read the project or its
// results run in the engine on the project sent with the call (/api/ai/exec); what only the window can do runs here.
import { For, Show, createSignal } from "solid-js";
import type { Json } from "../api";
import { bridge, onToast, toast } from "../files";
import { PLOTS, type PlotHandle } from "../components/Plot";
import { runAllCases, runAllHeld } from "../pages/allcases";
import { showImport } from "../pages/casebook";
import { caseNames, cancel, docList, isStale, open, pickCase, redo, run, scheduleRecovery, setProject, start, store, switchDoc, undo } from "../store";
import { aiPrint } from "./print";
import { Dialog, Icon, openDialog } from "./ui";
import { VIEWS, viewOf } from "./views";
import { viewTitle } from "./viewtitle";
import "./ai.css";

type Info = { on: boolean; remembered: boolean; exe: string; frozen: boolean; tools: number; file_tools: number; claude_config: string | null;
  claude_set: boolean; extension: boolean; snippet: string; code_line: string; file_line: string; needs: Record<string, string[]>; self: string[];
  calls: number; last_tool: string };

const [aiOn_, setAiOn] = createSignal(false);
const [busy, setBusy] = createSignal("");
const [info, setInfo] = createSignal<Info | null>(null);
/** The link is on (the ribbon button and the status bar mark follow it). */
export const aiOn = aiOn_;
/** The tool the assistant is running now ("" when idle). */
export const aiBusy = busy;

const j = async (url: string, body?: unknown): Promise<Json> => {
  const r = await fetch(url, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : `${r.status} ${r.statusText}`);
  return d;
};
const refresh = async () => { const d = await j("/api/ai/state"); setInfo(d); setAiOn(!!d.on); return d as Info; };

// ---- the loop: ask for calls while the link is on
let loop = 0;
const pollLoop = async () => {
  const me = ++loop;
  let fails = 0;
  while (aiOn() && me === loop) {
    let c: Json;
    try { c = await j("/api/ai/next?wait=20"); fails = 0; } catch { fails++; await new Promise((r) => setTimeout(r, Math.min(10000, 500 * fails))); continue; }
    if (c.off) { setAiOn(false); break; }
    if (!c.id) continue;
    setBusy(c.name);
    let ans: Json;
    const beat = window.setInterval(() => { void j("/api/ai/beat", { id: c.id }).catch(() => undefined); }, 3000);   // still working
    try { ans = { ok: await runTool(c.name, c.arguments ?? {}) }; }
    catch (e) { ans = { err: (e as Error).message || String(e) }; }
    finally { setBusy(""); window.clearInterval(beat); }
    await j("/api/ai/done", { id: c.id, ...ans }).catch(() => undefined);
  }
};

/** At start-up: the link comes back on when the user left it on. */
export async function initAi() {
  // a page that leaves ends its long poll at once, so no call is handed to a closed window
  addEventListener("pagehide", () => navigator.sendBeacon?.("/api/ai/bye"));
  try {
    const d = await refresh();
    if (d.remembered && !d.on) await setLink(true, true);
    else if (d.on) void pollLoop();
  } catch { /* the engine is not reachable yet: the dialog says so */ }
}

export async function setLink(on: boolean, quiet = false) {
  const d = await j("/api/ai/link", { on });
  setInfo(d); setAiOn(!!d.on);
  if (d.on) void pollLoop(); else loop++;
  if (!quiet) toast({ text: on ? "AI Link is on: your AI assistant can work on the project open here." : "AI Link is off." });
}

// ---- running one tool
const note = (what: string) => toast({ text: `The assistant ${what}. Undo (Ctrl+Z) takes it back.` });
const S = () => store.get();
const docFor = (name: string): Json => {
  const s = S(), needs = info()?.needs?.[name] ?? [];
  const ra = needs.includes("runall") && s.project ? runAllHeld(s.project) : null;
  return { project: s.project, results: needs.includes("results") ? s.results : null, stale: isStale(s), file_path: s.filePath, dirty: s.dirty,
    view: s.project ? viewNow() : null, runall: ra && !ra.outdated ? ra.res : null };
};
const viewNow = () => {
  const s = S(), v = viewOf(s.page), tab = document.querySelector(".pgscroll .kptabs [aria-selected='true']")?.textContent?.trim();
  const names = caseNames(s), cas = s.results?.casings ?? [];
  return { view: v.id, title: viewTitle(v.id), tab: tab || null, file_page: s.backstage, case: names[Math.min(s.caseIdx, names.length - 1)] ?? null,
    casing: cas.length > 1 ? cas[s.casing]?.label ?? s.casing + 1 : null };
};

/** A tool in the engine on the open project; a change lands through the Undo, a project to open goes to a new tab. */
async function exec(name: string, args: Json, extra: Json = {}): Promise<Json> {
  const out = await j("/api/ai/exec", { name, arguments: args, doc: { ...docFor(name), ...extra } });
  if (out.err) throw new Error(out.err);
  if (out.project) { setProject(out.project, true); scheduleRecovery(); if (out.what) note(out.what); }
  const ui = out.ui ?? {};
  if (ui.open) {
    await start(ui.open.project, null, "dashboard", { filePath: ui.open.path ?? null, dirty: !ui.open.path });
    toast({ text: `The assistant ${out.what ?? "opened a project"} (a new tab).` });
  }
  if (ui.import) { showImport(ui.import, args.client ?? ""); open("import"); }
  if (ui.view) open(ui.view);
  if (ui.saved) { store.set({ filePath: ui.saved, dirty: false }); scheduleRecovery(0); toast({ text: `The assistant ${out.what ?? "saved the project"}.`, path: ui.saved }); }
  else if (ui.file) toast({ text: `The assistant ${out.what ?? "wrote a file"}.`, path: ui.file });
  return out.result;
}

const needProject = () => { if (!S().project) throw new Error("No project is open. Ask the user to open one, or use new_project / open_project."); return S().project; };
const until = async (ok: () => boolean, ms: number, what: string) => {
  const t0 = Date.now();
  while (!ok()) { if (Date.now() - t0 > ms) throw new Error(`${what} took too long`); await new Promise((r) => setTimeout(r, 200)); }
};
/** The charts of the view shown, in page order: the chart (components/Plot's handle), its Datum Plot button and its title. */
type Chart = { h: PlotHandle; button: HTMLButtonElement | null; title: string };
const charts = (): Chart[] => [...document.querySelectorAll<HTMLElement>(".pgscroll .plot")].flatMap((el) => {
  const h = PLOTS.get(el);
  if (!h) return [];
  const fig = el.closest("figure.kcfr") as HTMLElement | null, wrap = el.closest(".pchart") as HTMLElement | null;
  const button = (fig?.querySelector(".kdplot") ?? wrap?.querySelector("button[title^='Copy this chart to Datum Plot']")) as HTMLButtonElement | null;
  const box = wrap?.closest(".card, section, .kpanel") as HTMLElement | null;
  const title = fig?.querySelector(".ttl b")?.textContent?.trim() || h.title() || box?.querySelector("h3, h4, header b")?.textContent?.trim() || "";
  return [{ h, button, title }];
});
const chartAt = (n: Json): Chart => {
  const cs = charts(), c = cs[Number(n ?? 0) - 1];
  if (!c) throw new Error(`No chart ${n} on this view (${cs.length} charts; list_charts)`);
  return c;
};
// The chart editor's settings and what each may be (components/Plot.tsx).
const CHART_TEXT = ["title", "xlabel", "ylabel", "y2label"], CHART_BOOL = ["xlog", "ylog", "minor_ticks", "frame_legend"];
const CHART_ENUM: Record<string, string[]> = { legend: ["best", "upper right", "upper left", "lower right", "lower left", "center right", "outside", "below", "none"],
  axis_style: ["prism", "box"], grid: ["none", "major", "both"], palette: ["engineering", "prism", "colorblind", "grayscale"] };
const CHART_NUM: Record<string, [number, number]> = { font_size: [7, 18], line_width: [0.5, 4], marker_size: [2, 14], height_px: [200, 800] };
const MARKS = ["", "o", "s", "D", "^", "v", "P", "X", "*"], DASHES = ["solid", "dash", "dot", "dashdot"];
const chartPatch = (c: Json, nSeries: number): Json => {
  const out: Json = {}, bad = (k: string, what: string) => new Error(`${k}: ${what}`);
  for (const [k, v] of Object.entries(c ?? {})) {
    if (CHART_TEXT.includes(k)) { if (v !== null && typeof v !== "string") throw bad(k, "a text ('' for the default)"); out[k] = v; }
    else if (CHART_BOOL.includes(k)) { if (typeof v !== "boolean") throw bad(k, "true or false"); out[k] = v; }
    else if (k in CHART_ENUM) { if (!CHART_ENUM[k].includes(String(v))) throw bad(k, `one of ${CHART_ENUM[k].join(", ")}`); out[k] = v; }
    else if (k in CHART_NUM) { const [lo, hi] = CHART_NUM[k]; if (typeof v !== "number" || v < lo || v > hi) throw bad(k, `a number from ${lo} to ${hi}`); out[k] = v; }
    else if (k === "dpi") { if (![150, 300, 600, 1200].includes(Number(v))) throw bad(k, "150, 300, 600 or 1200"); out[k] = Number(v); }
    else if (k === "xlim" || k === "ylim") {
      if (v === null) { out[k] = null; continue; }
      if (!Array.isArray(v) || v.length !== 2 || v.some((x) => x !== null && (typeof x !== "number" || !Number.isFinite(x)))) throw bad(k, "[min, max] (numbers, null = automatic)");
      if (v[0] !== null && v[1] !== null && v[0] >= v[1]) throw bad(k, "min below max");
      out[k] = v.every((x) => x === null) ? null : v;
    } else if (k === "series") {
      const ser: Json = {};
      for (const [i, sv] of Object.entries(v as Json ?? {})) {
        const n = Number(i);
        if (!Number.isInteger(n) || n < 1 || n > nSeries) throw bad("series", `numbered from 1 to ${nSeries}`);
        const o: Json = {};
        for (const [sk, x] of Object.entries(sv as Json ?? {})) {
          if (sk === "visible") { if (typeof x !== "boolean") throw bad(`series ${n} visible`, "true or false"); o.visible = x; }
          else if (sk === "name") o.name = String(x ?? "");
          else if (sk === "color") { if (!/^#[0-9a-fA-F]{6}$/.test(String(x))) throw bad(`series ${n} color`, "#rrggbb"); o.color = x; }
          else if (sk === "marker") { if (!MARKS.includes(String(x))) throw bad(`series ${n} marker`, `one of '${MARKS.join("', '")}'`); o.marker = x; }
          else if (sk === "dash") { if (!DASHES.includes(String(x))) throw bad(`series ${n} dash`, DASHES.join(", ")); o.dash = x; }
          else throw bad(`series ${n}`, `no setting '${sk}' (visible, name, color, marker, dash)`);
        }
        ser[n - 1] = o;
      }
      out.series = ser;
    } else throw new Error(`No chart setting '${k}'. Settings: ${[...CHART_TEXT, ...CHART_BOOL, ...Object.keys(CHART_ENUM), ...Object.keys(CHART_NUM), "dpi", "xlim", "ylim", "series"].join(", ")}`);
  }
  return out;
};
const chartInfo = (c: Chart, i: number) => {
  const m = c.h.meta(), d = c.h.data();
  const { series, ...rest } = c.h.opts() ?? {}, base = c.h.base() ?? {};
  const edits = Object.fromEntries(Object.entries(rest).filter(([k, v]) => v !== undefined && JSON.stringify(v) !== JSON.stringify(base[k])));
  return { chart: i + 1, title: c.title || `Chart ${i + 1}`, x: m?.labels?.x ?? null, y: m?.labels?.y ?? null, ...(m?.labels?.y2 ? { y2: m.labels.y2 } : {}),
    x_range: m?.xlim ?? null, y_range: m?.ylim ?? null, x_log: m?.xlog ?? null, y_log: m?.ylog ?? null,
    series: d.map((t: Json, j: number) => ({ series: j + 1, name: m?.series?.[j]?.name ?? t.name ?? `series ${j + 1}`, points: (t.x ?? []).length,
      visible: m?.series?.[j]?.visible ?? true, ...(series?.[j] ? { edits: series[j] } : {}) })),
    edits };
};
const caseIndex = (c: Json) => {
  const names = caseNames(S()), s = String(c ?? "").trim();
  if (/^\d+$/.test(s)) { const i = Number(s) - 1; if (i >= 0 && i < names.length) return i; }
  const i = names.findIndex((n) => n.toLowerCase() === s.toLowerCase());
  if (i < 0) throw new Error(`No case '${s}'. Cases: ${names.join(", ")}`);
  return i;
};
const b64 = (blob: Blob) => new Promise<string>((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(",")[1] ?? ""); r.onerror = () => rej(r.error); r.readAsDataURL(blob); });

async function runTool(name: string, a: Json): Promise<Json> {
  switch (name) {
    case "run": {
      const p0 = needProject();
      if (a.case !== undefined && a.case !== null && a.case !== "") pickCase(caseIndex(a.case));
      const p = S().project;
      if ((a.scope ?? "analysis") === "all_cases") {
        if (!(p?.case_book?.bundles?.length)) throw new Error("Running every case needs a case book (import a datasheet: File › Import).");
        toast({ text: "The assistant is running every case of the case book…" });
        await runAllCases(p);
        const ra = runAllHeld(p);
        if (!ra.res) throw new Error("The run of all cases did not finish (see the All cases view).");
        return exec("_runall_brief", {}, { runall: ra.res });
      }
      if (a.only_if_changed && S().results && !isStale()) return { ran: false, note: "Nothing changed since the last run." };
      toast({ text: `The assistant is running the analysis${a.level === "fast" ? " (fast level)" : ""}…` });
      void p0;
      await run(p, a.level === "fast" ? "fast" : "full");
      if (S().error) throw new Error(S().error);
      return { ran: a.level === "fast" ? "fast" : "full", ...(await exec("get_results_summary", {})) };
    }
    case "cancel_run": { const was = S().running; cancel(); return { cancelled: was }; }
    case "pick_case": {
      needProject();
      if (a.case !== undefined && a.case !== null && a.case !== "") pickCase(caseIndex(a.case));
      if (a.casing) {
        const n = S().results?.casings?.length ?? 1;
        if (a.casing < 1 || a.casing > n) throw new Error(`No casing ${a.casing}: the machine has ${n}`);
        store.set({ casing: a.casing - 1 });
      }
      return viewNow();
    }
    case "get_view": return S().project ? { ...viewNow(), document: S().active, running: S().running } : { open: false, file_page: S().backstage };
    case "open_view": {
      const v = String(a.view ?? "");
      if (v.startsWith("file:")) {
        const k = v.slice(5);
        if (k === "open") throw new Error("Use open_project with the path the user names (the Open dialog needs the user).");
        store.set({ backstage: k });
        return { shown: `File › ${k}` };
      }
      if (!VIEWS.some((x) => x.id === v)) throw new Error(`No view '${v}'. Views: ${VIEWS.map((x) => x.id).join(", ")}`);
      needProject();
      open(v);
      if (a.tab) {
        const want = String(a.tab).toLowerCase();
        let tabs: HTMLElement[] = [];
        await until(() => (tabs = [...document.querySelectorAll<HTMLElement>(".pgscroll .kptabs [role='tab'], .pgscroll .kptabs button")]).length > 0, 8000, "Opening the view").catch(() => undefined);
        const t = tabs.find((x) => (x.textContent ?? "").trim().toLowerCase() === want) ?? tabs.find((x) => (x.textContent ?? "").toLowerCase().includes(want));
        if (!t) throw new Error(`The view has no tab '${a.tab}'. Tabs: ${tabs.map((x) => (x.textContent ?? "").trim()).join(", ") || "none"}`);
        t.click();
      }
      return { shown: viewTitle(v), ...viewNow() };
    }
    case "list_documents": return { documents: docList().map((d) => ({ id: d.id, name: d.project?.name ?? "(empty tab)", file: d.filePath, unsaved_changes: d.dirty, active: d.id === S().active })) };
    case "switch_document": {
      if (!docList().some((d) => d.id === a.id)) throw new Error("No such document; see list_documents");
      switchDoc(String(a.id)); return { active: a.id, name: S().project?.name ?? null };
    }
    case "list_charts": return { view: viewNow().title, charts: charts().map(chartInfo),
      note: charts().length ? "Units are in the axis titles." : "No charts on this view (open_view another one, or run first)." };
    case "edit_chart": {
      const c = chartAt(a.chart), before = chartInfo(c, Number(a.chart) - 1).edits;
      const patch = a.reset ? null : chartPatch(a.changes ?? {}, c.h.data().length);
      if (patch && !Object.keys(patch).length) throw new Error("changes is needed (or reset)");
      c.h.edit(patch);
      await until(() => c.h.drawn(), 15000, "Drawing the chart").catch(() => undefined);
      await new Promise((r) => setTimeout(r, 400));
      toast({ text: `The assistant ${a.reset ? "reset" : "edited"} the chart “${c.title || `Chart ${a.chart}`}”${a.reset ? "" : " (its editor's Reset this chart takes it back)"}.` });
      return { chart: Number(a.chart), title: c.title, before, after: chartInfo(chartAt(a.chart), Number(a.chart) - 1).edits };
    }
    case "export_chart": {
      const c = chartAt(a.chart), fmt = String(a.format ?? "");
      if (!["png", "svg", "pdf", "csv"].includes(fmt)) throw new Error("format is png, svg, pdf or csv");
      const f = await c.h.file(fmt);
      const name = (c.title || f.name.replace(/\.[a-z]+$/, "")).replace(/[^\w .()-]+/g, "_");
      return exec("_write", { b64: await b64(f.blob), name, ext: `.${fmt}`, path: a.path, overwrite: !!a.overwrite });
    }
    case "send_chart_to_datum_plot": {
      const c = chartAt(a.chart);
      if (!c.button) throw new Error("This chart has no Datum Plot button");
      let got: Json = null;
      const off = onToast((t) => { got = t; });
      try { c.button.click(); await until(() => !!got, 30000, "Datum Plot"); } finally { off(); }
      if (got!.error) throw new Error(got!.text);
      return { chart: c.title, note: got!.text, file: got!.path ?? null };
    }
    case "print_pdf": {
      needProject();
      const before = S().backstage;
      aiPrint.scope(a.scope === "project" ? "project" : "view");
      store.set({ backstage: "print" });
      try {
        await until(() => aiPrint.ready(), a.scope === "project" ? 300000 : 120000, "Laying out the printout");
        const sh = aiPrint.sheets();
        if (!sh) throw new Error("The print preview is empty");
        const r = await fetch("/api/print/pdf", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(sh) });
        if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? r.statusText);
        return await exec("_write", { b64: await b64(await r.blob()), name: sh.name, ext: ".pdf", path: a.path, overwrite: !!a.overwrite });
      } finally { aiPrint.scope("view"); store.set({ backstage: before }); }
    }
    case "undo": {
      if (!S().undo.length) throw new Error("Nothing to undo");
      undo(); toast({ text: "The assistant undid the last change (Redo: Ctrl+Y)." }); return { undone: true, undo_left: S().undo.length };
    }
    case "redo": {
      if (!S().redo.length) throw new Error("Nothing to redo");
      redo(); toast({ text: "The assistant redid a change." }); return { redone: true, redo_left: S().redo.length };
    }
    default: return exec(name, a);
  }
}

// ---- the dialog: Tools › AI Link
const EXAMPLES = [
  "Which checks fail or need attention, and why?",
  "Raise the maximum tip speed to 310 m/s, run it and tell me what changed.",
  "Explain how the polytropic head of the rated case was calculated.",
  "Compare our results with the vendor's for every case and draft questions for the vendor.",
  "What happens to the rotor stability if the bearing span is 5 % longer?",
  "Run the 3D FEA of every impeller and tell me which criterion is closest to its limit.",
  "Read the datasheet C:\\Projects\\offer.pdf and show me what you found before using it.",
  "Export the calculation report as PDF.",
];
const copy = async (t: string) => { try { await navigator.clipboard.writeText(t); toast({ text: "Copied." }); } catch { toast({ text: "Copy did not work here: select the text and copy it.", error: true }); } };

export const aiLinkDialog = () => {
  void refresh().catch(() => undefined);
  openDialog(() => {
    const [msg, setMsg] = createSignal<{ t: string; path?: string; err?: boolean } | null>(null);
    const act = async (f: () => Promise<Json>, ok: (d: Json) => string) => {
      try { const d = await f(); setMsg({ t: ok(d), path: d?.path }); await refresh(); } catch (e) { setMsg({ t: (e as Error).message, err: true }); }
    };
    const I = () => info();
    return (
      <Dialog title="AI Link" wide testid="ailink-dlg">
        <div class="aild">
          <p class="lead">Your own AI assistant works on the project open in this window: it reads inputs, cases and results, explains
            checks, changes inputs and runs the analysis. It connects to <b>Claude Desktop</b> (or Claude Code) through MCP, the Model Context Protocol.</p>
          <ol class="steps">
            <li data-testid="ai-step1"><b>Switch the link on</b>
              <div class="row"><button class={`fb ${aiOn() ? "" : "pri"}`} data-testid="ai-toggle" onClick={() => act(async () => { await setLink(!aiOn()); return {}; }, () => (aiOn() ? "The link is on." : "The link is off."))}>
                {aiOn() ? "Switch off" : "Switch on"}</button>
                <span class={`aist ${aiOn() ? "on" : ""}`} data-testid="ai-state">{aiOn() ? `On · ${I()?.tools ?? "–"} tools${busy() ? ` · working: ${busy()}` : ""}` : "Off · nothing listens"}</span></div>
              <small>Only programs on this computer can reach it, with a key that changes each time. It stays on when CentriForge restarts until you switch it off.</small></li>
            <li data-testid="ai-step2"><b>Add CentriForge to Claude Desktop</b> (once)
              <div class="row">
                <button class="fb pri" data-testid="ai-ext" disabled={!I()?.extension} title={I()?.extension ? "" : "Made by the installed CentriForge"}
                  onClick={() => act(() => j("/api/ai/extension", {}), (d) => { bridge()?.reveal(d.path); return "Saved. Drag CentriForge.mcpb onto Claude Desktop › Settings › Extensions and click Install."; })}>
                  Add to Claude Desktop</button>
                <button class="fb" data-testid="ai-config" onClick={() => act(() => j("/api/ai/setup-claude", {}), () => "Added to Claude Desktop's settings. Restart Claude Desktop.")}>
                  Add to Claude Desktop's settings file</button>
                <Show when={I()?.claude_set}><span class="aist on">Claude Desktop's settings name CentriForge</span></Show></div>
              <small>The button saves <code>CentriForge.mcpb</code> to Downloads: drag it onto Claude Desktop (Settings › Extensions) and click Install.
                Claude Desktop lists the tools that only read in their own group. The second button edits Claude Desktop's settings file instead
                (a .bak copy is kept){I()?.claude_config ? `: ${I()!.claude_config}` : ""}.</small>
              <details><summary>The settings text, to add by hand</summary><pre class="code" data-testid="ai-snippet">{I()?.snippet ?? ""}</pre>
                <button class="fb sm" onClick={() => copy(I()?.snippet ?? "")}>Copy</button></details>
              <div class="cc"><span>Claude Code:</span><code data-testid="ai-code-line">{I()?.code_line ?? ""}</code><button class="fb sm" onClick={() => copy(I()?.code_line ?? "")}>Copy</button></div></li>
            <li data-testid="ai-step3"><b>Ask</b> in Claude, for example:
              <ul class="ex"><For each={EXAMPLES}>{(e) => <li>“{e}”</li>}</For></ul>
              <small>Every change shows at once and is one Undo step here; a note says what the assistant did. Nothing is saved unless you ask.</small></li>
          </ol>
          <Show when={msg()}>{(m) => <p class={`aimsg ${m().err ? "err" : ""}`} role="status" data-testid="ai-msg">{m().t}<Show when={m().path}><br /><span class="mono">{m().path}</span></Show></p>}</Show>
          <details class="file"><summary>Without the window: a project file for Claude Code</summary>
            <p>The same tools on a <code>.cfproj</code> file, without this window ({I()?.file_tools ?? "–"} tools). Nothing is written to the file until the assistant saves it, when you ask.</p>
            <div class="cc"><code data-testid="ai-file-line">{I()?.file_line ?? ""}</code><button class="fb sm" onClick={() => copy(I()?.file_line ?? "")}>Copy</button></div></details>
        </div>
      </Dialog>
    );
  });
};

/** The status bar mark: "AI Link" while the link is on (working: the tool running now). */
export const AiMark = () => (
  <Show when={aiOn()}>
    <span class="sep" /><button class="aimark" classList={{ busy: !!busy() }} data-testid="ai-mark" title="AI Link is on: your AI assistant can work on the open project. Click for the AI Link dialog." onClick={aiLinkDialog}>
      <Icon n="ai" />AI Link{busy() ? ` · ${busy().replace(/_/g, " ")}` : " is on"}</button>
  </Show>
);
