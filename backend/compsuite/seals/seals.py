"""Seal calculations.

* Labyrinth leakage: Martin (1908) formula with Hodkinson (1939)
  carry-over factor and an orifice discharge coefficient; last-tooth
  choking check.
* Aerodynamic cross-coupling per stage: modified Wachel formula as used for
  API 617 Level I screening, q = Bc * T / (Dc * Hc) * (rho_d / rho_s), with
  T the stage torque (equivalent to Bc*C*P/(Dc*Hc*N) in API units).
* Dry gas seals: leakage scaled from a vendor reference point
  (leakage ~ p^1.5 is typical of spiral-groove seals; replace with vendor
  curves), and seal-gas conditioning checks: superheat margin above the
  hydrocarbon/water dew point and Joule-Thomson cooling across the seal
  faces (isenthalpic expansion on the real-gas model).
"""

from __future__ import annotations

import logging

import math

from compsuite.core.trace import record
from compsuite.core.units import R
from compsuite.thermo.backends import stage_gas


def hodkinson_carry_over(n_teeth: int, clearance: float, pitch: float) -> float:
    ratio = (n_teeth - 1) / n_teeth * (clearance / pitch) / ((clearance / pitch) + 0.02)
    return 1.0 / math.sqrt(1.0 - ratio)


def labyrinth_clearance(diameter: float) -> float:
    """Radial clearance of a see-through labyrinth with metal (aluminium alloy) teeth on the stationary part running on a steel
    rotor land, when none is entered: diametral 0.0025 D + 0.1 mm, halved.

    Basis (reviewed 0.7.6): API 617 sets no labyrinth clearance; it leaves the value to the vendor (stated on the datasheet) and
    asks that the rotor response stays inside the running clearance. Vendor practice for such labyrinths at eye, interstage,
    division wall and balance piston is a clearance that grows about linearly with the diameter, roughly 2 to 2.5 um per mm on
    the diameter, plus about 0.1 mm for assembly eccentricity and the bearing clearance. This rule is the upper end of that range
    (a conservative, i.e. high, leakage estimate). Abradable stators (teeth on the rotor cutting their own path) and honeycomb / hole-pattern
    seals run at roughly half these clearances: enter those clearances (seals.labyrinth_clearance_mm,
    balance_piston_clearance_mm)."""
    return (0.0025 * diameter + 1e-4) / 2


def labyrinth_leakage(p_up: float, p_down: float, T_up: float, mw: float, Z: float, diameter: float, clearance: float,
                      n_teeth: int, pitch: float, cd: float = 0.71) -> dict:
    area = math.pi * diameter * clearance
    rs = R / (mw / 1000.0)
    pr = p_down / p_up
    martin = math.sqrt((1 - pr**2) / (n_teeth - math.log(pr)))
    gamma = hodkinson_carry_over(n_teeth, clearance, pitch)
    m_dot = cd * gamma * area * p_up / math.sqrt(Z * rs * T_up) * martin
    # Choking check at the last tooth (Egli): critical ratio from the isentropic limit (k ~ 1.3).
    choked = pr < 0.55 and n_teeth <= 4
    return {"mass_flow_kg_s": m_dot, "area_m2": area, "carry_over": gamma, "martin_factor": martin, "last_tooth_choked": choked}


def wachel_cross_coupling(power_w: float, omega: float, dc: float, hc: float, rho_d: float, rho_s: float,
                          bc: float = 3.0) -> float:
    torque = power_w / omega
    return bc * torque / (dc * hc) * (rho_d / rho_s)


def dgs_leakage(p_seal: float, ref_leak_nm3_h: float, ref_p: float, speed_ratio: float = 1.0) -> float:
    return ref_leak_nm3_h * (p_seal / ref_p) ** 1.5 * speed_ratio**0.3


def seal_gas_conditioning(gas, p_supply: float, T_supply: float, p_vent: float, margin_c: float, n: int = 8) -> dict:
    """Dew point and Joule-Thomson checks for primary seal gas along the
    isenthalpic expansion path from supply to vent pressure.

    Above the cricondenbar no dew point exists at supply pressure, so the
    limiting value is the highest dew temperature found between vent and
    supply pressure (API 692 practice: keep margin to the phase envelope
    along the whole expansion path).
    """
    import numpy as np
    h = gas.h(T_supply, p_supply)
    path = []
    T_guess = T_supply
    for P in np.geomspace(p_supply, max(p_vent, 1.05e5), n):
        T = gas.T_from_hP(h, P, T_guess)
        T_guess = T
        try:
            dews = gas.dew_points(P)
        except Exception as exc:  # noqa: BLE001 - phase solver may fail near critical; report as unknown
            logging.getLogger(__name__).warning("fallback at seals.py:75: %s", exc)
            dews = []
        dew = max(dews) if dews else None
        path.append({"P_bara": P / 1e5, "T_c": T - 273.15, "dew_c": dew - 273.15 if dew else None,
                     "margin_c": (T - dew) if dew else None})
    wdp = gas.water_dew_point(p_supply) if hasattr(gas, "water_dew_point") else None
    margins = [pt["margin_c"] for pt in path if pt["margin_c"] is not None]
    hc_dew = max((pt["dew_c"] for pt in path if pt["dew_c"] is not None), default=None)
    out = {"supply_pressure_bara": p_supply / 1e5, "supply_temperature_c": T_supply - 273.15,
           "temperature_after_expansion_c": path[-1]["T_c"], "hydrocarbon_dew_point_c": hc_dew,
           "water_dew_point_c": wdp - 273.15 if wdp else None, "expansion_path": path}
    limiting = max([d for d in (hc_dew, out["water_dew_point_c"]) if d is not None], default=None)
    min_path_margin = min(margins) if margins else None
    if out["water_dew_point_c"] is not None:
        wm = out["supply_temperature_c"] - out["water_dew_point_c"]
        min_path_margin = wm if min_path_margin is None else min(min_path_margin, wm)
    out["required_supply_temperature_c"] = (limiting + margin_c) if limiting is not None else None
    out["superheat_margin_c"] = min_path_margin
    out["heater_required"] = bool(min_path_margin is not None and min_path_margin < margin_c)
    out["condensation_risk_after_expansion"] = bool(min_path_margin is not None and min_path_margin < 0)
    return out


CORE_ROTATION = 0.5   # gas core of the impeller side cavities turns at K * omega (the same K as the impeller thrust model)


def cavity_pressure(p2: float, rho2: float, omega: float, r2: float, r: float, k: float = CORE_ROTATION) -> float:
    """Static pressure at radius r in an impeller side cavity (Pa).

    The gas between the rotating disc (or cover) and the stationary wall turns as a solid core at k*omega (k about 0.4-0.5
    without strong through-flow; the classical rotating-disc result, see Lüdtke ch. 5 and Aungier ch. 9 for the side-cavity
    model). The radial equilibrium dp/dr = rho (k omega)^2 r, integrated inward from the impeller exit (p2 at r2) with the
    exit density, gives p(r) = p2 - rho2 (k omega)^2 (r2^2 - r^2) / 2."""
    return p2 - 0.5 * rho2 * (k * omega) ** 2 * (r2**2 - r**2)


def labyrinth_between(p_a: float, T_a: float, p_b: float, T_b: float, mw: float, gas, diameter: float, clearance: float,
                      n_teeth: int, pitch: float) -> dict:
    """Labyrinth between side a (nominal upstream) and side b. When p_b > p_a the flow runs from b to a: computed that way
    and reported as reversed (never forced to the nominal direction)."""
    rev = p_b > p_a
    pu, tu, pd = (p_b, T_b, p_a) if rev else (p_a, T_a, p_b)
    if pd >= pu:
        out = {"mass_flow_kg_s": 0.0, "area_m2": math.pi * diameter * clearance, "carry_over": hodkinson_carry_over(n_teeth, clearance, pitch),
               "martin_factor": 0.0, "last_tooth_choked": False}
    else:
        out = labyrinth_leakage(pu, pd, tu, mw, gas.z(tu, pu), diameter, clearance, n_teeth, pitch)
    return {**out, "reversed": rev, "p_up": pu, "p_down": pd, "T_up": tu, "p_a": p_a, "p_b": p_b, "diameter_m": diameter, "clearance_m": clearance}


def seal_layout(stages: list[dict], rotor: dict, machine_type: str = "between_bearing") -> dict:
    """Which seal sits behind each impeller, from the machine arrangement (the data the geometry model is built from:
    stage sections and flow directions, the rotor's impeller positions and its section labels).

    * Between-bearing: an interstage (diaphragm shaft) seal behind every impeller except the last of a section. Between two
      sections the rotor carries a division wall (flow directions differ, back-to-back: the two section discharges face each
      other) or, in-line, an intermediate diaphragm (section discharge to the next section inlet). Behind the last impeller in
      the rotor: the balance piston when the rotor has one, else the shaft-end seal.
    * Overhung and integrally geared: every impeller sits on a shaft end; its back disc faces the shaft-end (process-side)
      seal; no interstage seals, no division wall, no balance piston.
    Returns {"back": [kind per stage], "boundaries": [{"kind", "a", "b"}], "balance_piston": bool, "piston_stage": k or None,
    "piston_face": "back" | "eye"}."""
    n = len(stages)
    labels = [sx["label"] for sx in rotor.get("sections", [])]
    has_bp = "Balance piston" in labels and machine_type == "between_bearing"
    if machine_type != "between_bearing":
        return {"back": ["shaft end seal"] * n, "boundaries": [], "balance_piston": False, "piston_stage": None, "piston_face": None}
    back = ["interstage"] * n
    bounds = []
    for k in range(n):
        if k == n - 1 or stages[k + 1]["section"] != stages[k]["section"]:
            back[k] = None
    secs = sorted({st["section"] for st in stages})
    last = {q: max(k for k in range(n) if stages[k]["section"] == q) for q in secs}
    first = {q: min(k for k in range(n) if stages[k]["section"] == q) for q in secs}
    for qa, qb in zip(secs, secs[1:]):
        da, db = stages[first[qa]].get("direction", 1), stages[first[qb]].get("direction", 1)
        if da != db:
            bounds.append({"kind": "division_wall", "a": last[qa], "b": last[qb]})
            back[last[qa]] = back[last[qb]] = "division wall"
        else:
            bounds.append({"kind": "intermediate_diaphragm", "a": last[qa], "b": first[qb]})
            back[last[qa]] = "intermediate diaphragm"
    z = rotor.get("impeller_z_m") or list(range(n))
    k_end = max(range(n), key=lambda k: z[k]) if n else None        # impeller next to the NDE end (balance piston side)
    face = None
    if k_end is not None:
        face = "back" if stages[k_end].get("direction", 1) > 0 else "eye"
        if face == "back" and back[k_end] is None:
            back[k_end] = "balance piston" if has_bp else "shaft end seal"
    back = [b or "shaft end seal" for b in back]
    return {"back": back, "boundaries": bounds, "balance_piston": has_bp, "piston_stage": k_end, "piston_face": face}


def _stage_steps(rec, i, st, imp, sx, nxt, eye, inter, q, m, omega, sd, mw, gas) -> None:
    if i == 0:
        rec.sym(**{"D_1": ("Impeller eye diameter", "m"), "D_e": ("Eye seal diameter", "m"), "D": ("Seal diameter", "m"), "c": ("Radial seal clearance", "m"),
                   "A": ("Leakage area", "m²"), "C_d": ("Discharge coefficient", "-"), r"\gamma": ("Carry-over factor", "-"),
                   "p_u": ("Upstream pressure", "Pa"), "p_d": ("Downstream pressure", "Pa"), "T_u": ("Upstream temperature", "K"),
                   "Z": ("Compressibility factor upstream", "-"), "R_s": ("Specific gas constant", "J/(kg K)"), "N": ("Number of teeth", "-"),
                   "s": ("Tooth pitch", "m"), r"\dot m": ("Leakage mass flow", "kg/s"), r"\dot m_c": ("Compressor mass flow", "kg/s"),
                   "P_{in}": ("Stage inlet pressure", "Pa"), "P_{out}": ("Stage outlet pressure", "Pa"), "B_c": ("Wachel constant", "-"),
                   "P_s": ("Stage power", "W"), r"\omega": ("Shaft angular speed", "rad/s"), "D_c": ("Impeller tip diameter", "m"),
                   "H_c": ("Impeller tip width", "m"), r"\rho_d": ("Stage outlet density", "kg/m³"), r"\rho_s": ("Stage inlet density", "kg/m³"),
                   "q": ("Aerodynamic cross-coupled stiffness", "N/m"), "q_i": ("Stage cross-coupled stiffness", "N/m"),
                   "q_{seal}": ("Extra cross-coupling given for the seals", "N/m"), "Q_a": ("Total cross-coupled stiffness", "N/m"),
                   "d_h": ("Impeller hub diameter", "m"), "c_{user}": ("Clearance set by the user", "m"),
                   "p_2": ("Impeller exit static pressure", "Pa"), r"\rho_2": ("Gas density at the impeller exit", "kg/m³"),
                   "K": ("Core rotation factor of the side cavity (gas core turns at K ω)", "-"), "r_2": ("Impeller tip radius", "m"),
                   "r_e": ("Eye seal radius", "m"), "r_h": ("Shaft seal (hub land) radius", "m"), "r": ("Seal radius", "m"),
                   "p_f": ("Front (cover) cavity pressure at the eye seal", "Pa"), "p_b": ("Back (disc) cavity pressure at the seal", "Pa"),
                   "p_1": ("Eye static pressure", "Pa"), r"p_{1,next}": ("Eye static pressure of the next impeller", "Pa")})
    rs = R / (mw / 1000.0)
    r2 = imp["D2_mm"] / 2e3
    d_eye, c = eye["diameter_m"], eye["clearance_m"]
    rec.step("Eye seal diameter", r"D_e = 1.05\,D_1", {"D_1": (imp["D1_eye_mm"] / 1e3, "m")}, d_eye * 1e3, "mm", "D_e", row=i, ui="Eye Ø mm")
    if sd.labyrinth_clearance_mm:
        rec.step("Eye seal clearance", "c = c_{user}", {}, c * 1e3, "mm", "c", row=i, ui="Clearance mm")
    else:
        rec.step("Eye seal clearance", r"c = \tfrac{1}{2}\,(0.0025\,D + 0.1\ \mathrm{mm})", {"D": (d_eye, "m")}, c * 1e3, "mm", "c", row=i, ui="Clearance mm")
    rec.step("Front cavity pressure at the eye seal", r"p_f = p_2 - \tfrac12\,\rho_2\,(K\omega)^2\,(r_2^2 - r_e^2)",
             {"p_2": (sx["p2_bara"] * 1e5, "Pa"), r"\rho_2": (sx["rho2_kg_m3"], "kg/m³"), "K": CORE_ROTATION, r"\omega": (omega, "rad/s"),
              "r_2": (r2, "m"), "r_e": (d_eye / 2, "m")}, eye["p_a"] / 1e5, "bara", "p_f", row=i,
             note="Gas core in the cover-side cavity turns at K ω; the pressure falls inward from the impeller exit static pressure (forced vortex)")
    rec.step("Eye seal leakage", r"\dot m = C_d\,\gamma\,\pi D c\,\frac{p_u}{\sqrt{Z\,R_s\,T_u}}\,\sqrt{\frac{1 - (p_d/p_u)^2}{N - \ln(p_d/p_u)}},\quad"
             r" \gamma = \left(1 - \frac{N-1}{N}\,\frac{c/s}{c/s + 0.02}\right)^{-1/2}",
             {"C_d": 0.71, "D": (d_eye, "m"), "c": (c, "m"), "p_u": (eye["p_up"], "Pa"), "p_d": (eye["p_down"], "Pa"), "T_u": (eye["T_up"], "K"),
              "Z": gas.z(eye["T_up"], eye["p_up"]), "R_s": (rs, "J/(kg K)"), "N": sd.labyrinth_teeth, "s": (sd.labyrinth_pitch_mm / 1e3, "m"),
              r"\gamma": eye["carry_over"], r"\dot m_c": (m, "kg/s")}, 100 * eye["mass_flow_kg_s"] / m, "%", r"\dot m", row=i,
             note=f"{eye['mass_flow_kg_s']:.4f} kg/s; front cavity p_f to the eye static pressure p_1 = {sx['p1_bara']:.3f} bara"
                  + (" — REVERSED: the eye is at the higher pressure, gas flows from the eye into the cavity" if eye["reversed"] else ""), ui="Eye leak %")
    if inter is not None:
        rec.step("Back cavity pressure at the shaft seal", r"p_b = p_2 - \tfrac12\,\rho_2\,(K\omega)^2\,(r_2^2 - r_h^2)",
                 {"p_2": (sx["p2_bara"] * 1e5, "Pa"), r"\rho_2": (sx["rho2_kg_m3"], "kg/m³"), "K": CORE_ROTATION, r"\omega": (omega, "rad/s"),
                  "r_2": (r2, "m"), "r_h": (inter["diameter_m"] / 2, "m")}, inter["p_a"] / 1e5, "bara", "p_b", row=i,
                 note="Disc-side cavity behind the impeller, forced vortex at K ω down to the diaphragm bore")
        rec.step("Interstage leakage", r"\dot m = C_d\,\gamma\,\pi D c\,\frac{p_u}{\sqrt{Z\,R_s\,T_u}}\,\sqrt{\frac{1 - (p_d/p_u)^2}{N - \ln(p_d/p_u)}}",
                 {"C_d": 0.71, "D": (inter["diameter_m"], "m"), "c": (inter["clearance_m"], "m"), "p_u": (inter["p_up"], "Pa"),
                  "p_d": (inter["p_down"], "Pa"), "T_u": (inter["T_up"], "K"), "Z": gas.z(inter["T_up"], inter["p_up"]), "R_s": (rs, "J/(kg K)"),
                  "N": sd.labyrinth_teeth, r"\gamma": inter["carry_over"], "A": (inter["area_m2"], "m²"), r"p_{1,next}": (inter["p_b"], "Pa")},
                 inter["mass_flow_kg_s"], "kg/s", r"\dot m", row=i,
                 note=(f"Diaphragm shaft seal: back cavity of impeller {st['index'] + 1} to the eye of impeller {nxt}"
                       + (" — REVERSED: the next eye is at the higher pressure (the diffuser and return channel recover more than the "
                          "cavity swirl leaves); gas flows from the next eye into the back cavity and round the diffuser again"
                          if inter["reversed"] else "")), ui="Interstage kg/s")
    rec.step("Stage cross-coupled stiffness", r"q = B_c\,\frac{P_s/\omega}{D_c\,H_c}\,\frac{\rho_d}{\rho_s}",
             {"B_c": 3.0, "P_s": (st["power_kw"] * 1e3, "W"), r"\omega": (omega, "rad/s"), "D_c": (imp["D2_mm"] / 1e3, "m"),
              "H_c": (imp["b2_mm"] / 1e3, "m"), r"\rho_d": (st["rho_out"], "kg/m³"), r"\rho_s": (st["rho_in"], "kg/m³")}, q / 1e6, "MN/m", "q", row=i, ui="Wachel q MN/m")


def _end_steps(rec, end, sd, P1, P_d, T_d, d_ps, gas) -> None:
    cond = end["conditioning"]
    rec.sym(**{"p_{seal}": ("Pressure at the shaft-end seal", "Pa"), "P_1": ("Suction pressure", "Pa"), "Q_{ref}": ("Vendor reference leakage", "Nm³/h"),
               "p_{ref}": ("Vendor reference pressure", "Pa"), "Q_l": ("Primary leakage per seal", "Nm³/h"), r"\rho_n": ("Gas density at 0 °C, 1.013 bar", "kg/m³"),
               r"\rho_{seal}": ("Gas density at seal pressure", "kg/m³"), "d_{ps}": ("Process-side labyrinth diameter", "m"),
               r"\dot m_{sg}": ("Seal gas supply mass flow", "kg/s"), "T_{dew}": ("Hydrocarbon dew temperature", "°C"), "T_{sup}": ("Seal gas supply temperature", "°C"),
               "P_d": ("Discharge (seal gas supply) pressure", "Pa"), "p_v": ("Seal vent pressure", "Pa"), "T_{exp}": ("Temperature after expansion", "°C"),
               r"\Delta T_{sh}": ("Superheat margin", "K"), "h": ("Gas enthalpy", "J/kg"), "T": ("Gas temperature along the expansion", "°C"), "P": ("Pressure", "Pa")})
    rec.step("Seal pressure", r"p_{seal} = P_1", {"P_1": (P1, "Pa")}, end["seal_pressure_bara"], "bara", "p_{seal}",
             note="End seals sit behind the balance line, which is held at suction pressure")
    rec.step("Primary leakage per seal", r"Q_l = Q_{ref}\,\left(\frac{p_{seal}}{p_{ref}}\right)^{1.5}",
             {"Q_{ref}": (sd.dgs_reference_leakage_nm3_h, "Nm³/h"), "p_{seal}": (P1, "Pa"), "p_{ref}": (sd.dgs_reference_pressure_bara * 1e5, "Pa")},
             end["primary_leakage_nm3_h_per_seal"], "Nm³/h", "Q_l")
    rec.step("Seal gas supply (total)", r"\dot m_{sg} = 2\left(\frac{Q_l\,\rho_n}{3600} + 5\ \mathrm{m/s}\cdot \pi\,d_{ps}\,c\,\rho_{seal}\right)",
             {"Q_l": (end["primary_leakage_nm3_h_per_seal"], "Nm³/h"), r"\rho_n": (gas.density(273.15, 101325.0), "kg/m³"),
              "d_{ps}": (d_ps, "m"), "c": (labyrinth_clearance(d_ps), "m"), r"\rho_{seal}": (gas.density(T_d, P1), "kg/m³")},
             end["seal_gas_supply_nm3_h_total"], "Nm³/h", r"\dot m_{sg}", note="Primary leakage plus 5 m/s inward flow through the process-side labyrinth, two seals")
    if cond["hydrocarbon_dew_point_c"] is not None:
        rec.step("Hydrocarbon dew point at supply", r"T_{dew} = \max_{p_v \le P \le P_d} T_{dew}(P)", {"P_d": (P_d, "Pa"), "p_v": (sd.seal_vent_pressure_bara * 1e5, "Pa")},
                 cond["hydrocarbon_dew_point_c"], "°C", "T_{dew}", note="Dew points from the phase-envelope solver at 8 pressures between supply and vent")
    rec.step("Temperature after expansion (JT)", r"h(T_{exp}, p_v) = h(T_{sup}, P_d)",
             {"T_{sup}": (cond["supply_temperature_c"], "°C"), "P_d": (P_d, "Pa"), "p_v": (max(sd.seal_vent_pressure_bara * 1e5, 1.05e5), "Pa")},
             cond["temperature_after_expansion_c"], "°C", "T_{exp}", note="Constant-enthalpy expansion across the seal faces, solved on the real-gas model")
    if cond["superheat_margin_c"] is not None:
        rec.step("Superheat margin", r"\Delta T_{sh} = \min_P \left(T(P) - T_{dew}(P)\right)", {}, cond["superheat_margin_c"], "K", r"\Delta T_{sh}",
                 note=f"Smallest margin along the expansion path (also checked against the water dew point); required {sd.seal_gas_superheat_margin_c:.0f} K")


def seal_analysis(gas, sizing: dict, impellers: list[dict], project, rotor_geom: dict) -> dict:
    sd = project.seals
    rec = record("seals", "Martin/Hodkinson labyrinth leakage, modified Wachel cross-coupling, DGS conditioning",
                 [sd, sizing["stages"]],
                 assumptions=["Labyrinth discharge coefficient 0.71",
                              "Labyrinth clearance when not entered: diametral 0.0025 D + 0.1 mm (metal teeth on the stator, upper end of "
                              "vendor practice; API 617 leaves the value to the vendor); abradable or honeycomb seals run at about half",
                              "Seal list from the machine arrangement: interstage (diaphragm shaft) seal behind every impeller except the "
                              "last of a section; division wall (back-to-back) or intermediate diaphragm (in-line) between sections; "
                              "balance piston behind the last impeller; overhung and integrally geared wheels have no interstage seals",
                              "Side cavities: gas core turns at K = 0.5 of shaft speed (no swirl brake inside the cavity); pressure falls "
                              "inward from the impeller exit static pressure as a forced vortex at the exit density",
                              "Eye seal: front (cover) cavity at the eye seal radius to the eye static pressure of the same impeller",
                              "Interstage seal: back (disc) cavity at the hub land radius to the eye static pressure of the next impeller; "
                              "a reversed difference is computed and reported as reversed flow",
                              "Impeller exit static pressure from the Euler work and exit velocity on the stage polytropic path (impeller module)",
                              "Balance piston upstream = discharge (or the section inlet where an eye faces it, back-to-back), downstream = suction",
                              "Wachel Bc = 3 (API 617 Level I)", "DGS leakage scaled ~ p^1.5 from the vendor reference point",
                              "Seal gas taken from compressor discharge and filtered",
                              "Superheat margin evaluated along the isenthalpic expansion path to vent pressure",
                              "Each stage's labyrinths use the gas and mass flow of the stage's own section; the balance piston and the "
                              "end seals use the gas of the last section (the discharge gas)"],
                 references=["Martin (1908); Hodkinson (1939); Egli (1935)",
                             "Lüdtke, Process Centrifugal Compressors (2004): side-cavity core rotation and seal pressures",
                             "Aungier, Centrifugal Compressors (2000): disc-cavity flow and leakage paths", "API 617 8th ed. 2.6.5 Level I (modified Wachel)",
                             "API 692 (dry gas seal systems)", "API 614 Ch. 4 (seal gas modules)"])
    stages = sizing["stages"]
    omega = sizing["speed_rpm"] * math.pi / 30
    m = sizing["mass_flow_kg_s"]
    gas_in = gas
    gas = stage_gas(sizing, stages[-1], gas_in)    # discharge-side gas: balance piston, seal gas
    mw = gas.mw()
    P1 = stages[0]["P_in_bara"] * 1e5
    P_d = stages[-1]["P_out_bara"] * 1e5
    T_d = stages[-1]["T_out_c"] + 273.15

    # Seal arrangement from the machine layout (the same data the geometry model draws from).
    from compsuite.impeller.geometry import static_pressures
    mtype = getattr(getattr(project, "geometry", None), "machine_type", "between_bearing") or "between_bearing"
    lay = seal_layout(stages, rotor_geom, mtype)
    teeth, pitch = sd.labyrinth_teeth, sd.labyrinth_pitch_mm / 1e3
    clr = (lambda d: (sd.labyrinth_clearance_mm / 1e3) if sd.labyrinth_clearance_mm else labyrinth_clearance(d))
    gases = [stage_gas(sizing, st, gas_in) for st in stages]          # each stage in its own section's gas
    sx = [imp.get("static") or static_pressures(st, imp, g) for st, imp, g in zip(stages, impellers, gases)]

    def back_cavity(k, r):
        x = sx[k]
        return float(cavity_pressure(x["p2_bara"] * 1e5, x["rho2_kg_m3"], omega, impellers[k]["D2_mm"] / 2e3, r))

    def land_d(imp):          # hub land of the shaft seal: the geometry model keeps at least 4 mm of hub wall over the bore
        return max(imp["hub_mm"], imp["bore_mm"] + 8.0) / 1e3

    # Eye seals (every impeller) and interstage seals (only where a diaphragm shaft seal exists).
    lab = []
    total_recirc = 0.0
    n = len(stages)
    for k, (st, imp) in enumerate(zip(stages, impellers)):
        x = sx[k]
        g_st = gases[k]
        mw_st, m_st = g_st.mw(), st.get("mass_flow_kg_s", m)
        T2 = x["T2_c"] + 273.15
        d_eye = imp["D1_eye_mm"] / 1e3 * 1.05
        c = clr(d_eye)
        p_f = back_cavity(k, d_eye / 2)                    # cover side: same vortex law as the disc side
        eye = labyrinth_between(p_f, T2, x["p1_bara"] * 1e5, st["T_in_c"] + 273.15, mw_st, g_st, d_eye, c, teeth, pitch)
        inter = None
        if lay["back"][k] == "interstage" and k + 1 < n:
            d_sh = land_d(imp)
            inter = labyrinth_between(back_cavity(k, d_sh / 2), T2, sx[k + 1]["p1_bara"] * 1e5, stages[k + 1]["T_in_c"] + 273.15, mw_st, g_st,
                                      d_sh, clr(d_sh), teeth, pitch)
        q = wachel_cross_coupling(st["power_kw"] * 1e3, omega, imp["D2_mm"] / 1e3, imp["b2_mm"] / 1e3, st["rho_out"], st["rho_in"])
        total_recirc += eye["mass_flow_kg_s"]           # eye leakage passes the impeller again; interstage gas only bypasses a stator
        _stage_steps(rec, len(lab), st, imp, x, stages[k + 1]["index"] + 1 if inter else None, eye, inter, q, m_st, omega, sd, mw_st, g_st)
        if eye["reversed"]:
            rec.warn(f"Stage {st['index'] + 1} eye seal: the eye static pressure ({eye['p_b'] / 1e5:.2f} bara) is above the front cavity "
                     f"({eye['p_a'] / 1e5:.2f} bara); flow runs from the eye into the cavity")
        lab.append({"stage": st["index"] + 1, "eye_diameter_mm": d_eye * 1e3, "eye_clearance_mm": c * 1e3,
                    "eye_leakage_kg_s": eye["mass_flow_kg_s"], "eye_leakage_pct": 100 * eye["mass_flow_kg_s"] / m_st, "mass_flow_kg_s": m_st, "mw": mw_st,
                    "interstage_diameter_mm": inter["diameter_m"] * 1e3 if inter else None,
                    "interstage_clearance_mm": inter["clearance_m"] * 1e3 if inter else None,
                    "interstage_leakage_kg_s": inter["mass_flow_kg_s"] if inter else None,
                    "interstage_leakage_pct": 100 * inter["mass_flow_kg_s"] / m_st if inter else None,
                    "teeth": teeth, "pitch_mm": sd.labyrinth_pitch_mm,
                    "eye_p_up_bara": eye["p_up"] / 1e5, "eye_p_down_bara": eye["p_down"] / 1e5, "eye_reversed": eye["reversed"],
                    "interstage_p_up_bara": inter["p_up"] / 1e5 if inter else None, "interstage_p_down_bara": inter["p_down"] / 1e5 if inter else None,
                    "interstage_reversed": inter["reversed"] if inter else None, "back_seal": lay["back"][k],
                    "next_stage": stages[k + 1]["index"] + 1 if inter else None,
                    "impeller_exit_static_bara": x["p2_bara"], "eye_static_bara": x["p1_bara"], "impeller_exit_static_c": x["T2_c"],
                    "front_cavity_bara": p_f / 1e5, "back_cavity_bara": inter["p_a"] / 1e5 if inter else None,
                    "core_rotation": CORE_ROTATION, "gas_temperature_c": x["T2_c"], "wachel_q_n_m": q})

    rev = [x["stage"] for x in lab if x["interstage_reversed"]]
    if rev:
        rec.step("Interstage flow direction", r"p_{1,next} > p_b \Rightarrow \text{flow from the next eye into the back cavity}", {},
                 f"reversed at stage{'s' if len(rev) > 1 else ''} {', '.join(map(str, rev))}", "", "",
                 note="The diffuser and return channel lift the pressure above the impeller exit static pressure, and the cavity swirl "
                      "lowers it further toward the shaft, so the diaphragm shaft seal usually leaks from the next stage inlet back into "
                      "the disc cavity; that gas flows out along the disc and passes the diffuser and return channel of the same stage again")

    # Seals between sections: division wall (back-to-back) or intermediate diaphragm (in-line), as the rotor is laid out.
    section_seals = []
    for bd in lay["boundaries"]:
        ka, kb = bd["a"], bd["b"]
        if bd["kind"] == "division_wall":
            # Same land diameter as the geometry model's division wall sleeve (parts.between_bearing).
            from compsuite.geometry.parts import SLEEVE_T
            od = next((x["od_m"] for x in rotor_geom.get("sections", []) if x["label"] == "Division wall"), rotor_geom["shaft_diameter_impellers_m"])
            k4 = next(k for k in range(n) if k == n - 1 or stages[k + 1]["section"] != stages[k]["section"])
            d = max(land_d(impellers[k4]), od + 2 * max(SLEEVE_T * od, 6e-3))
            hi, lo = (kb, ka) if stages[kb]["P_out_bara"] >= stages[ka]["P_out_bara"] else (ka, kb)
            w = labyrinth_between(back_cavity(hi, d / 2), sx[hi]["T2_c"] + 273.15, back_cavity(lo, d / 2), sx[lo]["T2_c"] + 273.15,
                                  mw, gas, d, clr(d), sd.balance_piston_teeth, pitch)
            name, geo, nt = "Division wall", "Division wall labyrinth", sd.balance_piston_teeth
            a_, b_ = (lo, hi) if w["reversed"] else (hi, lo)
            goes = f"Back cavity of impeller {stages[a_]['index'] + 1} to that of impeller {stages[b_]['index'] + 1}; recirculates through section {stages[a_]['section'] + 1}"
            recirc = True
            formula_up = r"p_u = p_b(\text{impeller " + str(stages[hi]["index"] + 1) + r"}),\ p_d = p_b(\text{impeller " + str(stages[lo]["index"] + 1) + "})"
        else:
            d = land_d(impellers[ka])
            w = labyrinth_between(back_cavity(ka, d / 2), sx[ka]["T2_c"] + 273.15, sx[kb]["p1_bara"] * 1e5, stages[kb]["T_in_c"] + 273.15,
                                  mw, gas, d, clr(d), teeth, pitch)
            name, geo, nt = "Intermediate diaphragm", None, teeth
            goes = (f"Inlet of section {stages[kb]['section'] + 1} into the back cavity of impeller {stages[ka]['index'] + 1}: circulates "
                    "through the section discharge and the intercooler, no impeller" if w["reversed"] else
                    f"Back cavity of impeller {stages[ka]['index'] + 1} to the inlet of section {stages[kb]['section'] + 1}: bypasses the intercooler")
            recirc = False
            formula_up = r"p_u = p_b(\text{impeller " + str(stages[ka]["index"] + 1) + r"}),\ p_d = p_1(\text{impeller " + str(stages[kb]["index"] + 1) + "})"
        pct = 100 * w["mass_flow_kg_s"] / m
        if recirc:
            total_recirc += w["mass_flow_kg_s"]
        rec.step(f"{name} seal leakage", formula_up + r",\quad \dot m = C_d\,\gamma\,\pi D c\,\frac{p_u}{\sqrt{Z\,R_s\,T_u}}\,\sqrt{\frac{1 - (p_d/p_u)^2}{N - \ln(p_d/p_u)}}",
                 {"D": (d, "m"), "c": (w["clearance_m"], "m"), "p_u": (w["p_up"], "Pa"), "p_d": (w["p_down"], "Pa"), "T_u": (w["T_up"], "K"),
                  "N": nt, r"\gamma": w["carry_over"], r"\dot m_c": (m, "kg/s")}, pct, "%", r"\dot m",
                 note=f"{w['mass_flow_kg_s']:.4f} kg/s; {goes}" + (" — REVERSED against the nominal direction" if w["reversed"] else ""))
        if geo is None:
            rec.warn(f"{name} seal between sections {stages[ka]['section'] + 1} and {stages[kb]['section'] + 1}: computed here, "
                     "not drawn in the geometry model")
        section_seals.append({"name": name, "kind": bd["kind"], "geometry_name": geo, "stages": [stages[ka]["index"] + 1, stages[kb]["index"] + 1],
                              "diameter_mm": d * 1e3, "clearance_mm": w["clearance_m"] * 1e3, "teeth": nt, "p_up_bara": w["p_up"] / 1e5,
                              "p_down_bara": w["p_down"] / 1e5, "reversed": w["reversed"], "gas_temperature_c": w["T_up"] - 273.15,
                              "leakage_kg_s": w["mass_flow_kg_s"], "leakage_pct": pct, "recirculates": recirc, "goes": goes})

    # Balance piston (between-bearing rotors that have one): discharge, or the section inlet where an eye faces it
    # (back-to-back: the NDE end carries the inlet of the second section), to the balance line at suction.
    if lay["balance_piston"]:
        kp = lay["piston_stage"]
        p_bp = P_d if lay["piston_face"] == "back" else stages[kp]["P_in_bara"] * 1e5
        T_bp = T_d if lay["piston_face"] == "back" else stages[kp]["T_in_c"] + 273.15
        th = rotor_geom.get("thrust") or {}
        if th.get("piston_p_up_pa") and th.get("piston_face") == lay["piston_face"]:
            p_bp = th["piston_p_up_pa"]                  # the same pressure the rotor's thrust balance sized the piston on
        d_bp = rotor_geom["balance_piston_diameter_m"]
        c_bp = sd.balance_piston_clearance_mm / 1e3 if sd.balance_piston_clearance_mm else clr(d_bp)   # stated (vendor) or as the others
        bp = labyrinth_leakage(p_bp, P1, T_bp, mw, gas.z(T_bp, p_bp), d_bp, c_bp, sd.balance_piston_teeth, pitch) if p_bp > P1 else \
            {"mass_flow_kg_s": 0.0, "area_m2": math.pi * d_bp * c_bp, "carry_over": hodkinson_carry_over(sd.balance_piston_teeth, c_bp, pitch),
             "martin_factor": 0.0, "last_tooth_choked": False}
        bp_pct = 100 * bp["mass_flow_kg_s"] / m
        # Twice the clearance (worn seal), as API 617 datasheets state the piston flow at normal and at 2x normal clearance.
        bp["mass_flow_2x_clearance_kg_s"] = labyrinth_leakage(p_bp, P1, T_bp, mw, gas.z(T_bp, p_bp), d_bp, 2 * c_bp, sd.balance_piston_teeth,
                                                              pitch)["mass_flow_kg_s"] if p_bp > P1 else 0.0
        if bp_pct > 3.0:
            rec.warn(f"Balance piston leakage {bp_pct:.1f} % of flow: consider damper/hole-pattern seal or more teeth")
    else:
        p_bp, T_bp, d_bp, c_bp, bp, bp_pct = None, None, None, None, None, 0.0

    # Shaft-end seals.
    end = {"type": sd.shaft_end_seal}
    seal_p = P1 * 1.0  # end seals see balance-line (suction) pressure
    if sd.shaft_end_seal.startswith("dry_gas"):
        leak = dgs_leakage(seal_p, sd.dgs_reference_leakage_nm3_h, sd.dgs_reference_pressure_bara * 1e5)
        rho_n = gas.density(273.15, 101325.0)
        # Process-side labyrinth: seal gas must flow inward at >= 5 m/s (common API 692 practice).
        d_ps = rotor_geom["seal_diameter_m"]
        c_ps = labyrinth_clearance(d_ps)
        area = math.pi * d_ps * c_ps
        rho_seal = gas.density(T_d, seal_p)
        lab_flow = 5.0 * area * rho_seal
        supply = 2 * (leak * rho_n / 3600 + lab_flow)
        cond = seal_gas_conditioning(gas, P_d, T_d, sd.seal_vent_pressure_bara * 1e5, sd.seal_gas_superheat_margin_c)
        if cond["heater_required"]:
            rec.warn("Seal gas superheat margin along the expansion path below requirement: heater / conditioning required")
        if cond["condensation_risk_after_expansion"]:
            rec.warn("Seal gas crosses the dew curve during expansion across the seal faces (JT cooling)")
        end.update({"seal_pressure_bara": seal_p / 1e5, "process_labyrinth_clearance_mm": c_ps * 1e3, "primary_leakage_nm3_h_per_seal": leak,
                    "primary_vent_total_nm3_h": 2 * leak, "process_labyrinth_flow_kg_s_per_seal": lab_flow,
                    "seal_gas_supply_kg_s_total": supply, "seal_gas_supply_nm3_h_total": supply / rho_n * 3600,
                    "conditioning": cond})
    total_q = sum(x["wachel_q_n_m"] for x in lab) + sd.seal_cross_coupling_n_m
    if bp is not None:
        rec.step("Balance piston leakage", r"\dot m = C_d\,\gamma\,A\,\frac{p_u}{\sqrt{Z\,R_s\,T_u}}\,\sqrt{\frac{1 - (p_d/p_u)^2}{N - \ln(p_d/p_u)}}",
                 {"C_d": 0.71, r"\gamma": bp["carry_over"], "A": (bp["area_m2"], "m²"), "p_u": (p_bp, "Pa"), "p_d": (P1, "Pa"), "T_u": (T_bp, "K"),
                  "N": sd.balance_piston_teeth, "Z": gas.z(T_bp, p_bp), "R_s": (R / (mw / 1000.0), "J/(kg K)"), r"\dot m_c": (m, "kg/s")},
                 bp_pct, "%", r"\dot m",
                 note=f"{bp['mass_flow_kg_s']:.3f} kg/s as a share of the compressor flow ({bp['mass_flow_2x_clearance_kg_s']:.3f} kg/s at twice the "
                      "clearance); "
                      + ("discharge to suction across the piston" if lay["piston_face"] == "back" else
                         f"inlet of section {stages[lay['piston_stage']]['section'] + 1} (its first impeller faces the piston) to suction"))
    rec.step("Total cross-coupled stiffness", r"Q_a = \sum q_i + q_{seal}", {"q_{seal}": (sd.seal_cross_coupling_n_m, "N/m")}, total_q / 1e6, "MN/m", "Q_a", ui="Total Qa")
    if "conditioning" in end:
        _end_steps(rec, end, sd, P1, P_d, T_d, rotor_geom["seal_diameter_m"], gas)
    tg = getattr(project, "targets", None)
    limit = tg.leakage_limit_pct if tg else 5.0
    att = tg.attention_fraction if tg else 0.9
    ilk = [x["interstage_leakage_kg_s"] or 0.0 for x in lab]
    ei = sum(x["eye_leakage_kg_s"] for x in lab) + sum(ilk)
    # Each stage's eye and interstage leakage is extra flow through part of that stage only (a reversed interstage seal sends
    # its gas round the diffuser of the same stage); seals between sections and the piston are reported on their own.
    per = [x["eye_leakage_pct"] + (x["interstage_leakage_pct"] or 0.0) for x in lab]
    k = max(range(len(per)), key=per.__getitem__) if per else 0
    ei_pct = per[k] if per else 0.0
    leak = {"eye_interstage_kg_s": ei, "eye_interstage_pct": ei_pct, "total_pct": 100 * ei / m, "worst_stage": lab[k]["stage"] if lab else None,
            "stage_pct": per, "eye_kg_s": sum(x["eye_leakage_kg_s"] for x in lab), "interstage_kg_s": sum(ilk),
            "interstage_seals": sum(1 for x in lab if x["interstage_leakage_kg_s"] is not None),
            "reversed": [f"{'Eye' if f == 'eye' else 'Interstage'} {x['stage']}" for x in lab for f in ("eye", "interstage") if x[f"{f}_reversed"]],
            "limit_pct": limit, "attention_fraction": att, "core_rotation": CORE_ROTATION,
            "mass_flow_kg_s": m, "status": "fail" if ei_pct > limit else "attention" if ei_pct >= att * limit else "pass"}
    bp_out = ({**bp, "present": True, "diameter_mm": d_bp * 1e3, "clearance_mm": c_bp * 1e3, "leakage_pct": bp_pct, "teeth": sd.balance_piston_teeth,
               "p_up_bara": p_bp / 1e5, "p_down_bara": P1 / 1e5, "gas_temperature_c": T_bp - 273.15} if bp is not None else
              {"present": False, "mass_flow_kg_s": 0.0, "leakage_pct": 0.0, "diameter_mm": None, "clearance_mm": None, "teeth": None,
               "p_up_bara": None, "p_down_bara": None, "gas_temperature_c": None})
    return {"labyrinths": lab, "leakage": leak, "section_seals": section_seals, "balance_piston": bp_out, "layout": lay,
            "end_seals": end, "total_wachel_q_n_m": total_q, "internal_recirculation_kg_s": total_recirc + bp_out["mass_flow_kg_s"],
            "trace": rec}
