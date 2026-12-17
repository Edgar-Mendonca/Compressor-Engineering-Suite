// Help cards of the 0.7.3 kit pages of group c2: Materials, Impeller FEA, Rotor, Bearings, Lateral, Torsional, Transients and
// Lube oil. Added to the one help table (HELP) when one of these pages loads (pages/kc2.tsx imports this file once).
import { HELP, type Topic } from "../shell/help";

export const C2_HELP: Record<string, Topic> = {
  // ---------------------------------------------------------------- pages ("?" next to the title)
  "c2-materials": { t: "Material assessment", what: "Sour and wet service at every location of the compressor: partial pressures, water dew point, condensed-water pH, SSC severity domain and corrosion rate, checked against the acceptance criteria per component, with an automatic material selection. A material only passes with a recorded, verified service basis.",
    how: ["Pick a component in the table or the cross-section: its selection, checks and record show on the right and in the inputs.", "Edit the record (material, evidence, verified, limits) from qualified documents, then run again.",
      "Service conditions: type a value in the first five columns to override the process value at that location.", "The material selection report (PDF) is in the header."] },
  "c2-impfea": { t: "Impeller FEA validation", what: "3D cyclic-sector finite-element validation of each impeller, laid out like a vendor FEA report: stresses at MCS and overspeed, bore contact, acceptance criteria, the model and its checks, and a summary of all impellers.",
    how: ["The selected impeller is solved when the page opens (10–30 s at the medium mesh); change the settings in the inputs and press Solve.", "All impellers runs the same analysis for each impeller, one at a time.",
      "Export gives the FEA report (PDF), a ParaView file, a CalculiX deck and the results as JSON."] },
  "c2-rotor": { t: "Rotor, shaft & thrust", what: "Parametric stepped shaft with impellers, balance piston, seals, journals, thrust collar and coupling: mass properties, thrust balance, stresses, fatigue and deflection.",
    how: ["Leave a shaft input blank to let the app size it; run again to apply.", "The rotor layout is drawn to scale (radius exaggerated); the 3D model tab animates the damped modes at MCS."] },
  "c2-bearings": { t: "Bearings", what: "Hydrodynamic journal bearings (short-bearing Reynolds solution with pad equilibrium), thrust bearing, labyrinths, balance piston, aerodynamic cross-coupling and the dry gas seal conditioning.",
    how: ["Pick the bearing and stiffness or damping in the chart header; the row nearest MCS is highlighted in the table.", "Seal geometry is also on Seals & clearances; both pages edit the same inputs."] },
  "c2-lateral": { t: "Lateral analysis", what: "Finite-element rotor (Timoshenko beams, gyroscopics, speed-dependent bearings) evaluated in the order of an API 617-2022 lateral and stability report, for the minimum / average / maximum bearing clearance and oil inlet temperature cases.",
    how: ["Pick the bearing case and the unbalance case in the inputs; every tab follows them.", "The lateral and stability reports (PDF) are in the header.", "Level I failing only means a Level II analysis is required; Level II governs the stability verdict."] },
  "c2-torsional": { t: "Torsional train", what: "Train torsional analysis in the order of an API 617 / API 684 / API 671 vendor report: natural frequencies, Campbell diagram, mode shapes, separation margins, steady-state resonant stresses and the coupling Goodman check, VSD harmonics and motor short-circuit transients.",
    how: ["Train inputs are on the left; vendor station tables can be entered in the project file (train section).", "The short-circuit torque terms are edited on the Train model tab."] },
  "c2-dynamics": { t: "Transients (dynamics & anti-surge)", what: "Time-domain simulation of the compressor system: ESD and driver trip, anti-surge control, blocked discharge, start-up, normal stop and settle-out. The P&ID is built from the design.",
    how: ["Pick a study and press Run study (a few seconds); Play animates the P&ID, the map and the trends.", "Edit the P&ID, the driver and the events on the Model & events tab; Reset P&ID rebuilds it from the design."] },
  "c2-aux": { t: "Lube oil & piping", what: "API 614 lube oil console (tab Lube oil system): oil flow and heat of every consumer (bearings, gearbox, driver, gear couplings, seal oil), pumps, relief and control valves, twin coolers and filters, reservoir and heater, coast-down with the rundown tank or accumulator, alarm and trip set points, schematic; suction and discharge line sizing, compressible pressure drop, recycle valve (IEC 60534) and flow meter (ISO 5167); system curve." },
  // ---------------------------------------------------------------- panels
  "c2-ma-crit": { t: "Corrosion acceptance criteria", what: "The maximum corrosion rate and total loss over the design life per component class; impellers by blade thickness.",
    how: ["Each component's corrosion rate and loss over life are checked against its class; above them the component fails."] },
  "c2-ma-in": { t: "Assessment inputs", what: "Design life, corrosion factor, oxygen, chlorides and the other process inputs of the sour / wet service assessment." },
  "c2-ma-rec": { t: "Component record", what: "Your documented limits of the selected component: material, evidence reference, verified, temperature and hardness limits, pH₂S, pCO₂, pH, chlorides and corrosion allowance.",
    how: ["A component only passes with a verified record; without one it needs evidence (attention).", "Run again to apply."] },
  "c2-ma-weld": { t: "Weld overlay", what: "Whether a corrosion-resistant weld overlay is needed on wetted carbon-steel surfaces, its alloy, thickness and the process steps." },
  "c2-ma-sop": { t: "Settle-out and standstill", what: "Settle-out pressure (SOP), its water dew point, the dew-point trip setpoint and the longest pressurised standstill." },
  "c2-ma-pd": { t: "Pressure, temperature & MDMT", what: "Assumptions of the casing checks: minimum ambient, design-temperature margin, relief margin, hydrotest factor and the blowdown model of the MDMT. Datasheet construction values take precedence.", how: ["MAWP ≥ highest discharge, settle-out and relief; hydrotest ≥ factor × MAWP × S(20 °C)/S(T).", "MDMT ≤ lowest of suction, ambient and the blowdown temperature from settle-out on the gas model."] },
  "c2-ma-cont": { t: "Contaminants", what: "Oxygen, chlorides, mercury, solids and the other contaminants of the gas against their limits." },
  "c2-ma-comp": { t: "Components", what: "Every component with its service (wet / dry, SSC domain), the material proposed, overlay, NACE status, hardness and temperature limits, corrosion rate and loss against the acceptance limits, and the verdict." },
  "c2-ma-xsec": { t: "Cross-section", what: "Schematic half-section of the casing; each part coloured by its verdict (or wet / dry). Click a part to select it." },
  "c2-fea-set": { t: "FEA settings", what: "The impeller solved, the mesh density, the shrink fit, the minimum radial interference, the diffuser vanes (vane-passing excitation) and starts per year (low-cycle fatigue).",
    how: ["0 for shrink fit or interference uses the vendor value or the automatic one.", "Vendor data from the Impeller design page are used automatically."] },
  "c2-fea-res": { t: "Results per load case", what: "Stress of the selected load case in three standard views: sector close-up, front (eye side) and back (disk side). Click a view to probe it; drag to rotate." },
  "c2-fea-bore": { t: "Bore contact", what: "Free bore growth at MCS along the bore against the minimum radial interference; contact is kept where the growth relative to the shaft stays below the interference." },
  "c2-rot-in": { t: "Shaft design", what: "The shaft geometry and material: diameters, lengths, journal and the overrides of the sizing. Blank fields are sized by the app." },
  "c2-rot-layout": { t: "Rotor layout", what: "The stepped shaft to scale (radius exaggerated), impellers, balance piston, sleeves, journals and the centre of gravity." },
  "c2-brg-in": { t: "Bearing inputs", what: "Journal bearing type, length / diameter, clearance ratio, preload, pads, oil grade and inlet temperature; the thrust bearing." },
  "c2-brg-coef": { t: "Dynamic coefficients", what: "Stiffness K and damping C of the oil film against speed (direct xx, yy and cross-coupled xy, yx terms) used by the lateral model." },
  "c2-lat-case": { t: "Cases", what: "The bearing case (minimum / average / maximum clearance and oil inlet temperature) and the API 617-2022 unbalance case shown on every tab." },
  "c2-lat-rotor": { t: "Rotor model", what: "Mass, length, bearing span and the static bearing loads of the rotor the lateral analysis uses; edited on Rotor." },
  "c2-lat-speeds": { t: "Speeds", what: "Minimum operating speed, maximum continuous speed (MCS) and trip speed, linked from the design basis and the map." },
  "c2-lat-campbell": { t: "Campbell diagram", what: "Damped natural frequencies against rotor speed: forward and backward whirl, well-damped modes faint; where the forward modes cross 1X are the expected critical speeds." },
  "c2-tq-in": { t: "Train inputs", what: "Driver, couplings, gear, damping, excitation and the shaft fatigue factors of the torsional analysis." },
  "c2-dyn-study": { t: "Study", what: "The transient studied (ESD, trip, blocked discharge, start-up, stop, settle-out), its duration and the playback.",
    how: ["Run study simulates with the current model and events.", "The report contains this study or every study."] },
  "c2-dyn-item": { t: "Selected item", what: "The vessel, valve, compressor or controller picked on the P&ID, with its parameters. Valve flow coefficient Cv is in US units; openings in %." },
  "c2-dyn-driver": { t: "Driver and train", what: "Driver type, rated power, train inertia, speed set-point and ramp, the speed controller and the torque limit." },
  "c2-dyn-events": { t: "Events", what: "Timed actions of the study: driver trip, valve opening (0–1, overrides its controller), release to the controller, controller on / off and the speed set-point (fraction of rated)." },
  "c2-aux-lube": { t: "Lube oil system", what: "API 614 console inputs: pump margin, type, drive and pressures; pressure budget (cooler, filter, TCV, piping); water or air cooler with fouling; filter rating and pressure drops; reservoir retention, working time, free surface, hold-up; cold start (lowest site temperature, start viscosity, heat-up time); coast-down supply (rundown tank, accumulator); gearbox, driver, coupling and seal oil consumers. Oil grade, supply temperature and rise are the bearing inputs." },
  "c2-aux-pipe": { t: "Process piping", what: "Suction and discharge line lengths, schedule and fittings, the recycle valve and the flow meter." },
};

let done = false;
export function registerHelpC2() {
  if (done) return;
  done = true;
  Object.assign(HELP, C2_HELP);
}
registerHelpC2();
