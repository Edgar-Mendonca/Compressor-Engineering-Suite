/** @jsxImportSource solid-js */
// 0.7.2: the Help panel at the right of the work area: Getting started (a first project with the export gas example, step by
// step, each step with a button that does it) and the Glossary (terms and symbols, searchable; Tell Me and the help cards link here).
import { For, Show, createEffect, createMemo, createSignal } from "solid-js";
import { fileSave, open, openExample, run, store } from "../store";
import { GETTING_STARTED, GLOSSARY, type GsStep } from "./help";
import { S } from "./state";
import { Icon } from "./ui";
import { viewTitle } from "./viewtitle";

export type HelpTab = "gs" | "gl";
const [panel, setPanel] = createSignal<{ tab: HelpTab; q: string } | null>(null);
export const helpPanel = panel;
/** Open the panel on Getting started, or on the Glossary searched for `q`. */
export const openHelpPanel = (tab: HelpTab, q = "") => setPanel({ tab, q });
export const closeHelpPanel = () => setPanel(null);

// views opened while the panel lists them (ticks the "open the view" steps)
const [seen, setSeen] = createSignal<Set<string>>(new Set());
createEffect(() => { const pg = S().page; if (S().project && !S().backstage && !seen().has(pg)) setSeen(new Set([...seen(), pg])); });

const done = (s: GsStep) => {
  const st = S();
  if (s.act === "example") return !!st.project;
  if (s.act === "run") return !!st.results;
  if (s.act === "save") return !!st.project && !!st.filePath && !st.dirty;
  return !!s.view && seen().has(s.view);
};
const act = async (s: GsStep) => {
  if (s.act === "example") { if (!S().project || S().project.name !== "Example export gas compressor") await openExample("export_gas"); else open("dashboard"); }
  else if (s.act === "run") { if (S().project) await run(S().project); else await openExample("export_gas"); }
  else if (s.act === "save") { if (S().project) await fileSave(false); }
  else if (s.view && S().project) open(s.view);
  else store.set({ backstage: "home" });
};

const GettingStarted = () => (
  <ol class="gsl" data-testid="gs-steps"><For each={GETTING_STARTED}>{(s, i) => (
    <li classList={{ done: done(s) }}>
      <span class="gn">{done(s) ? "✓" : i() + 1}</span>
      <div><b>{s.t}</b><p>{s.text}</p>
        <button class="lnk" onClick={() => act(s)} disabled={(s.act === "view" || s.act === "save") && !S().project}>{s.label} ›</button></div>
    </li>)}</For></ol>
);

const Glossary = (p: { q: string; setQ: (q: string) => void }) => {
  const list = createMemo(() => {
    const q = p.q.trim().toLowerCase();
    return q ? GLOSSARY.filter((t) => `${t.sym} ${t.name} ${t.unit} ${t.def}`.toLowerCase().includes(q)) : GLOSSARY;
  });
  let input!: HTMLInputElement;
  createEffect(() => { panel(); setTimeout(() => input?.focus()); });
  return <>
    <div class="glq"><Icon n="search" /><input ref={input} placeholder="Search terms, symbols, units" aria-label="Search the glossary" value={p.q}
      onInput={(e) => p.setQ(e.currentTarget.value)} />
      <Show when={p.q}><button class="x" aria-label="Clear" onClick={() => p.setQ("")}>×</button></Show></div>
    <p class="glc">{list().length} of {GLOSSARY.length} terms</p>
    <dl class="gll" data-testid="glossary"><For each={list()} fallback={<p class="muted">No term matches “{p.q}”.</p>}>{(t) => <>
      <dt><span class="sym">{t.sym}</span><b>{t.name}</b><Show when={t.unit}><span class="un">{t.unit}</span></Show></dt>
      <dd>{t.def}<Show when={t.view && S().project}> <button class="lnk" onClick={() => open(t.view!)}>{viewTitle(t.view!)} ›</button></Show></dd></>}</For></dl>
  </>;
};

export const HelpPanel = () => (
  <Show when={panel()}>{(pn) => (
    <aside class="hpanel" data-testid="helppanel" aria-label="Help">
      <header>
        <button classList={{ on: pn().tab === "gs" }} data-hp="gs" onClick={() => setPanel({ ...pn(), tab: "gs" })}>Getting started</button>
        <button classList={{ on: pn().tab === "gl" }} data-hp="gl" onClick={() => setPanel({ ...pn(), tab: "gl" })}>Glossary</button>
        <span class="grow" /><button class="x" aria-label="Close help" title="Close" onClick={closeHelpPanel}>×</button>
      </header>
      <div class="hbody">
        <Show when={pn().tab === "gs"} fallback={<Glossary q={pn().q} setQ={(q) => setPanel({ ...pn(), q })} />}>
          <p class="glc">Your first project with the export gas example, in eight short steps. Each button does the step for you.</p>
          <GettingStarted /></Show>
      </div>
    </aside>)}</Show>
);
