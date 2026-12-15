// The 29 views of the view bar (design study 3.2), in the mock-up's order. `page` is the module page each one shows
// (modules.ts / islands RENDER); `tab` opens that page on one of its tabs.
import { MODULES } from "../modules";

export type View = { id: string; page: string; icon: string; label: string; group: string; tab?: string };
export const GROUP_NAMES: Record<string, string> = { start: "Home", req: "Requirements", aero: "Aero", mech: "Mechanical", dyn: "Dynamics",
  aux: "Auxiliaries", out: "Output", test: "Test" };

export const VIEWS: View[] = [
  { id: "setup", page: "project", icon: "v-setup", label: "Setup", group: "start" },
  { id: "dashboard", page: "dashboard", icon: "v-dashboard", label: "Dashboard", group: "start" },
  { id: "project", page: "project", icon: "v-basis", label: "Basis", group: "req" },
  { id: "import", page: "import", icon: "v-import", label: "Import", group: "req" },
  { id: "gas", page: "gas", icon: "v-gas", label: "Gas", group: "req" },
  { id: "cases", page: "cases", icon: "v-cases", label: "Case book", group: "req" },
  { id: "allcases", page: "allcases", icon: "v-allcases", label: "All cases", group: "aero" },
  { id: "thermo", page: "thermo", icon: "v-thermo", label: "Thermo", group: "aero" },
  { id: "compressor", page: "compressor", icon: "v-map", label: "Maps", group: "aero" },
  { id: "datasheet", page: "datasheet", icon: "v-datasheet", label: "Datasheet", group: "aero" },
  { id: "materials", page: "materials", icon: "v-material", label: "Materials", group: "mech" },
  { id: "impellers", page: "impellers", icon: "v-impeller", label: "Impellers", group: "mech" },
  { id: "impfea", page: "impfea", icon: "v-fea", label: "Imp. FEA", group: "mech" },
  { id: "cfd", page: "cfd", icon: "v-cfd", label: "CFD-lite", group: "mech" },
  { id: "rotor", page: "rotor", icon: "v-rotor", label: "Rotor", group: "mech" },
  { id: "bearings", page: "bearings", icon: "v-bearing", label: "Bearings", group: "mech" },
  { id: "seals", page: "seals", icon: "v-seal", label: "Seals", group: "mech" },
  { id: "shoptest", page: "shoptest", icon: "v-shoptest", label: "Shop tests", group: "mech" },
  { id: "lateral", page: "lateral", icon: "v-lateral", label: "Lateral", group: "dyn" },
  { id: "torsional", page: "torsional", icon: "v-torsion", label: "Torsional", group: "dyn" },
  { id: "dynamics", page: "dynamics", icon: "v-transient", label: "Transients", group: "dyn" },
  { id: "aux", page: "aux", icon: "v-lube", label: "Lube oil", group: "aux" },
  { id: "drawings", page: "drawings", icon: "v-drawing", label: "Drawings", group: "out", tab: "drawings" },
  { id: "model3d", page: "drawings", icon: "v-model3d", label: "3D model", group: "out", tab: "model3d" },
  { id: "verify", page: "verify", icon: "v-verify", label: "Verify", group: "out" },
  { id: "reports", page: "reports", icon: "v-report", label: "Report", group: "out" },
  { id: "mrt", page: "mrt", icon: "v-mrt", label: "Run test", group: "test" },
  { id: "perftest", page: "perftest", icon: "v-ptc10", label: "PTC 10", group: "test" },
  { id: "optimize", page: "optimize", icon: "v-optimise", label: "Optimise", group: "test" },
];

export const viewOf = (id: string) => VIEWS.find((v) => v.id === id) ?? VIEWS[1];
const SPECIAL: Record<string, [string, string, string]> = {
  setup: ["Setup", "The project set up in eight steps: project, machine type, datasheet, gas, cases, train, standards, finish. Each step opens the page that holds it.",
    "Work down the steps on the right; each one can be skipped and reopened from Setup at any time. Finish runs the analysis and opens the dashboard."],
  model3d: ["3D model", "A 3D model of the machine built from the geometry model: turn it, cut it open, make the casing transparent and download it as STEP (an assembly of named solids for any CAD program) or STL.",
    "Run all first. Drag to turn, use the section and transparency switches, then download STEP or STL (also on the Drawings ribbon tab)."],
};
/** Full title, what the view is for and how to use it (modules.ts, or the two views new in 0.7). */
export function aboutView(id: string): { title: string; what: string; how: string } {
  if (SPECIAL[id]) { const [title, what, how] = SPECIAL[id]; return { title, what, how }; }
  const m = MODULES.find((x) => x.id === viewOf(id).page);
  return { title: m?.label ?? id, what: m?.desc ?? "", how: m?.how ?? "" };
}
