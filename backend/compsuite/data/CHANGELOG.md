# CentriForge changelog

Release notes shown on the launcher. Newest first. Releases are published
from version tags (vX.Y.Z) with a Windows installer attached.

## 0.7.17 - 2026-12-28
- **MIT licence**: CentriForge is free and open source under the MIT licence; the installed LICENSE.txt carries the MIT text (0.7.16 still had the earlier all-rights-reserved notice)

## 0.7.16 - 2026-12-28
- **Cancel stops the calculation**: Cancel (and starting a new run, or closing the tab) now stops the analysis on the server within moments, between its steps, instead of letting it run to the end in the background; a cancelled run is never cached or shown
- **Progress while running**: the status bar shows the step the analysis is on (e.g. "Lateral analysis - max clearance") next to the elapsed time
- **"Inputs changed" is exact**: the server now decides which inputs the results depend on, and the window compares its hash with the results' own; the case book's pseudo-component definitions count (they reach the case gases), report labels and the datasheet page do not
- Licence: proprietary, all rights reserved (LICENSE); third-party notices installed with the program

## 0.7.15 - 2026-12-28
- **Local API protected**: the program's API answers its own window on this computer only. A web page of another site (or a site name pointed at this computer) can no longer read, change or delete projects; the development server on another local port still works. A server started on another address allows that address
- **Verified updates**: one-click update downloads the installer to a new private folder and installs it only if its SHA-256 matches the release (GitHub's digest, or the checksum file now published with every release); a mismatch or a missing checksum installs nothing and says why
- **Save as PDF tested before it is offered**: a browser counts only after it has printed a test page, so a broken browser install is skipped (the next one is tried) and the window offers Print instead of failing; the status lists the problem. The printout page loads nothing from other sites and runs no script
- 3D export test works with current OpenCASCADE bindings

## 0.7.14 - 2026-12-27
- **Impossible inputs rejected with a clear message**: an empty case list (was a crash), two design cases, repeated case names, a shaft section with negative length or a bore above its diameter, negative masses, an impeller count of 0, speeds out of order (minimum <= rated <= maximum continuous < trip) and negative or out-of-range acceptance criteria are refused, naming the field
- **Misspelt fields reported**: input fields the program does not know are listed in the checklist (review) instead of being ignored silently, e.g. suction_pressure_bar for suction_pressure_bara
- **Input ranges in the forms**: the limits the server checks are shown and enforced in the input fields, one-sided limits too
- **Fast runs say what they skip**: the detailed bearing cases, impeller FEA, CFD-lite and complete map are review rows "not run"; the status bar shows "Fast run · incomplete" and the report carries a FAST RUN - INCOMPLETE notice. The status bar puts the number of fails first
- **Edition label consistent**: the criteria basis is API 617 9th ed. (2022), the edition the lateral, stability and torsional methods follow; clause numbers of mixed editions removed from the check references; a project naming another edition gets a review row
- **Values that could not be calculated never pass**: a NaN or infinite result in a check is "not calculated" (review)
- **Export gas example described correctly**: 0.5 mol % H2S (sour), no longer called sweet
- Company names removed from references and notes

## 0.7.13 - 2026-12-27
- **Verification shows every rotordynamic failure**: the checklist now lists the detailed lateral evaluation (minimum / nominal / maximum bearing clearance with the oil temperature range, every unbalance distribution): each failing critical speed and close-clearance station is its own fail row; before, only the simpler modal cases were checked, so the default project showed no fails while its maximum-clearance case failed separation margin. An unresolved amplification factor is a review, and a fast run says the detailed evaluation was not run
- **Unreachable operating points always fail**: every case has an "Operating point" check first; a point that is not feasible fails with its reason (pressure not reachable or short, speed out of range, surge, stonewall, invalid stage, suction not a gas) and its surge and speed rows become diagnostics instead of passes
- **Gas compositions checked**: negative, blank, NaN or infinite amounts, an all-zero gas and unknown components are rejected with the component named, instead of being dropped (a negative H2S no longer turns the gas into pure methane)
- **Pseudo-components kept per gas**: two gases using the same pseudo-component name with different properties no longer overwrite each other; each gas, case and case book uses its own definitions
- **Phase reported correctly**: the property models report the phase they find (vapour, supercritical, liquid, two-phase), not always "vapor"; a suction that is not a gas fails its check and the case is not feasible; the gas page shows the phase

## 0.7.12 - 2026-12-20
- **Update check fixed**: when GitHub's API refuses (rate limit on shared networks, proxy) the check now reads the latest release from the GitHub releases page instead, so the launcher no longer shows "offline" while the internet works; trusted certificates from the system store plus certifi
- **Clear reason**: when the check really fails the launcher says why — no internet, limited by GitHub, blocked by a proxy or firewall, or the connection not trusted — instead of only "offline"

## 0.7.11 - 2026-12-17
- **Centre drum on back-to-back rotors**: with the balance-piston role centre drum (the default on back-to-back machines) the rotor has no separate end piston; the drum between the two sections balances the thrust (drum annulus over the hubs with each side's back-cavity pressure), from the stated diameter or area, else the division-wall land. Rotor mass, span, seal list, stability, recirculation, drawings and reports follow. Choose separate piston to keep an end piston
- **Drum leakage limit**: its own criterion, 5 % of the flow of the section it passes again (Criteria › centre drum leakage), instead of the 3 % piston limit; the check names the section
- **Pages**: centre drum on Seals, Rotor (drum diameter, drum force in the thrust table) and Shop tests; AI Link get_seals gives the thrust balance

## 0.7.10 - 2026-12-17
- **Tilting-pad journal bearings, thermo-hydrodynamic**: finite-length film on every pad with pad tilt, pad-by-pad heat balance with hot-oil carry-over, babbitt temperature at the 75/75 sensor and the peak, loss, oil flow and drain temperature, 8 coefficients reduced at running speed; per-pad table and film plots on Bearings. The old short-bearing model was about twice too stiff at short pads
- **Thrust bearing film**: tilting-pad thrust faces with load capacity (film and temperature limits), minimum film, pad temperature, loss and oil flow for normal and reverse thrust; collar sized so the film carries the load
- **Supports and masses**: pedestal stiffness and mass (stated, estimated or rigid) in series with the oil film; every impeller and attached mass shows whether it is stated or estimated
- **Labyrinth leakage**: tooth-by-tooth Neumann carry-over with Chaplygin contraction, last tooth may choke; side-cavity core rotation from the through-flow; seal and cavity solved together. Leakage about 10–20 % lower than before
- **Damper seals**: hole-pattern, honeycomb and pocket-damper seals for the balance piston, division wall or interstage, with leakage and stiffness and damping against whirl frequency (chart on Seals); Level II stability takes them at the first mode's frequency; teeth-on-rotor and abradable labyrinths
- **Balance piston role**: auto, separate piston or centre drum (auto: centre drum on back-to-back machines); stated clearance and vendor leakage go to that seal; division wall leakage as a share of the section it passes again
- **Lube oil system to API 614**: every consumer (bearings, gearbox, driver, couplings, seal oil); pumps and motors, relief and pressure control, twin coolers and filters, reservoir and heater, coast-down, rundown tank or accumulator, alarms and trips, system diagram; 9 checks
- **Example export_gas**: bearing L/D 0.3 → 0.4 (typical tilting pads; the short pads put a critical speed in the operating range with the new bearing model)
- **AI Link**: get_bearings, get_seals and lube_oil_system tools (59)

## 0.7.9 - 2026-12-17
- **Impeller FEA on Datum Mesh**: Impeller FEA › Solver: CentriForge, Datum Mesh or Both; CentriForge builds the whole wheel as a Datum Mesh model (10-node tetrahedra, material at temperature, bore restraints, spin load, shrink fit, gas pressure) and runs Datum Mesh in the background with a progress bar
- **Solver comparison** tab: 24 quantities side by side with stated tolerances, the model assumptions and load checks; acceptance shows both solvers and which one judges
- **Without Datum Mesh**: our solver as before, Open in Datum Mesh saves the model to open by hand; Options › Datum Mesh solver sets the program path
- **Our solver corrected**: the brick element was too stiff in bending (now with incompatible modes); fit pressure and bore growth averaged along the bore; rotating-disc hand check now within 1 %. Peak stresses move a few per cent, tip growth rises and the lowest mode drops about 7 %; no acceptance status changes
- **CalculiX export**: sectors now joined into one body
- **AI Link**: impeller_fea takes the solver choice and returns the comparison

## 0.7.8 - 2026-12-17
- **AI Link**: your own AI assistant (Claude Desktop or Claude Code) works on the open project – Tools › AI Link: switch it on, Add to Claude Desktop (or the command line for Claude Code); "AI Link is on" in the status bar
- **Every command has a tool** (56): read and set any input (checked like the pages, ranges reported), run by level, stage or case, results, checks, calculation steps, cases and case book, datasheet import with its review, construction data, vendor comparison, performance datasheet, impeller 3D FEA, shop tests, running test, PTC 10, transients, parametric and sensitivity studies and the optimiser, charts (edit and export), views, save, print to PDF, exports and the Datum hand-offs; the list is in docs/AI-TOOLS.md
- **Ready-made requests**: review the design, explain a check, compare with the vendor, what-if on an input
- **Safe**: off until you switch it on; this computer only, with a key; every change is one Undo step and shown on screen; unsaved work never overwritten unasked; files only where you open or save them
- **Without the window**: CentriForge --mcp-file works on a saved project (open, new from an example, run, results, save, export)

## 0.7.7 - 2026-12-17
- **Charts to Datum Plot**: a Datum Plot button on every chart writes a .dplot with the data table, axes and units, colours, log scales, limit and reference lines, bands and labelled operating points, and opens it in Datum Plot (one-way copy; what Datum Plot cannot show is listed in its notes)
- **Hand checks to Datum Calc**: "Open in Datum Calc" on the How it is calculated tab of every page – for the page, all records, a record or one step; Datum Calc works each step out itself with units and checks its result against CentriForge's (about two thirds of all steps live; the rest carried as values with the reason)
- **Flow diagram to Datum Schema**: "Open in Datum Schema" on the Dashboard, Case book and Gas & duty pages writes a process flow diagram of the train – scrubbers, compressor sections, coolers and knockouts, side streams, anti-surge loops, driver and gearbox – with stream and equipment data for every case
- Files go to the Datum folder in the CentriForge data folder and open with the Datum app installed; when none is installed the path is shown
- Calculation records completed where a given value was missing (seal discharge coefficients, stress concentration fit)

## 0.7.6 - 2026-12-17
- **Stepped shaft**: the rotor takes a shaft diameter under each impeller, section or zone between sections when the datasheet states them; impeller bores and masses follow; the seal sleeves step down to a stated journal
- **Balance piston from its area**: when the datasheet gives the piston area, the piston diameter follows from it; piston leakage at normal and twice the clearance, compared with the vendor's
- **Critical speeds in the quick run**: undamped and damped criticals with amplification factors also at the fast level, so the critical-speed checks appear there too
- **Train power like the vendor's**: gas power with internal leakage and seal losses, plus bearing losses, and gear losses for the power at the driver, each with its calculation; the vendor's train power, its +4 % tolerance power and the driver power are now read separately and compared like with like
- **Data warnings**: the Case book and All cases pages flag a case whose gas composition does not give its stated molecular weight, or whose two sections share one analysis, with the likely cause
- **Flow coefficient**: a vendor machine with very low-flow impellers is marked for attention with an explanation instead of failing (a design still fails)
- Version numbers are compared as numbers (0.7.10 comes after 0.7.9) in the update check, the release notes and the changelog
- Fixed: a single-case Excel table took rows of numbers as case names; the lateral clearance check ignored an entered seal clearance

## 0.7.5 - 2026-12-16
- **Construction data from the datasheet**: impeller count, diameters and vanes per section, materials of impellers, shaft, balance piston, diaphragms and casing (and other parts), shaft and journal diameters, bearing span, casing split, MCS and trip speed, MAWP, design temperatures, MDMT, hydrotest and relief pressures, sour service, H2S and chlorides, seals and bearings, critical speeds (lateral and torsional kept apart), weights and nozzles; shown and editable on the new Construction tab of the Case book, each with its source page and how the analysis uses it
- **The analysis uses the vendor's machine** in vendor mode: stated diameters, materials, speeds, journals and bearing span replace the estimates (each one recorded); the rotor layout is fitted to the stated bearing span and its mass checked against the stated rotor weight
- **Vendor comparison**: every case and section, vendor against CentriForge – flows, recycle, head, efficiency, power, discharge temperature, speed, surge flow and turndown, critical speeds, MCS and trip – with tolerances stated and editable, a deviation chart and a summary; also in the all-cases report and Excel export
- **Pressure design**: MAWP against the highest discharge of every case, the settle-out and relief pressures; hydrotest; design temperature against the hottest case
- **MDMT**: against the suction and ambient temperatures and the blowdown (autorefrigeration) temperature; every pressure-part material checked for its impact-test rating
- **Sour service** (ISO 15156 / NACE MR0175): H2S partial pressure over all cases against the threshold; every wetted material checked for acceptance, hardness and yield limits; chloride note for stainless grades; the datasheet's sour flag cross-checked
- **Materials database**: low-temperature forgings and castings, shaft and impeller alloys (4340, Alloy 718, 17-4PH conditions, F6NM / CA6NM, 410, 420, duplex) with strength against temperature, impact-test temperature and sour-service status; spec texts on a datasheet are recognised
- **One shaft speed**: every section of a bundle runs at the bundle's speed in the detailed analysis; the worst case's seals feed the lateral analysis; the surge line is anchored to the vendor's surge point of each case
- Fixed: a dense-gas surge search that stopped at the end of its range; a per-impeller diameter stack that lost the map of light-gas cases; the vendor gas power compared with our shaft power

## 0.7.4 - 2026-12-16
- **Much faster**: a full run of a large two-bundle project takes about 8 s instead of about 60 s – vectorised bearing film forces with a coefficient cache, one stacked solve for the unbalance response, a faster impeller FEA and a closed-form equation of state; pages load on demand (start-up code 1064 kB → 403 kB) and print previews build several pages at once. Results are unchanged (checked against the 0.7.3 values)
- **Layout fixed**: panels no longer overlap or squash on laptop screens; charts keep their height, headers wrap, footers stay at the bottom – checked on every view at 1366×768
- **Gas per case and per section**: each operating case can carry its own gas; in a bundle every section uses its own gas and mass flow (after a knockout or side stream); a maximum case without a composition takes the gas of the closest molecular weight; bundle summaries in the Case book
- **Anti-surge recycle**: a case left of the control line runs on the control line with the recycle flow, the machine flow and the power at that flow; control margin per section from the bundle, the vendor's recycle cases or the design basis; one loop per section or one around the bundle
- **Envelope over all cases**: materials use the hottest, coldest, highest-pressure and sourest case; seal leakage and the balance piston are checked for the worst case, which is named
- **Seals**: the seal layout follows the rotor (no interstage seal behind the last impeller of a section, division wall on back-to-back rotors, none on overhung or integrally geared rotors); side-cavity pressures from the core rotation; flow direction worked out, and reversed flows reported
- **CFD-lite**: real-gas sound speed, mass and convergence checks, wall roughness input, and a grid study (GCI on three grids) on the first and last impeller of each section; runs in every full run
- **Drawings**: parts refitted after the analysis; an overhung / integrally geared detail drawing; the bull gear and pinions are sized from the pitch-line speed and the volute spacing
- Removed old unused pages and styles; fixed chart titles and the page tab of print previews

## 0.7.3 - 2026-12-15
- **Every page in the new look**: Import, Case book, All cases, Thermo, Datasheet, CFD-lite, Optimise, Verify, Materials, Impeller FEA, Rotor, Bearings, Lateral, Torsional, Transients, Lube oil, Drawings, 3D model, Report, Shop tests, Run test and PTC 10 now use the 0.7.2 building blocks – header with run status, the page's own check bar, inputs left and results right, and a "How it is calculated" tab
- **One report style – print preview** (File › Print, Ctrl+P, or Print preview on the Report page): the current view or the whole project on A4/A3 sheets, each with our title block and logo; a check summary with a utilisation bar per check; results tables and vector charts that never break across sheets; every calculation step as formula, the same formula with the numbers, and the result
- **Save as PDF** straight from the preview, the same layout as on screen (uses the Edge browser built into Windows); Print sends it to any printer
- **Title block data** (document no., revision, client, prepared / checked / approved) in Setup › Project and on the print page; older project files load with defaults
- Fixed: on short pages the step footer sat in the middle of the page

## 0.7.2 - 2026-12-15
- **A fresh look inside**: new building blocks used by the pages – input fields with unit, source and valid range; folding panels; result tables with units, aligned numbers, pass/attention/fail marks, Copy and CSV; charts in the Datum Plot style with hover readout and export; a check bar on top of each page; empty and loading states. Home, Basis, Gas & duty, Performance map and Impellers are rebuilt with them; the other pages follow in 0.7.3
- **Seals & clearances**: a new view – clearance table from the geometry model, leakage of every seal, rotordynamic coefficients, dry gas seals, and a to-scale section with clickable seals
- **Project targets**: surge-margin target (15 %), eye + interstage leakage limit per stage (5 % of the mass flow) and attention from 90 % of a limit, with two new checks
- **Several projects open**: document tabs with their own results, undo/redo, file and unsaved mark; close asks to save
- **Recovery**: unsaved projects are copied in the background and offered back after a crash
- **Setup step panel**: Gas & duty to Run, each step with its status, inputs in place and Next step
- **Getting started** (eight steps on the example) and a **Glossary** of 63 terms, searchable from Tell Me
- **3D viewer**: explode slider and part groups (rotor, stator, casing, seals, bearings, nozzles)
- Fixed: opening Transients after a run marked the project unsaved

## 0.7.1 - 2026-12-15
- **A detailed machine**: the geometry is now made of real parts – impellers as one solid with bore, shrink fit, eye-seal land and blades; spacer sleeves, balance piston, thrust collar with lock nut, gas seal sleeves, coupling hub; inlet, intermediate and discharge diaphragms with diffuser, crossover bend and return channel with return vanes; labyrinths with their teeth; barrel casing with heads and shear rings or horizontally split casing; flanged nozzles; tilting-pad journal bearings, double-acting thrust bearing and tandem dry gas seal cartridges
- **Rotor–stator fit**: every radial and axial clearance between rotating and stationary parts is measured (eye, interstage, balance piston and end seals; impeller side gaps at both ends of the rotor float) and checked, with no overlap anywhere; the clearance table is on the drawings and in Verification
- **Cross-section** reworked: every part in section with its own hatching (shafts, nuts and rings not hatched), parts list with materials, balloons whose leaders never cross, detail views of the eye seal, balance piston, gas seal and thrust bearing
- **Rotor** on two sheets: the assembly with a fits table (interference and assembly temperature), balance planes and probe areas; the **shaft manufacturing drawing** with ISO 286 tolerances, datums, runout and cylindricity frames, surface texture and the API 617 runout limit
- **Stator** reworked: diaphragm stack, radial view of the return vanes, labyrinth table
- New **rotor–stator assembly** drawing with the clearance table, and **impeller** drawings (meridional section, front view with the blades, blade angles), one sheet per distinct impeller; drawings with several sheets have a sheet picker
- **3D model**: every part revolved exactly, impeller blades and return vanes as solids, flanged nozzles, casing flanges or heads; STEP parts named as in the parts list
- New dependency: Shapely (geometry operations)

## 0.7.0 - 2026-12-15
- **New window**, built the Datum way (SolidJS): a ribbon with a FILE page, a view bar on the left with every module and a status dot (pass, warning, fail, not run), a status bar with the checks passed, and the new logo
- **File page** in place of the launcher: templates, recent projects with autosave recovery, roadmap, version and updates, Export and Options
- **Tell Me** (Ctrl+K): find and run any command or view by typing; F9 runs everything, F1 opens the Theory handbook
- **Help cards**: a ? beside every ribbon group and page says what it is for and how to use it
- The module pages work as before inside the new window

## 0.6.7 - 2026-12-06
- **3D model** of the machine for every type (between-bearing, overhung, integrally geared): shaft, impellers, bearings, casing, covers, nozzles, volutes, bull gear, pinions and gearbox, viewed in the app (3D model tab: orbit, section view, transparent casing, layers, part list)
- **STEP export** (AP214 assembly, one named and coloured solid per part, mm): exact solids of revolution (planes, cylinders, cones) and faceted volutes; opens in SolidWorks, Inventor, Creo, NX, FreeCAD and others. **STL** export as well
- No CAD kernel needed in the installer: CentriForge writes the STEP file itself; every body is checked in OpenCASCADE in the tests (valid solid, volume to 1 %)

## 0.6.6 - 2026-12-06
- **Analysis for every machine type**: overhung and integrally geared machines now get their own rotor analysis – bearings, shaft integrity, seals, lateral rotordynamics (Campbell, damped modes, unbalance response, Level I stability), impeller stress and thrust
- **Overhung rotor** from the machine geometry: impeller beyond the inboard bearing, thrust carried by the thrust bearing (no balance piston), unbalance case at the overhung impeller
- **Pinion rotors**: one analysis per pinion at its own speed, impellers scaled to the pinion diameters; the gear mesh force loads the bearings and bends the shaft; journals sized for the mesh force (L/D 0.8)
- **Gear meshes**: tangential, separating and axial forces, unit load and K-factor per pinion; mesh and windage loss added to the oil system
- **Branched torsional train**: driver, coupling and bull gear with one shaft line per pinion, each meshing with the bull gear
- The casing selector shows the overhung rotor or each pinion; the "not valid" banners are gone

## 0.6.5 - 2026-12-05
- **Machine type**: between-bearing (in-line / back-to-back), **overhung** (single stage) or **integrally geared**, chosen on the geometry inputs
- **Overhung machines**: impeller on the shaft end, axial suction, vaneless diffuser and volute with tangential discharge, bearing housing with both bearings on the drive side; overhang and volute wall checked
- **Integrally geared machines**: bull gear and up to four pinions with one or two impellers each; each pinion at its own speed (tip speed kept, impellers resized for the flow), gear ratios, pitch diameters and pitch-line velocity; bull gear at the motor speed or as entered
- **Volutes** sized from the swirl leaving the diffuser, drawn as spirals; volute table per stage
- **Drawings for both types**: general arrangement (front view with pinions and plan for geared machines; elevation and end view for overhung), sections per pinion, pinion rotors, volutes, nozzle schedule
- Rotordynamic, thrust and torsional results are marked **not valid** for these types until their own models come (0.6.6)

## 0.6.4 - 2026-12-05
- **Drawing set** made from the machine geometry: general arrangement (elevation, plan, end view), cross-section with parts list, rotor, stator and nozzle schedule – dimensioned, to scale, with a title block and revisions
- **DXF, PDF and DWG**: DXF with layers, real dimensions and hatches; vector PDF at true paper size (one drawing or the whole set in one file); DWG through the free ODA File Converter (install it once; CentriForge finds it or you give its path)
- **Sheets A4 to A0**, landscape or portrait, automatic or chosen scale (ISO 5455), first- or third-angle projection
- **Title blocks**: the built-in ISO 7200 block, or **your own template** (any DXF with frame and title block; fields from block attributes or {{TAG}} text, mapped once). Templates are kept in a library and chosen per project or per drawing
- **Drawing register**: number, title, status and revision table per drawing; "Preliminary – not for construction" mark, removable
- Fix: datasheet page previews no longer crash the server when several pages load at once (0.6.3)

## 0.6.3 - 2026-12-05
- **Machine geometry**: one parametric description of the whole bundle (rotor, impellers, diffusers, return channels, discharge collectors, casing, end covers, nozzles, bearings and seals). The drawings (0.6.4), the 3D model (0.6.5) and the FEA (0.6.6) are made from it
- **Drawings & 3D model page**: cross-section of the machine (back-to-back sections mirrored), dimensions, masses, nozzle schedule and checks; download the geometry (JSON) and the cross-section (SVG)
- **Casing sizing**: design pressure from the cases and the settle-out pressure, shell and end-cover thickness to ASME VIII Div. 1 (UG-27 / UG-34) with corrosion allowance, barrel or horizontally split (automatic, from the datasheet, pressure and hydrogen partial pressure)
- **Nozzles** per section sized for the suction and discharge velocity, flange class from ASME B16.5; datasheet nozzle sizes checked at the same flow
- Every geometry input is editable (diffuser ratio, design pressure and temperature, corrosion allowance, velocities, casing bore and length); blank = calculated
- Back-to-back rotors: the second section now starts at the non-drive end and discharges toward the division wall

## 0.6.2 - 2026-12-05
- **Design workflow**: a stage bar takes you through ① Requirements → ② Case screening → ③ Machine → ④ Performance → ⑤ Mechanical → ⑥ Rotordynamics → ⑦ Auxiliaries → ⑧ Drawings → ⑨ Report. Each stage shows Done, Needs attention, Out of date or Provisional; Back / Next on every page; the sidebar is grouped by stage
- **Scope switcher** in the top bar: Bundle › Section › Case. Every page follows it
- **A bundle is one machine**: all impellers of all its sections on one shaft. Rotor, thrust, bearings, lateral and torsional now use the whole bundle (for example 4 + 3 impellers back-to-back, with the division wall and opposing thrust)
- **Vendor machine or CentriForge design** per bundle. Impellers per section, arrangement (in-line / back-to-back), rated speed and design case are editable; without a split, the impellers are shared by section head
- **Fix machine**: the machine decision is recorded; later stages are labelled "Provisional" until it is fixed, and "Out of date" when an input changes after fixing
- **Construction pages read** from the datasheet: impeller count (from the vane list), impeller and shaft diameters, critical speeds, casing split, maximum casing capacity, settle-out pressure, nozzles – each with click-to-source
- New checks: datasheet critical speeds against ours, highest inlet flow against the casing capacity, settle-out pressure
- **All cases: one speed per case per bundle**. The section that needs the highest speed sets it; the other sections throttle the excess pressure or recycle. Note: results of 0.6.1 for the non-governing section change accordingly
- Drawings & 3D model page (placeholder: the drawings come in 0.6.4 and 0.6.5)

## 0.6.1 - 2026-12-05
- New **All cases**: every bundle × section × case is run with its own gas. Each section is sized once on its design case (at the vendor's rated speed when given), and every other case runs on that fixed machine
- Cases below the anti-surge line are run with recycle (10 % in flow from surge); the recycle flow is reported and compared with the vendor's
- Performance curves per case and section, plus a combined map with every case's operating point
- Vendor comparison per case: shaft power, head, efficiency, speed, surge flow, turndown and recycle, each with its difference, limit and status
- New **Performance datasheet** in the CentriForge layout (covers the data of the API 617 datasheet; it is not the API form): standard lines plus your own lines, CentriForge and up to four vendor columns, SI or US units, live checks
- Performance report of all cases in Word, PDF and Excel: summary, checks, case tables, vendor comparison, combined maps and the datasheet of every case
- Theory handbook page for running all cases, recycle and the comparison limits

## 0.6.0 - 2026-12-05
- New **Datasheet import**: open the client's datasheet (PDF with text, or Excel) and the operating cases are read on this PC; nothing is sent anywhere
- Review screen: every value next to the page and box it came from; values whose unit had to be assumed are marked; missing values are left empty to fill in
- Rows the reader does not know are listed; tell it once what a row means and it is remembered for that client
- Checks on import: molecular weight from the composition against the datasheet value, composition totals, site barometer
- New **Cases & bundles**: all cases in one place: bundles (rotors) × cases × sections (stages), each section with its own gas
- Gauge pressures (barg, kPa(g), psig) made absolute with the site barometer; standard flow on a dry basis made wet with the water in the gas; mass flow used when given
- Pseudo-components (C7*, C20+ …) from their molecular weight and liquid density: boiling point, critical constants and acentric factor estimated (Riazi-Daubert, Kesler-Lee)
- Vendor values per case and section kept with the cases (power, head, efficiency, speed, surge flow, turndown, recycle flow, φ, ψ) for the comparison in the next release
- Use any bundle and section for the analysis in one click
- Theory handbook page for the import and the conversions

## 0.5.9 - 2026-12-04
- Easier to read: no more forced capitals (kJ/kg, kW, MPa, φ, ψ, σ, β now show correctly), larger sans-serif labels, units on their own line under column headers, numbers right-aligned under right-aligned headers
- New **Project dashboard**: inputs filled, checks, highest power, smallest surge margin, speed range, every operating case, what needs attention (each linked to the page that fixes it) and the next steps
- The same layout on every module page: title with pass / attention / fail counts, then Results, Inputs, Checks and How it is calculated tabs; long pages split into tabs with an "On this page" list
- Top bar: the full project name and revision, an operating case picker used by every page, Search (Ctrl+K) for modules, cases and inputs, Save, and one Run all button
- Sidebar: a status dot per module (pass, attention, fail)
- Plain input labels with units instead of field names (for example "Unbalance multiple Ua/Ur", "Gas viscosity Pa·s"); °C and ≤ instead of degC and <=
- Status always shown with a word, not colour alone; tables that scroll sideways show a shadow on the hidden side
- Dark mode: charts and drawings follow the theme
- Text size setting (normal, large, small) in the top bar
- Theory handbook in module order, opening on the module you came from; results with a calculation show a small ƒ

## 0.5.8 - 2026-11-10
- Calculation transparency: click any underlined result to see how it is calculated: the formula, the values put into it (each linked to the step that produced it) and the result
- Every module's "How this is calculated" panel lists its calculation steps (per stage, case or bearing) and a symbols table with each symbol's meaning and unit
- Iterative solvers (FEA, CFD-lite, rotordynamics, dynamics) show their governing equations, method, mesh or grid size, convergence and balance checks
- Theory handbook: one page per module with the method, key formulas, what each check means and the limits, in plain words
- References: every standard, book and paper the methods rest on, listed once on the home page

## 0.5.7 - 2026-10-20
- New module **CFD-lite flow**: (A) hub-to-shroud flow field by streamline curvature through the inlet, impeller and vaneless diffuser (relative Mach, velocities, pressure, temperature, flow angle); (B) blade-to-blade loading on hub / mid / shroud with diffusion ratio, pressure-side reversal and inducer choke margin, plus the mid-span passage field; (C) vaneless diffuser with friction, rotating-stall margin and volute radial force; (D) return-channel vane cascade by a panel method (loading, deviation, streamlines); (E) CFD case export (TurboGrid-style curves, boundary conditions, field CSV); animated particles in every field; CFD-lite report
- Robustness: physical limits on the inputs with clear messages (for example a negative pressure or an efficiency entered in %); discharge must be above suction
- Robustness: every report is tested for every example and run level; a browser smoke test opens every page in CI; lint (ruff) in CI
- Robustness: unexpected engine errors reach the app as a readable message; silent fallbacks now write a warning to the log; File > Copy diagnostics collects the version, platform and log tail for a bug report
- The page code is split into one file per domain; unused code removed
- FEA: the von Mises minimum can no longer show a small negative value; the design report gives bearing coefficients in MN/m and kN s/m

## 0.5.6 - 2026-10-20
- New module **Dynamics & anti-surge**: time-domain simulation of the compressor system built from the design (performance map, real-gas properties, volumes, cooler, check valve, ESD, anti-surge and hot-gas bypass valves, driver and the train inertia from the torsional model, anti-surge controller with control line and trip line)
- Studies: emergency shutdown, ESD with hot-gas bypass, normal stop, driver trip, blocked discharge, deep surge (controller out of service), start-up from settle-out and a speed step; every event can be edited (trip, valve moves, controller on / off, speed set-point)
- Editable P&ID: drag the equipment, edit any vessel, valve, the compressor, the driver or the controller, add volumes, coolers, valves, check valves and piping
- Animation: flow along the lines (direction and size), valve openings, live pressure / temperature tags, the operating point moving on the map with the surge and control lines, live trends of margin, speed, pressures, flows, valve positions, power and temperature
- Dynamic simulation report in the house style (P&ID, model tables, events, map trajectory, trends, comparison of all studies, conclusions, sign-off)

## 0.5.5 - 2026-10-19
- 3D FEA viewer: element mesh lines over the results, crisp colour bands (8-16, or smooth) with a labelled colour bar, MAX / MIN markers with values, faint undeformed outline, front / back / side / sector / iso views, fit, axis triad, report-quality picture export (white, 3x) and "Add to report" pictures
- FEA report rebuilt in the house style (cover, contents, sign-off) with banded contour pictures and MAX / MIN, mesh pictures, further fields, hot-spot table, stress along paths, bore contact and shrink fit, spin test, permanent deformation, Campbell / SAFE, mode shapes and the Goodman diagram
- Rotor model drawing in the vendor style (stepped shaft, impellers, added masses, spring-damper bearings, close clearances, CG, stations) in the rotor, lateral and stability pages, with animated mode shapes and deflected shapes over it
- 3D rotor view: whirl orbits at the stations and the deflected centreline, forward (green) and backward (orange) modes
- Torsional page: mass-elastic train model (as in the report) and animated mode shapes on the model; reports add mode shapes on the train / rotor model and damped mode shapes at MCS
- Design-study (calculation) report rebuilt in the house style: datasheet, cases, map, stages and impellers, rotor and shaft, bearings, seals and lube oil, lateral with mode shapes on the rotor, torsional, checklist, methods and sign-off

## 0.5.4 - 2026-10-18
- Fixed the "Unhandled exception in script - WinError 87" dialog: on closing the app the watchdog restarted the engine process while the window process was exiting; the watchdog now stops first, the engine exits quietly if its parent has gone, and the release self-test starts and stops the engine process the way the app does
- Report pictures are sharp and on a white background: the captured 2.5D drawings keep their colours (theme gradients resolved) at high resolution and are embedded in the PDF without resampling
- Torsional report: the train model drawing (mass-elastic stations, coupling springs, gear mesh, station numbers) is shown again
- Code clean-up (unused code removed), the engine log is kept small, README rewritten with every module, the workflows, the reports and the release plan

## 0.5.3 - 2026-10-18
- Shop test illustrations redrawn as one shared 2.5D test train for the MRT and the PT (lube console, VFD, motor, LS / HS couplings with guards, gearbox with toothed gears, compressor with DE / NDE housings and flanged nozzles, seal gas panel), oil and seal-gas lines with flow arrows; the PT adds the closed loop (gas cooler, flow element spool, gas charging, control valve with anti-surge bypass) with red / blue gas flow; instruments can be shown or hidden; the same pictures go into the reports
- Lateral: minimum / average / maximum bearing clearance and oil inlet temperature cases (optionally the two mixed cases), labyrinth and balance-drum seal coefficients in the response model, flexible bearing supports (series stiffness / damping), response curves at every close-clearance station, rotor-weight check against the drawing, bearing make / model
- Torsional: Campbell diagram in absolute values (rpm / Hz), protection clearing time for the short-circuit torque, cumulative fatigue (Miner) over the number of events, torque-reversal check through couplings / gear mesh
- New PDF reports in the CentriForge style: Lateral analysis, Stability analysis and Torsional analysis (cover and summary, contents, scope / references / assumptions, compressor, rotor and bearing data, node-numbered rotor model, bearing and seal coefficients, critical speed map with min / avg / max stiffness, mode shapes, damped Campbell, unbalance response per case with AF / SM notes, deflected shapes, clearance check with the 75 % column, URT check point, screening with sensitivity, screening chart and Kirk-Donald plot, Level II log decrement vs speed, train model, natural frequencies, Campbell, separation margins, steady-state, VSD and short-circuit results, conclusions, appendices, legend and sign-off)

## 0.5.2 - 2026-10-18
- Generic instrument tags and legend instead of a vendor's naming: radial probes DE-X / DE-Y / NDE-X / NDE-Y (45 deg from top dead centre viewed from the driver, API 670 / ISO 20816), axial AX-A / AX-B, keyphasor KPH, bearing TE-DE / TE-NDE / TE-TA / TE-TI, lube oil TE-LO-IN / PT-LO-IN, seal gas FT-SG-DE / FT-SG-NDE, process PT-S / TE-S / PT-D / TE-D / dP-FE, speed SE, power JT. Every tag and description can be renamed on the new "Tags & glossary" tab (saved with the project) and the pages, live tags and reports follow; glossary of abbreviations included
- Reports rebuilt as professional documents: cover with the 2.5D picture from the app and a result summary, contents page, running header and footer with document number, revision and "page i of n", banded tables, legend page and sign-off page (document number, client, equipment tag and sign-off names entered in the app)
- Mechanical running test: slow-roll runout and compensated / uncompensated Bode, orbits at MCS and trip, shaft centreline, critical speeds with AF and API 617 separation margins, sub-synchronous screening, bearings and oil (loads, film, oil flow, temperature rise), lube-oil variation test table, 15-min log with seal vent flows and drain temperatures, overspeed trip test, instrument list with calibration, deviations, inspection findings; more acceptance checks (oil temperature rise, seal vent flow, trip test, separation margin)
- Mechanical running test animation: keyphasor, axial probes, dry gas seal panel with seal gas and vent flows, live tags for vibration, bearing, drain, seal gas, oil and speed
- Performance test animation rebuilt as the full test sequence on a timeline (play, pause, speed, scrub, jump to a speed line): charging, start-up, mechanical run, each point throttled, stabilised and recorded, surge approach with the anti-surge valve, venting and coast-down; live tags on the loop, stability checklist with timer, recorded points, live test map, efficiency, power and fluctuation charts
- Performance test results: PTC 10 Reynolds-number correction (RA / RB), balance-piston and seal leakage, estimated casing heat loss, mechanical losses, stability check per point, work coefficient, similarity per point against its equivalent specified point, discharge pressure curve, surge line, deviation from prediction per speed line, gas composition and properties, worked data-reduction example, conclusions

## 0.5.1 - 2026-10-18
- Fixed the desktop app freezing ("Not responding"), slow loading and the need to restart: on every page load the window bridge exposed the native window object, and pywebview's scan of it waited on the window itself (a deadlock). The bridge now exposes only its file functions; the page API is ready in milliseconds

## 0.5.0 - 2026-10-18
- New module: performance test to ASME PTC 10-2022 - Type 1 (specified gas) or Type 2 (substitute gas) with every test-gas combination (CO2, N2, R134a, CO2/N2, He/N2, custom) screened against the PTC 10 similarity limits, stand limits, critical speeds and the phase envelope; the export gas example loads a CO2 Type 2 test
- Animated 2.5D closed test loop: gas flow coloured by temperature, control valve, cooler, orifice, gas charging, anti-surge, dry-gas-seal panel, live instruments and test map, run a speed line to surge
- Data reduction: ISO 5167 orifice, static-to-total conversion, Sandberg-Colby / Schultz / path head, casing heat loss, conversion to specified conditions, optional speed adjustment, PTC 19.1 uncertainty, API 617 acceptance (head, power 104 %, surge), coast-down check, test log import / export, PDF report
- Mechanical running test: live trend, Bode and spectrum charts under the animated train, probes named 1R1X / 1R1Y / 1R2X / 1R2Y, report with the drawn test train, set-up table, trend chart, Bode and polar plots per probe, spectra per test speed, waterfall and spectrogram
- Faster and more responsive: the engineering engine runs in its own process (no more "Not responding" during analyses, auto-restart if it stops), animations only redraw while playing, heavy pages and the 3D views load on demand (start-up bundle 800 kB -> 300 kB), progress and Cancel for analysis runs, update check cached
- R134a added to the property components

## 0.4.1 - 2026-10-18
- Modules in engineering order: materials, impeller design, impeller FEA, rotor, bearings, shop tests, lateral & stability, torsional, mechanical running test, systems, reports
- Impeller design: velocity triangles, blade angles, de Haller ratio, meridional sketch, vendor-data override with estimate-vs-vendor table
- Impeller FEA validation page as a step-by-step report: inputs, model, validation, results in three views, bore contact length >= 50 %, overspeed by two methods, acceptance table, run-all summary
- Lateral (API 617-2022): min / max bearing clearance cases, unbalance per mode shape and coupling, AF / SM tables, Scc clearance check, deflected shapes
- Stability: cross-coupling per impeller, Level I screening, Level II with labyrinth and balance-piston coefficients at min / max seal clearance
- Torsional: motor - gearbox - compressor train, Campbell with 1X/2X and line frequency, dangerous-mode check, steady-state stresses, coupling Goodman (API 671), VSD harmonics, 2- and 3-phase short circuit
- New module: mechanical running test - animated test train, speed-time plan with oil sequences, predicted Bode / polar / waterfall, acceptance, unbalanced rotor response test, test log, gas leak test, PDF
- Shop tests now cover balancing and overspeed; the running test moved to its own module
- Tilting-pad bearings: optional pivot stiffness; examples updated (VFD motor + gearbox, swirl brakes, Alloy 718 export impellers, sour example 5 impellers per casing) - both examples pass all checks

## 0.4.0 - 2026-10-17
- Impeller FEA Pro: 3D cyclic-sector model (hub, blade, shroud), centrifugal, pressure, thermal and shrink-fit loads
- Elastic-plastic 115 % overspeed with permanent growth, burst margin, Goodman (HCF) and LCF fatigue
- Modes by nodal diameter with stress stiffening, Campbell and SAFE interference diagrams, mode animation
- 3D viewer: all stress / strain / displacement fields, probe, cut plane, extremes, paths, spin-test animation
- Exports: FEA report (PDF), ParaView (.vtu), CalculiX deck (.inp), snapshot PNG
- Shop tests (API 617): balancing limits, residual unbalance check, high-speed balancing, running test, overspeed record, with animations
- Rotor thrust: impellers, balance piston, coupling friction, thrust bearing load and collar speed
- Fixed: impeller geometry for low-pressure high-flow stages (sour gas example), each impeller modelled individually
- Save As dialog for every export, project files (.cfproj) with Open / Save / Save As, recent files and autosave recovery

## 0.3.0 - 2026-10-17
- Faster start: splash window at once, solver loads in the background, no automatic example run
- Start page: new project with guided setup, example gallery, guided tutorial, recent projects, import
- New sour gas reinjection example (30 % H2S, wet first stage)
- All charts redrawn in a GraphPad Prism style (matplotlib), the same in the app and the reports
- Chart editor: titles, axis ranges and log scales, legend, fonts, sizes, colours, markers, line styles
- Data cursor on every chart; export PNG (up to 1200 dpi), SVG, PDF and CSV
- Material assessment rebuilt: per-stage sour/wet table, dew-point and SSC domain charts, corrosion acceptance by component, auto material selection, weld overlay, SOP and contaminant checks, material selection report

## 0.2.0 - 2026-10-17
- New name and logo: CentriForge, compressor engineering suite
- Windows installer with its own app window - no Python, Node or command line needed
- Launcher page with version, release notes and module tiles in workflow order (01-14)
- One-click update from GitHub Releases; projects are kept in Documents/CentriForge
- New engineering look: IBM Plex type, engineering blue, light and dark themes
- Project import and export as JSON files

## 0.1.0 - 2026-10-10
- Thermodynamics, compression, selection and performance maps
- Impellers with axisymmetric FEA and 3D viewer; rotor and shaft design
- Bearings, seals, lateral and torsional rotordynamics
- Material assessment for sour and wet service; lube oil and piping
- Optimisation studies, verification checklist and reports
