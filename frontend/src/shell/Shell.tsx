/** @jsxImportSource solid-js */
// 0.7.0: the CentriForge window, the Datum way (FAMILY §6, Datum Plan's main.tsx): title bar, ribbon, document tabs,
// view bar with status dots, the page (a React island until the pages are ported), status bar, File page and Tell Me.
// 0.7.2: document tabs (doctabs.tsx), crash recovery and the Setup step panel (setup.tsx).
import { For, Show, createMemo, createSignal, onCleanup, onMount } from "solid-js";
import { cancel, init, open, setZoom, store } from "../store";
import { DocTabs, RecoveryPrompt } from "./doctabs";
import { SetupPanel } from "./setup";
import { HelpPanel } from "./helppanel";
import { Backstage } from "./backstage";
import { CMDS, backstage, setTellMe, tellMe, toggleRibbon, viewTitle } from "./cmds";
import { helpCard } from "./helpui";
import { ReactPage } from "./ReactPage";
import { Ribbon, TitleBar } from "./ribbon";
import { D, S, dotWord, machineWord, viewDot } from "./state";
import { TellMe } from "./tellme";
import { DialogHost, Help, Icon, Menu, Toasts, closeDialog, dialogOpen } from "./ui";
import { AiMark, initAi } from "./ai";
import { GROUP_NAMES, VIEWS, viewOf } from "./views";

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
        <span class="runp">Running… {Math.max(0, Math.round((now() - S().started) / 1000))} s{S().stage ? ` · ${S().stage}` : ""}<button class="fb sm" onClick={cancel}>Cancel</button></span></Show>
      <Show when={S().project}>
        <span class="sep" /><span>{machineWord(S().project)} · {casings() || 1} casing{casings() > 1 ? "s" : ""} · {D.names().length} case{D.names().length === 1 ? "" : "s"}</span>
        <span class="sep" />
        <Show when={S().results} fallback={<span class="muted">Not run yet</span>}>
          <button class="chk" classList={{ okc: !n().fail, badc: !!n().fail }} onClick={() => open("verify")} title="Open the verification checklist">{n().fail ? `${n().fail} fail · ` : ""}{n().pass}/{n().total} checks pass</button>
          <Show when={S().results?.level === "fast"}><button class="stl" onClick={() => open("verify")}
            title="A fast run skips the detailed lateral cases, the impeller FEA, CFD-lite and the complete map: run the full analysis before relying on the result">Fast run · incomplete</button></Show>
          <Show when={D.stale()}><button class="stl" onClick={() => CMDS.runall.run()} title="Inputs changed since the last run: Run all (F9)">Inputs changed · Run all</button></Show>
        </Show>
        <span class="sep" /><span>{edition()}</span><span class="sep" /><span>{S().project?.datasheet?.units ?? "SI"}</span>
      </Show>
      <AiMark />
      <span class="grow" />
      <span class="zoom"><button title="Zoom out" onClick={() => setZoom(S().zoom - 10)}><Icon n="zoom" /></button>
        <input type="range" min="50" max="200" step="10" aria-label="Zoom" value={S().zoom} onInput={(e) => setZoom(Number(e.currentTarget.value))} />
        <button class="zv" title="Zoom 100 %" onClick={() => setZoom(100)}>{S().zoom} %</button></span>
    </footer>
  );
};

const Work = () => {
  const v = () => viewOf(S().page);
  const key = () => (S().project && S().schema ? `view:${v().id}:${v().page}:${S().active}` : "");
  return (
    <div class="work">
      <SideBar />
      <main class="pgscroll">
        <div class="ptitle"><span class="crumb">{GROUP_NAMES[v().group]} › {viewTitle(v().id)}</span><Help k={v().id} open={helpCard} title={`What is ${viewTitle(v().id)}?`} /></div>
        <Show when={S().error}><div class="ferr" role="alert">{S().error}<button class="x" aria-label="Dismiss" onClick={() => store.set({ error: "" })}>×</button></div></Show>
        <Show when={key()} keyed fallback={<p class="muted pad">{S().project ? "Loading…" : "Start or open a project (File › Home)."}</p>}>{(k) =>
          <Show when={v().id === "setup"} fallback={<div class="pgrow"><div class="content" style={{ zoom: S().zoom / 100 }}><ReactPage id={k} tab={v().tab} /></div></div>}>
            <SetupPanel /></Show>}</Show>
      </main>
      <HelpPanel />
    </div>
  );
};

const keys = (e: KeyboardEvent) => {
  const ctrl = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
  const run_ = (c: string) => { e.preventDefault(); CMDS[c].run(); };
  if ((ctrl && k === "k") || (e.altKey && k === "q")) { e.preventDefault(); setTellMe(true); }
  else if (ctrl && k === "s") run_(e.shiftKey ? "saveas" : "save");
  else if (ctrl && k === "o") run_("open");
  else if (ctrl && (k === "z" || k === "y") && !(e.target as HTMLElement)?.closest?.("input, textarea, select, [contenteditable]")) run_(k === "y" || e.shiftKey ? "redo" : "undo");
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
  onMount(() => { document.addEventListener("keydown", keys); void initAi(); });
  onCleanup(() => { document.removeEventListener("keydown", keys); closeDialog(); });
  return (
    <div class="cfw">
      <TitleBar /><Ribbon /><DocTabs /><Work /><StatusBar />
      <Show when={S().backstage}><Backstage /></Show>
      <TellMe /><RecoveryPrompt /><DialogHost /><Menu /><Toasts />
      <ReactPage id="overlay" class="overlay-island" />
    </div>
  );
};
