"""Hydrodynamic journal bearings (plain cylindrical and tilting-pad).

Tilting-pad bearings (0.7.10): finite-length Reynolds equation on every pad, pad tilt equilibrium, pad-by-pad
thermo-hydrodynamic energy balance with hot-oil carry-over and synchronously reduced coefficients - see
bearings.tilting_pad. The short-bearing model below remains the fixed-geometry path (plain cylindrical bearings)
and the reference the tilting-pad model reduces to for short pads.

Fixed geometry pressure field: short-bearing solution of the Reynolds equation (Ocvirk;
valid for L/D <= ~0.6) with half-Sommerfeld (Gümbel) cavitation, solved in
the same global frame as the rotor model (x horizontal, y vertical up,
spin +z from x toward y, gravity load along -y).

Integrated line pressure: p(theta) = -mu L^3 / (2 h^3) * (omega dh/dtheta + 2 dh/dt)

Tilting-pad bearings: each pad pivots freely (zero moment about the pivot),
so the pad tilt is solved for at every journal position. Coefficients are
obtained by finite differences of the fluid force about the static
equilibrium: K_ij = -dF_i/dq_j (pads re-equilibrated, i.e. fully reduced
zero-frequency stiffness) and C_ij = -dF_i/dqdot_j with the pads held at
their static tilt. Pad inertia and pivot flexibility are neglected.

Thermal model: single effective-temperature (isoviscous) iteration with
the oil temperature rise set by the design oil flow. Babbitt temperature is
a screening estimate only; use a thermo-elasto-hydrodynamic (THD/TEHD)
analysis or vendor data for design.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, fields

import numpy as np
from scipy.optimize import fsolve

from compsuite.core.trace import record

_COEF_CACHE: dict = {}
_COEF_CACHE_MAX = 4096

OIL_GRADES = {"ISO VG 32": (32.0, 5.4), "ISO VG 46": (46.0, 6.8), "ISO VG 68": (68.0, 8.7)}


def oil_kinematic_viscosity_cst(grade: str, temp_c: float) -> float:
    """ASTM D341 (Walther) interpolation through the 40 and 100 degC grade values."""
    v40, v100 = OIL_GRADES[grade]
    T1, T2 = 313.15, 373.15
    Z1, Z2 = math.log10(math.log10(v40 + 0.7)), math.log10(math.log10(v100 + 0.7))
    B = (Z1 - Z2) / (math.log10(T2) - math.log10(T1))
    A = Z1 + B * math.log10(T1)
    Z = A - B * math.log10(temp_c + 273.15)
    return 10 ** (10**Z) - 0.7


def oil_density(temp_c: float) -> float:
    return 870.0 - 0.63 * (temp_c - 15.0)


def oil_cp(temp_c: float) -> float:
    return 1800.0 + 3.6 * temp_c


def oil_dynamic_viscosity(grade: str, temp_c: float) -> float:
    return oil_kinematic_viscosity_cst(grade, temp_c) * 1e-6 * oil_density(temp_c)


@dataclass
class JournalBearing:
    diameter: float
    length: float
    clearance: float  # radial (assembled) clearance
    kind: str = "tilting_pad"
    n_pads: int = 5
    pad_arc_deg: float = 60.0
    preload: float = 0.25
    pivot_offset: float = 0.5
    load_between_pads: bool = True
    n_theta: int = 241
    pivot_stiffness: float | None = None  # N/m per pad; None = rigid pivots
    carryover: float = 0.7                # hot-oil carry-over coefficient (tilting pads, THD)
    pad_thickness: float | None = None    # m; None = 0.15 D (pad inertia in the synchronous reduction)
    pivot_type: str = "rocker"

    @property
    def R(self):
        return self.diameter / 2

    # ------------------------------------------------------------ geometry
    def _pads(self):
        if self.kind == "plain_cylindrical":
            return [(0.0, 2 * math.pi, None)]
        pads = []
        start = -math.pi / 2 + (math.pi / self.n_pads if self.load_between_pads else 0.0)
        arc = math.radians(self.pad_arc_deg)
        for i in range(self.n_pads):
            centre = start + 2 * math.pi * i / self.n_pads
            lead = centre - arc / 2
            pivot = lead + self.pivot_offset * arc
            pads.append((lead, lead + arc, pivot))
        return pads

    def _grid(self):
        """Angular grid of every pad and its trigonometric factors, built once per geometry.
        Rows are pads; the same np.linspace grid per pad as a pad-by-pad evaluation would use."""
        key = (self.kind, self.n_pads, self.pad_arc_deg, self.pivot_offset, self.load_between_pads, self.n_theta)
        g = self.__dict__.get("_grid_cache")
        if g is not None and g[0] == key:
            return g[1]
        pads = self._pads()
        tilting = pads[0][2] is not None
        n = max(41, self.n_theta // 4) if tilting else self.n_theta
        th = np.array([np.linspace(lead, trail, n) for lead, trail, _ in pads])
        grid = {"th": th, "cos": np.cos(th), "sin": np.sin(th), "dth": np.diff(th, axis=-1), "tilting": tilting}
        if tilting:
            piv = np.array([pv for _, _, pv in pads])[:, None]
            grid.update(cpv=np.cos(th - piv), spv=np.sin(th - piv))
        self.__dict__["_grid_cache"] = (key, grid)
        return grid

    def _film(self, g, rows, x, y, vx, vy, mu, omega, d):
        """Film thickness and (cavitated) line pressure on the pads ``rows``.
        ``d`` is the pad tilt per row, shape (k,) or (k, m) for m tilts per pad; the
        angle axis is last. Same formulas as the short-bearing pressure above."""
        c = self.clearance
        cos, sin = g["cos"][rows], g["sin"][rows]
        if d is not None and np.ndim(d) == 2:
            cos, sin = cos[:, None, :], sin[:, None, :]
        if not g["tilting"]:
            h = c - x * cos - y * sin
            dh_dth = x * sin - y * cos
        else:
            cp = c / (1 - self.preload)
            cpv, spv = g["cpv"][rows], g["spv"][rows]
            if np.ndim(d) == 2:
                cpv, spv, d = cpv[:, None, :], spv[:, None, :], d[:, :, None]
            else:
                d = np.asarray(d, dtype=float)[:, None]
            # Pad tilt delta (rad x R) about the pivot opens/closes the film linearly.
            h = cp - x * cos - y * sin - (cp - c) * cpv - d * spv
            dh_dth = x * sin - y * cos + (cp - c) * spv - d * cpv
        dh_dt = -vx * cos - vy * sin
        h = np.maximum(h, 1e-3 * c)
        p = -mu * self.length**3 / (2 * h**3) * (omega * dh_dth + 2 * dh_dt)
        return h, np.maximum(p, 0.0)

    @staticmethod
    def _trap(dth, f):
        """Trapezoid rule along the last axis (as numpy.trapezoid)."""
        if f.ndim == 3:
            dth = dth[:, None, :]
        return (dth * (f[..., 1:] + f[..., :-1]) / 2.0).sum(-1)

    def _moments(self, g, rows, x, y, vx, vy, mu, omega, d):
        _, p = self._film(g, rows, x, y, vx, vy, mu, omega, d)
        spv = g["spv"][rows]
        return self._trap(g["dth"][rows], p * (spv[:, None, :] if np.ndim(d) == 2 else spv))

    def _equilibrium_tilts(self, g, x, y, vx, vy, mu, omega) -> list:
        """Tilt of every pad at zero moment about its pivot.

        Tilting the pad open (negative d) unloads it; the moment then vanishes trivially. The physical
        equilibrium is the first sign change of the moment from negative to positive on a 19-point tilt
        grid (+-1.5 c) while the pad carries pressure, refined by Brent's method (xtol 1e-7 c) on every
        pad at once. An unloaded pad floats: the most-closed tilt with no pressure is taken."""
        c = self.clearance
        n = g["th"].shape[0]
        rows = np.arange(n)
        grid = np.linspace(-1.5 * c, 1.5 * c, 19)
        vals = self._moments(g, rows, x, y, vx, vy, mu, omega, np.broadcast_to(grid, (n, grid.size)))
        out, brackets = [], {}
        for k in range(n):
            v = vals[k]
            hit = np.nonzero((v[:-1] < 0.0) & (v[1:] > 0.0))[0]
            if hit.size:
                i = int(hit[0])
                brackets[k] = (grid[i], grid[i + 1], v[i], v[i + 1])
                out.append(None)
            else:
                unloaded = grid[v == 0.0]
                out.append(unloaded.max() if unloaded.size else 0.0)
        if brackets:
            f = lambda ks, ds: self._moments(g, np.array(ks), x, y, vx, vy, mu, omega, np.array(ds))
            for k, root in _brentq_batch(f, brackets, 1e-7 * c).items():
                out[k] = root
        return out

    def force(self, x, y, vx, vy, mu, omega, tilts=None):
        """Fluid force on the journal. ``tilts`` freezes the pad tilts; by
        default each pad is placed in moment equilibrium."""
        g = self._grid()
        n = g["th"].shape[0]
        if not g["tilting"]:
            used = [None]
            d = None
        else:
            used = list(tilts) if tilts is not None else self._equilibrium_tilts(g, x, y, vx, vy, mu, omega)
            d = np.array(used, dtype=float)
        h, p = self._film(g, np.arange(n), x, y, vx, vy, mu, omega, d)
        dth = g["dth"]
        Fx = Fy = 0.0
        fx = -self._trap(dth, p * g["cos"]) * self.R
        fy = -self._trap(dth, p * g["sin"]) * self.R
        for i in range(n):          # pad-by-pad summation order kept
            Fx += fx[i]
            Fy += fy[i]
        self._last_tilts = used
        return Fx, Fy, min(self.clearance, float(h.min()))

    # --------------------------------------------------------------- solve
    def equilibrium(self, W: float, mu: float, omega: float):
        c = self.clearance
        def res(q):
            Fx, Fy, _ = self.force(q[0] * c, q[1] * c, 0, 0, mu, omega)
            return [Fx / W, (Fy - W) / W]
        guess = [0.05, -0.4] if self.kind == "plain_cylindrical" else [0.0, -0.3]
        sol, _, ier, _ = fsolve(res, guess, full_output=True, xtol=1e-9)
        if ier != 1 or np.max(np.abs(res(sol))) > 1e-4:
            for g in ([0.3, -0.6], [0.1, -0.8], [0.0, -0.1], [-0.2, -0.5]):
                sol, _, ier, _ = fsolve(res, g, full_output=True, xtol=1e-9)
                if ier == 1 and np.max(np.abs(res(sol))) < 1e-4:
                    break
        return sol[0] * c, sol[1] * c, ier == 1

    def coefficients(self, W: float, mu: float, omega: float) -> dict:
        """Dynamic coefficients at the static equilibrium. A pure function of the geometry and (W, mu, omega):
        repeated inputs (the same bearing at the same speed, load and oil state in another clearance case,
        casing or run) are served from a bounded in-memory cache with bit-identical values."""
        key = (tuple(getattr(self, f.name) for f in fields(self)), float(W), float(mu), float(omega))
        hit = _COEF_CACHE.get(key)
        if hit is None:
            hit = self._coefficients(W, mu, omega)
            if len(_COEF_CACHE) >= _COEF_CACHE_MAX:
                _COEF_CACHE.pop(next(iter(_COEF_CACHE)))
            _COEF_CACHE[key] = hit
        return dict(hit)

    def _coefficients(self, W: float, mu: float, omega: float) -> dict:
        x0, y0, ok = self.equilibrium(W, mu, omega)
        c = self.clearance
        dq = 1e-4 * c
        dv = 1e-4 * c * omega
        _, _, hmin = self.force(x0, y0, 0, 0, mu, omega)
        static_tilts = list(self._last_tilts)
        def F(x, y, vx, vy, tilts=None):
            fx, fy, _ = self.force(x, y, vx, vy, mu, omega, tilts)
            return np.array([fx, fy])
        Kd = np.zeros((2, 2))
        Cd = np.zeros((2, 2))
        for j, (ex, ey) in enumerate(((1, 0), (0, 1))):
            # Stiffness with pads re-equilibrated (pads follow the journal);
            # damping with pads held at their static tilt (pad-fixed damping).
            Kd[:, j] = -(F(x0 + ex * dq, y0 + ey * dq, 0, 0) - F(x0 - ex * dq, y0 - ey * dq, 0, 0)) / (2 * dq)
            Cd[:, j] = -(F(x0, y0, ex * dv, ey * dv, static_tilts) - F(x0, y0, -ex * dv, -ey * dv, static_tilts)) / (2 * dv)
        if self.pivot_stiffness and self.kind == "tilting_pad":
            # Pivots in series with the film (bearing level: sum of cos^2 over pads = n/2).
            kp = self.pivot_stiffness * self.n_pads / 2
            for i in range(2):
                f = kp / (Kd[i, i] + kp)
                Kd[i, i] *= f
                Cd[i, i] *= f * f
        ecc = math.hypot(x0, y0) / c
        attitude = math.degrees(math.atan2(x0, -y0))
        return {"kxx": Kd[0, 0], "kxy": Kd[0, 1], "kyx": Kd[1, 0], "kyy": Kd[1, 1],
                "cxx": Cd[0, 0], "cxy": Cd[0, 1], "cyx": Cd[1, 0], "cyy": Cd[1, 1],
                "eccentricity": ecc, "attitude_deg": attitude, "h_min_m": hmin, "converged": ok,
                "x0_m": x0, "y0_m": y0}

    def power_loss(self, mu: float, omega: float) -> float:
        """Viscous shear loss (Petroff, full film over the pad arcs)."""
        arc = 2 * math.pi if self.kind == "plain_cylindrical" else self.n_pads * math.radians(self.pad_arc_deg)
        c_eff = self.clearance if self.kind == "plain_cylindrical" else self.clearance / (1 - self.preload) * 0.8
        return mu * (omega * self.R) ** 2 / c_eff * self.R * arc * self.length


def _brentq_batch(f, brackets: dict, xtol: float, rtol: float = 4 * np.finfo(float).eps, maxiter: int = 100) -> dict:
    """Brent's root finder (the algorithm of scipy.optimize.brentq, same steps and tolerances) run on several
    independent brackets at once: ``f(keys, xs)`` evaluates all still-open problems in one vectorised call.
    ``brackets`` = {key: (a, b, f(a), f(b))} with a sign change; returns {key: root}."""
    keys = list(brackets)
    fa_fb = f(keys + keys, [brackets[k][0] for k in keys] + [brackets[k][1] for k in keys])
    st, out = {}, {}
    for i, k in enumerate(keys):
        a, b = brackets[k][:2]
        fpre, fcur = float(fa_fb[i]), float(fa_fb[i + len(keys)])
        if fpre == 0:
            out[k] = a
        elif fcur == 0:
            out[k] = b
        else:
            st[k] = [a, b, 0.0, fpre, fcur, 0.0, 0.0, 0.0]   # xpre, xcur, xblk, fpre, fcur, fblk, spre, scur
    for _ in range(maxiter):
        if not st:
            break
        todo = []
        for k, s in st.items():
            xpre, xcur, xblk, fpre, fcur, fblk, spre, scur = s
            if fpre != 0 and fcur != 0 and (math.copysign(1, fpre) != math.copysign(1, fcur)):
                xblk, fblk = xpre, fpre
                spre = scur = xcur - xpre
            if abs(fblk) < abs(fcur):
                xpre, xcur, xblk = xcur, xblk, xcur
                fpre, fcur, fblk = fcur, fblk, fcur
            delta = (xtol + rtol * abs(xcur)) / 2
            sbis = (xblk - xcur) / 2
            if fcur == 0 or abs(sbis) < delta:
                out[k] = xcur
                continue
            if abs(spre) > delta and abs(fcur) < abs(fpre):
                if xpre == xblk:
                    stry = -fcur * (xcur - xpre) / (fcur - fpre)          # interpolate
                else:
                    dpre = (fpre - fcur) / (xpre - xcur)                   # extrapolate
                    dblk = (fblk - fcur) / (xblk - xcur)
                    stry = -fcur * (fblk * dblk - fpre * dpre) / (dblk * dpre * (fblk - fpre))
                if 2 * abs(stry) < min(abs(spre), 3 * abs(sbis) - delta):
                    spre, scur = scur, stry                                # good short step
                else:
                    spre = scur = sbis                                     # bisect
            else:
                spre = scur = sbis
            xpre, fpre = xcur, fcur
            xcur += scur if abs(scur) > delta else (delta if sbis > 0 else -delta)
            s[:] = [xpre, xcur, xblk, fpre, fcur, fblk, spre, scur]
            todo.append(k)
        for k in list(st):
            if k in out:
                del st[k]
        if todo:
            fv = f(todo, [st[k][1] for k in todo])
            for k, v in zip(todo, fv):
                st[k][4] = float(v)
    for k, s in st.items():      # not converged in maxiter: last iterate (scipy would raise)
        out[k] = s[1]
    return out


def ocvirk_load(mu, omega, R, L, c, ecc):
    """Closed-form short-bearing load capacity (validation reference)."""
    return mu * omega * R * L**3 / (4 * c**2) * ecc / (1 - ecc**2) ** 2 * math.sqrt(math.pi**2 * (1 - ecc**2) + 16 * ecc**2)


_TP_CACHE: dict = {}


def _tp_performance(b: JournalBearing, W: float, omega: float, grade: str, t_supply: float, dT_design: float, profiles: bool = False) -> dict:
    """Tilting-pad bearing: finite-length Reynolds per pad with pad-by-pad THD (bearings.tilting_pad)."""
    from compsuite.bearings import tilting_pad as tp
    key = (tuple(getattr(b, f.name) for f in fields(b)), float(W), float(omega), grade, float(t_supply), float(dT_design))
    hit = _TP_CACHE.get(key)
    if hit is None:
        r = tp.performance(b, W, omega, lambda T: oil_dynamic_viscosity(grade, T), lambda T: (oil_density(T), oil_cp(T)), t_supply, b.carryover,
                           b.pad_thickness)
        if len(_TP_CACHE) >= _COEF_CACHE_MAX:
            _TP_CACHE.pop(next(iter(_TP_CACHE)))
        _TP_CACHE[key] = hit = r
    r = hit
    pads = r["pads"]
    loss = r["power_loss_w"]
    t_mean = r["t_eff_mean_c"]
    rho, cp = oil_density(t_mean), oil_cp(t_mean)
    q_req = r["fresh_flow_m3_s"]
    q_des = loss / (rho * cp * dT_design) if dT_design > 0 else q_req
    q = max(q_req, q_des)
    t_out = t_supply + loss / (rho * cp * q) if q > 0 else t_supply
    hot = max(pads, key=lambda x: x["t_75_75_c"])
    peak = max(pads, key=lambda x: x["t_max_c"])
    U = omega * b.R
    p_unit = W / (b.length * b.diameter)
    mu_hot = hot["viscosity_pa_s"]
    S = mu_hot * (omega / (2 * math.pi)) * b.length * b.diameter / W * (b.R / b.clearance) ** 2
    out = {k: r[k] for k in ("kxx", "kxy", "kyx", "kyy", "cxx", "cxy", "cyx", "cyy", "eccentricity", "attitude_deg", "h_min_m", "converged", "x0_m", "y0_m")}
    out.update({"load_n": W, "unit_load_mpa": p_unit / 1e6, "surface_speed_m_s": U, "viscosity_pa_s": mu_hot, "effective_temperature_c": t_mean,
                "power_loss_kw": loss / 1e3, "oil_flow_l_min": q * 6e4, "oil_flow_required_l_min": q_req * 6e4, "oil_flow_design_l_min": q_des * 6e4,
                "oil_out_c": t_out, "babbitt_temperature_est_c": hot["t_75_75_c"], "babbitt_75_75_c": hot["t_75_75_c"], "babbitt_peak_c": peak["t_max_c"],
                "babbitt_pad": hot["pad"], "sommerfeld": S, "reynolds_number": r["reynolds"], "pads": pads, "model": "thd",
                "pad_clearance_m": r["pad_clearance_m"], "pad_mass_kg": r["pad_mass_kg"], "pad_thickness_m": r["pad_thickness_m"],
                "carryover": b.carryover, "loss_kw": loss / 1e3, "oil_flow_lpm": q * 6e4})
    if profiles:
        out["film_profiles"] = tp.film_profiles(r, b)
    doc = b.__dict__.pop("_doc", None)
    if doc:
        _tp_steps(doc[0], doc[1], b, out, r, omega, grade, t_supply, dT_design, rho, cp)
    return out


def _tp_steps(rec, i, b, o, r, omega, grade, t_s, dT, rho, cp) -> None:
    """Calculation steps of the tilting-pad THD model at the rated (MCS) speed, one bearing (row i)."""
    W, U = o["load_n"], o["surface_speed_m_s"]
    cp_ = o["pad_clearance_m"]
    rec.step("Bearing static load", "W = R_{static}", {}, W, "N", "W", row=i, note="Static bearing reaction of the rotor weight from the shaft model", ui="Load N")
    rec.step("Unit load", r"p = \frac{W}{L\,D}", {"W": (W, "N"), "L": (b.length, "m"), "D": (b.diameter, "m")}, o["unit_load_mpa"], "MPa", "p", row=i,
             ui="Unit load MPa")
    rec.step("Journal surface speed", r"U = \omega\,R", {r"\omega": (omega, "rad/s"), "R": (b.R, "m")}, U, "m/s", "U", row=i, ui="U m/s")
    rec.step("Pad clearance", r"C_p = \frac{C_b}{1 - m}", {"C_b": (b.clearance, "m"), "m": b.preload}, cp_ * 1e6, "µm", "C_p", row=i,
             note=f"{b.n_pads} pads of {b.pad_arc_deg:g}°, pivot at {b.pivot_offset:g} of the arc, load {'between' if b.load_between_pads else 'on'} pads, "
                  f"{b.pivot_type} pivots" + (f", pivot stiffness {b.pivot_stiffness:.3g} N/m" if b.pivot_stiffness else ", rigid pivots"))
    rec.step("Film pressure (finite-length Reynolds, each pad)",
             r"\frac{\partial}{\partial\phi}\Big(\bar h^3\frac{\partial \bar p}{\partial\phi}\Big) + \frac{\partial}{\partial Z}\Big(\bar h^3\frac{\partial \bar p}{\partial Z}\Big)"
             r" = 6\,\frac{\partial \bar h}{\partial\phi} + 12\,\frac{\partial \bar h}{\partial \tau},\quad \bar h = 1 - (m + \bar\xi)\cos\phi - \bar\zeta\sin\phi",
             {r"n_\phi": 31, "n_Z": 9}, 31 * 17, "", "N_{grid}", row=i,
             note="Central differences on the pad (31 x 17 nodes, symmetric half solved); p = 0 on the pad edges; negative pressures set to zero")
    rec.step("Pad tilt equilibrium", r"\int\!\!\int \bar p\,\sin\phi\;d\phi\,dZ = 0", {}, max(p["xi_over_cb"] for p in o["pads"]), "", r"\xi/C_b", row=i,
             note="Each pad turns until its film force passes through the pivot; the static pad load then depends on the journal approach xi alone "
                  "(largest xi/Cb shown)")
    rec.step("Eccentricity ratio", r"\sum_k P_k(\xi_k)\,\mathbf{e}_k + \mathbf{W} = 0,\quad \varepsilon = \frac{\sqrt{x_0^2 + y_0^2}}{C_b}",
             {"W": (W, "N"), "C_b": (b.clearance, "m")}, o["eccentricity"], "", r"\varepsilon", row=i,
             note="Journal position by Newton iteration with every pad at its own effective viscosity", ui="ε")
    hot = next(p for p in o["pads"] if p["pad"] == o["babbitt_pad"])
    k = hot["pad"] - 1
    up = o["pads"][k - 1]
    rec.step("Pad inlet temperature (hot-oil carry-over)", r"T_{in} = T_s + \kappa\,(T_{te,prev} - T_s),\quad \kappa = \frac{\min(\lambda\,Q_{te,prev},\ Q_{le})}{Q_{le}}",
             {"T_s": (t_s, "°C"), r"\lambda": b.carryover, "Q_{te,prev}": (up["q_trailing_l_min"], "L/min"), "Q_{le}": (hot["q_leading_l_min"], "L/min"),
              "T_{te,prev}": (up["t_trailing_c"], "°C")}, hot["t_inlet_c"], "°C", "T_{in}", row=i,
             note=f"Pad {hot['pad']} (the hottest at its RTD), fed by pad {up['pad']}; lambda is the hot-oil carry-over coefficient (Ettles' mixing model)")
    rec.step("Film temperature scale", r"T^* = \frac{\mu\,\omega\,R^2}{\rho\,c_p\,C_p^2}",
             {r"\mu": (hot["viscosity_pa_s"], "Pa·s"), r"\omega": (omega, "rad/s"), "R": (b.R, "m"), r"\rho": (rho, "kg/m³"), "c_p": (cp, "J/(kg K)"),
              "C_p": (cp_, "m")}, hot["t_scale_k"], "K", "T^*", row=i,
             note="The adiabatic film energy equation rho c_p q . grad T = mu U^2/h + h^3 |grad p|^2/(12 mu) scales with T*")
    rec.step("Pad effective temperature and viscosity", r"T_{eff} = T_{in} + T^*\,\bar\Theta_{mean},\quad \log\log(\nu + 0.7) = A - B\,\log T",
             {"T_{in}": (hot["t_inlet_c"], "°C"), "T^*": (hot["t_scale_k"], "K")}, hot["viscosity_pa_s"] * 1e3, "mPa·s", r"\mu", row=i,
             note=f"{grade}; pad {hot['pad']} effective (area-mean) film temperature {hot['t_eff_c']:.1f} °C; iterated with the journal position")
    rec.step("Babbitt temperature at the RTD (75/75)", r"T_{75} = T_{in} + T^*\,\bar\Theta(0.75\,\beta,\ z = 0)",
             {"T_{in}": (hot["t_inlet_c"], "°C"), "T^*": (hot["t_scale_k"], "K")}, o["babbitt_75_75_c"], "°C", "T_{75}", row=i,
             note=f"Pad {hot['pad']}, 75 % of the arc from the leading edge on the axial centre line; adiabatic film (no conduction into pad or journal), "
                  f"babbitt surface = local film temperature", ui=["Babbitt °C (75/75)", "Babbitt °C (est.)"])
    rec.step("Peak babbitt temperature", r"T_{max} = \max_{pads}\big(T_{in} + T^*\,\bar\Theta_{max}\big)", {}, o["babbitt_peak_c"], "°C", "T_{max}", row=i,
             ui="Peak °C")
    rec.step("Minimum film thickness", r"h_{min} = \min_{pads} C_p\,\bar h_{min}", {"C_p": (cp_, "m")}, o["h_min_m"] * 1e6, "µm", "h_{min}", row=i, ui="hmin µm")
    rec.step("Power loss", r"P_f = \sum_{pads}\int\!\!\int\Big(\frac{\mu U^2}{h} + \frac{h^3}{12\mu}|\nabla p|^2\Big)\,dA", {r"\mu": (hot["viscosity_pa_s"], "Pa·s"),
             "U": (U, "m/s")}, o["power_loss_kw"], "kW", "P_f", row=i, note="Viscous dissipation over the pad films (no churning loss between the pads)", ui="Loss kW")
    rec.step("Oil flow required by the pads", r"Q_{req} = \sum_{pads}\big(Q_{le} - \min(\lambda\,Q_{te,prev}, Q_{le})\big)", {r"\lambda": b.carryover},
             o["oil_flow_required_l_min"], "L/min", "Q_{req}", row=i, note="Fresh oil each pad's leading edge draws beyond the hot oil carried over")
    rec.step("Oil flow", r"Q = \max\Big(Q_{req},\ \frac{P_f}{\rho\,c_p\,\Delta T}\Big)", {"P_f": (o["power_loss_kw"] * 1e3, "W"), r"\rho": (rho, "kg/m³"),
             "c_p": (cp, "J/(kg K)"), r"\Delta T": (dT, "K"), "Q_{req}": (o["oil_flow_required_l_min"], "L/min")}, o["oil_flow_l_min"], "L/min", "Q", row=i, ui="Oil L/min")
    rec.step("Oil drain temperature", r"T_{out} = T_s + \frac{P_f}{\rho\,c_p\,Q}", {"T_s": (t_s, "°C"), "P_f": (o["power_loss_kw"] * 1e3, "W"), "Q": (o["oil_flow_l_min"] / 6e4, "m³/s")},
             o["oil_out_c"], "°C", "T_{out}", row=i, ui="Drain °C")
    rec.step("Film Reynolds number", r"Re = \frac{\rho\,U\,C_b}{\mu_{min}}", {r"\rho": (rho, "kg/m³"), "U": (U, "m/s"), "C_b": (b.clearance, "m")},
             o["reynolds_number"], "", "Re", row=i, note="Laminar film assumed; above about 1000 the film becomes turbulent (higher loss, lower temperatures)")
    rec.step("Sommerfeld number", r"S = \frac{\mu\,n\,L\,D}{W}\left(\frac{R}{C_b}\right)^2", {r"\mu": (o["viscosity_pa_s"], "Pa·s"), "n": (omega / (2 * math.pi), "1/s"),
             "L": (b.length, "m"), "D": (b.diameter, "m"), "W": (W, "N"), "R": (b.R, "m"), "C_b": (b.clearance, "m")}, o["sommerfeld"], "", "S", row=i)
    pk = o["pads"][k]
    rec.step("Pad film stiffness (pad frame)", r"k_{\xi\xi} = \frac{\partial P}{\partial \xi},\ k_{\xi\zeta},\ k_{\zeta\xi},\ k_{\zeta\zeta}",
             {r"k_{\xi\zeta}": (pk["k_rz"] / 1e6, "MN/m"), r"k_{\zeta\xi}": (pk["k_tx"] / 1e6, "MN/m"), r"k_{\zeta\zeta}": (pk["k_tz"] / 1e6, "MN/m")},
             pk["k_rr"] / 1e6, "MN/m", r"k_{\xi\xi}", row=i, note=f"Pad {pk['pad']}: central differences of the pad force in xi and zeta = eta + d")
    for kk, nm in (("kxx", "Stiffness kxx"), ("kyy", "Stiffness kyy"), ("kxy", "Stiffness kxy"), ("kyx", "Stiffness kyx")):
        rec.step(nm, r"\mathbf{Z}_{red} = \mathbf{Z} - \mathbf{Z}\,(\mathbf{Z} + \mathbf{K}_p - \Omega^2\mathbf{M}_p)^{-1}\mathbf{Z},\quad K = \Re\sum_k \mathbf{T}_k^T\mathbf{Z}_{red,k}\mathbf{T}_k",
                 {r"\Omega": (omega, "rad/s"), "m_p": (o["pad_mass_kg"], "kg")}, o[kk] / 1e6, "MN/m", "K_{ij}", row=i,
                 note="Pad tilt (and pivot deflection, with a pivot stiffness) eliminated at the synchronous frequency; pad inertia from a steel pad "
                      f"{o['pad_thickness_m'] * 1e3:.0f} mm thick")
    for kk, nm in (("cxx", "Damping cxx"), ("cyy", "Damping cyy")):
        rec.step(nm, r"C = \Im\Big(\sum_k \mathbf{T}_k^T\mathbf{Z}_{red,k}\mathbf{T}_k\Big)/\Omega", {r"\Omega": (omega, "rad/s")}, o[kk] / 1e3, "kN·s/m", "C_{ij}", row=i,
                 note="Synchronously reduced damping (pads free to tilt)")


def bearing_performance(bearing: JournalBearing, W: float, omega: float, grade: str, t_supply: float, dT_design: float, profiles: bool = False) -> dict:
    """Operating point of a journal bearing. Tilting pads: finite-length THD model (bearings.tilting_pad). Plain (fixed geometry):
    short-bearing film, effective temperature from the design oil temperature rise and design oil flow."""
    if bearing.kind == "tilting_pad":
        return _tp_performance(bearing, W, omega, grade, t_supply, dT_design, profiles)
    t_eff = t_supply + 0.8 * dT_design
    for _ in range(6):
        mu = oil_dynamic_viscosity(grade, t_eff)
        loss = bearing.power_loss(mu, omega)
        t_new = t_supply + 0.8 * dT_design
        if abs(t_new - t_eff) < 0.1:
            break
        t_eff = t_new
    coeffs = bearing.coefficients(W, mu, omega)
    rho, cp = oil_density(t_eff), oil_cp(t_eff)
    flow = loss / (rho * cp * dT_design)
    U = omega * bearing.R
    p_unit = W / (bearing.length * bearing.diameter)
    t_babbitt = t_supply + dT_design + 10.0 + 0.25 * U * p_unit / 1e6
    sommerfeld = mu * (omega / (2 * math.pi)) * bearing.length * bearing.diameter / W * (bearing.R / bearing.clearance) ** 2
    doc = bearing.__dict__.pop("_doc", None)  # set by bearing_tables: document the next (rated-speed) evaluation
    if doc:
        _rated_steps(doc[0], doc[1], bearing, W, omega, grade, t_supply, dT_design, t_eff, mu, loss, rho, cp, flow, U, p_unit,
                     t_babbitt, sommerfeld, coeffs)
    return {**coeffs, "load_n": W, "unit_load_mpa": p_unit / 1e6, "surface_speed_m_s": U, "viscosity_pa_s": mu,
            "effective_temperature_c": t_eff, "power_loss_kw": loss / 1e3, "oil_flow_l_min": flow * 60000,
            "babbitt_temperature_est_c": t_babbitt, "sommerfeld": sommerfeld, "model": "short-bearing",
            "oil_out_c": t_supply + dT_design, "loss_kw": loss / 1e3, "oil_flow_lpm": flow * 60000}


def _rated_steps(rec, i, b, W, omega, grade, t_s, dT, t_eff, mu, loss, rho, cp, flow, U, p_unit, t_b, S, k) -> None:
    tp = b.kind != "plain_cylindrical"
    rec.step("Bearing static load", "W = R_{static}", {}, W, "N", "W", row=i, note="Static bearing reaction of the rotor weight from the shaft model", ui="Load N")
    rec.step("Unit load", r"p = \frac{W}{L\,D}", {"W": (W, "N"), "L": (b.length, "m"), "D": (b.diameter, "m")}, p_unit / 1e6, "MPa", "p", row=i, ui="Unit load MPa")
    rec.step("Journal surface speed", r"U = \omega\,R", {r"\omega": (omega, "rad/s"), "R": (b.R, "m")}, U, "m/s", "U", row=i, ui="U m/s")
    rec.step("Effective oil temperature", r"T_{eff} = T_s + 0.8\,\Delta T", {"T_s": (t_s, "°C"), r"\Delta T": (dT, "K")}, t_eff, "°C", "T_{eff}", row=i)
    rec.step("Oil viscosity", r"\log\log(\nu + 0.7) = A - B\,\log T,\quad \mu = \nu\,\rho", {"T_{eff}": (t_eff, "°C")}, mu * 1e3, "mPa·s",
             r"\mu", row=i, note=f"{grade}: line through the 40 °C and 100 °C grade values")
    rec.step("Eccentricity ratio", r"F_x(x_0, y_0) = 0,\quad F_y(x_0, y_0) = W,\quad \varepsilon = \frac{\sqrt{x_0^2 + y_0^2}}{c}",
             {"W": (W, "N"), r"\mu": (mu, "Pa·s"), r"\omega": (omega, "rad/s"), "c": (b.clearance, "m")}, k["eccentricity"], "", r"\varepsilon", row=i,
             note=("Journal position found by Newton iteration on the integrated film force"
                   + ("; each pad turned to zero moment about its pivot at every position" if tp else "")), ui="ε")
    rec.step("Minimum film thickness", r"h_{min} = \min_\theta h(\theta)", {"x_0": (k["x0_m"], "m"), "y_0": (k["y0_m"], "m"), "c": (b.clearance, "m")},
             k["h_min_m"] * 1e6, "µm", "h_{min}", row=i, ui="hmin µm")
    c_eff = b.clearance if not tp else b.clearance / (1 - b.preload) * 0.8
    arc = 2 * math.pi if not tp else b.n_pads * math.radians(b.pad_arc_deg)
    rec.step("Power loss", r"P_f = \frac{\mu\,(\omega R)^2}{c_{eff}}\,R\,\theta_{arc}\,L",
             {r"\mu": (mu, "Pa·s"), r"\omega": (omega, "rad/s"), "R": (b.R, "m"), "c_{eff}": (c_eff, "m"), r"\theta_{arc}": (arc, "rad"),
              "L": (b.length, "m")}, loss / 1e3, "kW", "P_f", row=i, note="Shear loss of a full film over the pad arcs", ui="Loss kW")
    rec.step("Oil flow", r"Q = \frac{P_f}{\rho\,c_p\,\Delta T}", {"P_f": (loss, "W"), r"\rho": (rho, "kg/m³"), "c_p": (cp, "J/(kg K)"),
             r"\Delta T": (dT, "K")}, flow * 60000, "L/min", "Q", row=i, ui="Oil L/min")
    rec.step("Babbitt temperature estimate", r"T_b = T_s + \Delta T + 10 + 0.25\,U\,p", {"T_s": (t_s, "°C"), r"\Delta T": (dT, "K"), "U": (U, "m/s"),
             "p": (p_unit / 1e6, "MPa")}, t_b, "°C", "T_b", row=i, note="Rough screening estimate only", ui="Babbitt °C (est.)")
    rec.step("Sommerfeld number", r"S = \frac{\mu\,n\,L\,D}{W}\left(\frac{R}{c}\right)^2", {r"\mu": (mu, "Pa·s"), "n": (omega / (2 * math.pi), "1/s"),
             "L": (b.length, "m"), "D": (b.diameter, "m"), "W": (W, "N"), "R": (b.R, "m"), "c": (b.clearance, "m")}, S, "", "S", row=i)
    for kk, nm in (("kxx", "Stiffness kxx"), ("kyy", "Stiffness kyy"), ("kxy", "Stiffness kxy"), ("kyx", "Stiffness kyx")):
        rec.step(nm, r"K_{ij} = -\frac{F_i(q_j + \delta) - F_i(q_j - \delta)}{2\,\delta}", {r"\delta": (1e-4 * b.clearance, "m")},
                 k[kk] / 1e6, "MN/m", "K_{ij}", row=i, note="Central difference of the film force about the running position" +
                 ("; pads re-balanced at each shifted position" if tp else ""))
    for kk, nm in (("cxx", "Damping cxx"), ("cyy", "Damping cyy")):
        rec.step(nm, r"C_{ij} = -\frac{F_i(\dot q_j + \dot\delta) - F_i(\dot q_j - \dot\delta)}{2\,\dot\delta}",
                 {r"\dot\delta": (1e-4 * b.clearance * omega, "m/s")}, k[kk] / 1e3, "kN·s/m", "C_{ij}", row=i,
                 note="Central difference in journal velocity" + ("; pads held at their running tilt" if tp else ""))


def size_journal(W: float, shaft_d: float, design) -> JournalBearing:
    D = shaft_d
    n = design.pads
    arc = getattr(design, "pad_arc_deg", None) or 300.0 / n          # 83 % of the circumference covered (60 deg for 5 pads)
    t_pad = getattr(design, "pad_thickness_mm", None)
    return JournalBearing(diameter=D, length=design.length_to_diameter * D, clearance=design.radial_clearance_ratio * D / 2,
                          kind="plain_cylindrical" if design.journal_type == "plain_cylindrical" else "tilting_pad",
                          n_pads=n, pad_arc_deg=arc, preload=design.preload, pivot_offset=design.pivot_offset,
                          pivot_stiffness=getattr(design, "pivot_stiffness_n_m", None), load_between_pads=design.load_between_pads,
                          carryover=getattr(design, "hot_oil_carryover", 0.7), pad_thickness=t_pad / 1e3 if t_pad else None,
                          pivot_type=getattr(design, "pivot_type", "rocker"))


def bearing_tables(bearings: dict[str, tuple[JournalBearing, float]], speeds_rad: np.ndarray, design) -> dict:
    """Speed-dependent coefficients for each bearing: {label: (bearing, static load)}."""
    tilting = any(b.kind == "tilting_pad" for b, _ in bearings.values())
    if tilting:
        b0_ = next(iter(bearings.values()))[0]
        rec = record("bearings", "Tilting-pad THD: finite-length Reynolds per pad (finite differences), pad tilt equilibrium, pad-by-pad energy "
                     "balance with hot-oil carry-over, synchronously reduced K, C", [design, list(speeds_rad)],
                     assumptions=["Laminar, incompressible film; finite-length Reynolds equation solved on each pad; Guembel condition (negative pressures "
                                  "set to zero)",
                                  "Pads pivot freely (no pivot friction); rigid pivots unless a pivot stiffness is given (then in series, per pad, with the "
                                  "pad mass)", f"Pivot type: {b0_.pivot_type}" + (" (flexure rotational stiffness not modelled)" if b0_.pivot_type == "flexure" else ""),
                                  "Each pad at its own effective viscosity: area-mean film temperature from an adiabatic energy balance (heat carried by "
                                  "the oil; no conduction into pads or journal: conservative for the babbitt temperature)",
                                  f"Hot-oil carry-over: a fraction lambda = {b0_.carryover:g} of each pad's trailing-edge flow enters the next pad (Ettles' "
                                  "mixing model); the rest of the leading-edge flow is fresh supply oil",
                                  "Babbitt temperature = film temperature at the pad surface: at the RTD 75 % of the arc from the leading edge on the axial "
                                  "centre line (the 75/75 location) and the peak over the pad",
                                  "Coefficients synchronously reduced (pad tilt eliminated at the running frequency, pad inertia from a steel pad "
                                  "0.15 D thick unless given); no churning loss between the pads; thermal and elastic pad deformation not modelled",
                                  "Oil flow: the larger of the fresh flow the pads draw and the flow for the design oil temperature rise"],
                     references=["Someya (ed.), Journal-Bearing Databook (1989): tilting-pad tables (validation basis)",
                                 "Raimondi & Boyd, ASLE Trans. 1 (1958) finite-bearing tables (solver check)",
                                 "Lund, ASLE Trans. 7 (1964) pad assembly method; Nicholas, Gunter & Allaire, ASLE Trans. 22 (1979)",
                                 "Ettles, ASME J. Lubr. Technol. (1980) hot-oil carry-over",
                                 "Khonsari & Booser, Applied Tribology, 3rd ed. (2017): thermal effects, effective temperature", "Childs, Turbomachinery Rotordynamics (1993)",
                                 "API 670 5th ed.: bearing temperature sensor at the 75/75 location"])
    else:
        rec = record("bearings", "Short-bearing Reynolds with half-Sommerfeld cavitation; finite-difference K, C",
                     [design, list(speeds_rad)],
                     assumptions=["Short-bearing approximation (L/D <= 0.6)", "Isoviscous at an effective temperature",
                                  "Babbitt temperature is a screening estimate only"],
                     references=["Ocvirk (1952) NACA TN 2808", "Childs, Turbomachinery Rotordynamics (1993)"])
    out = {}
    for label, (brg, W) in bearings.items():
        rows = []
        for w in speeds_rad:
            rows.append(bearing_performance(brg, W, float(w), design.oil_grade, design.oil_supply_temperature_c,
                                            design.oil_temperature_rise_c))
        for r in rows:
            if not r["converged"]:
                rec.warn(f"{label}: equilibrium not converged at some speeds")
                break
        brg._doc = (rec, len(out))
        out[label] = {"geometry": {"diameter_mm": brg.diameter * 1e3, "length_mm": brg.length * 1e3,
                                   "radial_clearance_um": brg.clearance * 1e6, "type": brg.kind,
                                   "pads": brg.n_pads if brg.kind != "plain_cylindrical" else None,
                                   "preload": brg.preload if brg.kind != "plain_cylindrical" else None,
                                   **({"pad_arc_deg": brg.pad_arc_deg, "pivot_offset": brg.pivot_offset, "load": "between pads" if brg.load_between_pads else "on pad",
                                       "pivot_type": brg.pivot_type, "carryover": brg.carryover,
                                       "pad_clearance_um": brg.clearance / (1 - brg.preload) * 1e6} if brg.kind == "tilting_pad" else {})},
                      "speeds_rpm": (speeds_rad * 60 / (2 * math.pi)).tolist(), "rows": rows}
    b0 = next(iter(bearings.values()))[0] if bearings else None
    rec.sym(**{"p": ("Film pressure / unit load", "Pa"), r"\mu": ("Oil dynamic viscosity", "Pa·s"), "L": ("Bearing length", "m"), "D": ("Journal diameter", "m"),
               "R": ("Journal radius", "m"), "h": ("Oil film thickness", "m"), r"\theta": ("Angle around the bearing", "rad"),
               r"\omega": ("Shaft angular speed", "rad/s"), "t": ("Time", "s"), "c": ("Radial clearance", "m"), "x": ("Journal horizontal position", "m"),
               "y": ("Journal vertical position", "m"), "W": ("Static bearing load", "N"), "R_{static}": ("Static reaction from the shaft model", "N"),
               "U": ("Journal surface speed", "m/s"), "T_s": ("Oil supply temperature", "°C"), r"\Delta T": ("Design oil temperature rise", "K"),
               "T_{eff}": ("Effective film temperature", "°C"), r"\nu": ("Oil kinematic viscosity", "cSt"), "A": ("Oil grade constant", "-"),
               "B": ("Oil grade slope", "-"), "T": ("Absolute oil temperature", "K"), r"\rho": ("Oil density", "kg/m³"),
               "F_x": ("Horizontal film force", "N"), "F_y": ("Vertical film force", "N"), "x_0": ("Running horizontal journal position", "m"),
               "y_0": ("Running vertical journal position", "m"), r"\varepsilon": ("Eccentricity ratio", "-"), "h_{min}": ("Minimum film thickness", "m"),
               "P_f": ("Bearing friction power loss", "W"), "c_{eff}": ("Effective film thickness for shear", "m"), r"\theta_{arc}": ("Total wetted arc", "rad"),
               "Q": ("Oil flow", "m³/s"), "c_p": ("Oil specific heat", "J/(kg K)"), "T_b": ("Estimated babbitt temperature", "°C"),
               "S": ("Sommerfeld number", "-"), "n": ("Shaft speed", "1/s"), "K_{ij}": ("Stiffness coefficient", "N/m"),
               "C_{ij}": ("Damping coefficient", "N·s/m"), "F_i": ("Film force component", "N"), "q_j": ("Journal displacement", "m"),
               r"\dot q_j": ("Journal velocity", "m/s"), r"\delta": ("Displacement step", "m"), r"\dot\delta": ("Velocity step", "m/s"),
               "n_\\theta": ("Grid points around one pad", "-"), "N_s": ("Number of speeds in the table", "-"),
               "N_{pts}": ("Speed points over all bearings", "-"), "C_b": ("Assembled (bearing) radial clearance", "m"),
               "C_p": ("Pad (machined) radial clearance", "m"), "m": ("Preload 1 - C_b/C_p", "-"), r"\phi": ("Angle from the pivot", "rad"),
               "Z": ("Axial coordinate / R", "-"), r"\bar p": ("Dimensionless pressure p C_p^2/(mu omega R^2)", "-"),
               r"\bar h": ("Dimensionless film h/C_p", "-"), r"\tau": ("Dimensionless time omega t", "-"),
               r"\bar\xi": ("Journal approach to the pivot / C_p", "-"), r"\bar\zeta": ("Tangential journal motion plus pad tilt / C_p", "-"),
               r"k_{\xi\zeta}": ("Pad radial force per tangential motion", "N/m"),
               r"k_{\zeta\xi}": ("Pad tangential force per radial approach", "N/m"), r"k_{\zeta\zeta}": ("Pad tangential film stiffness", "N/m"),
               r"\xi/C_b": ("Journal approach to the pivot / C_b", "-"), "P_k": ("Load carried by pad k", "N"), r"\mathbf{e}_k": ("Unit vector to pivot k", "-"),
               "T_{in}": ("Pad inlet oil temperature", "°C"), r"\kappa": ("Fraction of hot oil in the pad inlet flow", "-"),
               r"\lambda": ("Hot-oil carry-over coefficient", "-"), "Q_{te,prev}": ("Trailing-edge flow of the pad upstream", "m³/s"),
               "Q_{le}": ("Leading-edge flow of the pad", "m³/s"), "T_{te,prev}": ("Trailing-edge temperature of the pad upstream", "°C"),
               "T^*": ("Film temperature scale", "K"), r"\bar\Theta": ("Dimensionless film temperature rise", "-"),
               r"\bar\Theta_{mean}": ("Area-mean dimensionless temperature rise of the pad", "-"), r"\bar\Theta_{max}": ("Peak dimensionless temperature rise", "-"),
               "T_{75}": ("Babbitt temperature at the 75/75 RTD", "°C"), "T_{max}": ("Peak babbitt temperature", "°C"), r"\beta": ("Pad arc", "rad"),
               "Q_{req}": ("Fresh oil the pads draw", "m³/s"), "T_{out}": ("Oil drain temperature", "°C"), "Re": ("Film Reynolds number", "-"),
               r"\mu_{min}": ("Lowest pad viscosity", "Pa·s"), r"k_{\xi\xi}": ("Pad radial film stiffness", "N/m"),
               r"\mathbf{Z}": ("Pad film impedance K + i Omega C (pad frame)", "N/m"), r"\mathbf{K}_p": ("Pivot stiffness matrix", "N/m"),
               r"\mathbf{M}_p": ("Pad mass / tilt inertia matrix", "kg"), r"\Omega": ("Excitation frequency (synchronous)", "rad/s"),
               r"\mathbf{T}_k": ("Rotation pad k frame -> x, y", "-"), "m_p": ("Pad mass", "kg"), "N_{grid}": ("Grid nodes per pad", "-"),
               r"n_\phi": ("Nodes along the arc", "-"), "n_Z": ("Nodes over the half length", "-")})
    if tilting and out:
        n_ok = sum(r["converged"] for b in out.values() for r in b["rows"])
        rec.step("Converged speed points", r"|\Delta T_{eff}| < 0.02\ \mathrm{K},\ \max(|F_x|, |F_y - W|)/W < 10^{-6}", {"N_{pts}": len(speeds_rad) * len(out)}, n_ok, "", "",
                 note="Journal position and pad temperatures iterated together at each speed and bearing")
    if b0 is not None and b0.kind != "tilting_pad":
        n_th = b0.n_theta if b0.kind == "plain_cylindrical" else max(41, b0.n_theta // 4)
        rec.step("Film pressure (short-bearing Reynolds)",
                 r"p(\theta) = -\frac{\mu\,L^3}{2\,h^3}\left(\omega\,\frac{\partial h}{\partial \theta} + 2\,\frac{\partial h}{\partial t}\right),\quad"
                 r" h = c - x\cos\theta - y\sin\theta",
                 {r"n_\theta": n_th, "N_s": len(speeds_rad)}, n_th, "", r"n_\theta",
                 note="Negative pressures set to zero (film breaks up); force from the pressure summed with the trapezoid rule over each pad")
        n_ok = sum(r["converged"] for b in out.values() for r in b["rows"])
        rec.step("Converged speed points", r"\max\left(|F_x|, |F_y - W|\right) / W < 10^{-4}", {"N_{pts}": len(speeds_rad) * len(out)}, n_ok, "", "",
                 note="Journal position solved at each speed and bearing by Newton iteration (step tolerance 1e-9 of the clearance)")
    return {"bearings": out, "trace": rec}
