"""Casing pressure, temperature and MDMT checks (0.7.5).

Every value is taken from the vendor's construction data of the bundle when the datasheet states it, else the app's own value:

* MAWP against the highest discharge pressure of every case and section, the settle-out pressure and the relief set pressure
  (relief <= MAWP), with a margin note in the way API 617 practice sets the relief valve above the highest operating pressure
  (about 10 % or 1.7 bar, the larger). Gauge pressures on the site barometer.
* Hydrotest >= 1.5 x MAWP x S(20 °C) / S(design temperature): API 617 asks for 1.5 times the MAWP, raised by the ratio of the
  allowable stress at the test temperature to that at the design temperature. S = min(Su/3.5, Sy/1.5) of the casing grade at the
  metal temperature (its own strength table).
* Max design temperature >= highest discharge temperature of every case + margin.
* MDMT <= the lowest of the minimum suction temperature, the minimum ambient (when given) and the autorefrigeration
  temperature of a blowdown from settle-out to the end pressure, on the gas model (isenthalpic: the gas through the blowdown
  valve; isentropic: the gas left in the casing, a lower bound the metal does not reach because of its heat capacity).
  Single-phase vapour: condensation, which would warm the gas, is left out, so the result is on the cold side.
* Each pressure-part grade rated (Charpy temperature) for the MDMT. Ratings are quoted rounded to 1 °C from °F
  (-50 °F = -45.6 °C is written -46 °C), so a 0.5 K tolerance applies.
"""

from __future__ import annotations

import math
import re

from compsuite.core.trace import record
from compsuite.materials.database import allowable_stress, find_material, get_material, mdmt_rating

TOL_C = 0.5
PRESSURE_PARTS = re.compile(r"casing|cover|head|nozzle|bolt|stud|flange|barrel|end ?plate", re.I)


def _st(ok: bool, soft: bool) -> str:
    """pass when met; a miss on a stated (datasheet) value fails, on the app's own value it is attention."""
    return "pass" if ok else ("attention" if soft else "fail")


def blowdown_temperature(gas, P1_bara: float, T1_c: float, P2_bara: float, model: str) -> float | None:
    """Gas temperature after expanding from (P1, T1) to P2 at constant enthalpy or entropy (single-phase vapour, gas model)."""
    T1, P1, P2 = T1_c + 273.15, P1_bara * 1e5, P2_bara * 1e5
    try:
        if model == "isentropic":
            T2 = gas.T_from_sP(gas.s(T1, P1), P2, T_guess=T1 * 0.7)
        else:
            T2 = gas.T_from_hP(gas.h(T1, P1), P2, T_guess=T1 - 10)
        return float(T2) - 273.15 if T2 and math.isfinite(T2) else None
    except Exception:  # noqa: BLE001 - no solution on the vapour branch: left out with a note
        return None


def _gas_key(g) -> tuple:
    return tuple(sorted((k, round(v, 6)) for k, v in g.composition.items()))


def pressure_design(project, res: dict, rows: list[dict], sop: dict, con=None) -> dict:
    """rows: {case, section, P_in_bara, T_in_c, P_out_bara, T_out_c, gas} for every case and section (and the design stages);
    sop: settle-out {P_bara, T_c, source}; con: Construction of the bundle or None."""
    pdi, ma = project.pressure_design, project.material_assessment
    baro = project.case_book.barometer_bara
    geo = (res.get("geometry") or {}).get("casing") or {}
    rec = record("materials.pressure", "Casing pressure, temperature and MDMT against every case, settle-out and blowdown", [pdi, len(rows)],
                 assumptions=["Datasheet construction values (MAWP, relief, hydrotest, design temperatures, MDMT, casing material) when stated, "
                              "else the app's own values; a miss on an app value is 'attention', on a datasheet value 'fail'",
                              f"Gauge pressures on the site barometer {baro:.4g} bara",
                              f"Relief margin over the highest discharge: max({pdi.relief_margin_pct:g} %, {pdi.relief_margin_min_bar:g} bar) "
                              "(practice of setting the relief valve above the highest operating pressure)",
                              f"Hydrotest {pdi.hydrotest_factor:g} x MAWP x S(20 °C)/S(T design), S = min(Su/3.5, Sy/1.5) of the casing grade",
                              f"Autorefrigeration: {pdi.blowdown_model} expansion of the settle-out gas, single-phase vapour on the gas model",
                              f"Material MDMT ratings compared with a {TOL_C:g} K tolerance (°F ratings quoted rounded to 1 °C)"],
                 references=["API 617 (casing MAWP, relief and hydrostatic test)", "API 521 (relief setting, depressuring)",
                             "ASME VIII Div. 1 (allowable stress class, impact-test rules)", "ASTM material specifications (Charpy temperatures)"])
    rec.sym(**{"P_{d}": ("Highest discharge pressure, gauge", "barg"), "P_{so}": ("Settle-out pressure, gauge", "barg"),
               "P_{rv}": ("Relief set pressure", "barg"), "P_{MAWP}": ("Maximum allowable working pressure", "barg"),
               "m_{rv}": ("Relief margin fraction", "-"), r"\Delta p_{min}": ("Smallest relief margin", "bar"),
               "P_{ht}": ("Hydrotest pressure", "barg"), "k_{ht}": ("Hydrotest factor", "-"), "S_{20}": ("Allowable stress at 20 °C", "MPa"),
               "S_T": ("Allowable stress at the design temperature", "MPa"), "T_{d,max}": ("Highest discharge temperature", "°C"),
               r"\Delta T_d": ("Design temperature margin", "K"), "T_{des}": ("Maximum design temperature", "°C"),
               "T_{s,min}": ("Lowest suction temperature", "°C"), "T_{amb}": ("Minimum ambient", "°C"), "T_{bd}": ("Autorefrigeration temperature", "°C"),
               "T_1": ("Gas temperature at the start of the blowdown", "°C"), "P_1": ("Blowdown start pressure", "bara"),
               "P_2": ("Blowdown end pressure", "bara"), "MDMT": ("Minimum design metal temperature", "°C"), "T_{CV}": ("Charpy (rating) temperature", "°C"),
               r"\Delta p": ("Relief margin over the highest discharge", "bar"), "T_{low}": ("Lowest metal temperature in service or blowdown", "°C"),
               "S_u": ("Tensile strength at the metal temperature", "MPa"), "S_y": ("Yield strength at the metal temperature", "MPa"),
               "S_{20}/S_T": ("Allowable-stress ratio", "-"), "h": ("Specific enthalpy", "J/kg"), "s": ("Specific entropy", "J/(kg K)")})
    checks, inputs = [], []
    add = lambda check, criterion, value, status, note="", ref="API 617": checks.append(
        {"check": check, "criterion": criterion, "value": value, "status": status, "note": note, "reference": ref})
    inp = lambda item, value, unit, source: inputs.append({"item": item, "value": value, "unit": unit, "source": source})
    stated = lambda v: con is not None and v is not None
    g = lambda bara: bara - baro

    # --- pressures -----------------------------------------------------------------------------------------------------
    top = max(rows, key=lambda r: r["P_out_bara"] or 0)
    pd_g = float(g(top["P_out_bara"]))
    where = f"{top['case']}" + (f", {top['section']}" if top.get("section") else "")
    so_g = g(sop["P_bara"])
    if stated(con and con.mawp_barg):
        mawp_g, mawp_src, soft = con.mawp_barg, "datasheet", False
    else:
        mawp_g = g(geo.get("design_pressure_bara") or 1.1 * max(top["P_out_bara"], sop["P_bara"]))
        mawp_src, soft = ("geometry input" if project.geometry.design_pressure_bara else "CentriForge: 1.1 x max(discharge, settle-out)"), True
    margin = max(pdi.relief_margin_pct / 100 * pd_g, pdi.relief_margin_min_bar)
    if stated(con and con.relief_set_barg):
        rv_g, rv_src = con.relief_set_barg, "datasheet"
    else:
        rv_g, rv_src = pd_g + margin, "CentriForge: highest discharge + relief margin"
    inp("Highest discharge pressure", pd_g, "barg", f"{where} ({len(rows)} case / section rows)")
    inp("Settle-out pressure", so_g, "barg", sop["source"])
    inp("MAWP", mawp_g, "barg", mawp_src)
    inp("Relief set pressure", rv_g, "barg", rv_src)
    rec.step("Relief margin", r"\Delta p = \max(m_{rv}\,P_d,\ \Delta p_{min})", {"m_{rv}": pdi.relief_margin_pct / 100, "P_{d}": (pd_g, "barg"),
             r"\Delta p_{min}": (pdi.relief_margin_min_bar, "bar")}, margin, "bar", r"\Delta p")
    if rv_src != "datasheet":
        rec.step("Relief set pressure (assumed)", r"P_{rv} = P_d + \Delta p", {"P_{d}": (pd_g, "barg"), r"\Delta p": (margin, "bar")}, rv_g, "barg", "P_{rv}")
    for lbl, val, ref_note in (("highest discharge pressure", pd_g, where), ("settle-out pressure", so_g, sop["source"]), ("relief set pressure", rv_g, rv_src)):
        ok = mawp_g >= val - 1e-6
        sym = {"highest discharge pressure": "P_{d}", "settle-out pressure": "P_{so}", "relief set pressure": "P_{rv}"}[lbl]
        rec.step(f"MAWP vs {lbl}", rf"P_{{MAWP}} \ge {sym}", {"P_{MAWP}": (mawp_g, "barg"), sym: (val, "barg")}, "met" if ok else "not met")
        st = _st(ok, soft and not (lbl == "relief set pressure" and rv_src == "datasheet"))
        add(f"Casing MAWP vs {lbl}", f"MAWP {mawp_g:.2f} barg ≥ {lbl}", f"{val:.2f} barg", st,
            f"{ref_note}" + ("" if ok else f"; short by {val - mawp_g:.2f} bar"))
    ok_m = mawp_g - pd_g >= margin - 1e-6
    add("Casing MAWP margin over the highest discharge", f"MAWP − P_d ≥ max({pdi.relief_margin_pct:g} %, {pdi.relief_margin_min_bar:g} bar) = {margin:.2f} bar",
        f"{mawp_g - pd_g:.2f} bar", "pass" if ok_m else "attention",
        "Room for the relief valve to sit above the highest operating pressure without lifting in normal operation (API 617 / API 521 practice)"
        if ok_m else "Too little room between the highest discharge pressure and the MAWP for a relief setting that does not simmer")
    if rv_src == "datasheet":
        ok_r = rv_g - pd_g >= margin - 1e-6
        add("Relief set above the highest discharge", f"P_rv − P_d ≥ {margin:.2f} bar", f"{rv_g - pd_g:.2f} bar",
            "pass" if ok_r else ("fail" if rv_g < pd_g else "attention"),
            "The relief valve would lift in normal operation" if rv_g < pd_g else ("" if ok_r else "Small relief margin: valve simmer / seat leakage risk"),
            "API 521 / API 617 practice")

    # --- temperatures ----------------------------------------------------------------------------------------------------
    # the casing geometry (design temperature) is that of casing 1: a multi-casing train compares casing 1's stages
    n_cas = 1 + max((r.get("casing") or 0) for r in rows)
    t_rows = [r for r in rows if r.get("T_out_c") is not None and (r.get("casing") or 0) == 0] or [r for r in rows if r.get("T_out_c") is not None]
    if n_cas > 1:
        rec.warn(f"Train of {n_cas} casings: pressures over the whole train (conservative), temperatures and MDMT of casing 1, the casing the geometry designs")
    hot = max(t_rows, key=lambda r: r["T_out_c"])
    td = hot["T_out_c"]
    hot_where = hot["case"] + (f", {hot['section']}" if hot.get("section") else "")
    if stated(con and con.max_design_temperature_c):
        tdes, tdes_src, tsoft = con.max_design_temperature_c, "datasheet", False
    else:
        tdes = geo.get("design_temperature_c") if geo.get("design_temperature_c") is not None else td + pdi.design_temperature_margin_c
        tdes_src, tsoft = ("geometry input" if project.geometry.design_temperature_c is not None else "CentriForge: highest stage discharge + 15 °C"), True
    inp("Highest discharge temperature", td, "°C", hot_where)
    inp("Max design temperature", tdes, "°C", tdes_src)
    need = td + pdi.design_temperature_margin_c
    rec.step("Required design temperature", r"T_{des} \ge T_{d,max} + \Delta T_d", {"T_{d,max}": (td, "°C"), r"\Delta T_d": (pdi.design_temperature_margin_c, "K")},
             need, "°C", "T_{des}")
    st = "pass" if tdes >= need - 1e-6 else ("attention" if tdes >= td or tsoft else "fail")
    add("Max design temperature vs highest discharge temperature", f"≥ {td:.1f} + {pdi.design_temperature_margin_c:g} = {need:.1f} °C", f"{tdes:.1f} °C", st,
        f"Hottest: {hot_where}" + ("" if st == "pass" else ("; below the discharge temperature" if tdes < td else "; less than the margin")))

    # hydrotest with the allowable-stress ratio of the casing grade
    cas_txt = con.casing_material if con is not None and con.casing_material else ""
    cas_key = find_material(cas_txt) if cas_txt else project.casing_material
    cas_src = "datasheet" if cas_txt else "project casing material"
    inp("Casing material", cas_txt or cas_key, "", cas_src + (f" → {cas_key}" if cas_txt and cas_key else (" (not in the database)" if cas_txt else "")))
    if cas_key:
        a20, aT = allowable_stress(cas_key, 20.0), allowable_stress(cas_key, max(tdes, 20.0))
        ratio = max(1.0, a20["S_mpa"] / aT["S_mpa"])
        rec.step("Allowable stress at 20 °C", r"S_{20} = \min(S_u/3.5,\ S_y/1.5)", {"S_u": (a20["uts_mpa"], "MPa"), "S_y": (a20["yield_mpa"], "MPa")}, a20["S_mpa"], "MPa", "S_{20}",
                 note=f"{cas_key}, {a20['basis']}")
        rec.step("Allowable stress at the design temperature", r"S_T = \min(S_u(T)/3.5,\ S_y(T)/1.5)", {"S_u": (aT["uts_mpa"], "MPa"), "S_y": (aT["yield_mpa"], "MPa"),
                 "T_{des}": (tdes, "°C")}, aT["S_mpa"], "MPa", "S_T", note=f"{cas_key}, {aT['basis']}")
    else:
        ratio = 1.0
    ht_req = pdi.hydrotest_factor * mawp_g * ratio
    rec.step("Required hydrotest pressure", r"P_{ht} = k_{ht}\,P_{MAWP}\,\max(1,\ S_{20}/S_T)", {"k_{ht}": pdi.hydrotest_factor, "P_{MAWP}": (mawp_g, "barg"),
             "S_{20}/S_T": ratio}, ht_req, "barg", "P_{ht}", ui="Hydrotest barg")
    if stated(con and con.hydrotest_barg):
        ok = con.hydrotest_barg >= ht_req * (1 - 1e-3)
        inp("Hydrotest pressure", con.hydrotest_barg, "barg", "datasheet")
        add("Hydrotest pressure", f"≥ {pdi.hydrotest_factor:g} × {mawp_g:.2f} × {ratio:.3f} = {ht_req:.2f} barg", f"{con.hydrotest_barg:.2f} barg", "pass" if ok else "fail",
            f"Allowable-stress ratio S(20 °C)/S({tdes:.0f} °C) = {ratio:.3f} for {cas_key or 'an unknown grade (ratio 1 taken)'}")
    else:
        inp("Hydrotest pressure", ht_req, "barg", "CentriForge: required value")
        add("Hydrotest pressure", f"{pdi.hydrotest_factor:g} × MAWP × S(20 °C)/S(T)", f"{ht_req:.2f} barg (required)", "pass" if cas_key else "attention",
            "Not stated on the datasheet: the required test pressure is shown" + ("" if cas_key else "; casing grade not recognised, ratio 1 taken"))

    # --- MDMT ------------------------------------------------------------------------------------------------------------
    ts_min_r = min((r for r in rows if r.get("T_in_c") is not None), key=lambda r: r["T_in_c"])
    ts_min = ts_min_r["T_in_c"]
    p2 = pdi.blowdown_to_bara or baro
    t1 = pdi.blowdown_start_c if pdi.blowdown_start_c is not None else min([sop["T_c"]] + ([pdi.min_ambient_c] if pdi.min_ambient_c is not None else []))
    gases, seen = [], set()
    for r in rows:
        if r.get("gas") is not None and _gas_key(r["gas"]) not in seen:
            seen.add(_gas_key(r["gas"]))
            gases.append((r, r["gas"]))
    bd = []
    for r, gs in gases:
        th = blowdown_temperature(gs, sop["P_bara"], t1, p2, "isenthalpic")
        ts = blowdown_temperature(gs, sop["P_bara"], t1, p2, "isentropic")
        bd.append({"case": r["case"], "section": r.get("section"), "mw": gs.mw(), "isenthalpic_c": th, "isentropic_c": ts})
    key_bd = "isentropic_c" if pdi.blowdown_model == "isentropic" else "isenthalpic_c"
    vals = [b for b in bd if b[key_bd] is not None]
    worst_bd = min(vals, key=lambda b: b[key_bd]) if vals else None
    if worst_bd:
        rec.step(f"Autorefrigeration ({pdi.blowdown_model})", r"h(T_{bd}, P_2) = h(T_1, P_1)" if pdi.blowdown_model == "isenthalpic" else r"s(T_{bd}, P_2) = s(T_1, P_1)",
                 {"T_1": (t1, "°C"), "P_1": (sop["P_bara"], "bara"), "P_2": (p2, "bara")}, worst_bd[key_bd], "°C", "T_{bd}", ui="Blowdown °C",
                 note=f"Coldest of {len(vals)} gas(es): {worst_bd['case']} (MW {worst_bd['mw']:.2f}); solved on the gas model, vapour branch")
        other = "isentropic_c" if key_bd == "isenthalpic_c" else "isenthalpic_c"
        if worst_bd[other] is not None:
            rec.step("Blowdown, other bound", r"s = \text{const}" if other == "isentropic_c" else r"h = \text{const}", {"T_1": (t1, "°C"), "P_1": (sop["P_bara"], "bara"),
                     "P_2": (p2, "bara")}, worst_bd[other], "°C", "T_{bd}",
                     note="Isentropic: the gas left in the casing, a lower bound the metal does not reach" if other == "isentropic_c"
                     else "Isenthalpic: the gas through the blowdown valve")
    cands = [(ts_min, f"minimum suction temperature ({ts_min_r['case']})")]
    if pdi.min_ambient_c is not None:
        cands.append((pdi.min_ambient_c, "minimum ambient"))
    if worst_bd:
        cands.append((worst_bd[key_bd], f"{pdi.blowdown_model} blowdown from settle-out"))
    gov, gov_what = min(cands, key=lambda c: c[0])
    if stated(con and con.mdmt_c):
        mdmt, mdmt_src, msoft = con.mdmt_c, "datasheet", False
    else:
        mdmt, mdmt_src, msoft = ma.mdmt_c, "material assessment input", True
    inp("Lowest suction temperature", ts_min, "°C", ts_min_r["case"])
    inp("Minimum ambient", pdi.min_ambient_c, "°C", "input" if pdi.min_ambient_c is not None else "not stated")
    inp("Blowdown start", t1, "°C", "input" if pdi.blowdown_start_c is not None else "min(settle-out temperature, minimum ambient)")
    inp("Autorefrigeration temperature", worst_bd[key_bd] if worst_bd else None, "°C",
        f"{pdi.blowdown_model}, {sop['P_bara']:.2f} → {p2:.3f} bara" if worst_bd else "not solved")
    inp("MDMT", mdmt, "°C", mdmt_src)
    rec.step("Governing low temperature", r"T_{low} = \min(T_{s,min},\ T_{amb},\ T_{bd})", {"T_{s,min}": (ts_min, "°C"), "T_{amb}": (pdi.min_ambient_c, "°C"),
             "T_{bd}": (worst_bd[key_bd] if worst_bd else None, "°C")}, gov, "°C", "T_{low}", note=gov_what)
    ok = mdmt <= gov + TOL_C
    add("MDMT vs lowest metal temperature", f"MDMT ≤ min(suction, ambient, blowdown) = {gov:.1f} °C", f"{mdmt:.1f} °C", _st(ok, msoft),
        f"Governed by the {gov_what}" + ("" if pdi.min_ambient_c is not None else "; minimum ambient not stated") +
        (f"; isentropic bound {worst_bd['isentropic_c']:.1f} °C" if worst_bd and worst_bd.get("isentropic_c") is not None and pdi.blowdown_model != "isentropic" else ""),
        "API 617 / API 521 (depressuring)")
    if not worst_bd and gases:
        rec.warn("Blowdown temperature not solved on the vapour branch of the gas model")

    # pressure-part materials rated for the MDMT
    parts = [("Casing", cas_txt or project.casing_material, cas_key, cas_src)]
    for comp, txt in ((con.materials if con is not None else {}) or {}).items():
        if PRESSURE_PARTS.search(comp):
            parts.append((comp, txt, find_material(txt), "datasheet"))
    mats = []
    for i, (comp, txt, key, src) in enumerate(parts):
        if not key:
            mats.append({"component": comp, "material": txt, "key": None, "rating_c": None, "status": "review", "source": src})
            add(f"MDMT rating - {comp}", f"Charpy / rating temperature ≤ MDMT {mdmt:.0f} °C", f"'{txt}' not in the database", "review",
                "Confirm the impact-test temperature from the material certificate", "ASTM grade / ASME impact rules")
            continue
        r_c = mdmt_rating(key)
        m = get_material(key)
        okm = r_c <= mdmt + TOL_C
        rec.step(f"MDMT rating, {comp}", r"T_{CV} \le MDMT", {"T_{CV}": (r_c, "°C"), "MDMT": (mdmt, "°C")}, "met" if okm else "not met", "", "", i,
                 note=f"{key}: {m.get('impact_basis', '')}")
        mats.append({"component": comp, "material": txt, "key": key, "rating_c": r_c, "impact_basis": m.get("impact_basis"),
                     "status": "pass" if okm else "fail", "source": src})
        add(f"MDMT rating - {comp}: {key}", f"rated ≤ MDMT {mdmt:.0f} °C (±{TOL_C:g} K)", f"{r_c:.0f} °C", "pass" if okm else "fail",
            m.get("impact_basis", ""), "ASTM grade / ASME impact rules")
    for c in checks:
        if c["status"] == "fail":
            rec.warn(f"{c['check']}: {c['value']} ({c['criterion']})")
    summary = {"n_casings": n_cas, "mawp_barg": mawp_g, "mawp_source": mawp_src, "max_discharge_barg": pd_g, "settle_out_barg": so_g, "relief_barg": rv_g,
               "relief_source": rv_src, "hydrotest_required_barg": ht_req, "hydrotest_barg": con.hydrotest_barg if stated(con and con.hydrotest_barg) else None,
               "stress_ratio": ratio, "max_discharge_c": td, "design_temperature_c": tdes, "design_temperature_source": tdes_src,
               "mdmt_c": mdmt, "mdmt_source": mdmt_src, "governing_low_c": gov, "governing_low": gov_what,
               "blowdown_c": worst_bd[key_bd] if worst_bd else None, "blowdown_isentropic_c": worst_bd["isentropic_c"] if worst_bd else None,
               "casing_material": cas_key}
    summary = {k: (float(v) if isinstance(v, float) else v) for k, v in summary.items()}     # numpy floats -> float
    for x in inputs:
        if isinstance(x["value"], (int, float)) and not isinstance(x["value"], bool):
            x["value"] = float(x["value"])
    return {"summary": summary, "inputs": inputs, "checks": checks, "materials": mats, "blowdown": bd,
            "cases": [{k: v for k, v in r.items() if k != "gas"} for r in rows], "trace": rec}
