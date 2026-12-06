import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, type Json } from "./api";
import { Launcher } from "./Launcher";
import { CalcHost, Handbook } from "./components/Calc";
import { GROUPS, MODULES, num } from "./modules";
import { NewProject } from "./NewProject";
import { bridge, onToast, openProject, recent, saveBlob, saveProject, type Toast } from "./files";
import { STEPS, TutorialCard } from "./Tutorial";
import * as P from "./pages/Pages";
import { DashboardPage } from "./pages/Dashboard";
import { checksFor, counts } from "./pages/common";
import { DrawingsPage, geometryDot } from "./pages/drawings";
import { ANALYSIS_NOTE_STAGES, AnalysisBanner, PROVISIONAL_STAGES, ProvisionalBanner, ScopeSwitcher, StageBar, StageFoot, stageOfPage, useStages } from "./workflow";
/** The case book as far as it changes the results: only in bundle analysis, without the case picked and the machine decision. */
const bookRunKey = (b: Json) => (b?.bundle_analysis ? { ...b, active_case: undefined, source: undefined,
  bundles: (b.bundles ?? []).map((x: Json) => ({ ...x, machine_fixed: undefined, fixed_inputs: undefined })) } : undefined);
/** Project inputs that change results (report labels such as test tags and document data excluded). */
const runKey = (p: Json) => JSON.stringify(p ? { ...p, test_tags: undefined, test_doc: undefined, dynamics: undefined, drawings: undefined, case_book: bookRunKey(p.case_book), datasheet: undefined } : p);

// Heavy pages load on first use so the app starts quickly.
const ImpellerFEAPage = lazy(() => import("./pages/ImpellerFEA").then((m) => ({ default: m.ImpellerFEAPage })));
const CfdPage = lazy(() => import("./pages/Cfd").then((m) => ({ default: m.CfdPage })));
const DynamicsPage = lazy(() => import("./pages/Dynamics").then((m) => ({ default: m.DynamicsPage })));
const MechRunTestPage = lazy(() => import("./pages/MechRunTest").then((m) => ({ default: m.MechRunTestPage })));
const ShopTestsPage = lazy(() => import("./pages/ShopTests").then((m) => ({ default: m.ShopTestsPage })));
const PerfTestPage = lazy(() => import("./pages/PerfTest").then((m) => ({ default: m.PerfTestPage })));

/** Page navigation for pages rendered from the static map below. */
const openRef = { current: (_id: string) => undefined as void };

const RENDER: Record<string, (c: P.Ctx) => JSX.Element> = {
  project: (c) => <P.ProjectPage {...c} />, import: (c) => <P.ImportPage {...c} open={(id: string) => openRef.current(id)} />,
  gas: (c) => <P.GasCasesPage {...c} />, cases: (c) => <P.CaseBookPage {...c} open={(id: string) => openRef.current(id)} />, thermo: (c) => <P.ThermoPage {...c} />,
  compressor: (c) => <P.CompressorPage {...c} />, allcases: (c) => <P.AllCasesPage {...c} open={(id: string) => openRef.current(id)} />,
  datasheet: (c) => <P.DatasheetPage {...c} open={(id: string) => openRef.current(id)} />, impellers: (c) => <P.ImpellerPage {...c} />, impfea: (c) => <ImpellerFEAPage {...c} />, cfd: (c) => <CfdPage {...c} />, rotor: (c) => <P.RotorPage {...c} />,
  bearings: (c) => <P.BearingsSealsPage {...c} />, lateral: (c) => <P.LateralPage {...c} />, torsional: (c) => <P.TorsionalPage {...c} />, dynamics: (c) => <DynamicsPage {...c} />,
  materials: (c) => <P.MaterialsPage {...c} />, aux: (c) => <P.AuxPage {...c} />, optimize: (c) => <P.OptimizePage {...c} />, drawings: (c) => <DrawingsPage {...c} />,
  shoptest: (c) => <ShopTestsPage {...c} />, mrt: (c) => <MechRunTestPage {...c} />, perftest: (c) => <PerfTestPage {...c} />, verify: (c) => <P.VerificationPage {...c} open={(id: string) => openRef.current(id)} />, theory: () => <><h2>Theory handbook</h2><p className="lead">How each module calculates: the method, the key formulas, what each check means and the limits. Click any underlined result in a module to see its own formula and numbers.</p><div className="card"><Handbook /></div></>, reports: (c) => <P.ReportsPage {...c} />,
};

/** Theory page for each module page (the handbook opens on the module the user came from). */
const THEORY_OF: Record<string, string> = Object.fromEntries(["thermo", "compressor", "materials", "impellers", "impfea", "cfd", "rotor", "bearings", "shoptest", "lateral", "torsional", "dynamics", "mrt", "perftest", "optimize"].map((k) => [k, k]).concat([["aux", "auxiliary"], ["import", "cases"], ["cases", "cases"], ["allcases", "cases"], ["datasheet", "cases"], ["drawings", "drawings"]]));

const DRAFT_KEY = "compsuite.draft.v1";
const THEMES = ["auto", "light", "dark"] as const;
const SIZES = ["normal", "large", "small"] as const;
const store = {
  get: (k: string) => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k: string, v: string) => { try { localStorage.setItem(k, v); } catch { /* storage unavailable */ } },
};

export default function App() {
  const [schema, setSchema] = useState<Json>(null);
  const [project, setProjectState] = useState<Json>(null);
  const [results, setResults] = useState<Json>(null);
  const [ranWith, setRanWith] = useState<string>("");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string>("");
  const [page, setPage] = useState<string>("home");
  const [savedId, setSavedId] = useState<number | null>(null);
  const [casing, setCasing] = useState(0);
  const [wizard, setWizard] = useState(false);
  const [tour, setTour] = useState<number | null>(null);
  const [draft, setDraft] = useState<Json>(null);
  const [filePath, setFilePath] = useState<string | null>(null);
  const [menu, setMenu] = useState(false);
  const [toasts, setToasts] = useState<(Toast & { id: number })[]>([]);
  const [theme, setTheme] = useState<string>(() => store.get("centriforge.theme") ?? "auto");
  const [size, setSize] = useState<string>(() => store.get("centriforge.size") ?? "normal");
  const [caseIdx, setCaseIdx] = useState(0);
  const [search, setSearch] = useState<string | null>(null);
  useEffect(() => {
    if (size === "normal") document.documentElement.removeAttribute("data-size");
    else document.documentElement.setAttribute("data-size", size);
    store.set("centriforge.size", size);
  }, [size]);

  useEffect(() => {
    if (theme === "auto") document.documentElement.removeAttribute("data-theme");
    else document.documentElement.setAttribute("data-theme", theme);
    store.set("centriforge.theme", theme);
  }, [theme]);

  const draftT = useRef(0);
  const setProject = useCallback((p: Json) => {
    setProjectState(p);
    window.clearTimeout(draftT.current);   // the draft is written once typing pauses, not on every keystroke
    draftT.current = window.setTimeout(() => store.set(DRAFT_KEY, JSON.stringify(p)), 800);
  }, []);

  const abort = useRef<AbortController | null>(null);
  const [started, setStarted] = useState(0);
  const [, setTick] = useState(0);
  useEffect(() => { if (!running) return; const t = setInterval(() => setTick((k) => k + 1), 500); return () => clearInterval(t); }, [running]);
  const run = useCallback(async (p: Json) => {
    abort.current?.abort();
    const ac = new AbortController();
    abort.current = ac;
    setRunning(true);
    setStarted(Date.now());
    setError("");
    try {
      const r = await api.run(p, "full", ac.signal);
      setResults(r);
      setRanWith(runKey(p));
      setCasing(0);
    } catch (e) {
      if (!ac.signal.aborted) setError((e as Error).message);
    } finally {
      if (abort.current === ac) setRunning(false);
    }
  }, []);
  const cancel = () => { abort.current?.abort(); setRunning(false); };
  const elapsed = running ? Math.round((Date.now() - started) / 1000) : 0;

  // Start-up loads only the schema: no project and no analysis until the user picks one on the start page.
  useEffect(() => {
    api.schema().then(setSchema).catch((e) => setError(`Engineering server not reachable: ${(e as Error).message}.`));
    try { const d = store.get(DRAFT_KEY); if (d) setDraft(JSON.parse(d)); } catch { /* ignore */ }
  }, []);

  useEffect(() => onToast((t) => {
    const id = Date.now() + Math.random();
    setToasts((x) => [...x, { ...t, id }]);
    setTimeout(() => setToasts((x) => x.filter((q) => q.id !== id)), t.path ? 12000 : 5000);
  }), []);
  // Autosave every 2 minutes (recovered from the start page after a crash).
  useEffect(() => {
    if (!project) return;
    const t = setInterval(() => { fetch("/api/autosave", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(project) }).catch(() => undefined); }, 120000);
    return () => clearInterval(t);
  }, [project]);

  const start = useCallback(async (p: Json, id: number | null = null, page = "project") => {
    const d = await api.defaults();
    setProject({ ...d, ...p });
    setCaseIdx(p?.case_book?.bundle_analysis ? p.case_book.active_case ?? 0 : 0);
    setSavedId(id);
    setResults(null);
    setRanWith("");
    setCasing(0);
    setPage(page);
    setFilePath(null);
  }, [setProject]);
  const fileSave = async (as: boolean) => { if (project) { const p = await saveProject(project, as ? null : filePath); if (p) setFilePath(p); } setMenu(false); };
  const fileOpen = async (path?: string) => {
    setMenu(false);
    const r = await openProject(path);
    if (r) { await start(r.project); setFilePath(r.path); }
  };
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); fileSave(e.shiftKey); }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k" && project) { e.preventDefault(); setSearch(""); }
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  });
  const actions = {
    newProject: () => setWizard(true),
    openExample: async (key: string) => { setTour(null); start(await api.example(key)); },
    tutorial: async () => { await start(await api.example("export_gas"), null, STEPS[0].page); setTour(0); },
    openSaved: async (id: number) => { const rec = await api.getProject(id); start(rec.project, id); },
    importFile: (p: Json) => start(p),
    openFile: fileOpen,
    resume: draft ? () => start(draft) : null,
    resumeName: draft?.name ?? "",
  };

  const stale = useMemo(() => !!results && runKey(project) !== ranWith, [project, results, ranWith]);
  const ctx: P.Ctx = { schema, project, setProject, results, casing, setCasing, run, running, savedId, setSavedId, caseIdx, setCaseIdx,
    setResults: (r: Json, p: Json) => { setResults(r); setRanWith(runKey(p)); }, open: (id: string) => openRef.current(id), stale };
  const stages = useStages(project, results, stale);
  const hasBook = (project?.case_book?.bundles?.length ?? 0) > 0;
  const current = MODULES.find((m) => m.id === page);
  const stage = current ? stageOfPage(current.id) : undefined;
  const from = useRef("thermo");
  openRef.current = (id: string) => open(id);
  const open = (id: string) => { if (id === "theory" && page !== "theory") from.current = page; setPage(id); document.querySelector("main")?.scrollTo(0, 0); };
  const caseNames: string[] = (results?.operating_points ?? project?.cases ?? []).map((x: Json, i: number) => x.case ?? x.name ?? `Case ${i + 1}`);
  const dot = (m: (typeof MODULES)[number]) => {
    if (m.id === "drawings") return geometryDot(results);   // the geometry checks are not in the project checklist
    if (!results || !m.checks.length || m.checks.includes("*")) return "";
    const n = counts(checksFor(results, m.checks));
    return !n.total ? "" : n.fail ? "fail" : n.attention ? "attention" : "pass";
  };

  return (
    <div className="shell">
      <header className="bar">
        <button className="brand" onClick={() => open("home")} aria-label="Launcher">
          <img src="/favicon.svg" alt="" width="24" height="24" /><b>CENTRI<span>FORGE</span></b>
        </button>
        <div className="filemenu">
          <button className="tab-btn" onClick={() => setMenu(!menu)}>File ▾</button>
          {menu && <div className="menu" onMouseLeave={() => setMenu(false)}>
            <button onClick={() => { setMenu(false); open("home"); }}>New / examples…</button>
            <button onClick={() => fileOpen()}>Open project…</button>
            <button disabled={!project} onClick={() => fileSave(false)}>Save<span>Ctrl+S</span></button>
            <button disabled={!project} onClick={() => fileSave(true)}>Save as…<span>Ctrl+Shift+S</span></button>
            {bridge() && recent().length > 0 && <><div className="mono caps muted sep">Recent files</div>
              {recent().map((r) => <button key={r.path} onClick={() => fileOpen(r.path)} title={r.path}>{r.name}<span>{r.path.split(/[\\/]/).slice(-2, -1)[0]}</span></button>)}</>}
            <div className="mono caps muted sep">Help</div>
            <button onClick={async () => { setMenu(false); const t = await (await fetch("/api/app/diagnostics")).text();
              try { await navigator.clipboard.writeText(t); alert("Diagnostics copied: paste them into your bug report."); }
              catch { saveBlob(new Blob([t], { type: "text/plain" }), "centriforge-diagnostics.txt"); } }}>Copy diagnostics</button>
          </div>}
        </div>
        <nav className="tabs">
          <button className={page === "home" ? "on" : ""} onClick={() => open("home")}>Launcher</button>
          <button className={page !== "home" ? "on" : ""} disabled={!project} title={project ? "" : "Start or open a project first"}
            onClick={() => open(current ? current.id : "dashboard")}>Workspace</button>
        </nav>
        <span className="muted hide-sm">Compressor engineering suite</span>
        <span className="spacer" />
        {running && <span className="pill attention run-pill"><i style={{ width: `${Math.min(95, elapsed * 3.5)}%` }} />Running analysis · {elapsed} s
          <button className="chip" onClick={cancel}>Cancel</button></span>}
        <button className="tab-btn" onClick={() => setSize(SIZES[(SIZES.indexOf(size as never) + 1) % 3])} title="Text size">
          Text · {size}</button>
        <button className="tab-btn" onClick={() => setTheme(THEMES[(THEMES.indexOf(theme as never) + 1) % 3])} title="Theme">
          Theme · {theme}</button>
      </header>

      <div className="toasts">{toasts.map((t) => (
        <div key={t.id} className={`toast ${t.error ? "err" : ""}`}><div><b>{t.text}</b>{t.path && <div className="mono small">{t.path}</div>}</div>
          {t.path && bridge() && <><button className="chip" onClick={() => bridge()!.open_path(t.path!)}>Open file</button>
            <button className="chip" onClick={() => bridge()!.reveal(t.path!)}>Show in folder</button></>}</div>))}</div>
      <CalcHost />
      {search !== null && project && <Search q={search} setQ={setSearch} schema={schema} project={project} cases={caseNames}
        go={(page, ci) => { setSearch(null); if (ci !== undefined) setCaseIdx(ci); open(page); }} />}
      {wizard && <NewProject onClose={() => setWizard(false)} onCreate={(p) => { setWizard(false); setTour(null); start(p); }} />}
      {tour !== null && page !== "home" && <TutorialCard step={tour} setStep={setTour} open={open} run={() => project && run(project)} running={running} />}
      {page === "home" || !project ? (
        <main className="home">{error && <div className="error">{error}</div>}
          <Launcher results={results} project={project} open={open} running={running} actions={actions} /></main>
      ) : (
        <div className="app">
          <nav className="side" aria-label="Workflow">
            {GROUPS.map((g) => (
              <div key={g.id}>
                <div className="group mono caps"><i style={{ background: g.color }} />{g.n ? `${g.n} ${g.label}` : g.label}</div>
                {MODULES.filter((m) => m.group === g.id).map((m) => (
                  <button key={m.id} className={m.id === page ? "active" : ""} onClick={() => open(m.id)}>
                    <span className="step mono">{num(m.id)}</span>{m.label}
                    {dot(m) && <i className={`dot ${dot(m)}`} title={({ pass: "All checks pass", fail: "A check fails", attention: "A check needs attention" } as Record<string, string>)[dot(m)]} />}
                  </button>
                ))}
              </div>
            ))}
          </nav>
          <main>
            <header className={`top ${hasBook ? "scoped" : ""}`}>
              <span className="crumb mono caps">{current && `${num(current.id)} · ${current.label}`}</span>
              <input className="title" aria-label="Project name" value={project?.name ?? ""}
                onChange={(e) => project && setProject({ ...project, name: e.target.value })} />
              <span className="rev" title={filePath ?? ""}>Rev {project?.revision ?? 0}{filePath ? ` · ${filePath.split(/[\\/]/).pop()}` : savedId ? ` · saved #${savedId}` : " · not saved yet"}</span>
              <span className="spacer" />
              {hasBook ? <ScopeSwitcher project={project} setProject={setProject} run={run} caseIdx={caseIdx} setCaseIdx={setCaseIdx} caseNames={caseNames} />
                : caseNames.length > 1 && (
                <label className="small muted">Case{" "}
                  <select className="inp" value={Math.min(caseIdx, caseNames.length - 1)} onChange={(e) => setCaseIdx(Number(e.target.value))} aria-label="Operating case">
                    {caseNames.map((n, i) => <option key={i} value={i}>{n}</option>)}
                  </select></label>
              )}
              <button className="btn" onClick={() => setSearch("")} title="Search modules, cases and inputs (Ctrl+K)">Search</button>
              <button className="btn" disabled={!project} onClick={() => fileSave(false)} title="Save (Ctrl+S)">Save</button>
              {results && results.casings?.length > 1 && (
                <select className="inp" value={casing} onChange={(e) => setCasing(Number(e.target.value))} aria-label={results.casings[0]?.pinion ? "Pinion" : "Casing"}>
                  {results.casings.map((k: Json, i: number) => <option key={i} value={i}>{k.label ?? `Casing ${i + 1}`}</option>)}
                </select>
              )}
              {stale && <span className="pill attention">Inputs changed</span>}
              <button className="btn primary" disabled={running || !project} onClick={() => run(project)}>
                {running ? "Running…" : "Run all"}
              </button>
            </header>
            {project && <StageBar stages={stages} page={page} open={open} />}
            <div className="content">
              {error && <div className="error">{error}</div>}
              {project && stage && PROVISIONAL_STAGES.includes(stage.id) && <ProvisionalBanner project={project} open={open} />}
              {project && stage && ANALYSIS_NOTE_STAGES.includes(stage.id) && <AnalysisBanner results={results} />}
              <Suspense fallback={<p className="muted">Loading module…</p>}>
                {project && schema && current ? (current.id === "dashboard" ? <DashboardPage {...ctx} open={open} stale={stale} stages={stages} />
                  : current.id === "theory" ? <><h2>Theory handbook</h2><p className="lead">How each module calculates: the method, the key formulas, what each check means and the limits. Click any result with a small ƒ to see its own formula and numbers.</p>
                    <div className="card"><Handbook page={THEORY_OF[from.current] ?? undefined} /></div></> : RENDER[current.id](ctx))
                  : !error && <p className="muted">Loading…</p>}</Suspense>
              {project && schema && current && <StageFoot page={current.id} open={open} />}
            </div>
          </main>
        </div>
      )}
    </div>
  );
}

/** Ctrl+K search over modules, operating cases and input fields. */
function Search({ q, setQ, schema, project, cases, go }: { q: string; setQ: (s: string | null) => void; schema: Json; project: Json;
  cases: string[]; go: (page: string, caseIdx?: number) => void }) {
  const [sel, setSel] = useState(0);
  const hits = useMemo(() => {
    const t = q.trim().toLowerCase();
    const out: { label: string; kind: string; page: string; ci?: number }[] = [];
    MODULES.forEach((m) => out.push({ label: m.label, kind: "Module", page: m.id }));
    cases.forEach((c, i) => out.push({ label: c, kind: "Case", page: "compressor", ci: i }));
    const props = schema?.properties ?? {};
    const where: Record<string, string> = { gas: "gas", cases: "gas", case_book: "cases", datasheet: "datasheet", criteria: "project", driver: "project", design_basis: "project", materials: "materials",
      material_assessment: "materials", bearings: "bearings", seals: "bearings", lube: "aux", piping: "aux", rotor: "rotor", torsional: "torsional", dynamics: "dynamics" };
    Object.keys(props).forEach((k) => out.push({ label: props[k].title ?? k.replace(/_/g, " "), kind: "Input", page: where[k] ?? "project" }));
    void project;
    return (t ? out.filter((h) => h.label.toLowerCase().includes(t) || h.kind.toLowerCase().startsWith(t)) : out).slice(0, 14);
  }, [q, schema, project, cases]);
  return (
    <div className="palette" onMouseDown={(e) => e.target === e.currentTarget && setQ(null)}>
      <div role="dialog" aria-label="Search">
        <input autoFocus placeholder="Search modules, cases and inputs…" value={q} onChange={(e) => { setQ(e.target.value); setSel(0); }}
          onKeyDown={(e) => {
            if (e.key === "Escape") setQ(null);
            if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(s + 1, hits.length - 1)); }
            if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(s - 1, 0)); }
            if (e.key === "Enter" && hits[sel]) go(hits[sel].page, hits[sel].ci);
          }} />
        <ul>{hits.map((h, i) => <li key={h.kind + h.label + i} className={i === sel ? "on" : ""} onMouseEnter={() => setSel(i)} onClick={() => go(h.page, h.ci)}>
          {h.label}<small>{h.kind}</small></li>)}{!hits.length && <li className="muted">Nothing found</li>}</ul>
      </div>
    </div>
  );
}
