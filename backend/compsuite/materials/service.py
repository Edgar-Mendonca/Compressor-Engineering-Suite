"""Sour-service determination and the ISO 15156 check of every wetted material (0.7.5).

Sour when the H2S partial pressure reaches 0.3 kPa (0.05 psia), the threshold of the ISO 15156-2 / NACE MR0175 class of rules,
taken as the highest over every case and section (H2S fraction x discharge pressure of the section), the settle-out gas, and
the H2S content the datasheet states for material selection at the highest pressure.

When sour, each wetted material (the datasheet's construction materials when stated, else the app's own casing, impeller and
shaft materials) is checked against its database entry: status (acceptable / conditional / qualification / not covered), the
hardness limit, the screening environmental limits (pH2S, in-situ pH, temperature, elemental sulfur), the impeller yield limit
of carbon and low-alloy steels, and a chloride + temperature + H2S note for stainless grades. The environmental limits are
illustrative screening values: confirm them against the licensed ISO 15156-3 tables. They govern in wet service only (sulfide
stress cracking needs liquid water); with every location dry the note says so.
"""

from __future__ import annotations

import re

from compsuite.core.trace import record
from compsuite.materials.database import SOUR_PH2S_BAR, find_materials, get_material, iso15156

STAINLESS = ("martensitic_ss", "ph_ss", "austenitic_ss", "duplex_ss")
NOT_WETTED = re.compile(r"bolt|stud|nut|bearing|pad|babbitt|coupling|collar|key|lube|oil|base ?plate|skid", re.I)


def _wetted(con, project) -> list[tuple[str, str, str]]:
    """(component, material text, source) of the wetted parts."""
    out = []
    if con is not None:
        for comp, txt in (("Casing", con.casing_material), ("Impellers", con.impeller_material), ("Shaft", con.shaft_material),
                          ("Diaphragms", con.diaphragm_material), ("Balance piston", con.balance_piston_material)):
            if txt:
                out.append((comp, txt, "datasheet"))
        for comp, txt in (con.materials or {}).items():
            if txt and not NOT_WETTED.search(comp):
                out.append((comp, txt, "datasheet"))
    have = {c for c, _, _ in out}
    for comp, key in (("Casing", project.casing_material), ("Impellers", project.shaft.impeller_material), ("Shaft", project.shaft.material)):
        if comp not in have:
            out.append((comp, key, "CentriForge design material"))
    return out


def sour_service(project, rows: list[dict], sop: dict, con=None, ma_res: dict | None = None) -> dict:
    ma = project.material_assessment
    rec = record("materials.sour", "Sour-service determination and ISO 15156 status of every wetted material", [len(rows)],
                 assumptions=[f"Sour when pH2S >= {SOUR_PH2S_BAR * 100:.1f} kPa (0.05 psia), the highest over every case, section and settle-out",
                              "pH2S = H2S mole fraction x discharge pressure of the section (the highest pressure the gas sees there)",
                              "Wetted materials: datasheet construction materials when stated, else the app's casing, impeller and shaft materials",
                              "ISO 15156 status, hardness limits and screening environmental limits from the material database (paraphrased "
                              "class of rules; confirm against the licensed standard and the vendor's qualification)",
                              "Environmental limits govern in wet service only (liquid water from the material assessment)"],
                 references=["ISO 15156-1/2/3 (NACE MR0175)", "API 617 materials"])
    rec.sym(**{"y_{H_2S}": ("H2S mole fraction", "-"), "P": ("Pressure", "bara"), "p_{H_2S}": ("H2S partial pressure", "kPa"),
               "p_{sour}": ("Sour threshold", "kPa")})
    pts = []
    for r in rows:
        if r.get("gas") is not None:
            y = r["gas"].composition.get("H2S", 0.0)
            pts.append({"where": r["case"] + (f", {r['section']}" if r.get("section") else ""), "y": y, "P_bara": r["P_out_bara"],
                        "ph2s_kpa": y * r["P_out_bara"] * 100, "source": "gas analysis"})
    sg = sop.get("gas")
    if sg is not None:
        y = sg.composition.get("H2S", 0.0)
        pts.append({"where": "Settle-out", "y": y, "P_bara": sop["P_bara"], "ph2s_kpa": y * sop["P_bara"] * 100, "source": sop["source"]})
    if con is not None and con.h2s_mol_pct is not None:
        pmax = max(r["P_out_bara"] for r in rows)
        pts.append({"where": "Datasheet H2S for material selection at the highest pressure", "y": con.h2s_mol_pct / 100, "P_bara": pmax,
                    "ph2s_kpa": con.h2s_mol_pct / 100 * pmax * 100, "source": "datasheet"})
    worst = max(pts, key=lambda p: p["ph2s_kpa"]) if pts else {"where": "-", "y": 0.0, "P_bara": 0.0, "ph2s_kpa": 0.0, "source": "-"}
    thr = SOUR_PH2S_BAR * 100
    sour = worst["ph2s_kpa"] >= thr
    rec.step("Highest H2S partial pressure", r"p_{H_2S} = y_{H_2S}\,P", {"y_{H_2S}": worst["y"], "P": (worst["P_bara"], "bara")}, worst["ph2s_kpa"], "kPa",
             "p_{H_2S}", note=f"{worst['where']} (of {len(pts)} points)", ui="pH₂S kPa")
    rec.step("Sour service", r"p_{H_2S} \ge p_{sour}", {"p_{H_2S}": (worst["ph2s_kpa"], "kPa"), "p_{sour}": (thr, "kPa")}, "sour" if sour else "not sour")
    checks = []
    add = lambda check, criterion, value, status, note="", ref="ISO 15156 (NACE MR0175)": checks.append(
        {"check": check, "criterion": criterion, "value": value, "status": status, "note": note, "reference": ref})
    add("Sour-service determination", f"pH₂S ≥ {thr:.1f} kPa (0.05 psia)", f"{worst['ph2s_kpa']:.3g} kPa", "attention" if sour else "pass",
        f"{'Sour' if sour else 'Not sour'}: highest at {worst['where']} ({worst['y'] * 100:.3g} mol % at {worst['P_bara']:.1f} bara)"
        + ("; ISO 15156 material requirements apply" if sour else ""))
    flag = None if con is None else con.sour_service
    if flag is not None:
        agree = bool(flag) == sour
        add("Datasheet sour-service flag", "Agrees with the H₂S partial pressure", "sour" if flag else "not sour", "pass" if agree else "attention",
            "Agrees" if agree else f"Datasheet says {'sour' if flag else 'not sour'}, the gas gives {worst['ph2s_kpa']:.3g} kPa "
            f"({'above' if sour else 'below'} {thr:.1f} kPa): confirm the material basis")

    cond = (ma_res or {}).get("conditions") or []
    wet = any(c.get("wet") for c in cond if not c.get("sop"))
    min_ph = min((c["ph"] for c in cond if c.get("wet") and not c.get("sop")), default=None)
    tmax = max((r["T_out_c"] for r in rows if r.get("T_out_c") is not None), default=None)
    c_ = ma.contaminants
    chl = next((v for v in ((con.chlorides_ppm if con is not None else None), ma.chloride_ppm, c_.chloride_entrainment_ppmv, c_.chloride_saturation_ppmv)
                if v is not None), None)
    sulfur = (c_.o2_ingress_ppmv or 0) > 0 and sour
    mats = []
    for comp, txt, src in _wetted(con, project):
        keys = find_materials(txt) if src == "datasheet" else [txt]
        if not keys:
            mats.append({"component": comp, "material": txt, "key": None, "status": "review", "source": src, "notes": ["Not in the database"]})
            if sour:
                add(f"ISO 15156 - {comp}", "Listed material within its conditions", f"'{txt}' not in the database", "review",
                    "Confirm the ISO 15156 status, hardness and qualification from the vendor's material records")
            continue
        for key in keys:
            m, iso = get_material(key), iso15156(key)
            notes, st = [], "pass"
            if not sour:
                notes.append("Not sour: ISO 15156 not mandatory")
            else:
                stat = iso["status"]
                notes += list(iso["conditions"])
                if stat == "qualification":
                    st = "attention"
                elif stat == "not_covered":
                    st = "review"
                elif stat not in ("acceptable", "conditional"):
                    st = "fail"
                th, hmax = m.get("typical_hrc"), iso.get("max_hrc")
                if th is not None and hmax is not None and th > hmax:
                    st = "attention" if st == "pass" else st
                    notes.insert(0, f"Database condition is about {th} HRC, above the {hmax} HRC limit: specify and certify the ≤ {hmax} HRC condition")
                elif hmax is not None:
                    notes.insert(0, f"Hardness ≤ {hmax} HRC to be certified")
                ylim = iso.get("impeller_max_yield_mpa")
                if ylim and "impeller" in comp.lower():
                    ok = m["yield_mpa"] <= ylim
                    notes.insert(0, f"Impeller yield {m['yield_mpa']:.0f} MPa {'≤' if ok else '>'} {ylim:.0f} MPa (carbon / low-alloy impeller limit)")
                    st = st if ok else "fail"
                env = iso.get("env") or {}
                if env and wet:
                    if env.get("max_ph2s_kpa") is not None and worst["ph2s_kpa"] > env["max_ph2s_kpa"]:
                        st = "fail"
                        notes.insert(0, f"pH₂S {worst['ph2s_kpa']:.3g} kPa above the {env['max_ph2s_kpa']:g} kPa screening limit")
                    if env.get("min_ph") is not None and min_ph is not None and min_ph < env["min_ph"]:
                        st = "fail"
                        notes.insert(0, f"In-situ pH {min_ph:.2f} below the {env['min_ph']:g} screening limit")
                    if env.get("max_temp_c") is not None and tmax is not None and tmax > env["max_temp_c"]:
                        st = "fail"
                        notes.insert(0, f"Temperature {tmax:.0f} °C above the {env['max_temp_c']:g} °C screening limit")
                    if env.get("sulfur") is False and sulfur:
                        st = "fail"
                        notes.insert(0, "O₂ with H₂S: elemental sulfur risk, outside the listed environment")
                elif env and not wet:
                    notes.append("Dry at every location: the environmental limits do not govern (confirm for upsets and settle-out)")
                if m["family"] in STAINLESS:
                    if chl is None:
                        notes.append("Chlorides not stated: chloride + temperature + H₂S limits of the stainless grade to be confirmed")
                        st = "attention" if st == "pass" and wet else st
                    elif chl > 0:
                        notes.append(f"Chlorides {chl:g} ppm with H₂S up to {tmax or 0:.0f} °C: pitting / stress-corrosion cracking of the stainless "
                                     "grade; confirm the chloride and temperature limits of its ISO 15156-3 row")
                        st = "attention" if st == "pass" and wet else st
            mats.append({"component": comp, "material": txt, "key": key, "family": m["family"], "part": iso.get("part"), "iso_status": iso["status"],
                         "max_hrc": iso.get("max_hrc"), "typical_hrc": m.get("typical_hrc"), "yield_mpa": m["yield_mpa"], "status": st, "source": src,
                         "notes": notes})
            if sour:
                add(f"ISO 15156 - {comp}: {key}", f"Part {iso.get('part') or '-'}, {iso['status']}" + (f", ≤ {iso['max_hrc']} HRC" if iso.get("max_hrc") else ""),
                    iso["status"], st, "; ".join(notes[:3]))
    return {"sour": sour, "max_ph2s_kpa": worst["ph2s_kpa"], "worst": worst, "points": pts, "threshold_kpa": thr, "wet": wet, "min_ph": min_ph,
            "chlorides_ppm": chl, "datasheet_flag": flag, "materials": mats, "checks": checks, "trace": rec,
            "summary": {"sour": sour, "max_ph2s_kpa": worst["ph2s_kpa"], "where": worst["where"], "datasheet_flag": flag,
                        "materials": {f"{x['component']}: {x.get('key') or x['material']}": x["status"] for x in mats}}}
