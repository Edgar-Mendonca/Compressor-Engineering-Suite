/** @jsxImportSource solid-js */
// Title bar, quick access, Tell Me box and the ribbon (after Datum Plan's ribbon.tsx). Every button runs a command of cmds.ts.
import { For, Show, createSignal, type JSX } from "solid-js";
import type { Json } from "../api";
import { applyScope, hasBook, pickCase, setAutosave, setProject, setTheme, store, THEMES } from "../store";
import { CMDS, backstage, ribbonMin, setTab, setTellMe, tab, toggleRibbon } from "./cmds";
import { aiOn } from "./ai";
import { D, S } from "./state";
import { helpCard } from "./helpui";
import { Help, Icon, openMenu, type Item } from "./ui";

// Collapsed ribbon (Ctrl+F1): a tab click shows it over the page until a command runs or the user clicks elsewhere.
const [peek, setPeek] = createSignal(false);
document.addEventListener("mousedown", (e) => { if (peek() && !(e.target as Element).closest?.(".ribbon, .tabs, .menu")) setPeek(false); }, true);
const tip = (t: string | undefined, l: string, keys?: string) => (t ?? l) + (keys && !(t ?? "").includes(keys) ? ` (${keys})` : "");

/** A ribbon button running command `c` (label and icon from the registry unless given). `dd` adds a menu. */
const B = (p: { c: string; l?: string; i?: string; big?: boolean; on?: boolean; off?: boolean; dd?: () => Item[]; title?: string; extra?: JSX.Element }) => {
  const c = CMDS[p.c];
  const l = () => p.l ?? c.label, i = () => p.i ?? c.icon;
  return p.big && p.dd ? (
    <div class="splitbig" classList={{ on: p.on }}>
      <button class="rb tp" disabled={p.off} data-cmd={p.c} title={tip(p.title ?? c.title, l(), c.keys)} onClick={() => c.run()}><Icon n={i()} /></button>
      <button class="rb bot" disabled={p.off} title={`${l()}: more`} onClick={(e) => openMenu(e, p.dd!())}><span>{l()}</span><b class="car">▾</b></button>
    </div>
  ) : (
    <button class="rb" classList={{ big: p.big, on: p.on }} disabled={p.off} data-cmd={p.c} title={tip(p.title ?? c.title, l(), c.keys)} onClick={() => c.run()}>
      <Icon n={i()} /><span>{l()}</span>{p.extra}
    </button>
  );
};
/** A menu button (no command of its own). */
const M = (p: { l: string; i: string; big?: boolean; items: () => Item[]; title?: string }) => (
  <button class="rb" classList={{ big: p.big }} title={p.title ?? p.l} onClick={(e) => openMenu(e, p.items())}><Icon n={p.i} /><span>{p.l}</span><b class="car">▾</b></button>
);
const item = (c: string, l?: string, on?: boolean): Exclude<Item, "-"> => ({ label: l ?? CMDS[c].label, icon: on === undefined ? CMDS[c].icon : undefined, on, keys: CMDS[c].keys, run: () => CMDS[c].run() });

/** A ribbon group: its commands, the caption with a ?, and (narrow window) folded into one button. */
const G = (p: { l: string; h: string; children: JSX.Element }) => {
  let g!: HTMLDivElement;
  const open = (e: MouseEvent) => {
    const was = g.classList.contains("open");
    document.querySelectorAll(".ribbon .grp.open").forEach((x) => x.classList.remove("open"));
    if (was) return;
    const r = (e.currentTarget as HTMLElement).getBoundingClientRect(), items = g.querySelector<HTMLElement>(".items")!;
    g.classList.add("open");
    items.style.left = `${Math.max(4, Math.min(r.left, innerWidth - items.offsetWidth - 8))}px`;
    items.style.top = `${r.bottom + 2}px`;
    const close = (ev: MouseEvent) => { if (!items.contains(ev.target as Node) && ev.target !== e.currentTarget) { g.classList.remove("open"); removeEventListener("mousedown", close, true); } };
    addEventListener("mousedown", close, true);
  };
  const ran = (e: MouseEvent) => { if (g.classList.contains("open") && (e.target as Element).closest("button")) setTimeout(() => g.classList.remove("open"), 0); };
  return <div class="grp" ref={g} data-group={p.l}><div class="items" onClick={ran}>{p.children}</div>
    <button class="gfold" title={p.l} onClick={open}><span>{p.l}</span> ▾</button><div class="cap">{p.l}<Help k={p.h} open={helpCard} title={`What is ${p.l}?`} /></div></div>;
};
const St = (p: { children: JSX.Element }) => <div class="stack">{p.children}</div>;

// ---- shared groups
const RunGroup = () => {
  const fails = () => D.total().fail;
  return (
    <G l="Run" h="g-run">
      <B c="runall" big dd={() => [item("runall"), item("runstage"), item("rerun"), "-", { ...item("cancel"), off: !S().running }]} />
      <St><B c="runstage" />
        <B c="checks" l="Checks" extra={<Show when={D.results()}><b class="cnt" classList={{ ok: !fails() }}>{fails() ? `${fails()} ✗` : "✓"}</b></Show>} />
        <B c="rerun" /></St>
    </G>
  );
};

/** Bundle › Section › Case (the scope switcher of 0.6.2) and the casing of a multi-casing machine. */
const CaseGroup = () => {
  const [busy, setBusy] = createSignal(false);
  const book = () => S().project?.case_book;
  const on = () => !!book()?.bundle_analysis;
  const bi = () => Math.min(book()?.active_bundle ?? 0, (book()?.bundles?.length ?? 1) - 1);
  const b = () => book()?.bundles?.[bi()];
  const si = () => Math.min(book()?.active_section ?? 0, (b()?.section_names?.length ?? 1) - 1);
  const apply = async (nb: number, ns: number) => {
    setBusy(true);
    try { await applyScope(nb, ns); } catch (e) { store.set({ error: `Not applied: ${(e as Error).message}` }); } finally { setBusy(false); }
  };
  const casings = () => (S().results?.casings ?? []) as Json[];
  return (
    <G l="Case" h="g-case">
      <div class="rsel" data-testid="scope">
        <Show when={hasBook(S())}>
          <label><span>Bundle</span><select aria-label="Bundle" disabled={busy()} value={on() ? String(bi()) : ""} onChange={(e) => apply(Number(e.currentTarget.value), 0)}>
            <Show when={!on()}><option value="" disabled>Pick…</option></Show>
            <For each={book().bundles as Json[]}>{(x, i) => <option value={String(i())}>{x.name}</option>}</For></select></label>
          <label><span>Section</span><select aria-label="Section" disabled={busy() || !on()} value={on() ? String(si()) : ""} onChange={(e) => apply(bi(), Number(e.currentTarget.value))}>
            <Show when={!on()}><option value="" disabled>–</option></Show>
            <For each={(b()?.section_names ?? []) as string[]}>{(n, i) => <option value={String(i())}>{n}</option>}</For></select></label>
        </Show>
        <label><span>Case</span><select aria-label="Operating case" disabled={busy() || !D.names().length} value={String(Math.min(S().caseIdx, Math.max(0, D.names().length - 1)))}
          onChange={(e) => pickCase(Number(e.currentTarget.value))}>
          <For each={D.names()} fallback={<option value="0">–</option>}>{(n, i) => <option value={String(i())}>{n}</option>}</For></select></label>
        <Show when={casings().length > 1}>
          <label><span>{casings()[0]?.pinion ? "Pinion" : "Casing"}</span><select aria-label="Casing" value={String(S().casing)} onChange={(e) => store.set({ casing: Number(e.currentTarget.value) })}>
            <For each={casings()}>{(k, i) => <option value={String(i())}>{k.label ?? `Casing ${i() + 1}`}</option>}</For></select></label>
        </Show>
      </div>
    </G>
  );
};

const V = (p: { v: string; l?: string; big?: boolean }) => <B c={`view:${p.v}`} l={p.l} big={p.big} on={S().page === p.v && !S().backstage} />;
const cbItems = (): Item[] => [item("x-cb-docx", "Word (.docx)"), item("x-cb-pdf", "PDF"), item("x-cb-xlsx", "Excel (.xlsx)")];

const TABS: [string, string][] = [["home", "Home"], ["aero", "Aero"], ["mech", "Mechanical"], ["dyn", "Dynamics"], ["aux", "Auxiliaries"], ["dwg", "Drawings"],
  ["report", "Report"], ["test", "Test"], ["tools", "Tools"], ["view", "View"], ["help", "Help"]];
/** Contextual tabs: shown while their view is open (Chart Tools comes with the chart port in 0.7.x). */
const CTX: { k: string; group: string; label: string; when: () => boolean }[] = [
  { k: "ctx3d", group: "3D Tools", label: "Model", when: () => S().page === "model3d" && !S().backstage },
  { k: "ctxdwg", group: "Sheet Tools", label: "Export", when: () => S().page === "drawings" && !S().backstage },
];

export const TitleBar = () => {
  const name = () => S().project?.name ?? "";
  const file = () => S().filePath?.split(/[\\/]/).pop() ?? (name() ? `${name()}.cfproj` : "");
  const book = () => S().project?.case_book;
  const bundleItems = (): Item[] => (book()?.bundles ?? []).map((x: Json, i: number) => ({ label: x.name, on: !!book()?.bundle_analysis && (book()?.active_bundle ?? 0) === i,
    run: () => applyScope(i, 0).catch((e) => store.set({ error: `Not applied: ${(e as Error).message}` })) }));
  const [edit, setEdit] = createSignal(false);
  return (
    <header class="top">
      <div class="bar">
        <div class="qat">
          <img src="/favicon.svg" alt="" class="logo" width="20" height="20" />
          <button class="asw" classList={{ on: S().autosave }} title={S().autosave ? "AutoSave is on: a recovery copy of the project is kept after every change. Click to turn it off." : "AutoSave is off. Click to keep a recovery copy after every change."}
            onClick={() => setAutosave(!S().autosave)}><span class="k">AutoSave</span><span class="sw"><i /></span></button>
          <button title="Save (Ctrl+S)" data-cmd="save" onClick={() => CMDS.save.run()}><Icon n="save" /></button>
          <button title="Undo (Ctrl+Z)" data-cmd="undo" disabled={!S().undo.length} onClick={() => CMDS.undo.run()}><Icon n="undo" /></button>
          <button title="Redo (Ctrl+Y)" data-cmd="redo" disabled={!S().redo.length} onClick={() => CMDS.redo.run()}><Icon n="redo" /></button>
          <button title="Print (Ctrl+P)" data-cmd="print" onClick={() => CMDS.print.run()}><Icon n="print" /></button>
        </div>
        <div class="title">
          <Show when={S().project} fallback={<b>CentriForge</b>}>
            <Show when={edit()} fallback={<b class="dname" title="Click to rename the project" onClick={() => setEdit(true)}>{file()}</b>}>
              <input class="dname-in" aria-label="Project name" value={name()} ref={(el) => setTimeout(() => el.select())}
                onKeyDown={(e) => { if (e.key === "Enter" || e.key === "Escape") e.currentTarget.blur(); }}
                onBlur={(e) => { setEdit(false); const v = e.currentTarget.value.trim(); if (v && v !== name()) setProject({ ...S().project, name: v }); }} />
            </Show>
            <Show when={book()?.bundles?.length}> • <button class="bsel" title="Bundle of the case book" onClick={(e) => openMenu(e, bundleItems())}>
              {book()?.bundle_analysis ? book().bundles[Math.min(book().active_bundle ?? 0, book().bundles.length - 1)].name : "Bundle"} ▾</button></Show>
            <span class="app">— CentriForge</span>
          </Show>
        </div>
        <button class="search" onClick={() => setTellMe(true)} title="Tell me what you want to do (Ctrl+K, Alt+Q)"><Icon n="search" /><span>Tell me what you want to do</span><kbd>Ctrl+K</kbd></button>
        <button class="theme" title="Theme: Auto follows Windows" onClick={() => setTheme(THEMES[(THEMES.indexOf(S().theme as never) + 1) % 3])}><Icon n="theme" />Theme · {S().theme}</button>
      </div>
      <nav class="tabs" onDblClick={(e) => { if ((e.target as Element).closest("button:not(.file):not(.ribmin)")) toggleRibbon(); }}>
        <button class="file" onClick={() => backstage("home")}>File</button>
        <For each={TABS}>{([k, l]) => <button classList={{ on: tab() === k }} data-tab={k} onClick={() => { setTab(k); if (ribbonMin()) setPeek(true); }}>{l}</button>}</For>
        <For each={CTX}>{(c) => <Show when={c.when()}><div class="ctxgrp"><small>{c.group}</small><button classList={{ on: tab() === c.k }} data-tab={c.k} onClick={() => setTab(c.k)}>{c.label}</button></div></Show>}</For>
        <button class="ribmin" title={ribbonMin() ? "Pin the ribbon (Ctrl+F1)" : "Collapse the ribbon to its tab names (Ctrl+F1)"} onClick={toggleRibbon}>
          <svg viewBox="0 0 12 12" width="12" height="12"><path d={ribbonMin() ? "M2 4.5 6 8.5 10 4.5" : "M2 7.5 6 3.5 10 7.5"} fill="none" stroke="currentColor" stroke-width="1.8" /></svg></button>
      </nav>
    </header>
  );
};

/** Fits the ribbon to the window instead of scrolling sideways: tighter spacing, then groups folded from the right (Plan's fitRibbon). */
const fitRibbon = (el: HTMLElement) => {
  const fit = () => {
    const gs = [...el.querySelectorAll<HTMLElement>(":scope > .grp")];
    el.dataset.fit = "0"; gs.forEach((g) => delete g.dataset.fit);
    const over = () => el.scrollWidth > el.clientWidth + 1;
    if (!over()) return;
    el.dataset.fit = "1";
    for (let i = gs.length - 1; i >= 0 && over(); i--) gs[i].dataset.fit = "4";
  };
  new ResizeObserver(fit).observe(el);
  new MutationObserver(() => requestAnimationFrame(fit)).observe(el, { childList: true, subtree: false });
};

export const Ribbon = () => {
  // a contextual tab left open when its view closes falls back to Home
  const t = () => (CTX.some((c) => c.k === tab() && !c.when()) ? "home" : tab());
  return (
    <section class="ribbon" classList={{ min: ribbonMin(), peek: ribbonMin() && peek() }} ref={fitRibbon} data-tab={t()}
      onClick={(e) => { if (peek() && (e.target as Element).closest("button")) setPeek(false); }}>
      <Show when={t() === "home"}>
        <G l="Project" h="g-project"><V v="setup" big /><St><B c="new" l="New" /><B c="open" l="Open" /><B c="save" l="Save" /></St></G>
        <RunGroup /><CaseGroup />
        <G l="Overview" h="g-overview"><V v="dashboard" big /><V v="verify" l="Verification" big /><V v="reports" l="Report" big /></G>
        <G l="Window" h="g-window"><B c="tellme" l="Tell Me" big /><B c="export" l="Export" big /></G>
      </Show>
      <Show when={t() === "aero"}>
        <RunGroup /><CaseGroup />
        <G l="Requirements" h="g-req"><St><V v="project" l="Design basis" /><V v="import" l="Datasheet import" /></St><St><V v="gas" l="Gas & cases" /><V v="cases" l="Case book" /></St></G>
        <G l="Selection" h="g-views"><V v="compressor" l="Selection & maps" big /><V v="datasheet" l="Datasheet" big /></G>
        <G l="Studies" h="g-views"><V v="allcases" l="All cases" big /><V v="thermo" l="Thermo" big /></G>
        <G l="Performance report" h="g-casebook"><M l="All cases report" i="v-report" big items={cbItems} title="Performance report of every case of the case book" /></G>
      </Show>
      <Show when={t() === "mech"}>
        <RunGroup />
        <G l="Impellers" h="g-views"><V v="impellers" l="Impeller design" big /><V v="impfea" l="Impeller FEA" big /><V v="cfd" l="CFD-lite" big /></G>
        <G l="Rotor" h="g-views"><V v="rotor" l="Rotor & thrust" big /><V v="bearings" l="Bearings & seals" big /></G>
        <G l="Materials & tests" h="g-views"><St><V v="materials" l="Materials" /><V v="shoptest" l="Shop tests" /></St></G>
        <G l="Rotor CAD" h="g-rotorexp"><St><B c="x-rotor-step" l="Rotor STEP" /><B c="x-rotor-stl" l="Rotor STL" /></St></G>
      </Show>
      <Show when={t() === "dyn"}>
        <RunGroup />
        <G l="Rotor" h="g-views"><V v="rotor" l="Rotor model" big /><St><V v="bearings" l="Bearing coefficients" /></St></G>
        <G l="Lateral" h="g-views"><V v="lateral" l="Campbell & stability" big /></G>
        <G l="Train" h="g-views"><V v="torsional" l="Torsional" big /><V v="dynamics" l="Start-up & trip" big /></G>
      </Show>
      <Show when={t() === "aux"}>
        <RunGroup />
        <G l="Auxiliaries" h="g-views"><V v="aux" l="Lube oil & piping" big /><V v="bearings" l="Seals" big /></G>
      </Show>
      <Show when={t() === "dwg" || t() === "ctxdwg" || t() === "ctx3d"}>
        <Show when={t() === "dwg"}><RunGroup /><G l="Drawings" h="g-views"><V v="drawings" l="Drawing set" big /><V v="model3d" l="3D model" big /></G></Show>
        <Show when={t() !== "ctx3d"}><G l={t() === "ctxdwg" ? "Sheet Tools" : "Export drawings"} h={t() === "ctxdwg" ? "g-toolsdwg" : "g-dwgexp"}><B c="x-dxf" l="DXF" big /><B c="x-dwg" l="DWG" big /><B c="x-dpdf" l="PDF" big /></G></Show>
        <Show when={t() !== "ctxdwg"}><G l={t() === "ctx3d" ? "3D Tools" : "Export 3D model"} h={t() === "ctx3d" ? "g-tools3d" : "g-3dexp"}><B c="x-step" l="STEP" big /><B c="x-stl" l="STL" big /></G></Show>
      </Show>
      <Show when={t() === "report"}>
        <G l="Overview" h="g-overview"><V v="verify" l="Verification" big /><V v="reports" l="Reports & projects" big /></G>
        <G l="Reports" h="g-reports"><B c="x-report-pdf" l="Report PDF" big /><St><B c="x-report-html" l="Report HTML" /><B c="x-results-xlsx" l="Results Excel" /><B c="x-results-json" l="Results JSON" /></St></G>
        <G l="File" h="g-project"><B c="print" l="Print" big /><B c="export" l="Export" big /></G>
      </Show>
      <Show when={t() === "test"}>
        <G l="Tests" h="g-tests"><V v="mrt" l="Running test" big /><V v="perftest" l="PTC 10" big /><V v="shoptest" l="Shop tests" big /></G>
        <G l="Studies" h="g-views"><V v="optimize" l="Optimise" big /></G>
      </Show>
      <Show when={t() === "tools"}>
        <G l="AI" h="g-ai"><B c="ailink" l="AI Link" big on={aiOn()} /></G>
      </Show>
      <Show when={t() === "view"}>
        <G l="Look" h="g-theme">
          <M l={`Theme · ${S().theme}`} i="theme" big items={() => [item("theme-auto", "Auto (follows Windows)", S().theme === "auto"), item("theme-light", "Light", S().theme === "light"), item("theme-dark", "Dark", S().theme === "dark")]} />
          <M l={`Text · ${S().size}`} i="units" big items={() => [item("size-small", "Small", S().size === "small"), item("size-normal", "Normal", S().size === "normal"), item("size-large", "Large", S().size === "large")]} />
        </G>
        <G l="Zoom" h="g-theme"><B c="zoom-in" l="Zoom in" /><St><B c="zoom-out" l="Zoom out" /><B c="zoom-100" l={`100 % (now ${S().zoom} %)`} /></St></G>
        <G l="Window" h="g-window"><B c="ribbon" l={ribbonMin() ? "Pin ribbon" : "Collapse ribbon"} big /><B c="tellme" l="Tell Me" big /><V v="dashboard" big /></G>
      </Show>
      <Show when={t() === "help"}>
        <G l="Help" h="g-help"><B c="gs" l="Getting Started" big /><B c="glossary" l="Glossary" big /><B c="shortcuts" l="Shortcuts" big />
          <B c="theory" l="Theory handbook" big /><B c="tutorial" l="Tutorial" big /><B c="whatis" l="What Is This Tool?" big /></G>
        <G l="Support" h="g-help"><St><B c="updates" l="Updates" /><B c="issue" l="Report an issue" /><B c="diag" l="Copy diagnostics" /></St></G>
      </Show>
    </section>
  );
};
