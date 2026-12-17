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
  "g-reports": { t: "Reports", what: "The calculation report and the results as files. They are made from the current inputs and results.", how: ["File › Export lists every export in one place; File › Print (Ctrl+P) prints this view or the whole project, or saves it as PDF."] },
  "g-tests": { t: "Tests", what: "The shop tests of the machine: balancing and overspeed, the API 617 mechanical running test and the ASME PTC 10 performance test, and the optimisation studies." },
  "g-theme": { t: "Look", what: "Theme (Auto follows Windows, Light, Dark), text size and the zoom of the page area.", how: ["The zoom is also on the status bar.", "Ctrl+F1 collapses the ribbon to its tab names."] },
  "g-window": { t: "Window", what: "Parts of the window: the ribbon, the Tell Me box and the dashboard." },
  "g-help": { t: "Help", what: "Getting started, the glossary of compressor terms, the keyboard shortcuts, the theory handbook, the guided tutorial and what CentriForge is for." },
  "g-ai": { t: "AI Link", what: "Your own AI assistant (Claude Desktop or Claude Code, through MCP) works on the project open here: it reads inputs, cases, results and calculation steps, explains checks, changes inputs and runs the analysis. Every change is one Undo step and a note says what it did; nothing is saved unless you ask. Off until you switch it on; only programs on this computer can reach it." },
  "g-tools3d": { t: "3D Tools", what: "Shown while the 3D model is in view: download it as STEP or STL." },
  "g-toolsdwg": { t: "Sheet Tools", what: "Shown while the drawings are in view: download the drawing set as DXF, DWG or PDF." },
};

const WINDOW: Record<string, Topic> = {
  tellme: { t: "Tell Me", what: "Finds any command, view, operating case or input by name and runs or opens it.", how: ["Ctrl+K or Alt+Q opens it; type part of a name.", "↑ ↓ move, Enter runs, Esc closes."] },
  viewbar: { t: "View bar", what: "Every view of the project, in workflow order: Setup and the dashboard, requirements, aero, mechanical, dynamics, auxiliaries, output and tests.",
    how: ["Click a view to open it.", "The dot beside each view: green all checks pass, amber attention, provisional or out of date, red a check fails, hollow not run yet."] },
  statusbar: { t: "Status bar", what: "Whether an analysis is running, the machine type, casings and cases, how many checks pass, the standard, the unit system and the zoom." },
  autosave: { t: "AutoSave", what: "Keeps a recovery copy of every open project with unsaved changes in the CentriForge data folder: once changes pause and every minute.", how: ["If CentriForge does not close normally, the next start offers to restore them (Restore N unsaved projects).", "A normal close removes the copies. It does not write your .cfproj file: Save (Ctrl+S) does."] },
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

/** Getting started (Help panel): a first project with the export gas example, one short step at a time. `act` names what the
 *  step's button does (helppanel.tsx); `view` the view it opens. */
export type GsStep = { t: string; text: string; act: string; label: string; view?: string };
export const GETTING_STARTED: GsStep[] = [
  { t: "Open the example", act: "example", label: "Open the example",
    text: "File › Home › Export gas compressor opens a complete project: natural gas, three operating cases and a VFD motor. Every module of the app has numbers for it." },
  { t: "Walk through Setup", act: "view", view: "setup", label: "Open Setup",
    text: "Setup lists the eight steps of a project: gas and duty, machine type, stages, casing and nozzles, rotor and bearings, seals, materials and the run. Each step shows the page that holds its inputs." },
  { t: "Run everything", act: "run", label: "Run all (F9)",
    text: "Run all works out every view in one pass, in about half a minute. The status bar counts the checks that pass; the dots in the view bar turn green, amber or red." },
  { t: "Read the dashboard", act: "view", view: "dashboard", label: "Open the dashboard",
    text: "The dashboard sums up the machine: configuration, speed, power, efficiency, the rotor and the open points. Click a tile to open the view behind it." },
  { t: "Check the performance map", act: "view", view: "compressor", label: "Open Maps",
    text: "Maps draws the speed lines between surge and choke with the operating cases on them. Look at the surge margin of each case and the guarantee point." },
  { t: "Look at the rotor", act: "view", view: "lateral", label: "Open Lateral",
    text: "Lateral shows the critical speeds on the Campbell diagram, the unbalance response and the stability (log decrement). The separation margins are checked against API 617." },
  { t: "Verify and export", act: "view", view: "verify", label: "Open Verify",
    text: "Verify lists every check with its value, criterion and reference. File › Export makes the calculation report, the drawings, the 3D model and the data workbook." },
  { t: "Save, and open another", act: "save", label: "Save (Ctrl+S)",
    text: "Save writes a .cfproj file. The + beside the document tabs opens a second project next to this one; each tab keeps its own results and undo history." },
];

/** Terms and symbols the app uses: symbol, name, unit ("–" dimensionless, "" none) and a one-line meaning; `view` is where it shows. */
export type Term = { sym: string; name: string; unit: string; def: string; view?: string };
const T = (sym: string, name: string, unit: string, def: string, view?: string): Term => ({ sym, name, unit, def, view });
export const GLOSSARY: Term[] = [
  // gas and thermodynamics
  T("p₁", "Suction pressure", "bar(a)", "Absolute pressure at the compressor inlet flange.", "gas"),
  T("p₂", "Discharge pressure", "bar(a)", "Absolute pressure at the discharge flange.", "gas"),
  T("T₁", "Suction temperature", "°C", "Gas temperature at the inlet flange, usually after the inlet scrubber.", "gas"),
  T("T₂", "Discharge temperature", "°C", "Gas temperature leaving the compressor; limited by seals, materials and process.", "thermo"),
  T("π", "Pressure ratio", "–", "Discharge over suction pressure, both absolute.", "thermo"),
  T("M", "Molar mass", "kg/kmol", "Mass of one kilomole of the gas mixture; light gases need more head for the same ratio.", "gas"),
  T("Z", "Compressibility factor", "–", "pv/RT: how far the real gas departs from an ideal gas at that state.", "thermo"),
  T("κ", "Isentropic exponent", "–", "The exponent of pvᵏ = const along an isentropic path; close to cp/cv for an ideal gas.", "thermo"),
  T("n", "Polytropic exponent", "–", "The exponent of the actual compression path pvⁿ = const between suction and discharge.", "thermo"),
  T("cp", "Specific heat at constant pressure", "kJ/(kg·K)", "Heat needed to raise one kilogram by one kelvin at constant pressure.", "thermo"),
  T("ρ", "Density", "kg/m³", "Mass per unit volume of the gas at a given pressure and temperature.", "thermo"),
  T("h", "Specific enthalpy", "kJ/kg", "Energy content of the flowing gas; the head is a difference of enthalpies.", "thermo"),
  T("s", "Specific entropy", "kJ/(kg·K)", "State property used to find the isentropic discharge state.", "thermo"),
  T("EOS", "Equation of state", "", "The model that gives the gas properties: Peng–Robinson, SRK, GERG-2008 and others.", "gas"),
  T("Tdew", "Dew point", "°C", "Temperature at which liquid first drops out of the gas at a given pressure.", "aux"),
  // flow and aero
  T("ṁ", "Mass flow", "kg/s", "Mass of gas through the machine per second; the same in every stage of a section.", "gas"),
  T("Q₁", "Actual inlet volume flow", "m³/h", "Volume flow at suction conditions; it sets the size of the first impeller.", "compressor"),
  T("Hp", "Polytropic head", "kJ/kg", "Useful energy given to each kilogram along the polytropic path; sets the number of stages.", "compressor"),
  T("ηp", "Polytropic efficiency", "%", "Polytropic head over the work actually put in; comparable between stages and ratios.", "compressor"),
  T("ηs", "Isentropic efficiency", "%", "Isentropic head over the work put in; depends on the pressure ratio.", "thermo"),
  T("P", "Shaft power", "kW", "Power taken at the coupling: gas power plus mechanical losses.", "compressor"),
  T("N", "Speed", "rpm", "Rotor speed; rated speed is the speed of the guarantee point.", "compressor"),
  T("MCS", "Maximum continuous speed", "rpm", "Highest speed for continuous running, usually 105 % of rated; trip is above it.", "lateral"),
  T("u₂", "Tip speed", "m/s", "Peripheral speed at the impeller outlet, π·D₂·N/60; sets the head per stage and the stress.", "impellers"),
  T("Mu", "Machine Mach number", "–", "Tip speed over the speed of sound at inlet; high values narrow the map.", "compressor"),
  T("φ", "Flow coefficient", "–", "Q / (π/4 · D₂² · u₂): how large the flow is for the impeller size.", "impellers"),
  T("ψ", "Head coefficient", "–", "Hp / u₂²: how much head the impeller makes for its tip speed.", "impellers"),
  T("σ", "Slip factor", "–", "How far the gas leaving the impeller lags the blade angle.", "impellers"),
  T("β₂", "Blade outlet angle", "°", "Angle of the impeller blades at the outlet; backswept blades give a stable, flatter curve.", "impellers"),
  T("D₂", "Impeller diameter", "mm", "Outer diameter of the impeller.", "impellers"),
  T("b₂", "Impeller outlet width", "mm", "Axial width of the flow passage at the impeller outlet.", "impellers"),
  T("SM", "Surge margin", "%", "Distance from surge at the same speed, in % of flow (Q₁ − Q₁,surge) / Q₁.", "compressor"),
  T("", "Surge line", "", "Low-flow limit of the map where the flow becomes unstable and reverses.", "compressor"),
  T("", "Control line", "", "Set line of the anti-surge controller, a margin to the right of surge; the recycle valve opens on it.", "dynamics"),
  T("", "Choke (stonewall)", "", "High-flow limit where a passage reaches sonic speed and the head falls away.", "compressor"),
  T("TD", "Turndown", "%", "How far the flow can fall at constant head before reaching the control line.", "compressor"),
  T("", "Section", "", "The impellers between two process nozzles; each section has its own suction state.", "cases"),
  T("", "Bundle", "", "One rotor build of a case book; its cases share the impellers.", "cases"),
  T("", "Case book", "", "The operating cases of a datasheet, grouped by bundle and section.", "cases"),
  // rotor and dynamics
  T("Nc", "Critical speed", "rpm", "Speed at which the rotor runs at one of its lateral natural frequencies.", "lateral"),
  T("SMc", "Separation margin", "%", "Distance between a critical speed and the operating speed range required by API 617.", "lateral"),
  T("AF", "Amplification factor", "–", "Sharpness of a resonance peak in the unbalance response; above 2.5 a margin is needed.", "lateral"),
  T("δ", "Logarithmic decrement", "–", "How fast a free vibration dies out; positive is stable, API 617 sets the minimum.", "lateral"),
  T("Qa", "Aerodynamic cross-coupling", "N/m", "Destabilising stiffness from the gas forces at impellers and seals (Wachel's estimate).", "lateral"),
  T("Kxx, Cxx", "Bearing stiffness and damping", "N/m, N·s/m", "Coefficients of the oil film that support the rotor in the lateral model.", "bearings"),
  T("Ua", "Residual unbalance", "g·mm", "Unbalance left after balancing; API 617 sets the limit from mass and speed.", "shoptest"),
  T("", "Campbell diagram", "", "Natural frequencies against speed with the 1×, 2× excitation lines; crossings are criticals.", "lateral"),
  T("fn", "Torsional natural frequency", "Hz", "A twisting mode of the train: motor, couplings, gear and compressor.", "torsional"),
  T("L/D", "Length to diameter ratio", "–", "Bearing length over journal diameter; also bearing span over shaft diameter for the rotor.", "bearings"),
  T("hmin", "Minimum oil film", "µm", "Thinnest oil film in a bearing at load; checked against the criterion.", "bearings"),
  // mechanical and materials
  T("Sy", "Yield strength", "MPa", "Stress at which a material starts to deform permanently.", "materials"),
  T("Su", "Tensile strength", "MPa", "Highest engineering stress a material carries before it breaks.", "materials"),
  T("HRC", "Hardness", "HRC", "Rockwell C hardness; ISO 15156 limits it for sour service.", "materials"),
  T("pH₂S", "H₂S partial pressure", "kPa", "Pressure share of hydrogen sulphide; above 0.3 kPa the gas counts as sour.", "materials"),
  T("MDMT", "Minimum design metal temperature", "°C", "Coldest metal temperature the part is designed for; sets the impact test.", "materials"),
  T("SF", "Safety factor", "–", "Allowable over actual stress, or the fatigue factor of the shaft.", "rotor"),
  T("DGS", "Dry gas seal", "", "Shaft seal running on a thin gas film; the seal gas must stay above its dew point.", "bearings"),
  T("", "Labyrinth", "", "A row of teeth with a small clearance that throttles leakage at eyes, interstage and piston.", "bearings"),
  T("", "Balance piston", "", "A drum at the discharge end that takes most of the axial thrust of the impellers.", "rotor"),
  T("cr", "Radial clearance", "mm", "Gap between the rotating and the stationary part on the radius.", "drawings"),
  // tests and standards
  T("MRT", "Mechanical running test", "", "API 617 shop test: four hours at maximum continuous speed with vibration limits.", "mrt"),
  T("PTC 10", "ASME performance test code", "", "Shop performance test: Type 1 with the specified gas, Type 2 with a substitute gas.", "perftest"),
  T("API 617", "Axial and centrifugal compressors", "", "The API standard the checks of this app follow for process gas compressors.", "verify"),
];
export const SHORTCUTS: [string, string][] = [
  ["Ctrl+K · Alt+Q", "Tell Me: find a command, view, case or input"], ["F9", "Run all"], ["Ctrl+S", "Save"], ["Ctrl+Shift+S", "Save As"], ["Ctrl+O", "Open"],
  ["Ctrl+N", "New project (File › New)"], ["Ctrl+P", "Print (File › Print)"], ["F1", "Theory handbook for the view in front of you"], ["Ctrl+F1", "Collapse or pin the ribbon"],
  ["Ctrl+= · Ctrl+-", "Zoom the page in or out"], ["Esc", "Close a dialog, the File page or Tell Me"], ["Alt+F", "File page"],
];
