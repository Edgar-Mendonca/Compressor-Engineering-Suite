// One command registry (Plan's cmds.ts way): the ribbon, the title bar, the keys and Tell Me all run these.
// Each command does something real; features that come later (Send to Datum apps, AI Link) are not listed.
import { createSignal } from "solid-js";
import { download, download3d, downloadCasebookReport, downloadDrawings, type Json } from "../api";
import { saveBlob, saveProject, toast } from "../files";
import { runAllCases } from "../pages/allcases";
import { stageOfPage } from "../workflow";
import { TOUR_FIRST, theoryFor } from "../islands";
import { cancel, fileOpen, fileSave, hasBook, isStale, ls, open, run, setSize, setTheme, setZoom, store, tutorial } from "../store";
import { VIEWS, GROUP_NAMES, viewOf } from "./views";
import { gettingStarted, glossary, shortcuts, whatIs } from "./helpui";

export type Cmd = { id: string; label: string; icon: string; where: string; keys?: string; run: () => unknown; title?: string };

// ---- window state that commands change (kept between sessions where it helps)
export const [tab, setTab] = createSignal("home");
const [rmin, setRmin] = createSignal(ls.get("centriforge.ribbon-min") === "1");
export const ribbonMin = rmin;
export const toggleRibbon = () => { setRmin(!rmin()); ls.set("centriforge.ribbon-min", rmin() ? "1" : "0"); };
export const [tellMe, setTellMe] = createSignal(false);
export const REPO_FALLBACK = "Edgar-Mendonca/Compressor-Engineering-Suite";
export const [repo, setRepo] = createSignal(REPO_FALLBACK);

const P = () => store.get().project;
/** Runs f with the open project, or says that a project is needed. */
const withProject = (f: (p: Json) => unknown) => () => { const p = P(); if (!p) { toast({ text: "Start or open a project first (File › Home).", error: true }); store.set({ backstage: "home" }); return; } return f(p); };
const guard = (f: () => Promise<unknown>) => async () => { try { await f(); } catch (e) { toast({ text: (e as Error).message, error: true }); } };

export const backstage = (k: string | null) => store.set({ backstage: k });
export const runAll = withProject((p) => run(p));
/** Run stage: the run of all cases where the view needs it (case screening and performance with a case book), else the analysis
 *  (the engine runs every other stage in one pass). */
export const runStage = withProject((p) => {
  const st = stageOfPage(viewOf(store.get().page).page)?.id;
  if (hasBook() && (st === "screening" || st === "performance")) { toast({ text: "Running every case of the case book…" }); return runAllCases(p); }
  return run(p);
});
export const rerunChanged = withProject((p) => {
  if (store.get().results && !isStale()) return toast({ text: "Nothing changed since the last run." });
  return run(p);
});
export const theory = () => theoryFor(viewOf(store.get().page).page);
export const startTutorial = async () => {
  if (store.get().dirty && !confirm("The tutorial opens the export gas example in place of the open project, whose changes are not saved. Continue?")) return;
  await tutorial(TOUR_FIRST);
};
export const copyDiagnostics = async () => {
  const t = await (await fetch("/api/app/diagnostics")).text();
  try { await navigator.clipboard.writeText(t); toast({ text: "Diagnostics copied: paste them into your bug report." }); }
  catch { saveBlob(new Blob([t], { type: "text/plain" }), "centriforge-diagnostics.txt"); }
};
const link = (url: string) => () => window.open(url, "_blank", "noreferrer");

const C = (id: string, label: string, icon: string, where: string, run: () => unknown, keys?: string, title?: string): Cmd => ({ id, label, icon, where, run, keys, title });
const STATIC: Cmd[] = [
  // File
  C("filehome", "File page: Home", "home", "File", () => backstage("home"), "Alt+F"),
  C("new", "New project", "new", "File", () => backstage("new"), "Ctrl+N", "The guided set-up of a new project: name, driver, gas and design case"),
  C("open", "Open project…", "open", "File", () => fileOpen(), "Ctrl+O"),
  C("save", "Save", "save", "File", withProject(() => fileSave(false)), "Ctrl+S"),
  C("saveas", "Save As…", "saveas", "File", withProject(() => fileSave(true)), "Ctrl+Shift+S"),
  C("import", "Import a datasheet or project", "import", "File", () => backstage("import")),
  C("export", "Export: reports, drawings, 3D models", "export", "File", () => backstage("export")),
  C("print", "Print", "print", "File", () => backstage("print"), "Ctrl+P", "The reports page (the print preview comes in 0.7.3)"),
  C("options", "Options", "settings", "File", () => backstage("options")),
  C("updates", "Check for updates", "updates", "File", () => backstage("updates")),
  // Run
  C("runall", "Run all", "run", "Home › Run", runAll, "F9", "Run the analysis with the current inputs (F9)"),
  C("cancel", "Cancel the run", "fail", "Home › Run", () => cancel()),
  C("runstage", "Run stage", "run-stage", "Home › Run", runStage, undefined, "Run what this view needs: all cases on All cases and the datasheet, the analysis elsewhere"),
  C("rerun", "Rerun changed", "updates", "Home › Run", rerunChanged, undefined, "Run only if the inputs changed since the last run"),
  C("checks", "Checks: verification checklist", "check", "Home › Run", withProject(() => open("verify"))),
  // Exports
  C("x-report-pdf", "Calculation report (PDF)", "pdf", "Report › Export", withProject(guard(() => download("report.pdf", P())))),
  C("x-report-html", "Calculation report, printable (HTML)", "v-report", "Report › Export", withProject(guard(() => download("report.html", P())))),
  C("x-results-xlsx", "Results workbook (Excel)", "v-datasheet", "Report › Export", withProject(guard(() => download("results.xlsx", P())))),
  C("x-results-json", "Full results (JSON)", "export", "Report › Export", withProject(guard(() => download("results.json", P())))),
  C("x-cb-docx", "Performance report of all cases (Word)", "v-report", "Aero › Performance report", withProject(guard(() => (hasBook() ? downloadCasebookReport("docx", P()) : Promise.reject(new Error("The performance report of all cases needs a case book: import a datasheet first.")))))),
  C("x-cb-pdf", "Performance report of all cases (PDF)", "pdf", "Aero › Performance report", withProject(guard(() => (hasBook() ? downloadCasebookReport("pdf", P()) : Promise.reject(new Error("The performance report of all cases needs a case book: import a datasheet first.")))))),
  C("x-cb-xlsx", "Performance report of all cases (Excel)", "v-datasheet", "Aero › Performance report", withProject(guard(() => (hasBook() ? downloadCasebookReport("xlsx", P()) : Promise.reject(new Error("The performance report of all cases needs a case book: import a datasheet first.")))))),
  C("x-rotor-stl", "Rotor CAD (STL)", "stl", "Mechanical › Rotor CAD", withProject(guard(() => download("rotor.stl", P())))),
  C("x-rotor-step", "Rotor CAD (STEP)", "step3d", "Mechanical › Rotor CAD", withProject(guard(() => download("rotor.step", P())))),
  C("x-dxf", "Drawings (DXF)", "dxf", "Drawings › Export", withProject(guard(() => downloadDrawings("dxf", P())))),
  C("x-dwg", "Drawings (DWG)", "dxf", "Drawings › Export", withProject(guard(() => downloadDrawings("dwg", P())))),
  C("x-dpdf", "Drawings (PDF)", "pdf", "Drawings › Export", withProject(guard(() => downloadDrawings("pdf", P())))),
  C("x-step", "3D model (STEP)", "step3d", "Drawings › 3D model", withProject(guard(() => download3d("step", P())))),
  C("x-stl", "3D model (STL)", "stl", "Drawings › 3D model", withProject(guard(() => download3d("stl", P())))),
  C("x-project", "Project file (.cfproj)", "save", "File › Export", withProject((p) => saveProject(p, null))),
  // View
  C("theme-auto", "Theme: Auto (follows Windows)", "theme", "View › Look", () => setTheme("auto")),
  C("theme-light", "Theme: Light", "theme", "View › Look", () => setTheme("light")),
  C("theme-dark", "Theme: Dark", "theme", "View › Look", () => setTheme("dark")),
  C("size-small", "Text size: small", "zoom", "View › Look", () => setSize("small")),
  C("size-normal", "Text size: normal", "zoom", "View › Look", () => setSize("normal")),
  C("size-large", "Text size: large", "zoom", "View › Look", () => setSize("large")),
  C("zoom-in", "Zoom in", "zoom", "View › Zoom", () => setZoom(store.get().zoom + 10), "Ctrl+="),
  C("zoom-out", "Zoom out", "zoom", "View › Zoom", () => setZoom(store.get().zoom - 10), "Ctrl+-"),
  C("zoom-100", "Zoom 100 %", "zoom", "View › Zoom", () => setZoom(100)),
  C("ribbon", "Collapse or pin the ribbon", "axes", "View › Window", toggleRibbon, "Ctrl+F1"),
  C("tellme", "Tell me what you want to do", "search", "View › Window", () => setTellMe(true), "Ctrl+K"),
  // Help
  C("gs", "Getting started", "help", "Help", gettingStarted),
  C("glossary", "Glossary of compressor terms", "v-theory", "Help", glossary),
  C("shortcuts", "Keyboard shortcuts", "help", "Help", shortcuts),
  C("theory", "Theory handbook (this view)", "v-theory", "Help", theory, "F1"),
  C("tutorial", "Tutorial: the export gas example, step by step", "v-setup", "Help", startTutorial),
  C("whatis", "What is this tool?", "help", "Help", whatIs),
  C("issue", "Report an issue (GitHub)", "help", "Help", () => link(`https://github.com/${repo()}/issues/new`)()),
  C("releases", "Releases (GitHub)", "updates", "Help", () => link(`https://github.com/${repo()}/releases`)()),
  C("diag", "Copy diagnostics", "settings", "Help", copyDiagnostics),
];
const VIEW_CMDS: Cmd[] = VIEWS.map((v) => C(`view:${v.id}`, viewTitle(v.id), v.icon, `View bar › ${GROUP_NAMES[v.group]}`, withProject(() => open(v.id))));
function viewTitle(id: string) { return ({ project: "Design basis", import: "Datasheet import", gas: "Gas & operating cases", cases: "Case book", compressor: "Selection & maps", allcases: "All cases",
  thermo: "Thermodynamics", datasheet: "Performance datasheet", materials: "Material assessment", impellers: "Impeller design", impfea: "Impeller FEA validation", cfd: "CFD-lite flow",
  rotor: "Rotor, shaft & thrust", bearings: "Bearings & seals", shoptest: "Shop tests: balancing & overspeed", lateral: "Lateral & stability (Campbell)", torsional: "Torsional train",
  dynamics: "Transients & anti-surge", aux: "Lube oil & piping", drawings: "Drawings", model3d: "3D model", verify: "Verification", reports: "Reports & projects",
  mrt: "Mechanical running test", perftest: "Performance test (PTC 10)", optimize: "Optimisation", setup: "Setup", dashboard: "Project dashboard" } as Record<string, string>)[id] ?? id; }
export { viewTitle };

export const CMDS: Record<string, Cmd> = Object.fromEntries([...STATIC, ...VIEW_CMDS].map((c) => [c.id, c]));

/** Everything Tell Me searches: the commands, the views, and the open project's cases and input sections. */
export function allCommands(): Cmd[] {
  const s = store.get();
  const extra: Cmd[] = [];
  if (s.project) {
    const names: string[] = (s.results?.operating_points ?? s.project?.cases ?? []).map((x: Json, i: number) => x.case ?? x.name ?? `Case ${i + 1}`);
    names.forEach((n, i) => extra.push(C(`case:${i}`, `Case: ${n}`, "case", "Home › Case", () => { store.set({ caseIdx: i }); open("compressor"); })));
    const props = s.schema?.properties ?? {};
    const where: Record<string, string> = { gas: "gas", cases: "gas", case_book: "cases", datasheet: "datasheet", criteria: "project", driver: "project", design_basis: "project", materials: "materials",
      material_assessment: "materials", bearings: "bearings", seals: "bearings", lube: "aux", piping: "aux", rotor: "rotor", torsional: "torsional", dynamics: "dynamics", train: "torsional", shaft: "rotor", geometry: "drawings" };
    Object.keys(props).forEach((k) => extra.push(C(`input:${k}`, `Input: ${props[k].title ?? k.replace(/_/g, " ")}`, "v-basis", `Inputs › ${viewTitle(where[k] ?? "project")}`, () => open(where[k] ?? "project"))));
  }
  return [...STATIC, ...VIEW_CMDS, ...extra];
}
