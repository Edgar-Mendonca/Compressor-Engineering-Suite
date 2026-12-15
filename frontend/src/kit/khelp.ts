// Help cards of the 0.7.2 page kit and of the pages built with it, in the style of shell/help.ts (what it is, how to use it).
// They are added to the one help table (HELP) when the kit loads, so every ? button and Tell Me read them the same way.
import { HELP, type Topic } from "../shell/help";

export const KIT_HELP: Record<string, Topic> = {
  "k-inputs": { t: "Inputs", what: "The inputs of this page, in fold groups. Each field shows its unit, where the value comes from and the valid range.",
    how: ["Type a value and press Enter or leave the field. A value outside the valid range is refused (red) and not used.",
      "Amber fields are accepted but need a look (the message under the field says why). Dashed fields are calculated or come from another page: read only.",
      "SI / US switches the units shown on every page; stored values stay SI (the Performance datasheet uses the same switch).",
      "Collapse all folds every group; each group remembers whether it is open. Drag the handle between inputs and results to widen the column (double-click resets it)."] },
  "k-checks": { t: "Check bar", what: "The checks of this page from the verification checklist: how many pass, need attention or fail, and the first problem.",
    how: ["Click a chip (All, pass, attention, fail) to list those checks with their value, limit and reference.", "Show opens the first problem.",
      "Attention means accepted with little margin or against a project target; fail means a limit is not met."] },
  "k-targets": { t: "Project targets", what: "The project's own design targets, stricter than the acceptance criteria: the surge-margin target at every operating case, the limit of the eye and interstage seal leakage, and from what share of a limit a value is flagged.",
    how: ["Surge-margin target (default 15 %): a case below it is marked attention; the acceptance limit (criteria, default 10 %) is checked separately and fails.",
      "Leakage limit per stage (default 5 % of the mass flow): the eye and interstage leakage of the worst stage; each stage's leakage recirculates through that stage only, so stages are not added. Above it the check fails.",
      "Attention from (default 90 %): a value that reaches this share of its limit is marked attention.", "Changed targets apply at the next run."],
    tip: "Old project files load with the default targets." },
  "k-gas": { t: "Gas", what: "The gas composition in mol % and the property model used by every module.",
    how: ["The composition is normalised to 100 % by the engine; the total is shown for checking.", "Peng-Robinson is fast and used for every module; CoolProp HEOS is the reference model."] },
  "k-cases": { t: "Operating cases", what: "Every operating case: suction pressure and temperature, discharge pressure, flow and its unit, efficiency (blank = estimated) and a measured discharge temperature (optional).",
    how: ["The design case sizes the machine; every case is located on the performance map.", "A measured discharge temperature back-calculates the efficiency of that case."] },
  "k-basis": { t: "Design basis and limits", what: "Driver, the speed range, tip speed and Mach limits, the head and flow coefficients and the overrides of the sizing. Blank fields are worked out by the sizing and reported in its trace." },
  "k-criteria": { t: "Acceptance criteria", what: "The limits of the checks (API 617 practice): stability, unbalance response, separation margins, bearings, shaft, surge margin, burst margin, seal leakage.",
    how: ["Verify each value against the edition of the standard named at the top before relying on it."] },
  "k-map": { t: "Performance map", what: "The stage-stacked map of the casing: speed lines, the surge line, the minimum-surge-margin line and stonewall, with every operating case.",
    how: ["Switch the quantity (head, pressure ratio, efficiency, power) in the frame header.", "Hover a case or a line for its values; Export saves PNG, SVG, PDF or the data as CSV."] },
  "k-speed": { t: "Speed", what: "The speed range of the design basis: minimum operating speed and maximum continuous speed (MCS) in % of rated, and the trip speed. A speed override replaces the speed the sizing picks." },
  "k-impeller": { t: "Impeller", what: "The impeller picked: its velocity triangles, meridional section, speeds, mass properties and the vendor values that replace the estimates.",
    how: ["Pick the impeller in the table or the list.", "Vendor values (optional) replace the correlation estimates in the rotor model and the FEA at the next run; leave a field blank to keep the estimate."] },
  "k-seal": { t: "Selected seal", what: "The seal picked in the clearance table: its type, diameter, teeth, clearance and the pressures across it at the design case, from the seal module and the geometry model.",
    how: ["Click a seal in the table or in the section to select it.", "The labyrinth teeth, pitch and clearance are project inputs (Seals group): they apply to every labyrinth at the next run. Blank clearance = the rule (0.0025 D + 0.1 mm) / 2."] },
  "k-clearances": { t: "Clearances", what: "The radial clearance of every labyrinth, seal ring and the dry gas seals' process-side labyrinths, measured on the geometry model (0.7.1 rotor–stator fit) against the design value and the minimum, with the leakage of each seal.",
    how: ["A row is marked fail when the measured clearance differs from the design value or falls below the minimum.", "Copy or CSV takes the table to Excel."] },
  "k-leakage": { t: "Leakage", what: "Where the gas goes: eye seals recirculate within the stage, interstage seals bypass a stage, the balance piston returns to suction, the dry gas seals vent to the flare.",
    how: ["The eye + interstage total is checked against the project leakage limit (Project targets)."] },
  "k-section": { t: "Rotor–stator section", what: "The upper half of the machine's meridional section from the geometry model: rotor, stator, casing and every seal, to scale. Click a seal to select it." },
  // Page help ("?" next to the page title).
  project: { t: "Design basis", what: "The project's basis: driver and speed range, design limits, intercooling, sizing overrides, the acceptance criteria and the project targets. The right side compares the limits with the last run and counts the checks by category.",
    how: ["Edit a field and press Run page (or Run all): every page updates.", "Acceptance criteria are on their own tab; targets (surge margin, leakage) set when a check turns to attention."] },
  gas: { t: "Gas & duty", what: "The gas composition and property model, the operating cases and the duty of each case from the last run.",
    how: ["Add or remove components in the inputs; the composition is normalised to 100 %.", "Edit the cases directly in the table; the radio button marks the design case that sizes the machine."] },
  compressor: { t: "Performance map", what: "The compressor map from the last run: speed lines, surge line with the minimum margin and the project target band, stonewall and every operating case, with the stage and type screening.",
    how: ["Click a case in the Key results table to pick it on the map.", "Switch the y axis between head, pressure ratio, efficiency and power.", "Export takes the chart as PNG, SVG, PDF or CSV."] },
  impellers: { t: "Impeller design", what: "Each impeller's geometry, velocity triangles, aero loading, speeds, material and disk stress, and the vendor data that replaces the estimates.",
    how: ["Pick the impeller in the inputs.", "Vendor values entered here replace the estimates in the rotor model and the FEA at the next run."] },
  dashboard: { t: "Project dashboard", what: "The state of the whole project on one page: the workflow stages, the key numbers, every operating case and what needs attention, with links to the page that fixes it." },
  seals: { t: "Seals & clearances", what: "Every seal of the casing (eye, interstage, balance piston, shaft-end labyrinths, dry gas and separation seals) with its clearance measured on the geometry model, the pressures across it and its leakage; the rotor–stator section; cross-coupling; the dry gas seal conditioning.",
    how: ["Click a row or a seal in the section to select it; its numbers show in the inputs.", "Eye + interstage leakage is checked against the project leakage limit (Project targets).", "Labyrinth teeth, pitch and clearance apply to every labyrinth at the next run."] },
  "k-dash": { t: "Project dashboard", what: "The state of the whole project on one page: the workflow stages, the key numbers, every operating case and what needs attention, with links to the page that fixes it." },
};

let done = false;
export function registerHelp() {
  if (done) return;
  done = true;
  Object.assign(HELP, KIT_HELP);
}
