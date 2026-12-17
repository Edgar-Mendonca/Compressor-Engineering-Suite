"""Engineering material database, temperature-dependent properties and
screening-level material selection.

Selection here is a *screening* step (temperature range, strength need,
sour-service hardness availability, corrosion notes). Documented service
limits and qualification evidence for the chosen material must be recorded
and checked separately.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from importlib import resources

import numpy as np

from compsuite.core.trace import record

SOUR_PH2S_BAR = 0.003  # ISO 15156-2 sour threshold: 0.3 kPa partial pressure of H2S


@lru_cache(maxsize=1)
def _db() -> dict:
    with resources.files("compsuite.data").joinpath("materials.json").open() as f:
        return json.load(f)


def list_materials(use: str | None = None) -> list[dict]:
    mats = _db()["materials"]
    return [m for m in mats if use is None or use in m["uses"]]


def get_material(key: str) -> dict:
    for m in _db()["materials"]:
        if m["key"] == key:
            return dict(m)
    raise KeyError(f"Material '{key}' not in database. Available: {[m['key'] for m in _db()['materials']]}")


def strength_at(key: str, temp_c: float) -> dict:
    """Yield and tensile strength of the grade at a metal temperature: the grade's own table (typical values in the trend of the
    code yield / tensile tables, interpolated linearly, held flat outside its range) when it has one, else the family derating
    of at_temperature(). Used by the pressure design (allowable-stress ratio of the hydrotest)."""
    m = get_material(key)
    t = m.get("strength_table")
    if t:
        return {"yield_mpa": float(np.interp(temp_c, t["t_c"], t["yield_mpa"])), "uts_mpa": float(np.interp(temp_c, t["t_c"], t["uts_mpa"])),
                "basis": "grade table"}
    a = at_temperature(key, temp_c)
    return {"yield_mpa": a["yield_mpa"], "uts_mpa": a["uts_mpa"], "basis": "family derating"}


def allowable_stress(key: str, temp_c: float) -> dict:
    """Allowable stress of a pressure part, S = min(Su/3.5, Sy/1.5) with the strength at the metal temperature (the margins of the
    ASME VIII Div. 1 class of rules; the same definition as the casing wall in geometry.model)."""
    s = strength_at(key, temp_c)
    return {**s, "S_mpa": min(s["uts_mpa"] / 3.5, s["yield_mpa"] / 1.5), "temperature_c": temp_c}


def iso15156(key: str) -> dict:
    """Sour-service entry of the grade: part, status (acceptable / conditional / qualification / not_covered), hardness limit,
    conditions and screening environmental limits (paraphrased class of rules; confirm in the licensed standard)."""
    m = get_material(key)
    iso = dict(m.get("iso15156") or {"part": None, "status": "not_covered", "max_hrc": m.get("sour_max_hrc"), "conditions": [], "env": {}})
    iso.setdefault("env", {})
    iso.setdefault("conditions", [])
    return iso


def mdmt_rating(key: str) -> float:
    """Lowest metal temperature the grade is rated for: its Charpy impact-test temperature, or the exemption limit of austenitic,
    Ni-base and other grades without a transition."""
    return float(get_material(key)["min_temp_c"])


# Spec text -> key. Each rule: (pattern on the normalised text, key, or a function of the text giving a key / None). The
# earliest mention in the text wins, so "A350 LF2 + Alloy 625 overlay" is LF2. Numbers are matched whole (4340 not in 14340).
def _17_4(t: str) -> str | None:
    if re.search(r"H\s*1150\s*-?\s*D\b|DOUBLE\s*AGE", t):
        return "17-4PH H1150D"
    if re.search(r"\bH\s*(900|925|1025|1075|1100)\b", t):
        return None                                           # other ageing conditions are not in the database
    return "17-4PH H1150"


def _4140(t: str) -> str:
    return "AISI 4140 A668 Cl L <=22 HRC" if re.search(r"A\s*668|22\s*HRC", t) else "AISI 4140 Q&T"


def _516(t: str) -> str | None:
    g = re.search(r"516\D{0,8}?(60|65|70)\b", t)
    return "ASTM A516 Gr.70" if g is None or g.group(1) == "70" else None


def _duplex(t: str) -> str | None:
    return None if re.search(r"SUPER\s*DUPLEX|2507|S32750|S32760|\bF\s*5[35]\b", t) else "22Cr Duplex (F51)"


_RULES: list[tuple[str, object]] = [
    (r"N07718|(?<!\d)(?<!\d\.)718(?![\d])|INCONEL\s*718|\bIN\s*718", "Alloy 718"),
    (r"N06625|(?<!\d)(?<!\d\.)625(?![\d])|INCONEL\s*625|\bIN\s*625", "Alloy 625"),
    (r"17\s*-?\s*4\s*-?\s*PH|\b17\s*-\s*4\b|S17400|TYPE\s*630|1\.4542", _17_4),
    (r"CA\s*-?\s*6\s*NM|J91540|GX4CRNI13-?4", "ASTM A352 CA6NM"),
    (r"\bF\s*-?\s*6\s*NM\b|S41500|13\s*CR\s*-?\s*4\s*NI|1\.4313|X3CRNIMO13-?4", "ASTM A182 F6NM"),
    (r"\bLF\s*-?\s*2\b", "ASTM A350 LF2"),
    (r"\bLF\s*-?\s*3\b", "ASTM A350 LF3"),
    (r"\bLCC\b", "ASTM A352 LCC"),
    (r"\bLCB\b", "ASTM A352 LCB (Mod)"),
    (r"\bWCB\b", "ASTM A216 WCB"),
    (r"\b(?:SA|A)\s*-?\s*516\b|\b516\s*-?\s*(?:GR\.?\s*)?70\b", _516),
    (r"\bF\s*-?\s*22\b|2[.,]25\s*CR|2\s*1/4\s*CR", "ASTM A182 F22"),
    (r"(?<!\d)(?<!\d\.)4340(?!\d)|34CRNIMO6|36CRNIMO4", "AISI 4340 Q&T"),
    (r"(?<!\d)(?<!\d\.)4140(?!\d)|42CRMO4", _4140),
    (r"(?<!\d)(?<!\d\.)2205(?!\d)|S31803|S32205|\bF\s*5[1351]\b|\bF\s*60\b|DUPLEX|1\.4462", _duplex),
    (r"(?<!\d)(?<!\d\.)316L?(?![\d])|S3160[03]", "AISI 316L"),
    (r"(?<!\d)(?<!\d\.)410(?!\d)|S41000|X12CR13|1\.4006", "AISI 410"),
    (r"(?<!\d)(?<!\d\.)420(?!\d)|S42000|X20CR13|1\.4021", "AISI 420"),
    (r"TI\s*-?\s*6\s*AL\s*-?\s*4\s*V|GRADE\s*5\s*TITANIUM|\bTI\s*GR(?:ADE)?\.?\s*5\b", "Ti-6Al-4V"),
    (r"(?<!\d)(?<!\d\.)6082(?!\d)", "AA6082-T6"),
]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").upper().replace("\u2013", "-").replace("\u2014", "-").replace("\u2011", "-")).strip()


def find_materials(text: str) -> list[str]:
    """Every database key mentioned in a spec text, in the order of mention (e.g. "A350 LF2 / A352 LCB / UNS N06625" gives three)."""
    t = _norm(text)
    if not t:
        return []
    hits: list[tuple[int, int, str]] = []
    for order, (pat, key) in enumerate(_RULES):
        for m in re.finditer(pat, t):
            k = key(t[m.start():]) if callable(key) else key
            if k:
                hits.append((m.start(), order, k))
                break
    out: list[str] = []
    for _, _, k in sorted(hits):
        if k not in out:
            out.append(k)
    return out


def find_material(text: str) -> str | None:
    """Database key of the material a spec text names ("AISI 4340", "ASTM A350 LF2", "B637 UNS N07718", "17-4 PH", ...), the first
    one mentioned when the text names several; None when no grade of the database is recognised. An exact key or designation
    matches first."""
    t = _norm(text)
    if not t:
        return None
    for m in _db()["materials"]:
        if t in (_norm(m["key"]), _norm(m.get("designation", ""))):
            return m["key"]
    found = find_materials(text)
    return found[0] if found else None


def at_temperature(key: str, temp_c: float) -> dict:
    """Material properties derated to temperature (linear interpolation)."""
    m = get_material(key)
    db = _db()
    pts = db["temperature_points_c"]
    der = db["derating"][m["family"]]
    fE = float(np.interp(temp_c, pts, der["E"]))
    fy = float(np.interp(temp_c, pts, der["yield"]))
    m["temperature_c"] = temp_c
    m["E_pa"] = m["E_gpa"] * 1e9 * fE
    m["yield_mpa"] = m["yield_mpa"] * fy
    m["uts_mpa"] = m["uts_mpa"] * (0.5 + 0.5 * fy)
    m["endurance_mpa"] = m.get("endurance_mpa") or (0.5 * m["uts_mpa"] if m["uts_mpa"] <= 1400 else 700.0)
    m["shear_modulus_pa"] = m["E_pa"] / (2 * (1 + m["poisson"]))
    m["above_max_temperature"] = temp_c > m["max_temp_c"]
    return m


def screen_materials(use: str, max_temp_c: float, min_temp_c: float, ph2s_bar: float, wet: bool,
                     required_yield_mpa: float | None = None) -> dict:
    sour = ph2s_bar >= SOUR_PH2S_BAR
    rec = record("materials", "Screening by temperature range, strength and sour-service availability",
                 [use, max_temp_c, min_temp_c, ph2s_bar, wet, required_yield_mpa],
                 assumptions=["Typical database values; not specification minimums",
                              f"Sour service when pH2S >= {SOUR_PH2S_BAR * 100:.1f} kPa (ISO 15156-2 threshold)",
                              "Sour hardness limits reduce the usable strength of low-alloy steels"],
                 references=["ISO 15156 / NACE MR0175", "API 617 material requirements"])
    rows = []
    for m in list_materials(use):
        p = at_temperature(m["key"], max_temp_c)
        checks = {
            "max_temperature": max_temp_c <= m["max_temp_c"],
            "min_temperature": min_temp_c >= m["min_temp_c"],
            "sour_hardness_defined": (not sour) or m.get("sour_max_hrc") is not None,
        }
        usable_yield = p["yield_mpa"]
        if sour and m["family"] in ("low_alloy", "carbon_steel"):
            usable_yield = min(usable_yield, 550.0 * (p["yield_mpa"] / m["yield_mpa"]))
        if required_yield_mpa:
            checks["strength"] = usable_yield >= required_yield_mpa
        score = usable_yield / (required_yield_mpa or usable_yield)
        rows.append({"key": m["key"], "family": m["family"], "usable_yield_mpa": usable_yield,
                     "strength_to_weight": usable_yield * 1e6 / p["density_kg_m3"] / 1e3,
                     "checks": checks, "suitable": all(checks.values()), "score": score,
                     "sour_note": m["sour_note"], "corrosion": m["corrosion"]})
    rows.sort(key=lambda r: (not r["suitable"], -r["score"]))
    rec.sym(**{"p_{H_2S}": ("H2S partial pressure", "bar"), "p_{sour}": ("Sour-service threshold", "bar"), "S_y": ("Yield strength at room temperature", "MPa"),
               "S_y(T)": ("Yield strength at the hottest temperature", "MPa"), "f_y(T)": ("Yield derating factor at temperature", "-"),
               "S_{y,use}": ("Usable yield strength", "MPa"), "T_{max}": ("Highest metal temperature", "°C")})
    rec.step("Sour service", r"p_{H_2S} \ge p_{sour}", {"p_{H_2S}": (ph2s_bar, "bar"), "p_{sour}": (SOUR_PH2S_BAR, "bar")}, "yes" if sour else "no")
    for i, r in enumerate(rows):
        m = get_material(r["key"])
        cap = sour and m["family"] in ("low_alloy", "carbon_steel")
        fy = at_temperature(r["key"], max_temp_c)["yield_mpa"] / m["yield_mpa"]
        f = r"S_{y,use} = \min\big(S_y(T),\ 550\ \mathrm{MPa}\,f_y(T)\big),\quad S_y(T) = f_y(T)\,S_y" if cap else r"S_{y,use} = S_y(T) = f_y(T)\,S_y"
        rec.step(f"Usable yield of {r['key']}", f, {"S_y": (m["yield_mpa"], "MPa"), "f_y(T)": fy, "T_{max}": (max_temp_c, "°C")},
                 r["usable_yield_mpa"], "MPa", "S_{y,use}", i, note="Derating factor interpolated in the table for the material family"
                 + ("; sour-service hardness limit caps the strength" if cap else ""))
    if wet:
        rec.warn("Wet service: confirm corrosion rates and allowances in the project material records")
    return {"use": use, "sour": sour, "candidates": rows, "trace": rec}
