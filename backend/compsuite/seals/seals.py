"""Seal calculations.

* Labyrinth leakage (0.7.10): Neumann's tooth-by-tooth equation as used by Childs & Scharrer (1986) for the labyrinth
  bulk-flow model, m = mu1 mu2 A sqrt((p_(i-1)^2 - p_i^2) / (Z R T)) for every tooth, with Chaplygin's contraction
  coefficient mu1 (pressure-ratio dependent, about 0.61 for the small per-tooth ratios of compressor labyrinths) and
  Neumann's kinetic-energy carry-over mu2 = sqrt(N / (N (1 - j) + j)), j = 1 - (1 + 16.6 c/s)^-2. Up to 0.7.9 Martin's
  formula with a constant discharge coefficient 0.71 (Egli's single-orifice value) and Hodkinson's carry-over was used:
  about 10-14 % higher for the same seal. A tooth whose pressure ratio falls below the critical value passes no more than
  its critical flow (last-tooth choking).
* Side cavities (0.7.10): the gas core turns at K omega with K from the through-flow (Poncet, Chauve & Le Gal 2005,
  K = 2 (5.9 C_qr + 0.63)^(5/7) - 1, C_qr = Q Re_r^(1/5) / (2 pi omega r^3), Q > 0 radially inward). The seal leakage
  is that through-flow, so the eye, interstage and division-wall seal flows are solved together with the cavity pressure
  that drives them (inward leakage spins the core up and lowers the seal pressure; outward flow slows it).
* Aerodynamic cross-coupling per stage: modified Wachel formula as used for
  API 617 Level I screening, q = Bc * T / (Dc * Hc) * (rho_d / rho_s), with
  T the stage torque (equivalent to Bc*C*P/(Dc*Hc*N) in API units).
* Dry gas seals: leakage scaled from a vendor reference point
  (leakage ~ p^1.5 is typical of spiral-groove seals; replace with vendor
  curves), and seal-gas conditioning checks: superheat margin above the
  hydrocarbon/water dew point and Joule-Thomson cooling across the seal
  faces (isenthalpic expansion on the real-gas model).
* Damper seals (hole-pattern, honeycomb, pocket damper) for the balance piston / division wall and interstage seals:
  seals.damper.
"""

from __future__ import annotations

import logging

import math

from scipy.optimize import brentq

from compsuite.core.trace import record
from compsuite.core.units import R
from compsuite.thermo.backends import stage_gas

KAPPA_SEAL = 1.3            # isentropic exponent for Chaplygin's coefficient and the tooth critical ratio (its effect is small)
NEUMANN_J = 16.6            # Neumann carry-over constant (Childs & Scharrer 1986)


def hodkinson_carry_over(n_teeth: int, clearance: float, pitch: float) -> float:
    """Hodkinson (1939) carry-over factor (kept for reference; the leakage uses Neumann's, neumann_carry_over)."""
    ratio = (n_teeth - 1) / n_teeth * (clearance / pitch) / ((clearance / pitch) + 0.02)
    return 1.0 / math.sqrt(1.0 - ratio)


def neumann_carry_over(n_teeth: int, clearance: float, pitch: float) -> float:
    """Neumann's kinetic-energy carry-over coefficient mu2 of a see-through labyrinth (Childs & Scharrer 1986)."""
    j = 1.0 - (1.0 + NEUMANN_J * clearance / pitch) ** -2
    return math.sqrt(n_teeth / (n_teeth * (1.0 - j) + j))


def chaplygin(p_up: float, p_down: float, kappa: float = KAPPA_SEAL) -> float:
    """Chaplygin's flow (contraction) coefficient of one tooth, mu1 = pi / (pi + 2 - 5 beta + 2 beta^2),
    beta = (p_up/p_down)^((kappa-1)/kappa) - 1; pi/(pi+2) = 0.611 for a vanishing pressure drop."""
    b = (p_up / p_down) ** ((kappa - 1) / kappa) - 1.0 if p_down > 0 else 1.0
    b = min(b, 1.0)
    return math.pi / (math.pi + 2 - 5 * b + 2 * b * b)


def critical_ratio(kappa: float = KAPPA_SEAL) -> float:
    return (2 / (kappa + 1)) ** (kappa / (kappa - 1))


def tooth_pressures(m_flux: float, p_up: float, rt: float, clearance: float, n_teeth: int, mu2: float,
                    kappa: float = KAPPA_SEAL) -> list[float] | None:
    """Cavity pressures behind each tooth for a leakage m_flux per unit circumference (kg/(s m)), marching tooth by tooth;
    None when a tooth cannot pass the flow (above its critical flow)."""
    pc = critical_ratio(kappa)
    p, out = p_up, [p_up]
    for _ in range(n_teeth):
        mu1 = 0.611
        x = None
        for _ in range(5):
            x = p * p - (m_flux / (mu1 * mu2 * clearance)) ** 2 * rt
            mu1 = chaplygin(p, max(math.sqrt(max(x, 0.0)), pc * p), kappa)     # the coefficient stops at the critical ratio
        if x <= (pc * p) ** 2 * (1 - 1e-12):
            return None
        p = math.sqrt(x)
        out.append(p)
    return out


def neumann_flux(p_up: float, p_down: float, rt: float, clearance: float, n_teeth: int, mu2: float,
                 kappa: float = KAPPA_SEAL) -> tuple[float, list[float], bool]:
    """Leakage per unit circumference (kg/(s m)), cavity pressures and whether the last tooth chokes."""
    if p_down >= p_up:
        return 0.0, [p_up] * (n_teeth + 1), False
    hi = 0.6 * mu2 * clearance * p_up / math.sqrt(rt) * 1.5

    def g(m):
        ps = tooth_pressures(m, p_up, rt, clearance, n_teeth, mu2, kappa)
        return (ps[-1] - p_down) if ps else -p_up

    lo = 0.0
    if g(hi) > 0:      # should not happen (hi is above the flow of a single critical orifice)
        hi *= 4
    # bisection to the feasible boundary first, then a root solve when the exit pressure is reached unchoked
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if tooth_pressures(mid, p_up, rt, clearance, n_teeth, mu2, kappa) is None:
            hi = mid
        else:
            lo = mid
        if hi - lo < 1e-7 * hi:
            break
    m_ch = lo
    ps = tooth_pressures(m_ch, p_up, rt, clearance, n_teeth, mu2, kappa)
    if ps[-1] >= p_down:       # even at the critical flow of the last tooth the exit stays above p_down: choked
        return m_ch, ps, True
    m = brentq(g, 0.0, m_ch, xtol=1e-12, rtol=1e-10)
    return m, tooth_pressures(m, p_up, rt, clearance, n_teeth, mu2, kappa), False


def labyrinth_clearance(diameter: float) -> float:
    """Radial clearance of a see-through labyrinth with metal (aluminium alloy) teeth on the stationary part running on a steel
    rotor land, when none is entered: diametral 0.0025 D + 0.1 mm, halved.

    Basis (reviewed 0.7.6): API 617 sets no labyrinth clearance; it leaves the value to the vendor (stated on the datasheet) and
    asks that the rotor response stays inside the running clearance. Vendor practice for such labyrinths at eye, interstage,
    division wall and balance piston is a clearance that grows about linearly with the diameter, roughly 2 to 2.5 um per mm on
    the diameter, plus about 0.1 mm for assembly eccentricity and the bearing clearance. This rule is the upper end of that range
    (a conservative, i.e. high, leakage estimate). Abradable stators (teeth on the rotor cutting their own path) and honeycomb / hole-pattern
    seals run at roughly half these clearances: enter those clearances (seals.labyrinth_clearance_mm,
    balance_piston_clearance_mm), or pick the abradable labyrinth type (seals.labyrinth_type), which halves the rule."""
    return (0.0025 * diameter + 1e-4) / 2


def labyrinth_leakage(p_up: float, p_down: float, T_up: float, mw: float, Z: float, diameter: float, clearance: float,
                      n_teeth: int, pitch: float, carry_over: bool = True) -> dict:
    """Neumann / Childs-Scharrer labyrinth leakage (isothermal, tooth by tooth). carry_over=False: every tooth a full throttle
    (mu2 = 1; interlocking or stepped labyrinths, pocket damper blades)."""
    area = math.pi * diameter * clearance
    rt = Z * R / (mw / 1000.0) * T_up
    mu2 = neumann_carry_over(n_teeth, clearance, pitch) if carry_over else 1.0
    flux, ps, choked = neumann_flux(p_up, p_down, rt, clearance, n_teeth, mu2)
    m_dot = flux * math.pi * diameter
    pr = p_down / p_up if p_up > 0 else 1.0
    mu1 = chaplygin(ps[0], ps[1]) if len(ps) > 1 and ps[1] > 0 else 0.611
    # equivalent Martin factor (for the record): m = mu1 mu2 A p_u / sqrt(ZRT) * f_eq
    f_eq = m_dot / (mu1 * mu2 * area * p_up / math.sqrt(rt)) if p_up > p_down else 0.0
    # Summing the tooth equations, p_u^2 - p_N^2 = (m / (mu2 A))^2 ZRT sum(mu1_i^-2), gives the whole seal in closed form,
    # m = mu1_bar mu2 A sqrt((p_u^2 - p_N^2) / (N ZRT)) with the effective coefficient mu1_bar = sqrt(N / sum(mu1_i^-2)) and p_N
    # the pressure behind the last tooth (p_d unless it chokes): the record's checkable form of the same result.
    p_n = ps[-1] if ps else p_down
    dp2 = p_up**2 - p_n**2
    mu1_bar = m_dot / (mu2 * area * math.sqrt(dp2 / (n_teeth * rt))) if (dp2 > 0 and m_dot > 0) else mu1
    return {"mass_flow_kg_s": m_dot, "area_m2": area, "carry_over": mu2, "flow_coefficient": mu1, "martin_factor": f_eq,
            "mean_flow_coefficient": mu1_bar, "exit_pressure_pa": p_n,
            "last_tooth_choked": choked, "cavity_pressures_pa": ps, "pressure_ratio": pr}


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


CORE_ROTATION = 0.5   # fixed-K forced vortex of cavity_pressure(k=...): the impeller thrust model still uses K = 0.5
K_NO_FLOW = 2 * 0.63 ** (5 / 7) - 1       # 0.438: Poncet et al. core rotation without through-flow
SEAL_TYPES = ("labyrinth", "hole_pattern", "honeycomb", "pocket_damper")
SEAL_TYPE_NAMES = {"labyrinth": "Labyrinth", "hole_pattern": "Hole-pattern damper seal", "honeycomb": "Honeycomb damper seal",
                   "pocket_damper": "Pocket damper seal"}


def core_rotation(m_in: float, rho: float, mu: float, omega: float, r: float) -> float:
    """Core rotation K of an impeller side cavity at radius r (Poncet, Chauve & Le Gal 2005, turbulent rotor-stator cavity
    with through-flow): K = 2 (5.9 C_qr + 0.63)^(5/7) - 1, C_qr = Q Re_r^(1/5) / (2 pi omega r^3), Re_r = omega r^2 / nu,
    Q = m_in / rho the volume through-flow, positive radially inward (centripetal). Without through-flow K = 0.438; inward
    leakage spins the core up toward the disc speed, outward flow slows it (K = 0 when 5.9 C_qr + 0.63 <= 0.5^1.4).
    Limited to 0 <= K <= 1."""
    if omega <= 0 or r <= 0:
        return K_NO_FLOW
    nu = mu / rho
    cq = (m_in / rho) * (omega * r * r / nu) ** 0.2 / (2 * math.pi * omega * r**3)
    base = 5.9 * cq + 0.63
    if base <= 0.5**1.4:
        return 0.0
    return min(1.0, 2 * base ** (5 / 7) - 1)


_GL_X, _GL_W = [list(v) for v in __import__("numpy").polynomial.legendre.leggauss(12)]


def cavity_pressure(p2: float, rho2: float, omega: float, r2: float, r: float, k: float = CORE_ROTATION,
                    m_in: float | None = None, mu: float = 1.3e-5) -> float:
    """Static pressure at radius r in an impeller side cavity (Pa).

    The gas between the rotating disc (or cover) and the stationary wall turns as a core at K omega; the radial equilibrium
    dp/dr = rho (K omega)^2 r, integrated inward from the impeller exit (p2 at r2) with the exit density:
    * m_in None: K fixed (= k), p(r) = p2 - rho2 (k omega)^2 (r2^2 - r^2) / 2 (classical rotating-disc result);
    * m_in given (kg/s, positive radially inward): K(r) from the through-flow (core_rotation), integrated numerically
      (12-point Gauss), p(r) = p2 - rho2 omega^2 int_r^r2 K(r')^2 r' dr'."""
    if m_in is None:
        return p2 - 0.5 * rho2 * (k * omega) ** 2 * (r2**2 - r**2)
    if r >= r2 or omega <= 0:
        return p2
    a, b = 0.5 * (r2 - r), 0.5 * (r2 + r)
    s = sum(w * core_rotation(m_in, rho2, mu, omega, a * x + b) ** 2 * (a * x + b) for x, w in zip(_GL_X, _GL_W)) * a
    return p2 - rho2 * omega**2 * s


def effective_core(p2: float, p: float, rho2: float, omega: float, r2: float, r: float) -> float:
    """The constant K that gives the same pressure drop from r2 to r (for the record)."""
    if omega <= 0 or r >= r2:
        return 0.0
    return math.sqrt(max(p2 - p, 0.0) / (0.5 * rho2 * omega**2 * (r2**2 - r**2)))


def seal_flow(kind: str, p_a: float, T_a: float, p_b: float, T_b: float, mw: float, gas, diameter: float, clearance: float,
              n_teeth: int, pitch: float, sd=None, omega: float = 0.0, swirl: float = 0.0, length: float | None = None) -> dict:
    """Leakage of a seal between side a (nominal upstream) and side b, of any seal type (labyrinth or damper seal). When
    p_b > p_a the flow runs from b to a: computed that way and reported as reversed (never forced to the nominal direction)."""
    rev = p_b > p_a
    pu, tu, pd = (p_b, T_b, p_a) if rev else (p_a, T_a, p_b)
    area = math.pi * diameter * clearance
    if kind == "labyrinth" or kind is None:
        if pd >= pu:
            out = {"mass_flow_kg_s": 0.0, "area_m2": area, "carry_over": neumann_carry_over(n_teeth, clearance, pitch),
                   "flow_coefficient": 0.611, "martin_factor": 0.0, "last_tooth_choked": False}
        else:
            out = labyrinth_leakage(pu, pd, tu, mw, gas.z(tu, pu), diameter, clearance, n_teeth, pitch)
    else:
        from compsuite.seals import damper
        L = length if length else n_teeth * pitch
        geo = damper.geometry(kind, diameter / 2, clearance, L, sd)
        mu = getattr(sd, "gas_viscosity_pa_s", 1.3e-5)
        r = damper.leakage(geo, pu, pd, tu, mw, gas.z(tu, pu), mu, omega, swirl) if pd < pu else {"mass_flow_kg_s": 0.0, "choked": False}
        out = {"mass_flow_kg_s": r["mass_flow_kg_s"], "area_m2": area, "carry_over": None, "flow_coefficient": None,
               "martin_factor": None, "last_tooth_choked": r["choked"], "length_m": L}
    return {**out, "seal_type": kind or "labyrinth", "reversed": rev, "p_up": pu, "p_down": pd, "T_up": tu, "p_a": p_a, "p_b": p_b,
            "diameter_m": diameter, "clearance_m": clearance}


def labyrinth_between(p_a: float, T_a: float, p_b: float, T_b: float, mw: float, gas, diameter: float, clearance: float,
                      n_teeth: int, pitch: float) -> dict:
    """Labyrinth between side a (nominal upstream) and side b (see seal_flow)."""
    return seal_flow("labyrinth", p_a, T_a, p_b, T_b, mw, gas, diameter, clearance, n_teeth, pitch)


def coupled_seal(flow, pa_of, pb_of, tol: float = 1e-7) -> tuple[float, dict]:
    """Seal leakage solved together with the side-cavity pressures it sets: flow(p_a, p_b) -> seal_flow result (side a ->
    side b), pa_of(m) / pb_of(m) the side pressures when m kg/s runs from a to b (negative = b to a). Returns (m, result)."""
    def signed(m):
        r = flow(pa_of(m), pb_of(m))
        return (-r["mass_flow_kg_s"] if r["reversed"] else r["mass_flow_kg_s"]), r

    m0, r0 = signed(0.0)
    if m0 == 0.0:
        return 0.0, r0
    M = abs(m0)
    lo, hi = -M, M
    f = lambda m: signed(m)[0] - m
    for _ in range(12):
        if f(lo) >= 0:
            break
        lo *= 2
    for _ in range(12):
        if f(hi) <= 0:
            break
        hi *= 2
    m = brentq(f, lo, hi, xtol=tol * M, rtol=1e-9)
    return m, signed(m)[1]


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


# Recorded in the closed form of the summed tooth equations (exact for the tooth-by-tooth solution, see labyrinth_leakage), so
# the step can be worked out on a calc sheet; the tooth equation and Chaplygin's coefficient are in the note (LEAK_NOTE).
LEAK_TEX = (r"\dot m = \bar\mu_1\,\mu_2\,\pi D c\,\sqrt{\frac{p_u^2 - p_N^2}{N\,Z\,R_s\,T_u}},\quad"
            r" \mu_2 = \sqrt{\frac{N}{N(1-j)+j}},\quad j = 1 - \left(1 + 16.6\,\frac{c}{s}\right)^{-2}")
LEAK_NOTE = ("tooth by tooth m = pi D c mu1_i mu2 sqrt((p_(i-1)^2 - p_i^2) / (Z R_s T_u)), Chaplygin mu1_i = pi / (pi + 2 - 5 beta + 2 beta^2), "
             "beta = (p_(i-1)/p_i)^((kappa-1)/kappa) - 1; summed: mu1_bar = sqrt(N / sum mu1_i^-2), p_N = pressure behind the last tooth")
CAVITY_TEX = (r"p_s = p_2 - \rho_2\,\omega^2 \int_{r_s}^{r_2} K(r)^2\,r\,dr,\quad K = 2\left(5.9\,C_{qr} + 0.63\right)^{5/7} - 1,\quad"
              r" C_{qr} = \frac{Q\,Re_r^{1/5}}{2\pi\,\omega\,r^3},\ Re_r = \frac{\omega r^2}{\nu},\ Q = \frac{\dot m}{\rho_2}")
DAMPER_TEX = (r"\frac{d}{dz}(\rho W h) = 0,\quad \frac{dp}{dz}\left(h - \frac{G W}{p}\right) = -(\tau_{zs} + \tau_{zr}) + G W \frac{h'}{h},\quad"
              r" G \frac{dU}{dz} = -(\tau_{\theta s} + \tau_{\theta r}),\quad \dot m = 2\pi R\,G")
PDS_TEX = r"\dot m = \pi D\,\mu_1\,c_k\,\sqrt{\frac{p_{k-1}^2 - p_k^2}{Z\,R_s\,T_u}}\ \ \text{(every blade, } c_k = c_1, c_2 = r\,c_1, \ldots\text{)}"


def _leak_given(w: dict, gas, mw: float, n_teeth: int, pitch: float) -> dict:
    """The substituted values of a leakage step (labyrinth or damper seal)."""
    rs = R / (mw / 1000.0)
    g = {"D": (w["diameter_m"], "m"), "c": (w["clearance_m"], "m"), "p_u": (w["p_up"], "Pa"), "p_d": (w["p_down"], "Pa"),
         "T_u": (w["T_up"], "K"), "Z": gas.z(w["T_up"], w["p_up"]), "R_s": (rs, "J/(kg K)")}
    if w.get("seal_type", "labyrinth") == "labyrinth":
        g.update({"N": n_teeth, "s": (pitch, "m"), r"\bar\mu_1": w.get("mean_flow_coefficient") or w.get("flow_coefficient") or 0.611,
                  "p_N": (w.get("exit_pressure_pa") or w["p_down"], "Pa")})
    else:
        g.update({"L": (w.get("length_m") or 0.0, "m")})
    return g


def _leak_tex(kind: str) -> str:
    return LEAK_TEX if kind in (None, "labyrinth") else PDS_TEX if kind == "pocket_damper" else DAMPER_TEX


def _stage_steps(rec, i, st, imp, sx, nxt, eye, inter, q, m, omega, sd, mw, gas, k_eye, k_int) -> None:
    if i == 0:
        rec.sym(**{"D_1": ("Impeller eye diameter", "m"), "D_e": ("Eye seal diameter", "m"), "D": ("Seal diameter", "m"), "c": ("Radial seal clearance", "m"),
                   "A": ("Leakage area", "m²"), r"\mu_1": ("Chaplygin flow coefficient of a tooth", "-"),
                   r"\bar\mu_1": ("Effective flow coefficient of the N teeth, sqrt(N / sum mu1_i^-2)", "-"), "p_N": ("Pressure behind the last tooth (p_d unless it chokes)", "Pa"), r"\mu_2": ("Neumann kinetic-energy carry-over coefficient", "-"),
                   r"\beta": ("Tooth expansion parameter", "-"), r"\kappa": ("Isentropic exponent (Chaplygin coefficient, tooth choking)", "-"),
                   "j": ("Neumann carry-over parameter", "-"), "p_i": ("Pressure behind tooth i", "Pa"),
                   "p_u": ("Upstream pressure", "Pa"), "p_d": ("Downstream pressure", "Pa"), "T_u": ("Upstream temperature", "K"),
                   "Z": ("Compressibility factor upstream", "-"), "R_s": ("Specific gas constant", "J/(kg K)"), "N": ("Number of teeth", "-"),
                   "s": ("Tooth pitch", "m"), r"\dot m": ("Leakage mass flow", "kg/s"), r"\dot m_c": ("Mass flow the share refers to", "kg/s"),
                   "P_{in}": ("Stage inlet pressure", "Pa"), "P_{out}": ("Stage outlet pressure", "Pa"), "B_c": ("Wachel constant", "-"),
                   "P_s": ("Stage power", "W"), r"\omega": ("Shaft angular speed", "rad/s"), "D_c": ("Impeller tip diameter", "m"),
                   "H_c": ("Impeller tip width", "m"), r"\rho_d": ("Stage outlet density", "kg/m³"), r"\rho_s": ("Stage inlet density", "kg/m³"),
                   "q": ("Aerodynamic cross-coupled stiffness", "N/m"), "q_i": ("Stage cross-coupled stiffness", "N/m"),
                   "q_{seal}": ("Extra cross-coupling given for the seals", "N/m"), "Q_a": ("Total cross-coupled stiffness", "N/m"),
                   "d_h": ("Impeller hub diameter", "m"), "c_{user}": ("Clearance set by the user", "m"),
                   "p_2": ("Impeller exit static pressure", "Pa"), r"\rho_2": ("Gas density at the impeller exit", "kg/m³"),
                   "K": ("Core rotation of the side cavity (gas core turns at K ω)", "-"), "K_s": ("Core rotation at the seal radius", "-"),
                   "C_{qr}": ("Local through-flow coefficient of the cavity", "-"), "Re_r": ("Local rotational Reynolds number", "-"),
                   "Q": ("Volume through-flow of the cavity, positive inward", "m³/s"), r"\nu": ("Kinematic viscosity of the gas", "m²/s"),
                   "r_2": ("Impeller tip radius", "m"), "r_s": ("Seal radius", "m"), "r": ("Radius in the cavity", "m"),
                   "p_s": ("Cavity pressure at the seal", "Pa"), "p_1": ("Eye static pressure", "Pa"), r"p_{1,next}": ("Eye static pressure of the next impeller", "Pa"),
                   "L": ("Damper seal length", "m"), "G": ("Leakage per unit circumference", "kg/(s m)"), "W": ("Axial bulk velocity", "m/s"),
                   "U": ("Circumferential bulk velocity", "m/s"), "h": ("Local clearance", "m"), r"\tau": ("Wall shear stress", "Pa"),
                   "c_k": ("Clearance of blade k", "m"), "p_k": ("Pressure behind blade k", "Pa")})
    r2 = imp["D2_mm"] / 2e3
    d_eye, c = eye["diameter_m"], eye["clearance_m"]
    rho2 = sx["rho2_kg_m3"]
    nu = getattr(sd, "gas_viscosity_pa_s", 1.3e-5) / rho2
    rec.step("Eye seal diameter", r"D_e = 1.05\,D_1", {"D_1": (imp["D1_eye_mm"] / 1e3, "m")}, d_eye * 1e3, "mm", "D_e", row=i, ui="Eye Ø mm")
    if sd.labyrinth_clearance_mm:
        rec.step("Eye seal clearance", "c = c_{user}", {}, c * 1e3, "mm", "c", row=i, ui="Clearance mm")
    elif getattr(sd, "labyrinth_type", "teeth_on_stator") == "abradable":
        rec.step("Eye seal clearance", r"c = \tfrac{1}{4}\,(0.0025\,D + 0.1\ \mathrm{mm})", {"D": (d_eye, "m")}, c * 1e3, "mm", "c", row=i, ui="Clearance mm",
                 note="Abradable stator, teeth on the rotor: half the metal-labyrinth rule")
    else:
        rec.step("Eye seal clearance", r"c = \tfrac{1}{2}\,(0.0025\,D + 0.1\ \mathrm{mm})", {"D": (d_eye, "m")}, c * 1e3, "mm", "c", row=i, ui="Clearance mm")
    m_eye = -eye["mass_flow_kg_s"] if eye["reversed"] else eye["mass_flow_kg_s"]
    rec.step("Front cavity pressure at the eye seal", CAVITY_TEX,
             {"p_2": (sx["p2_bara"] * 1e5, "Pa"), r"\rho_2": (rho2, "kg/m³"), r"\omega": (omega, "rad/s"), "r_2": (r2, "m"), "r_s": (d_eye / 2, "m"),
              "Q": (m_eye / rho2, "m³/s"), r"\nu": (nu, "m²/s"), "K_s": k_eye}, eye["p_a"] / 1e5, "bara", "p_s", row=i,
             note=f"Cover-side cavity: the eye seal leakage ({m_eye:.4f} kg/s, {'inward' if m_eye >= 0 else 'outward'}) is the cavity "
                  f"through-flow; K = {k_eye:.3f} at the seal (equivalent constant K {effective_core(sx['p2_bara'] * 1e5, eye['p_a'], rho2, omega, r2, d_eye / 2):.3f}); "
                  "solved together with the seal flow")
    rec.step("Eye seal leakage", LEAK_TEX, {**_leak_given(eye, gas, mw, sd.labyrinth_teeth, sd.labyrinth_pitch_mm / 1e3), r"\dot m_c": (m, "kg/s")},
             100 * eye["mass_flow_kg_s"] / m, "%", r"\dot m", row=i,
             note=f"{eye['mass_flow_kg_s']:.4f} kg/s; front cavity to the eye static pressure p_1 = {sx['p1_bara']:.3f} bara; share of the stage flow"
                  + (" — REVERSED: the eye is at the higher pressure, gas flows from the eye into the cavity" if eye["reversed"] else ""), ui="Eye leak %")
    if inter is not None:
        m_i = -inter["mass_flow_kg_s"] if inter["reversed"] else inter["mass_flow_kg_s"]
        rec.step("Back cavity pressure at the shaft seal", CAVITY_TEX,
                 {"p_2": (sx["p2_bara"] * 1e5, "Pa"), r"\rho_2": (rho2, "kg/m³"), r"\omega": (omega, "rad/s"), "r_2": (r2, "m"),
                  "r_s": (inter["diameter_m"] / 2, "m"), "Q": (m_i / rho2, "m³/s"), r"\nu": (nu, "m²/s"), "K_s": k_int}, inter["p_a"] / 1e5, "bara", "p_s", row=i,
                 note=f"Disc-side cavity behind the impeller down to the diaphragm bore; through-flow {m_i:.4f} kg/s "
                      f"({'inward' if m_i >= 0 else 'outward, the reversed interstage flow'}), K = {k_int:.3f} at the seal")
        kind = inter.get("seal_type", "labyrinth")
        rec.step("Interstage leakage", _leak_tex(kind), {**_leak_given(inter, gas, mw, sd.labyrinth_teeth, sd.labyrinth_pitch_mm / 1e3),
                                                          r"p_{1,next}": (inter["p_b"], "Pa")},
                 inter["mass_flow_kg_s"], "kg/s", r"\dot m", row=i,
                 note=(f"{SEAL_TYPE_NAMES.get(kind, kind)}; diaphragm shaft seal: back cavity of impeller {st['index'] + 1} to the eye of impeller {nxt}"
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


def piston_role(sd, lay: dict) -> str:
    """Which seal the stated balance-piston data (clearance, leakage) belong to: 'separate_piston' (a piston at the rotor end,
    to the balance line) or 'centre_drum' (the division-wall drum between the two sections of a back-to-back rotor, which
    vendors of such machines call the balance piston / balance drum). 'auto': centre drum on a back-to-back rotor, else the
    separate piston; centre_drum on a rotor without a division wall falls back to the separate piston."""
    r = getattr(sd, "balance_piston_role", "auto") or "auto"
    btb = any(b["kind"] == "division_wall" for b in lay.get("boundaries", []))
    if r == "auto":
        return "centre_drum" if btb else "separate_piston"
    return "separate_piston" if (r == "centre_drum" and not btb) else r


def _rule(sd, d: float) -> float:
    """Labyrinth clearance when none is entered: the metal-labyrinth rule, half of it for an abradable stator."""
    c = labyrinth_clearance(d)
    return c / 2 if getattr(sd, "labyrinth_type", "teeth_on_stator") == "abradable" else c


def seal_analysis(gas, sizing: dict, impellers: list[dict], project, rotor_geom: dict) -> dict:
    sd = project.seals
    p_type = getattr(sd, "balance_piston_seal", "labyrinth") or "labyrinth"
    i_type = getattr(sd, "interstage_seal", "labyrinth") or "labyrinth"
    rec = record("seals", "Neumann labyrinth leakage with through-flow side cavities, damper seals, modified Wachel cross-coupling, DGS conditioning",
                 [sd, sizing["stages"]],
                 assumptions=["Labyrinth leakage: Neumann's tooth-by-tooth equation (Childs & Scharrer 1986), Chaplygin flow coefficient of "
                              "each tooth (about 0.61 for small per-tooth pressure ratios), Neumann carry-over j = 1 - (1 + 16.6 c/s)^-2; "
                              "isothermal along the seal; a tooth passes no more than its critical flow (kappa = 1.3). Each leakage step is "
                              "recorded in the summed closed form (" + LEAK_NOTE + ")",
                              "Labyrinth clearance when not entered: diametral 0.0025 D + 0.1 mm (metal teeth on the stator, upper end of "
                              "vendor practice; API 617 leaves the value to the vendor); abradable stators (teeth on the rotor) at half",
                              "Seal list from the machine arrangement: interstage (diaphragm shaft) seal behind every impeller except the "
                              "last of a section; division wall (back-to-back) or intermediate diaphragm (in-line) between sections; "
                              "balance piston behind the last impeller; overhung and integrally geared wheels have no interstage seals",
                              "Side cavities: the gas core turns at K omega with K from the cavity through-flow (Poncet, Chauve & Le Gal "
                              "2005; K = 0.44 without through-flow); the through-flow is the seal leakage at the cavity's inner radius, so "
                              "seal flow and cavity pressure are solved together; pressure integrated inward from the impeller exit static "
                              "pressure at the exit density; no swirl brakes inside the cavities",
                              "Eye seal: front (cover) cavity at the eye seal radius to the eye static pressure of the same impeller",
                              "Interstage seal: back (disc) cavity at the hub land radius to the eye static pressure of the next impeller; "
                              "a reversed difference is computed and reported as reversed flow",
                              "Impeller exit static pressure from the Euler work and exit velocity on the stage polytropic path (impeller module)",
                              "Balance piston upstream = discharge (or the section inlet where an eye faces it, back-to-back), downstream = suction",
                              "Back-to-back: the vendor's stated balance piston (clearance, leakage, diameter, area) is read as the centre drum "
                              "(division wall) unless the construction says otherwise (seals.balance_piston_role); the rotor then has no "
                              "separate piston at its end (0.7.11): the drum balances the thrust",
                              "Leakage shares: eye and interstage of the stage's own flow; a division wall of the flow of the section it "
                              "passes again (the high-pressure section), held to the centre drum criterion; the balance piston of the "
                              "first section's flow, held to the balance-piston criterion",
                              "Damper seals (hole-pattern, honeycomb, pocket damper) by the bulk-flow / pocket models of seals.damper",
                              "Wachel Bc = 3 (API 617 Level I)", "DGS leakage scaled ~ p^1.5 from the vendor reference point",
                              "Seal gas taken from compressor discharge and filtered",
                              "Superheat margin evaluated along the isenthalpic expansion path to vent pressure",
                              "Each stage's labyrinths use the gas and mass flow of the stage's own section; the balance piston and the "
                              "end seals use the gas of the last section (the discharge gas)"],
                 references=["Neumann (1964) labyrinth leakage as used by Childs & Scharrer (1986), J. Eng. Gas Turbines Power 108; "
                             "Chaplygin contraction coefficient; Childs, Turbomachinery Rotordynamics (1993) ch. 5",
                             "Poncet, Chauve & Le Gal (2005), turbulent rotor-stator cavity flow with through-flow (core rotation correlation)",
                             "Lüdtke, Process Centrifugal Compressors (2004): side-cavity core rotation and seal pressures",
                             "Aungier, Centrifugal Compressors (2000): disc-cavity flow and leakage paths", "API 617 8th ed. 2.6.5 Level I (modified Wachel)",
                             "Ha & Childs (1994); Kleynhans & Childs (1997): hole-pattern / honeycomb seals; Li, San Andrés & Vance (1999): pocket damper seals",
                             "API 692 (dry gas seal systems)", "API 614 Ch. 4 (seal gas modules)"])
    stages = sizing["stages"]
    omega = sizing["speed_rpm"] * math.pi / 30
    m = sizing["mass_flow_kg_s"]
    mu = getattr(sd, "gas_viscosity_pa_s", 1.3e-5)
    gas_in = gas
    gas = stage_gas(sizing, stages[-1], gas_in)    # discharge-side gas: balance piston, seal gas
    mw = gas.mw()
    P1 = stages[0]["P_in_bara"] * 1e5
    P_d = stages[-1]["P_out_bara"] * 1e5
    T_d = stages[-1]["T_out_c"] + 273.15
    swirl_bp = 0.0 if getattr(sd, "balance_piston_swirl_brake", True) else getattr(sd, "pre_swirl_ratio", 0.5)

    # Seal arrangement from the machine layout (the same data the geometry model draws from).
    from compsuite.impeller.geometry import static_pressures
    mtype = getattr(getattr(project, "geometry", None), "machine_type", "between_bearing") or "between_bearing"
    lay = seal_layout(stages, rotor_geom, mtype)
    role = piston_role(sd, lay)
    teeth, pitch = sd.labyrinth_teeth, sd.labyrinth_pitch_mm / 1e3
    clr = (lambda d: (sd.labyrinth_clearance_mm / 1e3) if sd.labyrinth_clearance_mm else _rule(sd, d))
    stated_bp = sd.balance_piston_clearance_mm / 1e3 if sd.balance_piston_clearance_mm else None
    dmp_c = getattr(sd, "damper_clearance_mm", None)
    dmp_l = getattr(sd, "damper_length_mm", None)

    def seal_c(kind, d, stated=None):
        if kind != "labyrinth" and dmp_c:
            return dmp_c / 1e3
        return stated or clr(d)

    gases = [stage_gas(sizing, st, gas_in) for st in stages]          # each stage in its own section's gas
    sx = [imp.get("static") or static_pressures(st, imp, g) for st, imp, g in zip(stages, impellers, gases)]

    def cav(k, r, m_in):
        x = sx[k]
        return float(cavity_pressure(x["p2_bara"] * 1e5, x["rho2_kg_m3"], omega, impellers[k]["D2_mm"] / 2e3, r, m_in=m_in, mu=mu))

    def k_at(k, r, m_in):
        return core_rotation(m_in, sx[k]["rho2_kg_m3"], mu, omega, r)

    def land_d(imp):          # hub land of the shaft seal: the geometry model keeps at least 4 mm of hub wall over the bore
        return max(imp["hub_mm"], imp["bore_mm"] + 8.0) / 1e3

    # Eye seals (every impeller) and interstage seals (only where a diaphragm shaft seal exists), each solved with its cavity.
    lab = []
    total_recirc = 0.0
    n = len(stages)
    for k, (st, imp) in enumerate(zip(stages, impellers)):
        x = sx[k]
        g_st = gases[k]
        mw_st, m_st = g_st.mw(), st.get("mass_flow_kg_s", m)
        T2 = x["T2_c"] + 273.15
        T1 = st["T_in_c"] + 273.15
        d_eye = imp["D1_eye_mm"] / 1e3 * 1.05
        c = clr(d_eye)
        p1 = x["p1_bara"] * 1e5
        m_e, eye = coupled_seal(lambda pa, pb: seal_flow("labyrinth", pa, T2, pb, T1, mw_st, g_st, d_eye, c, teeth, pitch),
                                lambda mm: cav(k, d_eye / 2, mm), lambda mm: p1)
        k_eye = k_at(k, d_eye / 2, m_e)
        inter, k_int = None, None
        if lay["back"][k] == "interstage" and k + 1 < n:
            d_sh = land_d(imp)
            c_sh = seal_c(i_type, d_sh)
            p_nx, T_nx = sx[k + 1]["p1_bara"] * 1e5, stages[k + 1]["T_in_c"] + 273.15
            m_i, inter = coupled_seal(lambda pa, pb: seal_flow(i_type, pa, T2, pb, T_nx, mw_st, g_st, d_sh, c_sh, teeth, pitch, sd, omega,
                                                               getattr(sd, "pre_swirl_ratio", 0.5), dmp_l / 1e3 if dmp_l else None),
                                      lambda mm: cav(k, d_sh / 2, mm), lambda mm: p_nx)
            k_int = k_at(k, d_sh / 2, m_i)
        q = wachel_cross_coupling(st["power_kw"] * 1e3, omega, imp["D2_mm"] / 1e3, imp["b2_mm"] / 1e3, st["rho_out"], st["rho_in"])
        total_recirc += eye["mass_flow_kg_s"]           # eye leakage passes the impeller again; interstage gas only bypasses a stator
        _stage_steps(rec, len(lab), st, imp, x, stages[k + 1]["index"] + 1 if inter else None, eye, inter, q, m_st, omega, sd, mw_st, g_st, k_eye, k_int)
        if eye["reversed"]:
            rec.warn(f"Stage {st['index'] + 1} eye seal: the eye static pressure ({eye['p_b'] / 1e5:.2f} bara) is above the front cavity "
                     f"({eye['p_a'] / 1e5:.2f} bara); flow runs from the eye into the cavity")
        lab.append({"stage": st["index"] + 1, "eye_diameter_mm": d_eye * 1e3, "eye_clearance_mm": c * 1e3,
                    "eye_leakage_kg_s": eye["mass_flow_kg_s"], "eye_leakage_pct": 100 * eye["mass_flow_kg_s"] / m_st, "mass_flow_kg_s": m_st, "mw": mw_st,
                    "interstage_diameter_mm": inter["diameter_m"] * 1e3 if inter else None,
                    "interstage_clearance_mm": inter["clearance_m"] * 1e3 if inter else None,
                    "interstage_leakage_kg_s": inter["mass_flow_kg_s"] if inter else None,
                    "interstage_leakage_pct": 100 * inter["mass_flow_kg_s"] / m_st if inter else None,
                    "interstage_seal_type": i_type if inter else None,
                    "teeth": teeth, "pitch_mm": sd.labyrinth_pitch_mm,
                    "eye_p_up_bara": eye["p_up"] / 1e5, "eye_p_down_bara": eye["p_down"] / 1e5, "eye_reversed": eye["reversed"],
                    "interstage_p_up_bara": inter["p_up"] / 1e5 if inter else None, "interstage_p_down_bara": inter["p_down"] / 1e5 if inter else None,
                    "interstage_reversed": inter["reversed"] if inter else None, "back_seal": lay["back"][k],
                    "next_stage": stages[k + 1]["index"] + 1 if inter else None,
                    "impeller_exit_static_bara": x["p2_bara"], "eye_static_bara": x["p1_bara"], "impeller_exit_static_c": x["T2_c"],
                    "front_cavity_bara": eye["p_a"] / 1e5, "back_cavity_bara": inter["p_a"] / 1e5 if inter else None,
                    "core_rotation": k_eye, "core_rotation_eye": k_eye, "core_rotation_back": k_int,
                    "flow_coefficient": eye.get("flow_coefficient"), "carry_over": eye.get("carry_over"),
                    "gas_temperature_c": x["T2_c"], "wachel_q_n_m": q})

    rev = [x["stage"] for x in lab if x["interstage_reversed"]]
    if rev:
        rec.step("Interstage flow direction", r"p_{1,next} > p_b \Rightarrow \text{flow from the next eye into the back cavity}", {},
                 f"reversed at stage{'s' if len(rev) > 1 else ''} {', '.join(map(str, rev))}", "", "",
                 note="The diffuser and return channel lift the pressure above the impeller exit static pressure, and the cavity swirl "
                      "lowers it further toward the shaft, so the diaphragm shaft seal usually leaks from the next stage inlet back into "
                      "the disc cavity; that gas flows out along the disc (slowing the cavity core) and passes the diffuser and return "
                      "channel of the same stage again")

    # Seals between sections: division wall (back-to-back) or intermediate diaphragm (in-line), as the rotor is laid out.
    section_seals = []
    vendor = None
    for bd in lay["boundaries"]:
        ka, kb = bd["a"], bd["b"]
        if bd["kind"] == "division_wall":
            # Same land diameter as the geometry model's division wall sleeve (parts.between_bearing).
            from compsuite.geometry.parts import SLEEVE_T
            od = next((x["od_m"] for x in rotor_geom.get("sections", []) if x["label"] == "Division wall"), rotor_geom["shaft_diameter_impellers_m"])
            k4 = next(k for k in range(n) if k == n - 1 or stages[k + 1]["section"] != stages[k]["section"])
            d = max(land_d(impellers[k4]), od + 2 * max(SLEEVE_T * od, 6e-3))
            cd = rotor_geom.get("centre_drum") if role == "centre_drum" else None
            if cd:      # 0.7.11: the centre drum as the rotor's thrust balance has it (a stated piston diameter / area is the drum's)
                d = cd["diameter_m"]
            hi, lo = (kb, ka) if stages[kb]["P_out_bara"] >= stages[ka]["P_out_bara"] else (ka, kb)
            kind = p_type
            c_w = seal_c(kind, d, stated_bp if role == "centre_drum" else None)
            L_w = dmp_l / 1e3 if dmp_l else sd.balance_piston_teeth * pitch
            Th, Tl = sx[hi]["T2_c"] + 273.15, sx[lo]["T2_c"] + 273.15

            def dw_flow(pa, pb, cc=c_w):
                return seal_flow(kind, pa, Th, pb, Tl, mw, gas, d, cc, sd.balance_piston_teeth, pitch, sd, omega, swirl_bp, L_w)

            m_w, w = coupled_seal(dw_flow, lambda mm: cav(hi, d / 2, mm), lambda mm: cav(lo, d / 2, -mm))
            m_w2, w2 = coupled_seal(lambda pa, pb: dw_flow(pa, pb, 2 * c_w), lambda mm: cav(hi, d / 2, mm), lambda mm: cav(lo, d / 2, -mm))
            name, geo, nt = "Division wall", "Division wall labyrinth", sd.balance_piston_teeth
            a_, b_ = (lo, hi) if w["reversed"] else (hi, lo)
            goes = f"Back cavity of impeller {stages[a_]['index'] + 1} to that of impeller {stages[b_]['index'] + 1}; recirculates through section {stages[a_]['section'] + 1}"
            recirc = True
            m_basis = stages[a_].get("mass_flow_kg_s", m)      # it passes the high-pressure section again
            basis_txt = f"share of the flow of section {stages[a_]['section'] + 1}, which it passes again"
            formula_up = r"p_u = p_s(\text{impeller " + str(stages[hi]["index"] + 1) + r"}),\ p_d = p_s(\text{impeller " + str(stages[lo]["index"] + 1) + r"}),\quad "
            k_hi, k_lo = k_at(hi, d / 2, m_w), k_at(lo, d / 2, -m_w)
            cav_note = f"cavity cores K = {k_hi:.3f} (inflow side) and {k_lo:.3f} (outflow side) at the drum"
            if role == "centre_drum":
                vendor = {"seal": name, "role": role, "kg_s": w["mass_flow_kg_s"], "kg_s_2x": w2["mass_flow_kg_s"]}
        else:
            cd = None
            d = land_d(impellers[ka])
            kind = "labyrinth"
            c_w = clr(d)
            T_a, T_b = sx[ka]["T2_c"] + 273.15, stages[kb]["T_in_c"] + 273.15
            p_b1 = sx[kb]["p1_bara"] * 1e5
            m_w, w = coupled_seal(lambda pa, pb: seal_flow("labyrinth", pa, T_a, pb, T_b, mw, gas, d, c_w, teeth, pitch),
                                  lambda mm: cav(ka, d / 2, mm), lambda mm: p_b1)
            w2 = None
            name, geo, nt = "Intermediate diaphragm", None, teeth
            goes = (f"Inlet of section {stages[kb]['section'] + 1} into the back cavity of impeller {stages[ka]['index'] + 1}: circulates "
                    "through the section discharge and the intercooler, no impeller" if w["reversed"] else
                    f"Back cavity of impeller {stages[ka]['index'] + 1} to the inlet of section {stages[kb]['section'] + 1}: bypasses the intercooler")
            recirc = False
            m_basis, basis_txt = m, "share of the compressor flow"
            formula_up = r"p_u = p_s(\text{impeller " + str(stages[ka]["index"] + 1) + r"}),\ p_d = p_1(\text{impeller " + str(stages[kb]["index"] + 1) + r"}),\quad "
            cav_note = f"cavity core K = {k_at(ka, d / 2, m_w):.3f} at the seal"
        pct = 100 * w["mass_flow_kg_s"] / m_basis
        if recirc:
            total_recirc += w["mass_flow_kg_s"]
        lim_cd = None
        if bd["kind"] == "division_wall":
            # 0.7.11: the centre drum's own criterion, a share of the flow of the section it passes again (Criteria
            # seal_centre_drum_leakage_max_pct), not the balance piston's share of the compressor flow
            lim_cd = getattr(getattr(project, "criteria", None), "seal_centre_drum_leakage_max_pct", 5.0)
            if pct > lim_cd:
                rec.warn(f"Centre drum (division wall) leakage {pct:.1f} % of the flow of section {stages[a_]['section'] + 1} it passes again "
                         f"(limit {lim_cd:g} %): consider more teeth, a tighter (abradable) seal or a damper seal")
        rec.step(f"{name} seal leakage", formula_up + _leak_tex(kind), {**_leak_given(w, gas, mw, nt, pitch), r"\dot m_c": (m_basis, "kg/s")}, pct, "%", r"\dot m",
                 note=f"{SEAL_TYPE_NAMES.get(kind, kind)}; {w['mass_flow_kg_s']:.4f} kg/s ({basis_txt}); {goes}; {cav_note}"
                      + ("; clearance stated for the balance piston (centre drum reading)" if (bd["kind"] == "division_wall" and role == "centre_drum" and stated_bp) else "")
                      + (f"; land {d * 1e3:.1f} mm from the rotor's centre drum ({cd['source']})" if (bd["kind"] == "division_wall" and cd) else "")
                      + (f"; centre drum criterion <= {lim_cd:g} % of the flow of the section it passes again" if lim_cd is not None else "")
                      + (" — REVERSED against the nominal direction" if w["reversed"] else ""))
        if geo is None:
            rec.warn(f"{name} seal between sections {stages[ka]['section'] + 1} and {stages[kb]['section'] + 1}: computed here, "
                     "not drawn in the geometry model")
        section_seals.append({"name": name, "kind": bd["kind"], "geometry_name": geo, "stages": [stages[ka]["index"] + 1, stages[kb]["index"] + 1],
                              "seal_type": kind, "length_mm": (w.get("length_m") or nt * pitch) * 1e3,
                              "diameter_mm": d * 1e3, "clearance_mm": w["clearance_m"] * 1e3, "teeth": nt, "p_up_bara": w["p_up"] / 1e5,
                              "p_down_bara": w["p_down"] / 1e5, "reversed": w["reversed"], "gas_temperature_c": w["T_up"] - 273.15,
                              "leakage_kg_s": w["mass_flow_kg_s"], "leakage_pct": pct, "leakage_basis_kg_s": m_basis, "recirculates": recirc, "goes": goes,
                              "mass_flow_2x_clearance_kg_s": w2["mass_flow_kg_s"] if w2 else None, "choked": bool(w.get("last_tooth_choked")),
                              "rt": w["p_up"] / gas.density(w["T_up"], w["p_up"]), "role": "centre_drum" if (bd["kind"] == "division_wall" and role == "centre_drum") else None,
                              "limit_pct": lim_cd, "basis": basis_txt,
                              "basis_section": stages[a_]["section"] + 1 if bd["kind"] == "division_wall" else None,
                              "balances_thrust": bool(bd["kind"] == "division_wall" and cd)})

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
        c_bp = seal_c(p_type, d_bp, stated_bp if role == "separate_piston" else None)   # stated (vendor) clearance where it belongs
        L_bp = dmp_l / 1e3 if dmp_l else sd.balance_piston_teeth * pitch
        bp = seal_flow(p_type, p_bp, T_bp, P1, T_bp, mw, gas, d_bp, c_bp, sd.balance_piston_teeth, pitch, sd, omega, swirl_bp, L_bp)
        bp_pct = 100 * bp["mass_flow_kg_s"] / m
        # Twice the clearance (worn seal), as API 617 datasheets state the piston flow at normal and at 2x normal clearance.
        bp["mass_flow_2x_clearance_kg_s"] = seal_flow(p_type, p_bp, T_bp, P1, T_bp, mw, gas, d_bp, 2 * c_bp, sd.balance_piston_teeth, pitch, sd,
                                                      omega, swirl_bp, L_bp)["mass_flow_kg_s"]
        if role == "separate_piston":
            vendor = {"seal": "Balance piston", "role": role, "kg_s": bp["mass_flow_kg_s"], "kg_s_2x": bp["mass_flow_2x_clearance_kg_s"]}
        if bp_pct > 3.0:
            rec.warn(f"Balance piston leakage {bp_pct:.1f} % of flow: consider more teeth, a tighter (abradable) seal or a damper seal")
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
        rec.step("Balance piston leakage", r"p_u = p_{bp},\ p_d = P_1,\quad " + _leak_tex(p_type),
                 {**_leak_given(bp, gas, mw, sd.balance_piston_teeth, pitch), r"\dot m_c": (m, "kg/s")},
                 bp_pct, "%", r"\dot m",
                 note=f"{SEAL_TYPE_NAMES.get(p_type, p_type)}; {bp['mass_flow_kg_s']:.3f} kg/s as a share of the compressor flow "
                      f"({bp['mass_flow_2x_clearance_kg_s']:.3f} kg/s at twice the clearance); "
                      + ("discharge to suction across the piston" if lay["piston_face"] == "back" else
                         f"inlet of section {stages[lay['piston_stage']]['section'] + 1} (its first impeller faces the piston) to suction")
                      + ("; the stated balance-piston clearance is read as the centre drum's (division wall), this end seal takes the "
                         "clearance rule" if role == "centre_drum" else ""))
    if bp is None and role == "centre_drum" and any(b_["kind"] == "division_wall" for b_ in lay["boundaries"]):
        rec.step("Balance piston", r"\text{none: the centre drum balances the thrust}", {}, "centre drum", "", "",
                 note="Back-to-back rotor with the balance piston read as the centre drum (seals.balance_piston_role): no separate piston at the "
                      "rotor end and no balance line; the NDE impeller's eye faces the shaft-end seal")
    if vendor is not None:
        rec.step("Seal the vendor's balance-piston data belong to", r"\text{role} = \text{" + role.replace("_", " ") + "}", {}, vendor["seal"], "", "",
                 note="seals.balance_piston_role (construction): 'auto' reads a back-to-back rotor's balance piston as the centre drum "
                      "(division wall) and an in-line rotor's as the piston at the rotor end; the stated clearance is applied to that "
                      "seal and the stated leakage is compared with its flow")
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
            "limit_pct": limit, "attention_fraction": att, "core_rotation": K_NO_FLOW, "core_rotation_basis": "through-flow (Poncet et al. 2005)",
            "mass_flow_kg_s": m, "status": "fail" if ei_pct > limit else "attention" if ei_pct >= att * limit else "pass"}
    bp_out = ({**{k_: v_ for k_, v_ in bp.items() if k_ != "cavity_pressures_pa"}, "present": True, "diameter_mm": d_bp * 1e3, "clearance_mm": c_bp * 1e3, "leakage_pct": bp_pct, "teeth": sd.balance_piston_teeth,
               "seal_type": p_type, "length_mm": (bp.get("length_m") or sd.balance_piston_teeth * pitch) * 1e3,
               "p_up_bara": p_bp / 1e5, "p_down_bara": P1 / 1e5, "gas_temperature_c": T_bp - 273.15,
               "rt": p_bp / gas.density(T_bp, p_bp), "role": role} if bp is not None else
              {"present": False, "mass_flow_kg_s": 0.0, "leakage_pct": 0.0, "diameter_mm": None, "clearance_mm": None, "teeth": None,
               "p_up_bara": None, "p_down_bara": None, "gas_temperature_c": None, "seal_type": p_type, "role": role})
    out = {"labyrinths": lab, "leakage": leak, "section_seals": section_seals, "balance_piston": bp_out, "layout": lay,
           "end_seals": end, "total_wachel_q_n_m": total_q, "internal_recirculation_kg_s": total_recirc + bp_out["mass_flow_kg_s"],
           "piston_role": role, "vendor_piston": vendor, "seal_types": {"balance_piston": p_type, "interstage": i_type,
                                                                          "labyrinth": getattr(sd, "labyrinth_type", "teeth_on_stator")},
           "trace": rec}
    out["coefficients"] = _coefficient_sweep(out, stages, omega, sd, rec)
    return out


def _coefficient_sweep(out: dict, stages: list[dict], omega: float, sd, rec) -> list[dict]:
    """Stiffness and damping against whirl frequency at rated speed for the balance piston / division wall (and damper
    interstage seals), nominal clearance: for the Seals page chart and the calculation record."""
    from compsuite.rotordynamics.stability import frequency_sweep
    rows = []
    for s in out["section_seals"]:
        if s["kind"] == "division_wall":
            rows.append({"label": "Division wall", "seal_type": s["seal_type"], "radius_m": s["diameter_mm"] / 2e3, "clearance_m": s["clearance_mm"] / 1e3,
                         "teeth": s["teeth"], "length_m": s["length_mm"] / 1e3, "p_in": s["p_up_bara"] * 1e5, "p_out": s["p_down_bara"] * 1e5,
                         "rt": s["rt"], "swirl": 0.0 if getattr(sd, "balance_piston_swirl_brake", True) else getattr(sd, "pre_swirl_ratio", 0.5)})
    bp = out["balance_piston"]
    if bp.get("present") and bp.get("p_up_bara") and bp["p_up_bara"] > bp["p_down_bara"]:
        rows.append({"label": "Balance piston", "seal_type": bp["seal_type"], "radius_m": bp["diameter_mm"] / 2e3, "clearance_m": bp["clearance_mm"] / 1e3,
                     "teeth": bp["teeth"], "length_m": bp["length_mm"] / 1e3, "p_in": bp["p_up_bara"] * 1e5, "p_out": bp["p_down_bara"] * 1e5,
                     "rt": bp["rt"], "swirl": 0.0 if getattr(sd, "balance_piston_swirl_brake", True) else getattr(sd, "pre_swirl_ratio", 0.5)})
    res = []
    for s in rows:
        try:
            sw = frequency_sweep(s, omega, sd)
        except (ValueError, ZeroDivisionError, FloatingPointError, __import__("numpy").linalg.LinAlgError) as exc:
            rec.warn(f"{s['label']}: stiffness and damping not evaluated ({exc})")
            continue
        res.append({"label": s["label"], "seal_type": s["seal_type"], "running_hz": omega / (2 * math.pi), "rows": sw})
        if s["seal_type"] != "labyrinth":
            lo, at1 = sw[0], min(sw, key=lambda r: abs(r["ratio"] - 1.0))
            rec.step(f"{s['label']}: {SEAL_TYPE_NAMES[s['seal_type']].lower()} stiffness and damping",
                     r"F_r(\pm\Omega) = -(K \pm c\,\Omega),\ F_t(\pm\Omega) = k \mp C\,\Omega,\quad C_{eff} = C - k/\Omega", {},
                     f"K {lo['K'] / 1e6:.2f} → {at1['K'] / 1e6:.2f} MN/m, C {lo['C'] / 1e3:.2f} → {at1['C'] / 1e3:.2f} kN s/m, C_eff at running speed {at1['C_eff'] / 1e3:.2f} kN s/m",
                     "", "", note=f"Whirl from {lo['f_hz']:.0f} Hz to {sw[-1]['f_hz']:.0f} Hz at {omega * 30 / math.pi:.0f} rpm, nominal clearance"
                     + ("; NEGATIVE direct stiffness at low frequency" if lo["K"] < 0 else ""))
    return res
