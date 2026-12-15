// One help table (Plan's help.tsx way): every ? button and help card reads it. The views come from modules.ts
// (what the module is for, how to use it); the ribbon groups and the window's own parts are written here.
import { VIEWS, aboutView } from "./views";

export type Topic = { t: string; what: string; how?: string[]; tip?: string };

const RIBBON: Record<string, Topic> = {
  "g-run": { t: "Run", what: "Runs the engineering analysis. One run updates every module: thermodynamics, selection, mechanics, rotordynamics, materials, geometry and the checklist.",
    how: ["Run all (F9) runs everything with the current inputs. The status bar shows the time; Cancel stops it.", "Run stage runs what the view in front of you needs: the run of all cases on All cases and the Performance datasheet, the analysis elsewhere.",
      "Rerun changed runs only when the inputs changed since the last run.", "Checks opens the verification checklist; the red count is the number of failed checks."],
    tip: "The view bar dots follow the run: green pass, amber attention or provisional, red fail, hollow not run." },
  "g-case": { t: "Case", what: "The scope of the analysis: the bundle and section of the case book, and the operating case the pages highlight.",
    how: ["Changing the bundle or section hands it to the analysis and runs it (as the scope switcher of 0.6.2).", "The case only changes which case the pages show; it does not run anything.",
      "Projects without a case book show only the case list. Machines with several casings show the casing list."] },
  "g-project": { t: "Project", what: "Start, open and save projects.", how: ["Setup lists the steps of a project set-up; each opens the page that holds it.", "New starts the guided new-project flow on the File page.", "Open reads a .cfproj file; Save writes it (Ctrl+S), Save As asks for a new name (Ctrl+Shift+S)."] },
  "g-overview": { t: "Overview", what: "The pages that sum up the project: the dashboard, the verification checklist and the reports." },
  "g-views": { t: "Views", what: "The views of this discipline. Each opens in the window, as the view bar on the left does." },
  "g-req": { t: "Requirements", what: "The inputs every later stage uses: design basis, datasheet import, gas and operating cases, and the case book." },
  "g-casebook": { t: "Performance report", what: "The performance report of every case of the case book, as Word, PDF or Excel. The server runs all cases again for it.", how: ["Needs a case book (import a datasheet first)."] },
  "g-rotorexp": { t: "Rotor CAD", what: "The rotor as a solid for CAD (STEP, needs CadQuery on the server) or a mesh (STL)." },
  "g-dwgexp": { t: "Export drawings", what: "The drawing set (general arrangement, cross-section, rotor, stator, nozzle schedule) as DXF, DWG or PDF.", how: ["DWG needs the free ODA File Converter (set its path in File › Options)."] },
  "g-3dexp": { t: "Export 3D model", what: "The 3D model as STEP (an assembly of named solids for any CAD program) or STL (a mesh)." },
  "g-reports": { t: "Reports", what: "The calculation report and the results as files. They are made from the current inputs and results.", how: ["File › Export lists every export in one place; File › Print opens the reports page."] },
  "g-tests": { t: "Tests", what: "The shop tests of the machine: balancing and overspeed, the API 617 mechanical running test and the ASME PTC 10 performance test, and the optimisation studies." },
  "g-theme": { t: "Look", what: "Theme (Auto follows Windows, Light, Dark), text size and the zoom of the page area.", how: ["The zoom is also on the status bar.", "Ctrl+F1 collapses the ribbon to its tab names."] },
  "g-window": { t: "Window", what: "Parts of the window: the ribbon, the Tell Me box and the dashboard." },
  "g-help": { t: "Help", what: "Getting started, the glossary of compressor terms, the keyboard shortcuts, the theory handbook, the guided tutorial and what CentriForge is for." },
  "g-tools3d": { t: "3D Tools", what: "Shown while the 3D model is in view: download it as STEP or STL." },
  "g-toolsdwg": { t: "Sheet Tools", what: "Shown while the drawings are in view: download the drawing set as DXF, DWG or PDF." },
};

const WINDOW: Record<string, Topic> = {
  tellme: { t: "Tell Me", what: "Finds any command, view, operating case or input by name and runs or opens it.", how: ["Ctrl+K or Alt+Q opens it; type part of a name.", "↑ ↓ move, Enter runs, Esc closes."] },
  viewbar: { t: "View bar", what: "Every view of the project, in workflow order: Setup and the dashboard, requirements, aero, mechanical, dynamics, auxiliaries, output and tests.",
    how: ["Click a view to open it.", "The dot beside each view: green all checks pass, amber attention, provisional or out of date, red a check fails, hollow not run yet."] },
  statusbar: { t: "Status bar", what: "Whether an analysis is running, the machine type, casings and cases, how many checks pass, the standard, the unit system and the zoom." },
  autosave: { t: "AutoSave", what: "Keeps a recovery copy of the open project: in this computer's browser storage after every change, and on the server every two minutes.", how: ["File › Home offers the copy back (Continue / Recover autosave) after a crash.", "It does not write your .cfproj file: Save (Ctrl+S) does."] },
  "file-home": { t: "File › Home", what: "Start a project from a template or the tutorial, reopen a recent one, and check for updates." },
  "file-export": { t: "Export", what: "Every file CentriForge makes from the open project: reports, data, drawings, 3D models and the project file." },
  "file-options": { t: "Options", what: "Theme, text size, zoom, AutoSave and the DWG converter." },
  whatis: { t: "What is CentriForge?", what: "A centrifugal compressor engineering suite: thermodynamics, selection, mechanical design, rotordynamics, materials, drawings and verification in one traceable workflow, from the client datasheet to the shop tests.",
    how: ["Each view is one module; each result can be traced to its formula (click an underlined result).", "Every check is listed in Verification with its reference.", "Preliminary engineering: not a certificate of compliance."] },
};

export const HELP: Record<string, Topic> = {
  ...Object.fromEntries(VIEWS.map((v) => { const a = aboutView(v.id); return [v.id, { t: a.title, what: a.what, how: a.how ? [a.how] : [] }]; })),
  ...RIBBON, ...WINDOW,
};

export const GETTING_STARTED: [string, string][] = [
  ["1 · Start a project", "File › Home: pick a template (the export gas compressor is the reference case of every module), the tutorial, or New for a blank project with a guided set-up."],
  ["2 · Enter the requirements", "Basis (design limits and criteria), Gas and the operating cases, or Import a client datasheet (PDF or Excel) into the case book."],
  ["3 · Run", "Home › Run all (F9). One run updates every view; the dots in the view bar show what passes, needs attention or fails."],
  ["4 · Work down the views", "Aero (maps), Mechanical (impellers, rotor, bearings), Dynamics (lateral, torsional, transients), Auxiliaries. Underlined results open their formula with the numbers."],
  ["5 · Check and issue", "Verify lists every check with its reference. Drawings and the 3D model, then File › Export for the report, drawings and models."],
];

export const GLOSSARY: [string, string][] = [
  ["Polytropic head (Hp)", "The useful energy given to each kilogram of gas along a polytropic path, in kJ/kg. It sets the number of impellers and the speed."],
  ["Polytropic efficiency (ηp)", "Polytropic head over the actual work input. Independent of pressure ratio, so stages can be compared."],
  ["Surge", "The low-flow limit of the map where the flow reverses periodically. The surge line joins the surge points of all speeds."],
  ["Surge margin", "How far a case is from surge at its speed, in % of flow. API 617 and most clients ask for 10 % or more at rated."],
  ["Control line", "The anti-surge controller's set line, usually 10 % in flow to the right of surge; the recycle valve opens on it."],
  ["Turndown", "How far the flow can drop at constant head before the control line, in % of rated flow."],
  ["Stonewall (choke)", "The high-flow limit where the gas reaches sonic speed in a passage and head falls away."],
  ["Q/N", "Inlet volume flow over speed: points of equal Q/N on a fan law map are similar flows."],
  ["Tip speed (u₂)", "Impeller outlet peripheral speed π·D₂·N/60. It sets the head per stage and the disc stress."],
  ["Machine Mach number", "Tip speed over the inlet speed of sound; above about 0.9 the map narrows."],
  ["Flow coefficient (φ)", "Q / (π/4 · D₂² · u₂): the size of the impeller for its flow."],
  ["Head coefficient (ψ)", "Hp / u₂²: how much head the impeller makes for its tip speed."],
  ["MCS", "Maximum continuous speed, usually 105 % of rated speed. Trip speed is above it."],
  ["Critical speed", "A speed where the rotor runs at one of its lateral natural frequencies; separation margins keep it away from the operating range."],
  ["Separation margin (SM)", "The distance between a critical speed and the operating range, in % of speed, required by API 617 from the amplification factor."],
  ["Amplification factor (AF)", "How sharp a resonance peak is in the unbalance response; above 2.5 a separation margin is needed."],
  ["Log decrement (log dec)", "How fast a free vibration dies away. Positive means stable; API 617 Level I and Level II stability set the minimum."],
  ["Campbell diagram", "Natural frequencies against speed, with the excitation lines (1×, 2×…): crossings are critical speeds."],
  ["Torsional natural frequency", "A twisting mode of the whole train (motor, coupling, gear, compressor); margins to 1× and 2× line frequency are checked."],
  ["Dry gas seal", "The shaft seal running on a thin gas film; its seal gas must stay above the dew point (conditioning)."],
  ["Tilting-pad bearing", "The journal bearing type used in these machines; its stiffness and damping feed the rotordynamics."],
  ["PTC 10 Type 1 / Type 2", "ASME shop performance test with the specified gas (Type 1) or a substitute gas at similar conditions (Type 2)."],
  ["MRT", "Mechanical running test of API 617 8.3.2: four hours at MCS in the shop with vibration limits."],
  ["Bundle / section", "A case book groups cases by bundle (one rotor build) and section (impellers between nozzles)."],
];

export const SHORTCUTS: [string, string][] = [
  ["Ctrl+K · Alt+Q", "Tell Me: find a command, view, case or input"], ["F9", "Run all"], ["Ctrl+S", "Save"], ["Ctrl+Shift+S", "Save As"], ["Ctrl+O", "Open"],
  ["Ctrl+N", "New project (File › New)"], ["Ctrl+P", "Print (File › Print)"], ["F1", "Theory handbook for the view in front of you"], ["Ctrl+F1", "Collapse or pin the ribbon"],
  ["Ctrl+= · Ctrl+-", "Zoom the page in or out"], ["Esc", "Close a dialog, the File page or Tell Me"], ["Alt+F", "File page"],
];
