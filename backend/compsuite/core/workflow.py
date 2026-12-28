"""Integrated engineering workflow.

Runs the modules in dependency order on one Project so every result
responds to every input:

  gas properties -> case compression -> sizing / stage design -> map and
  operating points -> materials -> impellers -> rotor assembly ->
  bearings -> shaft integrity -> seals -> lateral rotordynamics ->
  impeller stress -> torsional train -> lube system -> piping ->
  verification checklist

``level`` controls the cost: "full" (all analyses), "fast" (coarser
bearing tables, no Campbell/maps refinement) for optimisation loops.
"""

from __future__ import annotations

import logging

import math
import time

import numpy as np

from compsuite import __version__
from compsuite.aero.performance import operating_point, performance_map
from compsuite.aero.sizing import size_compressor
from compsuite.auxiliary.lube import lube_system
from compsuite.bearings.journal import bearing_performance, bearing_tables, size_journal
from compsuite.compression.process import evaluate_case
from compsuite.core.trace import input_hash, record
from compsuite.core.units import k_to_c
from compsuite.impeller.geometry import impeller_set
from compsuite.materials.assessment import material_assessment
from compsuite.materials.database import at_temperature, screen_materials
from compsuite.mechanical.rotor import build_rotor, fe_model
from compsuite.mechanical.shaft import shaft_integrity
from compsuite.piping.flow import piping_analysis
from compsuite.rotordynamics import fe
from compsuite.rotordynamics.lateral import bearing_cases, lateral_analysis
from compsuite.seals.seals import seal_analysis
from compsuite.standards.checklist import build_checklist
from compsuite.structural.disk import impeller_stress
from compsuite.structural.impeller_fea import impeller_fea
from compsuite.mechanical.thrust import thrust_analysis
from compsuite.thermo.backends import make_gas
from compsuite.core.jobs import checkpoint
from compsuite.torsional.train import build_train, torsional_analysis


def _gas_summary(gas, project) -> dict:
    case = project.design_case()
    st = gas.state(case.suction_temperature_c + 273.15, case.suction_pressure_bara * 1e5)
    dews = []
    try:
        dews = gas.dew_points(case.suction_pressure_bara * 1e5)
    except Exception as exc:  # noqa: BLE001 - phase solver failures are reported as unknown
        logging.getLogger(__name__).warning("fallback at workflow.py:54: %s", exc)
        pass
    return {"composition": gas.composition, "mw": gas.mw(), "engine": getattr(gas, "engine", "built-in"),
            "suction_state": st, "hydrocarbon_dew_point_c": k_to_c(max(dews)) if dews else None,
            "ph2s_suction_bar": gas.composition.get("H2S", 0.0) * case.suction_pressure_bara,
            "pco2_suction_bar": gas.composition.get("CO2", 0.0) * case.suction_pressure_bara}


def case_gas(project, case):
    """The property model of one operating case: its own gas (a case of the case book carries the composition at the inlet of its
    section) or the project gas. Set-ups are cached per composition by make_gas."""
    g = case.gas or project.gas
    return make_gas(g.components, g.backend, case_pseudo(project, case))


def case_pseudo(project, case=None) -> list:
    """0.7.13 (audit CF-002): the pseudo-component definitions a case's gas uses: its own, then the project gas's, then the
    case book's (the first that names one wins). They travel with the gas, so no other project or case can change them."""
    from compsuite.thermo.pseudo import merged
    return merged(case.gas.pseudo if case is not None and case.gas is not None else None, project.gas.pseudo,
                  getattr(getattr(project, "case_book", None), "pseudo", None))


def _case_gas_rows(project, cases_out) -> list[dict]:
    """Per case: where the gas comes from and its molecular weight, k = cp/cv and Z at the case's suction (real-gas model)."""
    rows = []
    for c, out in zip(project.cases, cases_out):
        s1 = out.get("suction")
        x = (c.gas or project.gas).components
        rows.append({"case": c.name, "own_gas": c.gas is not None, "note": c.gas_note, "mw": getattr(s1, "mw", None),
                     "k1": getattr(s1, "k", None), "z1": getattr(s1, "Z", None), "n_s1": getattr(s1, "n_s", None),
                     "h2s_pct": 100 * x.get("H2S", 0.0) / (sum(x.values()) or 1), "co2_pct": 100 * x.get("CO2", 0.0) / (sum(x.values()) or 1)})
    return rows


def _supports_from_tables(tables: dict, rotor: dict, speeds_rad: np.ndarray, design=None) -> list[fe.Support]:
    """Bearing supports of the rotor model: film coefficients per speed, in series with the stated or estimated pedestal (0.7.10)."""
    from compsuite.rotordynamics.supports import series, support_params
    sp = support_params(design, rotor["journal_diameter_m"], rotor.get("journal_length_m") or 0.4 * rotor["journal_diameter_m"]) if design is not None else None
    out = []
    for (label, tab), z in zip(tables["bearings"].items(), rotor["bearing_z_m"]):
        table = series(tab["rows"], speeds_rad, sp)
        out.append(fe.Support(label, z, fe.tabulated_support(speeds_rad, table), "bearing"))
    return out


def bearing_oil(casings: list[dict]) -> list[dict]:
    """The bearings' oil interface for the lube system: one dict per journal and thrust bearing with the bearing name, kind,
    loss_kw (heat to the oil), oil_flow_lpm (supply flow: the larger of the flow the pads draw and the flow for the design oil
    temperature rise) and oil_out_c (drain temperature at that flow)."""
    out = []
    for ci, c in enumerate(casings):
        tag = c.get("label") or (f"Casing {ci + 1}" if len(casings) > 1 else "")
        for lb, r in (c.get("bearing_rated") or {}).items():
            if r.get("loss_kw") is not None:
                out.append({"bearing": f"{tag} {lb}".strip(), "casing": ci, "kind": "journal", "loss_kw": r["loss_kw"], "oil_flow_lpm": r["oil_flow_lpm"],
                            "oil_out_c": r["oil_out_c"]})
        t = c.get("thrust") or {}
        if t.get("loss_kw") is not None:
            out.append({"bearing": f"{tag} Thrust bearing".strip(), "casing": ci, "kind": "thrust", "loss_kw": t["loss_kw"], "oil_flow_lpm": t["oil_flow_lpm"],
                        "oil_out_c": t["oil_out_c"]})
    return out


def run_project(project, level: str = "full") -> dict:
    t0 = time.time()
    checkpoint("Gas properties")
    res: dict = {"project": project.name, "revision": project.revision, "software_version": __version__,
                 "input_hash": input_hash(project), "level": level}
    # Every case runs with its own gas (case.gas, else the project gas); the design case's gas sizes the machine and is the one
    # gas of the map, the piping and the material screening at the design point.
    gases = [case_gas(project, c) for c in project.cases]
    gas = case_gas(project, project.design_case())
    res["gas"] = _gas_summary(gas, project)

    checkpoint("Selection and stage design")
    # Step 4: selection and stage design on the design case. With a case book in bundle mode the machine is the whole bundle
    # (every section on one shaft); the operating points and the map are those of the selected section on that machine.
    book = project.case_book
    full = None
    if book.bundle_analysis and book.bundles:
        from compsuite.casebook.machine import build_machine, section_sizing
        full = build_machine(project, min(book.active_bundle, len(book.bundles) - 1))
        sizing = section_sizing(full, min(book.active_section, full["n_sections"] - 1))
    else:
        sizing = size_compressor(gas, project)
    res["sizing"] = full or sizing
    checkpoint("Operating cases")
    # Step 3: every operating case on the real-gas model; efficiency from the map when not given. Left of the anti-surge control
    # line a case runs on the line with the excess recycled (power includes the recycle).
    ctl = [(project.design_basis.surge_control_margin, None)] * len(project.cases)
    b_secs = b_sets = None
    if full is not None:
        # every case of the bundle in every section (each with its own gas, one speed per case, recycle per the bundle's loops):
        # the bundle table of the detailed analysis, and the stage-by-stage conditions of every case for seals and materials
        from compsuite.casebook.convert import find_case
        from compsuite.casebook.envelope import case_stage_sets
        from compsuite.casebook.machine import control_margin
        from compsuite.casebook.runall import run_bundle
        bi_, si_ = full["bundle"]["index"], min(book.active_section, full["n_sections"] - 1)
        b_ = book.bundles[bi_]
        b_secs, b_sum = run_bundle(project, bi_, with_maps=False, keep_stages=True, sizing=full)
        b_sets = case_stage_sets(full, b_secs)
        rows_si = {r["case"]: r for r in b_secs[si_]["cases"]} if si_ < len(b_secs) else {}
        ctl = []
        for c in project.cases:
            bc = find_case(b_, c.name)
            r = rows_si.get(c.name)
            shared = (r.get("mass_flow_kg_h") or 0) / 3600 if r and r.get("recycle_arrangement") == "overall" and r.get("recycle_kg_h") else None
            ctl.append((control_margin(project.design_basis, b_, bc, si_)[0] if bc else project.design_basis.surge_control_margin, shared))
    subs = [sizing] * len(project.cases)
    if full is not None:
        # each case on its own surge line (vendor-anchored bundle: machine.scale_for); one record of the operating points
        from compsuite.casebook.machine import case_section_sizing
        from compsuite.core.trace import record as _record
        sizing.setdefault("_op_rec", _record("aero.performance", "Operating points"))
        subs = []
        for g, c in zip(gases, project.cases):
            sc, _ = case_section_sizing(full, si_, c.name, g.mw(), c.suction_temperature_c)
            sc["_op_rec"] = sizing["_op_rec"]
            subs.append(sc)
    ops = [operating_point(g, sz, project, c, control=k, m_min=mm) for g, sz, c, (k, mm) in zip(gases, subs, project.cases, ctl)]
    if full is not None:
        _bundle_speed(project, full, b_secs, si_, gases, subs, ops, ctl)
    for c, op in zip(project.cases, ops):
        if c.gas_note:
            op.setdefault("notes", []).insert(0, c.gas_note[0].upper() + c.gas_note[1:])
    res["operating_points"] = ops
    cases = []
    for i, (c, op, g) in enumerate(zip(project.cases, ops, gases)):
        eta = c.polytropic_efficiency or op.get("eta_p") or sizing["polytropic_efficiency_overall"]
        out = evaluate_case(g, c, float(eta), project.design_basis.mechanical_loss_fraction, row=i)
        out["trace"].assumptions.append(
            (f"Gas of this case: its own composition, MW {g.mw():.2f} kg/kmol" + (f" ({c.gas_note})" if c.gas_note else ""))
            if c.gas is not None else f"Gas of this case: the project gas, MW {g.mw():.2f} kg/kmol")
        if sizing["n_sections"] > 1:
            out["trace"].warn("Intercooled design: single-section case evaluation shown for reference; "
                              "see sizing sections and the operating point for the intercooled result")
        cases.append(out)
    res["cases"] = cases
    res["case_gas"] = _case_gas_rows(project, cases)
    res["performance_map"] = performance_map(gas, sizing, project, n_points=16 if level == "full" else 8) \
        if level == "full" else {"lines": [], "surge_line": [], "stonewall_line": []}
    if len({id(g) for g in gases}) > 1:
        res["performance_map"]["gas_note"] = (f"Map drawn for the design case's gas (MW {gas.mw():.2f}); each operating point is solved with its own gas, "
                                              "so a point of another gas sits where that gas meets its discharge pressure")

    if full is not None:
        full["_op_rec"] = sizing.get("_op_rec")
        sizing = full
        res["bundle"] = dict(full["bundle"])
        res["bundle"]["operating"] = {"cases": b_sum.get("cases", []), "recycle": b_sum.get("recycle"),
                                      "sections": [{"section": x["section"], "rows": [{k: v for k, v in r.items() if not k.startswith("_") and k != "map"}
                                                                                       for r in x["cases"]]} for x in b_secs]}

    # Materials (screening) at the hottest condition. A bundle: every case of every section (the envelope of the bundle run).
    env = None
    if full is not None:
        from compsuite.casebook.envelope import envelope
        env = envelope(full, b_sets)
    t_max = max(s["T_out_c"] for s in (env or sizing)["stages"])
    t_min = min(min(c.suction_temperature_c for c in project.cases), -10.0)
    # Highest H2S partial pressure of any case (its own H2S fraction at its own discharge pressure); wet if any case has water.
    ph2s = max(g.composition.get("H2S", 0.0) * c.discharge_pressure_bara for g, c in zip(gases, project.cases))
    wet = any("H2O" in g.composition for g in gases)
    if b_secs:
        rows_all = [r for x in b_secs for r in x["cases"] if r.get("_gas") is not None]
        t_min = min([t_min] + [r["suction_c"] for r in rows_all])
        ph2s = max([ph2s] + [r["_gas"].composition.get("H2S", 0.0) * (r.get("discharge_bara") or 0) for r in rows_all])
        wet = wet or any("H2O" in r["_gas"].composition for r in rows_all)
    shaft_mat = at_temperature(project.shaft.material, t_max)
    imp_mat = at_temperature(project.shaft.impeller_material, t_max)
    mats = {}
    for use, key, req in (("shaft", project.shaft.material, None), ("impeller", project.shaft.impeller_material, None),
                          ("casing", project.casing_material, None)):
        scr = screen_materials(use, t_max, t_min, ph2s, wet, req)
        sel = next((c for c in scr["candidates"] if c["key"] == key), None)
        if sel is None:
            m = at_temperature(key, t_max)
            sel = {"key": key, "checks": {"listed_for_use": False}, "suitable": False, "usable_yield_mpa": m["yield_mpa"]}
        scr["selected"] = sel
        mats[use] = scr
    res["materials"] = mats

    # Steps 5-11 per casing.
    casings = []
    speed = sizing["speed_rpm"]
    omega = speed * math.pi / 30
    db = project.design_basis
    simple = project.geometry.machine_type == "between_bearing"
    for ci, idxs in enumerate(sizing["casings"]):
        checkpoint(f"Rotor, bearings and rotordynamics - casing {ci + 1}")
        stages = [sizing["stages"][i] for i in idxs]
        power_w = sum(s["power_kw"] for s in stages) * 1e3 * (1 + db.mechanical_loss_fraction)
        sub = dict(sizing, stages=stages)
        torque = power_w / omega
        d0 = (16 * torque * project.shaft.torque_transient_factor / (math.pi * 0.15 * shaft_mat["yield_mpa"] * 1e6)) ** (1 / 3)
        imps = impeller_set(sub, gas, max(d0, 0.06), imp_mat, project.criteria,
                             [v.model_dump() for v in getattr(project, "impeller_vendor", [])])
        rotor = build_rotor(project, sizing, stages, imps["impellers"], power_w, shaft_mat, imp_mat)
        imps = impeller_set(sub, gas, rotor.get("shaft_diameters_impellers_m") or rotor["shaft_diameter_impellers_m"], imp_mat, project.criteria,
                             [v.model_dump() for v in getattr(project, "impeller_vendor", [])])
        rotor = build_rotor(project, sizing, stages, imps["impellers"], power_w, shaft_mat, imp_mat)
        if not simple:      # overhung / integrally geared: only the layout here; their own rotors are analysed after the geometry
            casings.append({"stages": idxs, "impellers": imps, "rotor": rotor})
            continue
        casings.append(analyse_rotor(project, gas, sub, stages, imps, rotor, shaft_mat, imp_mat, speed, level,
                                     case_sets=b_sets if (b_sets and len(sizing["casings"]) == 1) else None))
    res["casings"] = casings
    if simple:
        _bundle_checks(res, project, full, casings)
    con = book.bundles[full["bundle"]["index"]].construction if full is not None else None
    proj_ma, stated = _stated_materials(project, con)
    res["material_assessment"] = material_assessment(gas, env or sizing, proj_ma,
                                                     [i for c in casings for i in c["impellers"]["impellers"]], stated=stated)
    if env is not None:
        res["material_assessment"]["trace"].assumptions.append(
            f"Bundle: at every stage the highest pressure and temperature of any of the {env['_envelope']['cases']} cases (hottest "
            f"{env['_envelope']['hottest_case']}), with the gas of the case with the most H2S (then CO2, water) in each section")
    if b_sets and simple and len(casings) == 1:
        from compsuite.casebook.envelope import worst_seals
        cas = casings[0]
        sub0 = dict(sizing, stages=[sizing["stages"][i] for i in sizing["casings"][0]])
        w = worst_seals(seal_analysis, gas, sub0, cas["impellers"]["impellers"], project, cas["rotor"], b_sets)
        if w:
            cas["seals"]["worst_case"] = w
    res["_gas"] = gas
    design_idx = next((i for i, c in enumerate(project.cases) if c.is_design), 0)
    res["piping"] = piping_analysis(gas, cases[design_idx], res["performance_map"], project)

    checkpoint("Machine geometry")
    # Step 13: machine geometry (stator, casing, nozzles) for the drawings and the 3D model.
    from compsuite.geometry import machine_geometry
    res["geometry"] = machine_geometry(project, res)
    extra_loss = 0.0
    if not simple:
        # Overhung / integrally geared: rotor, bearings, rotordynamics, seals, stress and thrust of each rotor (one per pinion),
        # then the gear and the branched torsional train.
        from compsuite.mechanical.machines import analyse_machine
        extra_loss = analyse_machine(project, res, gas, sizing, shaft_mat, imp_mat, level, analyse_rotor)
        from compsuite.geometry.parts import refit
        refit(project, res)            # parts again, with the analysed seal and bearing clearances of each rotor
        casings = res["casings"]
        _bundle_checks(res, project, full, casings)
    else:
        checkpoint("Torsional analysis")
        # Step 10: torsional train (driver + first casing).
        train = build_train(project, casings[0]["rotor"], sizing, shaft_mat)
        res["torsional"] = torsional_analysis(project, train, sizing, shaft_mat)
        if len(casings) > 1:
            res["torsional"]["trace"].warn("Multi-casing train: torsional model includes the driver and casing 1 only")

    checkpoint("Lube oil and auxiliaries")
    # Step 12: auxiliaries.
    cas0 = casings[0]
    # Per-bearing oil interface for the lube system (0.7.10): every journal and thrust bearing with loss_kw, oil_flow_lpm, oil_out_c.
    res["bearing_oil"] = bearing_oil(casings)
    res["lube"] = lube_system(project, casings, sizing=sizing, torsional=res.get("torsional"), gear_loss_kw=extra_loss,
                              machine_type=res["geometry"].get("machine_type", "between_bearing"), omega=omega)
    if full is not None:
        from compsuite.casebook.machine import construction_checks
        res["bundle"]["checks"] = construction_checks(book.bundles[full["bundle"]["index"]], res.pop("_crit"), None,
                                                      res["geometry"]["casing"]["design_pressure_bara"],
                                                      cas0["rotor"].get("mass_without_coupling_kg"), _piston_kg_h(cas0))

    # Step 13b: CFD-lite of every impeller (full level only) for the checklist and the dashboard.
    if level == "full":
        checkpoint("CFD-lite of every impeller")
        from compsuite.aero.cfdlite import project_screen
        t_cfd = time.time()
        res["cfdlite"] = project_screen(res, gas, project.geometry.diffuser_wall_roughness_um * 1e-6)
        res["cfdlite_elapsed_s"] = time.time() - t_cfd

    checkpoint("Pressure design and sour service")
    # Step 13c: casing pressure / temperature / MDMT and sour-service checks over every case and section (0.7.5).
    from compsuite.materials.service import sour_service
    from compsuite.mechanical.pressure import pressure_design
    p_rows = _pressure_rows(project, gases, cases, sizing, env, b_secs, gas)
    sop_row = next((r for r in res["material_assessment"]["conditions"] if r["location"] == "SOP design"), None)
    sop = {"P_bara": con.settle_out_pressure_bara if con is not None and con.settle_out_pressure_bara else
           (sop_row["P_bara"] if sop_row else project.design_case().suction_pressure_bara),
           "T_c": sop_row["T_c"] if sop_row else project.material_assessment.sop_temperature_c,
           "gas": ((env or {}).get("_section_gas") or [gas])[0],
           "source": "datasheet" if con is not None and con.settle_out_pressure_bara else
           ("material assessment input" if project.material_assessment.sop_pressure_bara else "estimate: Ps + 0.45 (Pd - Ps) of the design case")}
    res["pressure_design"] = pressure_design(project, res, p_rows, sop, con)
    res["sour_service"] = sour_service(project, p_rows, sop, con, res["material_assessment"])

    checkpoint("Verification")
    # Step 14: verification.
    res["checklist"] = build_checklist(project, res)
    res["summary"] = summary(res)
    res["elapsed_s"] = time.time() - t0
    return res


def _bundle_speed(project, full, b_secs, si, gases, subs, ops, ctl) -> None:
    """Open item (a) of 0.7.4: on one shaft every section of the bundle runs at the bundle's speed for the case (set by the section
    that needs the most, runall._couple). The operating points of the section analysed here are solved alone first; a case whose
    bundle speed differs (another section sets it, or this one needs more on its control line) is run again at the bundle speed:
    the excess pressure is throttled at the discharge and the recycle follows the control line at that speed (runall._at_speed)."""
    from compsuite.aero.performance import _op_steps
    from compsuite.casebook.runall import _at_speed
    rows = {r["case"]: r for r in b_secs[si]["cases"]} if b_secs and si < len(b_secs) else {}
    for i, (g, sz, c, (k, mm)) in enumerate(zip(gases, subs, project.cases, ctl)):
        r = rows.get(c.name)
        if not r or not r.get("speed_pct") or not ops[i].get("speed_frac"):
            continue
        s_b = r["speed_pct"] / 100
        if abs(s_b - ops[i]["speed_frac"]) < 1e-3:
            continue
        o = _at_speed(g, sz, project.design_basis, c, s_b, k, mm)
        if not o.get("speed_frac"):
            continue
        gov = next((x for x in b_secs if any(y["case"] == c.name and y.get("governs") for y in x["cases"])), None)
        who = gov["section"] if gov else "the bundle"
        o["case"] = c.name
        o["notes"] = [f"Bundle speed {s_b * 100:.1f} % set by {who} (one shaft); alone this section would run at {ops[i]['speed_frac'] * 100:.1f} %"] + o["notes"]
        rho = g.density(c.suction_temperature_c + 273.15, c.suction_pressure_bara * 1e5)
        _op_steps(sz, i, o, {"head": o["head_kj_kg"] * 1e3, "eta": o["eta_p"]}, o["mass_flow_kg_s"], o["surge_flow_am3_h"] * rho / 3600,
                  c.discharge_pressure_bara * 1e5, f"Fixed by the bundle: {who} sets {s_b * 100:.1f} %")
        st = next((x for x in sz["_op_rec"].steps if x["row"] == i and x["name"] == "Operating speed"), None)
        if st:
            st.update(formula=r"s = s_{bundle} = \max_j s_j", note=f"One shaft: the section needing the highest speed ({who}) sets it; "
                      f"this section throttles {o.get('excess_bar', 0):.2f} bar at the discharge")
        ops[i] = o


def _stated_materials(project, con):
    """The project as the material assessment sees it with the bundle's stated construction data (MDMT, settle-out pressure),
    and the component -> database key of the materials the datasheet states (records start from them, not the proposal)."""
    if con is None:
        return project, {}
    from compsuite.materials.database import find_material
    upd = {}
    if con.mdmt_c is not None:
        upd["mdmt_c"] = con.mdmt_c
    if con.settle_out_pressure_bara and project.material_assessment.sop_pressure_bara is None:
        upd["sop_pressure_bara"] = con.settle_out_pressure_bara
    proj = project.model_copy(update={"material_assessment": project.material_assessment.model_copy(update=upd)}) if upd else project
    stated = {}
    for comps, txt in ((("Casing", "Inlet cover", "Discharge cover"), con.casing_material), (("First impeller", "Other impellers"), con.impeller_material),
                       (("Shaft",), con.shaft_material), (("Diaphragms",), con.diaphragm_material), (("Balance drum",), con.balance_piston_material)):
        k = find_material(txt) if txt else None
        if k:
            stated.update({c: k for c in comps})
    return proj, stated


def _pressure_rows(project, gases, cases, sizing, env, b_secs, gas) -> list[dict]:
    """Suction / discharge pressure and temperature with the gas of every case and section, plus the stages of the design case
    (or of the all-case envelope of a bundle): the basis of the pressure, temperature and sour checks."""
    rows = []
    if b_secs:
        for x in b_secs:
            for r in x["cases"]:
                P = max(r.get("discharge_bara") or 0.0, r.get("discharge_req_bara") or 0.0)
                if P:
                    rows.append({"case": r["case"], "section": x["section"], "P_in_bara": r.get("suction_bara"), "T_in_c": r.get("suction_c"),
                                 "P_out_bara": P, "T_out_c": r.get("discharge_c"), "gas": r.get("_gas")})
    else:
        single = sizing["n_sections"] == 1
        for c, g, out in zip(project.cases, gases, cases):
            d = out["discharge"]
            T2 = ((d["T"] if isinstance(d, dict) else d.T) - 273.15) if single else None
            rows.append({"case": c.name, "section": "", "casing": len(sizing.get("casings") or [0]) - 1,
                         "P_in_bara": c.suction_pressure_bara, "T_in_c": c.suction_temperature_c,
                         "P_out_bara": c.discharge_pressure_bara, "T_out_c": T2, "gas": g})
    src = env or sizing
    sec_gas = src.get("_section_gas")
    cas_of = {i: ci for ci, idxs in enumerate(sizing.get("casings") or []) for i in idxs}
    for st in src["stages"]:
        rows.append({"case": f"Stage {st['index'] + 1} ({'all-case envelope' if env else 'design case'})", "section": "",
                     "casing": cas_of.get(st["index"], 0),
                     "P_in_bara": st["P_in_bara"], "T_in_c": st["T_in_c"], "P_out_bara": st["P_out_bara"], "T_out_c": st["T_out_c"],
                     "gas": sec_gas[min(st.get("section", 0), len(sec_gas) - 1)] if sec_gas else gas})
    return rows


def _piston_kg_h(cas: dict) -> tuple[float, float, str] | None:
    """Leakage of the seal the vendor's balance piston is (0.7.10: the separate piston, or the centre drum / division wall of
    a back-to-back rotor - seals.balance_piston_role) at normal and at twice the clearance (kg/h) and its name; None without one."""
    se = cas.get("seals") or {}
    v = se.get("vendor_piston")
    if v:
        return v["kg_s"] * 3600, (v.get("kg_s_2x") if v.get("kg_s_2x") is not None else math.nan) * 3600, v["seal"]
    bp = se.get("balance_piston") or {}
    if not bp.get("present"):
        return None
    return bp["mass_flow_kg_s"] * 3600, bp.get("mass_flow_2x_clearance_kg_s", math.nan) * 3600, "Balance piston"


def _bundle_checks(res, project, full, casings) -> None:
    if full is None:
        return
    from compsuite.casebook.machine import construction_checks
    lat = casings[0]["lateral"]
    crit = [c["speed_rpm"] for bc in (lat.get("bearing_cases") or [])[:1] for u in bc.get("unbalance") or [] for c in u.get("criticals", []) if c.get("speed_rpm")]
    if not crit:      # fast level: the damped criticals from the synchronous crossings (no unbalance sweep)
        crit = [c["speed_rpm"] for c in lat.get("damped_criticals") or [] if c.get("speed_rpm")]
    res["_crit"] = crit
    res["bundle"]["checks"] = construction_checks(project.case_book.bundles[full["bundle"]["index"]], crit, None,
                                                  rotor_mass_kg=casings[0]["rotor"].get("mass_without_coupling_kg"), piston_leakage_kg_h=_piston_kg_h(casings[0]))
    from compsuite.casebook.vendorcmp import rotor_items, summarise, tolerances
    b = project.case_book.bundles[full["bundle"]["index"]]
    rows = rotor_items(b.construction, full["speed_rpm"], project.design_basis, tolerances(project), crit)
    res["bundle"]["vendor_rotor"] = {"bundle_index": full["bundle"]["index"], "criticals_rpm": sorted({round(c) for c in crit}), "rows": rows,
                                     "summary": summarise(rows) if rows else None,
                                     "seal_case": casings[0]["lateral"].get("seal_case")}


def analyse_rotor(project, gas, sub, stages, imps, rotor, shaft_mat, imp_mat, speed, level, extra_loads=None, label=None,
                  case_sets=None) -> dict:
    """Bearings, shaft integrity, seals, lateral rotordynamics, impeller stress and thrust of one rotor running at `speed`.
    `extra_loads` {bearing: (Fx, Fy) N} adds static loads to the rotor weight (gear mesh forces of a pinion, y up).
    `case_sets` (casebook.envelope.case_stage_sets, a bundle): the lateral analysis uses the worst destabilising case."""
    db = project.design_basis
    omega = speed * math.pi / 30
    sub = dict(sub, speed_rpm=speed)
    n_mcs = speed * db.max_continuous_speed_pct / 100
    speeds_rad = np.linspace(0.3, 1.35, 8 if level == "full" else 4) * n_mcs * math.pi / 30
    stiff = [fe.Support(f"Bearing {i + 1}", z, fe.constant_support(kxx=1e9, kyy=1e9)) for i, z in enumerate(rotor["bearing_z_m"])]
    loads = {k: abs(v) for k, v in fe_model(rotor, shaft_mat, stiff).static_bearing_loads().items()}
    if extra_loads:
        loads = {k: math.hypot(extra_loads.get(k, (0, 0))[0], extra_loads.get(k, (0, 0))[1] - v) for k, v in loads.items()}
    bdes = project.bearings.model_copy(update={"length_to_diameter": rotor["journal_ld"]}) if rotor.get("journal_ld") else project.bearings
    bcases = None
    if project.bearings.journal_type == "user" and project.bearings.user_coefficients:
        uc = project.bearings.user_coefficients.model_dump()
        utab = {"bearings": {f"Bearing {i + 1}": {"rows": [uc] * len(speeds_rad)} for i in range(len(rotor["bearing_z_m"]))}}
        supports = _supports_from_tables(utab, rotor, speeds_rad, project.bearings)     # user film coefficients in series with the supports
        tables = {"bearings": {s.label: {"geometry": {"type": "user"}, "speeds_rpm": [], "rows": []} for s in supports},
                  "trace": record("bearings", "User-supplied coefficients", uc)}
        rated = {s.label: {"h_min_m": float("nan"), "babbitt_temperature_est_c": float("nan"), "unit_load_mpa": float("nan"),
                           "power_loss_kw": 0.0} for s in supports}
    else:
        jb = {lb: (size_journal(W, rotor["journal_diameter_m"], bdes), max(W, 100.0)) for lb, W in loads.items()}
        tables = bearing_tables(jb, speeds_rad, bdes)
        supports = _supports_from_tables(tables, rotor, speeds_rad, bdes)
        bcases = bearing_cases(jb, speeds_rad, bdes) if level == "full" else None
        bd = bdes
        rated = {lb: bearing_performance(b, W, omega * db.max_continuous_speed_pct / 100, bd.oil_grade,
                                         bd.oil_supply_temperature_c, bd.oil_temperature_rise_c, profiles=True)
                 for lb, (b, W) in jb.items()}
    model = fe_model(rotor, shaft_mat, supports)
    static = fe.static_deflection(model, omega)
    shaft = shaft_integrity(model, rotor, shaft_mat, project, [s["power_kw"] * 1e3 for s in stages], omega, static)
    seals = seal_analysis(gas, sub, imps["impellers"], project, rotor)
    # Open item (b) of 0.7.4: a bundle analysed over all its cases feeds the lateral model (Level I cross-coupling, Level II seal
    # coefficients) with the stage conditions and seals of the case with the highest destabilising cross-coupling, when that case
    # is worse than the design case; the case used is stated.
    lat_stages, lat_seals, lat_case = stages, seals, None
    if case_sets:
        from compsuite.casebook.envelope import worst_lateral
        wl = worst_lateral(seal_analysis, gas, sub, imps["impellers"], project, rotor, case_sets, seals)
        if wl and wl.get("case"):
            lat_stages, lat_seals = wl["stages"], wl["seals"]
        lat_case = None if wl is None else {"case": wl.get("case"), "design": wl["design"],
                                            "worst": wl["measure"] if wl.get("case") else wl.get("worst")}
    lateral = lateral_analysis(model, rotor, sub, project, lat_seals["total_wachel_q_n_m"], bcases, lat_stages, imps["impellers"], lat_seals) \
        if level == "full" else _lateral_fast(model, rotor, sub, project, lat_seals["total_wachel_q_n_m"])
    if lat_case is not None:
        lateral["seal_case"] = lat_case
        tr = lateral.get("trace") or getattr(lateral.get("stability"), "get", lambda *_: None)("trace")
        txt = (f"Stability and seal coefficients from the case {lat_case['case']} of the bundle: its destabilising cross-coupling "
               f"(anticipated Q_A + labyrinth k) {lat_case['worst']['total_n_m'] / 1e6:.2f} MN/m exceeds the design case's "
               f"{lat_case['design']['total_n_m'] / 1e6:.2f} MN/m") if lat_case["case"] else \
              (f"Stability and seal coefficients from the design case: no case of the bundle has a higher destabilising cross-coupling "
               f"(design {lat_case['design']['total_n_m'] / 1e6:.2f} MN/m)")
        lat_case["text"] = txt
        if tr is not None and hasattr(tr, "assumptions"):
            tr.assumptions.append(txt)
    stress = impeller_stress(imps["impellers"], stages, imp_mat, lateral["speeds"], project.criteria)
    fea = impeller_fea(imps["impellers"], stages, imp_mat, lateral["speeds"], project.criteria) if level == "full" else None
    out = {"stages": [s["index"] for s in stages], "impellers": imps, "rotor": rotor, "bearings": tables, "bearing_rated": rated,
           "static": static, "shaft": shaft, "seals": seals, "lateral": lateral, "impeller_stress": stress, "impeller_fea": fea, "_imp_mat": imp_mat,
           "thrust": thrust_analysis(rotor, imps["impellers"], stages, lateral["speeds"], sub.get("mass_flow_kg_s", 0.0),
                                     project.train.coupling_type, design=bdes, criteria=project.criteria),
           "mass_properties": model.mass_properties(), "_model": model, "_shaft_material": shaft_mat, "speed_rpm": speed}
    if label:
        out["label"] = label
    return out


def _lateral_fast(model, rotor, sizing, project, q):
    """Reduced lateral analysis for optimisation loops: damped modes and
    Level I stability at MCS, no unbalance sweeps."""
    from compsuite.rotordynamics.lateral import level1_stability
    db = project.design_basis
    N = sizing["speed_rpm"]
    sp = {"min_rpm": N * db.min_operating_speed_pct / 100, "rated_rpm": N, "mcs_rpm": N * db.max_continuous_speed_pct / 100,
          "trip_rpm": N * db.trip_speed_pct / 100}
    w = sp["mcs_rpm"] * math.pi / 30
    structural = model.assemble_structural()
    basis = model.reduction_basis(w, 40, structural)
    md = fe.modal(model, w, 6, structural=structural, basis=basis)
    stab = level1_stability(model, rotor, w, q, structural, project.criteria, basis)
    fwd = [m for m in md["modes"] if m["whirl"] != "backward"]
    margins = [abs(m["freq_cpm"] - sp["mcs_rpm"]) / sp["mcs_rpm"] for m in fwd]
    # Damped criticals without an unbalance sweep (0.7.6): synchronous crossings of the forward modes, so that the fast level
    # still compares the critical speeds with a vendor's (construction check) and reports them.
    from compsuite.rotordynamics.lateral import fast_criticals, required_separation
    fc = fast_criticals(model, sp["mcs_rpm"], max(1.25 * sp["trip_rpm"], 1.8 * sp["mcs_rpm"]), 3, structural, basis)
    crit = fc["damped"]
    for c in crit:
        nc = c["speed_rpm"]
        below = nc < sp["min_rpm"] or (nc <= sp["mcs_rpm"] and nc < N)
        c["separation_pct"] = 100 * (sp["min_rpm"] - nc) / sp["min_rpm"] if nc < sp["min_rpm"] else \
            100 * (nc - sp["mcs_rpm"]) / sp["mcs_rpm"] if nc > sp["mcs_rpm"] else 0.0
        c["required_separation_pct"] = required_separation(c["af"], below)
    return {"speeds": sp, "modes_at_mcs": [{k: m[k] for k in ("freq_cpm", "logdec", "whirl")} for m in md["modes"]],
            "stability": stab, "unbalance_cases": [], "min_mode_separation": min(margins) if margins else None,
            "damped_criticals": crit, "undamped_criticals": fc["undamped"], "mass_properties": model.mass_properties()}


def summary(res: dict) -> dict:
    sz = res["sizing"]
    cas = res["casings"][0]
    lat = cas["lateral"]
    tor = res.get("torsional", {})
    crit = sorted({round(p["speed_rpm"]) for c in lat.get("unbalance_cases", []) for p in c["peaks"] if p["af"] >= 2.5}
                  or {round(p["speed_rpm"]) for p in lat.get("damped_criticals") or [] if p["af"] >= 2.5})
    return {
        "configuration": sz["configuration"], "type": sz["type_selection"]["recommended"],
        "speed_rpm": sz["speed_rpm"], "impeller_diameter_mm": sz["impeller_diameter_m"] * 1e3,
        "tip_speed_m_s": sz["tip_speed_m_s"], "stages": sz["n_stages"], "casings": sz["n_casings"],
        "polytropic_efficiency": sz["polytropic_efficiency_overall"], "shaft_power_kw": sz["shaft_power_kw"],
        "driver_rating_kw": sz["driver_rating_kw"], "discharge_temperature_c": sz["stages"][-1]["T_out_c"],
        "rotor_mass_kg": cas["mass_properties"]["mass_kg"], "bearing_span_mm": cas["rotor"]["bearing_span_m"] * 1e3,
        "shaft_diameter_mm": cas["rotor"]["shaft_diameter_impellers_m"] * 1e3,
        "journal_diameter_mm": cas["rotor"]["journal_diameter_m"] * 1e3,
        "critical_speeds_rpm": crit,
        "logdec_with_qa": lat["stability"]["logdec_with_qa"], "qa_n_m": lat["stability"]["qa_n_m"],
        "torsional_modes_hz": [m["freq_hz"] for m in tor.get("natural", {}).get("modes", [])][:4],
        "min_shaft_fatigue_safety": cas["shaft"]["min_fatigue_safety"],
        "checklist": res["checklist"]["counts"],
        "warnings": sorted({w for w in _all_warnings(res)}),
    }


def _all_warnings(obj):
    if isinstance(obj, dict):
        tr = obj.get("trace")
        if tr is not None and hasattr(tr, "warnings"):
            for w in tr.warnings:
                yield f"[{tr.module}] {w}"
        for k, v in obj.items():
            if k != "trace":
                yield from _all_warnings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _all_warnings(v)


def collect_traces(obj, out=None) -> list:
    out = [] if out is None else out
    if isinstance(obj, dict):
        tr = obj.get("trace")
        if tr is not None and hasattr(tr, "module") and all(t is not tr for t in out):
            out.append(tr)
        for k, v in obj.items():
            if k != "trace":
                collect_traces(v, out)
    elif isinstance(obj, list):
        for v in obj:
            collect_traces(v, out)
    return out
