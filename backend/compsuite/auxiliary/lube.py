"""Lube-oil system to API 614 (5th ed.) Part 2, special-purpose oil systems (0.7.10).

The console is sized from its consumers, each with its own oil flow and heat:

* journal and thrust bearings of every casing (or pinion): from the bearing model; when the bearing model gives a
  thermo-hydrodynamic result per bearing (keys ``loss_kw``, ``oil_flow_lpm``, ``oil_out_c``) that result is used as it is,
  otherwise the heat-balance flow at the design oil rise (journal) or a Couette film estimate (thrust);
* a separate speed-increasing gearbox (loss fraction of the transmitted power) or the gear of an integrally geared machine;
* the driver bearings (motor or steam turbine on the same console; a gas turbine has its own system);
* continuously lubricated gear couplings (disc and diaphragm couplings are dry);
* oil-film shaft seals only when the seal type needs seal oil (dry gas seals and labyrinths need none);
* a control-oil allowance.

From the total normal flow: main and standby pumps (capacity margin, pressure budget, power at the relief-valve setting, a
standard motor), relief valve, back-pressure (spill-back) control valve, twin coolers (duty incl. the pump heat, fouling,
1-2 shell-and-tube correction, approach), twin filters, the temperature control valve, the reservoir (retention, working and
rundown capacities, free surface, plan size, heater for the cold start), the rundown tank and / or accumulator from a coast-down
estimate of the train, the alarm and trip set points, and a console summary with the checks.

Clause numbers are those of API 614 5th ed. (2008) Part 1 (general) and Part 2 (special-purpose oil systems); the requirements
are put in our own words and the numbers must be confirmed against the licensed edition. Values called "typical" are common
purchaser / vendor practice, not quoted from the standard.
"""

from __future__ import annotations

import math

from compsuite.bearings.journal import OIL_GRADES, oil_cp, oil_density, oil_dynamic_viscosity, oil_kinematic_viscosity_cst
from compsuite.core.trace import record

# API 614 5th ed. clause references (numbers only; the wording in this module is ours). Confirm against the licensed copy.
API614 = {
    "general": "API 614 Part 2, general",
    "reservoir": "API 614 Part 2, reservoirs",
    "pumps": "API 614 Part 2, pumps and drivers",
    "coolers": "API 614 Part 2, coolers",
    "filters": "API 614 Part 2, filters",
    "transfer": "API 614 Part 2, transfer valves",
    "accumulator": "API 614 Part 2, accumulators",
    "rundown": "API 614 Part 2, rundown tanks",
    "seal_oil": "API 614 Part 2, seal oil systems",
    "piping": "API 614 Part 1, piping",
    "instruments": "API 614 Part 2, instrumentation",
}
MOTOR_KW = [0.75, 1.1, 1.5, 2.2, 3.0, 4.0, 5.5, 7.5, 11, 15, 18.5, 22, 30, 37, 45, 55, 75, 90, 110, 132, 160, 200, 250, 315]
GPM_PER_M3S = 15850.3          # US gal/min per m3/s
PSI_PER_PA = 1 / 6894.76
F_DROP = 1.0e5                 # Pa per bar
COUPLING_RISE_K = 10.0         # oil rise through a gear coupling (windage only; typical)


def thrust_bearing_loss(load_n: float, collar_d: float, inner_d: float, omega: float, mu: float, film: float = 30e-6) -> float:
    """Tilting-pad thrust bearing loss: Couette shear over 80 % pad coverage of one collar face (fallback estimate)."""
    r_o, r_i = collar_d / 2, inner_d / 2
    return 0.8 * mu * omega**2 * math.pi / 2 * (r_o**4 - r_i**4) / film


def temperature_for_viscosity(grade: str, nu_cst: float) -> float:
    """Oil temperature (degC) at which the grade has the kinematic viscosity nu (Walther line inverted)."""
    v40, v100 = OIL_GRADES[grade]
    T1, T2 = 313.15, 373.15
    Z1, Z2 = math.log10(math.log10(v40 + 0.7)), math.log10(math.log10(v100 + 0.7))
    B = (Z1 - Z2) / (math.log10(T2) - math.log10(T1))
    A = Z1 + B * math.log10(T1)
    Z = math.log10(math.log10(nu_cst + 0.7))
    return 10 ** ((A - Z) / B) - 273.15


def coastdown_time(J: float, omega0: float, p_gas0: float, p_mech0: float, frac: float = 0.05) -> float:
    """Time (s) for the train to slow from omega0 to frac * omega0 with no driver torque.

    Decelerating torque T = a w^2 + b w: gas (fan law, power ~ w^3) a = P_gas0 / w0^3, mechanical losses (laminar film shear,
    power ~ w^2) b = P_mech0 / w0^2.  J dw/dt = -(a w^2 + b w)  gives  t = (J / b) ln[ w0 (a w1 + b) / (w1 (a w0 + b)) ]."""
    a = p_gas0 / omega0**3
    b = max(p_mech0, 1e-9) / omega0**2
    w1 = frac * omega0
    return J / b * math.log(omega0 * (a * w1 + b) / (w1 * (a * omega0 + b)))


def cv_liquid(q_m3_s: float, dp_pa: float, sg: float) -> float:
    """Liquid valve flow coefficient (US units): Cv = Q[gpm] sqrt(SG / dp[psi])."""
    return q_m3_s * GPM_PER_M3S * math.sqrt(sg / max(dp_pa * PSI_PER_PA, 1e-9))


def f_correction_12(t_hi: float, t_lo: float, c_in: float, c_out: float) -> float:
    """LMTD correction factor of a 1 shell pass / 2 (or more) tube pass exchanger (Bowman-Mueller-Nagle)."""
    R = (t_hi - t_lo) / max(c_out - c_in, 1e-9)
    P = (c_out - c_in) / max(t_hi - c_in, 1e-9)
    if P <= 0 or P >= 1:
        return float("nan")
    s = math.sqrt(R * R + 1)
    if abs(R - 1) < 1e-6:
        num = s * P / (1 - P)
    else:
        arg = (1 - P) / (1 - P * R)
        if arg <= 0:
            return float("nan")
        num = s / (R - 1) * math.log(arg)
    den_arg = (2 - P * (R + 1 - s)) / (2 - P * (R + 1 + s))
    if den_arg <= 0:
        return float("nan")
    return num / math.log(den_arg)


def _thd(d: dict | None) -> dict | None:
    """The bearing model's thermo-hydrodynamic result of one bearing, if it gives one (loss_kw / oil_flow_lpm / oil_out_c)."""
    if not isinstance(d, dict):
        return None
    for c in (d, d.get("thd"), d.get("film"), d.get("bearing")):
        if isinstance(c, dict) and c.get("loss_kw") is not None:
            return c
    return None


def _is_thrust(label: str, row: dict) -> bool:
    return str(row.get("kind", "")).lower() == "thrust" or "thrust" in str(label).lower()


def lube_system(project, casings: list[dict], *, sizing: dict | None = None, torsional: dict | None = None, gear_loss_kw: float = 0.0,
                machine_type: str = "between_bearing", omega: float | None = None) -> dict:
    """Size the API 614 lube oil console of the train. ``casings`` are the analysed casings (or pinion rotors) of the run."""
    lb, bd, db, tr = project.lube, project.bearings, project.design_basis, project.train
    seal_type = project.seals.shaft_end_seal
    grade = bd.oil_grade
    T_s, dT = bd.oil_supply_temperature_c, bd.oil_temperature_rise_c
    T_m = T_s + dT / 2
    rho, cp = oil_density(T_m), oil_cp(T_m)
    rcp = rho * cp
    mu_d = oil_dynamic_viscosity(grade, T_s + dT)
    mcs = db.max_continuous_speed_pct / 100
    sz = sizing or {}
    shaft_kw = float(sz.get("shaft_power_kw") or 0.0)
    driver_kw = float(sz.get("driver_rating_kw") or shaft_kw)
    geared_ib = machine_type == "integrally_geared"
    gearbox = (not geared_ib) and (abs(tr.gear_ratio - 1.0) > 1e-6 or db.driver_type == "fixed_speed_motor_gearbox")

    rec = record("auxiliary.lube", "API 614 console: consumer flows and heat, pumps, valves, coolers, filters, reservoir, coast-down",
                 [lb, bd, seal_type, machine_type, tr.gear_ratio, tr.coupling_type, db.driver_type], references=[
                     "API 614 5th ed. (2008) Part 1 (general) and Part 2 (special-purpose oil systems); clause numbers to be confirmed",
                     "Khonsari & Booser, Applied Tribology (2nd ed.), oil feed and bearing heat balance",
                     "Kern / Bowman, Mueller & Nagle (1940): LMTD correction of 1-2 shell-and-tube exchangers",
                     "IEC 60534-2-1: liquid valve sizing (Cv)", "ASTM D341: viscosity-temperature line of the oil grade"])
    A = rec.assumptions
    A += [f"Oil {grade}, supply {T_s:g} °C, design rise {dT:g} K; properties at the mean oil temperature {T_m:.1f} °C "
          f"(ρ {rho:.0f} kg/m³, cp {cp:.0f} J/(kg K))",
          "Bearing flows and losses at the maximum continuous speed (highest demand)"]

    # ------------------------------------------------------------------ consumers
    rows: list[dict] = []

    def add(name, kind, cas, loss_w, q_m3s, t_out, source):
        rows.append({"consumer": name, "kind": kind, "casing": cas, "loss_kw": loss_w / 1e3, "flow_l_min": q_m3s * 60000,
                     "oil_in_c": T_s, "oil_out_c": t_out, "source": source})

    n_thd = 0
    for ci, cas in enumerate(casings):
        tag = cas.get("label") or (f"Casing {ci + 1}" if len(casings) > 1 else "Compressor")
        n_cas = float(cas.get("speed_rpm") or 0.0)
        w_mcs = (n_cas * math.pi / 30 if n_cas else (omega or 0.0)) * mcs
        thrust_seen = False
        for lab, r in (cas.get("bearing_rated") or {}).items():
            kind = "thrust" if _is_thrust(lab, r) else "journal"
            thrust_seen |= kind == "thrust"
            t = _thd(r)
            if t is not None:
                n_thd += 1
                loss = float(t["loss_kw"]) * 1e3
                q = float(t["oil_flow_lpm"]) / 60000 if t.get("oil_flow_lpm") is not None else loss / (rcp * dT)
                t_out = float(t["oil_out_c"]) if t.get("oil_out_c") is not None else T_s + loss / (rcp * q) if q > 0 else T_s + dT
                add(f"{tag} · {lab}", kind, ci, loss, q, t_out, "bearing model (thermo-hydrodynamic)")
            else:
                loss = float(r.get("power_loss_kw") or 0.0) * 1e3
                q = float(r["oil_flow_l_min"]) / 60000 if r.get("oil_flow_l_min") else loss / (rcp * dT)
                add(f"{tag} · {lab}", kind, ci, loss, q, T_s + dT, "journal model, heat balance at the design rise")
        th_res = cas.get("thrust") or {}
        t = _thd(cas.get("thrust_bearing")) or _thd(th_res)
        if not thrust_seen and t is not None:
            n_thd += 1
            loss = float(t["loss_kw"]) * 1e3
            q = float(t["oil_flow_lpm"]) / 60000 if t.get("oil_flow_lpm") is not None else loss / (rcp * dT)
            t_out = float(t["oil_out_c"]) if t.get("oil_out_c") is not None else T_s + dT
            add(f"{tag} · Thrust bearing", "thrust", ci, loss, q, t_out, "bearing model (thermo-hydrodynamic)")
        elif not thrust_seen:
            rth = (cas.get("rotor") or {}).get("thrust") or {}
            if rth.get("collar_diameter_m"):
                d_c = float(rth["collar_diameter_m"])
                d_i = float((cas.get("rotor") or {}).get("journal_diameter_m") or 0.5 * d_c) * 1.1   # pad inner diameter, as the rotor model
                d_i = d_i if d_i < 0.98 * d_c else 0.55 * d_c
                loss = thrust_bearing_loss(rth.get("thrust_bearing_load_n", 0.0), d_c, d_i, w_mcs, mu_d)
                q = loss / (rcp * dT)
                add(f"{tag} · Thrust bearing", "thrust", ci, loss, q, T_s + dT, "Couette film estimate (30 µm, 80 % pad coverage)")
                rec.step("Thrust bearing loss", r"P_t = 0.8\,\mu\,\omega^2\,\frac{\pi}{2}\,\frac{r_o^4 - r_i^4}{h_f}",
                         {r"\mu": (mu_d, "Pa·s"), r"\omega": (w_mcs, "rad/s"), "r_o": (d_c / 2, "m"), "r_i": (d_i / 2, "m"), "h_f": (30e-6, "m")},
                         loss / 1e3, "kW", "P_t", row=ci,
                         note=f"{tag}: fallback when the bearing model gives no thrust film result; viscosity at the drain temperature")
    if n_thd:
        A.append(f"{n_thd} bearing(s) from the thermo-hydrodynamic bearing model: their own loss, oil flow and outlet temperature")
    else:
        A.append("Journal bearings: loss from the bearing model, oil flow from the heat balance at the design rise; "
                 "thrust bearings: Couette shear of a 30 µm film over 80 % of one collar face at the drain viscosity")
    if gearbox and shaft_kw:
        loss = lb.gearbox_loss_fraction * shaft_kw * 1e3
        q = loss / (rcp * dT)
        add("Gearbox (mesh, windage, bearings)", "gear", None, loss, q, T_s + dT, f"{lb.gearbox_loss_fraction:.1%} of the transmitted power")
        rec.step("Gearbox loss", r"P_g = f_g\,P_{sh}", {"f_g": lb.gearbox_loss_fraction, "P_{sh}": (shaft_kw, "kW")}, loss / 1e3, "kW", "P_g",
                 note="Separate parallel-shaft speed increaser: mesh, windage and its own bearings go to the oil", ui="Gearbox loss")
        A.append(f"Separate gearbox: {lb.gearbox_loss_fraction:.1%} of the transmitted power to the oil (typical 1-1.5 % for a single-helical "
                 "speed increaser); the gear vendor's figure replaces it")
    if geared_ib and gear_loss_kw:
        q = gear_loss_kw * 1e3 / (rcp * dT)
        add("Bull gear and mesh (mesh, windage)", "gear", None, gear_loss_kw * 1e3, q, T_s + dT, "machine model, 1 % of the mesh power")
        A.append(f"Integrally geared: gear mesh and windage loss {gear_loss_kw:.0f} kW added to the oil heat load; the bull gear bearings are "
                 "taken as part of it (the gear vendor's loss figure replaces it)")
    drv = db.driver_type
    if lb.driver_bearings_on_console and drv != "gas_turbine" and driver_kw:
        loss = lb.driver_bearing_loss_fraction * driver_kw * 1e3
        q = loss / (rcp * dT)
        add("Driver bearings", "driver", None, loss, q, T_s + dT, f"{lb.driver_bearing_loss_fraction:.2%} of the driver rating (estimate)")
        rec.step("Driver bearing loss", r"P_{dr} = f_{dr}\,P_{drv}", {"f_{dr}": lb.driver_bearing_loss_fraction, "P_{drv}": (driver_kw, "kW")},
                 loss / 1e3, "kW", "P_{dr}", note="Sleeve bearings of the motor or turbine on the same console")
    elif drv == "gas_turbine":
        A.append("Gas turbine driver: its own lube system; not on this console")
    if tr.coupling_type == "gear":
        n_cpl = len([c for c in casings if not c.get("pinion")]) + (1 if gearbox else 0) if not geared_ib else 1
        for k in range(n_cpl):
            q = lb.gear_coupling_oil_l_min / 60000
            add(f"Gear coupling {k + 1}", "coupling", None, q * rcp * COUPLING_RISE_K, q, T_s + COUPLING_RISE_K, "continuous lubrication, per coupling")
        A.append(f"{n_cpl} continuously lubricated gear coupling(s), {lb.gear_coupling_oil_l_min:g} L/min each, {COUPLING_RISE_K:g} K rise")
    else:
        A.append(f"{tr.coupling_type.title()} couplings: dry, no oil")
    if seal_type == "oil_film":
        for ci in range(len(casings)):
            for side in ("DE", "NDE"):
                q = lb.seal_oil_per_seal_l_min / 60000
                add(f"Seal oil {'C' + str(ci + 1) + ' ' if len(casings) > 1 else ''}{side}", "seal oil", ci, q * rcp * dT, q, T_s + dT,
                    "seal oil flow per seal (input), design rise")
        A.append(f"Oil-film shaft seals: {lb.seal_oil_per_seal_l_min:g} L/min per seal at the design rise; the seal-oil system "
                 f"(overhead tank, drainers, degassing) is a separate design ({API614['seal_oil']})")
    else:
        A.append("Dry gas seals: no seal oil (seal gas system to API 692)" if seal_type.startswith("dry_gas") else "Labyrinth end seals: no seal oil")
    if lb.control_oil_allowance_l_min:
        add("Control oil allowance", "control", None, 0.0, lb.control_oil_allowance_l_min / 60000, T_s, "input")

    loss_tot = sum(r["loss_kw"] for r in rows) * 1e3
    q_n = sum(r["flow_l_min"] for r in rows) / 60000
    q_ret_t = sum(r["flow_l_min"] * r["oil_out_c"] for r in rows) / max(q_n * 60000, 1e-12)
    j_loss = sum(r["loss_kw"] for r in rows if r["kind"] == "journal")
    t_loss = sum(r["loss_kw"] for r in rows if r["kind"] == "thrust")

    rec.sym(**{
        "P_t": ("Thrust bearing loss (one casing)", "W"), r"\mu": ("Oil dynamic viscosity at the drain temperature", "Pa·s"),
        r"\omega": ("Shaft angular speed at the maximum continuous speed", "rad/s"), "r_o": ("Collar outer radius", "m"), "r_i": ("Pad inner radius", "m"),
        "h_f": ("Thrust film thickness", "m"), "P_g": ("Gearbox loss", "kW"), "f_g": ("Gearbox loss fraction", "-"), "P_{sh}": ("Transmitted shaft power", "kW"),
        "P_{dr}": ("Driver bearing loss", "kW"), "f_{dr}": ("Driver bearing loss fraction", "-"), "P_{drv}": ("Driver rating", "kW"),
        "P_i": ("Loss of consumer i", "W"), "P_j": ("Journal bearing losses", "kW"), "P_{t,tot}": ("Thrust bearing losses", "kW"), "Q_i": ("Oil flow of consumer i", "m³/s"), "T_i": ("Oil outlet temperature of consumer i", "°C"),
        r"\rho": ("Oil density at the mean temperature", "kg/m³"), "c_p": ("Oil specific heat at the mean temperature", "J/(kg K)"),
        r"\Delta T": ("Design oil temperature rise", "K"), "Q_n": ("Normal oil flow (all consumers)", "L/min"), "P_L": ("Total heat to the oil from the consumers", "kW"),
        "T_r": ("Mixed return (drain) temperature", "°C"), "T_s": ("Oil supply temperature", "°C"), "k_p": ("Pump flow margin", "-"),
        "Q_p": ("Pump rated flow (each pump)", "L/min"), "p_h": ("Header (supply) pressure", "barg"), r"\Delta p_f": ("Dirty filter pressure drop (change-over)", "bar"),
        r"\Delta p_c": ("Cooler oil-side pressure drop", "bar"), r"\Delta p_{tcv}": ("Temperature control valve pressure drop", "bar"),
        r"\Delta p_{pi}": ("Piping, transfer and check valves, orifices", "bar"), r"\Delta p_{pcv}": ("Control margin of the pressure control valve", "bar"),
        "p_{req}": ("Least pump discharge pressure", "barg"), "p_d": ("Pump rated discharge pressure", "barg"), r"\eta_p": ("Pump efficiency", "-"),
        "P_p": ("Pump shaft power at the rated point", "kW"), "p_{rv}": ("Relief valve set pressure", "barg"), "P_{rv}": ("Pump power at the relief setting", "kW"),
        "P_m": ("Pump motor rating (standard size)", "kW"), r"\Phi": ("Cooler duty", "kW"), "P_{pump}": ("Pump power dissipated in the oil", "kW"),
        "T_{c,in}": ("Coolant inlet temperature", "°C"), "T_{c,out}": ("Coolant outlet temperature", "°C"), r"\Delta T_1": ("Hot-end temperature difference", "K"),
        r"\Delta T_2": ("Cold-end temperature difference", "K"), r"\Delta T_{lm}": ("Log mean temperature difference (counter-flow)", "K"),
        "R": ("Capacity ratio (oil cooling / coolant rise)", "-"), "P": ("Coolant thermal effectiveness", "-"), "F": ("LMTD correction factor, 1-2 exchanger", "-"),
        "U_c": ("Clean overall heat transfer coefficient", "W/(m² K)"), "R_{fo}": ("Oil-side fouling resistance", "m² K/W"), "R_{fc}": ("Coolant-side fouling resistance", "m² K/W"),
        "U_d": ("Fouled (service) overall heat transfer coefficient", "W/(m² K)"), "A_c": ("Cooler area (each of two)", "m²"),
        r"\dot V_w": ("Cooling water flow", "m³/h"), r"\dot m_a": ("Cooling air flow", "kg/s"), "c_w": ("Water specific heat", "J/(kg K)"), "c_a": ("Air specific heat", "J/(kg K)"),
        r"\Delta T_c": ("Coolant temperature rise", "K"), r"\Delta p_{f,s}": ("Clean filter pressure drop at the supply temperature", "bar"),
        r"\Delta p_{f,38}": ("Clean filter pressure drop at 38 °C (input)", "bar"), r"\nu_s": ("Oil viscosity at the supply temperature", "cSt"),
        r"\nu_{38}": ("Oil viscosity at 38 °C", "cSt"), r"\nu_{st}": ("Highest start viscosity", "cSt"), "T_{st}": ("Least oil temperature for start", "°C"),
        "Q_{s,max}": ("Spill-back flow, both pumps running", "L/min"), "Q_{s,min}": ("Spill-back flow, one pump", "L/min"), "SG": ("Oil specific gravity", "-"),
        r"\Delta p_v": ("Valve pressure drop", "psi"), "C_v": ("Valve flow coefficient", "US gpm/psi^0.5"),
        "t_r": ("Retention time", "min"), "t_w": ("Working time", "min"), "t_h": ("Hold-up time (oil draining back)", "min"),
        "V_{ret}": ("Retention capacity (below the maximum operating level)", "L"), "V_w": ("Working capacity", "L"), "V_{rd}": ("Rundown capacity", "L"),
        "V_{rt}": ("Rundown tank volume", "L"), "V_{tot}": ("Reservoir volume to the top", "L"), "A_{fs}": ("Free surface", "m²"),
        "a_{fs}": ("Free surface per L/s of normal flow", "m²/(L/s)"), "h_{max}": ("Largest oil depth at the maximum operating level", "m"),
        "m": ("Oil charge mass at the maximum operating level", "kg"), "T_a": ("Lowest site temperature", "°C"), "t_{hu}": ("Heat-up time", "h"),
        "P_{loss}": ("Reservoir heat loss to the surroundings", "kW"), "P_h": ("Heater power", "kW"), "A_{el}": ("Least heater sheath area", "cm²"),
        "w_h": ("Allowed sheath watt density", "W/cm²"), "U_{res}": ("Reservoir wall heat loss coefficient", "W/(m² K)"), "A_{res}": ("Wetted reservoir wall area", "m²"),
        "J": ("Train inertia referred to the compressor speed", "kg m²"), "J_k": ("Inertia of train element k", "kg m²"), "n_k": ("Speed of train element k", "rpm"),
        "n_0": ("Reference (compressor) speed", "rpm"), r"\omega_0": ("Speed at the trip (maximum continuous)", "rad/s"),
        "P_{g0}": ("Gas power just after the trip", "kW"), "P_{m0}": ("Mechanical losses at the trip speed", "kW"), "t_{cd}": ("Coast-down time to 5 % speed", "s"),
        "t_{st}": ("Standby pump start time", "s"), "t_{min}": ("Smallest rundown time", "min"), r"\Delta V": ("Oil the accumulator must give", "L"), "p_1": ("Accumulator pressure, charged (absolute)", "bara"),
        "p_2": ("Least accumulator pressure that holds the header above the trip (absolute)", "bara"), "p_0": ("Precharge pressure (absolute)", "bara"),
        "V_0": ("Accumulator gas volume", "L"), "n": ("Polytropic exponent of the precharge gas", "-"),
        "p_{al}": ("Low oil pressure alarm and standby start", "barg"), "p_{tr}": ("Low oil pressure trip", "barg")})

    rec.step("Normal oil flow", r"Q_n = \sum_i Q_i,\qquad Q_i = \frac{P_i}{\rho\,c_p\,\Delta T}\ \text{(unless the bearing model gives } Q_i)",
             {r"\rho": (rho, "kg/m³"), "c_p": (cp, "J/(kg K)"), r"\Delta T": (dT, "K")}, q_n * 60000, "L/min", "Q_n",
             note=f"{len(rows)} consumers, listed in the consumer table", ui="Normal oil flow")
    rec.step("Journal bearing losses", r"P_j = \sum_{journal} P_i", {}, j_loss, "kW", "P_j", note="All journal bearings of the train's casings",
             ui="Journal losses")
    rec.step("Thrust bearing losses", r"P_{t,tot} = \sum_{thrust} P_i", {}, t_loss, "kW", "P_{t,tot}", ui="Thrust loss")
    rec.step("Heat to the oil from the consumers", r"P_L = \sum_i P_i", {}, loss_tot / 1e3, "kW", "P_L", ui="Total losses")
    rec.step("Mixed return temperature", r"T_r = \frac{\sum_i Q_i\,T_i}{\sum_i Q_i}", {"T_s": (T_s, "°C")}, q_ret_t, "°C", "T_r",
             note="Drains mix in the reservoir; heat loss of the drain piping neglected")

    # ------------------------------------------------------------------ pumps, pressure budget, valves
    q_p = lb.pump_margin * q_n
    p_req = lb.supply_pressure_barg + lb.filter_dirty_pressure_drop_bar + lb.cooler_pressure_drop_bar + lb.tcv_pressure_drop_bar \
        + lb.piping_pressure_drop_bar + 0.5
    p_d = lb.pump_discharge_pressure_barg
    hyd = q_p * p_d * F_DROP
    p_shaft = hyd / lb.pump_efficiency
    p_rv = max(1.10 * p_d, p_d + 1.72)
    p_at_rv = q_p * p_rv * F_DROP / lb.pump_efficiency
    motor = next((m for m in MOTOR_KW if m >= p_at_rv / 1e3), math.ceil(p_at_rv / 1e3))
    rec.step("Pump rated flow", r"Q_p = k_p\,Q_n", {"k_p": lb.pump_margin, "Q_n": (q_n * 60000, "L/min")}, q_p * 60000, "L/min", "Q_p",
             note=f"Each of the main and standby pumps ({API614['pumps']})", ui="Pump rated flow")
    rec.step("Least pump discharge pressure", r"p_{req} = p_h + \Delta p_f + \Delta p_c + \Delta p_{tcv} + \Delta p_{pi} + \Delta p_{pcv}",
             {"p_h": (lb.supply_pressure_barg, "barg"), r"\Delta p_f": (lb.filter_dirty_pressure_drop_bar, "bar"), r"\Delta p_c": (lb.cooler_pressure_drop_bar, "bar"),
              r"\Delta p_{tcv}": (lb.tcv_pressure_drop_bar, "bar"), r"\Delta p_{pi}": (lb.piping_pressure_drop_bar, "bar"), r"\Delta p_{pcv}": (0.5, "bar")},
             p_req, "barg", "p_{req}", note="Header pressure held with a dirty filter and the control valve still in control", ui="Least pump discharge pressure")
    rec.step("Pump shaft power", r"P_p = \frac{Q_p\,p_d}{\eta_p}", {"Q_p": (q_p, "m³/s"), "p_d": (p_d * F_DROP, "Pa"), r"\eta_p": lb.pump_efficiency},
             p_shaft / 1e3, "kW", "P_p", note="Flooded suction (reservoir level ≈ pump inlet)", ui="Pump shaft power")
    rec.step("Relief valve set pressure", r"p_{rv} = \max(1.10\,p_d,\ p_d + 1.72\ \mathrm{bar})", {"p_d": (p_d, "barg")}, p_rv, "barg", "p_{rv}",
             note="Above the highest operating pressure by 10 % or 1.72 bar, whichever is more (typical relief margin)", ui="Relief valve set pressure")
    rec.step("Pump power at the relief setting", r"P_{rv} = \frac{Q_p\,p_{rv}}{\eta_p}", {"Q_p": (q_p, "m³/s"), "p_{rv}": (p_rv * F_DROP, "Pa"), r"\eta_p": lb.pump_efficiency},
             p_at_rv / 1e3, "kW", "P_{rv}", note=f"Positive-displacement pump driver rated for the relief-valve setting; next standard motor {motor:g} kW",
             ui="Pump power at relief setting")
    sg = oil_density(T_s) / 999.0
    q_smax, q_smin = max(2 * q_p - q_n, 0.0), max(q_p - q_n, 0.0)
    dp_pcv = p_d * F_DROP
    cv_pmax, cv_pmin = cv_liquid(q_smax, dp_pcv, sg), cv_liquid(q_smin, dp_pcv, sg)
    rec.step("Spill-back valve Cv (both pumps)", r"C_v = Q_{s,max}\,\sqrt{\frac{SG}{\Delta p_v}},\quad Q_{s,max} = 2\,Q_p - Q_n",
             {"Q_{s,max}": (q_smax * GPM_PER_M3S, "US gpm"), "SG": sg, r"\Delta p_v": (dp_pcv * PSI_PER_PA, "psi")}, cv_pmax, "", "C_v",
             note="Back-pressure valve from the pump discharge to the reservoir, controlled on the header pressure; it must pass the "
                  "excess with both pumps running", ui="PCV Cv (both pumps)")
    cv_tcv = cv_liquid(q_n, lb.tcv_pressure_drop_bar * F_DROP, sg)
    rec.step("Temperature control valve Cv", r"C_v = Q_n\,\sqrt{\frac{SG}{\Delta p_v}}",
             {"Q_n": (q_n * GPM_PER_M3S, "US gpm"), "SG": sg, r"\Delta p_v": (lb.tcv_pressure_drop_bar * F_DROP * PSI_PER_PA, "psi")}, cv_tcv, "", "C_v",
             note="Three-way valve mixing cooled and bypassed oil to hold the supply temperature", ui="TCV Cv")

    # ------------------------------------------------------------------ coolers
    duty = loss_tot + p_shaft
    water = lb.cooler_medium == "water"
    c_in = lb.cooling_water_inlet_c if water else lb.air_inlet_c
    c_rise = lb.cooling_water_rise_c if water else lb.air_rise_c
    c_out = c_in + c_rise
    t_hi = T_s + duty / (rcp * q_n) if q_n > 0 else T_s
    d1, d2 = t_hi - c_out, T_s - c_in
    if d1 <= 0 or d2 <= 0:
        rec.warn("Coolant too warm for the oil supply temperature (temperature cross): the cooler cannot hold the supply temperature")
        lmtd = float("nan")
    else:
        lmtd = (d1 - d2) / math.log(d1 / d2) if abs(d1 - d2) > 1e-9 else d1
    Fc = f_correction_12(t_hi, T_s, c_in, c_out) if lmtd == lmtd else float("nan")
    u_c = lb.cooler_u_w_m2k if water else lb.air_cooler_u_w_m2k
    u_d = 1 / (1 / u_c + (lb.fouling_oil_m2k_kw + lb.fouling_coolant_m2k_kw) / 1e3)
    area = duty / (u_d * Fc * lmtd) if (lmtd == lmtd and Fc == Fc and Fc > 0) else float("nan")
    cw, ca = 4180.0, 1006.0
    coolant = duty / (cw * c_rise) / 1000 * 3600 if water else duty / (ca * c_rise)
    rec.step("Cooler duty", r"\Phi = P_L + P_{pump}", {"P_L": (loss_tot / 1e3, "kW"), "P_{pump}": (p_shaft / 1e3, "kW")}, duty / 1e3, "kW", r"\Phi",
             note="Pump power ends as heat in the oil (spill-back throttling); reservoir losses neglected (conservative)", ui="Cooler duty")
    rec.step("Cooler LMTD", r"\Delta T_{lm} = \frac{\Delta T_1 - \Delta T_2}{\ln(\Delta T_1/\Delta T_2)},\quad \Delta T_1 = T_r - T_{c,out},\ \Delta T_2 = T_s - T_{c,in}",
             {"T_r": (t_hi, "°C"), "T_s": (T_s, "°C"), "T_{c,in}": (c_in, "°C"), "T_{c,out}": (c_out, "°C"), r"\Delta T_1": (d1, "K"), r"\Delta T_2": (d2, "K")},
             lmtd, "K", r"\Delta T_{lm}", note="Oil enters at the return temperature with the pump heat added", ui="Cooler LMTD")
    rec.step("LMTD correction", r"F = \frac{\sqrt{R^2+1}\,\ln\frac{1-P}{1-PR}}{(R-1)\,\ln\frac{2-P(R+1-\sqrt{R^2+1})}{2-P(R+1+\sqrt{R^2+1})}}",
             {"R": ((t_hi - T_s) / max(c_rise, 1e-9), ""), "P": (c_rise / max(t_hi - c_in, 1e-9), "")}, Fc, "", "F",
             note="One shell pass, two tube passes (TEMA shell-and-tube)" if water else "Multi-pass cross flow taken as a 1-2 exchanger (close, slightly conservative)")
    rec.step("Fouled heat transfer coefficient", r"U_d = \left(\frac{1}{U_c} + R_{fo} + R_{fc}\right)^{-1}",
             {"U_c": (u_c, "W/(m² K)"), "R_{fo}": (lb.fouling_oil_m2k_kw / 1e3, "m² K/W"), "R_{fc}": (lb.fouling_coolant_m2k_kw / 1e3, "m² K/W")}, u_d, "W/(m² K)", "U_d")
    rec.step("Cooler area", r"A_c = \frac{\Phi}{U_d\,F\,\Delta T_{lm}}", {r"\Phi": (duty, "W"), "U_d": (u_d, "W/(m² K)"), "F": Fc, r"\Delta T_{lm}": (lmtd, "K")},
             area, "m²", "A_c", note=f"Each of two 100 % coolers with a transfer valve ({API614['coolers']}, {API614['transfer']})", ui="Cooler area (incl. fouling)")
    if water:
        rec.step("Cooling water", r"\dot V_w = \frac{\Phi}{c_w\,\Delta T_c}", {r"\Phi": (duty, "W"), "c_w": (cw, "J/(kg K)"), r"\Delta T_c": (c_rise, "K")},
                 coolant, "m³/h", r"\dot V_w", note="Water taken as 1000 kg/m³; water at a lower pressure than the oil so a leak goes oil-to-water",
                 ui="Cooling water")
    else:
        rec.step("Cooling air", r"\dot m_a = \frac{\Phi}{c_a\,\Delta T_c}", {r"\Phi": (duty, "W"), "c_a": (ca, "J/(kg K)"), r"\Delta T_c": (c_rise, "K")},
                 coolant, "kg/s", r"\dot m_a", ui="Cooling air")

    # ------------------------------------------------------------------ filters
    nu_s, nu_38 = oil_kinematic_viscosity_cst(grade, T_s), oil_kinematic_viscosity_cst(grade, 38.0)
    T_st = max(temperature_for_viscosity(grade, lb.startup_max_viscosity_cst), lb.min_ambient_c)
    dpf_s = lb.filter_pressure_drop_bar * (nu_s * oil_density(T_s)) / (nu_38 * oil_density(38.0))
    dpf_st = lb.filter_pressure_drop_bar * oil_kinematic_viscosity_cst(grade, T_st) * oil_density(T_st) / (nu_38 * oil_density(38.0))
    rec.step("Clean filter pressure drop at the supply temperature", r"\Delta p_{f,s} = \Delta p_{f,38}\,\frac{\rho_s\,\nu_s}{\rho_{38}\,\nu_{38}}",
             {r"\Delta p_{f,38}": (lb.filter_pressure_drop_bar, "bar"), r"\nu_s": (nu_s, "cSt"), r"\nu_{38}": (nu_38, "cSt")}, dpf_s, "bar",
             r"\Delta p_{f,s}", note="Laminar flow through the element: pressure drop in proportion to the dynamic viscosity; "
                                     f"at the start viscosity {lb.startup_max_viscosity_cst:g} cSt it is {dpf_st:.2f} bar", ui="Clean filter dp in service")
    # ------------------------------------------------------------------ coast-down (train inertia and losses)
    n0 = float(casings[0].get("speed_rpm") or ((omega or 0) * 30 / math.pi)) if casings else (omega or 0) * 30 / math.pi
    J, j_rows = 0.0, []
    comps = ((torsional or {}).get("model") or {}).get("components") or []
    for c in comps:
        if c.get("ip_kgm2") and c.get("speed_rpm"):
            jk = float(c["ip_kgm2"]) * (float(c["speed_rpm"]) / n0) ** 2
            J += jk
            j_rows.append({"element": c.get("name"), "ip_kgm2": float(c["ip_kgm2"]), "speed_rpm": float(c["speed_rpm"]), "referred_kgm2": jk})
    in_model = {str(c.get("name", "")).lower() for c in comps}
    for ci, cas in enumerate(casings):
        ip = float((cas.get("mass_properties") or {}).get("ip_kgm2") or 0.0)
        name = cas.get("label") or f"Casing {ci + 1}"
        if comps and (ci == 0 or any(name.lower() in m for m in in_model)):
            continue
        n_k = float(cas.get("speed_rpm") or n0)
        jk = ip * (n_k / n0) ** 2
        J += jk
        j_rows.append({"element": name, "ip_kgm2": ip, "speed_rpm": n_k, "referred_kgm2": jk})
    if not comps:
        A.append("No torsional model: train inertia from the rotors only (driver and couplings not included)")
    w0 = n0 * mcs * math.pi / 30
    p_g0 = lb.coastdown_gas_power_fraction * shaft_kw * 1e3
    p_m0 = loss_tot + 0.0
    t_cd = coastdown_time(J, w0, p_g0, p_m0) if J > 0 and w0 > 0 else 0.0
    rec.step("Train inertia at the compressor speed", r"J = \sum_k J_k\,\left(\frac{n_k}{n_0}\right)^2", {"n_0": (n0, "rpm")}, J, "kg m²", "J",
             note="Driver, couplings, gear and rotors from the torsional model (and any casing outside it)", ui="Train inertia")
    rec.step("Coast-down time", r"t_{cd} = \frac{J}{b}\,\ln\frac{\omega_0\,(a\,\omega_1 + b)}{\omega_1\,(a\,\omega_0 + b)},\quad a = \frac{P_{g0}}{\omega_0^3},\ "
             r"b = \frac{P_{m0}}{\omega_0^2},\ \omega_1 = 0.05\,\omega_0",
             {"J": (J, "kg m²"), r"\omega_0": (w0, "rad/s"), "P_{g0}": (p_g0 / 1e3, "kW"), "P_{m0}": (p_m0 / 1e3, "kW")}, t_cd, "s", "t_{cd}",
             note=f"No driver torque after the trip; gas power {lb.coastdown_gas_power_fraction:.0%} of rated falling with speed cubed (recycle open), "
                  "bearing and gear losses with speed squared; to 5 % speed", ui="Coast-down time")
    A.append(f"Coast-down: train inertia {J:.1f} kg m² at {n0:.0f} rpm; trip from the maximum continuous speed; gas power "
             f"{lb.coastdown_gas_power_fraction:.0%} of rated at the trip (anti-surge valve open) falling as speed cubed; mechanical losses as "
             "speed squared; time to 5 % speed. An estimate: the vendor's coast-down curve replaces it")

    # ------------------------------------------------------------------ rundown tank, accumulator
    sup = lb.coastdown_supply
    t_rt = max(t_cd / 60, lb.rundown_min_time_min)
    v_rt = q_n * t_rt * 60 if sup in ("rundown_tank", "both") else 0.0
    if v_rt:
        rec.step("Rundown tank volume", r"V_{rt} = Q_n\,\max(t_{cd},\ t_{min})", {"Q_n": (q_n * 60000, "L/min"), "t_{cd}": (t_cd / 60, "min"),
                 "t_{min}": (lb.rundown_min_time_min, "min")}, v_rt * 1000, "L", "V_{rt}",
                 note=f"Elevated tank feeding the header by gravity when both pumps are lost, full normal flow assumed (conservative) "
                      f"({API614['rundown']})", ui="Rundown tank volume")
    p_tr = 0.5 * lb.supply_pressure_barg
    p_al = p_tr + 0.6 * (lb.supply_pressure_barg - p_tr)
    acc = None
    if sup in ("accumulator", "both"):
        dv = q_n * lb.standby_start_s
        p1 = p_d + 1.01325
        p2 = p_req - lb.supply_pressure_barg + p_al + 1.01325
        p0 = 0.9 * p2
        nexp = 1.4
        den = (p0 / p2) ** (1 / nexp) - (p0 / p1) ** (1 / nexp)
        v0 = dv / den if den > 0 else float("nan")
        acc = {"oil_l": dv * 1000, "p1_bara": p1, "p2_bara": p2, "precharge_bara": p0, "gas_volume_l": v0 * 1000, "start_time_s": lb.standby_start_s}
        rec.step("Accumulator gas volume", r"V_0 = \frac{\Delta V}{(p_0/p_2)^{1/n} - (p_0/p_1)^{1/n}},\quad \Delta V = Q_n\,t_{st},\ p_0 = 0.9\,p_2",
                 {r"\Delta V": (dv * 1000, "L"), "t_{st}": (lb.standby_start_s, "s"), "p_1": (p1, "bara"), "p_2": (p2, "bara"), "p_0": (p0, "bara"), "n": nexp},
                 v0 * 1000, "L", "V_0", note="Bladder accumulator on the pump discharge bridges the standby pump start; fast (adiabatic) discharge; "
                                             f"p_2 holds the header at the alarm setting with a dirty filter ({API614['accumulator']})", ui="Accumulator volume")

    # ------------------------------------------------------------------ reservoir and heater
    q_ls = q_n * 1000
    v_ret = q_n * lb.reservoir_retention_min * 60
    v_w = q_n * lb.reservoir_working_time_min * 60
    v_rd = 1.1 * (q_n * lb.system_holdup_time_min * 60 + v_rt + (acc["oil_l"] / 1000 if acc else 0.0))
    v_tot = (v_ret + v_rd) / 0.9
    a_fs_min = lb.reservoir_free_surface_m2_per_l_s * q_ls
    a_fs = max(a_fs_min, v_ret / lb.reservoir_max_level_m)
    W_r = math.sqrt(a_fs / 2)
    L_r = 2 * W_r
    h_op, h_top = v_ret / a_fs, v_tot / a_fs
    h_min = h_op - v_w / a_fs
    rec.step("Retention capacity", r"V_{ret} = Q_n\,t_r", {"Q_n": (q_n * 60000, "L/min"), "t_r": (lb.reservoir_retention_min, "min")}, v_ret * 1000, "L", "V_{ret}",
             note=f"Oil below the maximum operating level: time for air and water to separate ({API614['reservoir']})", ui="Retention capacity")
    rec.step("Working capacity", r"V_w = Q_n\,t_w", {"Q_n": (q_n * 60000, "L/min"), "t_w": (lb.reservoir_working_time_min, "min")}, v_w * 1000, "L", "V_w",
             note="Between the maximum and minimum operating levels: what the system may draw before the low-level alarm", ui="Working capacity")
    rec.step("Rundown capacity", r"V_{rd} = 1.1\,(Q_n\,t_h + V_{rt} + \Delta V)", {"Q_n": (q_n * 60000, "L/min"), "t_h": (lb.system_holdup_time_min, "min"),
             "V_{rt}": (v_rt * 1000, "L"), r"\Delta V": ((acc["oil_l"] if acc else 0.0), "L")}, v_rd * 1000, "L", "V_{rd}",
             note="Above the maximum operating level: all oil that drains back at a stop (coolers, filters, piping, rundown tank, accumulator) plus 10 %")
    rec.step("Reservoir volume", r"V_{tot} = \frac{V_{ret} + V_{rd}}{0.9}", {"V_{ret}": (v_ret * 1000, "L"), "V_{rd}": (v_rd * 1000, "L")}, v_tot * 1000, "L", "V_{tot}",
             note="10 % vapour space above the rundown level", ui="Reservoir volume")
    rec.step("Free surface", r"A_{fs} = \max\left(a_{fs}\,Q_n,\ \frac{V_{ret}}{h_{max}}\right)",
             {"a_{fs}": (lb.reservoir_free_surface_m2_per_l_s, "m²/(L/s)"), "Q_n": (q_ls, "L/s"), "V_{ret}": (v_ret, "m³"), "h_{max}": (lb.reservoir_max_level_m, "m")},
             a_fs, "m²", "A_{fs}", note=f"Plan {L_r:.2f} × {W_r:.2f} m (2:1); oil depth {h_op:.2f} m at the maximum operating level", ui="Free surface")
    m_oil = oil_density(0.5 * (lb.min_ambient_c + T_st)) * v_ret
    a_wall = a_fs + 2 * (L_r + W_r) * h_op
    u_res = 5.0
    p_loss = u_res * a_wall * max(0.5 * (T_st - lb.min_ambient_c), 0.0)
    p_heat = m_oil * oil_cp(0.5 * (lb.min_ambient_c + T_st)) * max(T_st - lb.min_ambient_c, 0.0) / (lb.heater_heatup_hours * 3600) + p_loss
    a_el = p_heat / lb.heater_watt_density_w_cm2
    rec.step("Least start temperature", r"T_{st}:\ \nu(T_{st}) = \nu_{st}", {r"\nu_{st}": (lb.startup_max_viscosity_cst, "cSt")}, T_st, "°C", "T_{st}",
             note=f"{grade} viscosity-temperature line; start permissive on the reservoir temperature", ui="Least start temperature")
    rec.step("Heater power", r"P_h = \frac{m\,c_p\,(T_{st} - T_a)}{t_{hu}} + P_{loss},\quad P_{loss} = U_{res}\,A_{res}\,\frac{T_{st} - T_a}{2}",
             {"m": (m_oil, "kg"), "c_p": (oil_cp(0.5 * (lb.min_ambient_c + T_st)), "J/(kg K)"), "T_{st}": (T_st, "°C"), "T_a": (lb.min_ambient_c, "°C"),
              "t_{hu}": (lb.heater_heatup_hours, "h"), "U_{res}": (u_res, "W/(m² K)"), "A_{res}": (a_wall, "m²")}, p_heat / 1e3, "kW", "P_h",
             note="Charge at the maximum operating level heated from the lowest site temperature; uninsulated wetted walls lose heat at the mean "
                  "temperature difference", ui="Heater power")
    rec.step("Heater sheath area", r"A_{el} = \frac{P_h}{w_h}", {"P_h": (p_heat, "W"), "w_h": (lb.heater_watt_density_w_cm2, "W/cm²")}, a_el, "cm²", "A_{el}",
             note="Low watt density so the oil does not coke on the sheath; heater interlocked off at low level")
    nu_d = oil_kinematic_viscosity_cst(grade, q_ret_t)

    # ------------------------------------------------------------------ instruments and set points
    t_drain_max = max((r["oil_out_c"] for r in rows if r["kind"] in ("journal", "thrust")), default=T_s + dT)
    instr = [
        {"instrument": "PIT header (2oo3)", "service": "Oil header pressure", "normal": lb.supply_pressure_barg, "setpoint": p_al, "unit": "barg",
         "action": "Low: alarm and standby pump auto-start", "logic": "Well above the trip so the standby pump (and accumulator) can restore pressure first"},
        {"instrument": "PIT header (2oo3)", "service": "Oil header pressure", "normal": lb.supply_pressure_barg, "setpoint": p_tr, "unit": "barg",
         "action": "Low-low: train trip", "logic": "Least header pressure for a full film at the bearings; two-out-of-three voting avoids spurious trips"},
        {"instrument": "PI pump discharge", "service": "Each pump discharge", "normal": p_d, "setpoint": p_rv, "unit": "barg",
         "action": "Relief valve lifts", "logic": "Relief set above the highest operating pressure"},
        {"instrument": "PDIT filters", "service": "Filter differential pressure", "normal": dpf_s, "setpoint": lb.filter_dirty_pressure_drop_bar,
         "unit": "bar", "action": "High: alarm, change over to the clean filter", "logic": "Change elements before they near the collapse rating"},
        {"instrument": "TIT header", "service": "Oil supply temperature", "normal": T_s, "setpoint": T_s + 5.0, "unit": "°C",
         "action": "High: alarm", "logic": "TCV holds the supply temperature; 5 K above it means the cooler or TCV is failing"},
        {"instrument": "TIT bearing drains", "service": "Hottest bearing drain", "normal": t_drain_max, "setpoint": t_drain_max + 10.0, "unit": "°C",
         "action": "High: alarm", "logic": "10 K above the design drain temperature; bearing metal temperatures carry the trips"},
        {"instrument": "TIT reservoir", "service": "Reservoir temperature", "normal": T_s, "setpoint": T_st, "unit": "°C",
         "action": "Low: start permissive, heater on", "logic": f"{grade} at or below {lb.startup_max_viscosity_cst:g} cSt; heater off about 10 K higher"},
        {"instrument": "LIT reservoir", "service": "Reservoir level", "normal": h_op * 1000, "setpoint": h_min * 1000, "unit": "mm",
         "action": "Low: alarm", "logic": "Minimum operating level: the working capacity is used up"},
        {"instrument": "LIT reservoir", "service": "Reservoir level", "normal": h_op * 1000, "setpoint": max(h_min * 1000 - 100, 50.0), "unit": "mm",
         "action": "Low-low: heater off (and pump protection)", "logic": "Heater elements must stay submerged"},
        {"instrument": "LIT reservoir", "service": "Reservoir level", "normal": h_op * 1000, "setpoint": h_op * 1000 + 50, "unit": "mm",
         "action": "High: alarm", "logic": "Above the maximum operating level (water ingress or rundown oil not yet returned)"},
    ]
    if v_rt:
        instr.append({"instrument": "LSL rundown tank", "service": "Rundown tank level", "normal": None, "setpoint": None, "unit": "",
                      "action": "Low: start permissive (tank full, overflow sight glass shows flow)", "logic": "The tank must be full before the train starts"})
    if acc:
        instr.append({"instrument": "PI accumulator", "service": "Accumulator precharge", "normal": acc["precharge_bara"] - 1.01325, "setpoint": None, "unit": "barg",
                      "action": "Check at shutdown", "logic": "Precharge at 90 % of the least working pressure"})
    if water:
        instr.append({"instrument": "TI / PI cooling water", "service": "Cooling water in and out", "normal": c_in, "setpoint": None, "unit": "°C",
                      "action": "Local indication", "logic": "Water pressure below the oil pressure"})

    # ------------------------------------------------------------------ checks
    def chk(check, criterion, value, status, ref, note=""):
        return {"check": check, "criterion": criterion, "value": value, "status": status, "reference": ref, "note": note}
    rise = q_ret_t - T_s
    checks = [
        chk("Oil temperature rise across the consumers", "<= 28 K (typical)", f"{rise:.1f} K", "pass" if rise <= 28 else "attention", API614["general"]),
        chk("Oil cooler temperature approach", "No temperature cross; approach >= 5 K",
            f"LMTD {lmtd:.1f} K, approach {d2:.1f} K" if lmtd == lmtd else "temperature cross",
            "fail" if lmtd != lmtd else ("pass" if d2 >= 5 else "attention"), API614["coolers"]),
        chk("Pump capacity margin", ">= 1.10 x normal flow (typical)", f"{lb.pump_margin:.2f}", "pass" if lb.pump_margin >= 1.10 else "attention", API614["pumps"]),
        chk("Pump discharge pressure", f">= {p_req:.2f} barg (pressure budget)", f"{p_d:.2f} barg", "pass" if p_d >= p_req - 1e-9 else "fail", API614["pumps"],
            "Header with a dirty filter, cooler, TCV, piping and the control margin of the PCV"),
        chk("Clean filter pressure drop at 38 °C", "<= 0.35 bar (typical)", f"{lb.filter_pressure_drop_bar:.2f} bar", "pass" if lb.filter_pressure_drop_bar <= 0.35 else "attention", API614["filters"]),
        chk("Filtration rating", "<= 10 µm (typical)", f"{lb.filter_rating_um:g} µm", "pass" if lb.filter_rating_um <= 10 else "attention", API614["filters"]),
        chk("Reservoir retention time", ">= 8 min of normal flow (typical)", f"{lb.reservoir_retention_min:g} min",
            "pass" if lb.reservoir_retention_min >= 8 else "attention", API614["reservoir"]),
        chk("Reservoir working capacity", ">= 5 min of normal flow (typical)", f"{lb.reservoir_working_time_min:g} min",
            "pass" if lb.reservoir_working_time_min >= 5 else "attention", API614["reservoir"]),
        chk("Coast-down oil supply", "Rundown tank (or shaft-driven main pump) for loss of both pumps",
            {"rundown_tank": f"rundown tank {v_rt * 1000:.0f} L", "both": f"rundown tank {v_rt * 1000:.0f} L and accumulator",
             "accumulator": "accumulator only", "none": "none"}[sup],
            "pass" if sup in ("rundown_tank", "both") or lb.main_pump_drive == "shaft" else "attention", API614["rundown"],
            f"Estimated coast-down {t_cd:.0f} s" + ("" if sup in ("rundown_tank", "both") else "; the accumulator alone covers only the standby pump start")),
    ]
    if seal_type == "oil_film":
        checks.append(chk("Seal oil system", "Designed to API 614 Part 2 (overhead tank, drainers, degassing)", "flow and heat only", "review", API614["seal_oil"]))
    if tr.coupling_type == "gear":
        checks.append(chk("Gear coupling lubrication", "Continuous oil feed and drain from the console", f"{lb.gear_coupling_oil_l_min:g} L/min each", "review",
                          API614["general"]))
    for c in checks:
        if c["status"] in ("fail", "attention"):
            rec.warn(f"{c['check']}: {c['value']} ({c['criterion']})")

    pumps = {"type": lb.pump_type, "main_drive": lb.main_pump_drive, "standby_drive": "motor", "rated_flow_l_min": q_p * 60000,
             "discharge_pressure_barg": p_d, "required_discharge_barg": p_req, "hydraulic_kw": hyd / 1e3, "shaft_kw": p_shaft / 1e3,
             "power_at_relief_kw": p_at_rv / 1e3, "motor_kw": motor, "relief_set_barg": p_rv, "relief_flow_l_min": q_p * 60000}
    valves = {"pcv": {"type": "back-pressure (spill-back) to the reservoir, on header pressure", "cv_max": cv_pmax, "cv_min": cv_pmin,
                      "flow_max_l_min": q_smax * 60000, "flow_min_l_min": q_smin * 60000, "dp_bar": p_d},
              "tcv": {"type": "three-way mixing, cooler bypass", "cv": cv_tcv, "flow_l_min": q_n * 60000, "dp_bar": lb.tcv_pressure_drop_bar, "setpoint_c": T_s},
              "relief": {"set_barg": p_rv, "flow_l_min": q_p * 60000}}
    coolers = {"arrangement": "twin 100 % with a transfer valve", "medium": lb.cooler_medium, "duty_kw": duty / 1e3, "oil_in_c": t_hi, "oil_out_c": T_s,
               "coolant_in_c": c_in, "coolant_out_c": c_out, "lmtd_c": lmtd, "f_correction": Fc, "u_clean_w_m2k": u_c, "u_fouled_w_m2k": u_d,
               "area_m2": area, "approach_k": d2, ("water_m3_h" if water else "air_kg_s"): coolant, "dp_bar": lb.cooler_pressure_drop_bar}
    filters = {"arrangement": "twin 100 % with a transfer valve", "rating_um": lb.filter_rating_um, "clean_dp_38c_bar": lb.filter_pressure_drop_bar,
               "clean_dp_bar": dpf_s, "clean_dp_start_bar": dpf_st, "dirty_dp_bar": lb.filter_dirty_pressure_drop_bar, "flow_l_min": q_n * 60000,
               "collapse_dp_min_bar": 3.5}
    reservoir = {"retention_l": v_ret * 1000, "working_l": v_w * 1000, "rundown_l": v_rd * 1000, "total_l": v_tot * 1000, "free_surface_m2": a_fs,
                 "free_surface_min_m2": a_fs_min, "length_m": L_r, "width_m": W_r, "max_operating_level_mm": h_op * 1000, "min_operating_level_mm": h_min * 1000,
                 "height_m": h_top, "charge_kg": m_oil, "start_temperature_c": T_st, "heater_kw": p_heat / 1e3, "heater_sheath_cm2": a_el,
                 "heat_loss_kw": p_loss / 1e3}
    coast = {"train_inertia_kgm2": J, "reference_speed_rpm": n0, "trip_speed_rpm": n0 * mcs, "gas_power_kw": p_g0 / 1e3, "mech_loss_kw": p_m0 / 1e3,
             "time_s": t_cd, "supply": sup, "rundown_tank_l": v_rt * 1000, "rundown_time_min": t_rt if v_rt else 0.0, "accumulator": acc, "inertia": j_rows}
    oil = {"grade": grade, "supply_c": T_s, "return_c": q_ret_t, "viscosity_supply_cst": nu_s, "viscosity_return_cst": nu_d, "viscosity_38c_cst": nu_38,
           "density_kg_m3": rho, "cp_j_kgk": cp}
    console = [("Oil grade", grade, ""), ("Normal oil flow", q_n * 60000, "L/min"), ("Heat load (consumers + pump)", duty / 1e3, "kW"),
               ("Supply / return temperature", f"{T_s:.0f} / {q_ret_t:.1f}", "°C"), ("Header pressure", lb.supply_pressure_barg, "barg"),
               ("Pumps", f"2 × {lb.pump_type}, {q_p * 60000:.0f} L/min at {p_d:.1f} barg, {motor:g} kW motors", ""),
               ("Relief valves", f"{p_rv:.2f} barg", ""), ("Coolers", f"2 × 100 % {lb.cooler_medium}, {area:.1f} m² each" if area == area else "temperature cross", ""),
               ("Filters", f"2 × 100 %, {lb.filter_rating_um:g} µm", ""), ("Reservoir", f"{v_tot * 1000:.0f} L total, {L_r:.2f} × {W_r:.2f} m", ""),
               ("Heater", p_heat / 1e3, "kW"), ("Rundown tank", v_rt * 1000 if v_rt else "none", "L" if v_rt else ""),
               ("Accumulator", acc["gas_volume_l"] if acc else "none", "L" if acc else ""), ("Oil charge", (v_ret + v_rd) * 1000, "L")]

    return {"consumers": rows, "journal_loss_kw": j_loss, "thrust_loss_kw": t_loss, "total_loss_kw": loss_tot / 1e3,
            "oil_viscosity_cst_at_drain": nu_d, "normal_flow_l_min": q_n * 60000, "pump_rated_flow_l_min": q_p * 60000,
            "pump_hydraulic_kw": hyd / 1e3, "pump_shaft_kw": p_shaft / 1e3, "pump_motor_kw": motor, "cooler_duty_kw": duty / 1e3,
            "cooler_lmtd_c": lmtd, "cooler_area_m2": area, "cooling_water_m3_h": coolant if water else 0.0,
            "reservoir_working_l": v_w * 1000, "reservoir_retention_l": v_ret * 1000, "reservoir_total_l": v_tot * 1000,
            "heater_kw": p_heat / 1e3, "rundown_tank_l": v_rt * 1000, "coastdown_s": t_cd, "return_temperature_c": q_ret_t,
            "filter_dp_bar": dpf_s, "supply_pressure_barg": lb.supply_pressure_barg, "relief_set_barg": p_rv,
            "oil": oil, "pumps": pumps, "valves": valves, "coolers": coolers, "filters": filters, "reservoir": reservoir, "coastdown": coast,
            "instruments": instr, "checks": checks, "console": [{"item": a, "value": b, "unit": c} for a, b, c in console],
            "clauses": API614, "trace": rec}
