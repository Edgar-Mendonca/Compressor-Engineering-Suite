// 0.7.0: the React pages as islands in the SolidJS shell. The shell's <ReactPage id=…> calls mountIsland: a React root
// in a div renders the page from RENDER with the same Ctx as up to 0.6.7, re-renders on store changes and unmounts
// when the shell shows another view. The pages are ported to SolidJS one by one in later 0.7.x.
import { lazy, StrictMode, Suspense, useMemo, useRef, useSyncExternalStore, type ComponentType } from "react";
import { createRoot } from "react-dom/client";
import type { Json } from "./api";
import { CalcHost, openTheory } from "./components/Calc";
import { loadKatex } from "./components/katexLazy";
import { NewProject } from "./NewProject";
import { STEPS, TutorialCard } from "./Tutorial";
import { pageTab, PageTabCtx, type Ctx } from "./pages/common";
import { ANALYSIS_NOTE_STAGES, AnalysisBanner, PROVISIONAL_STAGES, ProvisionalBanner, StageFoot, stageOfPage, useStages } from "./workflow";
import { isStale, open, run, runKey, setProject, start, store, type State } from "./store";

// Every module page is its own chunk, loaded on first use, so the app starts with the shell and the dashboard only;
// the chunks are fetched in the background once the window is idle (preloadPages), so a view opens without a wait.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type PageMod = Record<string, any>;
const LOADERS: Record<string, () => Promise<PageMod>> = {
  kbasis: () => import("./pages/kbasis"), kcasebook: () => import("./pages/kcasebook"), kallcases: () => import("./pages/kallcases"),
  design: () => import("./pages/design"), kmaps: () => import("./pages/kmaps"), impeller: () => import("./pages/impeller"),
  ImpellerFEA: () => import("./pages/ImpellerFEA"), Cfd: () => import("./pages/Cfd"), mechanical: () => import("./pages/mechanical"),
  kseals: () => import("./pages/kseals"), rotordynamics: () => import("./pages/rotordynamics"), Dynamics: () => import("./pages/Dynamics"),
  Materials: () => import("./pages/Materials"), kaux: () => import("./pages/kaux"), koptverify: () => import("./pages/koptverify"),
  drawings: () => import("./pages/drawings"), ShopTests: () => import("./pages/ShopTests"), MechRunTest: () => import("./pages/MechRunTest"),
  PerfTest: () => import("./pages/PerfTest"), kreports: () => import("./pages/kreports"), Dashboard: () => import("./pages/Dashboard"),
};
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const lazyPage = (mod: string, name: string) => lazy<ComponentType<any>>(() => LOADERS[mod]().then((m) => ({ default: m[name] })));
const DashboardPage = lazyPage("Dashboard", "DashboardPage");
const ProjectPage = lazyPage("kbasis", "ProjectPage"), GasCasesPage = lazyPage("kbasis", "GasCasesPage");
const ImportPage = lazyPage("kcasebook", "ImportPage"), CaseBookPage = lazyPage("kcasebook", "CaseBookPage");
const AllCasesPage = lazyPage("kallcases", "AllCasesPage"), DatasheetPage = lazyPage("kallcases", "DatasheetPage");
const ThermoPage = lazyPage("design", "ThermoPage"), MapPage = lazyPage("kmaps", "MapPage"), ImpellerPage = lazyPage("impeller", "ImpellerPage");
const ImpellerFEAPage = lazyPage("ImpellerFEA", "ImpellerFEAPage"), CfdPage = lazyPage("Cfd", "CfdPage");
const RotorPage = lazyPage("mechanical", "RotorPage"), BearingsSealsPage = lazyPage("mechanical", "BearingsSealsPage"), SealsPage = lazyPage("kseals", "SealsPage");
const LateralPage = lazyPage("rotordynamics", "LateralPage"), TorsionalPage = lazyPage("rotordynamics", "TorsionalPage"), DynamicsPage = lazyPage("Dynamics", "DynamicsPage");
const MaterialsPage = lazyPage("Materials", "MaterialsPage"), AuxPage = lazyPage("kaux", "AuxPage");
const OptimizePage = lazyPage("koptverify", "OptimizePage"), VerificationPage = lazyPage("koptverify", "VerificationPage");
const DrawingsPage = lazyPage("drawings", "DrawingsPage"), ShopTestsPage = lazyPage("ShopTests", "ShopTestsPage");
const MechRunTestPage = lazyPage("MechRunTest", "MechRunTestPage"), PerfTestPage = lazyPage("PerfTest", "PerfTestPage"), ReportsPage = lazyPage("kreports", "ReportsPage");

/** Fetch every page chunk (and KaTeX) in the background, one at a time while the browser is idle. */
let preloaded = false;
export function preloadPages(): void {
  if (preloaded) return;
  preloaded = true;
  const idle = (f: () => void) => ("requestIdleCallback" in window ? (window as Window).requestIdleCallback(f, { timeout: 3000 }) : setTimeout(f, 200));
  const queue: (() => Promise<unknown>)[] = [LOADERS.Dashboard, loadKatex, ...Object.values(LOADERS)];
  const next = () => { const f = queue.shift(); if (f) idle(() => { f().catch(() => undefined).finally(next); }); };
  next();
}

const nav = (id: string) => open(id);
export const RENDER: Record<string, (c: Ctx) => JSX.Element> = {
  project: (c) => <ProjectPage {...c} />, import: (c) => <ImportPage {...c} open={nav} />,
  gas: (c) => <GasCasesPage {...c} />, cases: (c) => <CaseBookPage {...c} open={nav} />, thermo: (c) => <ThermoPage {...c} />,
  compressor: (c) => <MapPage {...c} />, allcases: (c) => <AllCasesPage {...c} open={nav} />,
  datasheet: (c) => <DatasheetPage {...c} open={nav} />, impellers: (c) => <ImpellerPage {...c} />, impfea: (c) => <ImpellerFEAPage {...c} />, cfd: (c) => <CfdPage {...c} />, rotor: (c) => <RotorPage {...c} />,
  bearings: (c) => <BearingsSealsPage {...c} />, seals: (c) => <SealsPage {...c} />, lateral: (c) => <LateralPage {...c} />, torsional: (c) => <TorsionalPage {...c} />, dynamics: (c) => <DynamicsPage {...c} />,
  materials: (c) => <MaterialsPage {...c} />, aux: (c) => <AuxPage {...c} />, optimize: (c) => <OptimizePage {...c} />, drawings: (c) => <DrawingsPage {...c} />,
  shoptest: (c) => <ShopTestsPage {...c} />, mrt: (c) => <MechRunTestPage {...c} />, perftest: (c) => <PerfTestPage {...c} />, verify: (c) => <VerificationPage {...c} open={nav} />, reports: (c) => <ReportsPage {...c} />,
};

/** Theory page for each module page (the handbook opens on the module the user came from). */
export const THEORY_OF: Record<string, string> = Object.fromEntries(["thermo", "compressor", "materials", "impellers", "impfea", "cfd", "rotor", "bearings", "shoptest", "lateral", "torsional", "dynamics", "mrt", "perftest", "optimize"].map((k) => [k, k]).concat([["aux", "auxiliary"], ["seals", "bearings"], ["import", "cases"], ["cases", "cases"], ["allcases", "cases"], ["datasheet", "cases"], ["drawings", "drawings"], ["model3d", "drawings"]]));
export const theoryFor = (page: string) => openTheory(THEORY_OF[page] ?? undefined);

/** The store fields `keys` (a new object only when one of them changes): a page does not re-render on window-only
 *  changes (toasts, draft autosave, zoom, theme, the run clock, other tabs). */
function useStoreSlice<K extends keyof State>(keys: readonly K[]): Pick<State, K> {
  const ref = useRef<Pick<State, K> | null>(null);
  const get = () => {
    const s = store.get(), prev = ref.current;
    if (prev && keys.every((k) => prev[k] === s[k])) return prev;
    const next = {} as Pick<State, K>;
    for (const k of keys) next[k] = s[k];
    ref.current = next;
    return next;
  };
  return useSyncExternalStore(store.subscribe, get);
}
const PAGE_KEYS = ["schema", "project", "results", "ranWith", "running", "savedId", "casing", "caseIdx", "error"] as const;
type PageState = Pick<State, (typeof PAGE_KEYS)[number]>;

/** The page props, as App.tsx passed them up to 0.6.7. */
export function ctxOf(s: PageState): Ctx {
  return { schema: s.schema, project: s.project, setProject, results: s.results, casing: s.casing, setCasing: (n: number) => store.set({ casing: n }),
    run, running: s.running, savedId: s.savedId, setSavedId: (n: number | null) => store.set({ savedId: n }), caseIdx: s.caseIdx,
    setCaseIdx: (n: number) => store.set({ caseIdx: n }), setResults: (r: Json, p: Json) => store.set({ results: r, ranWith: runKey(p) }), open: nav,
    stale: isStale(s as State) };
}

/** A view page: the stage banners, the page and Back / Next, as the 0.6 workspace showed them. */
function Page({ id, render }: { id: string; render: string }) {
  const s = useStoreSlice(PAGE_KEYS);
  const ctx = useMemo(() => ctxOf(s), [s]);
  const stage = stageOfPage(render);
  if (!s.project || !s.schema) return <p className="muted">{s.error ? "" : "Loading…"}</p>;
  return (
    <>
      {stage && PROVISIONAL_STAGES.includes(stage.id) && <ProvisionalBanner project={s.project} open={nav} />}
      {stage && ANALYSIS_NOTE_STAGES.includes(stage.id) && <AnalysisBanner results={s.results} />}
      <Suspense fallback={<p className="muted">Loading module…</p>}>
        {render === "dashboard" ? <Dashboard ctx={ctx} /> : RENDER[render](ctx)}
      </Suspense>
      {id !== "dashboard" && <StageFoot page={render} open={nav} />}
    </>
  );
}
function Dashboard({ ctx }: { ctx: Ctx }) {
  const stages = useStages(ctx.project, ctx.results, !!ctx.stale);
  return <DashboardPage {...ctx} open={nav} stale={!!ctx.stale} stages={stages} />;
}

/** Things the shell shows that are still React: the formula cards and theory handbook, and the guided tour card. */
const OVERLAY_KEYS = ["tour", "project", "backstage", "running"] as const;
function Overlay() {
  const s = useStoreSlice(OVERLAY_KEYS);
  return (
    <>
      <CalcHost />
      {s.tour !== null && s.project && !s.backstage && <TutorialCard step={s.tour} setStep={(n) => store.set({ tour: n })} open={nav}
        run={() => s.project && run(s.project)} running={s.running} />}
    </>
  );
}

/** File › New: the guided new-project flow of 0.6, inline on the File page. */
function NewIsland() {
  return <NewProject onClose={() => store.set({ backstage: "home" })} onCreate={(p) => { store.set({ tour: null }); start(p); }} />;
}

/** Island ids: a view page ("view:<view id>:<page id>"), or one of the named islands. */
function Island({ id }: { id: string }) {
  if (id === "overlay") return <Overlay />;
  if (id === "new") return <NewIsland />;
  const [, view, page] = id.split(":");
  return <Page id={view} render={page} />;
}

export const TOUR_FIRST = STEPS[0].page;

/** Mount a React island in `el`; returns the unmount. `tab` opens the page on that tab of its ModulePage. */
export function mountIsland(el: HTMLElement, id: string, tab?: string): () => void {
  const asked = { next: pageTab.next || tab || "" };
  pageTab.next = "";
  const root = createRoot(el);
  root.render(<StrictMode><PageTabCtx.Provider value={asked}><Island id={id} /></PageTabCtx.Provider></StrictMode>);
  preloadPages();
  return () => { setTimeout(() => root.unmount(), 0); };
}
