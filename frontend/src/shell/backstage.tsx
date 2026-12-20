/** @jsxImportSource solid-js */
// The File page (backstage), after Datum Plan's backstage.tsx: Home (templates, recent projects, updates), New, Open,
// Import, Save, Save As, Export, Print; Options and Updates at the bottom. It replaces the 0.6 Launcher.
import { For, Show, createEffect, createResource, createSignal, onCleanup, type JSX } from "solid-js";
import { api, type Json } from "../api";
import { bridge, recent } from "../files";
import { fileOpen, fileSave, openExample, openSaved, resumeDraft, setAutosave, setSize, setTheme, setZoom, start, store, SIZES, THEMES } from "../store";
import { CMDS, backstage, copyDiagnostics, repo, setRepo, startTutorial } from "./cmds";
import { S } from "./state";
import { helpCard } from "./helpui";
import { ReactPage } from "./ReactPage";
import { PrintPage } from "./print";
import { Help, Icon } from "./ui";

const ago = (t: number) => {
  const m = Math.round((Date.now() / 1000 - t) / 60);
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 60 * 36 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} days ago`;
};
const greeting = () => { const h = new Date().getHours(); return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"; };

// ---- pictures (mock-up drawings: machine types and a small map)
const MachBB = () => (
  <svg class="mach" viewBox="0 0 140 80" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round">
    <rect x="36" y="20" width="76" height="40" rx="4" />
    <For each={[0, 1, 2, 3, 4]}>{(i) => <path d={`M${44 + i * 13} 30l8 6v8l-8 6z`} style={{ fill: "var(--icf)" }} />}</For>
    <path d="M10 40h122" stroke-width="2" /><rect x="24" y="33" width="8" height="14" /><rect x="116" y="33" width="8" height="14" />
    <path d="M6 34v12M10 34v12" /><path d="M52 20v-8h10v8M86 60v8h10v-8" /></svg>
);
const MachIG = () => (
  <svg class="mach" viewBox="0 0 140 80" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round">
    <circle cx="70" cy="48" r="22" style={{ fill: "var(--icf)" }} /><circle cx="70" cy="48" r="3" /><circle cx="44" cy="20" r="7" /><circle cx="96" cy="20" r="7" />
    <path d="M44 20H22M96 20h22" stroke-width="2" /><path d="M18 10l6 5v10l-6 5zM122 10l-6 5v10l6 5z" style={{ fill: "var(--icf)" }} />
    <path d="M8 14a10 10 0 1 0 10-4M132 14a10 10 0 1 1-10-4" /><path d="M70 70v8M2 48h46" stroke-width="2" /></svg>
);
const MiniMap = () => (
  <svg viewBox="0 0 200 56" preserveAspectRatio="none" fill="none" stroke-linecap="round">
    <path d="M30 50C40 34 46 20 54 6" stroke="#C0392B" stroke-width="1.6" />
    <path d="M38 40c40 0 90-2 140-14M44 28c40 0 84-2 130-14M50 17c36 0 72-2 112-11" stroke="currentColor" stroke-width="1.4" />
    <path d="M96 31l4 4-4 4-4-4z" fill="#E69F00" /><path d="M120 22l4 4-4 4-4-4z" fill="#E69F00" /></svg>
);

// ---- the updates card (the update check of 0.6: GitHub Releases, in-app install where the app can)
const [info] = createResource(() => api.appInfo().catch(() => null));
export const appInfo = info;
const UpdateCard = (p: { wide?: boolean }) => {
  const [upd, setUpd] = createSignal<Json>(null);
  const [st, setSt] = createSignal<Json>(null);
  const [busy, setBusy] = createSignal(false);
  const check = async (force = false) => { setBusy(true); try { setUpd(await api.updateCheck(force)); } catch (e) { setUpd({ error: (e as Error).message }); } finally { setBusy(false); } };
  check();
  const t = setInterval(async () => { if (st() && ["downloading", "installing"].includes(st().phase)) { try { setSt(await api.updateStatus()); } catch { /* restarting */ } } }, 600);
  onCleanup(() => clearInterval(t));
  const install = async () => { try { setSt(await api.updateApply()); } catch (e) { setSt({ phase: "error", message: (e as Error).message }); } };
  const failText: Record<string, string> = { offline: "Offline · no internet connection", limited: "Update check limited by GitHub",
    blocked: "Update check blocked by the network" };
  const pill = (): [string, string] => !upd() ? ["", "Checking…"] : upd().error ? ["warn", failText[upd().kind] ?? "Update check failed"]
    : upd().available ? ["warn", `Update available · ${upd().latest}`] : ["ok", "You have the latest version"];
  const latest = () => info()?.changelog?.[0];
  const gh = (path = "") => window.open(`https://github.com/${repo()}${path}`, "_blank", "noreferrer");
  return (
    <div class="bcard" classList={{ wide: p.wide }} data-testid="updates">
      <div class="brand"><img src="/favicon.svg" alt="" width="44" height="44" /><div><b>CentriForge</b>
        <span class="muted">{info() ? `Version ${info().version} · ${info().release_date}${info().installed ? "" : " · running from source"}` : "Loading…"}</span></div></div>
      <span class={`fpill ${pill()[0]}`} title={upd()?.error ?? ""}>{pill()[1]}</span>
      <Show when={upd()?.error}><span class="muted small" data-testid="update-reason">{upd().error}</span></Show>
      <Show when={upd()?.available && upd()?.can_install && !st()}><button class="fb pri wide" onClick={install}>Update to {upd().latest}{upd().size_mb ? ` · ${upd().size_mb} MB` : ""}</button></Show>
      <Show when={upd()?.available && !upd()?.can_install}><button class="fb pri wide" onClick={() => window.open(upd().url, "_blank", "noreferrer")}>Get {upd().latest} on GitHub ↗</button></Show>
      <Show when={!upd()?.available}><button class="fb wide" disabled={busy()} onClick={() => check(true)}>{busy() ? "Checking…" : "Check again"}</button></Show>
      <Show when={st()}><div class="fprog"><div style={{ width: `${Math.round((st().progress ?? 0) * 100)}%` }} /><span class="small">{st().message}</span></div></Show>
      <Show when={upd()?.checked}><span class="muted small cked">Checked {ago(upd().checked)} · GitHub Releases</span></Show>
      <div class="ghlinks"><button class="fb" onClick={() => gh()}><Icon n="export" />GitHub</button><button class="fb" onClick={() => gh("/releases")}><Icon n="updates" />Releases</button>
        <button class="fb" onClick={() => gh("/issues/new")}><Icon n="help" />Report an issue</button></div>
      <Show when={latest()}><div class="notes"><h4>What's new in {latest().version}</h4>
        <ul><For each={(latest().items ?? []) as string[]}>{(x) => <li>{x.split("**").map((y, i) => (i % 2 ? <b>{y}</b> : y))}</li>}</For></ul></div></Show>
    </div>
  );
};

// ---- Home
const Home = () => {
  const [ex] = createResource(() => api.examples().catch(() => [] as Json[]));
  const [saved] = createResource(() => api.projects().catch(() => [] as Json[]));
  const [auto] = createResource(() => fetch("/api/autosave").then((r) => r.json()).then((d) => (d.saved ? d : null)).catch(() => null));
  const tags = (e: Json) => (e.tags ?? []).join(" · ");
  const recentFiles = () => (bridge() ? recent().slice(0, 6) : []);
  const card = (title: string, sub: string, meta: JSX.Element, foot: string, onClick: () => void, tag?: string) => (
    <button class="rcard" onClick={onClick}><div class="pic"><MiniMap /></div><b>{title}<Show when={tag}><span class="tag">{tag}</span></Show></b>
      <span class="muted">{sub}</span><div class="rmeta">{meta}</div><small>{foot}</small></button>
  );
  return (
    <div class="home">
      <div>
        <h1>{greeting()}</h1>
        <Show when={S().error}><div class="ferr">{S().error}</div></Show>
        <section class="hsec"><div class="hhead"><h2>New from a template</h2><Help k="file-home" open={helpCard} /></div>
          <div class="tiles" data-testid="templates">
            <button class="tile" onClick={() => backstage("new")}><div class="pic"><Icon n="new" /></div><b>Blank project</b>
              <span>Guided set-up: name, driver, gas and design case. Everything else starts from sensible defaults.</span><em>New · guided</em></button>
            <For each={ex() ?? []}>{(e, i) => (
              <button class="tile excard" onClick={() => openExample(e.id)}><div class="pic">{i() ? <MachIG /> : <MachBB />}</div><b>{e.title}</b><span>{e.summary}</span><em>{tags(e)}</em></button>)}</For>
            <button class="tile" onClick={startTutorial}><div class="pic"><Icon n="help" /></div><b>Tutorial example</b>
              <span>Walks through the modules on the export gas example: what to enter and how to read each result.</span><em>Guided · 15 steps</em></button>
          </div></section>
        <section class="hsec"><div class="hhead"><h2>Recent projects</h2></div>
          <div class="rcards" data-testid="recent">
            <Show when={S().project}>{card(S().project.name, "Open now", <><span>Rev {S().project.revision ?? 0}</span><span>{S().dirty ? "Unsaved changes" : "Saved"}</span></>, "Back to the views", () => backstage(null), "open")}</Show>
            <Show when={!S().project && S().draft}>{card(S().draft.name ?? "Draft", "Continue where you left off", <span>Recovery copy in this browser</span>, "Continue", () => resumeDraft())}</Show>
            <Show when={auto()}>{card(auto().project?.name ?? "Autosave", "Recover autosave", <span>{new Date(auto().saved * 1000).toLocaleString()}</span>, "Server autosave (every 2 minutes)", () => start(auto().project))}</Show>
            <For each={recentFiles()}>{(r) => card(r.name, r.path.split(/[\\/]/).slice(-2, -1)[0] ?? "", <span>{new Date(r.t).toLocaleDateString()}</span>, r.path, () => fileOpen(r.path))}</For>
            <For each={(saved() ?? []).slice(0, 6)}>{(p) => card(p.name, "Saved in the project database", <><span>Rev {p.current_revision}</span><span>#{p.id}</span></>, `Saved ${String(p.updated).slice(0, 10)}`, () => openSaved(p.id))}</For>
            <button class="rcard open" onClick={() => fileOpen()}><div class="pic opn"><Icon n="open" /></div><b>Open a project file…</b><span class="muted">.cfproj or .json</span></button>
          </div></section>
        <section class="hsec"><div class="hhead"><h2>Roadmap</h2></div>
          <div class="rmtile"><div class="next"><span class="rmv">0.8.0</span><b>Reciprocating compressors</b><span>API 618 cylinders, valves, rod load, packing, pulsation.</span></div>
            <div><span class="rmv">0.9.0</span><b>Screw and PD types; plant level</b><span>API 619, foundations, packaging, life-cycle cost.</span></div></div></section>
      </div>
      <UpdateCard />
    </div>
  );
};

// ---- Export: today's exports as tiles
const XT = (p: { icon: string; t: string; d: string; cmds: [string, string][] }) => (
  <div class="tile xt"><div class="pic"><Icon n={p.icon} /></div><b>{p.t}</b><span>{p.d}</span>
    <div class="xbtns"><For each={p.cmds}>{([c, l]) => <button class="fb sm" data-cmd={c} onClick={() => CMDS[c].run()}>{l}</button>}</For></div></div>
);
const Export = () => (
  <div class="bspage" data-testid="export">
    <h1>Export</h1>
    <Show when={!S().project}><p class="muted">Start or open a project first: every export is made from the open project.</p></Show>
    <section class="hsec"><div class="hhead"><h2>Reports and data</h2><Help k="file-export" open={helpCard} /></div>
      <div class="xtiles">
        <XT icon="pdf" t="Calculation report" d="Every module with its formulas, checks and references." cmds={[["x-report-pdf", "PDF"], ["x-report-html", "HTML"]]} />
        <XT icon="v-report" t="Performance report of all cases" d="Every case of the case book (the server runs all cases again)." cmds={[["x-cb-docx", "Word"], ["x-cb-pdf", "PDF"], ["x-cb-xlsx", "Excel"]]} />
        <XT icon="v-datasheet" t="Results" d="All results as a workbook or as JSON." cmds={[["x-results-xlsx", "Excel"], ["x-results-json", "JSON"]]} />
        <XT icon="save" t="Project file" d="The inputs as a .cfproj file, to open again or send." cmds={[["x-project", ".cfproj"]]} />
      </div></section>
    <section class="hsec"><div class="hhead"><h2>Drawings and models</h2></div>
      <div class="xtiles">
        <XT icon="v-drawing" t="Drawing set" d="General arrangement, cross-section, rotor, stator and nozzle schedule." cmds={[["x-dxf", "DXF"], ["x-dwg", "DWG"], ["x-dpdf", "PDF"]]} />
        <XT icon="v-model3d" t="3D model" d="The machine as an assembly of named solids, or a mesh." cmds={[["x-step", "STEP"], ["x-stl", "STL"]]} />
        <XT icon="v-rotor" t="Rotor CAD" d="The rotor alone (STEP needs CadQuery on the server)." cmds={[["x-rotor-step", "STEP"], ["x-rotor-stl", "STL"]]} />
      </div></section>
    
  </div>
);

// ---- Import
const Import = () => {
  const blank = async () => { await start(await api.example("blank"), null, "import"); store.set({ backstage: "import" }); };
  return (
    <div class="bspage" data-testid="import">
      <h1>Import</h1>
      <div class="xtiles narrow">
        <div class="tile xt"><div class="pic"><Icon n="v-import" /></div><b>Client datasheet</b><span>The operating cases, gas analyses and vendor values from a PDF or Excel datasheet, checked value by value against the page.</span>
          <div class="xbtns"><Show when={S().project} fallback={<button class="fb sm" onClick={blank}>Start a blank project for it</button>}><span class="muted small">Below, for {S().project.name}.</span></Show></div></div>
        <div class="tile xt"><div class="pic"><Icon n="open" /></div><b>Project file</b><span>A CentriForge project (.cfproj, or the .json of earlier versions).</span>
          <div class="xbtns"><button class="fb sm" onClick={() => fileOpen()}>Open…</button></div></div>
      </div>
      <Show when={S().project}><div class="content bsisland"><ReactPage id="view:import:import" /></div></Show>
    </div>
  );
};

// ---- Options
const Options = () => {
  const [dwg, { refetch }] = createResource(() => api.dwgStatus().catch(() => null));
  const [path, setPath] = createSignal("");
  const [mesh, mesh_] = createResource(() => api.meshStatus().catch(() => null));
  const [mpath, setMpath] = createSignal("");
  const row = (l: string, hint: string, c: JSX.Element) => <div class="orow"><div><b>{l}</b><span class="muted small">{hint}</span></div><div>{c}</div></div>;
  return (
    <div class="bspage opts" data-testid="options">
      <h1>Options</h1>
      <section class="hsec"><div class="hhead"><h2>Look</h2><Help k="file-options" open={helpCard} /></div>
        {row("Theme", "Auto follows Windows.", <select aria-label="Theme" value={S().theme} onChange={(e) => setTheme(e.currentTarget.value)}><For each={[...THEMES]}>{(t) => <option value={t}>{t}</option>}</For></select>)}
        {row("Text size", "Of the whole window.", <select aria-label="Text size" value={S().size} onChange={(e) => setSize(e.currentTarget.value)}><For each={[...SIZES]}>{(t) => <option value={t}>{t}</option>}</For></select>)}
        {row("Zoom of the pages", "Also on the status bar (Ctrl+= and Ctrl+-).", <span class="inline"><input type="range" min="50" max="200" step="10" value={S().zoom} onInput={(e) => setZoom(Number(e.currentTarget.value))} /> {S().zoom} %</span>)}
      </section>
      <section class="hsec"><div class="hhead"><h2>Saving</h2></div>
        {row("AutoSave", "A recovery copy in this browser after every change and on the server every 2 minutes. Your .cfproj file is written by Save.",
          <label class="inline"><input type="checkbox" checked={S().autosave} onChange={(e) => setAutosave(e.currentTarget.checked)} /> On</label>)}
        {row("Projects folder", "Where the project database and autosaves are kept.", <span class="mono small">{info()?.data_dir ?? "–"}</span>)}
      </section>
      <section class="hsec"><div class="hhead"><h2>Drawings</h2></div>
        {row("DWG converter", dwg()?.available ? `ODA File Converter found: ${dwg()?.path ?? ""}` : "DWG export needs the free ODA File Converter. Give the path of ODAFileConverter.exe.",
          <span class="inline"><input aria-label="ODA File Converter path" placeholder={dwg()?.path ?? "C:\\Program Files\\ODA\\…\\ODAFileConverter.exe"} value={path()} onInput={(e) => setPath(e.currentTarget.value)} />
            <button class="fb sm" disabled={!path()} onClick={async () => { try { await api.dwgSetPath(path()); setPath(""); refetch(); } catch (e) { store.set({ error: (e as Error).message }); } }}>Set</button></span>)}
      </section>
      <section class="hsec"><div class="hhead"><h2>Datum Mesh</h2></div>
        {row("Datum Mesh solver", mesh()?.available ? `datum-mesh-cli ${mesh()?.version ?? ""} found (${mesh()?.found_in ?? ""}): ${mesh()?.path ?? ""}`
          : "Impeller FEA can also be solved with Datum Mesh (10-node tetrahedra, full wheel). Give the path of datum-mesh-cli, or install Datum Mesh.",
          <span class="inline"><input aria-label="datum-mesh-cli path" placeholder={mesh()?.path ?? "C:\\Program Files\\Datum Mesh\\datum-mesh-cli.exe"} value={mpath()} onInput={(e) => setMpath(e.currentTarget.value)} />
            <button class="fb sm" disabled={!mpath()} onClick={async () => { try { await api.meshSetPath(mpath()); setMpath(""); mesh_.refetch(); } catch (e) { store.set({ error: (e as Error).message }); } }}>Set</button></span>)}
      </section>
      <section class="hsec"><div class="hhead"><h2>Support</h2></div>
        {row("Diagnostics", "Version, platform and paths, for a bug report.", <button class="fb sm" onClick={copyDiagnostics}>Copy diagnostics</button>)}
      </section>
    </div>
  );
};

const ITEMS: [string, string, string][] = [["home", "home", "Home"], ["new", "new", "New"], ["open", "open", "Open"], ["import", "import", "Import"], ["save", "save", "Save"],
  ["saveas", "saveas", "Save As"], ["export", "export", "Export"], ["print", "print", "Print"]];

export const Backstage = () => {
  createEffect(() => { if (info()?.repo) setRepo(info().repo); });
  const click = (k: string) => {
    if (k === "open") return fileOpen();
    if (k === "save" || k === "saveas") { if (!S().project) return backstage("home"); return fileSave(k === "saveas"); }
    backstage(k);
  };
  return (
    <div class="bs" data-testid="backstage">
      <aside>
        <button class="back" title={S().project ? "Back to the project" : "Start or open a project first"} disabled={!S().project} onClick={() => backstage(null)}>←</button>
        <For each={ITEMS}>{([k, i, l]) => <button classList={{ on: S().backstage === k }} data-bs={k} onClick={() => click(k)}><Icon n={i} size={22} />{l}</button>}</For>
        <span class="grow" />
        <button classList={{ on: S().backstage === "options" }} data-bs="options" onClick={() => backstage("options")}><Icon n="settings" size={22} />Options</button>
        <button classList={{ on: S().backstage === "updates" }} data-bs="updates" onClick={() => backstage("updates")}><Icon n="updates" size={22} />Updates</button>
      </aside>
      <section class="bsmain">
        <Show when={S().backstage === "home"}><Home /></Show>
        <Show when={S().backstage === "new"}><div class="bspage"><h1>New project</h1><div class="bsnew"><ReactPage id="new" /></div>
          <p class="note"><Icon n="help" />After creating the project, the Setup view takes you through the inputs step by step.</p></div></Show>
        <Show when={S().backstage === "import"}><Import /></Show>
        <Show when={S().backstage === "export"}><Export /></Show>
        <Show when={S().backstage === "print"}><Show when={S().project} fallback={<div class="bspage" data-testid="print"><h1>Print</h1><p class="muted">Start or open a project first.</p></div>}><PrintPage /></Show></Show>
        <Show when={S().backstage === "options"}><Options /></Show>
        <Show when={S().backstage === "updates"}><div class="bspage"><h1>Updates</h1><UpdateCard wide /></div></Show>
      </section>
    </div>
  );
};
