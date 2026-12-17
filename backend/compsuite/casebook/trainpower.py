"""Train power of a bundle, loss by loss (0.7.6): what the compressor shaft and the driver deliver for each case.

A vendor's performance table usually states three powers per case, built up as follows (our reading of the usual practice; the
notes of the datasheet say which losses each line holds):
  * gas power of each section: the aerodynamic power plus the internal leakage that is compressed again (balance piston or
    division wall, often at twice the design clearance, i.e. worn labyrinths) and the shaft end seal losses;
  * train power ("train BHP") at the compressor coupling: the sum of the sections' gas power plus the bearing losses;
  * power at the driver: the train power (sometimes with the vendor's commercial power tolerance, e.g. +4 % of API 617) plus the
    external losses - the gear unit when there is one.
CentriForge builds the same chain, each loss from its own model, so the vendor comparison sets like against like:

  P_sh  = sum_i P_g,i + P_leak + P_seal + P_brg            (compressor shaft, at the coupling)
  P_drv = P_sh + P_gear                                    (driver shaft; the motor's own efficiency is not part of it)

  * P_g,i   aerodynamic gas power of section i (stage stacking; generic stage efficiency, design clearances).
  * P_leak  leakage across the balance piston (in-line) or the division wall (back-to-back) compressed again:
            P_leak = m_leak x sum over the sections it passes again of (P_g,i / m_i). In a back-to-back casing the leak runs from
            the last section's discharge to the first section's discharge and passes the last section again; behind a balance
            piston it returns to the first suction through the balance line and passes every section again.
            m_leak: labyrinth flow (Neumann tooth equation, Chaplygin coefficient and Neumann carry-over, seals.labyrinth_leakage) at twice the design
            clearance - the worn-labyrinth basis vendors use for the power they quote (the flow rises a little faster than the
            clearance: the kinetic-energy carry-over grows with it). When the vendor states the piston leakage (at twice the
            clearance, else at the design clearance), our estimate at that clearance is scaled to it at the design case and the
            same factor is used for every case.
  * P_seal  tandem dry gas seals, two per shaft: viscous shear of the gas film of each face pair (Couette flow,
            P = mu_g omega^2 (pi/2)(r_o^4 - r_i^4)/h) and the seal gas injected through the process-side labyrinth (a velocity
            of about 5 m/s through it at twice its design clearance, the usual supply criterion), taken from the final
            discharge and compressed again from the seal chamber pressure.
  * P_brg   two journal bearings (Petroff shear over the pad arcs, bearings.journal.JournalBearing.power_loss, as in the
            detailed analysis) and a double-acting tilting-pad thrust bearing (Petroff shear on the loaded and the unloaded
            pad faces); oil viscosity at the supply temperature plus 0.8 x the design temperature rise. Used when the datasheet
            states the journal diameter; otherwise bearings and seals are the design basis' mechanical loss fraction of the
            gas power (as before 0.7.6).
  * P_gear  parallel-shaft gear units to API 613 are about 98.5 % efficient at full load and most of their loss (windage,
            churning, bearings) does not fall with the load: P_gear = 1.5 % of the rated train power, the same in every case
            (the vendor quotes it the same way, "gear losses at full load"). Only when the train has a gear (design basis
            driver with gearbox, a gear ratio in the train data, or a gear in the vendor's weights).
  Not modelled: the increase of the eye and interstage labyrinth leakage from the design to twice the design clearance (the
  generic stage efficiency holds the design-clearance leakage; worn eye seals add roughly 0.5-1 % to the gas power), the
  coupling windage (well below 0.1 % for disc couplings) and the vendor's commercial power tolerance (a margin, not a loss).
"""

from __future__ import annotations

import math

from compsuite.bearings.journal import oil_dynamic_viscosity, size_journal
from compsuite.seals.seals import labyrinth_clearance, labyrinth_leakage

GEAR_LOSS_FRACTION = 0.015      # of the rated train power: API 613 parallel-shaft gear units, about 98.5 % efficient at full load
WORN_CLEARANCE_FACTOR = 2.0     # internal labyrinths at twice the design clearance (the vendor's power basis)
SEAL_GAS_VELOCITY = 5.0         # m/s through the process-side labyrinth of a dry gas seal at twice its clearance
DGS_FILM_M = 3e-6               # running gap of a dry gas seal face pair
DGS_FACE_WIDTH_M = 0.015        # radial width of the sealing face (dam and grooves)
THRUST_RI, THRUST_RO = 0.575, 0.95   # thrust pad inner / outer radius over the journal diameter (OD about 1.9 x the journal)
THRUST_COVERAGE = 0.8           # pad area over the annulus
THRUST_FILM_LOADED_M = 40e-6    # mean film of the loaded pads (about twice the minimum film of 15-25 um)
THRUST_FILM_UNLOADED_M = 300e-6  # unloaded pads, backed off by the axial float


def has_gear(project, b) -> bool:
    w = " ".join(b.construction.weights_kg).lower()
    return (project.design_basis.driver_type == "fixed_speed_motor_gearbox" or abs(project.train.gear_ratio - 1.0) > 1e-9 or "gear" in w)


def _leak_geometry(project, b, sizing) -> dict:
    """Diameter, design radial clearance, teeth and pitch of the balance piston / division wall labyrinth, with where each comes from."""
    con, det, sd = b.construction, b.construction_detail, project.seals
    if con.balance_piston_diameter_mm:
        d, d_from = con.balance_piston_diameter_mm / 1e3, "datasheet"
    elif con.shaft_diameters_impellers_mm:
        d, d_from = 1.1 * max(con.shaft_diameters_impellers_mm) / 1e3, "1.1 x the stated shaft diameter at the impellers"
    else:
        d, d_from = 0.45 * sizing["impeller_diameter_m"], "0.45 x the impeller diameter (estimate)"
    if det.balance_piston_clearance_diametral_mm:
        c, c_from = det.balance_piston_clearance_diametral_mm / 2e3, "datasheet (diametral / 2)"
    elif sd.balance_piston_clearance_mm or sd.labyrinth_clearance_mm:
        c, c_from = (sd.balance_piston_clearance_mm or sd.labyrinth_clearance_mm) / 1e3, "seal design"
    else:
        c, c_from = labyrinth_clearance(d), "(0.0025 D + 0.1 mm)/2"
    return {"d": d, "d_from": d_from, "c": c, "c_from": c_from, "teeth": sd.balance_piston_teeth, "pitch": sd.labyrinth_pitch_mm / 1e3}


def leak_flow(project, b, sizing, secs: list[dict], factor: float = WORN_CLEARANCE_FACTOR) -> dict:
    """Leakage across the balance piston / division wall of one case at `factor` x the design clearance (uncalibrated)."""
    g = _leak_geometry(project, b, sizing)
    up = secs[-1]
    btb = b.layout() == "back_to_back" and len(secs) >= 2
    # 0.7.10: a back-to-back bundle whose balance piston is stated as a separate piston (construction, balance_piston_role):
    # the piston at the rotor end leaks from the last section's inlet to the first suction (balance line).
    piston = btb and (b.construction_detail.balance_piston_role or getattr(project.seals, "balance_piston_role", "auto")) == "separate_piston"
    p_up, T_up = (up["P1"], up["T1"]) if piston else (up["P2"], up["T2"])
    p_down = secs[0]["P1"] if (piston or not btb) else secs[0]["P2"]
    if p_up <= p_down:
        return {"kg_s": 0.0, "geometry": g, "p_up": p_up, "p_down": p_down, "back_to_back": btb and not piston, "end_piston": piston}
    st = up["gas"].state(T_up, p_up)
    r = labyrinth_leakage(p_up, p_down, T_up, up["gas"].mw(), st.Z, g["d"], factor * g["c"], g["teeth"], g["pitch"])
    return {"kg_s": r["mass_flow_kg_s"], "geometry": g, "p_up": p_up, "p_down": p_down, "T_up": T_up, "Z": st.Z,
            "mw": up["gas"].mw(), "back_to_back": btb and not piston, "end_piston": piston}


def _dh(s: dict) -> float:
    """Actual enthalpy rise of a section, J/kg (gas power over machine mass flow)."""
    return s["gp"] * 1e3 / s["m"] if s.get("m") else 0.0


def case_losses(project, b, sizing, secs: list[dict], speed_rpm: float, leak_scale: float = 1.0, rec=None) -> dict:
    """Internal leakage, seal and bearing losses of one case of a bundle. secs: per section {gp kW, m kg/s, gas, P1, T1, P2, T2}
    (Pa, K). rec: a calculation record to write the steps into (the design case)."""
    n = len(secs)
    gp = [s["gp"] or 0.0 for s in secs]
    out = {"sections": [{"leak_kw": 0.0, "seal_kw": 0.0, "bearing_kw": 0.0} for _ in secs], "notes": []}
    omega = speed_rpm * math.pi / 30 if speed_rpm else 0.0
    # --- internal leakage compressed again
    lk = leak_flow(project, b, sizing, secs)
    m_l = lk["kg_s"] * leak_scale
    again = [n - 1] if lk["back_to_back"] else list(range(n - 1)) if lk.get("end_piston") else list(range(n))
    for i in again:
        out["sections"][i]["leak_kw"] = m_l * _dh(secs[i]) / 1e3
    out["leak_kg_h"], out["leak_kw"] = m_l * 3600, sum(out["sections"][i]["leak_kw"] for i in again)
    # --- bearings and seals
    det = b.construction_detail
    if det.journal_diameter_mm and omega > 0:
        bd = project.bearings
        Dj = det.journal_diameter_mm / 1e3
        L = (det.journal_length_mm or bd.length_to_diameter * det.journal_diameter_mm) / 1e3
        t_eff = bd.oil_supply_temperature_c + 0.8 * bd.oil_temperature_rise_c
        mu = oil_dynamic_viscosity(bd.oil_grade, t_eff)
        jb = size_journal(1.0, Dj, bd.model_copy(update={"length_to_diameter": L / Dj, "journal_type": "tilting_pad" if bd.journal_type == "user" else bd.journal_type}))
        p_j = jb.power_loss(mu, omega)
        ri, ro = THRUST_RI * Dj, THRUST_RO * Dj
        a4 = math.pi / 2 * (ro**4 - ri**4) * THRUST_COVERAGE
        p_tl, p_tu = mu * omega**2 * a4 / THRUST_FILM_LOADED_M, mu * omega**2 * a4 / THRUST_FILM_UNLOADED_M
        p_brg = 2 * p_j + p_tl + p_tu
        out.update(journal_kw=2 * p_j / 1e3, thrust_kw=(p_tl + p_tu) / 1e3, bearing_kw=p_brg / 1e3, bearing_basis="model")
        # seals: tandem dry gas seals at both shaft ends
        sd = project.seals
        dgs = sd.shaft_end_seal.startswith("dry_gas") or "dry gas" in b.construction.end_seal_type.lower()
        p_seal = 0.0
        if dgs:
            rs = 1.15 * Dj / 2
            p_face = sd.gas_viscosity_pa_s * omega**2 * math.pi / 2 * ((rs + DGS_FACE_WIDTH_M) ** 4 - rs**4) / DGS_FILM_M
            pairs = 2 if sd.shaft_end_seal in ("dry_gas_tandem", "dry_gas_double") else 1
            c_sg = WORN_CLEARANCE_FACTOR * (sd.labyrinth_clearance_mm / 1e3 if sd.labyrinth_clearance_mm else labyrinth_clearance(2 * rs))
            a_sg = math.pi * 2 * rs * c_sg
            # ends: the first section's suction, and (back-to-back) the last section's suction, else the balance line = first suction
            ends = [0, n - 1] if lk["back_to_back"] else [0, 0]
            p_sg = 0.0
            for e in ends:
                rho = secs[e]["gas"].density(secs[e]["T1"], secs[e]["P1"])
                m_sg = rho * SEAL_GAS_VELOCITY * a_sg
                dh = sum(_dh(secs[i]) for i in range(e, n))
                p_sg += m_sg * dh
                share = [m_sg * _dh(secs[i]) for i in range(e, n)]
                for i, x in zip(range(e, n), share):
                    out["sections"][i]["seal_kw"] += x / 1e3
            for e in ends:                      # the face shear: on the section whose end it is
                out["sections"][e]["seal_kw"] += pairs * p_face / 1e3
            p_seal = 2 * pairs * p_face + p_sg
            out.update(seal_face_kw=2 * pairs * p_face / 1e3, seal_gas_kw=p_sg / 1e3)
        out["seal_kw"] = p_seal / 1e3
    else:
        f = project.design_basis.mechanical_loss_fraction
        out.update(bearing_kw=f * sum(gp), seal_kw=0.0, bearing_basis="fraction")
        out["notes"].append(f"Bearing and seal losses {f * 100:.1f} % of the gas power (design basis): the datasheet states no journal bearing size")
    tot = sum(gp) or 1.0
    for i, s in enumerate(out["sections"]):          # bearing losses shared in proportion to the sections' gas power
        s["bearing_kw"] = out["bearing_kw"] * gp[i] / tot
    out["gas_kw"] = sum(gp)
    out["shaft_kw"] = out["gas_kw"] + out["leak_kw"] + out["seal_kw"] + out["bearing_kw"]
    if rec is not None:
        _steps(rec, b, secs, lk, leak_scale, m_l, again, out, omega, project)
    return out


def _steps(rec, b, secs, lk, k, m_l, again, o, omega, project) -> None:
    g = lk["geometry"]
    rec.sym(**{r"\dot m_l": ("Balance piston / division wall leakage at twice the design clearance", "kg/s"),
               "P_{leak}": ("Power to compress the leakage again", "kW"), "P_{seal}": ("Dry gas seal losses", "kW"),
               "P_{brg}": ("Bearing losses (two journals, one thrust bearing)", "kW"), "P_{sh}": ("Train power at the compressor coupling", "kW"),
               "P_{g,i}": ("Gas power of section i", "kW"), r"\Delta h_i": ("Enthalpy rise of section i", "J/kg"), "k_l": ("Scale to the vendor's stated leakage", "-")})
    rec.assumptions.append("Train power = gas power of the sections + internal leakage compressed again + seal losses + bearing losses "
                           "(casebook.trainpower); power at the driver adds the gear losses when the train has a gear")
    where = ("last section's discharge to the first section's discharge (division wall, the centre drum)" if lk["back_to_back"] else
             "last section's inlet to the first suction (piston at the rotor end, balance line)" if lk.get("end_piston") else
             "last discharge to the first suction (balance piston)")
    rec.step("Leakage, balance piston / division wall", r"\dot m_l = k_l\,\pi D\,\mu_1 \mu_2\,(2c)\,\sqrt{\frac{p_{i-1}^2 - p_i^2}{Z R T_u}}\ (i = 1 \ldots n)",
             {"D": (g["d"], "m"), "c": (g["c"], "m"), "n": g["teeth"], "p_u": (lk["p_up"], "Pa"), "p_d": (lk["p_down"], "Pa"),
              "T_u": (lk.get("T_up", 0.0), "K"), "k_l": k}, m_l, "kg/s", r"\dot m_l",
             note=f"From the {where}; labyrinth at twice the design clearance (worn, the vendor's power basis); D: {g['d_from']}; c: {g['c_from']}"
                  + ("; scaled to the vendor's stated leakage at the design case" if abs(k - 1) > 1e-9 else ""))
    rec.step("Leakage compressed again", r"P_{leak} = \dot m_l \sum_i \Delta h_i,\quad \Delta h_i = P_{g,i}/\dot m_i",
             {r"\dot m_l": (m_l, "kg/s"), **{fr"\Delta h_{i + 1}": (_dh(secs[i]), "J/kg") for i in again}}, o["leak_kw"], "kW", "P_{leak}",
             note="Sections the leak passes again: " + ", ".join(b.section_names[i] if i < len(b.section_names) else str(i + 1) for i in again))
    if o.get("bearing_basis") == "model":
        bd = project.bearings
        rec.step("Bearing losses", r"P_{brg} = 2\,\mu\,(\omega R)^2 \frac{R\,\theta\,L}{c_e} + \mu\,\omega^2\,\frac{\pi}{2}(r_o^4-r_i^4)\,f_c\left(\frac{1}{h_l}+\frac{1}{h_u}\right)",
                 {r"\omega": (omega, "rad/s"), "D_j": (b.construction_detail.journal_diameter_mm / 1e3, "m"),
                  "L": ((b.construction_detail.journal_length_mm or 0) / 1e3, "m"), r"\mu": (oil_dynamic_viscosity(bd.oil_grade, bd.oil_supply_temperature_c + 0.8 * bd.oil_temperature_rise_c), "Pa s"),
                  "r_i": (THRUST_RI * b.construction_detail.journal_diameter_mm / 1e3, "m"), "r_o": (THRUST_RO * b.construction_detail.journal_diameter_mm / 1e3, "m"),
                  "f_c": THRUST_COVERAGE, "h_l": (THRUST_FILM_LOADED_M, "m"), "h_u": (THRUST_FILM_UNLOADED_M, "m")}, o["bearing_kw"], "kW", "P_{brg}",
                 note=f"Journals {o['journal_kw']:.1f} kW (Petroff over the pad arcs, journal from the datasheet), thrust {o['thrust_kw']:.1f} kW "
                      f"(pads {2 * THRUST_RI:.2f}-{2 * THRUST_RO:.2f} x the journal diameter, estimate); oil {bd.oil_grade} at supply + 0.8 x rise")
        rec.step("Dry gas seal losses", r"P_{seal} = 2 z_f\,\mu_g \omega^2 \frac{\pi}{2}(r_o^4-r_i^4)/h + \sum_{ends} \rho_e\,v\,\pi d\,(2c) \sum_{i\ge e}\Delta h_i",
                 {r"\mu_g": (project.seals.gas_viscosity_pa_s, "Pa s"), "h": (DGS_FILM_M, "m"), "v": (SEAL_GAS_VELOCITY, "m/s")}, o["seal_kw"], "kW", "P_{seal}",
                 note=f"Face shear {o.get('seal_face_kw', 0):.2f} kW (seal faces from 1.15 x the journal diameter, {DGS_FACE_WIDTH_M * 1e3:.0f} mm wide), seal gas "
                      f"compressed again {o.get('seal_gas_kw', 0):.2f} kW (supply through the process-side labyrinth at {SEAL_GAS_VELOCITY:g} m/s, twice its clearance)")
    else:
        rec.step("Bearing and seal losses", r"P_{brg} = k_m \sum_i P_{g,i}", {"k_m": project.design_basis.mechanical_loss_fraction,
                 r"\sum P_{g,i}": (o["gas_kw"], "kW")}, o["bearing_kw"], "kW", "P_{brg}", note="Design-basis mechanical loss fraction: no journal size on the datasheet")
    rec.step("Train power at the coupling", r"P_{sh} = \sum_i P_{g,i} + P_{leak} + P_{seal} + P_{brg}",
             {r"\sum P_{g,i}": (o["gas_kw"], "kW"), "P_{leak}": (o["leak_kw"], "kW"), "P_{seal}": (o["seal_kw"], "kW"), "P_{brg}": (o["bearing_kw"], "kW")},
             o["shaft_kw"], "kW", "P_{sh}", note="Like the vendor's train BHP: gas power with internal leakage and seal losses, plus the bearing losses", ui="Train power")


def gear_step(rec, p_rated: float, p_gear: float) -> None:
    rec.sym(**{"P_{gear}": ("Gear unit losses", "kW"), "P_{r}": ("Rated train power (highest case of the bundle)", "kW"), "f_g": ("Gear loss fraction", "-")})
    rec.step("Gear losses", r"P_{gear} = f_g\,P_{r}", {"f_g": GEAR_LOSS_FRACTION, "P_{r}": (p_rated, "kW")}, p_gear, "kW", "P_{gear}",
             note="API 613 parallel-shaft gear about 98.5 % efficient at full load; mostly load-independent, so the same in every case")
