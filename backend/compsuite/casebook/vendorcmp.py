"""CentriForge against the vendor, per case and section of every bundle (0.7.5).

Each quantity the datasheet states for a case is set against our result for the same case on the bundle machine, as a deviation
(per cent of the vendor value, kelvin, or points) and a status against a stated tolerance. The tolerances are defined once
(TOLERANCES), with their basis, and can be changed per project (ProjectTargets.vendor_tolerances).

Basis of the default tolerances (our reading, in our own words):
  * Power and head: API 617 holds the vendor at the normal operating point to a power of no more than 104 % of the stated value
    and to a head within a few per cent of it (the variable-speed form of the tolerance). Two independent predictions of the same
    point should agree to that band: power ±4 %, head ±5 %.
  * Speed: the head of a stage goes with the square of the tip speed, so ±5 % head is about ±2.5 % speed: ±3 %.
  * Efficiency: ±3 points - the scatter of generic stage-efficiency correlations against vendor test-based curves.
  * Discharge temperature: ±5 K - what a ±3 point efficiency difference does to the temperature rise of a typical section.
  * Flows the process fixes (net mass flow): ±2 %, a check of the flow conversion (standard flow, MW, dry basis).
    Machine flows (inlet volume, machine mass flow, surge flow) depend on the surge line: ±5 % / ±5 % / ±10 %.
  * Recycle: ±15 % of the vendor recycle - the recycle is a difference of two flows, so it magnifies the error of either.
  * Turndown: ±5 points.  Critical speeds: ±10 % (the spread of API 684 Level 1 lateral models with estimated bearing and
    seal coefficients).  MCS and trip speed: ±2 % (both are set from the rated speed by a stated percentage).
These are comparison limits that make a difference worth asking the vendor about - not acceptance criteria.
"""

from __future__ import annotations

import math

from compsuite.casebook.convert import to_c

# key, label, unit, kind ("pct" = per cent of the vendor value, "K" = kelvin, "pts" = points), default tolerance, basis
TOLERANCES: list[tuple[str, str, str, str, float, str]] = [
    ("inlet_flow", "Inlet volume flow (machine)", "Am³/h", "pct", 5.0, "follows the machine flow incl. recycle"),
    ("net_mass_flow", "Net mass flow", "kg/h", "pct", 2.0, "fixed by the process: checks the flow conversion"),
    ("machine_mass_flow", "Machine mass flow incl. recycle", "kg/h", "pct", 5.0, "net flow + recycle"),
    ("recycle", "Anti-surge recycle", "kg/h", "pct", 15.0, "difference of two flows: magnifies their errors"),
    ("head", "Polytropic head", "kJ/kg", "pct", 5.0, "API 617 head band at the normal point"),
    ("eta_p", "Polytropic efficiency", "%", "pts", 3.0, "scatter of generic stage-efficiency correlations"),
    ("gas_power", "Gas power (with internal leakage and seals)", "kW", "pct", 4.0, "API 617 power tolerance (104 %)"),
    ("shaft_power", "Train power at the coupling (vs vendor train BHP)", "kW", "pct", 4.0, "API 617 power tolerance (104 %)"),
    ("driver_power", "Power at the driver (train + gear)", "kW", "pct", 4.0, "API 617 power tolerance; the vendor's commercial tolerance taken out"),
    ("discharge_t", "Discharge temperature", "°C", "K", 5.0, "a ±3 point efficiency difference on a typical section"),
    ("speed", "Speed (bundle)", "rpm", "pct", 3.0, "head ~ speed²: ±5 % head ≈ ±2.5 % speed"),
    ("surge_flow", "Surge flow", "Am³/h", "pct", 10.0, "generic stage curves, anchored where the vendor gives surge points"),
    ("turndown", "Turndown", "%", "pts", 5.0, "follows the surge flow"),
    ("critical", "Lateral critical speed", "rpm", "pct", 10.0, "spread of API 684 Level 1 models"),
    ("mcs", "Maximum continuous speed", "rpm", "pct", 2.0, "set from the rated speed by a percentage"),
    ("trip", "Trip speed", "rpm", "pct", 2.0, "set from the rated speed by a percentage"),
]
BY_KEY = {t[0]: t for t in TOLERANCES}


def tolerances(project) -> dict[str, float]:
    over = getattr(getattr(project, "targets", None), "vendor_tolerances", None) or {}
    return {k: float(over.get(k, t[4])) if (over.get(k) or 0) > 0 else t[4] for k, t in BY_KEY.items()}


def _f(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def item(key: str, ours, vendor, tol: dict, source: str = "vendor") -> dict | None:
    """One comparison: deviation (ours - vendor) and status (pass within the tolerance, attention beyond, review = no result)."""
    _, label, unit, kind, _, basis = BY_KEY[key]
    v, o = _f(vendor), _f(ours)
    if v is None:
        return None
    lim = tol[key]
    d = None if o is None else ((o - v) / v * 100 if kind == "pct" and v else (o - v if kind != "pct" else None))
    du = {"pct": "%", "K": "K", "pts": "points"}[kind]
    st = "review" if d is None else ("pass" if abs(d) <= lim + 1e-9 else "attention")
    return {"key": key, "item": label, "unit": unit, "ours": o, "vendor": v, "diff": d, "diff_unit": du, "limit": lim, "status": st,
            "ratio": None if d is None else abs(d) / lim, "basis": basis, "source": source}


def section_items(r: dict, s, tol: dict) -> list[dict]:
    """The per-section quantities of one case: r = runall row, s = the SectionCase (vendor values and datasheet lines)."""
    v = s.vendor or {}
    rc_v = _f(v.get("recycle_flow_kg_h"))
    mv = _f(v.get("mass_flow_kg_h"))
    out = [item("inlet_flow", r.get("q_am3_h"), s.inlet_flow_am3_h, tol, "datasheet"),
           item("net_mass_flow", r.get("net_flow_kg_h"), (mv - (rc_v or 0)) if mv else None, tol),
           item("machine_mass_flow", r.get("mass_flow_kg_h"), mv, tol),
           item("recycle", r.get("recycle_kg_h"), rc_v, tol),
           item("head", r.get("head_kj_kg"), v.get("head_kj_kg"), tol),
           item("eta_p", r.get("eta_p_pct"), v.get("eta_p_pct"), tol),
           item("gas_power", r["gas_power_total_kw"] if "gas_power_total_kw" in r else r.get("gas_power_kw"), v.get("power_kw"), tol),
           item("discharge_t", r.get("discharge_c"), to_c(s.discharge_temperature, s.temperature_unit), tol, "datasheet"),
           item("surge_flow", r.get("surge_flow_am3_h"), v.get("surge_flow_m3_h"), tol),
           item("turndown", r.get("turndown_pct"), v.get("turndown_pct"), tol)]
    out = [x for x in out if x]
    # no recycle stated in a case although the vendor states it elsewhere: the vendor runs this case without recycle
    if rc_v is None and mv and (r.get("recycle_kg_h") or 0) > 0.01 * mv:
        out.append({"key": "recycle", "item": BY_KEY["recycle"][1], "unit": "kg/h", "ours": r["recycle_kg_h"], "vendor": 0.0, "diff": None,
                    "diff_unit": "%", "limit": tol["recycle"], "status": "attention", "ratio": None, "basis": "the vendor states no recycle for this case",
                    "source": "vendor"})
    return out


def vendor_driver_power(vendor: dict) -> tuple[float | None, str]:
    """The vendor's power at the driver without its commercial power tolerance, and how it was found. A vendor that states the
    train BHP (T), the power with its tolerance (T x 1.04) and the power at the driver (T x 1.04 + gear losses) gives the gear
    losses as the last two's difference: like for like with ours is T + (driver - tolerance power)."""
    d, t, tp = (_f(vendor.get(k)) for k in ("driver_power_kw", "train_power_kw", "tolerance_power_kw"))
    if d is None:
        return None, ""
    if t is not None and tp is not None and tp >= t and d >= tp:
        return t + (d - tp), (f"vendor train BHP {t:,.0f} + its external (gear) losses {d - tp:,.0f} kW (power at the driver {d:,.0f} less the "
                              f"power with its tolerance {tp:,.0f}); the commercial tolerance x{tp / t:.3f} is a margin, not a loss")
    return d, "the vendor's power at the driver as stated (any commercial tolerance in it is not taken out)"


def bundle_case_items(bc: dict, vendor: dict, tol: dict) -> list[dict]:
    """Per case of a bundle (one shaft): speed; our train power at the coupling (gas power of the sections + leakage compressed
    again + seal and bearing losses, casebook.trainpower) against the vendor's train BHP, which holds the same losses; and our
    power at the driver (+ gear losses) against the vendor's power at the driver without its commercial tolerance."""
    out = [item("speed", bc.get("speed_rpm"), vendor.get("speed_rpm"), tol),
           item("shaft_power", bc.get("power_kw"), vendor.get("train_power_kw"), tol)]
    vd, how = vendor_driver_power(vendor)
    x = item("driver_power", bc.get("driver_power_kw"), vd, tol)
    if x:
        x["basis"] = how
    return [y for y in out + [x] if y]


def rotor_items(con, rated_rpm: float | None, db, tol: dict, criticals_rpm: list[float] | None = None) -> list[dict]:
    """Vendor MCS / trip speed against ours (rated speed x the design-basis percentages) and the vendor's critical speeds against
    our lateral criticals (nearest one). A vendor critical more than 3 tolerances from any of ours is not matched ("review"): it
    may be a mode we do not compute (torsional, a support mode) or a value of another bundle."""
    out = []
    if rated_rpm:
        for k, v, pct in (("mcs", con.mcs_rpm, db.max_continuous_speed_pct), ("trip", con.trip_rpm, db.trip_speed_pct)):
            x = item(k, rated_rpm * pct / 100, v, tol)
            if x:
                x["basis"] = f"ours = rated {rated_rpm:,.0f} rpm x {pct:g} % (design basis)"
                out.append(x)
    ours = sorted({round(c, -1) for c in (criticals_rpm or []) if c})
    for v in (con.critical_speeds_rpm if criticals_rpm is not None else []):
        near = min(ours, key=lambda c: abs(c - v)) if ours else None
        x = item("critical", near, v, tol)
        if x and x["diff"] is not None and abs(x["diff"]) > 3 * tol["critical"]:
            x.update(status="review", basis="no lateral critical of ours near it: a torsional or support mode, or another bundle's value?")
        out.append(x)
    return out


def summarise(items: list[dict]) -> dict:
    """Counts, the worst deviation (largest deviation / tolerance) overall and per quantity."""
    done = [x for x in items if x["status"] in ("pass", "attention") and x.get("ratio") is not None]
    by = {}
    for x in items:
        q = by.setdefault(x["key"], {"key": x["key"], "item": x["item"], "n": 0, "within": 0, "worst": None, "mean_abs": None, "_d": []})
        q["n"] += 1
        q["within"] += x["status"] == "pass"
        if x.get("ratio") is not None:
            q["_d"].append(abs(x["diff"]))
            if q["worst"] is None or x["ratio"] > q["worst"]["ratio"]:
                q["worst"] = {k: x.get(k) for k in ("case", "section", "bundle", "diff", "diff_unit", "ratio", "limit")}
    for q in by.values():
        d = q.pop("_d")
        q["mean_abs"] = sum(d) / len(d) if d else None
    worst = max(done, key=lambda x: x["ratio"], default=None)
    return {"compared": len(items), "within": sum(x["status"] == "pass" for x in items),
            "attention": sum(x["status"] == "attention" for x in items), "review": sum(x["status"] == "review" for x in items),
            "worst": {k: worst.get(k) for k in ("item", "case", "section", "bundle", "diff", "diff_unit", "limit", "ratio")} if worst else None,
            "by_quantity": [by[k] for k in BY_KEY if k in by]}
