"""Geometry of overhung and integrally geared machines (0.6.5).

Both are built from the same design results as the between-bearing machine (stages, impellers, design conditions, nozzle
flows); the between-bearing geometry is computed first and supplies the design pressure, allowable stress and flange class.

- Overhung: one impeller on the shaft end, axial suction, vaneless diffuser into a volute with a tangential discharge,
  two journal bearings and the thrust bearing in one housing on the drive side.
- Integrally geared: a bull gear driven at the motor speed and up to four pinions, each carrying one or two overhung
  impellers. Each pinion runs at its own speed: with the tip speed of the design kept, the first impeller of a pinion is
  sized for a constant flow coefficient, D2 ∝ sqrt(Q); the second impeller turns at the same pinion speed, D2 ∝ Q^(1/3).

Their rotors are analysed in mechanical/machines.py (0.6.6).
"""

from __future__ import annotations

import math

from compsuite.geometry.model import NPS, _ellipse, _up, nozzle_bore_mm

TAU_SHAFT_MPA = 40.0        # torsional design stress of a pinion shaft (preliminary)
PINION_LD = 0.8             # length / diameter of the pinion journal bearings
V_PITCH_MAX = 150.0         # m/s, usual design limit of the bull gear pitch-line velocity (assumption: common practice for
                            # through-hardened / case-hardened helical gears in integrally geared compressors; not a code limit)
V_PITCH_HARD = 200.0        # m/s, above this the gear is outside usual high-speed gear practice (assumption): flagged as fail
VOLUTE_GAP_MM = 50.0        # mm, least clear gap between volute casings of different pinions on the same side of the gearbox and
                            # between a volute and the bull gear bearing housing (assembly, flange bolting, insulation; assumption)
BULL_HOUSING = 1.8          # bull gear bearing housing Ø / bull gear shaft Ø (the drawing proportion, drawings/geared_detail.BULL_HUB)
SPLIT_ANGLES = (0.0, 180.0) # pinions 1 and 2 on the horizontal split; pinions 3 and 4 above it at angles chosen by gear_layout
_RHO = 7850.0


def _nozzle(q_m3_s: float, v_target: float) -> tuple[int, float, float]:
    d_req = math.sqrt(4 * q_m3_s / (math.pi * v_target)) * 1e3
    nps = next((n for n in NPS if nozzle_bore_mm(n) >= d_req), NPS[-1])
    bore = nozzle_bore_mm(nps)
    return nps, bore, q_m3_s / (math.pi / 4 * (bore / 1e3) ** 2)


def _q_out(st: dict) -> float:
    return st["Q_in_m3_s"] * st["rho_in"] / st["rho_out"]


def volute(q_out: float, r2: float, k: float, v: float, wall: float) -> dict:
    """External volute of circular section after a vaneless diffuser to r3 = k r2; section area grows linearly with the angle."""
    r3 = k * r2
    a_th = q_out / v * 1e6                                     # mm²
    rc = math.sqrt(a_th / math.pi)
    spiral = [[th, r3 + 2 * rc * math.sqrt(max(th, 1) / 360) + wall] for th in range(0, 361, 15)]   # θ from the tongue
    return {"r3": r3, "throat_area_mm2": a_th, "rc_max": rc, "outer_radius_mm": r3 + 2 * rc + wall, "spiral": spiral}


def _impeller(imp: dict, zc: float, d: int) -> tuple[list, list, float, float]:
    """Hub and shroud outlines (z, r) of an impeller centred at zc, flow toward +z for d = +1 (mirrored for -1).
    Returns hub, shroud, axial length and z of the exit mid-width."""
    r2, r1, rh, rb, b2 = imp["D2_mm"] / 2, imp["D1_eye_mm"] / 2, imp["hub_mm"] / 2, imp["bore_mm"] / 2, float(imp["b2_mm"])
    tb, ts = max(0.04 * r2, 6.0), max(0.03 * r2, 5.0)
    L = max(float(imp["axial_length_mm"]), tb + b2 + ts + 0.35 * (r2 - r1))
    z_e, z_b = zc - L / 2, zc + L / 2
    hub = [[z_e, rb], [z_e, rh]] + _ellipse(z_e, z_b - tb, rh, r2)[1:] + [[z_b, r2], [z_b, rb]]
    sh = _ellipse(z_e, z_b - tb - b2, r1, r2) + [[z_b - tb - b2 - ts, r2]] + _ellipse(z_e - ts * 0.3, z_b - tb - b2 - ts, r1 + ts, r2)[::-1]
    z_exit = z_b - tb - b2 / 2
    if d < 0:
        hub, sh, z_exit = [[2 * zc - z, r] for z, r in hub], [[2 * zc - z, r] for z, r in sh], 2 * zc - z_exit
    return hub, sh, L, z_exit


def _circle(zc: float, rc: float, r0: float, n: int = 24) -> list:
    return [[zc + r0 * math.cos(2 * math.pi * i / n), rc + r0 * math.sin(2 * math.pi * i / n)] for i in range(n)]


def _end(shapes: list, st: dict, imp: dict, zc: float, d: int, g, wall: float, label: str, U2: float) -> dict:
    """One overhung impeller with its volute, suction pipe and nozzles; d = +1: eye toward -z, d = -1: eye toward +z.
    The volute throat runs at the swirl velocity leaving the vaneless diffuser, c_u3 = c_u2 r2/r3 with c_u2 ≈ 0.65 U2
    (free vortex); a discharge cone then diffuses to the nozzle velocity."""
    hub, sh, L, z_exit = _impeller(imp, zc, d)
    r2, r1 = imp["D2_mm"] / 2, imp["D1_eye_mm"] / 2
    v_vol = max(g.volute_velocity_m_s, 0.65 * U2 / g.diffuser_ratio)
    vo = volute(_q_out(st), r2, g.diffuser_ratio, v_vol, wall)
    r3, rc = vo["r3"], vo["rc_max"]
    b3 = 0.95 * imp["b2_mm"]
    shapes += [{"layer": "IMPELLER", "closed": True, "label": label, "pts": hub}, {"layer": "IMPELLER", "closed": True, "label": "", "pts": sh},
               {"layer": "PASSAGE", "closed": False, "label": "diffuser", "pts": [[z_exit - b3 / 2, r2], [z_exit - b3 / 2, r3]]},
               {"layer": "PASSAGE", "closed": False, "label": "", "pts": [[z_exit + b3 / 2, r2], [z_exit + b3 / 2, r3]]},
               {"layer": "PASSAGE", "closed": True, "label": "volute", "pts": _circle(z_exit, r3 + rc, rc)},
               {"layer": "CASING", "closed": True, "label": "Volute casing", "pts": _circle(z_exit, r3 + rc, rc + wall)}]
    z_eye = zc - d * L / 2                                     # eye face
    q_in = st["Q_in_m3_s"]
    nps_s, bore_s, v_s = _nozzle(q_in, g.suction_nozzle_velocity_m_s)
    nps_d, bore_d, v_d = _nozzle(_q_out(st), g.discharge_nozzle_velocity_m_s)
    L_in = max(0.8 * bore_s, 1.5 * r1)
    z_in = z_eye - d * L_in
    ri = max(r1, bore_s / 2)
    shapes.append({"layer": "CASING", "closed": True, "label": "Suction cover",
                   "pts": [[z_eye, r1 + 2], [z_eye, r1 + 2 + wall], [z_in, ri + wall], [z_in, ri]]})
    shapes.append({"layer": "NOZZLE", "closed": True, "label": f"Suction {nps_s}\"",
                   "pts": [[z_in, ri], [z_in, ri + wall + 40], [z_in - d * 0.12 * bore_s, ri + wall + 40], [z_in - d * 0.12 * bore_s, ri]]})
    back = z_exit + d * (b3 / 2 + wall + 4)                    # back plate toward the bearings
    return {"stage": st["index"] + 1, "D2_mm": 2 * r2, "b2_mm": imp["b2_mm"], "eye_mm": 2 * r1, "D3_mm": 2 * r3, "b3_mm": b3,
            "volute_throat_mm2": vo["throat_area_mm2"], "volute_section_mm": 2 * rc, "volute_outer_mm": 2 * vo["outer_radius_mm"],
            "spiral": vo["spiral"], "volute_velocity_m_s": v_vol, "z_center_mm": zc, "z_exit_mm": z_exit, "z_suction_mm": z_in - d * 0.12 * bore_s, "back_mm": back,
            "axial_length_mm": L, "direction": d, "hub_mm": imp["hub_mm"], "exit": "volute", "return_inner_mm": None,
            "stator_outer_mm": 2 * vo["outer_radius_mm"], "diaphragm_wall_mm": wall, "section": st["section"] + 1,
            "nozzles": {"suction": (nps_s, bore_s, v_s, q_in), "discharge": (nps_d, bore_d, v_d, _q_out(st))}}


def _rotor_model(parts: list, masses: list, bearings: list, dj: float, Lj: float, d_imp: float, d_cpl: float) -> dict:
    """Rotor description in the shape of mechanical/rotor.py (metres), from a list of (label, length m, diameter m)."""
    sec, z = [], 0.0
    for label, L, od in parts:
        sec.append({"z0_m": z, "z1_m": z + L, "od_m": od, "id_m": 0.0, "label": label})
        z += L
    return {"sections": sec, "masses": masses, "bearing_z_m": bearings, "journal_diameter_m": dj, "journal_length_m": Lj,
            "shaft_diameter_impellers_m": d_imp, "coupling_diameter_m": d_cpl, "bearing_span_m": abs(bearings[-1] - bearings[0]),
            "length_m": z}


def _shaft_d(power_kw: float, rpm: float) -> float:
    T = power_kw * 1e3 / (rpm * math.pi / 30)
    return max(1.5 * (16 * T / (math.pi * TAU_SHAFT_MPA * 1e6)) ** (1 / 3), 0.03)


def _pair_gap(pins: list, vol_r: list, x: dict) -> float:
    """Clear gap (mm) between the volutes of a pinion pair on one side at the final (rounded) centre distances."""
    k, l = x["pinions"][0] - 1, x["pinions"][1] - 1
    d = math.hypot(pins[k]["x_mm"] - pins[l]["x_mm"], pins[k]["y_mm"] - pins[l]["y_mm"])
    return d - vol_r[k][x["side"]] - vol_r[l][x["side"]]


def _sep(h1: float, h2: float, dth_deg: float) -> float:
    """Distance between two pinion axes per mm of bull gear diameter: a_k = D h_k, h_k = (1 + 1/u_k) / 2."""
    return math.sqrt(h1 * h1 + h2 * h2 - 2 * h1 * h2 * math.cos(math.radians(dth_deg)))


def gear_layout(ratios: list, vol_r: list, r_housing: float, D_min: float, gap: float = VOLUTE_GAP_MM, step: float = 5.0) -> dict:
    """Bull gear diameter and pinion angles so that the volutes clear each other and the bull gear bearing housing.

    The ratios u_k are fixed by the pinion speeds, so every pinion pitch diameter is d_k = D / u_k and every centre distance
    a_k = (D + d_k) / 2 = D h_k: all distances in the front view scale with D. For two pinions k, l whose volutes sit on the
    same side of the gearbox (vol_r[k][side], mm; side 0 toward the driver, side 1 away from it):
        |c_k - c_l| = D s_kl(θ) >= r_k + r_l + gap      ->  D >= (r_k + r_l + gap) / s_kl
    and for each volute against the bull gear bearing housing (radius r_housing, on both walls):
        a_k = D h_k >= r_k + r_housing + gap            ->  D >= (r_k + r_housing + gap) / h_k
    D is the largest of these and D_min (pinion pitch diameters from the shaft sizes). Pinions 1 and 2 sit on the split
    (0° and 180°); pinions 3 and 4 above it at the angles (steps of `step`°, 30..150°) that give the smallest D.
    Returns D (mm, not rounded), the angles, the governing constraint and the gap of every pair at that D."""
    n = len(ratios)
    h = [(1 + 1 / u) / 2 for u in ratios]
    grid = [30 + step * i for i in range(int(120 / step) + 1)]
    if n <= 2:
        options = [list(SPLIT_ANGLES[:n])]
    elif n == 3:
        options = [[*SPLIT_ANGLES, t] for t in grid]
    else:
        options = [[*SPLIT_ANGLES, t3, t4] for t3 in grid for t4 in grid if t4 >= t3 + step]

    def need(ang):
        req = [(D_min, "pinion pitch diameters from the shaft sizes")]
        for k in range(n):
            req.append(((max(vol_r[k]) + r_housing + gap) / h[k], f"pinion {k + 1} volute against the bull gear bearing housing"))
            for l in range(k + 1, n):
                for side in (0, 1):
                    if side < len(vol_r[k]) and side < len(vol_r[l]):
                        req.append(((vol_r[k][side] + vol_r[l][side] + gap) / _sep(h[k], h[l], ang[k] - ang[l]),
                                    f"volutes of pinions {k + 1} and {l + 1} ({'drive' if side == 0 else 'non-drive'} side)"))
        return max(req)
    best = min(((need(a), i, a) for i, a in enumerate(options)), key=lambda t: (t[0][0], t[1]))
    (D, why), _, ang = best
    gaps = []
    for k in range(n):
        for l in range(k + 1, n):
            d = D * _sep(h[k], h[l], ang[k] - ang[l])
            for side in (0, 1):
                if side < len(vol_r[k]) and side < len(vol_r[l]):
                    gaps.append({"pinions": [k + 1, l + 1], "side": side, "gap_mm": d - vol_r[k][side] - vol_r[l][side]})
    return {"D_mm": D, "angles_deg": ang, "governing": why, "pair_gaps": gaps}


def _nozzle_rows(ends: list, cls: int, g, sections: bool = True) -> list:
    out = []
    for e in ends:
        for svc, key, vt, z in (("Suction", "suction", g.suction_nozzle_velocity_m_s, e["z_suction_mm"]),
                                ("Discharge", "discharge", g.discharge_nozzle_velocity_m_s, e["z_exit_mm"])):
            nps, bore, v, q = e["nozzles"][key]
            out.append({"service": f"{svc} – stage {e['stage']}", "z_mm": z, "nps_in": nps, "bore_mm": bore, "flow_m3_h": q * 3600,
                        "velocity_m_s": v, "target_m_s": vt, "class": cls, "orientation": "Axial" if key == "suction" else "Top",
                        "vendor": None, "pinion": e.get("pinion")})
    return out


def _wall(P: float, R: float, S: float, E: float, ca: float) -> float:
    return max(_up(P * R / (S * E - 0.6 * P) + ca, 1), 12.0)


def overhung(project, res: dict, base: dict) -> dict:
    g, sz, cas = project.geometry, res["sizing"], res["casings"][0]
    st, imp = sz["stages"][cas["stages"][0]], cas["impellers"]["impellers"][0]
    ro_bb, c = cas["rotor"], base["casing"]
    P, S = max(c["design_pressure_bara"] - 1.01325, 0.1) / 10, c["allowable_mpa"]
    dj, Lj = ro_bb["journal_diameter_m"], ro_bb["journal_length_m"]
    d_hub = imp["bore_mm"] / 1e3
    d_mid, d_seal, d_cpl = 1.15 * dj, max(1.05 * dj, d_hub * 1.1), ro_bb["coupling_diameter_m"]
    L_imp = imp["axial_length_mm"] / 1e3 * 1.15
    span = max(3.0 * dj, 0.18)
    parts = [("Coupling stub", 0.12, d_cpl), ("Journal 1", Lj + 0.10, dj), ("Shaft", span - Lj - 0.10, d_mid), ("Journal 2", Lj + 0.10, dj),
             ("Thrust collar", 0.08, dj), ("Seal sleeve", 0.20, d_seal), ("Impeller hub", L_imp, d_hub), ("Nut", 0.04, 0.8 * d_hub)]
    z_b1 = 0.12 + 0.05 + Lj / 2
    z_b2 = z_b1 + span
    z_imp = sum(p[1] for p in parts[:6]) + L_imp / 2
    masses = [{"label": "Coupling half", "kind": "coupling", "z_m": 0.06, "mass_kg": ro_bb["masses"][0]["mass_kg"] if ro_bb["masses"] else 20},
              {"label": "Impeller 1", "kind": "impeller", "z_m": z_imp, "mass_kg": next((m["mass_kg"] for m in ro_bb["masses"] if m["label"] == "Impeller 1"), 10)},
              {"label": "Thrust collar", "kind": "collar", "z_m": z_b2 + Lj / 2 + 0.09, "mass_kg": _RHO * math.pi / 4 * ((1.9 * dj) ** 2 - dj ** 2) * 0.06}]
    rm = _rotor_model(parts, masses, [z_b1, z_b2], dj, Lj, d_hub, d_cpl)
    shapes = []
    wall = _wall(P, 2 * (g.diffuser_ratio * imp["D2_mm"] / 2) / 2, S, g.weld_efficiency, g.corrosion_allowance_mm)
    e = _end(shapes, st, imp, z_imp * 1e3, -1, g, wall, "Impeller 1", sz["tip_speed_m_s"])
    for s in rm["sections"]:
        lay = "SEAL" if "Seal" in s["label"] else "SHAFT"
        shapes.append({"layer": lay, "closed": True, "label": s["label"] if lay == "SEAL" else "",
                       "pts": [[s["z0_m"] * 1e3, 0], [s["z0_m"] * 1e3, s["od_m"] * 500], [s["z1_m"] * 1e3, s["od_m"] * 500], [s["z1_m"] * 1e3, 0]]})
    for i, zb in enumerate(rm["bearing_z_m"]):
        zb *= 1e3
        shapes.append({"layer": "BEARING", "closed": True, "label": ("Inboard" if i else "Outboard") + " journal bearing",
                       "pts": [[zb - Lj * 500, dj * 500], [zb - Lj * 500, dj * 850], [zb + Lj * 500, dj * 850], [zb + Lj * 500, dj * 500]]})
    hb = dj * 1e3 * 0.85 + 60                                  # bearing housing half height
    shapes.append({"layer": "CASING", "closed": True, "label": "Bearing housing",
                   "pts": [[z_b1 * 1e3 - Lj * 500 - 40, dj * 500 + 2], [z_b1 * 1e3 - Lj * 500 - 40, hb], [e["back_mm"], hb], [e["back_mm"], dj * 500 + 2]]})
    shapes.insert(0, {"layer": "CENTRE", "closed": False, "label": "", "pts": [[-50, 0], [e["z_suction_mm"] + 80, 0]]})
    nozzles = _nozzle_rows([e], c["flange_class"], g)
    zd = e["z_exit_mm"]
    bd = nozzles[1]["bore_mm"]
    shapes.append({"layer": "NOZZLE", "closed": True, "label": f"Discharge {nozzles[1]['nps_in']}\"",
                   "pts": [[zd - bd / 2, e["volute_outer_mm"] / 2], [zd - bd / 2, e["volute_outer_mm"] / 2 + 1.4 * bd],
                           [zd + bd / 2, e["volute_outer_mm"] / 2 + 1.4 * bd], [zd + bd / 2, e["volute_outer_mm"] / 2]]})
    OD = e["volute_outer_mm"]
    m_rotor = sum(_RHO * math.pi / 4 * s["od_m"] ** 2 * (s["z1_m"] - s["z0_m"]) for s in rm["sections"]) + sum(m["mass_kg"] for m in masses[1:])
    R_mean = (e["D3_mm"] / 2 + e["volute_section_mm"] / 2) / 1e3
    m_vol = _RHO * 2 * math.pi * R_mean * math.pi * ((e["volute_section_mm"] / 2 + wall) ** 2 - (e["volute_section_mm"] / 2) ** 2) / 1e6 * 0.75
    m_house = _RHO * 0.25 * (2 * hb / 1e3) ** 2 * span * 1.4
    m_tot = 1.25 * (m_vol + m_house) + m_rotor
    length = e["z_suction_mm"] + 0.12 * nozzles[0]["bore_mm"]
    casing = {**c, "type": "overhung volute casing", "inner_diameter_mm": e["D3_mm"] + 2 * e["volute_section_mm"], "outer_diameter_mm": OD,
              "shell_mm": wall, "end_cover_mm": wall, "z0_mm": e["back_mm"], "z1_mm": e["z_suction_mm"], "length_mm": e["z_suction_mm"] - e["back_mm"]}
    checks = [x for x in base["checks"] if x["item"] not in ("Nozzle velocity", "Vendor nozzle", "Casing bore", "Casing shell stress")]
    sigma = P * (e["volute_section_mm"] / 2 + 0.6 * (wall - g.corrosion_allowance_mm)) / (g.weld_efficiency * (wall - g.corrosion_allowance_mm))
    casing.update({"hoop_stress_mpa": sigma, "required_bore_mm": None})
    checks.insert(0, {"item": "Volute wall stress", "status": "pass" if sigma <= S * 1.0001 else "fail",
                      "text": f"Hoop stress {sigma:.0f} MPa in the volute section with the corroded wall {wall:g} mm; allowable {S:.0f} MPa"})
    n_st = len(cas["stages"])
    if n_st > 1:
        checks.insert(0, {"item": "Machine type", "status": "fail",
                          "text": f"The design has {n_st} impellers; an overhung machine carries one. Drawn with stage 1 only: choose integrally geared or between-bearing, "
                                  "or reduce the head per casing"})
    for n in nozzles:
        checks.append({"item": "Nozzle velocity", "status": "pass" if n["velocity_m_s"] <= 1.15 * n["target_m_s"] else "attention",
                       "text": f"{n['service']}: {n['nps_in']}\" at {n['velocity_m_s']:.1f} m/s (target ≤ {n['target_m_s']:g} m/s)"})
    st_out = [{k: v for k, v in e.items() if k != "nozzles"}]
    return {**base, "machine_type": "overhung", "casing": casing, "stages": st_out, "nozzles": nozzles, "outline": shapes, "rotor_model": rm,
            "rotor": {"length_mm": rm["length_m"] * 1e3, "shaft_mm": d_hub * 1e3, "journal_mm": dj * 1e3, "bearing_z_mm": [z_b1 * 1e3, z_b2 * 1e3],
                      "bearing_span_mm": span * 1e3, "overhang_mm": (z_imp - z_b2) * 1e3},
            "arrangement": "overhung", "masses": {"rotor_kg": m_rotor, "stator_kg": m_vol, "casing_kg": m_vol + m_house, "bundle_kg": m_rotor,
                                                  "total_kg": m_tot, "casing_cog_z_mm": (z_b1 * 1e3 + e["z_exit_mm"]) / 2},
            "dimensions": {"length_mm": length + 200, "casing_length_mm": casing["length_mm"], "width_mm": OD + 300, "height_above_centre_mm": OD / 2 + 1.4 * bd,
                           "overall_height_mm": OD + 1.4 * bd + 300, "bearing_span_mm": span * 1e3},
            "checks": checks, "analysis_note": "Rotor analysis pending (overhung rotor)"}


def integrally_geared(project, res: dict, base: dict) -> dict:
    g, sz, cas, tr = project.geometry, res["sizing"], res["casings"][0], project.train
    stages = [sz["stages"][i] for i in cas["stages"]]
    imps = cas["impellers"]["impellers"]
    c = base["casing"]
    P, S = max(c["design_pressure_bara"] - 1.01325, 0.1) / 10, c["allowable_mpa"]
    n = len(stages)
    npn = min(max(g.pinions or math.ceil(n / 2), math.ceil(n / 2)), 4)
    groups = [list(range(2 * k, min(2 * k + 2, n))) for k in range(npn)]
    groups = [gr for gr in groups if gr]
    U2 = sz["tip_speed_m_s"]
    D2_1, Q1 = imps[0]["D2_mm"], stages[0]["Q_in_m3_s"]
    n_bull = g.bull_gear_rpm or 120 * tr.line_frequency_hz / tr.motor_poles
    shapes, pins, ends, checks = [], [], [], []
    for k, gr in enumerate(groups):
        D2a = D2_1 * math.sqrt(stages[gr[0]]["Q_in_m3_s"] / Q1)
        N = 60 * U2 / (math.pi * D2a / 1e3)
        D2s = [D2a] + ([D2a * (stages[gr[1]]["Q_in_m3_s"] / stages[gr[0]]["Q_in_m3_s"]) ** (1 / 3)] if len(gr) > 1 else [])
        power = sum(stages[i]["power_kw"] for i in gr)
        ds = _shaft_d(power, N)
        pins.append({"pinion": k + 1, "stages": [i + 1 for i in gr], "speed_rpm": N, "ratio": N / n_bull, "power_kw": power, "shaft_m": ds,
                     "D2_mm": D2s, "U2_m_s": [math.pi * d / 1e3 * N / 60 for d in D2s]})
    ratio_max = max(p["ratio"] for p in pins)
    dp_min = [max(1.4 * p["shaft_m"] * 1e3, 70.0) for p in pins]
    D_shafts = max(d * p["ratio"] for d, p in zip(dp_min, pins))
    # volute outer radii (they depend on the stage, D2, U2 and wall only, not on the gear), then the bull gear that clears them
    vol_r = []
    for k, p in enumerate(pins):
        wall_k = _wall(P, g.diffuser_ratio * max(p["D2_mm"]) / 2, S, g.weld_efficiency, g.corrosion_allowance_mm)
        vol_r.append([volute(_q_out(stages[i]), p["D2_mm"][side] / 2, g.diffuser_ratio,
                             max(g.volute_velocity_m_s, 0.65 * p["U2_m_s"][side] / g.diffuser_ratio), wall_k)["outer_radius_mm"]
                      for side, i in enumerate(groups[k])])
    ds_bull = _shaft_d(sum(p["power_kw"] for p in pins), n_bull) * 1e3
    glay = gear_layout([p["ratio"] for p in pins], vol_r, BULL_HOUSING * ds_bull / 2, D_shafts)
    D_bg = _up(glay["D_mm"], 10)
    b_face = _up(min(max(dp_min), 0.35 * D_bg), 5)
    v_pitch = math.pi * D_bg / 1e3 * n_bull / 60
    angles = glay["angles_deg"]
    for k, p in enumerate(pins):
        dp = D_bg / p["ratio"]
        a = (D_bg + dp) / 2
        p.update({"pitch_diameter_mm": dp, "centre_distance_mm": a, "angle_deg": angles[k], "x_mm": a * math.cos(math.radians(angles[k])),
                  "y_mm": a * math.sin(math.radians(angles[k]))})
        # axial layout of the pinion (z = 0 at the gear mid-plane), then shifted to start at 0 for the rotor model
        # journal: torsion, and the gear mesh force (≈ 0.55 of it on one bearing) at 75 % of the allowable unit load with L/D = 0.8
        F_n = 2 * p["power_kw"] * 1e3 / (p["speed_rpm"] * math.pi / 30) / (dp / 1e3) / math.cos(math.radians(tr.gear_pressure_angle_deg))
        d_load = math.sqrt(0.55 * F_n / (0.75 * project.criteria.bearing_max_unit_load_mpa * 1e6 * PINION_LD)) * 1e3
        dj = _up(max(1.1 * p["shaft_m"] * 1e3, 40, d_load), 5) / 1e3
        Lj = PINION_LD * dj
        parts, masses, bearings, z_imps = [], [], [], []
        gr = groups[k]
        for side, i in enumerate(gr):
            imp = {**imps[i], "D2_mm": p["D2_mm"][side], "D1_eye_mm": imps[i]["D1_eye_mm"] * p["D2_mm"][side] / imps[i]["D2_mm"],
                   "hub_mm": imps[i]["hub_mm"] * p["D2_mm"][side] / imps[i]["D2_mm"], "b2_mm": imps[i]["b2_mm"] * p["D2_mm"][side] / imps[i]["D2_mm"],
                   "axial_length_mm": imps[i]["axial_length_mm"] * p["D2_mm"][side] / imps[i]["D2_mm"],
                   "bore_mm": max(dj * 1e3 * 0.9, imps[i]["bore_mm"] * p["D2_mm"][side] / imps[i]["D2_mm"])}
            z_imps.append((i, imp))
        L_imp = [im["axial_length_mm"] / 1e3 * 1.15 for _, im in z_imps]
        d_hub = min(im["bore_mm"] for _, im in z_imps) / 1e3
        left = [("Nut", 0.03, 0.8 * d_hub), ("Impeller hub", L_imp[0], d_hub), ("Seal sleeve", 0.10, 1.05 * dj), ("Journal 1", Lj + 0.06, dj)]
        mid = [("Gear", b_face / 1e3, dp / 1e3 + 0.005)]
        right = [("Journal 2", Lj + 0.06, dj), ("Seal sleeve", 0.10, 1.05 * dj)] + \
                ([("Impeller hub", L_imp[1], d_hub), ("Nut", 0.03, 0.8 * d_hub)] if len(L_imp) > 1 else [("Shaft end", 0.05, 0.8 * dj)])
        parts = left + mid + right
        zz = [0.0]
        for _, L, _ in parts:
            zz.append(zz[-1] + L)
        zc_imp = [zz[1] + L_imp[0] / 2] + ([zz[-3] + L_imp[1] / 2] if len(L_imp) > 1 else [])
        bearings = [zz[3] + (Lj + 0.06) / 2, zz[5] + (Lj + 0.06) / 2]
        masses = [{"label": f"Impeller {i + 1}", "kind": "impeller", "z_m": zc, "mass_kg": _RHO * 0.25 * math.pi / 4 * (im["D2_mm"] / 1e3) ** 2 * im["axial_length_mm"] / 1e3}
                  for (i, im), zc in zip(z_imps, zc_imp)]
        rm = _rotor_model(parts, masses, bearings, dj, Lj, d_hub, dj)
        rm["journal_ld"] = PINION_LD
        p["rotor_model"] = rm
        p["_imps"] = z_imps
        p["gear_z_mm"] = (zz[4] + b_face / 2e3) * 1e3
        wall = _wall(P, g.diffuser_ratio * max(p["D2_mm"]) / 2, S, g.weld_efficiency, g.corrosion_allowance_mm)
        p_shapes = []
        for side, ((i, im), zc) in enumerate(zip(z_imps, zc_imp)):
            e = _end(p_shapes, stages[i], im, zc * 1e3, 1 if side == 0 else -1, g, wall, f"Impeller {i + 1}", p["U2_m_s"][side])
            e["pinion"] = k + 1
            ends.append(e)
        for s in rm["sections"]:
            lay = "SEAL" if "Seal" in s["label"] else "SHAFT"
            p_shapes.append({"layer": lay, "closed": True, "label": s["label"] if lay == "SEAL" else "",
                             "pts": [[s["z0_m"] * 1e3, 0], [s["z0_m"] * 1e3, s["od_m"] * 500], [s["z1_m"] * 1e3, s["od_m"] * 500], [s["z1_m"] * 1e3, 0]]})
        for zb in bearings:
            p_shapes.append({"layer": "BEARING", "closed": True, "label": "Journal bearing",
                             "pts": [[zb * 1e3 - Lj * 500, dj * 500], [zb * 1e3 - Lj * 500, dj * 850], [zb * 1e3 + Lj * 500, dj * 850], [zb * 1e3 + Lj * 500, dj * 500]]})
        p_shapes.insert(0, {"layer": "CENTRE", "closed": False, "label": "", "pts": [[-80, 0], [rm["length_m"] * 1e3 + 80, 0]]})
        p["outline"] = p_shapes
        p["wall_mm"] = wall
        if k == 0:
            shapes = p_shapes
    ends.sort(key=lambda e: e["stage"])
    nozzles = _nozzle_rows(ends, c["flange_class"], g)
    r_pin = max(p["centre_distance_mm"] + p["pitch_diameter_mm"] / 2 for p in pins)
    half_w = max(D_bg / 2, r_pin) + 120
    # the gearbox ends where the volute back plates start (pinion 1 sets it)
    gap = min(abs(e["back_mm"] - pins[e["pinion"] - 1]["gear_z_mm"]) for e in ends)
    depth = max(2 * gap - 40, b_face + 120)
    gearbox = {"bull_gear_mm": D_bg, "bull_gear_rpm": n_bull, "face_width_mm": b_face, "pitch_velocity_m_s": v_pitch, "width_mm": 2 * half_w,
               "height_mm": 2 * max(0.9 * half_w, max(abs(p["y_mm"]) + p["pitch_diameter_mm"] / 2 for p in pins) + 120), "depth_mm": depth,
               "layout": {"D_from_shafts_mm": float(D_shafts), "D_required_mm": float(glay["D_mm"]), "governing": glay["governing"], "volute_gap_min_mm": VOLUTE_GAP_MM,
                          "bull_shaft_mm": float(ds_bull), "bearing_housing_mm": float(BULL_HOUSING * ds_bull), "volute_outer_radius_mm": [[float(r) for r in v] for v in vol_r],
                          "pair_gaps_mm": [{**x, "gap_mm": float(_pair_gap(pins, vol_r, x))} for x in glay["pair_gaps"]]}}
    for e in ends:
        e.pop("nozzles", None)
    m_bull = _RHO * math.pi / 4 * (D_bg / 1e3) ** 2 * b_face / 1e3 * 0.6
    m_pins = sum(_RHO * math.pi / 4 * s["od_m"] ** 2 * (s["z1_m"] - s["z0_m"]) for p in pins for s in p["rotor_model"]["sections"])
    m_vol = sum(_RHO * 2 * math.pi * (e["D3_mm"] + e["volute_section_mm"]) / 2e3 * math.pi * ((e["volute_section_mm"] / 2 + 12) ** 2 - (e["volute_section_mm"] / 2) ** 2) / 1e6 * 0.75
                for e in ends)
    m_box = _RHO * 0.03 * 2 * (gearbox["width_mm"] * gearbox["height_mm"] + depth * (gearbox["width_mm"] + gearbox["height_mm"])) / 1e6
    m_tot = 1.2 * (m_bull + m_pins + m_vol + m_box)
    vol_max = max(e["volute_outer_mm"] for e in ends)
    casing = {**c, "type": "integrally geared (horizontally split gearbox)", "inner_diameter_mm": vol_max - 2 * max(p["wall_mm"] for p in pins),
              "outer_diameter_mm": vol_max, "shell_mm": max(p["wall_mm"] for p in pins), "end_cover_mm": max(p["wall_mm"] for p in pins),
              "z0_mm": -depth / 2, "z1_mm": depth / 2, "length_mm": depth, "required_bore_mm": None,
              "hoop_stress_mpa": max(P * (e["volute_section_mm"] / 2 + 0.6 * (pins[e["pinion"] - 1]["wall_mm"] - g.corrosion_allowance_mm))
                                     / (g.weld_efficiency * (pins[e["pinion"] - 1]["wall_mm"] - g.corrosion_allowance_mm)) for e in ends)}
    checks = [x for x in base["checks"] if x["item"] not in ("Nozzle velocity", "Vendor nozzle", "Casing bore", "Casing shell stress")]
    checks.insert(0, {"item": "Bull gear", "status": "pass" if v_pitch <= V_PITCH_MAX else "attention" if v_pitch <= V_PITCH_HARD else "fail",
                      "text": f"Bull gear {D_bg:.0f} mm at {n_bull:.0f} rpm: pitch-line velocity {v_pitch:.0f} m/s (usual design limit {V_PITCH_MAX:g} m/s, "
                              f"outside usual high-speed gear practice above {V_PITCH_HARD:g} m/s)"
                              + ("" if v_pitch <= V_PITCH_HARD else ": the volutes cannot be cleared at this bull gear speed; a slower bull gear, "
                                 "fewer stages per pinion or more pinions spread over both halves are needed")})
    gmin = min((x["gap_mm"] for x in gearbox["layout"]["pair_gaps_mm"]), default=None)
    checks.insert(1, {"item": "Gear layout", "status": "pass",
                      "text": f"Bull gear Ø{D_bg:.0f} mm set by the {glay['governing']} (shafts alone need Ø{D_shafts:.0f}); pinions at "
                              + ", ".join(f"{a:g}°" for a in angles) + f"; volutes ≥ {VOLUTE_GAP_MM:g} mm apart"
                              + (f" (closest pair {gmin:.0f} mm)" if gmin is not None else "")})
    if n > 8:
        checks.insert(0, {"item": "Machine type", "status": "fail", "text": f"{n} impellers: an integrally geared machine carries at most 8 (4 pinions); stages above 8 are not drawn"})
    if ratio_max > 20:
        checks.append({"item": "Gear ratio", "status": "attention", "text": f"Highest pinion ratio {ratio_max:.1f}: above about 20 a two-step gear or a faster driver is usual"})
    for p in pins:
        checks.append({"item": "Pinion", "status": "pass" if max(p["U2_m_s"]) <= 1.02 * U2 else "attention",
                       "text": f"Pinion {p['pinion']} (stages {', '.join(map(str, p['stages']))}): {p['speed_rpm']:,.0f} rpm, ratio {p['ratio']:.2f}, "
                               f"D2 {' / '.join(f'{d:.0f}' for d in p['D2_mm'])} mm"})
    for nz in nozzles:
        checks.append({"item": "Nozzle velocity", "status": "pass" if nz["velocity_m_s"] <= 1.15 * nz["target_m_s"] else "attention",
                       "text": f"{nz['service']}: {nz['nps_in']}\" at {nz['velocity_m_s']:.1f} m/s (target ≤ {nz['target_m_s']:g} m/s)"})
    for p in pins:
        p.pop("shaft_m", None)
    return {**base, "machine_type": "integrally_geared", "casing": casing, "stages": ends, "nozzles": nozzles, "outline": shapes,
            "pinions": pins, "gearbox": gearbox, "rotor_model": pins[0]["rotor_model"],
            "rotor": {"length_mm": pins[0]["rotor_model"]["length_m"] * 1e3, "shaft_mm": pins[0]["rotor_model"]["shaft_diameter_impellers_m"] * 1e3,
                      "journal_mm": pins[0]["rotor_model"]["journal_diameter_m"] * 1e3,
                      "bearing_z_mm": [z * 1e3 for z in pins[0]["rotor_model"]["bearing_z_m"]], "bearing_span_mm": pins[0]["rotor_model"]["bearing_span_m"] * 1e3},
            "arrangement": f"integrally geared, {len(pins)} pinion{'s' if len(pins) > 1 else ''}",
            "masses": {"rotor_kg": m_pins + m_bull, "stator_kg": m_vol, "casing_kg": m_vol + m_box, "bundle_kg": m_pins, "total_kg": m_tot, "casing_cog_z_mm": 0.0},
            "dimensions": {"length_mm": gearbox["width_mm"], "casing_length_mm": depth, "width_mm": depth + 2 * max(p["rotor_model"]["length_m"] * 1e3 for p in pins),
                           "height_above_centre_mm": gearbox["height_mm"] / 2 + vol_max, "overall_height_mm": gearbox["height_mm"] + vol_max,
                           "bearing_span_mm": pins[0]["rotor_model"]["bearing_span_m"] * 1e3},
            "checks": checks,
            "analysis_note": "Rotor analysis pending (pinion rotors)"}
