# AI Link tools: every command and its tool

The AI Link (Tools › AI Link, 0.7.8) lets the user's own AI assistant (Claude Desktop or Claude Code, through MCP, the Model
Context Protocol) work on the project open in CentriForge. The rule, from the Datum family: **every command has a tool**, so the
assistant never needs the screen. This table maps each ribbon group and view to its tools: ✅ has a tool, — on purpose not
(with the reason).

How it fits together (the Datum design, `AI-LINK.md`, in Python):

```
Claude Desktop ──stdio (MCP, one JSON-RPC message per line)──▶ CentriForge.exe --mcp  (or CentriForge-link.exe in the extension)
                                                                   │ reads ai-link.json (port, key, pid) in the app's data folder
                                                                   ▼
                                     127.0.0.1:<random port>, one JSON line {"key","name","arguments"}   (compsuite/ai/link.py,
                                                                   ▼                                    in the engine process)
                     the window asks for the call (GET /api/ai/next) ──▶ runs it on the open project (frontend/src/shell/ai.tsx;
                     reads and changes through POST /api/ai/exec = compsuite/ai/assist.py) ──▶ a change: one Undo step and a note
```

- Tools: `backend/compsuite/ai/tools.py` (list, annotations, instructions, prompts) and `assist.py` (what each does, through
  the app's own model and engine). Window-only tools run in `frontend/src/shell/ai.tsx`.
- Without the window: `CentriForge.exe --mcp-file FILE`, `python -m compsuite.ai --mcp-file FILE` or `compsuite mcp FILE`
  (`compsuite/ai/mcpfile.py`): the same tools on a `.cfproj` file, in memory until `save_project`.
- 59 tools with the window, 48 on a file; 4 prompts: `review_design`, `explain_check(id)`, `compare_with_vendor(bundle)`,
  `what_if(input, values)`.
- The calculations with a page of their own (`compsuite/ai/pages.py`) run the page's engine code on the open project and
  answer with the headline (acceptance criteria and checks with units) and a list of parts; `part` reads one part in full,
  paged, and `part: "steps"` its calculation record. Readings given to a test tool (shop tests, running test, PTC 10) are used
  for that call; the page keeps the user's own.

| Tab › group | Command | Tool |
|---|---|---|
| File | New project, templates and examples | ✅ `new_project` (example or blank; a new tab, never over open work), `list_examples` |
| File | Open | ✅ `open_project` (the path the user names; a new tab, or the tab where it is open) |
| File | Save, Save As | ✅ `save_project`, `save_project_as` (only when the user asks; an existing file only with `overwrite`) |
| File | New tab, switching tabs | ✅ `list_documents`, `switch_document` |
| File | Import a datasheet | ✅ `import_datasheet` (a PDF or Excel file the user names: the extractor's review, shown on the Datasheet import view for the user to check; the case book changes only with `use_cases`, one Undo step) |
| File | Export (reports, drawings, 3D models, project file) | ✅ `export_file` (every kind of the Export page), `save_project_as` |
| File | Print, Save as PDF | ✅ `print_pdf` (the view shown or the whole project); printing on paper: — (the user's printer) |
| File | Options, Updates, Recover | — (the user's own settings and installs) |
| Home › Project | Setup, Design basis | ✅ `open_view`, `list_input_groups`, `get_inputs`, `set_inputs` |
| Home › Run | Run all (F9), Run stage, Rerun changed | ✅ `run` (level full / fast, scope analysis / all_cases, `only_if_changed`) |
| Home › Run | Cancel the run | ✅ `cancel_run` |
| Home › Run | Checks | ✅ `get_checklist` (filter by status, category, module, words; stable ids) |
| Home › Case | Bundle › Section | ✅ `set_scope` |
| Home › Case | Case, Casing / Pinion | ✅ `pick_case` |
| Home › Overview | Dashboard, Verification, Report | ✅ `project_summary`, `get_results_summary`, `get_checklist`, `open_view` |
| Home › Window | Tell Me | — (the assistant has the tools) |
| Aero › Requirements | Design basis, Gas & cases | ✅ `get_inputs`, `set_inputs`, `list_cases`, `get_case`, `add_case`, `set_case`, `delete_case` |
| Aero › Requirements | Case book (bundles, sections, cases, vendor values, construction) | ✅ `list_cases`, `get_case`, `add_case`, `set_case`, `delete_case`, `set_vendor_data`, `get_construction`, `set_construction` |
| Aero › Requirements | Datasheet import | ✅ `import_datasheet` (as File › Import) |
| Aero › Selection | Selection & maps | ✅ `get_results` (`sizing`, `operating_points`, `performance_map`), `list_charts` |
| Aero › Selection | Performance datasheet (vendor columns, custom lines) | ✅ `get_performance_datasheet` (lines with specified, CentriForge and vendor values, the sheet's checks), `set_performance_datasheet` (vendor columns and values, custom and hidden lines, units, notes), `compare_with_vendor` |
| Aero › Studies | All cases | ✅ `run` scope all_cases, `compare_with_vendor` |
| Aero › Studies | Thermo | ✅ `get_results` (`gas`, `case_gas`); the property chart: `list_charts`, `send_chart_to_datum_plot` |
| Aero › Performance report | Word, PDF, Excel | ✅ `export_file` (`casebook.docx` / `.pdf` / `.xlsx`) |
| Mechanical › Impellers | Impeller design, CFD-lite | ✅ `get_results` (`casings.0.impellers`, CFD-lite in the full run), `get_calculation_steps` |
| Mechanical › Impellers | Impeller FEA (3D) | ✅ `impeller_fea` (one impeller: acceptance, checks, modes, SAFE, fit, convergence, steps; or every impeller of a casing; `solver` centriforge, datum_mesh or both: the Datum Mesh comparison and the acceptance judged by the chosen solver), `export_file` (`impeller-fea.pdf`, `.vtu`, `.inp`) |
| Mechanical › Impellers | CFD-lite report and files | ✅ `export_file` (`impeller-cfd.pdf`, `impeller-cfd.zip`) |
| Mechanical › Rotor | Rotor & thrust, Bearings & seals | ✅ `get_bearings` (journal bearings at MCS: THD babbitt 75/75 and peak, film, loss, oil flow and drain temperature, 8 coefficients, per-pad table with `pads`; thrust film and capacity for the normal and reverse load; supports with their sources; the oil interface `loss_kw` / `oil_flow_lpm` / `oil_out_c` per bearing), `get_results` (`casings.0.rotor`, `…bearing_rated`, `…bearings` coefficients against speed, `…thrust.film`, `…seals`, `bearing_oil`), `get_inputs`/`set_inputs` (`shaft`, `bearings`, `seals`) |
| Mechanical › Seals | Seals & clearances (seal types, damper seals, balance-piston role, coefficients against frequency) | ✅ `get_seals` (every seal with type, clearance, leakage and its % basis, 2x-clearance flow, the seal the vendor's balance piston is read as; `thrust_balance`: separate piston, or on a back-to-back rotor the centre drum (diameter, area, force; no end piston then); the centre drum's leakage limit as a share of the section it passes again (`criteria.seal_centre_drum_leakage_max_pct`); `show: coefficients` for K, k, C, c, C_eff against whirl frequency), `get_inputs`/`set_inputs` (`seals`: `balance_piston_seal`, `interstage_seal`, `labyrinth_type`, `balance_piston_role`, `damper_*`, `pocket_*`) |
| Mechanical › Materials & tests | Materials | ✅ `get_results` (`materials`, `material_assessment`, `sour_service`), `export_file` (`material-selection.pdf`) |
| Mechanical › Materials & tests | Shop tests | ✅ `shop_tests` (balancing limits, rotor class, thrust; residual unbalance, influence-coefficient balance, running readings and overspeed record from the readings given); tags and report data: `set_inputs` (`test_tags`, `test_doc`) |
| Mechanical › Rotor CAD | Rotor STEP, STL | ✅ `export_file` (`rotor.step`, `rotor.stl`) |
| Dynamics | Rotor model, Bearing coefficients | ✅ `get_results` (`casings.0.…`; bearing supports and their sources `casings.0.lateral.supports`, attached masses with stated / estimated sources `casings.0.lateral.mass_sources`) |
| Dynamics › Lateral | Campbell & stability | ✅ `get_results` (`casings.0.lateral`), `get_calculation_steps`; the analysis reports: `export_file` (`lateral-analysis.pdf`, `stability-analysis.pdf`) |
| Dynamics › Train | Torsional | ✅ `get_results` (`torsional`), `get_inputs`/`set_inputs` (`train`), `export_file` (`torsional-analysis.pdf`) |
| Dynamics › Train | Start-up & trip (transients) | ✅ `get_transient_model` (network and scenarios), `set_transient_network` (the P&ID's values, or reset; in the project, one Undo step), `run_transient` (a scenario, the assistant's own events, or every scenario compared), `export_file` (`dynamics.pdf`) |
| Auxiliaries | Lube oil & piping, Seals | ✅ `lube_oil_system` (API 614 console: consumers, pumps, valves, coolers, filters, reservoir and heater, coast-down with the rundown tank or accumulator, set points, checks; `part` for each table and `steps`), `get_results` (`lube`, `piping`), `get_inputs`/`set_inputs` (`lube`, `piping`, `seals`) |
| Drawings | Drawing set, 3D model (views) | ✅ `open_view`; the sheets' title block: `set_inputs` (`drawings.*`) |
| Drawings › Export | DXF, DWG, PDF; STEP, STL | ✅ `export_file` (`drawings.*`, `model3d.*`) |
| Report › Reports | Report PDF, HTML, Results Excel, JSON | ✅ `export_file` |
| Report › File | Print, Export | ✅ `print_pdf`, `export_file` |
| Test | Running test | ✅ `running_test` (plan, predicted response, URT, leak test, acceptance; the test log, coast-down, URT and leak readings given), `export_file` (`running-test.pdf`); tags and documents `set_inputs` |
| Test | PTC 10 | ✅ `ptc10_test` (test design, similarity, data reduction and conversion, acceptance; the readings given or the simulated log), `export_file` (`ptc10.pdf`) |
| Test › Studies | Optimise (parametric, sensitivity, optimiser) | ✅ `parametric_study`, `sensitivity_study`, `optimise_design` (the best inputs into the project only with `apply`, one Undo step), `what_if` |
| Tools › AI | AI Link | — (the user switches it) |
| View | Theme, text size, zoom, ribbon, Tell Me | — (the user's look) |
| View bar | Every view, and its tabs | ✅ `open_view` (view and tab), `get_view` |
| Every chart | Datum Plot | ✅ `list_charts` (title, axes, ranges, series, the chart's edits), `send_chart_to_datum_plot` |
| Every chart | Edit chart | ✅ `edit_chart` (titles, ranges, log scales, legend, grid, style, sizes, each series; or reset; kept on this computer per chart, as the editor keeps it). Window only: a file has no charts on screen |
| Every chart | PNG / SVG / PDF / CSV | ✅ `export_chart` (with the chart's edits; Downloads or the path given, never over a file unasked) |
| How it is calculated | The steps, Open in Datum Calc | ✅ `list_calculations`, `get_calculation_steps`, `open_in_datum_calc` |
| Machine train | Open in Datum Schema | ✅ `open_in_datum_schema` |
| Help | Theory handbook (F1) | ✅ `get_theory` |
| Help | Getting started, Glossary, Shortcuts, Tutorial, What is this, Report an issue, Releases, Diagnostics | — (help for the user) |
| Every change | Undo, Redo | ✅ `undo`, `redo` (and the user's own Ctrl+Z takes back the assistant's change) |
| Anything else | Any input of the project | ✅ `set_inputs` (any dotted path, checked by the app's model) |

Coverage in 0.7.8: every command of the File page, the Home, Aero, Mechanical, Dynamics, Auxiliaries, Drawings, Test and Report
tabs, the view bar and every chart has a tool. Left out on purpose (—): the user's own settings, installs and look (Options,
Updates, Recover, View), the AI Link switch itself, Tell Me and the help pages (the assistant has the tools), and printing on
paper (the user's printer). The datasheet import reads and shows the review; the cases reach the case book only when the user
agrees (`use_cases`). Without the window (`--mcp-file`) every tool works except those of the window itself: views, tabs,
documents, charts, the print preview and the case and casing shown.

## Safety (AI-LINK.md §4)

1. The listener binds 127.0.0.1 only, on a port the system picks, and only while the user has the link on (off by default; the
   switch is remembered in settings.json).
2. A new 128-bit key each time the link is switched on, in `ai-link.json` (readable by the user only), compared in constant
   time; a wrong key is refused before anything runs. The window's routes (/api/ai/…) answer the app's own page only (no other
   web site, no other host name).
3. One call at a time; requests capped at 8 MB with a 10 s read time; a failing tool is an error for the assistant, never a crash.
4. Every change goes through the app's own model (ranges, units, discharge above suction …), all or nothing, as one Undo step
   of the open document, with a note in the window.
5. Nothing is saved unless the user asks; deleting, saving and opening are annotated destructive; an existing file is never
   replaced unless the user said so (`overwrite`); opening another project never touches unsaved work (a new tab in the window;
   `discard` in file mode).
6. Files are read only where the user points (a `.cfproj` to open, a PDF or Excel datasheet to import) and written only to
   Downloads, the path the user gives, or the Datum hand-off folder.
7. No network, no telemetry, no account: the link runs through the user's own assistant app on the same computer.
