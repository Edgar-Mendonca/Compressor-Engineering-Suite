"""Performance datasheet in the CentriForge layout (not the API form): a standard line set grouped as
conditions / performance / machine, plus custom lines; columns = specified (case book), CentriForge (run-all result) and
up to four vendors. Values are kept in SI; the US view converts with the factors below."""

from __future__ import annotations

import math

from compsuite.casebook.runall import COMPARE
from compsuite.core.model import Project

# unit SI -> (unit US, factor, offset): us = si * factor + offset
US = {"bara": ("psia", 14.5038, 0.0), "°C": ("°F", 1.8, 32.0), "kg/h": ("lb/h", 2.20462, 0.0), "kJ/kg": ("ft·lbf/lb", 334.553, 0.0),
      "kW": ("hp", 1.34102, 0.0), "Am³/h": ("ACFM", 0.588578, 0.0), "mm": ("in", 1 / 25.4, 0.0), "m/s": ("ft/s", 3.28084, 0.0)}

# key, group, label, SI unit, source: ("spec", field) from the case book / ("ours", key) from the run / ("machine", key)
LINES = [
    ("mw", "Operating conditions", "Molecular weight", "kg/kmol", "spec", "mw"),
    ("k1", "Operating conditions", "Isentropic exponent cp/cv at suction", "", "spec", "k1"),
    ("z1", "Operating conditions", "Compressibility at suction", "", "spec", "z1"),
    ("suction_bara", "Operating conditions", "Suction pressure", "bara", "spec", "suction_bara"),
    ("suction_c", "Operating conditions", "Suction temperature", "°C", "spec", "suction_c"),
    ("discharge_bara", "Operating conditions", "Discharge pressure", "bara", "spec", "discharge_req_bara"),
    ("mass_flow_kg_h", "Operating conditions", "Mass flow", "kg/h", "ours", "mass_flow_kg_h"),
    ("q_am3_h", "Operating conditions", "Inlet volume flow", "Am³/h", "ours", "q_am3_h"),
    ("speed_rpm", "Performance", "Speed", "rpm", "ours", "speed_rpm"),
    ("speed_pct", "Performance", "Speed, % of design", "%", "ours", "speed_pct"),
    ("head_kj_kg", "Performance", "Polytropic head", "kJ/kg", "ours", "head_kj_kg"),
    ("eta_p_pct", "Performance", "Polytropic efficiency", "%", "ours", "eta_p_pct"),
    ("power_kw", "Performance", "Gas power (with internal leakage and seals)", "kW", "ours", "gas_power_total_kw"),
    ("discharge_c", "Performance", "Discharge temperature", "°C", "ours", "discharge_c"),
    ("discharge_out_bara", "Performance", "Discharge pressure reached", "bara", "ours", "discharge_bara"),
    ("surge_flow_am3_h", "Performance", "Surge flow at this speed", "Am³/h", "ours", "surge_flow_am3_h"),
    ("turndown_pct", "Performance", "Turndown to surge", "%", "ours", "turndown_pct"),
    ("recycle_kg_h", "Performance", "Recycle flow", "kg/h", "ours", "recycle_kg_h"),
    ("stages", "Machine", "Impellers", "", "machine", "stages"),
    ("impeller_diameter_mm", "Machine", "Impeller diameter", "mm", "machine", "impeller_diameter_mm"),
    ("tip_speed_m_s", "Machine", "Tip speed at design speed", "m/s", "machine", "tip_speed_m_s"),
    ("design_speed_rpm", "Machine", "Design speed", "rpm", "machine", "speed_rpm"),
]
_VENDOR_KEY = {"power_kw": "power_kw", "head_kj_kg": "head_kj_kg", "eta_p_pct": "eta_p_pct", "speed_rpm": "speed_rpm",
               "surge_flow_am3_h": "surge_flow_m3_h", "turndown_pct": "turndown_pct", "mass_flow_kg_h": "mass_flow_kg_h",
               "recycle_kg_h": "recycle_flow_kg_h"}
EXPECTED = ("speed_rpm", "head_kj_kg", "eta_p_pct", "power_kw", "discharge_c")   # lines every vendor should fill
_LIMITS = {ok: (kind, lim) for _vk, ok, _l, _u, kind, lim in COMPARE}


def key(bundle: str, section: str, case: str, line: str) -> str:
    return f"{bundle}|{section}|{case}|{line}"


def num(v) -> float | None:
    try:
        x = float(str(v).replace(",", "").strip())
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def build(project: Project, run: dict, bi: int = 0, si: int = 0, case: str | None = None) -> dict:
    """The datasheet for one bundle / section / case: lines with specified, ours and vendor values, plus checks."""
    ds = project.datasheet
    sec = next((s for s in run["sections"] if s["bundle_index"] == bi and s["section_index"] == si), None)
    if sec is None or not sec["cases"]:
        raise ValueError("No result for this bundle / section: run all cases first")
    r = next((c for c in sec["cases"] if c["case"] == case), sec["cases"][0])
    m = sec.get("machine", {})
    nv = max(len(ds.vendors), 1 if any(r["vendor"].values()) else 0)
    vendors = (ds.vendors + [f"Vendor {i + 1}" for i in range(len(ds.vendors), nv)])[:4]
    lines, checks = [], []
    for k, grp, label, unit, src, f in LINES:
        if k in ds.hidden:
            continue
        spec = r.get(f"{f}_datasheet" if f in ("mw", "k1", "z1") else f) if src == "spec" else None   # as stated on the client datasheet
        ours = r.get(f) if src in ("spec", "ours") else m.get(f)                                       # of the case's own gas
        vals = list(ds.values.get(key(sec["bundle"], sec["section"], r["case"], k), []))
        vals += [None] * (len(vendors) - len(vals))
        if vendors and vals[0] in (None, "") and k in _VENDOR_KEY and r["vendor"].get(_VENDOR_KEY[k]) is not None:
            vals[0] = f"{r['vendor'][_VENDOR_KEY[k]]:g}"        # first vendor column falls back to the vendor data on the client datasheet
        lines.append({"key": k, "group": grp, "label": label, "unit": unit, "us": US.get(unit), "specified": spec, "ours": ours,
                      "vendors": vals[:len(vendors)], "custom": False})
        if k in _LIMITS and ours is not None:
            kind, lim = _LIMITS[k]
            for name, v in zip(vendors, vals):
                x = num(v)
                if x is None:
                    continue
                d = (ours - x) / x * 100 if kind == "pct" and x else ours - x
                if abs(d) > lim:
                    checks.append({"status": "attention", "line": label, "vendor": name,
                                   "text": f"{label}: {name} {x:g} {unit}, CentriForge {ours:.4g} ({d:+.1f} {'%' if kind == 'pct' else 'points'}, limit ±{lim:g})"})
    for c in ds.custom:
        k = c.key or c.label
        vals = list(ds.values.get(key(sec["bundle"], sec["section"], r["case"], k), [])) + [None] * len(vendors)
        lines.append({"key": k, "group": c.group or "Additional", "label": c.label, "unit": c.unit, "us": US.get(c.unit), "specified": None,
                      "ours": None, "vendors": vals[:len(vendors)], "custom": True})
    req = r.get("discharge_req_bara")
    for name, v in zip(vendors, next((ln["vendors"] for ln in lines if ln["key"] == "discharge_out_bara"), [])):
        x = num(v)
        if x is not None and req and x < req * 0.995:
            checks.append({"status": "fail", "line": "Discharge pressure reached", "vendor": name, "text": f"{name} reaches {x:g} bara, below the required {req:g} bara"})
    for name, j in zip(vendors, range(len(vendors))):
        blank = [ln["label"] for ln in lines if ln["key"] in EXPECTED and (ln["vendors"][j] in (None, ""))]
        if blank:
            checks.append({"status": "review", "line": "", "vendor": name, "text": f"{name}: no value for {', '.join(blank)}"})
    if r.get("mw_datasheet") and r.get("mw") and abs(r["mw"] - r["mw_datasheet"]) / r["mw_datasheet"] > 0.01:
        checks.append({"status": "attention", "line": "Molecular weight", "vendor": "",
                       "text": f"MW from the composition {r['mw']:.2f} differs from the datasheet {r['mw_datasheet']:.2f}"})
    if not r["feasible"]:
        checks.append({"status": "fail", "line": "", "vendor": "CentriForge", "text": "; ".join(r["notes"]) or "Case not feasible on this machine"})
    return {"bundle": sec["bundle"], "section": sec["section"], "case": r["case"], "cases": [c["case"] for c in sec["cases"]],
            "vendors": vendors, "units": ds.units, "lines": lines, "checks": checks, "machine_from": m.get("design_case")}


def show(v, unit: str, units: str) -> str:
    """Value as text in the chosen unit system."""
    x = num(v) if not isinstance(v, (int, float)) else float(v)
    if x is None:
        return "" if v in (None, "") else str(v)
    if units == "US" and unit in US:
        _u, f, o = US[unit]
        x = x * f + o
    a = abs(x)
    if unit in ("", "rpm") and float(x).is_integer():
        return f"{x:,.0f}"
    return f"{x:,.0f}" if a >= 1000 else f"{x:.1f}" if a >= 100 else f"{x:.2f}" if a >= 1 else f"{x:.3f}"


def unit_label(unit: str, units: str) -> str:
    return US[unit][0] if units == "US" and unit in US else unit
