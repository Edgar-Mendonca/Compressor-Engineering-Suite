"""Tilting-pad journal bearings: finite-length Reynolds equation on each pad, pad tilt equilibrium, a pad-by-pad
thermo-hydrodynamic (THD) energy balance with hot-oil carry-over, and synchronously reduced dynamic coefficients.

Film and pressure (one pad, pad frame). The pad surface is a circular arc of radius R + Cp (pad clearance Cp,
assembled clearance Cb, preload m = 1 - Cb/Cp) pivoted at angle theta_p. With phi = theta - theta_p, the journal
displaced by xi toward the pivot and by eta along the rotation, and the pad turned so that its surface moves by d at
the pivot, the film is

    h = Cp - (Cp - Cb + xi) cos(phi) - (eta + d) sin(phi),

so the tangential journal motion and the pad tilt enter only through zeta = eta + d. In the dimensionless form
h' = h/Cp, p' = p Cp^2/(mu omega R^2), Z = z/R, tau = omega t the Reynolds equation for laminar, isoviscous flow on
the pad is

    d/dphi(h'^3 dp'/dphi) + d/dZ(h'^3 dp'/dZ) = 6 dh'/dphi + 12 dh'/dtau,

solved by central finite differences on the half pad (symmetric about the axial centre line, p = 0 at the leading
and trailing edges and the pad sides). The film is a function of phi only, so the discrete operator separates: the
axial operator is diagonalised once and each axial mode is a tridiagonal (Thomas) solve along the arc. Negative
pressures are set to zero (Guembel / half-Sommerfeld condition) before the pressure is integrated.

Pad equilibrium: a freely tilting pad (no pivot friction, pad inertia neglected for the static state) carries no
moment about its pivot, i.e. its film force passes through the pivot: integral p sin(phi) dA = 0 fixes zeta for a
given xi. The static pad load is then a function of xi alone, P = mu omega R^4/Cp^2 * P'(xi/Cp); P' and every other
dimensionless pad quantity (film, pressure, dissipation, flows, the temperature field per unit temperature scale,
stiffness and damping) are tabulated once per pad geometry over xi and interpolated (monotone cubic) in the
journal-equilibrium and THD iterations.

Thermal model (pad-by-pad THD, adiabatic film): the heat generated in the film (viscous dissipation
Phi = mu U^2/h + h^3/(12 mu) |grad p|^2) is carried by the oil: rho c_p q . grad(T) = Phi with the Reynolds flow
q (Couette + Poiseuille), marched from the leading edge (upwind in the axial direction). The temperature rise scales
with T* = mu omega R^2/(rho c_p Cp^2). Each pad has its own effective viscosity at its mean film temperature. The
inlet temperature of a pad mixes the fresh supply oil with the hot oil carried over from the trailing edge of the
pad upstream: T_in = T_s + kappa (T_te,prev - T_s), kappa = min(lambda Q_te,prev, Q_le)/Q_le, lambda the hot-oil
carry-over coefficient (Ettles' mixing model). Heat conduction into the pads and the journal is neglected
(conservative for the babbitt temperature); the babbitt surface temperature is taken equal to the local film
temperature.

Dynamic coefficients (pad perturbation method, Lund 1964): each pad has 2x2 film coefficients in (xi, zeta); the
pad DOFs (tilt, and the pivot's radial deflection when a pivot stiffness is given) are eliminated at the excitation
frequency Omega:  Z_red = Z - Z (Z + K_p - Omega^2 M_p)^-1 Z,  Z = K + i Omega C, then rotated into x, y and summed.
At Omega = omega this gives the synchronously reduced 8 coefficients used by the rotor model.

References: Someya (ed.), Journal-Bearing Databook (1989); Lund, ASLE Trans. 7 (1964) pad assembly method; Nicholas,
Gunter & Allaire, ASLE Trans. 22 (1979) five-pad tilting-pad coefficients; Ettles, ASLE Trans. (1969/1980) hot-oil
carry-over; Khonsari & Booser, Applied Tribology (3rd ed., 2017), thermal effects and effective temperature;
Childs, Turbomachinery Rotordynamics (1993), hydrodynamic bearings.
"""

from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.optimize import brentq, fsolve

N_PHI = 31          # grid nodes along the pad arc
N_Z = 9             # grid nodes from the axial centre line to the pad side (half pad)
RTD_ARC = 0.75      # RTD at 75 % of the pad arc from the leading edge (the "75/75" location)
STEEL_DENSITY = 7850.0

# Tabulated pad quantities (dimensionless, per pad, both halves of the pad length)
_KEYS = ("zeta", "P", "T", "krr", "krz", "ktx", "ktz", "crr", "crz", "ctx", "ctz", "hmin", "pmax", "diss", "q_le", "q_te",
         "th75", "thmax", "thte", "thmean", "phi_pmax")


class PadFD:
    """Finite-difference Reynolds solver for one pad geometry (dimensionless)."""

    def __init__(self, arc: float, offset: float, l_over_d: float, n_phi: int = N_PHI, n_z: int = N_Z):
        self.arc, self.offset = arc, offset
        self.phi = np.linspace(-offset * arc, (1 - offset) * arc, n_phi)
        self.dphi = self.phi[1] - self.phi[0]
        self.phim = 0.5 * (self.phi[1:] + self.phi[:-1])
        self.Z = np.linspace(0.0, l_over_d, n_z)            # half length L/2 over R = L/D
        self.dZ = self.Z[1] - self.Z[0]
        n2 = n_z - 1
        B = np.zeros((n2, n2))
        for j in range(n2):
            B[j, j] = -2.0
            if j + 1 < n2:
                B[j, j + 1] = 1.0
            if j >= 1:
                B[j, j - 1] = 1.0
        if n2 > 1:
            B[0, 1] = 2.0                                     # symmetry at the centre line (ghost node)
        B /= self.dZ**2
        lam, W = np.linalg.eig(B.T)
        self.lam, self.W = lam.real, W.real
        self.Winv = np.linalg.inv(self.W)
        self.cos, self.sin = np.cos(self.phi), np.sin(self.phi)
        self.cosm, self.sinm = np.cos(self.phim), np.sin(self.phim)

    # ----------------------------------------------------------------- film and pressure
    def film(self, xm, zeta):
        """h' on the nodes and mid-nodes; xm = m + xi' (batched arrays (B,))."""
        xm, zeta = np.asarray(xm, float)[:, None], np.asarray(zeta, float)[:, None]
        h = 1.0 - xm * self.cos - zeta * self.sin
        hm = 1.0 - xm * self.cosm - zeta * self.sinm
        dh = xm * self.sin - zeta * self.cos
        return h, hm, dh

    def pressure(self, xm, zeta, vx=0.0, vz=0.0):
        """Raw (uncavitated) pressure p' on the grid, shape (B, n_phi, n_z), for B films at once.
        vx, vz: squeeze velocities xi_dot/(omega Cp) and zeta_dot/(omega Cp)."""
        xm = np.atleast_1d(np.asarray(xm, float))
        nb = xm.size
        zeta = np.broadcast_to(np.asarray(zeta, float), (nb,))
        vx = np.broadcast_to(np.asarray(vx, float), (nb,))[:, None]
        vz = np.broadcast_to(np.asarray(vz, float), (nb,))[:, None]
        h, hm, dh = self.film(xm, zeta)
        if np.any(h <= 0):
            return None, h
        rhs = 6.0 * dh + 12.0 * (-vx * self.cos - vz * self.sin)          # (B, n_phi), uniform in Z
        hi3 = h[:, 1:-1] ** 3
        d2 = self.dphi**2
        a = hm[:, :-1] ** 3 / (d2 * hi3)
        c = hm[:, 1:] ** 3 / (d2 * hi3)
        b = -(a + c)
        r = rhs[:, 1:-1] / hi3                                              # (B, n1)
        RW = r[:, :, None] * self.W.sum(axis=0)[None, None, :]              # (B, n1, n2): rows constant in Z
        bb = b[:, :, None] + self.lam[None, None, :]
        n1 = r.shape[1]
        cp = np.empty_like(RW)
        dp = np.empty_like(RW)
        cp[:, 0] = c[:, 0, None] / bb[:, 0]
        dp[:, 0] = RW[:, 0] / bb[:, 0]
        for i in range(1, n1):
            den = bb[:, i] - a[:, i, None] * cp[:, i - 1]
            cp[:, i] = c[:, i, None] / den
            dp[:, i] = (RW[:, i] - a[:, i, None] * dp[:, i - 1]) / den
        Q = np.empty_like(RW)
        Q[:, -1] = dp[:, -1]
        for i in range(n1 - 2, -1, -1):
            Q[:, i] = dp[:, i] - cp[:, i] * Q[:, i + 1]
        P = np.zeros((nb, self.phi.size, self.Z.size))
        P[:, 1:-1, :-1] = Q @ self.Winv
        return P, h

    def _int(self, f):
        """Integral over the whole pad (both halves) of f on the grid (trapezoid in phi and Z)."""
        return 2.0 * np.trapezoid(np.trapezoid(f, self.Z, axis=-1), self.phi, axis=-1)

    def forces(self, xm, zeta, vx=0.0, vz=0.0):
        """Pad load P' (along the pivot line, pushing the journal away from the pad) and tangential force T'."""
        P, h = self.pressure(xm, zeta, vx, vz)
        if P is None:
            n = np.atleast_1d(xm).size
            return np.full(n, np.nan), np.full(n, np.nan)
        pp = np.maximum(P, 0.0)
        return self._int(pp * self.cos[None, :, None]), self._int(pp * self.sin[None, :, None])

    # ----------------------------------------------------------------- one pad state in full
    def state(self, xm: float, zeta: float) -> dict:
        """Film, cavitated pressure, dissipation, flows and the dimensionless temperature field of one pad."""
        P, h = self.pressure(np.array([xm]), np.array([zeta]))
        p = np.maximum(P[0], 0.0)
        h = h[0]
        dpdphi = np.gradient(p, self.phi, axis=0)
        dpdz = np.gradient(p, self.Z, axis=1)
        h2 = h[:, None]
        diss = 1.0 / h2 + h2**3 / 12.0 * (dpdphi**2 + dpdz**2)
        qphi = h2 / 2.0 - h2**3 / 12.0 * dpdphi          # circumferential flow per unit length / (omega R Cp)
        qz = -h2**3 / 12.0 * dpdz                        # axial flow per unit length / (omega R Cp)
        Qphi = 2.0 * np.trapezoid(qphi, self.Z, axis=1)  # through a radial line, both halves / (omega R^2 Cp)
        th = self._temperature(qphi, qz, diss, h)
        i75 = RTD_ARC * (self.phi.size - 1)
        k = int(math.floor(i75))
        w = i75 - k
        th75 = (1 - w) * th[k, 0] + w * th[min(k + 1, self.phi.size - 1), 0]
        q_te = np.maximum(qphi[-1], 1e-12)
        thte = float(np.trapezoid(q_te * th[-1], self.Z) / np.trapezoid(q_te, self.Z))
        area = self.arc * self.Z[-1]
        thmean = float(np.trapezoid(np.trapezoid(th, self.Z, axis=1), self.phi) / area)
        ip = np.unravel_index(int(np.argmax(p)), p.shape)
        return {"h": h, "p": p, "diss": float(self._int(diss)), "q_le": float(Qphi[0]), "q_te": float(Qphi[-1]), "Q": Qphi,
                "theta": th, "th75": float(th75), "thmax": float(th.max()), "thte": thte, "thmean": thmean,
                "pmax": float(p.max()), "phi_pmax": float(self.phi[ip[0]]), "hmin": float(h.min())}

    def _temperature(self, qphi, qz, diss, h):
        """Adiabatic film temperature rise / T*: q . grad(theta) = Phi, marched from the leading edge (theta = 0 there),
        implicit upwind in Z (the axial flow runs from the centre line to the pad sides)."""
        n, m = qphi.shape
        th = np.zeros((n, m))
        dZ = self.dZ
        for i in range(n - 1):
            qa = np.maximum(0.5 * (qphi[i] + qphi[i + 1]), 0.025 * (h[i] + h[i + 1]))   # guard against reverse (back) flow
            src = 0.5 * (diss[i] + diss[i + 1]) * self.dphi / qa
            az = self.dphi * np.maximum(0.5 * (qz[i] + qz[i + 1]), 0.0) / (qa * dZ)
            new = np.empty(m)
            for j in range(m):
                up = new[j - 1] if j > 0 else 0.0
                new[j] = (th[i, j] + src[j] + (az[j] * up if j > 0 else 0.0)) / (1.0 + (az[j] if j > 0 else 0.0))
            th[i + 1] = new
        return th

    # ----------------------------------------------------------------- tilt equilibrium
    def tilt(self, xm: float, guess: float | None = None) -> float:
        """zeta' at zero pivot moment for the journal at xm = m + xi'; the root where T' turns from negative to positive."""
        sl, sr = math.sin(self.phi[0]), math.sin(self.phi[-1])
        cl, cr = math.cos(self.phi[0]), math.cos(self.phi[-1])
        hi = (1.0 - xm * cr - 0.004) / sr if sr > 1e-9 else 50.0
        lo = -(1.0 - xm * cl - 0.004) / abs(sl) if sl < -1e-9 else -50.0
        lo, hi = max(lo, -50.0), min(hi, 50.0)
        if hi <= lo:
            return float("nan")
        if xm <= 0.0:
            # Journal at or beyond the pad's centre of curvature: no tilt gives a converging film with pressure, the pad floats
            # (unloaded pad). It settles with zero film slope at the trailing edge: no pressure, no moment.
            return float(min(max(xm * math.tan(self.phi[-1]), lo), hi))
        g = np.linspace(lo + 1e-9 * (hi - lo), hi - 1e-9 * (hi - lo), 25)
        _, T = self.forces(np.full(g.size, xm), g)
        ok = np.isfinite(T)
        idx = np.nonzero(ok[:-1] & ok[1:] & (T[:-1] < 0) & (T[1:] > 0))[0]
        if not idx.size:
            return float(min(max(xm * math.tan(self.phi[-1]), lo), hi))
        i = int(idx[0])
        f = lambda z: float(self.forces(np.array([xm]), np.array([z]))[1][0])
        return brentq(f, g[i], g[i + 1], xtol=1e-10, rtol=1e-12)


@lru_cache(maxsize=64)
def pad_table(arc: float, offset: float, l_over_d: float, preload: float, n_phi: int = N_PHI, n_z: int = N_Z) -> dict:
    """Dimensionless characteristics of one pad over the journal displacement toward its pivot, s = xi/Cb.
    Forces in units of mu omega R^4/Cp^2, stiffness mu omega R^4/Cp^3, damping mu R^4/Cp^3, flows omega R^2 Cp,
    dissipation mu omega^2 R^4/Cp, temperature rise T* = mu omega R^2/(rho c_p Cp^2), film Cp, pressure mu omega R^2/Cp^2."""
    fd = PadFD(arc, offset, l_over_d, n_phi, n_z)
    m = preload
    cb = 1.0 - m                                     # Cb/Cp
    s_grid = 1.0 - np.geomspace(4.0, 0.03, 36)       # xi/Cb from -3 to 0.97
    rows = {k: [] for k in _KEYS}
    guess = None
    keep = []
    for s in s_grid:
        xm = m + s * cb
        z0 = fd.tilt(xm, guess)
        if not math.isfinite(z0):
            continue
        guess = z0
        d = 1e-5
        dv = 1e-4
        xs = np.array([xm, xm + d, xm - d, xm, xm, xm, xm, xm, xm])
        zs = np.array([z0, z0, z0, z0 + d, z0 - d, z0, z0, z0, z0])
        vxs = np.array([0, 0, 0, 0, 0, dv, -dv, 0, 0.0])
        vzs = np.array([0, 0, 0, 0, 0, 0, 0, dv, -dv])
        Pf, Tf = fd.forces(xs, zs, vxs, vzs)
        if not np.all(np.isfinite(Pf)):
            continue
        st = fd.state(xm, z0)
        keep.append(s)
        rows["zeta"].append(z0)
        rows["P"].append(Pf[0])
        rows["T"].append(Tf[0])
        rows["krr"].append((Pf[1] - Pf[2]) / (2 * d))
        rows["krz"].append((Pf[3] - Pf[4]) / (2 * d))
        rows["ktx"].append((Tf[1] - Tf[2]) / (2 * d))
        rows["ktz"].append((Tf[3] - Tf[4]) / (2 * d))
        rows["crr"].append((Pf[5] - Pf[6]) / (2 * dv))
        rows["crz"].append((Pf[7] - Pf[8]) / (2 * dv))
        rows["ctx"].append((Tf[5] - Tf[6]) / (2 * dv))
        rows["ctz"].append((Tf[7] - Tf[8]) / (2 * dv))
        for k in ("hmin", "pmax", "diss", "q_le", "q_te", "th75", "thmax", "thte", "thmean", "phi_pmax"):
            rows[k].append(st[k])
    s = np.array(keep)
    tab = {k: np.array(v) for k, v in rows.items()}
    tab["s"] = s
    tab["_fd"] = fd
    tab["_interp"] = {k: PchipInterpolator(s, tab[k]) for k in _KEYS if k not in ("P",)}
    tab["_logP"] = PchipInterpolator(s, np.log(np.maximum(tab["P"], 1e-14)))
    return tab


def _logP(tab: dict, s: np.ndarray) -> np.ndarray:
    """log P'(s) with a steep, smooth continuation outside the table (keeps the journal solver inside it)."""
    s = np.asarray(s, float)
    lo, hi = tab["s"][0], tab["s"][-1]
    f = tab["_logP"]
    out = f(np.clip(s, lo, hi))
    up = s > hi
    if np.any(up):
        out = np.where(up, f(hi) + f.derivative()(hi) * (s - hi) + 200.0 * (s - hi) ** 2, out)
    dn = s < lo
    if np.any(dn):
        out = np.where(dn, f(lo) + max(float(f.derivative()(lo)), 0.5) * (s - lo), out)
    return np.clip(out, -700.0, 700.0)


def _q(tab: dict, key: str, s) -> np.ndarray:
    return tab["_interp"][key](np.clip(s, tab["s"][0], tab["s"][-1]))


# ===================================================================== bearing level
def pad_angles(n_pads: int, load_between_pads: bool, arc_deg: float, offset: float) -> list[float]:
    """Pivot angles (rad) in the rotation order (the frame of journal.py: x horizontal, y up, rotation from x to y)."""
    start = -math.pi / 2 + (math.pi / n_pads if load_between_pads else 0.0)
    arc = math.radians(arc_deg)
    return [start + 2 * math.pi * i / n_pads - arc / 2 + offset * arc for i in range(n_pads)]


def pad_inertia(R: float, L: float, arc: float, offset: float, t_pad: float) -> tuple[float, float]:
    """Pad mass (kg) and its moment of inertia about the pivot reduced to the pad surface at the pivot (kg):
    a curved steel plate of thickness t_pad pivoting on its back face."""
    s = arc * (R + t_pad / 2)
    m = STEEL_DENSITY * s * t_pad * L
    i_piv = m * (s**2 / 12 + (s * (0.5 - offset)) ** 2 + t_pad**2 / 3)
    return m, i_piv / (R + t_pad) ** 2


def performance(b, W: float, omega: float, visc, rho_cp, t_supply: float, carryover: float, t_pad: float | None = None,
                omega_excite: float | None = None, max_iter: int = 60) -> dict:
    """THD operating point of a tilting-pad bearing `b` (journal.JournalBearing) under static load W (N, along -y) at
    shaft speed omega (rad/s). visc(T) -> Pa s, rho_cp(T) -> (rho, cp). Returns the journal position, per-pad results,
    the bearing totals and the reduced coefficients at omega_excite (default synchronous)."""
    R, L, cb = b.R, b.length, b.clearance
    m = b.preload
    cp_ = cb / (1 - m)
    arc = math.radians(b.pad_arc_deg)
    tab = pad_table(round(arc, 9), round(b.pivot_offset, 9), round(b.length / b.diameter, 9), round(m, 9))
    angs = pad_angles(b.n_pads, b.load_between_pads, b.pad_arc_deg, b.pivot_offset)
    n = len(angs)
    ca, sa = np.cos(angs), np.sin(angs)
    t_pad = t_pad or 0.15 * b.diameter
    om = max(omega, 1e-6)
    # ---- iteration on the pad temperatures
    T_eff = np.full(n, t_supply + 10.0)
    T_in = np.full(n, t_supply)
    q0 = np.array([0.0, -0.5])                      # journal position / Cb
    conv = False
    for it in range(max_iter):
        mu = np.array([visc(t) for t in T_eff])
        mu_ref = float(mu.mean())
        scale = mu_ref * om * R**4 / cp_**2
        Wb = W / scale
        wr = mu / mu_ref

        def res(q):
            s = q[0] * ca + q[1] * sa
            P = wr * np.exp(_logP(tab, s))
            return [float(-(P * ca).sum()), float(-(P * sa).sum() - Wb) / max(Wb, 1e-12)]
        sol, info, ier, _ = fsolve(lambda q: [res(q)[0] / max(Wb, 1e-12), res(q)[1]], q0, full_output=True, xtol=1e-11)
        if ier != 1 or max(abs(v) for v in [res(sol)[0] / max(Wb, 1e-12), res(sol)[1]]) > 1e-6:
            for g in ([0.0, -0.2], [0.0, -0.8], [0.1, -0.5], [-0.1, -0.5], [0.0, -0.95]):
                sol, info, ier, _ = fsolve(lambda q: [res(q)[0] / max(Wb, 1e-12), res(q)[1]], g, full_output=True, xtol=1e-11)
                if ier == 1:
                    break
        q0 = sol
        s = sol[0] * ca + sol[1] * sa
        r_ = res(sol)
        # load balanced and every pad inside its tabulated range (beyond it the journal would touch a pad: overload)
        eq_ok = bool(max(abs(r_[0]) / max(Wb, 1e-12), abs(r_[1])) < 1e-5 and s.max() <= tab["s"][-1] + 1e-6)
        rho, cpo = rho_cp(float(T_eff.mean()))
        Ts = mu * om * R**2 / (rho * cpo * cp_**2)                       # temperature scale of each pad
        Qs = om * R**2 * cp_                                             # flow scale
        q_le = _q(tab, "q_le", s) * Qs
        q_te = _q(tab, "q_te", s) * Qs
        thte, thmean = _q(tab, "thte", s), _q(tab, "thmean", s)
        # inlet temperatures around the bearing (rotation order; pad i is fed by pad i-1)
        T_te = T_in + Ts * thte
        for _ in range(50):
            T_in_new = np.empty(n)
            for i in range(n):
                k = i - 1
                carry = min(carryover * q_te[k], q_le[i])
                kap = carry / q_le[i] if q_le[i] > 0 else 0.0
                T_in_new[i] = t_supply + kap * (T_te[k] - t_supply)
            T_te_new = T_in_new + Ts * thte
            d = np.max(np.abs(T_in_new - T_in))
            T_in, T_te = T_in_new, T_te_new
            if d < 1e-6:
                break
        T_new = T_in + Ts * thmean
        dT = float(np.max(np.abs(T_new - T_eff)))
        T_eff = 0.5 * T_eff + 0.5 * T_new if it < max_iter - 1 else T_new
        if dT < 0.02:
            conv = True
            T_eff = T_new
            break
    mu = np.array([visc(t) for t in T_eff])
    rho, cpo = rho_cp(float(T_eff.mean()))
    Ts = mu * om * R**2 / (rho * cpo * cp_**2)
    Fs = mu * om * R**4 / cp_**2
    Ks = mu * om * R**4 / cp_**3
    Cs = mu * R**4 / cp_**3
    Qs = om * R**2 * cp_
    Ps = mu * om**2 * R**4 / cp_
    P_pad = np.exp(_logP(tab, s)) * Fs
    loss = _q(tab, "diss", s) * Ps
    q_le = _q(tab, "q_le", s) * Qs
    q_te = _q(tab, "q_te", s) * Qs
    carry = np.array([min(carryover * q_te[i - 1], q_le[i]) for i in range(n)])
    fresh = q_le - carry
    T75 = T_in + Ts * _q(tab, "th75", s)
    Tmax = T_in + Ts * _q(tab, "thmax", s)
    T_te = T_in + Ts * _q(tab, "thte", s)
    hmin = _q(tab, "hmin", s) * cp_
    pmax = _q(tab, "pmax", s) * mu * om * R**2 / cp_**2
    # ---- dynamic coefficients (pad frame -> reduced -> global)
    Om = omega if omega_excite is None else omega_excite
    m_pad, m_eff = pad_inertia(R, L, arc, b.pivot_offset, t_pad)
    kp = getattr(b, "pivot_stiffness", None)
    Kg = np.zeros((2, 2))
    Cg = np.zeros((2, 2))
    pads_k = []
    for i in range(n):
        K = Ks[i] * np.array([[_q(tab, "krr", s[i]), _q(tab, "krz", s[i])], [_q(tab, "ktx", s[i]), _q(tab, "ktz", s[i])]], dtype=float)
        C = Cs[i] * np.array([[_q(tab, "crr", s[i]), _q(tab, "crz", s[i])], [_q(tab, "ctx", s[i]), _q(tab, "ctz", s[i])]], dtype=float)
        Zr = reduce_pad(K, C, Om, m_pad, m_eff, kp)
        T = np.array([[ca[i], sa[i]], [-sa[i], ca[i]]])
        Zg = T.T @ Zr @ T
        Kg += Zg.real
        Cg += Zg.imag / max(Om, 1e-9)
        pads_k.append({"k_rr": float(K[0, 0]), "k_rz": float(K[0, 1]), "k_tx": float(K[1, 0]), "k_tz": float(K[1, 1]),
                       "c_rr": float(C[0, 0]), "c_rz": float(C[0, 1]), "c_tx": float(C[1, 0]), "c_tz": float(C[1, 1])})
    x0, y0 = q0[0] * cb, q0[1] * cb
    rho_m, cp_m = rho_cp(float(T_eff.mean()))
    reyn = float(rho_m * om * R * cb / mu.min())
    pads = []
    for i in range(n):
        pads.append({"pad": i + 1, "pivot_deg": math.degrees(angs[i]) % 360, "load_n": float(P_pad[i]), "xi_over_cb": float(s[i]),
                     "h_min_um": float(hmin[i] * 1e6), "p_max_mpa": float(pmax[i] / 1e6), "t_inlet_c": float(T_in[i]), "t_eff_c": float(T_eff[i]),
                     "t_75_75_c": float(T75[i]), "t_max_c": float(Tmax[i]), "t_trailing_c": float(T_te[i]), "viscosity_pa_s": float(mu[i]),
                     "loss_kw": float(loss[i] / 1e3), "q_leading_l_min": float(q_le[i] * 6e4), "q_trailing_l_min": float(q_te[i] * 6e4),
                     "q_carry_l_min": float(carry[i] * 6e4), "q_fresh_l_min": float(fresh[i] * 6e4), "kappa": float(carry[i] / q_le[i]) if q_le[i] > 0 else 0.0,
                     "t_scale_k": float(Ts[i]), **pads_k[i]})
    return {"x0_m": x0, "y0_m": y0, "eccentricity": math.hypot(x0, y0) / cb, "attitude_deg": math.degrees(math.atan2(x0, -y0)),
            "h_min_m": float(hmin.min()), "converged": bool(conv and eq_ok), "equilibrium_ok": eq_ok, "kxx": Kg[0, 0], "kxy": Kg[0, 1], "kyx": Kg[1, 0], "kyy": Kg[1, 1],
            "cxx": Cg[0, 0], "cxy": Cg[0, 1], "cyx": Cg[1, 0], "cyy": Cg[1, 1], "pads": pads, "power_loss_w": float(loss.sum()),
            "fresh_flow_m3_s": float(fresh.sum()), "pad_clearance_m": cp_, "pad_mass_kg": m_pad, "pad_eff_mass_kg": m_eff, "pad_thickness_m": t_pad,
            "reynolds": reyn, "t_eff_mean_c": float(T_eff.mean()), "_omega": om, "_s": s, "_tab": tab, "_mu": mu, "_Tin": T_in, "_Ts": Ts}


def reduce_pad(K: np.ndarray, C: np.ndarray, Om: float, m_pad: float, m_eff: float, k_pivot: float | None) -> np.ndarray:
    """Pad film impedance in (xi, zeta) with the pad DOFs eliminated at frequency Om: tilt (tangential motion of the pad surface,
    effective mass m_eff) and, with a pivot stiffness, the radial pivot deflection (pad mass m_pad). Complex 2x2."""
    Z = K + 1j * Om * C
    if k_pivot:
        A = Z + np.diag([k_pivot - Om**2 * m_pad, -Om**2 * m_eff])
        return Z - Z @ np.linalg.solve(A, Z)
    a = Z[1, 1] - Om**2 * m_eff
    return Z - np.outer(Z[:, 1], Z[1, :]) / a


def film_profiles(res: dict, b) -> list[dict]:
    """Centre-line film thickness, pressure and temperature along every pad at the operating point (for plots)."""
    tab = res["_tab"]
    fd: PadFD = tab["_fd"]
    out = []
    cb = b.clearance
    cp_ = cb / (1 - b.preload)
    for i, pad in enumerate(res["pads"]):
        s = res["_s"][i]
        xm = b.preload + s * (1 - b.preload)
        z0 = float(_q(tab, "zeta", s))
        st = fd.state(xm, z0)
        pscale = res["_mu"][i] * res.get("_omega", 1.0) * b.R**2 / cp_**2
        ang = np.degrees(fd.phi) + pad["pivot_deg"]
        out.append({"pad": i + 1, "angle_deg": ang.tolist(), "h_um": (st["h"] * cp_ * 1e6).tolist(),
                    "p_mpa": (st["p"][:, 0] * pscale / 1e6).tolist(),
                    "t_c": (res["_Tin"][i] + res["_Ts"][i] * st["theta"][:, 0]).tolist()})
    return out
