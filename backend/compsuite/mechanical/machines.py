"""Mechanical analysis of overhung and integrally geared machines (0.6.6).

The geometry module (geometry/geared.py) lays out the overhung rotor or one rotor per pinion. Here each layout becomes a full
rotor description in the shape of mechanical/rotor.py and runs through the same chain as a between-bearing rotor
(bearings, shaft integrity, seals, lateral rotordynamics, impeller stress, thrust), at its own speed:

- Overhung: one impeller beyond the inboard bearing, coupling at the other end; the impeller thrust (eye away from the
  coupling) is carried by the thrust bearing, without a balance piston.
- Integrally geared: each pinion runs at its own speed with one or two impellers; the gear mesh force is added to the
  bearing loads and to the shaft bending moment; torque enters at the gear. The bull gear, the pinions and the driver form
  a branched torsional train (one shaft line per pinion).

The gear is rated in a preliminary way: tangential load, K-factor and unit load (AGMA 6011 / API 613 style), mesh and
windage loss for the oil system.
"""

from __future__ import annotations

import math

from compsuite.core.trace import record
from compsuite.mechanical.rotor import coupling_estimate, mass_source

G0 = 9.80665
K_ALLOW = 3.5            # N/mm², usual upper K-factor of a high-speed through-hardened / case-carburised gear (preliminary)
MESH_LOSS = 0.010        # mesh + windage loss as a fraction of the transmitted power (preliminary)


def _scaled(imp: dict, s: float) -> dict:
    """Impeller scaled geometrically by s at the same tip speed (pinion impellers)."""
    out = dict(imp)
    for k in ("D2_mm", "D1_eye_mm", "hub_mm", "b2_mm", "axial_length_mm"):
        if k in out and out[k] is not None:
            out[k] = out[k] * s
    out["mass_kg"] = imp["mass_kg"] * s**3
    out["ip_kgm2"], out["it_kgm2"] = imp["ip_kgm2"] * s**5, imp["it_kgm2"] * s**5
    out["thrust_n"] = imp.get("thrust_n", 0.0) * s**2
    return out


def _disc(m: float, d_o: float, d_i: float, L: float) -> tuple[float, float]:
    ip = m * (d_o**2 + d_i**2) / 8
    return ip, ip / 2 + m * L**2 / 12


def full_rotor(rm: dict, imps: list[dict], dirs: list[int], imp_z: list[float], torque: float, project, shaft_mat: dict,
               coupling: bool, rec, gear: dict | None = None) -> dict:
    """Rotor description for the analysis chain from a geometry rotor model (metres)."""
    rho = shaft_mat["density_kg_m3"]
    dj, d_imp = rm["journal_diameter_m"], rm["shaft_diameter_impellers_m"]
    masses = []
    if coupling:
        c = coupling_estimate(torque * 1.5)
        masses.append({"label": "Coupling half", "kind": "coupling", "z_m": 0.03, "mass_kg": c["mass_kg"], "ip_kgm2": c["ip_kgm2"], "it_kgm2": c["it_kgm2"]})
    for imp, z in zip(imps, imp_z):
        masses.append({"label": f"Impeller {imp['index'] + 1}", "kind": "impeller", "z_m": z, "mass_kg": imp["mass_kg"],
                       "ip_kgm2": imp["ip_kgm2"], "it_kgm2": imp["it_kgm2"], **mass_source(f"Impeller {imp['index'] + 1}", "impeller", imps)})
    gross = sum(i["thrust_n"] * d for i, d in zip(imps, dirs))
    swing = 0.3 * sum(abs(i["thrust_n"]) for i in imps)
    design = max(abs(gross) + swing, 2e3)
    pad = design / (project.bearings.thrust_allowable_unit_load_mpa * 1e6)
    d_in = 1.1 * dj
    d_col = math.sqrt(pad / 0.8 * 4 / math.pi + d_in**2)
    tc = next((s for s in rm["sections"] if s["label"] == "Thrust collar"), None)
    if tc:
        m = rho * math.pi / 4 * (d_col**2 - dj**2) * 0.04
        masses.append({"label": "Thrust collar", "kind": "thrust_collar", "z_m": 0.5 * (tc["z0_m"] + tc["z1_m"]), "mass_kg": m,
                       **dict(zip(("ip_kgm2", "it_kgm2"), _disc(m, d_col, dj, 0.04)))})
    seal = next((s for s in rm["sections"] if "Seal" in s["label"]), None)
    d_seal = seal["od_m"] if seal else 1.05 * dj
    span = abs(rm["bearing_z_m"][1] - rm["bearing_z_m"][0])
    ccl = [{"label": s["label"], "z_m": 0.5 * (s["z0_m"] + s["z1_m"]), "diameter_m": s["od_m"]} for s in rm["sections"] if "Seal" in s["label"]]
    ccl += [{"label": f"Impeller {i['index'] + 1}", "z_m": z, "diameter_m": i["D1_eye_mm"] / 1e3 * 1.05} for i, z in zip(imps, imp_z)]
    out = {"sections": [dict(s) for s in rm["sections"]], "masses": masses, "bearing_z_m": list(rm["bearing_z_m"]), "bearing_span_m": span,
           "span_to_diameter": span / d_imp, "shaft_diameter_impellers_m": d_imp, "journal_diameter_m": dj, "journal_length_m": rm["journal_length_m"],
           "seal_diameter_m": d_seal, "coupling_diameter_m": rm["coupling_diameter_m"], "coupling_hub_z_m": 0.06 if coupling else 0.0,
           "torsion_min_diameter_m": (16 * torque / (math.pi * 0.15 * shaft_mat["yield_mpa"] * 1e6)) ** (1 / 3), "casing_torque_nm": torque,
           "balance_piston_diameter_m": d_seal,
           "thrust": {"gross_impeller_n": gross, "balance_piston_n": 0.0, "residual_n": gross, "design_swing_n": swing,
                      "thrust_bearing_load_n": design, "pad_area_m2": pad, "collar_diameter_m": d_col},
           "close_clearance_locations": ccl, "impeller_z_m": list(imp_z), "trace": rec, "overhung": True}
    if rm.get("journal_ld"):
        out["journal_ld"] = rm["journal_ld"]
    if gear:
        out["gear_force"] = {"z_m": gear["z_m"], "force_n": gear["force_n"]}
        out["torque_input_z_m"] = gear["z_m"]
    return out


def _rec(title: str, what):
    return record("mechanical.rotor", title, what,
                  assumptions=["Rotor layout from the machine geometry (Drawings); impeller mass properties from the impeller design, "
                               "scaled geometrically for the pinion impellers (mass ∝ s³, inertia ∝ s⁵, thrust ∝ s²)",
                               "No balance piston: the residual thrust is the sum of the impeller thrusts; swing allowance 30 % of the "
                               "sum of their magnitudes; thrust design load at least 2 kN"])


def analyse_machine(project, res: dict, gas, sizing: dict, shaft_mat: dict, imp_mat: dict, level: str, analyse_rotor) -> float:
    """Replaces res['casings'] with the analysed overhung rotor or pinion rotors and sets the torsional (and gear) results.
    Returns the extra oil heat load (kW) of the gear."""
    geo, placeholder = res["geometry"], res["casings"][0]
    db = project.design_basis
    imps = placeholder["impellers"]["impellers"]
    st_all = sizing["stages"]
    if geo["machine_type"] == "overhung":
        st = dict(st_all[placeholder["stages"][0]], direction=-1)
        imp = imps[0]
        N = sizing["speed_rpm"]
        P = st["power_kw"] * 1e3 * (1 + db.mechanical_loss_fraction)
        rm = geo["rotor_model"]
        z_imp = next(m["z_m"] for m in rm["masses"] if m["kind"] == "impeller")
        rec = _rec("Overhung rotor from the machine geometry", [rm["sections"]])
        rotor = full_rotor(rm, [imp], [-1], [z_imp], P / (N * math.pi / 30), project, shaft_mat, True, rec)
        rec.step("Overhang", r"a = z_{imp} - z_{b2}", {}, (z_imp - rotor["bearing_z_m"][1]) * 1e3, "mm", "a",
                 note="Impeller centre beyond the inboard bearing", ui="Overhang")
        cas = analyse_rotor(project, gas, dict(sizing, stages=[st]), [st], {**placeholder["impellers"], "impellers": [imp]}, rotor,
                            shaft_mat, imp_mat, N, level, label="Overhung rotor")
        if len(imps) > 1:      # not a valid overhung design (flagged by the geometry); the other impellers are kept for the impeller pages
            cas["impellers"] = placeholder["impellers"]
            cas["trace_note"] = "Only stage 1 is on the overhung rotor"
        res["casings"] = [cas]
        from compsuite.torsional.train import build_train, torsional_analysis
        res["torsional"] = torsional_analysis(project, build_train(project, rotor, sizing, shaft_mat), sizing, shaft_mat)
        _clear_note(geo)
        return 0.0

    # ---------------------------------------------------------------- integrally geared
    tr = project.train
    gb = geo["gearbox"]
    beta, alpha = math.radians(tr.gear_helix_angle_deg), math.radians(tr.gear_pressure_angle_deg)
    at = math.atan(math.tan(alpha) / math.cos(beta))
    casings, gear_rows = [], []
    by_index = {i["index"]: i for i in imps}
    for p in geo["pinions"]:
        N = p["speed_rpm"]
        w = N * math.pi / 30
        rm = p["rotor_model"]
        idx = [s - 1 for s in p["stages"]]
        stages = [dict(st_all[i], direction=1 if side == 0 else -1) for side, i in enumerate(idx)]
        pimps = [_scaled(by_index[i], d2 / by_index[i]["D2_mm"]) for i, d2 in zip(idx, p["D2_mm"])]
        imp_z = [next(m["z_m"] for m in rm["masses"] if m["label"] == f"Impeller {i + 1}") for i in idx]
        P = p["power_kw"] * 1e3 * (1 + db.mechanical_loss_fraction)
        T = P / w
        dp = p["pitch_diameter_mm"] / 1e3
        Ft = 2 * T / dp
        Fr, Fa = Ft * math.tan(at), Ft * math.tan(beta)
        Fn = math.hypot(Ft, Fr)
        th = math.radians(p["angle_deg"])
        fx, fy = -Fr * math.cos(th) - Ft * math.sin(th), -Fr * math.sin(th) + Ft * math.cos(th)
        gs = next(s for s in rm["sections"] if s["label"] == "Gear")
        zg = 0.5 * (gs["z0_m"] + gs["z1_m"])
        b1, b2 = rm["bearing_z_m"]
        f1, f2 = (b2 - zg) / (b2 - b1), (zg - b1) / (b2 - b1)
        rec = _rec(f"Pinion {p['pinion']} rotor from the machine geometry", [rm["sections"], p["stages"]])
        rec.assumptions.append("Gear mesh force on the pinion at the gear mid-plane, split to the bearings by lever arms and added "
                               "vectorially to the weight; bull gear turning counter-clockwise seen from the drive end")
        rotor = full_rotor(rm, pimps, [d["direction"] for d in stages], imp_z, T, project, shaft_mat, False, rec, {"z_m": zg, "force_n": Fn})
        rec.step("Gear tangential force", r"F_t = \frac{2\,T}{d_p}", {"T": (T, "N·m"), "d_p": (dp, "m")}, Ft / 1e3, "kN", "F_t", ui="Ft kN")
        rec.step("Gear separating force", r"F_r = F_t \tan\alpha_t", {"F_t": (Ft, "N"), r"\alpha_t": (math.degrees(at), "°")}, Fr / 1e3, "kN", "F_r")
        sub = dict(sizing, stages=stages, impeller_diameter_m=p["D2_mm"][0] / 1e3)
        cas = analyse_rotor(project, gas, sub, stages, {**placeholder["impellers"], "impellers": pimps}, rotor, shaft_mat, imp_mat, N, level,
                            extra_loads={"Bearing 1": (fx * f1, fy * f1), "Bearing 2": (fx * f2, fy * f2)}, label=f"Pinion {p['pinion']}")
        cas["pinion"] = p["pinion"]
        casings.append(cas)
        b = gb["face_width_mm"] / 1e3
        u = p["ratio"]
        K = Ft / (b * 1e3 * dp * 1e3) * (u + 1) / u
        gear_rows.append({k: float(v) if isinstance(v, float) else v for k, v in {"pinion": p["pinion"], "speed_rpm": N, "ratio": u, "power_kw": p["power_kw"], "torque_nm": T, "pitch_diameter_mm": dp * 1e3,
                          "tangential_kn": Ft / 1e3, "separating_kn": Fr / 1e3, "axial_kn": Fa / 1e3, "unit_load_n_mm": Ft / (b * 1e3),
                          "k_factor_n_mm2": K, "pitch_velocity_m_s": math.pi * dp * N / 60, "status": "pass" if K <= K_ALLOW else "attention"}.items()})
    res["casings"] = casings
    P_tot = float(sum(g["power_kw"] for g in gear_rows))
    loss = MESH_LOSS * P_tot
    res["gear"] = {"bull_gear_mm": gb["bull_gear_mm"], "bull_gear_rpm": gb["bull_gear_rpm"], "face_width_mm": gb["face_width_mm"],
                   "helix_angle_deg": tr.gear_helix_angle_deg, "pressure_angle_deg": tr.gear_pressure_angle_deg,
                   "transverse_pressure_angle_deg": math.degrees(at), "k_allow_n_mm2": K_ALLOW, "meshes": gear_rows,
                   "loss_kw": loss, "power_kw": P_tot}
    for g in gear_rows:
        geo["checks"].append({"item": "Gear mesh", "status": g["status"],
                              "text": f"Pinion {g['pinion']}: K-factor {g['k_factor_n_mm2']:.2f} N/mm² (usual limit {K_ALLOW:g}), "
                                      f"unit load {g['unit_load_n_mm']:.0f} N/mm, axial {g['axial_kn']:.1f} kN to the thrust collars"})
    from compsuite.torsional.train import geared_train, torsional_analysis
    train = geared_train(project, geo["pinions"], casings, gb, shaft_mat)
    res["torsional"] = torsional_analysis(project, train, dict(sizing, speed_rpm=geo["pinions"][0]["speed_rpm"],
                                                                driver_rating_kw=sizing["driver_rating_kw"]), shaft_mat)
    _clear_note(geo)
    return loss


def _clear_note(geo: dict) -> None:
    geo["analysis_note"] = None
    geo["checks"] = [c for c in geo["checks"] if c["item"] != "Analysis"]
