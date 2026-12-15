/** @jsxImportSource solid-js */
// 0.7.0: the CentriForge window, the Datum way (FAMILY §6, Datum Plan's main.tsx): title bar, ribbon, document tabs,
// view bar with status dots, the page (a React island until the pages are ported), status bar, File page and Tell Me.
import { For, Show, createMemo, createSignal, onCleanup, onMount } from "solid-js";
import { pageTab } from "../pages/common";
import { cancel, init, open, run, setZoom, store } from "../store";
import { Backstage } from "./backstage";
import { CMDS, backstage, setTellMe, tellMe, toggleRibbon, viewTitle } from "./cmds";
import { helpCard } from "./helpui";
import { ReactPage } from "./ReactPage";
import { Ribbon, TitleBar } from "./ribbon";
import { D, S, dotWord, machineWord, viewDot } from "./state";
import { TellMe } from "./tellme";
import { DialogHost, Help, Icon, Menu, Toasts, closeDialog, dialogOpen } from "./ui";
import { GROUP_NAMES, VIEWS, viewOf } from "./views";

const DocTabs = () => (
  <div class="plantabs" data-testid="doctabs">
    <Show when={S().project} fallback={<div class="plantab none">No project open</div>}>
      <div class="plantab on" title={`Rev ${S().project.revision ?? 0}${S().filePath ? ` · ${S().filePath}` : S().savedId ? ` · saved #${S().savedId}` : " · not saved yet"}`}>
        <Icon n="v-map" /><span class="nm">{S().project.name}</span><Show when={S().dirty}><i class="dot" title="Unsaved changes">●</i></Show>
      </div>
    </Show>
  </div>
);

const SideBar = () => {
  const groups = createMemo(() => VIEWS.reduce<string[]>((a, v) => (a.includes(v.group) ? a : [...a, v.group]), []));
  return (
    <nav class="side" aria-label="Views" data-testid="viewbar">
      <For each={groups()}>{(g, gi) => <>
        <Show when={gi() > 0}><hr /></Show>
        <For each={VIEWS.filter((v) => v.group === g)}>{(v) => {
          const d = () => viewDot(v.id);
          return (
            <button classList={{ on: S().page === v.id && !S().backstage }} data-view={v.id} disabled={!S().project} title={`${viewTitle(v.id)} · ${dotWord(d())}`} onClick={() => open(v.id)}>
              <Icon n={v.icon} /><span>{v.label}</span><i class={`sd ${d()}`} />
            </button>);
        }}</For>
      </>}</For>
    </nav>
  );
};

const STEPS: [string, string, string][] = [["Project", "project", "Title, client and description, driver and the design limits"], ["Machine type", "drawings:inputs", "Between bearings, overhung or integrally geared (Drawings › Inputs)"],
  ["Datasheet", "import", "Import the client datasheet, or enter by hand"], ["Gas", "gas", "Composition and property model"], ["Cases", "cases", "The operating cases (case book)"],
  ["Train", "torsional", "Driver, gear and couplings"], ["Standards", "project", "API 617 criteria and the checks"], ["Finish", "finish", "Run everything and open the dashboard"]];
/** Setup (0.7.0): the Design basis page with the set-up steps on the right; each step opens the page that holds it. */
const SetupSteps = () => {
  const done = (i: number) => {
    const p = S().project, r = S().results;
    return [!!p?.name, !!r?.geometry, (p?.case_book?.bundles?.length ?? 0) > 0, Object.keys(p?.gas?.components ?? {}).length > 0,
      (p?.cases?.length ?? 0) > 0 || (p?.case_book?.bundles?.length ?? 0) > 0, !!r, !!r, !!r && !D.stale()][i];
  };
  const go = async (t: string) => {
    if (t === "finish") { open("dashboard"); if (S().project && (!S().results || D.stale())) await run(S().project); return; }
    const [page, tabName] = t.split(":");
    if (tabName) pageTab.next = tabName;
    open(page);
  };
  return (
    <aside class="setup" data-testid="setup-steps">
      <header><Icon n="v-setup" />Setup<span class="sm">8 steps</span><Help k="setup" open={helpCard} /></header>
      <ol class="ssteps"><For each={STEPS}>{([l, t, d], i) => (
        <li classList={{ done: done(i()) }}><button onClick={() => go(t)}><b>{i() + 1} · {l}</b><span>{d}</span></button></li>)}</For></ol>
      <p class="muted small sfoot">Each step can be skipped. The full step panel comes in 0.7.2.</p>
    </aside>
  );
};

const StatusBar = () => {
  const [now, setNow] = createSignal(Date.now());
  const t = setInterval(() => { if (S().running) setNow(Date.now()); }, 500);
  onCleanup(() => clearInterval(t));
  const n = () => D.total();
  const casings = () => S().results?.casings?.length ?? 0;
  const edition = () => String(S().project?.criteria?.edition ?? "API 617").split(" - ")[0].replace(/\s*\(\d{4}\)$/, "");
  return (
    <footer class="sbar" data-testid="statusbar">
      <Show when={S().running} fallback={<span>Ready</span>}>
        <span class="runp">Running… {Math.max(0, Math.round((now() - S().started) / 1000))} s<button class="fb sm" onClick={cancel}>Cancel</button></span></Show>
      <Show when={S().project}>
        <span class="sep" /><span>{machineWord(S().project)} · {casings() || 1} casing{casings() > 1 ? "s" : ""} · {D.names().length} case{D.names().length === 1 ? "" : "s"}</span>
        <span class="sep" />
        <Show when={S().results} fallback={<span class="muted">Not run yet</span>}>
          <button class="chk" classList={{ okc: !n().fail, badc: !!n().fail }} onClick={() => open("verify")} title="Open the verification checklist">{n().pass}/{n().total} checks pass</button>
          <Show when={D.stale()}><button class="stl" onClick={() => CMDS.runall.run()} title="Inputs changed since the last run: Run all (F9)">Inputs changed · Run all</button></Show>
        </Show>
        <span class="sep" /><span>{edition()}</span><span class="sep" /><span>{S().project?.datasheet?.units ?? "SI"}</span>
      </Show>
      <span class="grow" />
      <span class="zoom"><button title="Zoom out" onClick={() => setZoom(S().zoom - 10)}><Icon n="zoom" /></button>
        <input type="range" min="50" max="200" step="10" aria-label="Zoom" value={S().zoom} onInput={(e) => setZoom(Number(e.currentTarget.value))} />
        <button class="zv" title="Zoom 100 %" onClick={() => setZoom(100)}>{S().zoom} %</button></span>
    </footer>
  );
};

const Work = () => {
  const v = () => viewOf(S().page);
  const key = () => (S().project && S().schema ? `view:${v().id}:${v().page}` : "");
  return (
    <div class="work">
      <SideBar />
      <main class="pgscroll">
        <div class="ptitle"><span class="crumb">{GROUP_NAMES[v().group]} › {viewTitle(v().id)}</span><Help k={v().id} open={helpCard} title={`What is ${viewTitle(v().id)}?`} /></div>
        <Show when={S().error}><div class="ferr" role="alert">{S().error}<button class="x" aria-label="Dismiss" onClick={() => store.set({ error: "" })}>×</button></div></Show>
        <Show when={key()} keyed fallback={<p class="muted pad">{S().project ? "Loading…" : "Start or open a project (File › Home)."}</p>}>{(k) =>
          <div class="pgrow" classList={{ withsetup: v().id === "setup" }}>
            <div class="content" style={{ zoom: S().zoom / 100 }}><ReactPage id={k} tab={v().tab} /></div>
            <Show when={v().id === "setup"}><SetupSteps /></Show>
          </div>}</Show>
      </main>
    </div>
  );
};

const keys = (e: KeyboardEvent) => {
  const ctrl = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
  const run_ = (c: string) => { e.preventDefault(); CMDS[c].run(); };
  if ((ctrl && k === "k") || (e.altKey && k === "q")) { e.preventDefault(); setTellMe(true); }
  else if (ctrl && k === "s") run_(e.shiftKey ? "saveas" : "save");
  else if (ctrl && k === "o") run_("open");
  else if (ctrl && k === "n") run_("new");
  else if (ctrl && k === "p") run_("print");
  else if (ctrl && (k === "=" || k === "+")) run_("zoom-in");
  else if (ctrl && k === "-") run_("zoom-out");
  else if (e.key === "F1" && ctrl) { e.preventDefault(); toggleRibbon(); }
  else if (e.key === "F1") run_("theory");
  else if (e.key === "F9") run_("runall");
  else if (e.altKey && k === "f") { e.preventDefault(); backstage("home"); }
  else if (e.key === "Escape" && !tellMe() && !dialogOpen() && store.get().backstage && store.get().project && !document.querySelector(".modal-bg")) backstage(null);
};

export const Shell = () => {
  init();
  onMount(() => document.addEventListener("keydown", keys));
  onCleanup(() => { document.removeEventListener("keydown", keys); closeDialog(); });
  return (
    <div class="cfw">
      <TitleBar /><Ribbon /><DocTabs /><Work /><StatusBar />
      <Show when={S().backstage}><Backstage /></Show>
      <TellMe /><DialogHost /><Menu /><Toasts />
      <ReactPage id="overlay" class="overlay-island" />
    </div>
  );
};
