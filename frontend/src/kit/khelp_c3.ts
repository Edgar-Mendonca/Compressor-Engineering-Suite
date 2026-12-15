// Help cards of the 0.7.3 kit pages of group c3 (drawings, 3D model, report, shop tests, run test, PTC 10), added to the one help table
// (HELP) when the kit loads, as khelp.ts does.
import { HELP, type Topic } from "../shell/help";

export const C3_HELP: Record<string, Topic> = {
  // pages
  drawings: { t: "Drawings & 3D model", what: "The machine's geometry model from the last run: the drawing set (DXF, DWG, PDF), the cross-section with the geometry inputs, the 3D model, dimensions and masses, and the title block.",
    how: ["Change a geometry input on the left of the Cross-section tab and run again: the section, the drawings and the 3D model follow.",
      "Drawings: tick the sheets of the set, pick one to preview it, set its size, scale and revisions; export one sheet or the set.",
      "The geometry checks (casing hoop stress, nozzle velocities, volute wall) are in the check bar."] },
  model3d: { t: "3D model", what: "A 3D model built from the geometry model: casing, rotor, impellers, stator or volutes, nozzles and bearings, one named solid per part.",
    how: ["Drag to turn, scroll to zoom; the part list hides or shows parts.", "STEP (3D CAD) gives an AP214 assembly in mm; STL gives one triangle mesh."],
    tip: "Preliminary geometry, not the vendor's detailed design." },
  reports: { t: "Reports & projects", what: "The report PDF and every export of the last run (datasheets, CSV tables, checklists), the project revisions with their history, and the saved projects.",
    how: ["Run the project first: the exports are made from the last run.", "Save a revision with a note to keep the inputs and the key results; Run saved revision repeats it.",
      "Projects: open a saved project, start a new one from the example, or export and import the project file."] },
  shoptest: { t: "Shop tests", what: "The shop-test plan of the rotor: component and assembly balancing (ISO 21940 / API 617), impeller thrust, the residual-unbalance check, the high-speed balance and the overspeed test.",
    how: ["Balancing & thrust shows the planned values from the last run.", "Enter measured readings in the Residual unbalance, High-speed balance and Overspeed tabs and press Evaluate: the results and the check bar update."] },
  mrt: { t: "Mechanical running test", what: "The API 617 mechanical running test: acceptance limits, the predicted vibration and critical speeds, the unbalance response verification test (URT), coast-down, the test log and the leak test.",
    how: ["Enter the test log, coast-down and leak readings on the Inputs & test log tab; the acceptance table and the check bar compare them with the limits.",
      "Play the test on the Test train tab; the plots show the log against the limits.", "Download PDF report writes the test report with every table."] },
  perftest: { t: "Performance test (ASME PTC 10)", what: "The ASME PTC 10 performance test: the test design (gas, speed, Type 1 or 2 deviations), the test log, the results converted to guarantee conditions and the curves against the guarantee.",
    how: ["Choose the test gas and speed combination on Test design & log; a combination outside the PTC 10 limits is marked.",
      "Edit as measured log to type the readings; Recalculate or leave a field to update the results.", "Download PDF report writes the test report."] },
  // panels
  "c3-machine": { t: "Machine type", what: "Between-bearing (barrel or horizontally split), overhung or integrally geared. The geometry, the drawings and the 3D model follow the type.",
    how: ["Integrally geared: set the number of pinions (blank: two impellers per pinion) and the bull gear speed (blank: motor synchronous speed)."] },
  "c3-casing": { t: "Casing, stator and nozzles", what: "The geometry inputs of the casing, the stator or volutes and the nozzles. Blank fields take the automatic value shown as the placeholder.",
    how: ["Design pressure and temperature, bore and length default to the values the run works out.", "Reset to automatic clears every value but keeps the machine type."] },
  "c3-section": { t: "Cross-section", what: "The machine's cross-section from the geometry model, to scale, with the layers (rotor, stator, casing, seals, nozzles) and dimensions.",
    how: ["Click a layer to hide or show it; scroll to zoom, drag to move, Fit to see all.", "Download the section as SVG or the whole geometry as JSON."] },
  "c3-sheets": { t: "Drawing set", what: "The drawings of the set: general arrangement, cross-section, rotor, stator or volutes, assembly, impellers, nozzle schedule.",
    how: ["Tick a drawing to put it in the exported set; click it to preview it and edit its settings."] },
  "c3-sheet": { t: "Sheet settings", what: "Size, orientation, scale, number, title, status and title block of the drawing picked in the list. Automatic unless set." },
  "c3-revs": { t: "Revisions", what: "The revision table of the drawing picked. The last row is the current revision; the title block lists the last five." },
  "c3-titleblock": { t: "Title block", what: "The data printed in the title block of every drawing of this project, the projection, the DWG version and the preliminary mark." },
  "c3-revisions": { t: "Revisions", what: "Saves the project inputs with the key results and a note, to compare later or run again." },
  "c3-residual": { t: "Residual unbalance", what: "The residual-unbalance check after balancing (API 617 / ISO 21940): readings of a trial weight around the rotor give the residual unbalance, compared with the allowed 4 W / N.",
    how: ["Enter the amplitude at each angle (or Fill example) and press Evaluate."] },
  "c3-highspeed": { t: "High-speed balance", what: "Influence-coefficient balancing at speed: the measured vibration with and without trial weights gives the correction weights per plane.",
    how: ["Enter the readings of each run and press Calculate corrections."] },
  "c3-overspeed": { t: "Overspeed test", what: "The impeller overspeed test (API 617: 115 % of MCS for one minute): measured dimensions before and after the test, the permanent growth allowed and the result per impeller." },
  "c3-mrt-acc": { t: "Acceptance limits", what: "The API 617 limits of the running test: vibration at MCS and at trip speed, the change during the four-hour run, bearing temperatures, and the separation margins." },
  "c3-mrt-urt": { t: "Unbalance response verification", what: "The URT: a known unbalance is added and the measured response at the critical speed is compared with the prediction (API 617 4.8)." },
  "c3-mrt-leak": { t: "Leak test", what: "The casing gas leak test: test pressure, hold time and the leaks found." },
  "c3-mrt-equip": { t: "Test equipment", what: "The probes, the data system and the calibration certificates used on the test stand." },
  "c3-pt-basis": { t: "Test basis", what: "The test gas, its composition, the test speed and the suction conditions; the guarantee point they are compared with." },
  "c3-pt-coast": { t: "Coast-down and losses", what: "Mechanical losses and the heat leak used to correct the measured power; the coast-down readings that give them." },
};

// after the modules have loaded: help.ts and the kit import each other, so HELP is not there yet while this file runs
setTimeout(() => Object.assign(HELP, C3_HELP), 0);
