// 0.7.0: the React pages as islands in the SolidJS shell. The shell's <ReactPage id=…> calls mountIsland: a React root
// in a div renders the page from RENDER with the same Ctx as up to 0.6.7, re-renders on store changes and unmounts
// when the shell shows another view. The pages are ported to SolidJS one by one in later 0.7.x.
import { lazy, StrictMode, Suspense, useSyncExternalStore } from "react";
import { createRoot } from "react-dom/client";
import type { Json } from "./api";
import { CalcHost, openTheory } from "./components/Calc";
import { NewProject } from "./NewProject";
import { STEPS, TutorialCard } from "./Tutorial";
import * as P from "./pages/Pages";
import { DashboardPage } from "./pages/Dashboard";
import { MapPage } from "./pages/kmaps";
import { SealsPage } from "./pages/kseals";
import { DrawingsPage } from "./pages/drawings";
import { pageTab } from "./pages/common";
import { ANALYSIS_NOTE_STAGES, AnalysisBanner, PROVISIONAL_STAGES, ProvisionalBanner, StageFoot, stageOfPage, useStages } from "./workflow";
import { isStale, open, run, runKey, setProject, start, store, type State } from "./store";

// Heavy pages load on first use so the app starts quickly.
const ImpellerFEAPage = lazy(() => import("./pages/ImpellerFEA").then((m) => ({ default: m.ImpellerFEAPage })));
const CfdPage = lazy(() => import("./pages/Cfd").then((m) => ({ default: m.CfdPage })));
const DynamicsPage = lazy(() => import("./pages/Dynamics").then((m) => ({ default: m.DynamicsPage })));
const MechRunTestPage = lazy(() => import("./pages/MechRunTest").then((m) => ({ default: m.MechRunTestPage })));
const ShopTestsPage = lazy(() => import("./pages/ShopTests").then((m) => ({ default: m.ShopTestsPage })));
const PerfTestPage = lazy(() => import("./pages/PerfTest").then((m) => ({ default: m.PerfTestPage })));

const nav = (id: string) => open(id);
export const RENDER: Record<string, (c: P.Ctx) => JSX.Element> = {
  project: (c) => <P.ProjectPage {...c} />, import: (c) => <P.ImportPage {...c} open={nav} />,
  gas: (c) => <P.GasCasesPage {...c} />, cases: (c) => <P.CaseBookPage {...c} open={nav} />, thermo: (c) => <P.ThermoPage {...c} />,
  compressor: (c) => <MapPage {...c} />, allcases: (c) => <P.AllCasesPage {...c} open={nav} />,
  datasheet: (c) => <P.DatasheetPage {...c} open={nav} />, impellers: (c) => <P.ImpellerPage {...c} />, impfea: (c) => <ImpellerFEAPage {...c} />, cfd: (c) => <CfdPage {...c} />, rotor: (c) => <P.RotorPage {...c} />,
  bearings: (c) => <P.BearingsSealsPage {...c} />, seals: (c) => <SealsPage {...c} />, lateral: (c) => <P.LateralPage {...c} />, torsional: (c) => <P.TorsionalPage {...c} />, dynamics: (c) => <DynamicsPage {...c} />,
  materials: (c) => <P.MaterialsPage {...c} />, aux: (c) => <P.AuxPage {...c} />, optimize: (c) => <P.OptimizePage {...c} />, drawings: (c) => <DrawingsPage {...c} />,
  shoptest: (c) => <ShopTestsPage {...c} />, mrt: (c) => <MechRunTestPage {...c} />, perftest: (c) => <PerfTestPage {...c} />, verify: (c) => <P.VerificationPage {...c} open={nav} />, reports: (c) => <P.ReportsPage {...c} />,
};

/** Theory page for each module page (the handbook opens on the module the user came from). */
export const THEORY_OF: Record<string, string> = Object.fromEntries(["thermo", "compressor", "materials", "impellers", "impfea", "cfd", "rotor", "bearings", "shoptest", "lateral", "torsional", "dynamics", "mrt", "perftest", "optimize"].map((k) => [k, k]).concat([["aux", "auxiliary"], ["seals", "bearings"], ["import", "cases"], ["cases", "cases"], ["allcases", "cases"], ["datasheet", "cases"], ["drawings", "drawings"], ["model3d", "drawings"]]));
export const theoryFor = (page: string) => openTheory(THEORY_OF[page] ?? undefined);

const useStore = (): State => useSyncExternalStore(store.subscribe, store.get);

/** The page props, as App.tsx passed them up to 0.6.7. */
export function ctxOf(s: State): P.Ctx {
  return { schema: s.schema, project: s.project, setProject, results: s.results, casing: s.casing, setCasing: (n: number) => store.set({ casing: n }),
    run, running: s.running, savedId: s.savedId, setSavedId: (n: number | null) => store.set({ savedId: n }), caseIdx: s.caseIdx,
    setCaseIdx: (n: number) => store.set({ caseIdx: n }), setResults: (r: Json, p: Json) => store.set({ results: r, ranWith: runKey(p) }), open: nav, stale: isStale(s) };
}

/** A view page: the stage banners, the page and Back / Next, as the 0.6 workspace showed them. */
function Page({ id, render }: { id: string; render: string }) {
  const s = useStore();
  const ctx = ctxOf(s);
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
function Dashboard({ ctx }: { ctx: P.Ctx }) {
  const stages = useStages(ctx.project, ctx.results, !!ctx.stale);
  return <DashboardPage {...ctx} open={nav} stale={!!ctx.stale} stages={stages} />;
}

/** Things the shell shows that are still React: the formula cards and theory handbook, and the guided tour card. */
function Overlay() {
  const s = useStore();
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
  if (tab && !pageTab.next) pageTab.next = tab;
  const root = createRoot(el);
  root.render(<StrictMode><Island id={id} /></StrictMode>);
  return () => { setTimeout(() => root.unmount(), 0); };
}
