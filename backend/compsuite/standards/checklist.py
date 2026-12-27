"""Engineering verification checklist.

Collects the checks of every module into one traceable list. Each item
states the criterion, the value found, the source module and a status:

  pass         - criterion met by the calculated value
  fail         - criterion not met
  attention    - criterion met with little margin, or input estimated
  review       - outside the scope of the software: needs qualified review

The checklist supports engineering review. It is not a certificate of
compliance with API 617, API 614, API 692, ISO 15156 or any other standard.
"""

from __future__ import annotations
import math
import re


_NONFINITE = re.compile(r"(?<![a-z])(nan|-?inf)(?![a-z])", re.I)


def _nonfinite(value) -> bool:
    """0.7.13 (audit CF-022): a value that could not be calculated (NaN / infinite) is never an acceptance result."""
    if isinstance(value, float):
        return not math.isfinite(value)
    return isinstance(value, str) and bool(_NONFINITE.search(value))


def _item(cat, desc, criterion, value, ok, ref, module, note="", attention=False):
    status = "pass" if ok else "fail"
    if ok and attention:
        status = "attention"
    if ok is None:
        status = "review"
    if _nonfinite(value):
        status, value = "review", "not calculated"
        note = ("The value could not be calculated (not a finite number); the check is not evaluated. " + note).strip()
    return {"category": cat, "check": desc, "criterion": criterion, "value": value, "status": status,
            "reference": ref, "module": module, "note": note}


def _status_item(cat, desc, criterion, value, status, ref, module, note=""):
    """Item with an explicit status (pass / fail / attention / review)."""
    if _nonfinite(value):
        status, value = "review", "not calculated"
        note = ("The value could not be calculated (not a finite number); the check is not evaluated. " + note).strip()
    return {"category": cat, "check": desc, "criterion": criterion, "value": value, "status": status,
            "reference": ref, "module": module, "note": note}


def bearing_case_items(lat: dict, tag: str, cr) -> list[dict]:
    """0.7.13 (audit CF-001): checklist rows from the detailed lateral evaluation.

    The detailed evaluation runs every bearing case (nominal, minimum and maximum clearance with the
    oil inlet temperature range) with every unbalance distribution. Every failing critical speed and
    every failing close-clearance station gets its own fail row; a distribution with no failure gets one
    row naming its governing (least margin) critical and its worst station, so nothing that the module
    found can be missing from the checklist. A critical whose amplification factor could not be
    resolved is a review row, never a pass."""
    out = []
    if not lat.get("bearing_cases"):   # the fast level runs critical speeds only: say so, never count it as checked
        return [_status_item("Lateral rotordynamics", f"Detailed lateral evaluation (bearing clearance / oil temperature cases) - {tag}",
                             "Run at the full level", "not run", "review", "API 617 separation margin (detailed bearing cases)",
                             "rotordynamics.lateral", "Fast run: separation margins and close-clearance responses of the "
                             "minimum / nominal / maximum bearing cases are not evaluated. Run the full analysis before relying on the result.")]
    sp = lat.get("speeds") or {}
    for bc in lat.get("bearing_cases") or []:
        for u in bc.get("unbalance") or []:
            scope = f"{tag}, {bc['label']}, {u['label']} unbalance"
            crit = u.get("criticals") or []
            bad = [c for c in crit if not c["pass"]]
            unres = [c for c in crit if c.get("af") is None]

            def row(c, status=None):
                req = c.get("sm_required_pct")
                af = c.get("af")
                return _status_item(
                    "Lateral rotordynamics",
                    f"Separation margin - {scope}: {c['location']} critical {c['speed_rpm']:.0f} rpm"
                    + (f" (AF {af:.2f})" if af is not None else " (AF not resolved)"),
                    "AF < 2.5 or SM >= required" if req is None else f"SM >= {req:.1f} %",
                    f"{c['sm_actual_pct']:.1f} %",
                    status or ("pass" if c["pass"] else "fail"), "API 617 separation margin (detailed bearing cases)",
                    "rotordynamics.lateral",
                    "" if c["pass"] else
                    ("Critical speed inside the operating speed range "
                     f"({sp.get('min_rpm', 0):.0f} - {sp.get('mcs_rpm', 0):.0f} rpm)"
                     if sp.get("min_rpm", math.inf) <= c["speed_rpm"] <= sp.get("mcs_rpm", -math.inf) else
                     f"Below the required margin by {req - c['sm_actual_pct']:.1f} percentage points"))

            out += [row(c) for c in bad]
            out += [row(c, "review") for c in unres if c["pass"]]
            if not bad and crit:
                ok = [c for c in crit if c.get("af") is not None]
                if ok:   # governing = least surplus over the required margin (AF < 2.5 needs none)
                    gov = min(ok, key=lambda c: c["sm_actual_pct"] - (c.get("sm_required_pct") or 0.0) if c.get("sm_required_pct") is not None else math.inf)
                    out.append(row(gov))
            clr = u.get("clearance") or []
            failed = [s for s in clr if not s["qualified"]]
            for s in failed or ([max(clr, key=lambda s: s["corrected_um"] / s["limit_um"] if s["limit_um"] else math.inf)] if clr else []):
                out.append(_item("Lateral rotordynamics", f"Close-clearance response - {scope}: {s['label']}",
                                 f"Scc x Ap <= {cr.clearance_ratio_limit:.0%} of diametral clearance ({s['limit_um']:.1f} um)",
                                 f"{s['corrected_um']:.1f} um", s["qualified"], "API 617 clearance check (detailed bearing cases)",
                                 "rotordynamics.lateral", f"Scc {u.get('scc', 1):.2f}, Ap {s['ap_um']:.1f} um"))
    return out


FAST_SKIPS = [   # (check, what is missing) - 0.7.13 (audit CF-016): the same checks exist in a fast run, as not run
    ("Impeller finite-element stress at overspeed", "impeller_fea"),
    ("CFD-lite flow screening of every impeller", "cfdlite"),
    ("Complete performance map (speed lines, surge and stonewall)", "performance_map"),
]


def fast_not_run(res: dict) -> list[dict]:
    """Checks a fast run does not evaluate, as review rows marked not run, so a fast result never looks complete."""
    if res.get("level", "full") == "full":
        return []
    return [_status_item("Coverage", f"{name} - not run", "Run at the full level", "not run", "review", "Fast run", key,
                         "A fast run skips this analysis; run the full analysis before relying on the result or issuing a report.")
            for name, key in FAST_SKIPS]


def edition_items(cr) -> list[dict]:
    """0.7.13 (audit CF-015): the methods follow one edition; a project checked to another edition needs a review of every
    criterion (the edition text does not switch the rules)."""
    from compsuite.core.model import IMPLEMENTED_EDITION
    ed = (cr.edition or "").lower()
    if "2022" in ed or "9th" in ed:
        return []
    return [_status_item("Review", "Criteria edition differs from the implemented methods", f"Methods follow {IMPLEMENTED_EDITION}",
                         cr.edition or "not stated", "review", "Criteria > edition", "standards",
                         "The lateral, stability, torsional and test criteria are those of " + IMPLEMENTED_EDITION + ". Naming another "
                         "edition does not change them: review every criterion against the edition of the contract.")]


def unknown_field_items(unknown) -> list[dict]:
    """0.7.13 (audit CF-012): input fields the project model does not know were not used; say which, never silently."""
    if not unknown:
        return []
    shown = ", ".join(unknown[:12]) + (f" and {len(unknown) - 12} more" if len(unknown) > 12 else "")
    return [_status_item("Input", "Unrecognised input fields (not used)", "Every input field is known", f"{len(unknown)} ignored",
                         "review", "Project file / API input", "core.model",
                         f"{shown}. Check for a misspelt name (e.g. suction_pressure_bar for suction_pressure_bara) or a field "
                         "from another program; the default value was used instead.")]


PHI_MIN, PHI_MAX = 0.01, 0.16     # usual range of process stages (Lüdtke), phi = Q / ((pi/4) D2^2 u2)


def phi_item(sz: dict) -> dict:
    """Stage flow coefficients at the design case against the usual range.

    Designing (CentriForge sizes the machine) a stage outside 0.01-0.16 is a fail: choose another speed, diameter or split.
    Rating a vendor's machine (bundle in vendor mode) the impellers are the vendor's selection: a very low phi is a fact of that
    machine, not a design error of ours, so it is "attention" with what it means. Below about 0.01 the impellers are very narrow
    (outlet width a percent or so of the diameter): the stage efficiency is low (often 65-75 %), the labyrinth leakage is a large
    share of the flow (the power and the leakage clearance matter more), manufacturing tolerances of the narrow passages show in
    the performance, and the generic stage curves CentriForge uses are extrapolated there - our efficiency, power and surge
    prediction of those stages is less certain; ask the vendor for test data of the stage family. Note the definition: phi =
    Q/((pi/4) D2^2 u2) here; vendors often quote Q/(D2^2 u2), which is pi/4 = 0.785 times ours."""
    st = sz["stages"]
    phis = [s["phi"] for s in st]
    lo, hi = min(phis), max(phis)
    ok = lo >= PHI_MIN and hi <= PHI_MAX
    vendor = (sz.get("bundle") or {}).get("mode") == "vendor"
    names = [s.get("name") or f"section {i + 1}" for i, s in enumerate(sz.get("sections") or [])] or None

    def where(cond):
        out = []
        for k, s in enumerate(st):
            if cond(s["phi"]):
                sec = s.get("section", 0)
                out.append(f"impeller {k + 1}" + (f" ({names[sec]})" if names and sec < len(names) else "") + f" {s['phi']:.4f}")
        return ", ".join(out)
    value = f"{lo:.4f} - {hi:.4f}"
    if ok:
        return _item("Aerodynamics", "Stage flow coefficients", f"{PHI_MIN} <= phi <= {PHI_MAX}", value, True, "Industrial practice (Lüdtke)",
                     "aero.sizing", "Close to the low end: narrow impellers, efficiency and leakage sensitive" if lo < 0.015 else "", attention=lo < 0.015)
    out_lo, out_hi = where(lambda x: x < PHI_MIN), where(lambda x: x > PHI_MAX)
    if vendor:
        note = ("Vendor machine (rating): the impellers are the vendor's selection, not a sizing choice to correct. "
                + (f"Below {PHI_MIN}: {out_lo}. Very narrow impellers - low stage efficiency, labyrinth leakage a large share of the flow, "
                   "performance sensitive to clearances and manufacturing tolerances; the generic stage curves are extrapolated there, so "
                   "our efficiency, power and surge line of these stages are less certain: ask the vendor for test data of the stage family. "
                   if out_lo else "")
                + (f"Above {PHI_MAX}: {out_hi}. High-flow stages - check the inlet Mach number and the vendor's test basis. " if out_hi else "")
                + "phi = Q/((pi/4) D2^2 u2) here; vendors often quote Q/(D2^2 u2) = 0.785 x ours.")
        return _status_item("Aerodynamics", "Stage flow coefficients", f"{PHI_MIN} <= phi <= {PHI_MAX} (rating: attention)", value, "attention",
                            "Industrial practice (Lüdtke)", "aero.sizing", note)
    note = "; ".join(x for x in (f"below {PHI_MIN}: {out_lo} - very narrow impellers: another speed, diameter or impeller split" if out_lo else "",
                                 f"above {PHI_MAX}: {out_hi} - consider a larger diameter or a double-flow first section" if out_hi else "") if x)
    return _item("Aerodynamics", "Stage flow coefficients", f"{PHI_MIN} <= phi <= {PHI_MAX}", value, False, "Industrial practice (Lüdtke)", "aero.sizing", note)


def cfdlite_items(cfd: dict, tag: str = "") -> list[dict]:
    """CFD-lite checks of one impeller (aero/cfdlite.analyse) as checklist items, module prefix "cfd" (the CFD-lite page).

    Design checks that are not met stay "review" (CFD-lite is a screening tool); the solver checks (meridional convergence
    and mass balance, cascade convergence) are "fail" / "attention" when the solution cannot be trusted, and the grid
    convergence index is "attention" above its limit."""
    out = []
    for c in cfd.get("checks", []):
        v = c["value"]
        val = v if isinstance(v, str) else "-" if v is None else f"{v:.3g}"
        out.append(_status_item("CFD-lite", f"{c['check']} - {tag}imp {cfd['impeller']}", c.get("criterion", "-"), val, c["status"],
                                c.get("reference", "CFD-lite"), c.get("module", "cfd"), c.get("note", "")))
    return out


_RANK = {"fail": 3, "attention": 2, "review": 1, "pass": 0}


def cfdlite_casing_items(entries: list[dict], tag: str) -> list[dict]:
    """CFD-lite checks of all impellers of one casing folded into one row per check: the worst status, the value of the
    worst impeller, and the impellers that are not "pass" in the note. The grid-convergence row covers the impellers
    that had the grid study (first and last of each section in a full run)."""
    rows: dict = {}
    for e in entries:
        for c in e.get("checks", []):
            rows.setdefault(c["check"], []).append((e["impeller"], c))
    out = []
    for check, lst in rows.items():
        # worst status; among equal statuses the value furthest on the wrong side of the limit ("<" limits: largest, ">": smallest)
        top = max(_RANK.get(c["status"], 0) for _, c in lst)
        cand = [(i, c) for i, c in lst if _RANK.get(c["status"], 0) == top]
        crit = str(cand[0][1].get("criterion", "")).lstrip()
        num = [(i, c) for i, c in cand if isinstance(c["value"], (int, float)) and not isinstance(c["value"], bool)]
        if num and len(num) == len(cand) and crit[:1] in "<>":
            imp, worst = (max if crit[0] == "<" else min)(num, key=lambda t: t[1]["value"])
        else:
            imp, worst = cand[0]
        v = worst["value"]
        val = v if isinstance(v, str) else "-" if v is None else f"{v:.3g}"
        bad = [f"imp {i}" + ("" if isinstance(c["value"], str) or c["value"] is None else f" {c['value']:.3g}") for i, c in lst if c["status"] != "pass"]
        imps = ", ".join(str(i) for i, _ in lst)
        note = (f"Not met: {', '.join(bad)}" if bad else "All impellers") + f" (impellers {imps})"
        if worst.get("note") and worst["status"] != "pass":
            note += f"; imp {imp}: {worst['note']}"
        nums = [c["value"] for _, c in lst if isinstance(c["value"], (int, float)) and not isinstance(c["value"], bool)]
        if len(lst) > 1 and len(nums) == len(lst) and min(nums) != max(nums) and worst["status"] == "pass":
            val = f"{min(nums):.3g} – {max(nums):.3g}"           # all met: the range over the impellers
        elif len(lst) > 1:
            val = f"{val} (imp {imp})"
        out.append(_status_item("CFD-lite", f"CFD-lite {check} - {tag}", worst.get("criterion", "-"), val,
                                worst["status"], worst.get("reference", "CFD-lite"), worst.get("module", "cfd"), note))
    return out


def _material_items(ma: dict) -> list[dict]:
    """Material assessment: corrosion acceptance, SSC/NACE, MDMT, record evidence, overlay, SOP, contaminants."""
    out, cat, mod = [], "Material assessment", "materials.assessment"
    for c in ma.get("components", []):
        name, sel = c["component"], c.get("selection") or {}
        if c.get("limit_cr") is not None:
            out.append(_status_item(cat, f"Corrosion acceptance - {name}",
                                    f"<= {c['limit_cr']:g} mm/y and <= {c['limit_total']:g} mm",
                                    f"{c['cr_mm_y']:.3f} mm/y, {c['loss_mm']:.2f} mm ({c.get('surface', c['material'])})",
                                    "pass" if c["acceptance"] == "pass" else "fail", "Project corrosion acceptance criteria", mod))
        if sel:
            nace = sel["nace"]
            st = {"compliant": "pass", "not sour": "pass", "conditional": "attention"}.get(nace, "review")
            if sel["proposed"] != c["material"]:
                st, note = "attention", f"Recorded material differs from the proposed {sel['proposed']}"
            else:
                note = "Hardness / SSC qualification to be certified" if nace != "not sour" else ""
            out.append(_status_item(cat, f"SSC / ISO 15156 - {name}: {sel['designation']}", f"Domain {sel['domain'][1:]} service",
                                    nace, st, "ISO 15156-2/3 (NACE MR0175)", mod, note))
            # the recorded material (the datasheet's when stated, else the proposal) against the MDMT, 0.5 K for °F-rounded ratings
            from compsuite.materials.database import get_material
            try:
                rating, mk = get_material(c["material"])["min_temp_c"], c["material"]
            except KeyError:
                rating, mk = sel["min_temp_c"], sel["proposed"]
            out.append(_status_item(cat, f"MDMT - {name}: {mk}", f"Material rating <= {sel['mdmt_c']:g} degC",
                                    f"{rating:g} degC", "pass" if rating <= sel["mdmt_c"] + 0.5 else "fail", "Design basis MDMT", mod))
        st = {"outside": "fail", "evidence": "attention", "within": "pass"}[c["status"]]
        out.append(_status_item(cat, f"Recorded limits - {name}: {c['material']}", "Within recorded, verified limits",
                                "; ".join(c["failures"][:2]) or (f"{len(c['missing'])} evidence item(s) missing" if c["missing"]
                                                                 else "within limits"),
                                st, "ISO 15156 / project material records", mod, "; ".join(c["missing"][:3])))
    w = ma.get("weld_overlay")
    if w and w["required"]:
        for ck in w["checks"]:
            out.append(_status_item(cat, f"Weld overlay {w['alloy']} - {ck['check']}", ck["criterion"], ck["value"] if ck["value"] is not None
                                    else "not recorded", ck["status"], "Project overlay specification", mod, ck["note"]))
    s = ma.get("sop")
    if s:
        val = f"{s['temperature_c']:.1f} degC vs dew {s['dew_point_c']:.1f} degC" if s["dew_point_c"] is not None else "no water"
        out.append(_status_item(cat, "Settle-out (SOP) condensation", "T >= dew point + margin, or trip and standstill limit",
                                val, s["status"], "Material selection basis", mod, "; ".join(s["statements"][2:4])))
    for ck in ma.get("contaminants", []):
        out.append(_status_item(cat, f"Contaminant - {ck['item']}", ck["limit"], ck["value"] if ck["value"] is not None else "not specified",
                                ck["status"], "Process data / API RP 581", mod, ck["note"]))
    return out


def _pressure_sour_items(res: dict) -> list[dict]:
    """Casing pressure / temperature / MDMT (mechanical.pressure) and sour service (materials.service), module prefix "materials"
    (the Materials page)."""
    out = []
    for key, cat, mod in (("pressure_design", "Pressure design", "materials.pressure"), ("sour_service", "Sour service", "materials.sour")):
        for c in (res.get(key) or {}).get("checks", []):
            out.append(_status_item(cat, c["check"], c["criterion"], c["value"], c["status"], c.get("reference", "-"), mod, c.get("note", "")))
    return out


def build_checklist(project, res: dict) -> dict:
    cr, db = project.criteria, project.design_basis
    items = []
    sz = res["sizing"]
    # Process / aero
    from compsuite.thermo.eos import GAS_PHASES, PHASE_TEXT
    dew = (res.get("gas") or {}).get("hydrocarbon_dew_point_c")
    design = project.design_case().name if project.cases else None
    for c in res["cases"]:
        # 0.7.13 (audit CF-004): the gas must be a single-phase gas at the suction, as the property model finds it
        s1 = c.get("suction")
        ph = (s1.get("phase") if isinstance(s1, dict) else getattr(s1, "phase", None)) if s1 is not None else None
        if ph is not None:
            T1 = (s1["T"] if isinstance(s1, dict) else s1.T) - 273.15
            below_dew = c["case"] == design and dew is not None and T1 < dew
            ok = ph in GAS_PHASES and not below_dew
            items.append(_item("Process", f"Suction state is a single-phase gas - {c['case']}", "vapour or supercritical, above the dew point",
                               PHASE_TEXT.get(ph, ph) + (f"; {T1:.1f} degC below the hydrocarbon dew point {dew:.1f} degC" if below_dew else ""),
                               ok, "Model validity (compression of a gas)", "thermo",
                               "" if ok else "The compression model is for a single-phase gas: the results of this case are not valid. "
                                             "Check the composition, suction pressure and temperature."))
        T2 = c["discharge"]["T"] - 273.15 if isinstance(c["discharge"], dict) else c["discharge"].T - 273.15
        if sz["n_sections"] == 1:
            items.append(_item("Process", f"Discharge temperature - {c['case']}", f"<= {db.max_discharge_temperature_c} degC",
                               f"{T2:.1f} degC", T2 <= db.max_discharge_temperature_c, "Design basis", "compression"))
    _REASON = {"pressure_unreachable": "discharge pressure not reachable at any speed", "pressure": "discharge pressure short",
               "speed": "speed outside the operating range", "surge": "inside the surge region", "stonewall": "beyond stonewall (choke)",
               "stage": "stage stacking invalid", "phase": "suction state is not a gas"}
    for op in res["operating_points"]:
        # 0.7.13 (audit CF-005): feasibility is checked first and on its own; a point that is not feasible fails here whatever
        # else could be computed, and its margins below are diagnostics (review), never passes.
        ok = bool(op.get("feasible", False))
        why = ", ".join(_REASON.get(r, r) for r in op.get("reasons") or [])
        items.append(_item("Aerodynamics", f"Operating point - {op['case']}", "Reachable on the map (feasible)",
                           "reachable" if ok else "not reachable" + (f": {why}" if why else ""), ok,
                           "Design basis", "aero.performance", "" if ok else "; ".join(op.get("notes", []))))
        if not ok and "speed_frac" not in op:
            continue
        first = len(items)
        rc_note = (f"On the anti-surge control line with {op['recycle_kg_h']:,.0f} kg/h recycled; without recycle "
                   f"{op['process_surge_margin']:.1%} from surge") if (op.get("recycle_kg_h") or 0) > 1 and op.get("process_surge_margin") is not None else ""
        items.append(_item("Aerodynamics", f"Surge margin - {op['case']}", f">= {cr.surge_margin_min:.0%}",
                           f"{op['surge_margin']:.1%}", op["surge_margin"] >= cr.surge_margin_min - 1e-4, "Purchaser specification",
                           "aero.performance", rc_note, attention=op["surge_margin"] < cr.surge_margin_min * 1.5))
        tg = getattr(project, "targets", None)
        if tg is not None:
            sm_t = tg.surge_margin_target_pct / 100
            items.append(_status_item("Aerodynamics", f"Surge margin vs project target - {op['case']}", f">= {tg.surge_margin_target_pct:g} % (project target)",
                                      f"{op['surge_margin']:.1%}", "pass" if op["surge_margin"] >= sm_t else "attention", "Project targets",
                                      "aero.targets", "" if op["surge_margin"] >= sm_t else
                                      f"Below the {tg.surge_margin_target_pct:g} % project target; the acceptance limit {cr.surge_margin_min:.0%} is checked separately"))
        lo, hi = db.min_operating_speed_pct / 100, db.max_continuous_speed_pct / 100
        items.append(_item("Aerodynamics", f"Speed within operating range - {op['case']}", f"{lo:.0%} - {hi:.0%}",
                           f"{op['speed_frac']:.1%}", lo - 1e-6 <= op["speed_frac"] <= hi + 1e-6, "Design basis", "aero.performance"))
        if not ok:
            for it in items[first:]:
                if it["status"] != "fail":
                    it["status"] = "review"
                    it["note"] = ("Diagnostic only: the operating point is not feasible. " + it["note"]).strip()
    items.append(_item("Aerodynamics", "Machine Mach number", f"<= {db.max_machine_mach}", f"{sz['machine_mach']:.3f}",
                       sz["machine_mach"] <= db.max_machine_mach + 1e-6, "Design basis", "aero.sizing"))
    items.append(phi_item(sz))
    for ci, cas in enumerate(res["casings"]):
        tag = cas.get("label") or f"casing {ci + 1}"
        for imp in cas["impellers"]["impellers"]:
            items.append(_item("Impellers", f"Tip speed vs material capability - {tag} imp {imp['index'] + 1}",
                               f"<= {imp['max_tip_speed_for_material_m_s']:.0f} m/s", f"{sz['tip_speed_m_s']:.0f} m/s",
                               sz["tip_speed_m_s"] <= imp["max_tip_speed_for_material_m_s"], "Rotating-disk stress", "impeller"))
        for st in cas["impeller_stress"]["impellers"]:
            items.append(_item("Structural", f"Overspeed (115 % MCS) average hoop stress - {tag} imp {st['impeller']}",
                               "<= 0.9 Sy", f"{st['overspeed_average_ratio']:.2f} x 0.9 Sy", st["overspeed_average_ratio"] <= 1.0,
                               "API 617 overspeed test / OEM practice", "structural.disk",
                               note=(f"Peak bore von Mises {st['overspeed_yield_ratio']:.2f} x Sy - local yielding, review"
                                     if st["overspeed_yield_ratio"] > 1.0 else ""),
                               attention=st["overspeed_yield_ratio"] > 1.0))
            items.append(_item("Structural", f"Burst margin - {tag} imp {st['impeller']}", f">= {cr.impeller_burst_margin_min}",
                               f"{st['burst_margin']:.2f}", st["burst_margin"] >= cr.impeller_burst_margin_min, "Industrial practice",
                               "structural.disk"))
        sh = cas["shaft"]
        items.append(_item("Shaft", f"Fatigue safety factor - {tag}", f">= {cr.shaft_fatigue_safety_min}",
                           f"{sh['min_fatigue_safety']:.2f} at z = {sh['critical_fatigue_z_m']:.3f} m",
                           sh["min_fatigue_safety"] >= cr.shaft_fatigue_safety_min, "DE-Goodman (Shigley)", "mechanical.shaft"))
        items.append(_item("Shaft", f"Yield safety under transient torque - {tag}", f">= {cr.shaft_yield_safety_min}",
                           f"{sh['min_yield_safety']:.2f}", sh["min_yield_safety"] >= cr.shaft_yield_safety_min, "Langer first-cycle",
                           "mechanical.shaft"))
        for label in cas["bearings"]["bearings"]:
            rated = cas["bearing_rated"][label]
            thd = rated.get("model") == "thd"
            items.append(_item("Bearings", f"Minimum film thickness - {tag} {label}", f">= {cr.bearing_min_film_um} um",
                               f"{rated['h_min_m'] * 1e6:.1f} um", rated["h_min_m"] * 1e6 >= cr.bearing_min_film_um,
                               "Khonsari & Booser (film limit vs surface finish) / vendor practice", "bearings"))
            if thd:
                items.append(_item("Bearings", f"Babbitt temperature at the 75/75 RTD - {tag} {label}", f"<= {cr.bearing_max_babbitt_c} degC",
                                   f"{rated['babbitt_75_75_c']:.0f} degC (pad {rated['babbitt_pad']}; peak {rated['babbitt_peak_c']:.0f} degC)",
                                   rated["babbitt_75_75_c"] <= cr.bearing_max_babbitt_c,
                                   "API 670 5th ed. (RTD at 75/75) / API 617 bearing temperature monitoring", "bearings",
                                   "Pad-by-pad THD, adiabatic film (no conduction): conservative"))
            else:
                items.append(_item("Bearings", f"Babbitt temperature (screening) - {tag} {label}", f"<= {cr.bearing_max_babbitt_c} degC",
                                   f"{rated['babbitt_temperature_est_c']:.0f} degC", rated["babbitt_temperature_est_c"] <= cr.bearing_max_babbitt_c,
                                   "API 617 / vendor limit", "bearings", "Screening estimate - confirm with THD analysis", attention=True))
            items.append(_item("Bearings", f"Unit load - {tag} {label}", f"<= {cr.bearing_max_unit_load_mpa} MPa",
                               f"{rated['unit_load_mpa']:.2f} MPa", rated["unit_load_mpa"] <= cr.bearing_max_unit_load_mpa,
                               "Khonsari & Booser (unit load ranges) / vendor practice", "bearings", attention=rated["unit_load_mpa"] < 0.3,
                               note="Very light load: check pad flutter / stability" if rated["unit_load_mpa"] < 0.3 else ""))
            if thd and rated.get("reynolds_number", 0) > 1000:
                items.append(_item("Bearings", f"Laminar film - {tag} {label}", "Re <= 1000", f"{rated['reynolds_number']:.0f}", None,
                                   "Khonsari & Booser (turbulent films)", "bearings",
                                   "Turbulent film: loss and temperatures from a laminar model are not representative"))
        for c in (cas.get("thrust") or {}).get("checks") or []:
            if c["check"].startswith("Thrust collar"):
                continue
            v = c["value"]
            unit = " um" if "film" in c["check"] else (" degC" if "temperature" in c["check"] else "")
            items.append(_item("Bearings", f"{c['check']} - {tag}", c["criterion"], f"{v:.2f}{unit}" if not unit else f"{v:.1f}{unit}",
                               c["status"] == "pass", c.get("reference", "API 617 thrust bearings"), "bearings.thrust"))
        lat = cas["lateral"]
        for case in lat["unbalance_cases"]:
            for pk in case["peaks"]:
                req = pk["required_separation_pct"]
                items.append(_item("Lateral rotordynamics", f"Separation margin - {tag} critical {pk['speed_rpm']:.0f} rpm (AF {pk['af']:.1f})",
                                   "AF < 2.5 or SM >= required" if req is None else f"SM >= {req:.1f} %",
                                   f"{pk['separation_pct']:.1f} %", pk["pass"], "API 617 separation margin", "rotordynamics.lateral"))
            for a in case["amplitude_checks"]:
                items.append(_item("Lateral rotordynamics", f"Unbalance amplitude at MCS - {tag} mode {case['mode']} {a['location']}",
                                   f"<= {a['limit_um']:.1f} um pk-pk", f"{a['pk_pk_um_1x_unbalance']:.2f} um", a["pass"],
                                   "API 617 unbalance response", "rotordynamics.lateral"))
            worst = max(case["clearance_checks"], key=lambda c: c["ratio"]) if case["clearance_checks"] else None
            if worst:
                items.append(_item("Lateral rotordynamics", f"Close-clearance response - {tag} mode {case['mode']} ({worst['location']})",
                                   f"<= {cr.clearance_ratio_limit:.0%} of clearance", f"{worst['ratio']:.1%}", worst["pass"],
                                   "API 617 unbalance response", "rotordynamics.lateral"))
        items.extend(bearing_case_items(lat, tag, cr))
        stab = lat["stability"]
        items.append(_item("Lateral rotordynamics", f"Level I stability log dec with Qa - {tag}", f">= {cr.lateral_logdec_min}",
                           f"{stab['logdec_with_qa']:.3f}", stab["level1_pass"], "API 617 Level I stability", "rotordynamics.lateral",
                           "" if stab["level1_pass"] else "Level II stability analysis required (see Level II)",
                           attention=False) if not lat.get("stability_api617") else
                     _item("Lateral rotordynamics", f"Level I stability log dec with Qa - {tag}", f">= {cr.lateral_logdec_min}",
                           f"{stab['logdec_with_qa']:.3f}", True, "API 617 Level I stability", "rotordynamics.lateral",
                           "" if stab["level1_pass"] else "Below Level I limit: Level II governs", attention=not stab["level1_pass"]))
        s2 = lat.get("stability_api617")
        if s2 and s2.get("level2"):
            lim = cr.lateral_logdec_level2_min or cr.lateral_logdec_min
            for l2 in s2["level2"]:
                items.append(_item("Lateral rotordynamics", f"Level II stability log dec (rotor+bearings+seals) - {tag} {l2['label']}",
                                   f">= {lim}", f"{l2['delta_f']:.3f}", l2["delta_f"] >= lim, "API 617 Level II stability", "rotordynamics.lateral"))
                # 0.7.10 damper seals: their damping is frequency dependent, so it is read at the first forward mode's whirl frequency.
                for sm in l2.get("seals_at_mode_min") or []:
                    if sm.get("seal_type", "labyrinth") == "labyrinth":
                        continue
                    wcpm = l2.get("whirl_min_seal_cpm")
                    items.append(_item("Lateral rotordynamics", f"Damper seal effective damping at the first forward mode - {tag} {l2['label']} {sm['label']}",
                                       "C_eff = C - k/Omega > 0", f"{sm['C_eff'] / 1e3:.2f} kN s/m", sm["C_eff"] > 0, "API 617 Level II stability / API 684",
                                       "rotordynamics.lateral", (f"At {wcpm:.0f} cpm whirl, minimum clearance; " if wcpm else "")
                                       + f"K {sm['K'] / 1e6:.2f} MN/m, k {sm['k'] / 1e6:.2f} MN/m, C {sm['C'] / 1e3:.2f} kN s/m"))
        seals = cas["seals"]
        wc = seals.get("worst_case") or {}       # a bundle: the leakage of every case on the machine, worst one named
        if seals["balance_piston"].get("present", True):        # overhung and integrally geared rotors have no balance piston
            bp_pct, bp_note = seals["balance_piston"]["leakage_pct"], ""
            if wc and wc.get("balance_piston_pct") is not None and wc["balance_piston_pct"] > bp_pct:
                bp_pct, bp_note = wc["balance_piston_pct"], f"Worst of {wc['cases']} cases: {wc['bp_case']} (design case {seals['balance_piston']['leakage_pct']:.2f} %)"
            items.append(_item("Seals", f"Balance piston leakage - {tag}", f"<= {cr.seal_balance_piston_leakage_max_pct} %",
                               f"{bp_pct:.2f} %", bp_pct <= cr.seal_balance_piston_leakage_max_pct, "Industrial practice", "seals", bp_note))
        for ss in seals.get("section_seals") or []:
            if ss["kind"] == "division_wall":
                # 0.7.11: the centre drum of a back-to-back rotor has its own criterion, a share of the flow of the section it passes
                # again (it does not return to the first suction like a separate piston); the worst case of a bundle governs.
                lim = getattr(cr, "seal_centre_drum_leakage_max_pct", 5.0)
                sec = ss.get("basis_section")
                cd_pct, cd_note = ss["leakage_pct"], ""
                if wc and wc.get("centre_drum_pct") is not None and wc["centre_drum_pct"] > cd_pct:
                    cd_pct, cd_note = wc["centre_drum_pct"], f"Worst of {wc['cases']} cases: {wc['drum_case']} (design case {ss['leakage_pct']:.2f} %); "
                items.append(_item("Seals", f"Division wall (centre drum) leakage - {tag}",
                                   f"<= {lim:g} % of the flow of section {sec} (passes it again)" if sec else f"<= {lim:g} % of the section flow",
                                   f"{cd_pct:.2f} %", cd_pct <= lim, "Industrial practice (centre drum: share of the high-pressure section flow)",
                                   "seals", cd_note + f"{ss['p_up_bara']:.1f} to {ss['p_down_bara']:.1f} bara; {ss['goes']}"
                                   + ("; balances the thrust (no separate piston)" if ss.get("balances_thrust") else "")))
        for co in seals.get("coefficients") or []:
            if co.get("seal_type", "labyrinth") == "labyrinth" or not co.get("rows"):
                continue
            lo = co["rows"][0]
            neg = [r_ for r_ in co["rows"] if r_["K"] < 0]
            items.append(_status_item("Seals", f"Damper seal direct stiffness at low whirl frequency - {tag} {co['label']}",
                                      "K >= 0 (negative K softens the rotor support and lowers the first critical speed)",
                                      f"{lo['K'] / 1e6:.2f} MN/m at {lo['f_hz']:.0f} Hz", "attention" if neg else "pass", "Childs (1993); API 684",
                                      "seals", (f"Negative up to {max(r_['f_hz'] for r_ in neg):.0f} Hz: check the critical speeds and Level II with the "
                                                "frequency-dependent coefficients; a convergent taper raises K" if neg else "Positive over the swept range")))
        for ss in [*(seals.get("section_seals") or []), seals["balance_piston"]]:
            if ss.get("seal_type", "labyrinth") != "labyrinth" and ss.get("present", True) and (ss.get("choked") or ss.get("last_tooth_choked")):
                items.append(_status_item("Seals", f"Damper seal choked at the exit - {tag} {ss.get('name', 'Balance piston')}", "Not choked (bulk-flow model)",
                                          "choked", "attention", "Kleynhans & Childs (1997)", "seals",
                                          "Exit Mach number reached 1/sqrt(kappa): leakage is at its maximum and the coefficients are less certain"))
        lk = seals.get("leakage")
        if lk:
            ei, st_, note = lk["eye_interstage_pct"], lk.get("worst_stage"), ""
            if wc and wc["eye_interstage_pct"] > ei:
                ei, st_, note = wc["eye_interstage_pct"], wc["worst_stage"], f"; worst of {wc['cases']} cases: {wc['eye_case']} (design case {lk['eye_interstage_pct']:.2f} %)"
            status = "fail" if ei > lk["limit_pct"] else "attention" if ei >= lk["attention_fraction"] * lk["limit_pct"] else "pass"
            items.append(_status_item("Seals", f"Eye + interstage leakage per stage - {tag}", f"<= {lk['limit_pct']:g} % of mass flow, worst stage (attention from {lk['attention_fraction']:.0%} of it)",
                                      f"{ei:.2f} %", status, "Project targets", "seals.leakage",
                                      f"Worst: stage {st_}; all {len(seals['labyrinths'])} stages together {lk.get('total_pct', 0):.2f} % ({lk['eye_interstage_kg_s']:.3f} kg/s){note}"
                                      + (f"; interstage flow reversed at {', '.join(r.split()[-1] for r in lk['reversed'] if r.startswith('Interstage'))}"
                                         if any(r.startswith("Interstage") for r in lk.get("reversed") or []) else "")))
        cond = seals["end_seals"].get("conditioning")
        if cond and cond.get("superheat_margin_c") is not None:
            items.append(_item("Seals", f"Seal gas superheat above dew point - {tag}", f">= {project.seals.seal_gas_superheat_margin_c} degC",
                               f"{cond['superheat_margin_c']:.1f} degC", not cond["heater_required"], "API 692", "seals",
                               "Seal gas heater required" if cond["heater_required"] else ""))
    tor = res.get("torsional")
    if tor:
        for c in tor["interference"]["checks"]:
            if "VFD" in c["excitation"]:
                items.append(_item("Torsional", f"VFD harmonic coincidence {c['mode_hz']:.1f} Hz vs {c['excitation']}",
                                   "Evaluate by forced response if within band", f"{c['separation']:.1%}", True,
                                   "API 617 / API 684 (VFD trains)", "torsional",
                                   "Within harmonic band: forced-response evaluation with drive-supplied harmonics required"
                                   if not c["pass"] else "", attention=not c["pass"]))
                continue
            items.append(_item("Torsional", f"Separation {c['mode_hz']:.1f} Hz vs {c['excitation']}",
                               f">= {cr.torsional_separation_margin:.0%}", f"{c['separation']:.1%}", c["pass"], "API 617 torsional",
                               "torsional"))
        for s in tor["stress"]:
            items.append(_item("Torsional", f"Shaft torsional fatigue - {s['shaft']}", ">= 1.5", f"{s['goodman_safety']:.2f}",
                               s["goodman_safety"] >= 1.5, "Goodman", "torsional"))
    for use, scr in res["materials"].items():
        sel = scr["selected"]
        items.append(_item("Materials", f"{use.title()} material '{sel['key']}' screening", "Temperature range, sour availability, strength",
                           ", ".join(k for k, v in sel["checks"].items() if not v) or "all screening checks met",
                           sel["suitable"], "ISO 15156 / API 617", "materials",
                           "Record documented service limits and evidence for this material"))
    items += _material_items(res.get("material_assessment") or {})
    items += _pressure_sour_items(res)
    for ci, cas in enumerate(res["casings"]):
        for f in (cas.get("impeller_fea") or {}).get("impellers", []):
            items.append(_item("Structural", f"Impeller FEA overspeed peak - casing {ci + 1} imp {f['impeller']}", "Peak von Mises <= Sy (local)",
                               f"{f['yield_utilisation_overspeed']:.2f} x Sy", True, "API 617 overspeed test", "structural.impeller_fea",
                               "Local peak above yield: review with detailed 3D FEA" if f["yield_utilisation_overspeed"] > 1 else "",
                               attention=f["yield_utilisation_overspeed"] > 1))
    lube = res.get("lube")
    if lube:                                        # 0.7.10: the API 614 console checks of auxiliary/lube.py
        for c in lube.get("checks") or []:
            items.append(_status_item("Auxiliaries", c["check"], c["criterion"], c["value"], c["status"], c["reference"], "auxiliary.lube",
                                      c.get("note", "")))
    pip = res.get("piping")
    if pip:
        for side in ("suction", "discharge"):
            p = pip[side]
            items.append(_item("Piping", f"{side.title()} line rho v^2", f"<= {project.piping.rho_v2_limit_pa:.0f} Pa",
                               f"{p['rho_v2_pa']:.0f} Pa (NPS {p['nps_in']})", p["rho_v2_pa"] <= project.piping.rho_v2_limit_pa,
                               "Industrial practice", "piping"))
    for txt in ("Casing pressure design and nozzle loads (API 617 / ASME VIII); MAWP, hydrotest and MDMT screened above",
                "Confirm impeller 3D FEA on the vendor CAD geometry",
                "Rotor balancing grade and procedure (API 617)",
                "Confirm Level II stability with vendor seal / impeller coefficients",
                "Detailed bearing THD analysis and vendor coefficients",
                "Dry gas seal system design per API 692; lube console vendor data (pump curves, cooler and filter data sheets) per API 614",
                "Material certification, hardness and SSC qualification per ISO 15156",
                "Datasheet completeness and purchaser specification review"):
        items.append(_item("Review", txt, "Qualified engineering review", "not evaluated by software", None, "-", "-"))
    if res.get("cfdlite"):                          # CFD-lite of every impeller (full run): one row per check and casing
        by_cas: dict = {}
        for e in res["cfdlite"]:
            by_cas.setdefault((e["casing"], e.get("tag", "")), []).append(e)
        for (_, tag), es in by_cas.items():
            items += cfdlite_casing_items(es, tag)
    for c in (res.get("geometry") or {}).get("checks", []):
        items.append(_status_item("Geometry", c["item"], "-", c["text"], c["status"], "ASME VIII-1 / B16.5 / API 617", "drawings"))
    items += unknown_field_items(getattr(project, "_unknown", None))
    items += edition_items(cr)
    not_run = fast_not_run(res)
    items += not_run
    counts = {k: sum(1 for i in items if i["status"] == k) for k in ("pass", "fail", "attention", "review")}
    return {"items": items, "counts": counts, "criteria_edition": cr.edition, "level": res.get("level", "full"),
            "not_run": [i["check"] for i in items if i["value"] == "not run"],
            "disclaimer": "Preliminary engineering checks. Not a certificate of compliance. Qualified review required."}
