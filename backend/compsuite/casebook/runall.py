"""Run every case of the case book: each bundle and section is sized once on its design case, then every case of that
section is run on the fixed machine with its own gas, suction conditions and flow, and compared with the vendor values.

The geometry (stages, impeller diameter, design speed) comes from the design case of the section; off-design cases
find the speed that meets their discharge pressure on the stage-stacking model (aero.performance).
"""

from __future__ import annotations

import math
import re

from compsuite.aero.performance import operating_point, performance_map
from compsuite.aero.sizing import size_compressor
from compsuite.casebook.convert import missing, mw_of, operating_case
from compsuite.core.model import Project
from compsuite.thermo.backends import make_gas
from compsuite.thermo.pseudo import PREFIX, register

_DESIGN = re.compile(r"\b(rated|design|guarantee)\b", re.I)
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


def _design_index(cases: list) -> int:
    """The case the machine is sized on: the case with the highest vendor speed (the rated point of API 617 envelopes every
    specified case), else a case called rated / design / guarantee, else the first."""
    sp = [(s.vendor.get("speed_rpm") or 0, i) for i, (_c, s, _oc) in enumerate(cases)]
    if max(sp)[0] > 0:
        return max(sp)[1]
    for i, (c, _s, _oc) in enumerate(cases):
        if _DESIGN.search(c.name):
            return i
    return 0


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


def _gas(components: dict, backend: str):
    comp = {k: v for k, v in components.items() if v}
    return make_gas(comp, "pr" if any(k.startswith(PREFIX) for k in comp) else backend)


def run_section(project: Project, bi: int, si: int, with_maps: bool = True, n_points: int = 9) -> dict:
    book = project.case_book
    b = book.bundles[bi]
    sname = b.section_names[si] if si < len(b.section_names) else f"Section {si + 1}"
    out = {"bundle": b.name, "bundle_index": bi, "section": sname, "section_index": si, "cases": [], "skipped": [], "notes": []}
    ok = []
    for c in b.cases:
        if not c.use or si >= len(c.sections):
            continue
        s = c.sections[si]
        miss = missing(s)
        if miss:
            out["skipped"].append({"case": f"{c.name} {c.group}".strip(), "missing": miss})
            continue
        try:
            oc, note = operating_case(c, s, book.barometer_bara)
        except ValueError as e:
            out["skipped"].append({"case": f"{c.name} {c.group}".strip(), "missing": [str(e)]})
            continue
        ok.append((c, s, oc))
    if not ok:
        out["notes"].append("No complete case in this section")
        return out
    di = _design_index(ok)
    dc, ds, doc = ok[di]
    out["design_case"] = doc.name
    p = project.model_copy(deep=True)
    doc_d = doc.model_copy(update={"is_design": True})
    p.cases = [doc_d]
    gas_d = _gas(ds.components, project.gas.backend)
    vs = ds.vendor.get("speed_rpm")
    if vs and not p.design_basis.speed_rpm_override:
        p.design_basis.speed_rpm_override = float(vs)
    sizing = size_compressor(gas_d, p)
    db = p.design_basis
    out["machine"] = {"speed_rpm": sizing["speed_rpm"], "stages": len(sizing["stages"]), "impeller_diameter_mm": sizing["impeller_diameter_m"] * 1e3,
                      "tip_speed_m_s": sizing["tip_speed_m_s"], "design_mw": gas_d.mw(), "design_case": doc.name,
                      "speed_from": "vendor rated speed" if vs and db.speed_rpm_override == float(vs) else ("design basis" if db.speed_rpm_override else "CentriForge sizing")}
    for c, s, oc in ok:
        gas = gas_d if s is ds else _gas(s.components, project.gas.backend)
        pc = p.model_copy(deep=True)
        oc_d = oc.model_copy(update={"is_design": True})
        pc.cases = [oc_d]
        r = {"case": oc.name, "name": c.name, "group": c.group, "is_design": s is ds, "mw": gas.mw(), "mw_datasheet": s.mw,
             "suction_bara": oc.suction_pressure_bara, "suction_c": oc.suction_temperature_c, "discharge_req_bara": oc.discharge_pressure_bara,
             "discharge_c_datasheet": s.discharge_temperature, "vendor": dict(s.vendor)}
        op, rc = _solve(gas, sizing, pc, oc_d, db)
        sp = _f(op.get("speed_frac"))
        m = _f(op.get("mass_flow_kg_s"))
        sm = _f(op.get("surge_margin"))
        gp = _f(op.get("power_kw"))
        q = _f(op.get("q_am3_h"))
        r.update({"feasible": bool(op.get("feasible")), "notes": op.get("notes", []), "speed_rpm": _f(op.get("speed_rpm")),
                  "speed_pct": sp * 100 if sp else None, "eta_p_pct": (_f(op.get("eta_p")) or 0) * 100 or None,
                  "head_kj_kg": _f(op.get("head_kj_kg")), "gas_power_kw": gp, "power_kw": gp * (1 + db.mechanical_loss_fraction) if gp else None,
                  "discharge_bara": _f(op.get("discharge_bara")), "discharge_c": _f(op.get("discharge_c")),
                  "q_am3_h": q, "mass_flow_kg_h": m * 3600 if m else None, "turndown_pct": sm * 100 if sm is not None else None,
                  "surge_flow_am3_h": q * (1 - sm) if q and sm is not None else None, "recycle_kg_h": rc,
                  "net_flow_kg_h": m * 3600 - (rc or 0) if m else None})
        if s.mw and r["mw"] and abs(s.mw - r["mw"]) / s.mw > 0.01:
            r["notes"] = r["notes"] + [f"MW from the composition {r['mw']:.2f} differs from the datasheet {s.mw:.2f}"]
        r["compare"] = compare(r, s.vendor)
        if with_maps and r["feasible"] is not None:
            try:
                mp = performance_map(gas, sizing, pc, n_points=n_points)
                r["map"] = {"lines": mp["lines"], "surge_line": mp["surge_line"], "stonewall_line": mp["stonewall_line"]}
            except Exception as e:  # noqa: BLE001
                r["notes"] = r["notes"] + [f"Map not drawn: {e}"]
        out["cases"].append(r)
    return out


def run_all(project: Project, with_maps: bool = True, n_points: int = 9) -> dict:
    """Every bundle x section x used case. Returns the sections, a flat case table and checks."""
    book = project.case_book
    if not book.bundles:
        raise ValueError("The case book is empty: import a datasheet or add a bundle first")
    register(book.pseudo)
    sections = [run_section(project, bi, si, with_maps, n_points) for bi, b in enumerate(book.bundles) for si in range(len(b.section_names))]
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
    return {"sections": sections, "summary": summary, "checks": checks,
            "notes": ["Each section is sized on its design case (rated, design or guarantee case, else the first) and every other case runs on that fixed "
                      "machine with its own gas", "Shaft power = gas power x (1 + mechanical loss fraction); vendor power is compared with shaft power",
                      "Generic stage curves: differences from the vendor of a few per cent are expected; use the comparison to question, not to reject"]}


def mw_check(project: Project) -> list[str]:  # small helper for the datasheet
    return [f"{b.name} {c.name}" for b in project.case_book.bundles for c in b.cases for s in c.sections if s.mw and mw_of(s.components) and abs(mw_of(s.components) - s.mw) / s.mw > 0.01]
