"""Run every case of the case book: each bundle and section is sized once on its design case, then every case of that
section is run on the fixed machine with its own gas, suction conditions and flow, and compared with the vendor values.

The geometry (stages, impeller diameter, design speed) comes from the design case of the section; off-design cases
find the speed that meets their discharge pressure on the stage-stacking model (aero.performance).
"""

from __future__ import annotations

import math

from compsuite.aero.performance import _limit_flow, operating_point, performance_map, stack
from compsuite.casebook.convert import missing, mw_of
from compsuite.casebook.machine import build_machine, complete_cases, construction_checks, gas_of, section_sizing
from compsuite.compression.process import mass_flow
from compsuite.core.model import Project
from compsuite.core.units import bar_to_pa, c_to_k, k_to_c
from compsuite.thermo.pseudo import register

# vendor key, our key, label, unit, kind ("pct" = relative difference, "pts" = difference in points), attention limit
COMPARE = [("power_kw", "power_kw", "Shaft power", "kW", "pct", 4.0),
           ("head_kj_kg", "head_kj_kg", "Polytropic head", "kJ/kg", "pct", 5.0),
           ("eta_p_pct", "eta_p_pct", "Polytropic efficiency", "%", "pts", 3.0),
           ("speed_rpm", "speed_rpm", "Speed", "rpm", "pct", 5.0),
           ("surge_flow_m3_h", "surge_flow_am3_h", "Surge flow", "Am³/h", "pct", 10.0),
           ("turndown_pct", "turndown_pct", "Turndown", "%", "pts", 5.0),
           ("recycle_flow_kg_h", "recycle_kg_h", "Recycle flow", "kg/h", "pct", 15.0)]
SURGE_CONTROL = 0.10      # anti-surge control line 10 % in flow from surge


def _f(v):
    return v if v is not None and isinstance(v, (int, float)) and math.isfinite(v) else None


def compare(ours: dict, vendor: dict) -> list[dict]:
    """Our result against each vendor value given: difference and a status word (pass within the limit, else attention)."""
    out = []
    for vk, ok, label, unit, kind, lim in COMPARE:
        v, o = _f(vendor.get(vk)), _f(ours.get(ok))
        if v is None:
            continue
        d = None if o is None else ((o - v) / v * 100 if kind == "pct" and v else o - v)
        out.append({"item": label, "unit": unit, "ours": o, "vendor": v, "diff": d, "diff_unit": "%" if kind == "pct" else "points",
                    "limit": lim, "status": "review" if d is None else ("pass" if abs(d) <= lim else "attention")})
    return out


def _solve(gas, sizing, pc, oc, db) -> tuple[dict, float | None]:
    """Operating point; below the surge control line (variable speed) the flow is raised by recycle until the point sits
    SURGE_CONTROL in flow from surge. Returns the point (at the compressor flow) and the recycle flow kg/h (None if none)."""
    try:
        op = operating_point(gas, sizing, pc, oc)
    except Exception as e:  # noqa: BLE001 - a case the model cannot solve is reported, not fatal
        return {"feasible": False, "notes": [f"Not solved: {e}"]}, None
    if db.driver_type == "fixed_speed_motor_gearbox" or op.get("surge_margin") is None or op["surge_margin"] >= SURGE_CONTROL - 1e-3:
        return op, 0.0
    m0 = op["mass_flow_kg_s"]
    m = m0
    for _ in range(8):
        m = max(m0, op["mass_flow_kg_s"] * (1 - op["surge_margin"]) / (1 - SURGE_CONTROL))
        c2 = oc.model_copy(update={"flow_value": m * 3600, "flow_unit": "kg/h"})
        try:
            op2 = operating_point(gas, sizing, pc, c2)
        except Exception:  # noqa: BLE001
            break
        if op2.get("surge_margin") is None:
            break
        op = op2
        if abs(op["surge_margin"] - SURGE_CONTROL) < 2e-3:
            break
    rc = (op.get("mass_flow_kg_s", m0) - m0) * 3600
    op["notes"] = [n for n in op.get("notes", []) if "surge region" not in n] + [f"Recycle {rc:,.0f} kg/h to stay {SURGE_CONTROL * 100:.0f} % in flow from surge"]
    sp_ok = db.min_operating_speed_pct / 100 - 1e-6 <= (op.get("speed_frac") or 0) <= db.max_continuous_speed_pct / 100 + 1e-6
    op["feasible"] = bool(op.get("discharge_bara")) and sp_ok and op["surge_margin"] >= 0
    return op, rc


def _at_speed(gas, sub, db, oc, s: float) -> dict:
    """A section run at a speed set by another section of the bundle: the excess head is throttled at the discharge; below the
    surge control line the flow is raised by recycle."""
    T1, P1 = c_to_k(oc.suction_temperature_c), bar_to_pa(oc.suction_pressure_bara)
    m = mass_flow(gas, oc)
    m_s = _limit_flow(gas, sub, db, T1, P1, s, sub["mass_flow_kg_s"], "surge")
    m_c = max(m, m_s / (1 - SURGE_CONTROL))
    res = stack(gas, sub, db, m_c, T1, P1, s)
    notes = []
    if not res.get("valid") or res.get("stonewall"):
        return {"feasible": False, "notes": ["At the bundle speed this section is beyond stonewall"]}
    p2_req = oc.discharge_pressure_bara
    excess = res["P2"] / 1e5 - p2_req
    in_range = db.min_operating_speed_pct / 100 - 1e-6 <= s <= db.max_continuous_speed_pct / 100 + 1e-6
    if excess > 0.005 * p2_req:
        notes.append(f"Excess pressure {excess:.2f} bar at the bundle speed, throttled at the discharge")
    if m_c > m * 1.0005:
        notes.append(f"Recycle {(m_c - m) * 3600:,.0f} kg/h to stay {SURGE_CONTROL * 100:.0f} % in flow from surge")
    if not in_range:
        notes.append(f"Bundle speed {s * 100:.1f} % outside the operating range {db.min_operating_speed_pct:.0f}-{db.max_continuous_speed_pct:.0f} %")
    return {"feasible": in_range and excess >= -0.005 * p2_req, "speed_frac": s, "speed_rpm": s * sub["speed_rpm"], "eta_p": res["eta"],
            "discharge_bara": res["P2"] / 1e5, "discharge_c": k_to_c(res["T2"]), "power_kw": res["power_kw"], "q_am3_h": m_c / gas.density(T1, P1) * 3600,
            "mass_flow_kg_s": m_c, "head_kj_kg": res["head"] / 1e3, "surge_margin": (m_c - m_s) / m_c, "notes": notes,
            "recycle_kg_h": (m_c - m) * 3600, "excess_bar": max(excess, 0.0)}


def _row(c, s, oc, gas, op, rc, db) -> dict:
    sp, m, sm, gp, q = (_f(op.get(k)) for k in ("speed_frac", "mass_flow_kg_s", "surge_margin", "power_kw", "q_am3_h"))
    r = {"case": oc.name, "name": c.name, "group": c.group, "mw": gas.mw(), "mw_datasheet": s.mw, "suction_bara": oc.suction_pressure_bara,
         "suction_c": oc.suction_temperature_c, "discharge_req_bara": oc.discharge_pressure_bara, "discharge_c_datasheet": s.discharge_temperature,
         "vendor": dict(s.vendor), "feasible": bool(op.get("feasible")), "notes": list(op.get("notes", [])), "speed_rpm": _f(op.get("speed_rpm")),
         "speed_pct": sp * 100 if sp else None, "eta_p_pct": (_f(op.get("eta_p")) or 0) * 100 or None, "head_kj_kg": _f(op.get("head_kj_kg")),
         "gas_power_kw": gp, "power_kw": gp * (1 + db.mechanical_loss_fraction) if gp else None, "discharge_bara": _f(op.get("discharge_bara")),
         "discharge_c": _f(op.get("discharge_c")), "q_am3_h": q, "mass_flow_kg_h": m * 3600 if m else None,
         "turndown_pct": sm * 100 if sm is not None else None, "surge_flow_am3_h": q * (1 - sm) if q and sm is not None else None,
         "recycle_kg_h": rc, "net_flow_kg_h": m * 3600 - (rc or 0) if m else None, "excess_bar": op.get("excess_bar", 0.0)}
    if s.mw and r["mw"] and abs(s.mw - r["mw"]) / s.mw > 0.01:
        r["notes"].append(f"MW from the composition {r['mw']:.2f} differs from the datasheet {s.mw:.2f}")
    return r


def run_bundle(project: Project, bi: int, with_maps: bool = True, n_points: int = 9) -> tuple[list[dict], dict]:
    """All sections of a bundle on one machine at one speed per case. Returns (sections, bundle summary)."""
    book = project.case_book
    b = book.bundles[bi]
    blank = [{"bundle": b.name, "bundle_index": bi, "section": n, "section_index": si, "cases": [], "skipped": [], "notes": []}
             for si, n in enumerate(b.section_names)]
    for si, sec in enumerate(blank):
        for c in b.cases:
            if c.use and si < len(c.sections) and missing(c.sections[si]):
                sec["skipped"].append({"case": f"{c.name} {c.group}".strip(), "missing": missing(c.sections[si])})
    try:
        sizing = build_machine(project, bi)
    except ValueError as e:
        for sec in blank:
            sec["notes"].append(str(e))
        return blank, {"bundle": b.name, "bundle_index": bi, "cases": [], "notes": [str(e)]}
    p = project.model_copy(deep=True)
    db = p.design_basis
    bd = sizing["bundle"]
    rows: dict[int, dict[int, tuple]] = {}   # by case object: names can repeat
    for si, sec in enumerate(blank):
        sub = section_sizing(sizing, si)
        sec["machine"] = {"speed_rpm": sizing["speed_rpm"], "stages": len(sub["stages"]), "impellers_total": sizing["n_stages"],
                          "impeller_diameter_mm": sizing["impeller_diameter_m"] * 1e3, "tip_speed_m_s": sizing["tip_speed_m_s"],
                          "design_mw": sizing["sections"][si]["mw"], "design_case": bd["design_case"], "speed_from": bd["speed_from"],
                          "arrangement": bd["arrangement"], "mode": bd["mode"], "configuration": sizing["configuration"],
                          "psi": bd["fit"][si]["psi"], "fits": bd["fit"][si]["fits"]}
        sec["design_case"] = bd["design_case"]
        sec["_sub"] = sub
        for c, s, oc in complete_cases(book, b, si):
            gas = gas_of(s.components, project.gas.backend)
            oc_d = oc.model_copy(update={"is_design": True})
            pc = p.model_copy(deep=True)
            pc.cases = [oc_d]
            op, rc = _solve(gas, sub, pc, oc_d, db)
            rows.setdefault(id(c), {})[si] = (c, s, oc_d, gas, pc, op, rc)
    summary = {"bundle": b.name, "bundle_index": bi, "machine": {k: v for k, v in sizing.items() if k in ("configuration", "speed_rpm", "n_stages",
               "stages_per_section", "impeller_diameter_m", "tip_speed_m_s")} | {"bundle": bd, "warnings": list(sizing["trace"].warnings)}, "cases": []}
    for name, per in rows.items():
        sp = [op.get("speed_frac") for (_c, _s, _o, _g, _p, op, _r) in per.values() if _f(op.get("speed_frac"))]
        s_b = max(sp) if sp else None
        gov = next((si for si, v in per.items() if s_b and _f(v[5].get("speed_frac")) == s_b), None)
        tot, ok = 0.0, True
        for si, (c, s, oc, gas, pc, op, rc) in per.items():
            own = _f(op.get("speed_frac"))
            if s_b and own and own < s_b - 2e-3 and len(per) > 1:
                m_op = _at_speed(gas, blank[si]["_sub"], db, oc, s_b)
                if m_op.get("speed_frac"):
                    m_op["notes"] = [f"Runs at the bundle speed {s_b * 100:.1f} % set by {b.section_names[gov]} (alone it would need {own * 100:.1f} %)"] + m_op["notes"]
                op, rc = m_op, m_op.get("recycle_kg_h", rc)
            r = _row(c, s, oc, gas, op, rc, db)
            r["is_design"] = c.name == bd["design_case"]
            r["governs"] = si == gov
            r["own_speed_pct"] = own * 100 if own else None
            r["compare"] = compare(r, s.vendor)
            if with_maps and r["speed_rpm"]:
                try:
                    mp = performance_map(gas, blank[si]["_sub"], pc, n_points=n_points)
                    r["map"] = {"lines": mp["lines"], "surge_line": mp["surge_line"], "stonewall_line": mp["stonewall_line"]}
                except Exception as e:  # noqa: BLE001
                    r["notes"].append(f"Map not drawn: {e}")
            blank[si]["cases"].append(r)
            tot += r["power_kw"] or 0
            ok = ok and r["feasible"]
        summary["cases"].append({"case": next(iter(per.values()))[2].name, "speed_rpm": s_b * sizing["speed_rpm"] if s_b else None,
                                 "speed_pct": s_b * 100 if s_b else None, "governing_section": b.section_names[gov] if gov is not None else None,
                                 "power_kw": tot, "feasible": ok, "sections": len(per)})
    for sec in blank:
        sec.pop("_sub", None)
    return blank, summary


def run_all(project: Project, with_maps: bool = True, n_points: int = 9) -> dict:
    """Every bundle x section x used case. Returns the sections, a flat case table and checks."""
    book = project.case_book
    if not book.bundles:
        raise ValueError("The case book is empty: import a datasheet or add a bundle first")
    register(book.pseudo)
    sections, bundles = [], []
    for bi in range(len(book.bundles)):
        secs, summ = run_bundle(project, bi, with_maps, n_points)
        sections += secs
        bundles.append(summ)
    checks = []
    for sec in sections:
        where = f"{sec['bundle']} / {sec['section']}"
        for sk in sec["skipped"]:
            checks.append({"status": "attention", "where": where, "case": sk["case"], "text": f"Not run: missing {', '.join(sk['missing'])}"})
        for r in sec["cases"]:
            if not r["feasible"]:
                checks.append({"status": "fail", "where": where, "case": r["case"], "text": "; ".join(r["notes"]) or "Not feasible on this machine"})
            for n in r["notes"] if r["feasible"] else []:
                checks.append({"status": "attention", "where": where, "case": r["case"], "text": n})
            for cmp in r["compare"]:
                if cmp["status"] != "pass":
                    d = "-" if cmp["diff"] is None else f"{cmp['diff']:+.1f} {cmp['diff_unit']}"
                    checks.append({"status": cmp["status"], "where": where, "case": r["case"],
                                   "text": f"{cmp['item']}: ours {cmp['ours'] if cmp['ours'] is None else round(cmp['ours'], 1)} vs vendor {cmp['vendor']:g} {cmp['unit']} ({d}, limit ±{cmp['limit']:g})"})
    cases = [r for s in sections for r in s["cases"]]
    summary = {"sections": len(sections), "cases": len(cases), "feasible": sum(r["feasible"] for r in cases),
               "skipped": sum(len(s["skipped"]) for s in sections), "compared": sum(len(r["compare"]) for r in cases),
               "within": sum(c["status"] == "pass" for r in cases for c in r["compare"]),
               "max_power_kw": max((r["power_kw"] or 0 for r in cases), default=0),
               "max_speed_rpm": max((r["speed_rpm"] or 0 for r in cases), default=0)}
    for bu in bundles:
        b = book.bundles[bu["bundle_index"]]
        qmax = max((c["q_am3_h"] or 0 for s in sections if s["bundle_index"] == bu["bundle_index"] for c in s["cases"]), default=0)
        bu["checks"] = construction_checks(b, None, qmax or None)
        for x in bu["checks"]:
            if x["status"] != "pass":
                checks.append({"status": x["status"], "where": bu["bundle"], "case": "", "text": x["text"]})
        for w in bu.get("machine", {}).get("warnings", []):
            checks.append({"status": "attention", "where": bu["bundle"], "case": "", "text": w})
    return {"sections": sections, "bundles": bundles, "summary": summary, "checks": checks,
            "notes": ["Each bundle is one machine: all its sections on one shaft, sized or rated on the design case (highest vendor speed, else the rated, "
                      "design or guarantee case, else the first); every case runs on that machine with its own gas",
                      "One speed per case: the section that needs the highest speed sets it; the other sections throttle their excess pressure "
                      "or recycle", "Shaft power = gas power x (1 + mechanical loss fraction); vendor power is compared with shaft power",
                      "Generic stage curves: differences from the vendor of a few per cent are expected; use the comparison to question, not to reject"]}


def mw_check(project: Project) -> list[str]:  # small helper for the datasheet
    return [f"{b.name} {c.name}" for b in project.case_book.bundles for c in b.cases for s in c.sections if s.mw and mw_of(s.components) and abs(mw_of(s.components) - s.mw) / s.mw > 0.01]
