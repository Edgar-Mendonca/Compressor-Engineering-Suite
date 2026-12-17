"""The AI Link's tools: names, descriptions, input schemas and annotations, the instructions sent at ``initialize`` and the
ready-made prompts (Datum Plan's assist.rs ``tools()``, ``changes()``, ``INSTRUCTIONS``, ``prompts()``).

Standard library only: the bridge (``CentriForge.exe --mcp``) loads this module and must start in a moment without the
engineering engine. What each tool does is in assist.py (on the project) and in the window (frontend/src/shell/ai.tsx).

Where a tool runs:
  * "both"   on the project and its results (assist.py): in the window (the open project) and on a file (--mcp-file)
  * "window" only the window can do it (what it shows, its tabs, its run, its charts, its print preview, its undo list)
  * "file"   only the file server (--mcp-file) has it
Annotations are computed, not hand-written: readOnlyHint from CHANGES/WRITES, destructiveHint from DESTRUCTIVE.
"""

from __future__ import annotations

NAME = "centriforge"
TITLE = "CentriForge"

# The 29 views of the view bar (frontend/src/shell/views.ts) and the File page sections (backstage).
VIEWS = ["setup", "dashboard", "project", "import", "gas", "cases", "allcases", "thermo", "compressor", "datasheet", "materials",
         "impellers", "impfea", "cfd", "rotor", "bearings", "seals", "shoptest", "lateral", "torsional", "dynamics", "aux",
         "drawings", "model3d", "verify", "reports", "mrt", "perftest", "optimize"]
FILE_PAGES = ["file:home", "file:new", "file:open", "file:import", "file:export", "file:print", "file:options", "file:updates"]

EXPORT_KINDS = {
    "report.pdf": "Calculation report (PDF)", "report.html": "Calculation report, printable (HTML)",
    "results.xlsx": "Results workbook (Excel)", "results.json": "Full results (JSON)",
    "material-selection.pdf": "Material selection report (PDF)",
    "rotor.stl": "Rotor CAD (STL)", "rotor.step": "Rotor CAD (STEP, needs CadQuery)",
    "drawings.dxf": "Drawing set (DXF)", "drawings.dwg": "Drawing set (DWG, needs a DWG converter)", "drawings.pdf": "Drawing set (PDF)",
    "model3d.step": "3D model of the machine (STEP assembly)", "model3d.stl": "3D model of the machine (STL)",
    "casebook.docx": "Performance report of all cases (Word)", "casebook.pdf": "Performance report of all cases (PDF)",
    "casebook.xlsx": "Performance report of all cases (Excel)",
    "calculix-beam.inp": "CalculiX beam model of the rotor", "calculix-axisymmetric.inp": "CalculiX axisymmetric rotor model",
    "lateral-analysis.pdf": "Lateral analysis report (PDF)", "stability-analysis.pdf": "Stability analysis report (PDF)",
    "torsional-analysis.pdf": "Torsional analysis report (PDF)",
    "impeller-fea.pdf": "3D impeller FEA report of one impeller (PDF; options: casing, impeller, the FEA options)",
    "impeller-fea.vtu": "3D impeller FEA result, full 360° (ParaView .vtu)", "impeller-fea.inp": "3D impeller FEA model (CalculiX deck .inp)",
    "impeller-cfd.pdf": "CFD-lite report of one impeller (PDF; options: casing, impeller)",
    "impeller-cfd.zip": "CFD-lite files of one impeller (blade geometry and passage mesh, .zip)",
    "running-test.pdf": "Mechanical running test report (PDF; options: the running_test inputs)",
    "ptc10.pdf": "PTC 10 performance test report (PDF; options: the ptc10_test inputs)",
    "dynamics.pdf": "Start-up and trip (transient) report (PDF; options: scenario, all)",
}
# The metrics of the parametric study, sensitivity and optimiser (optimization/studies.py METRICS; a test keeps them equal).
STUDY_METRICS = ["efficiency", "shaft_power_kw", "speed_rpm", "stages", "tip_speed_m_s", "rotor_mass_kg", "bearing_span_mm",
                 "logdec_with_qa", "logdec_no_qa", "q0_over_qa", "min_mode_separation", "shaft_fatigue_safety",
                 "impeller_overspeed_ratio", "bearing_loss_kw", "min_film_um", "torsional_first_mode_hz", "min_surge_margin",
                 "checklist_fails"]
# The transient scenarios of the Start-up & trip page (dynamics/network.py SCENARIOS; a test keeps them equal).
SCENARIOS = ["esd", "esd_hgv", "stop", "trip", "blocked", "surge", "startup", "speed"]

# Tools that change the open project (or the window's document): the window announces them and they are Undo steps.
CHANGES = {"set_inputs", "add_case", "set_case", "delete_case", "set_vendor_data", "set_construction", "set_scope", "pick_case",
           "undo", "redo", "new_project", "open_project", "import_datasheet", "set_performance_datasheet", "set_transient_network",
           "optimise_design"}
# Tools that change how something looks on this computer, not the project (a chart's own settings, kept by the window).
LOOKS = {"edit_chart"}
# Tools that write a file (never over an existing one unless the user asked: overwrite).
WRITES = {"save_project", "save_project_as", "export_file", "print_pdf", "open_in_datum_calc", "open_in_datum_schema",
          "send_chart_to_datum_plot", "export_chart"}
# Tools the assistant must not use without the user asking (Claude Desktop asks the user before these).
DESTRUCTIVE = {"delete_case", "save_project", "save_project_as", "new_project", "open_project"}
# What the window must send with the call (assist.py reads it): the results of the last run, the run of all cases.
NEEDS = {"lube_oil_system": ["results"], "project_summary": ["results"], "get_results_summary": ["results"], "get_checklist": ["results"],
         "list_calculations": ["results"], "get_calculation_steps": ["results"], "get_results": ["results"], "get_bearings": ["results"], "get_seals": ["results"],
         "compare_with_vendor": ["runall"], "open_in_datum_calc": ["results"], "get_performance_datasheet": ["runall"]}


def _obj(props: dict, required: list | None = None) -> dict:
    o = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        o["required"] = required
    return o


def _s(desc: str, **kw) -> dict:
    return {"type": "string", "description": desc, **kw}


def _i(desc: str, **kw) -> dict:
    return {"type": "integer", "description": desc, **kw}


def _b(desc: str) -> dict:
    return {"type": "boolean", "description": desc}


PAGE = {"offset": _i("First item to return (paging; default 0)", minimum=0), "limit": _i("How many items (default 50, at most 200)", minimum=1, maximum=200)}
CASE = _s("An operating case: its name (as list_cases shows it) or its number from 1")
BUNDLE = _i("Bundle (rotor) of the case book, numbered from 1 (list_cases)", minimum=1)
PATH = _s("Where the file goes: a full path. Leave out for the Downloads folder.")
SECTION = _i("Section of the bundle, numbered from 1 (default 1)", minimum=1)
CASING = _i("Casing (or pinion) of the machine, numbered from 1 (default 1)", minimum=1)
PART = _s("One part of the result to read in full (paged), as the result's 'parts' lists it, e.g. 'acceptance' or 'lines.0'; "
          "'steps' gives the calculation steps")
ROWS = lambda d: {"type": "array", "description": d, "items": {"type": "object"}}  # noqa: E731
OVERWRITE = _b("Replace an existing file. Only when the user said so; otherwise an existing file is never touched.")

_T: list[tuple[str, str, dict, str]] = [
    # ---- read first: summary, inputs, results
    ("project_summary", "Read this first. The open project: name, file, unsaved changes, cases and case book, the run state "
     "(none / current / inputs changed since), headline results with units and the check counts, the view shown. Use it before "
     "changing anything.", _obj({}), "both"),
    ("list_input_groups", "The input groups of the project (gas, cases, design_basis, shaft, bearings, seals, train, lube, piping, "
     "criteria, materials, case_book, geometry, drawings, targets, report …) with what each holds and how many values. Then "
     "get_inputs on a group.", _obj({}), "both"),
    ("get_inputs", "Read the inputs of one group (or under a path), each with its path, value, unit, meaning and allowed range. "
     "Paths are dotted: 'design_basis.max_tip_speed_m_s', 'cases.Rated.flow_value' (a list item by name or by number from 0), "
     "'gas.components.CH4'. Units are in the field names (bara, °C as _c, mm, m/s, rpm, kW, %).",
     _obj({"group": _s("Input group (list_input_groups) or any dotted path inside the project"), **PAGE}, ["group"]), "both"),
    ("set_inputs", "Change inputs of the open project, all in one step: every change is checked with the app's own model "
     "(ranges, units, e.g. discharge above suction pressure) and all of them apply or none. One Undo step in the window; "
     "the user sees it at once. Values in the field's own unit (see get_inputs). Results go stale: run afterwards.",
     _obj({"changes": {"type": "array", "minItems": 1, "maxItems": 100, "description": "The changes, each {path, value}",
                       "items": _obj({"path": _s("Dotted path as get_inputs shows it"), "value": {"description": "New value (number, text, true/false, null for 'estimate it', a list or an object)"}}, ["path", "value"])},
           "what": _s("A few words for the Undo list and the note the user sees, e.g. 'raised the tip speed limit'")}, ["changes"]), "both"),
    ("list_examples", "The built-in example projects (for new_project).", _obj({}), "both"),
    ("get_theory", "The theory handbook: without a page, the list of pages; with a page, its text (methods, assumptions and the "
     "textbook and standard basis, in the app's words).", _obj({"page": _s("Page id from the list")}), "both"),
    # ---- run and results
    ("run", "Run the analysis of the open project, as Run all (F9) does, and wait for it (a full run takes up to a few minutes). "
     "level 'full' (all analyses, as the window) or 'fast' (coarser, for quick what-ifs); scope 'analysis' (the machine of the "
     "active case and section) or 'all_cases' (every bundle, section and case of the case book). Returns the results summary.",
     _obj({"level": _s("full (default) or fast", enum=["full", "fast"]), "scope": _s("analysis (default) or all_cases", enum=["analysis", "all_cases"]),
           "case": _s("Make this case the active operating case first (name or number from 1)"),
           "only_if_changed": _b("Run only when the inputs changed since the last run (Rerun changed)")}), "both"),
    ("cancel_run", "Stop the run in progress.", _obj({}), "window"),
    ("get_results_summary", "Headline results of the last run, with units: configuration, speed, impeller diameter, tip speed, "
     "stages, efficiency, shaft power, driver rating, discharge temperature, rotor data, critical speeds, stability, torsional "
     "modes, the check counts and each operating case (power, head, efficiency, surge margin). Says when inputs changed since.",
     _obj({}), "both"),
    ("get_checklist", "The verification checklist of the last run: each check with its id, category, criterion, value, status "
     "(pass / attention / fail / review), reference and the module that computed it. Filter by status, category, module or words.",
     _obj({"status": _s("pass, attention, fail, review, or 'problems' for fail and attention"), "category": _s("e.g. Process, Aerodynamics, Rotordynamics"),
           "module": _s("Module name, e.g. aero.performance"), "search": _s("Words in the check's name or note"), **PAGE}), "both"),
    ("list_calculations", "The calculation records of the last run (the 'How it is calculated' tabs): each module with its "
     "method, number of steps, warnings and where it sits in the results. Then get_calculation_steps.", _obj({"module": _s("Only modules whose name contains this")}), "both"),
    ("get_calculation_steps", "The steps of one calculation record: name, formula, the substituted values with units, the result "
     "and unit, notes; with the method's assumptions, references and warnings.",
     _obj({"module": _s("Module name from list_calculations, e.g. aero.sizing"), "index": _i("Which record when a module has several (per case or casing), from 0"), **PAGE}, ["module"]), "both"),
    ("get_results", "One module's results from the last run, as numbers with units in the key names. Without a path: the sections "
     "(gas, sizing, operating_points, performance_map, materials, casings, torsional, lube, piping, pressure_design, "
     "sour_service, geometry …). Paths are dotted, e.g. 'sizing', 'casings.0.lateral.stability', 'operating_points.Rated'. "
     "Long lists are shortened (first, last, min, max); page through keys with offset/limit.",
     _obj({"path": _s("Dotted path into the results"), **PAGE}), "both"),
    ("get_bearings", "Mechanical › Bearings: the journal and thrust bearings of a casing from the last run, with units. Journal "
     "(tilting pads: finite-length Reynolds per pad with tilt equilibrium and a pad-by-pad THD energy balance with hot-oil "
     "carry-over): load, unit load, eccentricity, minimum film, babbitt temperature at the 75/75 RTD and peak (hottest pad), "
     "loss, oil flow and drain temperature, Reynolds number, the synchronous 8 coefficients at MCS, and with pads=true the "
     "per-pad table (load, film, pressure, inlet / 75/75 / peak / trailing temperature, carry-over share, loss, fresh oil). "
     "Thrust: film, babbitt 75/75, capacity and load / capacity for the normal (active face) and reverse (inactive face) load, "
     "loss, oil flow. Also the bearing supports (stiffness, mass and their sources) and every bearing's oil interface "
     "(loss_kw, oil_flow_lpm, oil_out_c). Coefficients against speed: get_results 'casings.0.bearings.bearings'.",
     _obj({"casing": CASING, "pads": _b("Include the per-pad table of each journal bearing (default false)")}), "both"),
    ("what_if", "Try values of one input without changing the project: each value is run (level fast unless asked) on a copy, "
     "and the headline results and check counts come back side by side. At most 8 values.",
     _obj({"path": _s("Dotted input path (get_inputs)"), "values": {"type": "array", "minItems": 1, "maxItems": 8, "description": "Values to try, in the field's unit"},
           "level": _s("fast (default) or full", enum=["fast", "full"])}, ["path", "values"]), "both"),
    ("get_seals", "Mechanical › Seals of one casing from the last run: every seal (eye, interstage, division wall, balance "
     "piston) with its type (labyrinth, hole-pattern, honeycomb, pocket damper), clearance, pressures, leakage and its % basis, "
     "the 2x-clearance flow; which seal the vendor's 'balance piston' is read as (seals.balance_piston_role) and its flow; what "
     "balances the thrust (thrust_balance: the separate piston, or on a back-to-back rotor the centre drum with its diameter, area "
     "and force - then there is no end piston); the centre drum's leakage limit (share of the section it passes again); with "
     "show 'coefficients', the stiffness K, k and damping C, c, C_eff against whirl frequency of the piston / division wall "
     "(negative K at low frequency on damper seals). Seal inputs: get_inputs / set_inputs on 'seals'.",
     _obj({"casing": CASING, "show": _s("seals (default) or coefficients", enum=["seals", "coefficients"]), **PAGE}), "both"),
    # ---- cases and the case book
    ("list_cases", "The operating cases (name, design case, suction and discharge pressure and temperature, flow) and, when the "
     "project has a case book, its bundles, sections and cases (with group and whether each runs), the active bundle, section "
     "and case.", _obj({}), "both"),
    ("get_case", "One case with every value: an operating case, or (with bundle) a case of the case book with each section's "
     "gas, flow, pressures, temperatures and the vendor's values.", _obj({"case": CASE, "bundle": BUNDLE}, ["case"]), "both"),
    ("add_case", "Add an operating case (or, with bundle, a case of the case book with one entry per section, copied from "
     "'like' when given). One Undo step.",
     _obj({"name": _s("Name of the new case"), "values": {"type": "object", "description": "Values of the case, e.g. {suction_pressure_bara, suction_temperature_c, discharge_pressure_bara, flow_value, flow_unit}; for a case-book case {group, use, sections: [{...}]}"},
           "bundle": BUNDLE, "like": _s("Copy this case first")}, ["name"]), "both"),
    ("set_case", "Change values of one case (operating case, or with bundle a case-book case; with section, one section of it). "
     "Checked like set_inputs; one Undo step.",
     _obj({"case": CASE, "values": {"type": "object", "description": "Field -> value, in the field's unit (get_case shows them)"}, "bundle": BUNDLE,
           "section": _i("Section of a case-book case, from 1", minimum=1)}, ["case", "values"]), "both"),
    ("delete_case", "Delete a case (ask the user first). One Undo step.", _obj({"case": CASE, "bundle": BUNDLE}, ["case"]), "both"),
    ("set_vendor_data", "Set the vendor's values of one section of a case-book case (from the vendor's datasheet or quotation): "
     "power_kw, head_kj_kg, eta_p_pct, speed_rpm, surge_flow_m3_h, turndown_pct, train_power_kw. null removes a value.",
     _obj({"bundle": BUNDLE, "case": CASE, "section": _i("Section, from 1 (default 1)", minimum=1),
           "values": {"type": "object", "description": "key -> value (units in the keys)"}}, ["bundle", "case", "values"]), "both"),
    ("get_construction", "The vendor machine's construction data of a bundle (impellers, diameters, materials, seals, bearings, "
     "speeds, casing pressure ratings, weights …), what the analysis does with each item, and the stated details.",
     _obj({"bundle": BUNDLE}), "both"),
    ("set_construction", "Change the construction data of a bundle (field -> value; fields of get_construction). One Undo step.",
     _obj({"bundle": BUNDLE, "values": {"type": "object", "description": "Construction field -> value"}}, ["bundle", "values"]), "both"),
    ("compare_with_vendor", "CentriForge against the vendor for every case and section of the case book: each stated quantity "
     "with our value, the vendor's, the deviation, the tolerance and its basis, and a status. Runs every case when needed.",
     _obj({"bundle": BUNDLE, "status": _s("Only items with this status: pass (within the tolerance), attention (outside it), review (no value of ours)"), **PAGE}), "both"),
    ("set_scope", "The ribbon's Bundle › Section: hand one bundle and section of the case book to the detailed analysis (or the "
     "whole bundle with bundle_analysis). One Undo step; run afterwards.",
     _obj({"bundle": BUNDLE, "section": _i("Section, from 1", minimum=1), "bundle_analysis": _b("Analyse the whole bundle (all sections on one shaft)")}, ["bundle"]), "both"),
    ("pick_case", "Show results for another operating case (the ribbon's Case box) and, on a multi-casing machine, another casing.",
     _obj({"case": CASE, "casing": _i("Casing or pinion, from 1", minimum=1)}), "window"),
    # ---- the window
    ("get_view", "What the window shows: the view, its tab, the File page if open, the active case and casing, the open document.", _obj({}), "window"),
    ("open_view", "Show a view of the window (the view bar) or a File page, e.g. 'compressor' (maps), 'lateral', 'verify', "
     "'reports', 'file:print'. Use it to show the user what you are talking about.",
     _obj({"view": _s("View id", enum=VIEWS + FILE_PAGES), "tab": _s("Tab of the view, as its tab bar names it")}, ["view"]), "window"),
    ("list_documents", "The open documents (tabs of the window): id, name, file, unsaved changes, which one is active.", _obj({}), "window"),
    ("switch_document", "Show another open document (tab). The tools act on the active one.", _obj({"id": _s("Document id from list_documents")}, ["id"]), "window"),
    ("list_charts", "The charts on the view shown, numbered, with their titles (for send_chart_to_datum_plot).", _obj({}), "window"),
    ("send_chart_to_datum_plot", "Copy a chart of the view shown to Datum Plot (a .dplot file, opened in Datum Plot; a one-way copy).",
     _obj({"chart": _i("Chart number from list_charts, from 1", minimum=1)}, ["chart"]), "window"),
    ("print_pdf", "File › Print, saved as PDF: the print preview of the view shown or of the whole project (title block, check "
     "summary, results, calculation steps).",
     _obj({"scope": _s("view (default) or project", enum=["view", "project"]), "path": PATH, "overwrite": OVERWRITE}), "window"),
    ("undo", "Undo the last change of the open project (the user's or yours).", _obj({}), "both"),
    ("redo", "Redo the change undone last.", _obj({}), "both"),
    # ---- files
    ("new_project", "Start a new project from an example (list_examples) or blank. In the window it opens in its own tab, so "
     "nothing open is lost.", _obj({"example": _s("Example id"), "name": _s("Name of a blank project"),
                                    "discard": _b("File mode: drop unsaved changes of the project open (only when the user said so)")}), "both"),
    ("open_project", "Open a .cfproj project file the user names. In the window it opens in its own tab (or shows the tab "
     "where it is open).", _obj({"path": _s("Full path of the .cfproj file"), "discard": _b("File mode: drop unsaved changes (only when the user said so)")}, ["path"]), "both"),
    ("save_project", "Save the open project to its file. Only when the user asks.", _obj({}), "both"),
    ("save_project_as", "Save the open project under a new .cfproj path. Only when the user asks; an existing file is replaced "
     "only with overwrite.", _obj({"path": _s("Full path ending in .cfproj"), "overwrite": OVERWRITE}, ["path"]), "both"),
    ("export_file", "Export a report, results, drawings or a 3D model of the open project (Report, Drawings and File › Export): "
     + ", ".join(f"{k} ({v})" for k, v in EXPORT_KINDS.items()) + ". The engine runs what it needs.",
     _obj({"kind": _s("What to export", enum=list(EXPORT_KINDS)), "path": PATH, "overwrite": OVERWRITE,
           "options": {"type": "object", "description": "For the analysis reports: casing and impeller (from 1), the impeller_fea options, the running_test or "
                       "ptc10_test inputs, the run_transient scenario and all"}}, ["kind"]), "both"),
    ("open_in_datum_calc", "Open calculation records in Datum Calc (a .dcalc calc sheet with live formulas and our values as "
     "checks; a one-way copy): one module's record, or every record of the run.",
     _obj({"module": _s("Module name (list_calculations); leave out for every record"), "index": _i("Which record of the module, from 0")}), "both"),
    ("open_in_datum_schema", "Open the compressor train in Datum Schema as a process flow diagram with stream and equipment data "
     "(a .dschema file; a one-way copy): every case, or one.", _obj({"case": CASE}), "both"),
    # ---- datasheet import and the performance datasheet
    ("import_datasheet", "File › Import (Aero › Datasheet import): read a client datasheet the user names (PDF or Excel: .pdf, "
     ".xlsx, .xlsm) with the app's own extractor. Returns the extractor's review: the bundles, sections and cases found, every "
     "value read (with its page), the values missing, the rows not recognised and the checks. In the window the review opens on "
     "the Datasheet import view, where the user checks each value against the page. The project is changed only with use_cases "
     "(the cases replace the case book; one Undo step): ask the user to look at the review first.",
     _obj({"path": _s("Full path of the PDF or Excel file the user names"),
           "client": _s("Client name: rows the app has learnt for this client are recognised"),
           "use_cases": _b("Hand the cases to the case book now (replaces the case book). Only after the user agreed."),
           "show": _s("What to list: findings (values read, default), missing, unused (rows not recognised) or checks",
                      enum=["findings", "missing", "unused", "checks"]), **PAGE}, ["path"]), "both"),
    ("get_performance_datasheet", "Aero › Performance datasheet: the sheet of one bundle / section / case: each line (key, group, "
     "label, unit) with the specified value (client datasheet), CentriForge's value (run of every case) and each vendor column, "
     "and the sheet's checks. Values in SI, in the line's unit. Runs every case when needed (a case book is needed).",
     _obj({"bundle": BUNDLE, "section": SECTION, "case": CASE, "group": _s("Only lines of this group (Operating conditions, Performance, Machine, or a custom group)"),
           **PAGE}), "both"),
    ("set_performance_datasheet", "Change the performance datasheet: the vendor columns (names, up to 4, in order), vendor "
     "values of one bundle / section / case (each {line, vendor, value} in SI, in the line's unit; null clears), custom lines "
     "(add {label, unit, group}; remove by key), lines hidden or shown, the unit system shown (SI or US) and notes. One Undo step.",
     _obj({"bundle": BUNDLE, "section": SECTION, "case": CASE,
           "vendors": {"type": "array", "maxItems": 4, "items": {"type": "string"}, "description": "Names of the vendor columns, in order (replaces the list; values stay with their column number)"},
           "values": {"type": "array", "maxItems": 200, "description": "Vendor values of the case given: each {line (key), vendor (name or number from 1), value}",
                      "items": _obj({"line": _s("Line key (get_performance_datasheet)"), "vendor": {"description": "Vendor column: name or number from 1"},
                                     "value": {"description": "Value in the line's SI unit (number or text), null to clear"}}, ["line", "vendor", "value"])},
           "add_lines": {"type": "array", "maxItems": 50, "items": _obj({"label": _s("Line label"), "unit": _s("Unit (SI)"), "group": _s("Group (default Additional)")}, ["label"]),
                         "description": "Custom lines to add"},
           "remove_lines": {"type": "array", "items": {"type": "string"}, "description": "Keys of custom lines to remove (with their values)"},
           "hide_lines": {"type": "array", "items": {"type": "string"}, "description": "Keys of standard lines to hide"},
           "show_lines": {"type": "array", "items": {"type": "string"}, "description": "Keys of hidden lines to show again"},
           "units": _s("Unit system the sheet is shown in", enum=["SI", "US"]), "notes": _s("Notes on the datasheet"),
           "what": _s("A few words for the Undo list")}), "both"),
    # ---- calculations with a page of their own
    ("impeller_fea", "Mechanical › Impeller FEA (3D): the 3D finite-element analysis of one impeller (a cyclic sector of "
     "hexahedra with centrifugal, gas, thermal and shrink-fit loads at MCS, trip and overspeed, an elastic-plastic overspeed, fit "
     "lift-off, Goodman HCF, LCF, the SAFE diagram and the modes), or the summary table of every impeller of a casing "
     "(impeller 'all'). Returns the acceptance criteria (value, limit, unit, status), the checks and the headline numbers; part "
     "gives one part in full (modes, safe, bore_path, fit, convergence, inputs, model, validation, overspeed_frames, steps). "
     "A few seconds per impeller (fine mesh: longer). solver: centriforge (ours), datum_mesh or both (default both when Datum "
     "Mesh is installed): Datum Mesh solves the same impeller as a full wheel of 10-node tetrahedra (about a minute) and returns "
     "the comparison with ours (each quantity, difference, tolerance, agree), its rotating-disc hand check and the acceptance "
     "judged by the chosen solver; when it is not installed the result says so and is ours. Reports and models: export_file impeller-fea.*.",
     _obj({"casing": CASING, "impeller": _s("Impeller number from 1 (default 1), or 'all' for the table of every impeller"),
           "mesh": _s("Mesh: coarse, medium (default) or fine", enum=["coarse", "medium", "fine"]),
           "shrink_fit_um_per_mm": {"type": "number", "minimum": 0, "maximum": 10, "description": "Shrink fit per mm of bore, µm/mm (0 = automatic, default)"},
           "min_radial_interference_mm": {"type": "number", "minimum": 0, "maximum": 2, "description": "Minimum radial interference, mm (0 = vendor value or automatic)"},
           "diffuser_vanes": _i("Diffuser vanes (0 = vaneless, default)", minimum=0, maximum=60),
           "starts_per_year": _i("Starts per year for the LCF life (default 300)", minimum=0, maximum=100000),
           "solver": _s("Solver whose results judge the acceptance: centriforge, datum_mesh or both (one impeller only)",
                        enum=["centriforge", "datum_mesh", "both"]),
           "part": PART, **PAGE}), "both"),
    ("lube_oil_system", "Auxiliaries › Lube oil system (API 614 console) of the last run: every oil consumer (journal and thrust "
     "bearings, gearbox, driver bearings, gear couplings, seal oil) with its flow, heat and outlet temperature; total flow and heat, "
     "pumps (margin, pressure budget, power at the relief setting, motor), relief, spill-back and temperature control valves, twin "
     "coolers and filters, reservoir capacities and heater, coast-down time with the rundown tank or accumulator, the alarm and "
     "trip set points and the checks. Change its inputs with set_inputs ('lube.…') and run again.",
     _obj({"part": PART, **PAGE}), "both"),
    ("shop_tests", "Mechanical › Shop tests: the API 617 balancing limits (each impeller and the rotor planes), the rotor class, "
     "the thrust, the running-test plan with the predicted response and, with readings, their evaluation: the residual "
     "unbalance check (amplitudes at trial-weight angles), the influence-coefficient (high-speed) balance, the running-test "
     "readings and the overspeed test record (diameters before and after). Readings are used for this call only.",
     _obj({"casing": CASING,
           "residual": _obj({"angles_deg": {"type": "array", "items": {"type": "number"}, "description": "Trial-weight angles, °"},
                             "amplitudes": {"type": "array", "items": {"type": "number"}, "description": "Amplitude at each angle (at least 4)"},
                             "trial_g_mm": {"type": "number", "description": "Trial unbalance, g·mm (default 1.5 x the allowable)"},
                             "allowable_g_mm": {"type": "number", "description": "Allowable residual, g·mm (default: API 617 of the governing plane)"}},
                            ["angles_deg", "amplitudes"]),
           "influence": _obj({"initial": ROWS("Initial vibration: [{probe, amp, phase}]"),
                              "trials": ROWS("Trial runs: [{plane, weight_g_mm, angle_deg, readings: [{probe, amp, phase}]}]")}, ["initial", "trials"]),
           "running_readings": ROWS("Running-test readings: [{probe, speed_rpm, amplitude_um}]"),
           "overspeed_measured": ROWS("Overspeed test: [{location (Bore, Eye, Tip, Shroud OD), before_mm, after_mm}] (diameters)"),
           "overspeed_allowable_um": {"type": "object", "description": "Allowable radial change per location, µm"},
           "part": PART, **PAGE}), "both"),
    ("running_test", "Test › Running test: the API 617 mechanical running test of a casing: the test train, the speed and oil "
     "plan, the predicted probe response (critical speeds, vibration limit), the unbalance response test (URT), the leak test and "
     "the acceptance list; with readings, their evaluation (test log rows {time, N1, V1-X, V1-Y, V2-X, V2-Y, TA1…TA12, T_oil …}, "
     "coast-down points {speed_rpm, probe, amp_um, phase_deg}, URT {critical_rpm, amplitudes_um: {probe: µm}}, leak test "
     "{test_pressure_barg, readings}). Readings are used for this call only. Report: export_file running-test.pdf.",
     _obj({"casing": CASING, "log": ROWS("Test log rows"), "coastdown": ROWS("Coast-down points"),
           "urt": {"type": "object", "description": "URT readings {critical_rpm, amplitudes_um}"}, "leak": {"type": "object", "description": "Leak test {test_pressure_barg, readings: [...]}"},
           "options": {"type": "object", "description": "Options of the page, e.g. {urt_multiple: 4, runout_um: 4, bearing_temp_limit_c, trip_measured_rpm, inspection: {key: true}}"},
           "part": PART, **PAGE}), "both"),
    ("ptc10_test", "Test › PTC 10: the ASME PTC 10 performance test of the design: the test type (1 or 2) and gas, the test "
     "speed and conditions chosen for similarity (flow coefficient, volume ratio, Mach, Reynolds), the test loop, the predicted "
     "lines, the data reduction and conversion to the specified conditions, uncertainty and the acceptance at the guarantee "
     "point. Without logs a simulated test log is used; logs = {section: {speed fraction '0.900': [readings {point, n_rpm, "
     "p1_bara, t1_c, p2_bara, t2_c, dp_kpa or m_kg_s, …}]}}. About 10 s. Report: export_file ptc10.pdf.",
     _obj({"options": {"type": "object", "description": "Test design: {test_type: 1 or 2, method: sandberg_colby / schultz / huntington, speed_adjust_pct, "
                                                       "test_suction_temperature_c, max_test_temperature_c, critical_margin_pct, reynolds_correction, balance_leak_pct, selection, speed_fracs}"},
           "logs": {"type": "object", "description": "Test readings per section and speed fraction (empty = simulated)"},
           "section": SECTION, "part": PART, **PAGE}), "both"),
    ("get_transient_model", "Dynamics › Start-up & trip: the process network of the transient model (volumes, valves with Cv, "
     "stroke and opening, check valve, cooler, the compressor, the anti-surge controller, the driver) and the scenarios "
     "(events in time). The network is the project's own (as edited on the page) or the default one built from the design.",
     _obj({}), "both"),
    ("set_transient_network", "Change the transient model's network: items by id (a node, link or controller of "
     "get_transient_model, or 'driver') and field, e.g. {id: 'FV-100', field: 'stroke_s', value: 1.5}; or reset to the default "
     "network. Stored in the project (dynamics.network); one Undo step.",
     _obj({"changes": {"type": "array", "maxItems": 50, "items": _obj({"id": _s("Item id, or 'driver'"), "field": _s("Field of the item"), "value": {"description": "New value"}}, ["id", "field", "value"]),
                       "description": "The changes"},
           "reset": _b("Back to the default network built from the design")}), "both"),
    ("run_transient", "Dynamics › Start-up & trip: simulate a scenario on the transient model: the summary (surge, reverse "
     "flow, smallest surge margin, highest discharge temperature and pressure, settle-out, stop time, verdict) and the events; "
     "part 'series' gives the compressor's time series (shortened), 'nodes' / 'links' the pressures and flows. 'all' runs every "
     "scenario and compares them. Report: export_file dynamics.pdf.",
     _obj({"scenario": _s("Scenario id: " + ", ".join(SCENARIOS) + " (default esd)"),
           "events": ROWS("Your own scenario instead: events [{t, action: trip / speed / valve / release, id, open, value}]"),
           "duration_s": {"type": "number", "minimum": 1, "maximum": 600, "description": "Duration of your own scenario, s"},
           "all": _b("Run every scenario and compare them"), "part": PART, **PAGE}), "both"),
    ("parametric_study", "Test › Studies › Parametric study: run the design for each value of one input (the whole workflow, "
     "fast level, on copies; the project is not changed) and report the metrics chosen for each. At most 12 values.",
     _obj({"variable": _s("Dotted input path, e.g. bearings.preload, shaft.shaft_diameter_at_impellers_mm, design_basis.max_tip_speed_m_s"),
           "values": {"type": "array", "minItems": 1, "maxItems": 12, "items": {"type": "number"}, "description": "Values in the input's unit"},
           "metrics": {"type": "array", "items": {"type": "string", "enum": STUDY_METRICS}, "description": "Metrics to report (default: efficiency, shaft_power_kw, logdec_with_qa, min_film_um, checklist_fails)"}},
          ["variable", "values"]), "both"),
    ("sensitivity_study", "Test › Studies › Sensitivity: % change of each metric per % change of each input around the current "
     "design (central differences, two fast runs per input; the project is not changed).",
     _obj({"variables": {"type": "array", "maxItems": 10, "items": {"type": "string"}, "description": "Dotted input paths (default: the page's five bearing and aero inputs)"},
           "metrics": {"type": "array", "items": {"type": "string", "enum": STUDY_METRICS}, "description": "Metrics (default as parametric_study)"},
           "rel_step": {"type": "number", "minimum": 0.005, "maximum": 0.3, "description": "Relative step (default 0.05)"}}), "both"),
    ("optimise_design", "Test › Studies › Optimise: find the inputs (each between bounds) that maximise or minimise one metric "
     "with constraints on others (COBYLA, the whole workflow at fast level in the loop). Returns the best inputs, the metrics there, "
     "whether the constraints hold and the history. The project changes only with apply (the best inputs, one Undo step; run "
     "afterwards at full level to confirm).",
     _obj({"variables": {"type": "array", "minItems": 1, "maxItems": 4, "items": _obj({"path": _s("Dotted input path"), "lower": {"type": "number"}, "upper": {"type": "number"}}, ["path", "lower", "upper"]),
                         "description": "Inputs to vary with their bounds (input's unit)"},
           "objective": _s("Metric to optimise", enum=STUDY_METRICS), "sense": _s("max (default) or min", enum=["max", "min"]),
           "constraints": {"type": "array", "items": _obj({"metric": _s("Metric", enum=STUDY_METRICS), "op": _s(">= or <=", enum=[">=", "<="]), "value": {"type": "number"}}, ["metric", "op", "value"]),
                           "description": "Constraints, e.g. {metric: min_film_um, op: '>=', value: 25}"},
           "max_evals": _i("Largest number of workflow runs (default 12, at most 40)", minimum=2, maximum=40),
           "apply": _b("Put the best inputs into the project (one Undo step). Only when the user agreed.")}, ["variables", "objective"]), "both"),
    # ---- charts
    ("edit_chart", "Edit chart (a chart of the view shown, numbered as list_charts): title, axis titles, axis ranges, log "
     "scales, legend, grid, axis style, colour scheme, font size, line width, marker size, height, PNG resolution, and per "
     "series: shown, name, colour, marker, line. Kept on this computer for that chart, as the chart editor keeps it; reset "
     "goes back to the default look. Returns the chart's settings before and after.",
     _obj({"chart": _i("Chart number from list_charts, from 1", minimum=1),
           "changes": {"type": "object", "description": "Settings: title, xlabel, ylabel, y2label (text, '' = default), xlim / ylim ([min, max], null = auto), "
                       "xlog / ylog (true/false), legend (best, upper right, upper left, lower right, lower left, center right, outside, below, none), "
                       "axis_style (prism, box), grid (none, major, both), minor_ticks, frame_legend (true/false), palette (engineering, prism, colorblind, grayscale), "
                       "font_size (7-18 pt), line_width (0.5-4), marker_size (2-14), height_px (200-800), dpi (150, 300, 600, 1200), "
                       "series: {number from 1: {visible, name, color '#rrggbb', marker ('', o, s, D, ^, v, P, X, *), dash (solid, dash, dot, dashdot)}}"},
           "reset": _b("Back to the default look of this chart")}, ["chart"]), "window"),
    ("export_chart", "Export a chart of the view shown (Export menu): PNG (print quality), SVG, PDF or CSV (its data), with the "
     "chart's own edits.",
     _obj({"chart": _i("Chart number from list_charts, from 1", minimum=1), "format": _s("png, svg, pdf or csv", enum=["png", "svg", "pdf", "csv"]),
           "path": PATH, "overwrite": OVERWRITE}, ["chart", "format"]), "window"),
]

ALL_TOOLS = [t[0] for t in _T]
WHERE = {t[0]: t[3] for t in _T}


def annotations(name: str) -> dict:
    ro = name not in CHANGES and name not in WRITES and name not in LOOKS
    a = {"readOnlyHint": ro, "openWorldHint": False}
    if not ro:
        a["destructiveHint"] = name in DESTRUCTIVE
        a["idempotentHint"] = False
    return a


def tools(mode: str = "window") -> list[dict]:
    """The list for tools/list: the window's tools ("window"), or the file server's ("file")."""
    keep = ("both", "window") if mode == "window" else ("both", "file")
    out = []
    for name, desc, schema, where in _T:
        if where not in keep:
            continue
        if mode == "file":
            desc = desc.replace("In the window it opens in its own tab, so nothing open is lost.", "") \
                       .replace("In the window it opens in its own tab (or shows the tab where it is open).", "") \
                       .replace(" One Undo step in the window; the user sees it at once.", " Kept in memory until save_project.")
        out.append({"name": name, "description": desc.strip(), "inputSchema": schema, "annotations": {"title": name.replace("_", " ").capitalize(), **annotations(name)}})
    return out


INSTRUCTIONS = """CentriForge is a centrifugal compressor engineering suite (process sizing, aerodynamic performance and maps,
impellers, rotor, bearings and seals, lateral and torsional rotordynamics, materials, lube oil, drawings, shop tests, API 617 /
API 684 checks). These tools work on the project open in the user's CentriForge window.

- Read before you change: project_summary first, then list_input_groups / get_inputs, list_cases, get_results_summary,
  get_checklist (filter status 'problems'), list_calculations and get_calculation_steps for how a number was found.
- Inputs are addressed by dotted paths ('design_basis.max_tip_speed_m_s', 'cases.Rated.flow_value'); units are in the
  field names (bara, barg, _c = °C, mm, m/s, rpm, kW, %, kg/s). Results carry their units the same way. Give values in that
  unit; convert from the user's units yourself and say so.
- Every change you make goes through the window's Undo and the user sees a note of it. Group related changes in one
  set_inputs call. After changing inputs the results are stale: run (level fast for a quick look, full for the record).
- Use what_if, parametric_study or sensitivity_study to compare values without changing the project; optimise_design finds
  the best inputs and changes the project only with apply.
- The calculations with a page of their own run on the open project: impeller_fea (3D), shop_tests, running_test, ptc10_test,
  get_transient_model / run_transient, get_performance_datasheet; lube_oil_system reads the API 614 console of the last run. They return the headline and a list of parts; read a
  part with part (and 'steps' for the calculation record). Their reports are export_file kinds.
- import_datasheet reads a datasheet the user names and shows the review in the window; it changes the case book only
  with use_cases, after the user has checked the values.
- Ask the user before deleting a case, replacing a file, or saving. Never save unless the user asks. Exports go to the
  Downloads folder unless the user names a path; never replace an existing file unless the user said so (overwrite).
- Results are preliminary engineering estimates (the app states its assumptions and references in each calculation
  record); they support design studies and vendor comparisons and do not certify compliance with API 617.
- Work only through these tools: do not drive the window through the screen and do not start another copy of CentriForge.
  If a tool says the window is closed or the link is off, ask the user to open CentriForge and switch on Tools › AI Link."""

FILE_INSTRUCTIONS = """CentriForge is a centrifugal compressor engineering suite. These tools work on a CentriForge project file
(.cfproj) without the app's window: open_project or new_project, then read, change, run and export it.

- Read before you change: project_summary, list_input_groups / get_inputs, list_cases; run, then get_results_summary,
  get_checklist (status 'problems'), list_calculations and get_calculation_steps.
- Inputs are addressed by dotted paths ('design_basis.max_tip_speed_m_s', 'cases.Rated.flow_value'); units are in the field
  names (bara, _c = °C, mm, m/s, rpm, kW, %). Every change is checked by the app's own model; undo and redo work in memory.
- what_if, parametric_study, sensitivity_study and optimise_design study inputs; impeller_fea, shop_tests, running_test,
  ptc10_test, run_transient and get_performance_datasheet run the calculations of the app's pages, lube_oil_system reads the
  API 614 console of the last run (read a part with part);
  import_datasheet reads a datasheet the user names and changes the case book only with use_cases.
- Nothing is written to the project file until save_project (or save_project_as; an existing file is replaced only with
  overwrite, when the user said so). Ask the user before saving. Exports go to Downloads unless a path is given.
- Results are preliminary engineering estimates with their assumptions and references in each calculation record."""


# ---- prompts (ready-made requests)
PROMPTS = [
    {"name": "review_design", "description": "Review the open design: the checks that fail or warn, why, and what to change.", "arguments": []},
    {"name": "explain_check", "description": "Explain one check of the verification checklist: criterion, how the value was found, what moves it.",
     "arguments": [{"name": "id", "description": "Check id (get_checklist) or its name", "required": True}]},
    {"name": "compare_with_vendor", "description": "Compare CentriForge with the vendor's data of a bundle and list what to ask the vendor.",
     "arguments": [{"name": "bundle", "description": "Bundle number from 1 (default: every bundle)", "required": False}]},
    {"name": "what_if", "description": "What happens to the design when one input takes other values.",
     "arguments": [{"name": "input", "description": "Input path or plain words, e.g. 'max tip speed'", "required": True},
                   {"name": "values", "description": "Values to try, e.g. '280, 300, 320 m/s'", "required": True}]},
]


def prompt(name: str, args: dict | None) -> str:
    a = args or {}
    if name == "review_design":
        return ("Review the compressor design open in CentriForge. Start with project_summary. If the results are missing or stale, "
                "run it (level full). Then get_checklist with status 'problems' and, for each failing or warning check, find the "
                "calculation behind it (list_calculations, get_calculation_steps) and explain in plain words why it fails, which "
                "inputs move it and by about how much. Suggest changes, and try the most promising one with what_if. Do not change "
                "the project unless I agree.")
    if name == "explain_check":
        cid = str(a.get("id") or "").strip()
        if not cid:
            raise ValueError("id is needed (a check id from get_checklist)")
        return (f"Explain the check '{cid}' of CentriForge's verification checklist: find it with get_checklist (search for it if "
                "it is a name), give its criterion, our value, the standard or project basis, then the calculation behind it "
                "(get_calculation_steps of its module: the formula and the numbers), and which inputs move the value and in which "
                "direction. Keep units explicit.")
    if name == "compare_with_vendor":
        b = str(a.get("bundle") or "").strip()
        scope = f"bundle {b}" if b else "every bundle"
        return (f"Compare CentriForge with the vendor for {scope} of the case book: compare_with_vendor (and get_construction). "
                "Summarise where we agree, where the differences are outside the tolerance, the likely reasons (gas, flow basis, "
                "efficiency, surge line, speed) and draft the questions to ask the vendor. Do not change the project.")
    if name == "what_if":
        inp, vals = str(a.get("input") or "").strip(), str(a.get("values") or "").strip()
        if not inp or not vals:
            raise ValueError("input and values are needed")
        return (f"What happens to the design open in CentriForge when '{inp}' takes the values {vals}? Find the input's path with "
                "list_input_groups / get_inputs (convert the values to its unit and say so), then use what_if with those values. "
                "Show a table of the headline results and checks for each value, and say which value you would choose and why. "
                "Do not change the project unless I agree.")
    raise ValueError(f"No prompt '{name}'. Prompts: " + ", ".join(p["name"] for p in PROMPTS))
