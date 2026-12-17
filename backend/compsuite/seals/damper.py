"""Damper seals (0.7.10): hole-pattern and honeycomb annular seals and pocket damper seals, as the balance piston / division
wall seal (or an interstage seal): leakage and frequency-dependent stiffness and damping.

Hole-pattern / honeycomb seals: one-control-volume bulk-flow model (Hirs turbulent lubrication, isothermal ideal gas)
------------------------------------------------------------------------------------------------------------------------
The structure follows Childs' bulk-flow analysis of annular gas seals (Childs, Turbomachinery Rotordynamics, 1993, ch. 5)
with the cell storage of Ha & Childs (1994) and Kleynhans & Childs (1997): the gas in the holes / cells (area fraction
gamma of the stator surface, depth d) takes the clearance pressure without lag, so the continuity equation stores gas in
an effective height h + gamma d while the flow passes the clearance h only. That storage is what makes the stiffness and
damping depend strongly on the whirl frequency (low or negative direct stiffness at low frequency, rising with frequency;
damping falling with frequency). Kleynhans & Childs' two-control-volume model adds the cell's own (acoustic) dynamics; it
matters only near the cell's quarter-wave frequency a/(4 d) (tens of kHz for 2-4 mm deep cells), far above rotor whirl,
so the single-volume storage is used here (stated simplification).

  Continuity   d/dt[rho (h + gamma d)] + d/dz(rho W h) + (1/R) d/dtheta(rho U h) = 0
  Axial        d/dt(rho W h) + d/dz(rho W^2 h) + (1/R) d/dtheta(rho U W h) = -h dp/dz - tau_zs - tau_zr
  Circumf.     d/dt(rho U h) + d/dz(rho W U h) + (1/R) d/dtheta(rho U^2 h) = -(h/R) dp/dtheta - tau_ts - tau_tr
  Shear        tau_s = rho f_s V_s (W, U) / 2,  tau_r = rho f_r V_r (W, U - R omega) / 2,  f = n Re^m,  Re = 2 rho V h / mu
               smooth rotor (Blasius) n = 0.079, m = -0.25; hole-pattern / honeycomb stator n = 0.07, m = -0.1 (Fanning
               f_s about 0.015-0.03 over Re 1e5-1e6, the level of the Ha & Childs flat-plate tests of such surfaces;
               replace with test data for a given surface)
  Inlet        p(0) = p_up - (1 + xi) rho W^2 / 2, xi = 0.1; U(0) = pre-swirl ratio x R omega
  Exit         p(L) = p_down, or an isothermally choked exit (W = sqrt(Z R T)) when p_down is lower than that
  Clearance    linear from c_in to c_out over the length (convergent taper c_in/c_out > 1), mean = the entered clearance

The steady solution (zeroth order) gives the leakage; a first-order perturbation for a circular whirl orbit of frequency
Omega (forward and backward) is solved by finite differences along the seal and integrated for the reaction force:
  F_r(+-Omega) = -(K +- c Omega),  F_t(+-Omega) = k -+ C Omega  ->  K, k, C, c at Omega.
The effective damping C_eff = C - k / Omega is the stabilising part at that whirl frequency.

Pocket damper seals: partitioned-pocket model (after Li, San Andres & Vance, 1999), stated simplifications
--------------------------------------------------------------------------------------------------------
Blades with alternating clearances (tight inlet blade c_1, loose exit blade c_2 = r c_1, r > 1 diverging), every chamber
fully partitioned circumferentially (no circumferential flow: no cross-coupling k = c = 0). Each blade passes the Neumann
tooth flow without carry-over; each chamber stores gas isothermally; the chamber pressure lags the clearance change, which
gives a damping force (positive for a diverging pocket). The chamber pressures are solved for each whirl frequency.
"""

from __future__ import annotations

import math

import numpy as np
from scipy.linalg import solve_banded

from compsuite.core.units import R as R_GAS
from compsuite.seals.seals import chaplygin, critical_ratio

XI_IN = 0.1                       # entrance loss coefficient
ROTOR_N, ROTOR_M = 0.079, -0.25   # smooth rotor (Blasius, Fanning)
STATOR_N, STATOR_M = 0.07, -0.10  # hole-pattern / honeycomb stator (Fanning)
DEFAULT_AREA_RATIO = {"hole_pattern": 0.69, "honeycomb": 0.90}   # open (hole / cell) area of the stator surface
NODES = 61
KINDS = ("hole_pattern", "honeycomb", "pocket_damper")


# ---------------------------------------------------------------------------------------------------- annular seals
def _shear(rho, W, U, h, omega_r, mu):
    """Axial and circumferential wall shear sums (stator + rotor), Pa."""
    vs = np.sqrt(W * W + U * U)
    ur = U - omega_r
    vr = np.sqrt(W * W + ur * ur)
    fs = STATOR_N * np.maximum(2 * rho * vs * h / mu, 1.0) ** STATOR_M
    fr = ROTOR_N * np.maximum(2 * rho * vr * h / mu, 1.0) ** ROTOR_M
    tz = 0.5 * rho * (fs * vs + fr * vr) * W
    tt = 0.5 * rho * (fs * vs * U + fr * vr * ur)
    return tz, tt


def _clearance(geo: dict, z):
    tr = geo.get("taper", 1.0) or 1.0
    c_in, c_out = 2 * geo["clearance"] * tr / (1 + tr), 2 * geo["clearance"] / (1 + tr)
    L = geo["length"]
    return c_in + (c_out - c_in) * z / L, (c_out - c_in) / L


def _march(G, geo, p_up, rt, mu, omega, swirl, n_steps):
    """RK4 march of p, U for the mass flux G (kg/(s m)); None when the flow chokes inside the seal or at the inlet."""
    L, Rr = geo["length"], geo["radius"]
    h0, _ = _clearance(geo, 0.0)
    disc = p_up * p_up - 2 * (1 + XI_IN) * G * G * rt / (h0 * h0)
    if disc <= 0:
        return None
    p = 0.5 * (p_up + math.sqrt(disc))
    U = swirl * Rr * omega
    dz = L / n_steps
    zs, ps, us = [0.0], [p], [U]

    def rhs(z, p, U):
        h, dh = _clearance(geo, z)
        W = G * rt / (p * h)
        if W * W >= 0.995 * rt:
            return None
        tz, tt = _shear(p / rt, W, U, h, Rr * omega, mu)
        return (-tz + G * W * dh / h) / (h - G * W / p), -tt / G

    z = 0.0
    for _ in range(n_steps):
        k1 = rhs(z, p, U)
        if k1 is None:
            return None
        k2 = rhs(z + dz / 2, p + dz / 2 * k1[0], U + dz / 2 * k1[1])
        if k2 is None:
            return None
        k3 = rhs(z + dz / 2, p + dz / 2 * k2[0], U + dz / 2 * k2[1])
        if k3 is None:
            return None
        k4 = rhs(z + dz, p + dz * k3[0], U + dz * k3[1])
        if k4 is None:
            return None
        p += dz / 6 * (k1[0] + 2 * k2[0] + 2 * k3[0] + k4[0])
        U += dz / 6 * (k1[1] + 2 * k2[1] + 2 * k3[1] + k4[1])
        z += dz
        if p <= 0:
            return None
        zs.append(z)
        ps.append(p)
        us.append(U)
    return np.array(zs), np.array(ps), np.array(us)


def annular_steady(geo: dict, p_up: float, p_down: float, rt: float, mu: float, omega: float, swirl: float,
                   n_steps: int = NODES - 1) -> dict:
    """Leakage and the zeroth-order flow of a hole-pattern / honeycomb seal (rt = Z R T, J/kg)."""
    h_min = min(_clearance(geo, 0.0)[0], _clearance(geo, geo["length"])[0])
    hi = h_min * p_up / math.sqrt(rt)          # above the isothermal choked flux at the inlet pressure
    lo = 0.0
    for _ in range(70):
        mid = 0.5 * (lo + hi)
        r = _march(mid, geo, p_up, rt, mu, omega, swirl, n_steps)
        if r is None or r[1][-1] < p_down:
            hi = mid
        else:
            lo = mid
        if hi - lo < 1e-9 * hi:
            break
    G = lo
    z, p, U = _march(G, geo, p_up, rt, mu, omega, swirl, n_steps)
    choked = p[-1] > p_down * (1 + 1e-3)
    h = _clearance(geo, z)[0]
    return {"G": G, "z": z, "p": p, "U": U, "h": h, "W": G * rt / (p * h), "rho": p / rt, "choked": bool(choked),
            "leakage_kg_s": G * 2 * math.pi * geo["radius"], "exit_swirl_ratio": float(U[-1] / (geo["radius"] * omega)) if omega else 0.0}


def _lin(fn, x, i, rel=1e-6):
    """Central-difference partial derivative of fn wrt argument i (vectorised over nodes)."""
    a, b = list(x), list(x)
    d = rel * np.maximum(np.abs(x[i]), 1e-6)
    a[i], b[i] = x[i] + d, x[i] - d
    fa, fb = fn(*a), fn(*b)
    return [(u - v) / (2 * d) for u, v in zip(fa, fb)]


def annular_forces(base: dict, geo: dict, rt: float, mu: float, omega: float, whirl: float) -> tuple[float, float]:
    """Radial and tangential reaction force per unit whirl radius (N/m) for a circular whirl orbit at `whirl` rad/s
    (negative = backward). Finite differences on the base-flow nodes; h1 = -1 (unit displacement)."""
    z, p, W, U, h, rho = base["z"], base["p"], base["W"], base["U"], base["h"], base["rho"]
    n = len(z)
    Rr = geo["radius"]
    a = h + geo.get("area_ratio", 0.0) * geo.get("cell_depth", 0.0)
    h1 = -1.0
    iw, iR = 1j * whirl, 1j / Rr
    sh = lambda r_, w_, u_, h_: _shear(r_, w_, u_, h_, Rr * omega, mu)
    d_rho = _lin(sh, [rho, W, U, h], 0)
    d_w = _lin(sh, [rho, W, U, h], 1)
    d_u = _lin(sh, [rho, W, U, h], 2)
    d_h = _lin(sh, [rho, W, U, h], 3)
    # linear forms per node: coefficients of (p1, W1, U1) and a constant (from h1)
    zero = np.zeros(n)
    F1 = (W * h / rt, rho * h, zero, rho * W * h1)
    MW1 = (W * W * h / rt, 2 * rho * W * h, zero, rho * W * W * h1)
    UW1 = (U * W * h / rt, rho * U * h, rho * W * h, rho * U * W * h1)
    MU1 = (U * h / rt, zero, rho * h, rho * U * h1)
    UU1 = (U * U * h / rt, zero, 2 * rho * U * h, rho * U * U * h1)
    S1 = (a / rt, zero, zero, rho * h1)
    TZ1 = (d_rho[0] / rt, d_w[0], d_u[0], d_h[0] * h1)
    TT1 = (d_rho[1] / rt, d_w[1], d_u[1], d_h[1] * h1)
    P1 = (np.ones(n), zero, zero, zero)
    N3 = 3 * n
    M = np.zeros((N3, N3), complex)
    b = np.zeros(N3, complex)
    dp0 = np.diff(p) / np.diff(z)

    def put(row, form, j, wgt):
        for v in range(3):
            M[row, 3 * j + v] += wgt * form[v][j]
        b[row] -= wgt * form[3][j]

    row = 0
    for j in range(n - 1):
        dz = z[j + 1] - z[j]
        hc = 0.5 * (h[j] + h[j + 1])
        for jj, wd in ((j, -1.0 / dz), (j + 1, 1.0 / dz)):
            # continuity: -i W S1 + dF1/dz + (i/R) MU1 = 0
            put(row, F1, jj, wd)
            put(row, S1, jj, -iw * 0.5)
            put(row, MU1, jj, iR * 0.5)
            # axial: -i W F1 + dMW1/dz + (i/R) UW1 + h dp1/dz + h1 p0' + TZ1 = 0
            put(row + 1, MW1, jj, wd)
            put(row + 1, F1, jj, -iw * 0.5)
            put(row + 1, UW1, jj, iR * 0.5)
            put(row + 1, P1, jj, hc * wd)
            put(row + 1, TZ1, jj, 0.5)
            # circumferential: -i W MU1 + dUW1/dz + (i/R) UU1 + (i h/R) p1 + TT1 = 0
            put(row + 2, UW1, jj, wd)
            put(row + 2, MU1, jj, -iw * 0.5)
            put(row + 2, UU1, jj, iR * 0.5)
            put(row + 2, P1, jj, 0.5 * iR * h[jj])
            put(row + 2, TT1, jj, 0.5)
        b[row + 1] -= h1 * dp0[j]
        row += 3
    # inlet: U1 = 0, p1 + (1 + xi)(W^2 rho1 / 2 + rho W W1) = 0 ; exit: p1 = 0 (or W1 = 0 when choked)
    M[row, 2] = 1.0
    M[row + 1, 0] = 1 + (1 + XI_IN) * W[0] ** 2 / (2 * rt)
    M[row + 1, 1] = (1 + XI_IN) * rho[0] * W[0]
    M[row + 2, 3 * (n - 1) + (1 if base["choked"] else 0)] = 1.0
    # Banded solve (the cell equations couple neighbouring nodes only): boundary rows first, then the cells, the exit last.
    order = [row, row + 1] + list(range(row)) + [row + 2]
    M, b = M[order], b[order]
    lo_bw, up_bw = 4, 3
    ab = np.zeros((lo_bw + up_bw + 1, N3), complex)
    ii, jj = np.nonzero(M)
    ab[up_bw + ii - jj, jj] = M[ii, jj]
    x = solve_banded((lo_bw, up_bw), ab, b)
    p1 = x[0::3]
    integ = np.trapezoid if hasattr(np, "trapezoid") else np.trapz
    return float(-math.pi * Rr * integ(p1.real, z)), float(math.pi * Rr * integ(p1.imag, z))


def coefficients_from_forces(fwd: tuple[float, float], bwd: tuple[float, float], whirl: float) -> dict:
    """K, k, C, c from the forward / backward circular-orbit reaction forces at |whirl|."""
    (fr_p, ft_p), (fr_m, ft_m) = fwd, bwd
    K = -(fr_p + fr_m) / 2
    k = (ft_p + ft_m) / 2
    c = -(fr_p - fr_m) / (2 * whirl)
    C = -(ft_p - ft_m) / (2 * whirl)
    return {"K": K, "k": k, "C": C, "c": c}


# ---------------------------------------------------------------------------------------------------- pocket damper
def _pds_layout(geo: dict):
    """Blade clearances and chamber lengths: P active pockets with P-1 inactive cavities between them, 2P blades."""
    P = max(1, int(geo.get("pockets", 4)))
    r = geo.get("pocket_ratio", 2.0) or 1.0
    c1 = 2 * geo["clearance"] / (1 + r)             # mean of the inlet and exit blade clearances = the entered clearance
    c2 = r * c1
    blades = []
    for _ in range(P):
        blades += [c1, c2]
    n_ch = 2 * P - 1
    lc = geo["length"] / n_ch
    return blades, [lc] * n_ch


def pds_steady(geo: dict, p_up: float, p_down: float, rt: float) -> dict:
    """Blade-by-blade leakage of a pocket damper seal (Neumann tooth equation, no carry-over)."""
    blades, lengths = _pds_layout(geo)
    pc = critical_ratio()

    def march(m):
        p, ps, mus = p_up, [p_up], []
        for c in blades:
            mu1, x = 0.611, None
            for _ in range(5):
                x = p * p - (m / (mu1 * c)) ** 2 * rt
                mu1 = chaplygin(p, max(math.sqrt(max(x, 0.0)), pc * p))
            if x <= (pc * p) ** 2 * (1 - 1e-12):
                return None
            p = math.sqrt(x)
            ps.append(p)
            mus.append(mu1)
        return ps, mus

    lo, hi = 0.0, max(blades) * p_up / math.sqrt(rt)
    for _ in range(70):
        mid = 0.5 * (lo + hi)
        r = march(mid)
        if r is None or r[0][-1] < p_down:
            hi = mid
        else:
            lo = mid
        if hi - lo < 1e-10 * hi:
            break
    ps, mus = march(lo)
    return {"G": lo, "p": np.array(ps), "mu1": mus, "blades": blades, "lengths": lengths,
            "choked": ps[-1] > p_down * (1 + 1e-3), "leakage_kg_s": lo * 2 * math.pi * geo["radius"]}


def pds_forces(base: dict, geo: dict, rt: float, whirl: float) -> tuple[float, float]:
    """Reaction force per unit whirl radius of a fully partitioned pocket damper seal at `whirl` rad/s."""
    G, p, blades, lengths = base["G"], base["p"], base["blades"], base["lengths"]
    n_ch = len(lengths)
    depth = geo.get("pocket_depth", 0.01)
    A = np.zeros((n_ch, n_ch), complex)
    b = np.zeros(n_ch, complex)
    h1 = -1.0
    for i, c in enumerate(blades):          # blade i between chamber i-1 (upstream) and chamber i
        pu, pd = p[i], p[i + 1]
        den = pu * pu - pd * pd
        dq_dc, dq_dpu, dq_dpd = G / c, G * pu / den, -G * pd / den
        # q_i' = dq_dc h1 + dq_dpu p'_(i-1) + dq_dpd p'_i ; chamber j: -iW V p'_j / rt = q_j' - q_(j+1)'
        for j, sgn in ((i - 1, -1.0), (i, 1.0)):    # q_i leaves chamber i-1 and enters chamber i
            if 0 <= j < n_ch:
                b[j] -= sgn * dq_dc * h1
                if 0 <= i - 1 < n_ch:
                    A[j, i - 1] += sgn * dq_dpu
                if 0 <= i < n_ch:
                    A[j, i] += sgn * dq_dpd
    for j in range(n_ch):
        A[j, j] -= -1j * whirl * lengths[j] * depth / rt
    x = np.linalg.solve(A, b)
    L = np.array(lengths)
    return float(-math.pi * geo["radius"] * np.sum(x.real * L)), float(math.pi * geo["radius"] * np.sum(x.imag * L))


# ---------------------------------------------------------------------------------------------------- one entry point
def geometry(kind: str, radius: float, clearance: float, length: float, sd) -> dict:
    """The damper-seal geometry from the seal inputs (SealDesign)."""
    ar = getattr(sd, "damper_hole_area_ratio", None)
    return {"kind": kind, "radius": radius, "clearance": clearance, "length": length,
            "cell_depth": getattr(sd, "damper_cell_depth_mm", 3.3) / 1e3,
            "area_ratio": ar if ar is not None else DEFAULT_AREA_RATIO.get(kind, 0.0),
            "taper": getattr(sd, "damper_taper_ratio", 1.0) or 1.0,
            "pockets": getattr(sd, "pocket_count", 4), "pocket_ratio": getattr(sd, "pocket_clearance_ratio", 2.0),
            "pocket_depth": getattr(sd, "pocket_depth_mm", 10.0) / 1e3}


def steady(geo: dict, p_up: float, p_down: float, rt: float, mu: float, omega: float, swirl: float) -> dict:
    if geo["kind"] == "pocket_damper":
        return pds_steady(geo, p_up, p_down, rt)
    return annular_steady(geo, p_up, p_down, rt, mu, omega, swirl)


def leakage(geo: dict, p_up: float, p_down: float, T: float, mw: float, Z: float, mu: float, omega: float, swirl: float) -> dict:
    """Damper seal leakage (kg/s) between p_up and p_down at the upstream temperature (isothermal)."""
    if p_down >= p_up:
        return {"mass_flow_kg_s": 0.0, "choked": False}
    rt = Z * R_GAS / (mw / 1e3) * T
    b = steady(geo, p_up, p_down, rt, mu, omega, swirl)
    return {"mass_flow_kg_s": b["leakage_kg_s"], "choked": bool(b["choked"])}


def coefficients(geo: dict, p_up: float, p_down: float, rt: float, mu: float, omega: float, swirl: float,
                 whirls: list[float], base: dict | None = None) -> dict:
    """K, k, C, c (N/m, N s/m) and C_eff = C - k/Omega at each whirl frequency (rad/s, > 0) plus the leakage."""
    base = base or steady(geo, p_up, p_down, rt, mu, omega, swirl)
    rows = []
    for w in whirls:
        w = max(w, 1e-3 * max(omega, 1.0))
        if geo["kind"] == "pocket_damper":
            co = coefficients_from_forces(pds_forces(base, geo, rt, w), pds_forces(base, geo, rt, -w), w)
        else:
            co = coefficients_from_forces(annular_forces(base, geo, rt, mu, omega, w), annular_forces(base, geo, rt, mu, omega, -w), w)
        co["C_eff"] = co["C"] - co["k"] / w
        co["whirl_rad_s"] = w
        rows.append(co)
    return {"rows": rows, "leakage_kg_s": base["leakage_kg_s"], "choked": bool(base["choked"]), "base": base}
