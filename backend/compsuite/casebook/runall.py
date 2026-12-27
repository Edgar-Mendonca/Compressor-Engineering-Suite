"""Run every case of the case book: each bundle and section is sized once on its design case, then every case of that
section is run on the fixed machine with its own gas, suction conditions and flow, and compared with the vendor values.

The geometry (stages, impeller diameter, design speed) comes from the design case of the section; off-design cases
find the speed that meets their discharge pressure on the stage-stacking model (aero.performance).
"""

from __future__ import annotations

import math

from scipy.optimize import brentq

from compsuite.aero.performance import _limit_flow, operating_point, performance_map, stack
from compsuite.casebook.convert import case_label, effective, missing, mw_of, to_c
from compsuite.casebook.vendorcmp import BY_KEY, bundle_case_items, item, rotor_items, section_items, summarise, tolerances
from compsuite.casebook.trainpower import GEAR_LOSS_FRACTION, WORN_CLEARANCE_FACTOR, case_losses, gear_step, has_gear, leak_flow
from compsuite.casebook.machine import (build_machine, case_section_sizing, complete_cases, construction_checks, control_margin, gas_of,
                                        recycle_arrangement, section_sizing)
from compsuite.compression.process import mass_flow
from compsuite.core.model import Project
from compsuite.core.units import bar_to_pa, c_to_k, k_to_c
from compsuite.thermo.pseudo import register

# (vendor key, our key, label, unit, kind, limit) for the Performance datasheet's vendor-column checks; limits from vendorcmp
COMPARE = [(vk, ok, BY_KEY[t][1], BY_KEY[t][2], "pts" if BY_KEY[t][3] == "pts" else "pct", BY_KEY[t][4]) for vk, ok, t in (
    ("power_kw", "power_kw", "gas_power"), ("head_kj_kg", "head_kj_kg", "head"), ("eta_p_pct", "eta_p_pct", "eta_p"),
    ("speed_rpm", "speed_rpm", "speed"), ("surge_flow_m3_h", "surge_flow_am3_h", "surge_flow"), ("turndown_pct", "turndown_pct", "turndown"),
    ("recycle_flow_kg_h", "recycle_kg_h", "recycle"), ("mass_flow_kg_h", "mass_flow_kg_h", "machine_mass_flow"))]
SURGE_CONTROL = 0.10      # default anti-surge control line (design basis surge_control_margin)


def _f(v):
    return v if v is not None and isinstance(v, (int, float)) and math.isfinite(v) else None


def _n(v) -> str:
    return "-" if v is None else f"{v:,.0f}"


def compare(ours: dict, vendor: dict, tol: dict | None = None) -> list[dict]:
    """Our result (a runall row) against the vendor values of a section (vendorcmp.TOLERANCES, default tolerances unless given)."""
    from types import SimpleNamespace
    tol = tol or {k: t[4] for k, t in BY_KEY.items()}
    sec = SimpleNamespace(vendor=vendor, inlet_flow_am3_h=None, discharge_temperature=None, temperature_unit="°C")
    out = section_items(ours, sec, tol)
    sp = item("speed", ours.get("speed_rpm"), vendor.get("speed_rpm"), tol)
    return out + ([sp] if sp else [])


def _solve(gas, sizing, pc, oc, db, control: float | None, m_min: float | None = None) -> tuple[dict, float | None]:
    """Operating point of a section alone at the speed that meets its discharge pressure; left of the anti-surge control line
    the machine runs on the line with the excess recycled (aero.performance.operating_point). Returns the point (at the machine
    flow) and the recycle kg/h."""
    try:
        op = operating_point(gas, sizing, pc, oc, control=control, m_min=m_min)
    except Exception as e:  # noqa: BLE001 - a case the model cannot solve is reported, not fatal
        return {"feasible": False, "notes": [f"Not solved: {e}"]}, None
    return op, op.get("recycle_kg_h", 0.0)


def _at_speed(gas, sub, db, oc, s: float, control: float | None, m_min: float | None = None) -> dict:
    """A section run at a speed set by another section of the bundle: the excess head is throttled at the discharge; left of the
    anti-surge control line the flow is raised by recycle (or by the bundle's shared loop, m_min)."""
    T1, P1 = c_to_k(oc.suction_temperature_c), bar_to_pa(oc.suction_pressure_bara)
    m = mass_flow(gas, oc)
    m_s = _limit_flow(gas, sub, db, T1, P1, s, sub["mass_flow_kg_s"], "surge")
    m_c = max(m, m_min or 0.0, m_s / (1 - control) if control is not None else 0.0)
    res = stack(gas, sub, db, m_c, T1, P1, s)
    notes = []
    if not res.get("valid") or res.get("stonewall"):
        return {"feasible": False, "reasons": ["stonewall"], "notes": ["At the bundle speed this section is beyond stonewall"]}
    p2_req = oc.discharge_pressure_bara
    excess = res["P2"] / 1e5 - p2_req
    in_range = db.min_operating_speed_pct / 100 - 1e-6 <= s <= db.max_continuous_speed_pct / 100 + 1e-6
    if excess > 0.005 * p2_req:
        notes.append(f"Excess pressure {excess:.2f} bar at the bundle speed, throttled at the discharge")
    if m_c > m * 1.0005:
        notes.append(f"Anti-surge recycle {(m_c - m) * 3600:,.0f} kg/h: the machine passes {m_c * 3600:,.0f} kg/h "
                     + (f"on the control line {control * 100:.1f} % from surge" if control is not None and m_c > (m_min or 0) * 1.0001
                        else "(recycle shared with another section)") + "; power includes the recycle")
    reasons = []
    if not in_range:
        reasons.append("speed")
        notes.append(f"Bundle speed {s * 100:.1f} % outside the operating range {db.min_operating_speed_pct:.0f}-{db.max_continuous_speed_pct:.0f} %")
    if excess < -0.005 * p2_req:
        reasons.append("pressure")
        notes.append(f"At the bundle speed the section reaches {res['P2'] / 1e5:.2f} bara, {-excess:.2f} bar short of the required discharge pressure")
    return {"feasible": not reasons, "reasons": reasons, "speed_frac": s, "speed_rpm": s * sub["speed_rpm"], "eta_p": res["eta"],
            "discharge_bara": res["P2"] / 1e5, "discharge_c": k_to_c(res["T2"]), "power_kw": res["power_kw"], "q_am3_h": m_c / gas.density(T1, P1) * 3600,
            "mass_flow_kg_s": m_c, "head_kj_kg": res["head"] / 1e3, "surge_margin": (m_c - m_s) / m_c, "notes": notes,
            "recycle_kg_h": (m_c - m) * 3600, "net_flow_kg_s": m, "process_surge_margin": (m - m_s) / m, "control_margin": control,
            "surge_flow_am3_h": m_s / gas.density(T1, P1) * 3600, "excess_bar": max(excess, 0.0), "stages": res.get("stages", [])}


def _suction_props(gas, oc) -> dict:
    """k = cp/cv and Z of the case's own gas at its suction (real-gas model), for the case tables and the datasheet cross-check."""
    try:
        st = gas.state(c_to_k(oc.suction_temperature_c), bar_to_pa(oc.suction_pressure_bara))
        return {"k1": st.k, "z1": st.Z, "n_s1": st.n_s}
    except Exception:  # noqa: BLE001 - a property failure leaves the columns blank
        return {"k1": None, "z1": None, "n_s1": None}


def _row(c, s, oc, gas, op, rc, db) -> dict:
    sp, m, sm, gp, q = (_f(op.get(k)) for k in ("speed_frac", "mass_flow_kg_s", "surge_margin", "power_kw", "q_am3_h"))
    r = {"case": oc.name, "name": c.name, "group": c.group, "mw": gas.mw(), "mw_datasheet": s.mw, **_suction_props(gas, oc),
         "k1_datasheet": s.k1, "z1_datasheet": s.z1, "gas_note": oc.gas_note, "suction_bara": oc.suction_pressure_bara,
         "suction_c": oc.suction_temperature_c, "discharge_req_bara": oc.discharge_pressure_bara, "discharge_c_datasheet": to_c(s.discharge_temperature, s.temperature_unit),
         "vendor": dict(s.vendor), "feasible": bool(op.get("feasible")), "notes": list(op.get("notes", [])), "speed_rpm": _f(op.get("speed_rpm")),
         "speed_pct": sp * 100 if sp else None, "eta_p_pct": (_f(op.get("eta_p")) or 0) * 100 or None, "head_kj_kg": _f(op.get("head_kj_kg")),
         "gas_power_kw": gp, "power_kw": gp * (1 + db.mechanical_loss_fraction) if gp else None, "discharge_bara": _f(op.get("discharge_bara")),
         "discharge_c": _f(op.get("discharge_c")), "q_am3_h": q, "mass_flow_kg_h": m * 3600 if m else None,
         "turndown_pct": sm * 100 if sm is not None else None, "surge_flow_am3_h": q * (1 - sm) if q and sm is not None else None,
         "recycle_kg_h": rc, "net_flow_kg_h": m * 3600 - (rc or 0) if m else None, "excess_bar": op.get("excess_bar", 0.0),
         "process_turndown_pct": _f(op.get("process_surge_margin")) * 100 if _f(op.get("process_surge_margin")) is not None else None,
         "control_margin_pct": op["control_margin"] * 100 if op.get("control_margin") is not None else None}
    if oc.gas_note:
        r["notes"].insert(0, oc.gas_note[0].upper() + oc.gas_note[1:])
    if s.mw and r["mw"] and abs(s.mw - r["mw"]) / s.mw > 0.01:
        r["notes"].append(f"MW from the composition {r['mw']:.2f} differs from the datasheet {s.mw:.2f}")
    return r


def _couple(per: dict, blank: list, db, b, arr: str) -> dict:
    """One case of a bundle: one speed for all sections (the section that needs the highest speed sets it; the others run at it,
    throttling their excess pressure) and the anti-surge recycle. With one loop around the bundle (arr "overall") the recycle
    the most demanding section needs flows through every section, so each section is solved again with that flow; the speed and
    the recycle are iterated until neither changes. Updates per[si] in place (op, recycle) and returns the bundle speed."""
    own = {si: _f(v[5].get("speed_frac")) for si, v in per.items()}
    shared = 0.0
    for _ in range(4):
        if arr == "overall" and len(per) > 1:
            need = max(max(((v[6] or 0) / 3600 for v in per.values()), default=0.0), shared)
            if need > shared * 1.001 + 1e-9:
                shared = need
                for si, v in per.items():
                    m_net = v[5].get("net_flow_kg_s")
                    if m_net:
                        v[5], v[6] = _solve(v[3], v[8], v[4], v[2], db, v[7][0], m_net + shared)
                own = {si: _f(v[5].get("speed_frac")) for si, v in per.items()}
        sp = [x for x in own.values() if x]
        s_b = max(sp) if sp else None
        gov = next((si for si, x in own.items() if s_b and x == s_b), None)
        changed = False
        for si, v in per.items():
            x = own.get(si)
            if s_b and x and x < s_b - 2e-3 and len(per) > 1:
                m_net = v[5].get("net_flow_kg_s")
                m_op = _at_speed(v[3], v[8], db, v[2], s_b, v[7][0], (m_net + shared) if (m_net and shared) else None)
                if m_op.get("speed_frac"):
                    m_op["notes"] = [f"Runs at the bundle speed {s_b * 100:.1f} % set by {b.section_names[gov]} (alone it would need {x * 100:.1f} %)"] + m_op["notes"]
                    if arr == "overall" and (m_op.get("recycle_kg_h") or 0) / 3600 > shared * 1.001 + 1e-6:
                        changed = True
                v[5], v[6] = m_op, m_op.get("recycle_kg_h", v[6])
        if not changed:
            break
        shared = max((v[6] or 0) / 3600 for v in per.values())
        for si, v in per.items():          # start again from each section alone, now with the larger shared recycle
            m_net = v[5].get("net_flow_kg_s")
            if m_net:
                v[5], v[6] = _solve(v[3], v[8], v[4], v[2], db, v[7][0], m_net + shared)
        own = {si: _f(v[5].get("speed_frac")) for si, v in per.items()}
    # A section run at the bundle speed on its anti-surge control line can fall short of its discharge pressure: with the speed
    # its surge flow (and so its control-line flow) can rise faster than its head along the line, e.g. when a later impeller of
    # the section becomes the one that limits. One shaft cannot run slower for it: the bundle speed is raised until the section
    # meets its pressure (root search on the speed), and every section runs again at that speed.
    if s_b and len(per) > 1:
        def m_min(v):
            m_net = v[5].get("net_flow_kg_s")
            return (m_net + shared) if (m_net and shared) else None

        def short(v, s):
            o = _at_speed(v[3], v[8], db, v[2], s, v[7][0], m_min(v))
            return (o.get("discharge_bara") or 0.0) - v[2].discharge_pressure_bara, o
        for _ in range(3):
            low = [si for si, v in per.items() if own.get(si) and v[5].get("speed_frac")
                   and (v[5].get("discharge_bara") or 0.0) < v[2].discharge_pressure_bara * (1 - 1e-3)]
            if not low:
                break
            si0 = low[0]
            v0 = per[si0]
            lo, hi = s_b, None            # first speed (steps of 0.5 %) at which the section makes its pressure, then a root search
            for k in range(1, 61):
                x = s_b + 0.005 * k
                if x > 1.3:
                    break
                if short(v0, x)[0] >= 0:
                    hi = x
                    break
                lo = x
            if hi is None:
                break
            try:
                s_new = brentq(lambda x: short(v0, x)[0], lo, hi, xtol=1e-4)
            except ValueError:
                break
            p_had = v0[5].get("discharge_bara")
            old = b.section_names[gov] if gov is not None else "another section"
            s_old, s_b, gov = s_b, s_new, si0
            for si, v in per.items():
                o = _at_speed(v[3], v[8], db, v[2], s_b, v[7][0], m_min(v))
                if not o.get("speed_frac"):
                    continue
                x = own.get(si)
                o["notes"] = ([f"Sets the bundle speed {s_b * 100:.1f} %: at {s_old * 100:.1f} % (set by {old}) it reached only {p_had:.2f} bara on its "
                               f"anti-surge control line, {v[2].discharge_pressure_bara:.2f} bara required (alone, at its own control-line flow, it "
                               f"would need {x * 100:.1f} %)"] if si == si0 else
                              [f"Runs at the bundle speed {s_b * 100:.1f} % set by {b.section_names[gov]}" + (f" (alone it would need {x * 100:.1f} %)" if x else "")]) + o["notes"]
                v[5], v[6] = o, o.get("recycle_kg_h", v[6])
    return {"speed": s_b, "governs": gov, "own": own}


def run_bundle(project: Project, bi: int, with_maps: bool = True, n_points: int = 9, keep_stages: bool = False,
               sizing: dict | None = None) -> tuple[list[dict], dict]:
    """All sections of a bundle on one machine at one speed per case. Returns (sections, bundle summary)."""
    book = project.case_book
    b = book.bundles[bi]
    blank = [{"bundle": b.name, "bundle_index": bi, "section": n, "section_index": si, "cases": [], "skipped": [], "notes": []}
             for si, n in enumerate(b.section_names)]
    for si, sec in enumerate(blank):
        for c in b.cases:
            if c.use and si < len(c.sections) and missing(effective(b, c, si)[0]):
                sec["skipped"].append({"case": case_label(c), "missing": missing(effective(b, c, si)[0])})
    try:
        sizing = sizing or build_machine(project, bi)
    except ValueError as e:
        for sec in blank:
            sec["notes"].append(str(e))
        return blank, {"bundle": b.name, "bundle_index": bi, "cases": [], "notes": [str(e)]}
    p = project.model_copy(deep=True)
    db = p.design_basis
    bd = sizing["bundle"]
    tol = tolerances(project)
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
            gas = gas_of(s.components, project.gas.backend, book.pseudo)
            oc_d = oc.model_copy(update={"is_design": True})
            pc = p.model_copy(deep=True)
            pc.cases = [oc_d]
            ctl = control_margin(db, b, c, si)
            # the case's own surge line on a vendor-anchored machine (machine.scale_for), else the section as sized
            sub_c, how = case_section_sizing(sizing, si, case_label(c), gas.mw(), oc.suction_temperature_c)
            op, rc = _solve(gas, sub_c, pc, oc_d, db, ctl[0])
            rows.setdefault(id(c), {})[si] = [c, s, oc_d, gas, pc, op, rc, ctl, sub_c, how]
    summary = {"bundle": b.name, "bundle_index": bi, "machine": {k: v for k, v in sizing.items() if k in ("configuration", "speed_rpm", "n_stages",
               "stages_per_section", "impeller_diameter_m", "tip_speed_m_s", "shaft_power_kw")} | {"bundle": bd, "warnings": list(sizing["trace"].warnings)}, "cases": []}
    arr, arr_why = recycle_arrangement(b)
    summary["recycle"] = {"arrangement": arr, "why": arr_why}
    pending = []     # (case rows by section, bundle case row, vendor values): the train power needs every case (leak scale, gear)
    for name, per in rows.items():
        arr_c = recycle_arrangement(b, next(iter(per.values()))[0])[0]
        coupled = _couple(per, blank, db, b, arr_c)
        s_b, gov = coupled["speed"], coupled["governs"]
        ok = True
        rs = {}
        for si, (c, s, oc, gas, pc, op, rc, ctl, sub_c, how) in per.items():
            own = coupled["own"].get(si)
            r = _row(c, s, oc, gas, op, rc, db)
            r["control_from"] = ctl[1]
            r["surge_line"] = how or None
            r["recycle_arrangement"] = arr_c
            r["is_design"] = case_label(c) == bd["design_case"]
            r["governs"] = si == gov
            r["own_speed_pct"] = own * 100 if own else None
            rs[si] = (r, s, gas)
            if with_maps and r["speed_rpm"]:
                try:
                    mp = performance_map(gas, sub_c, pc, n_points=n_points)
                    r["map"] = {"lines": mp["lines"], "surge_line": mp["surge_line"], "stonewall_line": mp["stonewall_line"]}
                except Exception as e:  # noqa: BLE001
                    r["notes"].append(f"Map not drawn: {e}")
            if keep_stages:
                r["_stages"], r["_gas"] = op.get("stages", []), gas
            blank[si]["cases"].append(r)
            ok = ok and r["feasible"]
        summary["cases"].append({"case": next(iter(per.values()))[2].name, "speed_rpm": s_b * sizing["speed_rpm"] if s_b else None,
                                 "speed_pct": s_b * 100 if s_b else None, "governing_section": b.section_names[gov] if gov is not None else None,
                                 "feasible": ok, "sections": len(per),
                                 "recycle_kg_h": max((v[6] or 0 for v in per.values()), default=0) if arr_c == "overall" else sum(v[6] or 0 for v in per.values())})
        pending.append((rs, summary["cases"][-1], next(iter(per.values()))[1].vendor))
    _train_power(project, b, sizing, pending, len(blank), bd["design_case"], tol)
    summary["train_power"] = {"gear": has_gear(project, b), "gear_kw": next((bc.get("gear_kw") for _, bc, _ in pending if bc.get("gear_kw") is not None), None),
                              "leak_scale": sizing.get("_leak_scale"), "basis": TRAIN_BASIS}
    for sec in blank:
        sec.pop("_sub", None)
    return blank, summary


TRAIN_BASIS = ["Train power at the compressor coupling = gas power of the sections + balance piston / division wall leakage compressed "
               "again (labyrinths at twice the design clearance) + dry gas seal losses + bearing losses (two journals, one thrust bearing)",
               "Power at the driver = train power + gear losses (1.5 % of the rated train power, API 613 gear units) when the train has a gear",
               "Compared with the vendor's train BHP and, without the vendor's commercial power tolerance, with its power at the driver"]


def _train_power(project, b, sizing, pending, n_sec, design_case, tol) -> None:
    """Losses of every case of a bundle (casebook.trainpower): per section r["power_kw"] = gas power + its share of the losses, per
    bundle case the train power (shaft) and the power at the driver. The vendor's stated piston leakage (twice the design
    clearance) calibrates the leakage model at the design case; the gear loss follows the rated (highest) train power."""
    def secs_of(rs):
        if len(rs) != n_sec or any(rs[i][0].get(k) is None for i in rs for k in ("gas_power_kw", "mass_flow_kg_h", "discharge_bara", "discharge_c")):
            return None
        return [{"gp": rs[i][0]["gas_power_kw"], "m": rs[i][0]["mass_flow_kg_h"] / 3600, "gas": rs[i][2], "P1": rs[i][0]["suction_bara"] * 1e5,
                 "T1": rs[i][0]["suction_c"] + 273.15, "P2": rs[i][0]["discharge_bara"] * 1e5, "T2": rs[i][0]["discharge_c"] + 273.15} for i in range(n_sec)]
    det = b.construction_detail
    k = 1.0
    stated = [x for x in det.balance_piston_leakage_kg_h if x and x > 0]
    des = next(((rs, bc) for rs, bc, _ in pending if any(r.get("is_design") for r, _, _ in rs.values())), None)
    if stated and des and secs_of(des[0]):
        # stated: [normal clearance, twice the clearance] or the normal-clearance flow only: our model at the same clearance
        raw = leak_flow(project, b, sizing, secs_of(des[0]), WORN_CLEARANCE_FACTOR if len(stated) >= 2 else 1.0)["kg_s"] * 3600
        k = stated[-1] / raw if raw > 0 else 1.0
    sizing["_leak_scale"] = k
    rec = sizing.get("trace")
    write = rec is not None and not sizing.get("_train_steps")
    f = project.design_basis.mechanical_loss_fraction
    for rs, bc, vendor in pending:
        sx = secs_of(rs) if bc.get("speed_rpm") else None
        lo = case_losses(project, b, sizing, sx, bc["speed_rpm"], k, rec if (write and des is not None and rs is des[0]) else None) if sx else None
        for si, (r, s, _) in rs.items():
            gp = r.get("gas_power_kw")
            x = lo["sections"][si] if lo else None
            if gp is None:
                r.update(leak_power_kw=None, seal_power_kw=None, bearing_power_kw=None, gas_power_total_kw=None)
            elif x:
                r.update(leak_power_kw=x["leak_kw"], seal_power_kw=x["seal_kw"], bearing_power_kw=x["bearing_kw"], gas_power_total_kw=gp + x["leak_kw"] + x["seal_kw"],
                         power_kw=gp + x["leak_kw"] + x["seal_kw"] + x["bearing_kw"])
            else:      # a case without every section: the design-basis loss fraction, as before
                r.update(leak_power_kw=0.0, seal_power_kw=0.0, bearing_power_kw=gp * f, gas_power_total_kw=gp, power_kw=gp * (1 + f))
            r["compare"] = section_items(r, s, tol)
        bc["power_kw"] = sum(r["power_kw"] or 0 for r, _, _ in rs.values())
        bc["losses"] = {kk: lo.get(kk) for kk in ("gas_kw", "leak_kw", "leak_kg_h", "seal_kw", "bearing_kw", "journal_kw", "thrust_kw", "bearing_basis")} if lo else None
    if write and des is not None:
        sizing["_train_steps"] = True
    gear = has_gear(project, b)
    p_r = max((bc["power_kw"] for _, bc, _ in pending), default=0.0)
    g = GEAR_LOSS_FRACTION * p_r if gear else 0.0
    if gear and write:
        gear_step(rec, p_r, g)
    for rs, bc, vendor in pending:
        bc["gear_kw"] = g
        bc["driver_power_kw"] = bc["power_kw"] + g if bc["power_kw"] else None
        bc["compare"] = bundle_case_items(bc, vendor, tol)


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
    # data warnings (casebook.datacheck): a composition that does not belong to the MW stated beside it - on the case's row (in
    # place of the plain MW note) and in the checks, with the likely cause
    from compsuite.casebook.datacheck import data_warnings
    dw = data_warnings(book)
    by = {(w["bundle"], w["section"], w["case_name"]): w for w in dw}
    for sec in sections:
        for r in sec["cases"]:
            w = by.get((sec["bundle_index"], sec["section_index"], r["case"]))
            if w:
                r["data_warning"] = w["text"]
                r["notes"] = [n for n in r["notes"] if not n.startswith("MW from the composition")]
    checks = [{"status": "attention", "where": f"{w['bundle_name']} / {w['section_name']}", "case": w["case_name"], "bundle_index": w["bundle"],
               "text": f"Data warning: {w['text']}", "kind": w["kind"]} for w in dw]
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
    for ch in checks:
        if "bundle_index" in ch:
            continue
        ch["bundle_index"] = next((s["bundle_index"] for s in sections if ch["where"] == f"{s['bundle']} / {s['section']}"), None)
    for bu in bundles:
        b = book.bundles[bu["bundle_index"]]
        mine = [s for s in sections if s["bundle_index"] == bu["bundle_index"]]
        rows = [r for s in mine for r in s["cases"]]
        mws = [r["mw"] for r in rows if r["mw"]]
        bu["summary"] = {"sections": len(mine), "cases": len(bu["cases"]), "rows": len(rows), "feasible": sum(c["feasible"] for c in bu["cases"]),
                         "skipped": sum(len(s["skipped"]) for s in mine), "compared": sum(len(r["compare"]) for r in rows),
                         "within": sum(c["status"] == "pass" for r in rows for c in r["compare"]),
                         "max_power_kw": max((c["power_kw"] or 0 for c in bu["cases"]), default=0),
                         "max_speed_rpm": max((c["speed_rpm"] or 0 for c in bu["cases"]), default=0),
                         "mw_min": min(mws, default=None), "mw_max": max(mws, default=None),
                         "inherited_gas": sorted({r["case"] for r in rows if r.get("gas_note")})}
        qmax = max((c["q_am3_h"] or 0 for s in sections if s["bundle_index"] == bu["bundle_index"] for c in s["cases"]), default=0)
        bu["checks"] = construction_checks(b, None, qmax or None)
        for x in bu["checks"]:
            if x["status"] != "pass":
                checks.append({"status": x["status"], "where": bu["bundle"], "case": "", "text": x["text"], "bundle_index": bu["bundle_index"]})
        for w in bu.get("machine", {}).get("warnings", []):
            checks.append({"status": "attention", "where": bu["bundle"], "case": "", "text": w, "bundle_index": bu["bundle_index"]})
    vc = vendor_comparison(project, sections, bundles)
    for x in vc["rows"]:
        if x["section"] in ("Bundle", "Rotor") and x["status"] != "pass":
            checks.append({"status": x["status"], "where": x["bundle"], "case": x["case"], "bundle_index": x["bundle_index"],
                           "text": f"{x['item']}: ours {_n(x['ours'])} vs vendor {_n(x['vendor'])} {x['unit']}"
                                   + ("" if x["diff"] is None else f" ({x['diff']:+.1f} {x['diff_unit']}, limit ±{x['limit']:g})")})
    summary["compared"], summary["within"] = vc["summary"]["compared"], vc["summary"]["within"]
    for bu in bundles:
        bv = next((x for x in vc["bundles"] if x["bundle_index"] == bu["bundle_index"]), None)
        if bv:
            bu["summary"]["compared"], bu["summary"]["within"] = bv["summary"]["compared"], bv["summary"]["within"]
    summary["data_warnings"] = len(dw)
    return {"sections": sections, "bundles": bundles, "summary": summary, "checks": checks, "vendor_comparison": vc, "data_warnings": dw,
            "notes": ["Each bundle is one machine: all its sections on one shaft, sized or rated on the design case (highest vendor speed, else the rated, "
                      "design or guarantee case, else the first); every case runs on that machine with its own gas",
                      "One speed per case: the section that needs the highest speed sets it; the other sections throttle their excess pressure "
                      "or recycle", "Train power at the coupling = gas power + balance piston / division wall leakage compressed again + seal and bearing "
                      "losses (casebook.trainpower); power at the driver adds the gear losses; each is compared with the vendor's like value",
                      "Generic stage curves: differences from the vendor of a few per cent are expected; use the comparison to question, not to reject"]}


def vendor_comparison(project: Project, sections: list[dict], bundles: list[dict], criticals: dict | None = None) -> dict:
    """Every comparison of the run in one flat table (bundle, section, case, quantity) with the tolerances, a summary over all
    bundles and one per bundle. Section rows per case and section; "Bundle" rows per case (speed, shaft power); "Rotor" rows per
    bundle (MCS, trip speed, and the critical speeds when `criticals` {bundle_index: [rpm]} comes from a detailed analysis)."""
    tol = tolerances(project)
    rows = []
    for sec in sections:
        for r in sec["cases"]:
            for x in r.get("compare", []):
                rows.append(dict(x, bundle=sec["bundle"], bundle_index=sec["bundle_index"], section=sec["section"], section_index=sec["section_index"],
                                 case=r["case"], group=r.get("group", "")))
    out_b = []
    for bu in bundles:
        bi = bu["bundle_index"]
        b = project.case_book.bundles[bi]
        for bc in bu.get("cases", []):
            for x in bc.get("compare", []):
                rows.append(dict(x, bundle=bu["bundle"], bundle_index=bi, section="Bundle", section_index=-1, case=bc["case"], group=""))
        crit = (criticals or {}).get(bi)
        for x in rotor_items(b.construction, (bu.get("machine") or {}).get("speed_rpm"), project.design_basis, tol, crit):
            rows.append(dict(x, bundle=bu["bundle"], bundle_index=bi, section="Rotor", section_index=-2, case="", group=""))
        mine = [x for x in rows if x["bundle_index"] == bi]
        out_b.append({"bundle": bu["bundle"], "bundle_index": bi, "summary": summarise(mine),
                      "criticals_compared": crit is not None, "surge_anchor": ((bu.get("machine") or {}).get("bundle") or {}).get("surge_anchor") or []})
    return {"rows": rows, "summary": summarise(rows), "bundles": out_b,
            "tolerances": [{"key": k, "item": t[1], "unit": t[2], "kind": t[3], "default": t[4], "limit": tol[k], "basis": t[5]} for k, t in BY_KEY.items()],
            "notes": ["Deviation = CentriForge minus vendor, in per cent of the vendor value (K for temperature, points for efficiency and turndown)",
                      "Vendor gas power (which holds the internal leakage and seal losses) is compared with our gas power plus the same losses; "
                      "the vendor's train BHP with our train power at the coupling (+ bearing losses); the vendor's power at the driver, "
                      "less its commercial power tolerance, with our train power + gear losses",
                      "Machine flows include the anti-surge recycle; the net mass flow is the vendor's machine flow less its recycle",
                      "Inlet volume flow and discharge temperature are compared with the datasheet lines of the case",
                      "Tolerances are comparison limits (differences worth asking the vendor about), not acceptance criteria; "
                      "they can be changed per project"]}


def mw_check(project: Project) -> list[str]:  # small helper for the datasheet
    return [f"{b.name} {c.name}" for b in project.case_book.bundles for c in b.cases for s in c.sections if s.mw and mw_of(s.components) and abs(mw_of(s.components) - s.mw) / s.mw > 0.01]
