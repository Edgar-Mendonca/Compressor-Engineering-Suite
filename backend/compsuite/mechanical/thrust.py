"""Rotor axial thrust: impellers, balance piston (or the centre drum of a back-to-back rotor), coupling friction and
thrust-bearing checks.

Impeller thrust (simple method): stage pressure rise acting on the annulus between
the eye seal and the shaft, plus the inlet momentum, F = dp * pi/4 (D_eye^2 - d^2) + m c1.
Gear-coupling friction thrust: Fa = mu * 2 T / D_pitch with mu 0.15-0.30 (locks under torque).
Thrust bearing: load <= 50 % of rating, collar peripheral speed <= 190 m/s.
Diaphragm differential pressure per stage, with the last diaphragms usually the highest.
"""

from __future__ import annotations

import math

from compsuite.core.trace import record


def impeller_thrust(dp_pa: float, d_eye_seal_m: float, d_shaft_m: float, m_dot: float = 0.0, c1: float = 0.0) -> float:
    return dp_pa * math.pi / 4 * (d_eye_seal_m**2 - d_shaft_m**2) + m_dot * c1


def coupling_friction_thrust(torque_nm: float, pitch_d_m: float, mu: tuple[float, float] = (0.15, 0.30)) -> tuple[float, float]:
    ft = 2 * torque_nm / pitch_d_m
    return mu[0] * ft, mu[1] * ft


def _steps(rec, rows, impellers, stages, d, m_dot, total, th, fa, T, d_cpl, ctype, load, rating, rating_n, v_c, n_mcs) -> None:
    rec.sym(**{r"\Delta p": ("Stage pressure rise", "Pa"), "P_{in}": ("Stage inlet pressure", "Pa"), "P_{out}": ("Stage outlet pressure", "Pa"),
               "D_1": ("Impeller eye diameter", "m"), "D_s": ("Eye seal diameter", "m"), "d": ("Shaft diameter at the impellers", "m"),
               r"\dot m": ("Mass flow", "kg/s"), "c_1": ("Inlet meridional velocity", "m/s"), "F_i": ("Impeller thrust", "N"),
               "F_g": ("Gross impeller thrust", "N"), "F_{bp}": ("Balance piston force", "N"), "F_r": ("Residual thrust", "N"),
               "F_{sw}": ("Thrust swing allowance", "N"), r"\mu": ("Coupling tooth friction coefficient", "-"), "T": ("Casing torque", "N·m"),
               "D_p": ("Gear coupling pitch diameter", "m"), "d_c": ("Coupling hub diameter", "m"), "F_a": ("Coupling friction thrust", "N"),
               "F_L": ("Thrust bearing load", "N"), "F_R": ("Thrust bearing rating", "N"), "A_p": ("Thrust pad area", "m²"),
               "D_c": ("Thrust collar diameter", "m"), "N": ("Maximum continuous speed", "rpm"), "v_c": ("Collar peripheral speed", "m/s"),
               "d_{bp}": ("Balance piston diameter", "m"), "d_s": ("Seal sleeve diameter", "m"), "F_{a,max}": ("Upper coupling friction thrust", "N"),
               "F_{R,user}": ("Rating set by the user", "N"), r"\Delta p_i": ("Pressure rise across diaphragm i", "Pa")})
    for i, (r, imp, st) in enumerate(zip(rows, impellers, stages)):
        dp = r["dp_bar"] * 1e5
        rec.step("Stage pressure rise", r"\Delta p = P_{out} - P_{in}", {"P_{out}": (st["P_out_bara"] * 1e5, "Pa"), "P_{in}": (st["P_in_bara"] * 1e5, "Pa")},
                 r["dp_bar"], "bar", r"\Delta p", row=i, ui="Δp bar")
        rec.step("Eye seal diameter", r"D_s = 1.02\,D_1", {"D_1": (imp["D1_eye_mm"] / 1e3, "m")}, r["eye_seal_mm"], "mm", "D_s", row=i, ui="Eye seal mm")
        rec.step("Impeller thrust", r"F_i = \Delta p\,\frac{\pi}{4}\,(D_s^2 - d^2) + \dot m\,c_1",
                 {r"\Delta p": (dp, "Pa"), "D_s": (r["eye_seal_mm"] / 1e3, "m"), "d": (d, "m"), r"\dot m": (r["mass_flow_kg_s"], "kg/s"),
                  "c_1": (imp.get("inlet_cm_m_s", 0.0), "m/s")}, r["thrust_kn"], "kN", "F_i", row=i, ui="Thrust kN")
    rec.step("Gross impeller thrust", r"F_g = \sum F_i", {}, total / 1e3, "kN", "F_g",
             note=f"Simple sum of the impeller table; the rotor layout uses {th['gross_impeller_n'] / 1e3:.1f} kN from the impeller design", ui="Gross impeller thrust (simple / model)")
    if th.get("balance_element") == "centre_drum":
        # 0.7.11: back-to-back rotor whose balance piston is the centre drum: no separate piston, the drum between the two section
        # discharges takes its annulus off the two back faces next to it (mechanical.rotor.centre_drum)
        rec.sym(**{"F_{cd}": ("Centre drum force (positive toward the coupling)", "N")})
        rec.step("Centre drum force", r"F_{cd} = -(s_a\,\bar p_a + s_b\,\bar p_b)\,\frac{\pi}{4}\,(d_{cd}^2 - d_h^2)", {}, th["centre_drum_n"] / 1e3, "kN",
                 "F_{cd}", note="From the rotor layout: the two sections' back-cavity pressures at the centre drum on its annulus over the impeller "
                                "hubs; no separate balance piston (seals.balance_piston_role = centre drum)", ui="Centre drum")
        rec.step("Residual thrust", r"F_r = F_g + F_{cd},\quad F_{sw} = 0.3\,|F_g|",
                 {"F_g": (th["gross_impeller_n"], "N"), "F_{cd}": (th["centre_drum_n"], "N")}, th["residual_n"] / 1e3, "kN", "F_r",
                 note=f"Design swing {th['design_swing_n'] / 1e3:.1f} kN", ui="Residual / design swing")
    else:
        rec.step("Balance piston force", r"F_{bp} = \Delta p\,\frac{\pi}{4}\,(d_{bp}^2 - d_s^2)", {}, th["balance_piston_n"] / 1e3, "kN", "F_{bp}",
                 note="From the rotor layout (discharge minus suction pressure on the piston annulus)", ui="Balance piston")
        rec.step("Residual thrust", r"F_r = F_g - F_{bp},\quad F_{sw} = 0.3\,|F_g|",
                 {"F_g": (th["gross_impeller_n"], "N"), "F_{bp}": (th["balance_piston_n"], "N")}, th["residual_n"] / 1e3, "kN", "F_r",
                 note=f"Design swing {th['design_swing_n'] / 1e3:.1f} kN", ui="Residual / design swing")
    if ctype == "gear":
        rec.step("Coupling friction thrust", r"F_a = \mu\,\frac{2\,T}{D_p},\quad D_p = 1.6\,d_c,\quad \mu = 0.15 \ldots 0.30",
                 {"T": (T, "N·m"), "d_c": (d_cpl, "m")}, fa[1] / 1e3, "kN", "F_a", note=f"Range {fa[0] / 1e3:.1f} to {fa[1] / 1e3:.1f} kN; upper value used", ui="Coupling friction")
    else:
        rec.step("Coupling friction thrust", "F_a = 0", {}, 0.0, "kN", "F_a", note="Disc and diaphragm couplings pass almost no thrust", ui="Coupling friction")
    rec.step("Thrust bearing load", r"F_L = |F_r| + F_{sw} + F_{a,max}",
             {"F_r": (th["residual_n"], "N"), "F_{sw}": (th["design_swing_n"], "N"), "F_a": (fa[1], "N")}, load / 1e3, "kN", "F_L", ui="Bearing load / rating")
    if rating_n:
        rec.step("Thrust bearing rating", "F_R = F_{R,user}", {}, rating / 1e3, "kN", "F_R", note="Set by the user")
    elif th.get("_film_cap"):
        rec.step("Thrust bearing rating", r"F_R = W_{cap}", {}, rating / 1e3, "kN", "F_R",
                 note="Load capacity of the active face from the film analysis (minimum film / babbitt temperature limit)")
    else:
        rec.step("Thrust bearing rating", r"F_R = A_p \cdot 4.8\ \mathrm{MPa}", {"A_p": (th["pad_area_m2"], "m²")}, rating / 1e3, "kN", "F_R",
                 note="Pad area sized for the design load at half the rating")
    rec.step("Thrust bearing load ratio", "F_L / F_R", {"F_L": (load, "N"), "F_R": (rating, "N")}, load / rating, "", "", ui="Thrust bearing load / rating")
    rec.step("Collar peripheral speed", r"v_c = \frac{\pi\,D_c\,N}{60}", {"D_c": (th["collar_diameter_m"], "m"), "N": (n_mcs, "rpm")}, v_c, "m/s", "v_c",
             ui=["Collar speed", "Thrust collar peripheral speed"])
    k = max(range(len(rows)), key=lambda j: rows[j]["diaphragm_dp_bar"])
    rec.step("Largest diaphragm pressure difference", r"\max_i \Delta p_i", {}, rows[k]["diaphragm_dp_bar"], "bar", r"\Delta p", note=f"Stage {k + 1}", ui="Max diaphragm Δp")


def thrust_analysis(rotor: dict, impellers: list[dict], stages: list[dict], speeds: dict, m_dot: float,
                    coupling_type: str = "disc", rating_n: float | None = None, design=None, criteria=None) -> dict:
    """Thrust balance and thrust-bearing checks. With the bearing design and criteria (0.7.10) the tilting-pad thrust bearing is
    analysed (bearings.thrust_film): film, pad temperatures, load capacity of both faces, loss and oil flow; the capacity of the
    active face is the rating the load is checked against."""
    rec = record("mechanical.thrust", "Axial thrust: impellers, balance piston, coupling friction, thrust bearing",
                 [rotor["thrust"], coupling_type],
                 assumptions=["Impeller thrust: stage pressure rise on the eye-seal annulus plus inlet momentum",
                              "Gear coupling locks under torque: friction thrust mu 0.15-0.30; disc/diaphragm couplings ~0",
                              "Thrust-bearing rating = load capacity of the active face from the tilting-pad film analysis (minimum film or "
                              "75/75 babbitt temperature limit), else pad area x twice the allowable unit load",
                              "Thrust pads pitch about their pivot line (roll not modelled); laminar adiabatic film, hot-oil carry-over as the journal "
                              "pads; the two faces share the axial float",
                              "Reverse (surge / start-up) load: the swing allowance plus the coupling friction against the residual thrust"],
                 references=["Hanlon, Compressor Handbook (2001) ch. 3, thrust balance and couplings", "API 617 8th ed., thrust bearings",
                             "Khonsari & Booser, Applied Tribology, 3rd ed. (2017): tilting-pad thrust film and temperature",
                             "API 670 5th ed.: thrust pad temperature sensors at the 75/75 location"])
    d = rotor["shaft_diameter_impellers_m"]
    rows, total = [], 0.0
    for imp, st in zip(impellers, stages):
        dp = (st["P_out_bara"] - st["P_in_bara"]) * 1e5
        m_st = st.get("mass_flow_kg_s", m_dot)       # each impeller passes its own section's flow (a bundle: after a side stream)
        F = impeller_thrust(dp, imp["D1_eye_mm"] / 1e3 * 1.02, d, m_st, imp.get("inlet_cm_m_s", 0.0)) * st.get("direction", 1)
        total += F
        rows.append({"impeller": imp["index"] + 1, "dp_bar": dp / 1e5, "eye_seal_mm": imp["D1_eye_mm"] * 1.02, "thrust_kn": F / 1e3,
                     "diaphragm_dp_bar": dp / 1e5, "mass_flow_kg_s": m_st})
    T = rotor["casing_torque_nm"]
    d_cpl = rotor["coupling_diameter_m"]
    fa = coupling_friction_thrust(T, 1.6 * d_cpl) if coupling_type == "gear" else (0.0, 0.0)
    th = rotor["thrust"]
    residual = th["residual_n"]
    load = abs(residual) + th["design_swing_n"] + fa[1]
    reverse = max(th["design_swing_n"] + fa[1] - abs(residual), 0.0)
    film = None
    if design is not None and criteria is not None:
        from compsuite.bearings.thrust_film import thrust_bearing
        film = thrust_bearing(th, rotor["journal_diameter_m"], design, criteria, speeds["mcs_rpm"] * math.pi / 30, load, reverse)
    cap = film["active"]["capacity_kn"] * 1e3 if film and film["active"]["capacity_kn"] and math.isfinite(film["active"]["capacity_kn"]) else None
    rating = rating_n or cap or th["pad_area_m2"] * 2.4e6 * 2  # user rating, else the film capacity, else pad area at twice 2.4 MPa
    frac = criteria.thrust_load_fraction_max if criteria is not None else 0.5
    collar_speed = math.pi * th["collar_diameter_m"] * speeds["mcs_rpm"] / 60
    checks = [{"check": "Thrust bearing load / rating", "criterion": f"<= {frac:.2f}", "value": load / rating, "status": "pass" if load / rating <= frac else "fail",
               "reference": "API 617 8th ed. bearings clause: thrust bearing at most 50 % of the ultimate load rating"},
              {"check": "Thrust collar peripheral speed", "criterion": "<= 190 m/s", "value": collar_speed,
               "status": "pass" if collar_speed <= 190 else "fail"}]
    if film:
        a, r = film["active"], film["reverse"]
        lim = film["limits"]
        if a.get("h_min_um") is not None:
            checks.append({"check": "Thrust minimum film (active face)", "criterion": f">= {lim['min_film_um']:g} um", "value": a["h_min_um"],
                           "status": "pass" if a["h_min_um"] >= lim["min_film_um"] else "fail", "reference": "Khonsari & Booser (thrust film limits) / vendor practice"})
            checks.append({"check": "Thrust pad babbitt temperature 75/75 (active face)", "criterion": f"<= {lim['babbitt_c']:g} degC",
                           "value": a["babbitt_75_75_c"], "status": "pass" if a["babbitt_75_75_c"] <= lim["babbitt_c"] else "fail",
                           "reference": "API 670 5th ed. (RTD at 75/75) / API 617 8th ed. bearing temperature"})
        if r["load_kn"] > 0 and r.get("load_fraction") is not None:
            checks.append({"check": "Reverse thrust load / capacity (inactive face)", "criterion": f"<= {frac:.2f}", "value": r["load_fraction"],
                           "status": "pass" if r["load_fraction"] <= frac else "fail",
                           "reference": "API 617 8th ed. bearings clause: thrust bearing rated for both directions"})
    _steps(rec, rows, impellers, stages, d, m_dot, total, th | {"_film_cap": bool(cap and not rating_n)}, fa, T, d_cpl, coupling_type, load, rating, rating_n,
           collar_speed, speeds["mcs_rpm"])
    if film:
        rec.step("Reverse thrust load", r"F_{rev} = \max(F_{sw} + F_{a,max} - |F_r|,\ 0)", {"F_{sw}": (th["design_swing_n"], "N"), "F_{a,max}": (fa[1], "N"),
                 "F_r": (residual, "N")}, reverse / 1e3, "kN", "F_{rev}", note="Surge / start-up: the swing allowance acting against the residual thrust "
                 "loads the inactive face", ui="Reverse load kN")
        film.pop("_doc")(rec)
    for c in checks:
        if c["status"] == "fail":
            rec.warn(f"{c['check']}: {c['value']:.2f} ({c['criterion']})")
    return {"impellers": rows, "gross_simple_kn": total / 1e3, "gross_model_kn": th["gross_impeller_n"] / 1e3,
            "balance_piston_kn": th["balance_piston_n"] / 1e3, "centre_drum_kn": th.get("centre_drum_n", 0.0) / 1e3,
            "balance_element": th.get("balance_element", "balance_piston"), "residual_kn": residual / 1e3, "swing_kn": th["design_swing_n"] / 1e3,
            "coupling_type": coupling_type, "coupling_friction_kn": [fa[0] / 1e3, fa[1] / 1e3], "bearing_load_kn": load / 1e3,
            "bearing_rating_kn": rating / 1e3, "load_ratio": load / rating, "collar_speed_m_s": collar_speed,
            "max_diaphragm_dp_bar": max(r["diaphragm_dp_bar"] for r in rows), "checks": checks, "trace": rec,
            "reverse_load_kn": reverse / 1e3, "film": film, **({"loss_kw": film["loss_kw"], "oil_flow_lpm": film["oil_flow_lpm"], "oil_out_c": film["oil_out_c"]} if film else {})}
