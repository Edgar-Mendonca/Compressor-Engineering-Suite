"""Tilting-pad thrust bearing: film thickness, pressure and temperature of each face, load capacity and margin, power loss
and oil flow (double-acting bearing: active face, inactive face and the axial float between them).

Pad film (sector pad, inner radius r_i, outer radius r_o, arc beta, pivot on a radial line at gamma beta from the leading
edge and at the mean radius): the pad pitches about the radial line through its pivot,

    h(r, theta) = h_p + a r sin(theta_p - theta),

h_p the film at the pivot line. Roll is not modelled (the radial pivot position is taken at the pad's radial centre of
pressure). With r' = r/r_o, h' = h/h_p, p' = p h_p^2/(mu omega r_o^2) the Reynolds equation in polar coordinates,

    1/r' d/dr'(r' h'^3 dp'/dr') + 1/r'^2 d/dtheta(h'^3 dp'/dtheta) = 6 dh'/dtheta,

is solved by finite differences (p = 0 on the pad edges). Zero moment about the pivot line fixes the pitch K = a r_o/h_p,
independent of the load and of the viscosity, so one solution per pad geometry gives the dimensionless load w', and

    W_face = n mu omega r_o^4 w' / h_p^2          (n pads per face)

sets h_p for a load. The film temperature follows from the adiabatic energy equation (heat carried by the oil) marched
from the leading edge with scale T* = mu omega r_o^2/(rho c_p h_p^2) = W_face/(n rho c_p r_o^2 w'), so the temperature
rise of a face depends on its load, not on the viscosity. The pad inlet mixes supply oil with the hot oil carried from the
pad upstream (carry-over coefficient lambda, as for the journal pads). The pad's effective viscosity is taken at its
area-mean film temperature.

Load capacity (the 'ultimate' rating of the face): the load at which the minimum film reaches the film limit or the babbitt
temperature at the 75/75 RTD (75 % of the arc from the leading edge, 75 % of the radial width from the bore) reaches the
temperature limit, whichever is lower.

References: Khonsari & Booser, Applied Tribology, 3rd ed. (2017): pivoted-pad thrust bearings and
thermal effects; Raimondi & Boyd, Trans. ASME 77 (1955) sector-pad solutions; Ettles, ASLE Trans. (1976) pad
temperatures; API 617 8th ed. (bearings clause): thrust bearings selected for at most 50 % of the ultimate load rating;
API 670 5th ed.: thrust pad temperature sensors at the 75/75 location.
"""

from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
from scipy import sparse
from scipy.optimize import brentq
from scipy.sparse.linalg import spsolve

N_R, N_TH = 13, 25
RTD_ARC, RTD_RAD = 0.75, 0.75


class ThrustPadFD:
    def __init__(self, ri_ro: float, beta: float, gamma: float, n_r: int = N_R, n_th: int = N_TH):
        self.r = np.linspace(ri_ro, 1.0, n_r)
        self.th = np.linspace(0.0, beta, n_th)
        self.dr, self.dth = self.r[1] - self.r[0], self.th[1] - self.th[0]
        self.beta, self.th_p = beta, gamma * beta
        self.R, self.TH = np.meshgrid(self.r, self.th, indexing="ij")      # (n_r, n_th)

    def film(self, K: float) -> np.ndarray:
        return 1.0 + K * self.R * np.sin(self.th_p - self.TH)

    def pressure(self, K: float) -> np.ndarray:
        nr, nt = self.r.size, self.th.size
        r, dr, dt = self.r, self.dr, self.dth
        h = lambda rr, tt: 1.0 + K * rr * np.sin(self.th_p - tt)
        ni, nj = nr - 2, nt - 2
        idx = lambda i, j: (i - 1) * nj + (j - 1)
        rows, cols, vals = [], [], []
        rhs = np.zeros(ni * nj)
        for i in range(1, nr - 1):
            ri = r[i]
            for j in range(1, nt - 1):
                tj = self.th[j]
                rp, rm = ri + dr / 2, ri - dr / 2
                aE = rp * h(rp, tj) ** 3 / (ri * dr**2)
                aW = rm * h(rm, tj) ** 3 / (ri * dr**2)
                aN = h(ri, tj + dt / 2) ** 3 / (ri**2 * dt**2)
                aS = h(ri, tj - dt / 2) ** 3 / (ri**2 * dt**2)
                k = idx(i, j)
                rows.append(k)
                cols.append(k)
                vals.append(-(aE + aW + aN + aS))
                for (ii, jj, a) in ((i + 1, j, aE), (i - 1, j, aW), (i, j + 1, aN), (i, j - 1, aS)):
                    if 1 <= ii <= nr - 2 and 1 <= jj <= nt - 2:
                        rows.append(k)
                        cols.append(idx(ii, jj))
                        vals.append(a)
                rhs[k] = 6.0 * (-K * ri * math.cos(self.th_p - tj))       # 6 dh'/dtheta
        A = sparse.csr_matrix((vals, (rows, cols)), shape=(ni * nj, ni * nj))
        p = np.zeros((nr, nt))
        p[1:-1, 1:-1] = spsolve(A, rhs).reshape(ni, nj)
        return np.maximum(p, 0.0)

    def _int(self, f):
        return float(np.trapezoid(np.trapezoid(f * self.R, self.th, axis=1), self.r))

    def moment(self, K: float) -> float:
        p = self.pressure(K)
        return self._int(p * self.R * np.sin(self.TH - self.th_p))

    def state(self, K: float) -> dict:
        p = self.pressure(K)
        h = self.film(K)
        dpr = np.gradient(p, self.r, axis=0)
        dpt = np.gradient(p, self.th, axis=1)
        diss = self.R**2 / h + h**3 / 12.0 * (dpr**2 + (dpt / self.R) ** 2)
        qt = self.R * h / 2.0 - h**3 / (12.0 * self.R) * dpt          # circumferential flow per unit radial length / (omega r_o h_p)
        qr = -h**3 / 12.0 * dpr
        Q = np.trapezoid(qt, self.r, axis=0)                           # through a radial line / (omega r_o^2 h_p)
        th = self._temperature(qt, qr, diss)
        i75 = RTD_RAD * (self.r.size - 1)
        j75 = RTD_ARC * (self.th.size - 1)
        th75 = _bilinear(th, i75, j75)
        q_te = np.maximum(qt[:, -1], 1e-12)
        thte = float(np.trapezoid(q_te * th[:, -1], self.r) / np.trapezoid(q_te, self.r))
        area = self.beta * (1 - self.r[0] ** 2) / 2
        return {"w": self._int(p), "hmin": float(h.min()), "pmax": float(p.max()), "diss": self._int(diss), "q_le": float(Q[0]), "q_te": float(Q[-1]),
                "th75": float(th75), "thmax": float(th.max()), "thte": thte, "thmean": self._int(th) / area, "p": p, "h": h, "theta": th}

    def _temperature(self, qt, qr, diss):
        """q . grad(theta) = Phi': (q_r d/dr + q_t/r d/dtheta) theta = Phi', marched in theta, upwind in r (implicit)."""
        nr, nt = qt.shape
        th = np.zeros((nr, nt))
        r, dr, dt = self.r, self.dr, self.dth
        for j in range(nt - 1):
            qa = np.maximum(0.5 * (qt[:, j] + qt[:, j + 1]), 1e-3) / r
            qra = 0.5 * (qr[:, j] + qr[:, j + 1])
            src = 0.5 * (diss[:, j] + diss[:, j + 1])
            A = np.diag(qa / dt)
            b = qa / dt * th[:, j] + src
            for i in range(nr):
                if qra[i] > 0 and i > 0:
                    A[i, i] += qra[i] / dr
                    A[i, i - 1] -= qra[i] / dr
                elif qra[i] < 0 and i < nr - 1:
                    A[i, i] -= qra[i] / dr
                    A[i, i + 1] += qra[i] / dr
            th[:, j + 1] = np.linalg.solve(A, b)
        return th


def _bilinear(f, x, y):
    i, j = int(math.floor(x)), int(math.floor(y))
    i1, j1 = min(i + 1, f.shape[0] - 1), min(j + 1, f.shape[1] - 1)
    a, b = x - i, y - j
    return (1 - a) * (1 - b) * f[i, j] + a * (1 - b) * f[i1, j] + (1 - a) * b * f[i, j1] + a * b * f[i1, j1]


@lru_cache(maxsize=32)
def pad_solution(ri_ro: float, beta: float, gamma: float) -> dict:
    """Pitch equilibrium and the dimensionless characteristics of one thrust pad geometry."""
    fd = ThrustPadFD(ri_ro, beta, gamma)
    k_max = 0.97 / max(math.sin(beta - fd.th_p), 1e-6)
    ks = np.geomspace(1e-3 * k_max, 0.995 * k_max, 30)
    ms = np.array([fd.moment(k) for k in ks])
    sign = np.nonzero(np.sign(ms[:-1]) != np.sign(ms[1:]))[0]
    if sign.size:
        K = brentq(fd.moment, ks[sign[0]], ks[sign[0] + 1], xtol=1e-10)
        eq = True
    else:
        # No pitch equilibrium in isoviscous theory (centre pivot of a flat pad): the pad would run at its limit pitch;
        # take the pitch with the smallest moment (conservative load capacity, flagged).
        K = float(ks[int(np.argmin(np.abs(ms)))])
        eq = False
    st = fd.state(K)
    st.update({"K": K, "equilibrium": eq, "_fd": fd})
    return st


def face(n: int, ro: float, ri: float, beta: float, gamma: float, W: float, omega: float, visc, rho_cp, t_supply: float,
         carryover: float, h_p: float | None = None) -> dict:
    """One face under load W (N), or (h_p given) at the pivot film h_p (load follows). Temperatures from the supply."""
    s = pad_solution(round(ri / ro, 9), round(beta, 9), round(gamma, 9))
    w, Qle, Qte = s["w"], s["q_le"], s["q_te"]
    v0, rc0 = visc, rho_cp
    visc = lambda t: v0(min(max(t, -20.0), 250.0))          # property lines kept inside their range while iterating
    rho_cp = lambda t: rc0(min(max(t, -20.0), 250.0))
    kap = min(carryover * Qte, Qle) / Qle if Qle > 0 else 0.0
    T = t_supply + 10.0
    for _ in range(60):
        mu = visc(T)
        rho, cp = rho_cp(T)
        hp = h_p if h_p is not None else math.sqrt(n * mu * omega * ro**4 * w / max(W, 1e-9))
        Wf = n * mu * omega * ro**4 * w / hp**2
        Ts = mu * omega * ro**2 / (rho * cp * hp**2)
        t_in = t_supply + kap / (1 - kap) * Ts * s["thte"] if kap < 1 else t_supply + Ts * s["thte"]
        T_new = t_in + Ts * s["thmean"]
        if abs(T_new - T) < 1e-3:
            T = T_new
            break
        T = 0.5 * (T + T_new)
    mu = visc(T)
    rho, cp = rho_cp(T)
    hp = h_p if h_p is not None else math.sqrt(n * mu * omega * ro**4 * w / max(W, 1e-9))
    Wf = n * mu * omega * ro**4 * w / hp**2
    Ts = mu * omega * ro**2 / (rho * cp * hp**2)
    t_in = t_supply + kap / (1 - kap) * Ts * s["thte"] if kap < 1 else t_supply + Ts * s["thte"]
    loss = n * mu * omega**2 * ro**4 / hp * s["diss"]
    q_le = n * omega * ro**2 * hp * Qle
    q_te = n * omega * ro**2 * hp * Qte
    fresh = q_le * (1 - kap)
    return {"load_n": Wf, "h_pivot_m": hp, "h_min_m": hp * s["hmin"], "t_inlet_c": t_in, "t_eff_c": T, "viscosity_pa_s": mu,
            "t_75_75_c": t_in + Ts * s["th75"], "t_max_c": t_in + Ts * s["thmax"], "t_trailing_c": t_in + Ts * s["thte"], "t_scale_k": Ts,
            "p_max_mpa": s["pmax"] * mu * omega * ro**2 / hp**2 / 1e6, "loss_w": loss, "q_leading_m3_s": q_le, "q_trailing_m3_s": q_te,
            "fresh_m3_s": fresh, "kappa": kap, "unit_load_mpa": Wf / (n * beta / 2 * (ro**2 - ri**2)) / 1e6}


def capacity(n, ro, ri, beta, gamma, omega, visc, rho_cp, t_supply, carryover, h_lim, t_lim) -> dict:
    """Load at the film limit and at the babbitt temperature limit (75/75) of one face."""
    f = lambda W: face(n, ro, ri, beta, gamma, W, omega, visc, rho_cp, t_supply, carryover)
    area = n * beta / 2 * (ro**2 - ri**2)
    def solve(g, lo=1e3 * area, hi=60e6 * area):
        try:
            if g(lo) * g(hi) > 0:
                return float("inf") if g(hi) > 0 else 0.0
            return brentq(g, lo, hi, rtol=1e-6)
        except (ValueError, ZeroDivisionError):
            return float("nan")
    w_film = solve(lambda W: f(W)["h_min_m"] - h_lim)
    w_temp = solve(lambda W: t_lim - f(W)["t_75_75_c"])
    return {"film_limited_n": w_film, "temperature_limited_n": w_temp, "capacity_n": min(w_film, w_temp),
            "governs": "minimum film" if w_film <= w_temp else "babbitt temperature"}


def double_acting(F: float, faces: tuple[dict, dict], omega: float, visc, rho_cp, t_supply: float, carryover: float, float_m: float) -> dict:
    """Net thrust F (N) on the loaded face (faces[0]) against the other face across the axial float: the pivot films add up to the
    float, h_0 + h_1 = s, and W_0 - W_1 = F."""
    a, b = faces
    def run(h0):
        fa = face(a["n"], a["ro"], a["ri"], a["beta"], a["gamma"], 0.0, omega, visc, rho_cp, t_supply, carryover, h_p=h0)
        fb = face(b["n"], b["ro"], b["ri"], b["beta"], b["gamma"], 0.0, omega, visc, rho_cp, t_supply, carryover, h_p=float_m - h0)
        return fa, fb
    g = lambda h0: run(h0)[0]["load_n"] - run(h0)[1]["load_n"] - F
    lo, hi = 1e-4 * float_m, float_m * (1 - 1e-4)
    try:
        h0 = brentq(g, lo, hi, xtol=1e-12) if g(lo) > 0 > g(hi) else (lo if g(lo) <= 0 else hi)
    except ValueError:
        h0 = 0.5 * float_m
    fa, fb = run(h0)
    return {"loaded": fa, "other": fb}


def loss_estimate(load_n: float, collar_d: float, inner_d: float, omega: float, mu: float, n_pads: int = 8, coverage: float = 0.8,
                  gamma: float = 0.6) -> float:
    """Loss of the loaded face (W) at a constant viscosity: the film model in place of a fixed-film Couette estimate
    (same arguments as auxiliary.lube.thrust_bearing_loss, the lube fallback)."""
    beta = coverage * 2 * math.pi / n_pads
    f = face(n_pads, collar_d / 2, inner_d / 2, beta, gamma, max(load_n, 1.0), omega, lambda t: mu, lambda t: (860.0, 2000.0), 50.0, 0.0)
    return f["loss_w"]


RATIOS = (1.3, 1.45, 1.6, 1.75)      # outer / inner radius tried when sizing, then square pads


def size_outer(design, criteria, omega: float, ri: float, load_n: float) -> tuple[float, str]:
    """Smallest outer radius (m) of the thrust pads whose film capacity carries the design load within the allowed load fraction
    (API 617: at most 50 % of the ultimate capacity), from ro/ri = 1.3 up to square pads (radial width = arc length at the mean
    radius); square pads when none does. A larger bearing than needed only adds loss."""
    from compsuite.bearings.journal import oil_cp, oil_density, oil_dynamic_viscosity
    n = int(getattr(design, "thrust_pads", 8) or 8)
    beta = (getattr(design, "thrust_pad_coverage", 0.8) or 0.8) * 2 * math.pi / max(n, 3)
    gam = getattr(design, "thrust_pivot_offset", 0.6)
    lam = getattr(design, "hot_oil_carryover", 0.7)
    sq = (1 + beta / 2) / (1 - beta / 2)
    grade, t_s = design.oil_grade, design.oil_supply_temperature_c
    visc = lambda t: oil_dynamic_viscosity(grade, t)
    rc = lambda t: (oil_density(t), oil_cp(t))
    h_lim = criteria.thrust_min_film_um * 1e-6
    t_lim = criteria.thrust_max_babbitt_c or criteria.bearing_max_babbitt_c
    frac = criteria.thrust_load_fraction_max
    for k in [x for x in RATIOS if x < sq]:
        cap = capacity(n, k * ri, ri, beta, gam, omega, visc, rc, t_s, lam, h_lim, t_lim)["capacity_n"]
        if math.isfinite(cap) and load_n <= frac * cap:
            return k * ri, f"sized: ro/ri = {k:g}, the smallest of {', '.join(f'{x:g}' for x in RATIOS)} carrying the design load at <= {frac:g} of the film capacity"
    return sq * ri, f"sized: square pads, ro/ri = {sq:.2f}"


def thrust_bearing(th: dict, journal_d: float, design, criteria, omega: float, load_active_n: float, load_reverse_n: float, rec=None) -> dict:
    """Both faces of the tilting-pad thrust bearing at MCS: film, temperatures, capacity and margins for the normal (active face) and
    the reverse / surge (inactive face) load, loss and oil flow for the lube system."""
    from compsuite.bearings.journal import oil_cp, oil_density, oil_dynamic_viscosity
    grade, t_s = design.oil_grade, design.oil_supply_temperature_c
    visc = lambda t: oil_dynamic_viscosity(grade, t)
    rc = lambda t: (oil_density(t), oil_cp(t))
    n_a = int(getattr(design, "thrust_pads", 8) or 8)
    n_i = int(getattr(design, "thrust_inactive_pads", None) or n_a)
    cov = getattr(design, "thrust_pad_coverage", 0.8)
    gam = getattr(design, "thrust_pivot_offset", 0.6)
    lam = getattr(design, "hot_oil_carryover", 0.7)
    s_float = getattr(design, "thrust_axial_float_mm", 0.35) / 1e3
    do_st, di_st = getattr(design, "thrust_outer_diameter_mm", None), getattr(design, "thrust_inner_diameter_mm", None)
    ro = (do_st / 1e3 if do_st else th["collar_diameter_m"]) / 2
    ri = (di_st / 1e3 if di_st else 1.1 * journal_d) / 2
    src = {"outer": "stated" if do_st else th.get("collar_source") or "the rotor's thrust collar",
           "inner": "stated" if di_st else "1.1 x journal diameter"}
    if ri >= 0.95 * ro:
        ri = 0.6 * ro
        src["inner"] = "0.6 x outer (the stated or estimated bore left no pad width)"
    fa = {"n": n_a, "ro": ro, "ri": ri, "beta": cov * 2 * math.pi / n_a, "gamma": gam}
    fi = {"n": n_i, "ro": ro, "ri": ri, "beta": cov * 2 * math.pi / n_i, "gamma": gam}
    h_lim = criteria.thrust_min_film_um * 1e-6
    t_lim = criteria.thrust_max_babbitt_c or criteria.bearing_max_babbitt_c
    sol_a = pad_solution(round(ri / ro, 9), round(fa["beta"], 9), round(gam, 9))
    out = {"geometry": {"pads_active": n_a, "pads_inactive": n_i, "outer_diameter_mm": 2 * ro * 1e3, "inner_diameter_mm": 2 * ri * 1e3,
                        "pad_arc_deg": math.degrees(fa["beta"]), "pivot_offset": gam, "axial_float_mm": s_float * 1e3, "coverage": cov,
                        "pad_area_m2": n_a * fa["beta"] / 2 * (ro**2 - ri**2), "sources": src, "pitch_equilibrium": bool(sol_a["equilibrium"]),
                        "pitch_K": sol_a["K"]},
           "limits": {"min_film_um": h_lim * 1e6, "babbitt_c": t_lim, "load_fraction_max": criteria.thrust_load_fraction_max}}
    rows = []
    for key, F, faces, label in (("active", load_active_n, (fa, fi), "Normal thrust on the active face"),
                                 ("reverse", load_reverse_n, (fi, fa), "Reverse (surge / start-up) thrust on the inactive face")):
        cap = capacity(faces[0]["n"], ro, ri, faces[0]["beta"], gam, omega, visc, rc, t_s, lam, h_lim, t_lim)
        if F > 0:
            d = double_acting(F, faces, omega, visc, rc, t_s, lam, s_float)
            L, O = d["loaded"], d["other"]
        else:
            L = O = None
        loss = (L["loss_w"] + O["loss_w"]) if L else None
        r = {"case": key, "label": label, "load_kn": F / 1e3, "capacity_kn": cap["capacity_n"] / 1e3, "film_limited_kn": cap["film_limited_n"] / 1e3,
             "temperature_limited_kn": cap["temperature_limited_n"] / 1e3, "governs": cap["governs"],
             "load_fraction": F / cap["capacity_n"] if cap["capacity_n"] and math.isfinite(cap["capacity_n"]) else None,
             "margin": cap["capacity_n"] / F if F > 0 else None}
        if L:
            r.update({"h_min_um": L["h_min_m"] * 1e6, "h_pivot_um": L["h_pivot_m"] * 1e6, "babbitt_75_75_c": L["t_75_75_c"], "babbitt_peak_c": L["t_max_c"],
                      "t_inlet_c": L["t_inlet_c"], "t_eff_c": L["t_eff_c"], "unit_load_mpa": L["unit_load_mpa"], "p_max_mpa": L["p_max_mpa"],
                      "loss_kw": loss / 1e3, "loss_loaded_kw": L["loss_w"] / 1e3, "loss_other_kw": O["loss_w"] / 1e3,
                      "other_h_min_um": O["h_min_m"] * 1e6, "other_load_kn": O["load_n"] / 1e3, "fresh_l_min": L["fresh_m3_s"] * 6e4,
                      "t_scale_k": L["t_scale_k"], "kappa": L["kappa"], "viscosity_pa_s": L["viscosity_pa_s"]})
        rows.append(r)
    out["active"], out["reverse"] = rows
    a = out["active"]
    rho, cp = oil_density(t_s + 10), oil_cp(t_s + 10)
    loss = (a.get("loss_kw") or 0.0) * 1e3
    q_req = (a.get("fresh_l_min") or 0.0) / 6e4
    q_des = loss / (rho * cp * design.oil_temperature_rise_c) if design.oil_temperature_rise_c > 0 else q_req
    q = max(q_req, q_des)
    out.update({"loss_kw": loss / 1e3, "oil_flow_lpm": q * 6e4, "oil_flow_required_lpm": q_req * 6e4, "oil_flow_design_lpm": q_des * 6e4,
                "oil_out_c": t_s + loss / (rho * cp * q) if q > 0 else t_s})
    # film along the loaded pad at 75 % of the radial width (plot)
    if a.get("h_pivot_um"):
        fd = sol_a["_fd"]
        i75 = int(round(RTD_RAD * (fd.r.size - 1)))
        hp = a["h_pivot_um"]
        ps = a["viscosity_pa_s"] * omega * ro**2 / (hp * 1e-6) ** 2 / 1e6
        out["profile"] = {"angle_deg": np.degrees(fd.th).tolist(), "h_um": (sol_a["h"][i75] * hp).tolist(), "p_mpa": (sol_a["p"][i75] * ps).tolist(),
                          "t_c": (a["t_inlet_c"] + a["t_scale_k"] * sol_a["theta"][i75]).tolist(), "radius_mm": float(fd.r[i75] * ro * 1e3)}
    out["_doc"] = lambda r_: _steps(r_, out, design, omega, ro, ri, fa, sol_a, s_float, t_s, rho, cp)
    if rec is not None:
        out.pop("_doc")(rec)
    return out


def _steps(rec, o, design, omega, ro, ri, fa, s, s_float, t_s, rho, cp) -> None:
    a, r = o["active"], o["reverse"]
    g = o["geometry"]
    rec.sym(**{"r_o": ("Thrust pad outer radius", "m"), "r_i": ("Thrust pad inner radius", "m"), r"\beta_t": ("Thrust pad arc", "rad"),
               r"\gamma": ("Pivot position, fraction of the arc", "-"), "n_t": ("Pads on the face", "-"), "K_t": ("Pad pitch a r_o / h_p", "-"),
               "h_p": ("Film at the pivot line", "m"), "w'": ("Dimensionless pad load", "-"), "W_f": ("Load on the face", "N"),
               "T^*_t": ("Thrust film temperature scale", "K"), "h_{min,t}": ("Thrust minimum film", "m"), "s_f": ("Axial float", "m"),
               "T_{75,t}": ("Thrust pad babbitt temperature at the 75/75 RTD", "°C"), "W_{cap}": ("Thrust face load capacity", "N"),
               "P_t": ("Thrust bearing loss, both faces", "W"), "Q_t": ("Thrust bearing oil flow", "m³/s"),
               "c_{cov}": ("Pad coverage: pad arcs over the full circle", "-"), "h_{lim}": ("Minimum film limit", "m"),
               "T_{lim}": ("Babbitt temperature limit", "°C"), r"\mu": ("Oil dynamic viscosity", "Pa·s"), r"\omega": ("Shaft speed", "rad/s"),
               r"\rho": ("Oil density", "kg/m³"), "c_p": ("Oil specific heat", "J/(kg K)"), "T_{in}": ("Pad inlet oil temperature", "°C"),
               r"\Delta T": ("Design oil temperature rise", "K"), "Q_{req}": ("Fresh oil the loaded face draws", "m³/s")})
    rec.step("Thrust pad geometry", r"\beta_t = c_{cov}\,\frac{2\pi}{n_t}", {"n_t": g["pads_active"], "c_{cov}": g["coverage"], "r_o": (ro, "m"), "r_i": (ri, "m")},
             g["pad_arc_deg"], "°", r"\beta_t", note=f"Outer diameter: {g['sources']['outer']}; inner: {g['sources']['inner']}; pivot at {g['pivot_offset']:g} of the arc")
    rec.step("Pad pitch equilibrium", r"\int\!\!\int p'\,r'\sin(\theta - \theta_p)\,r'\,dr'\,d\theta = 0,\quad \bar h = 1 + K_t\,r'\sin(\theta_p - \theta)",
             {r"\gamma": g["pivot_offset"]}, s["K"], "", "K_t",
             note="Finite-difference Reynolds equation in polar coordinates on the pad (13 x 25 nodes)" +
                  ("" if s["equilibrium"] else "; no pitch equilibrium (centre pivot of a flat pad in isoviscous theory): smallest-moment pitch taken, "
                   "load capacity conservative"))
    rec.step("Dimensionless pad load", r"w' = \int\!\!\int p'\,r'\,dr'\,d\theta", {}, s["w"], "", "w'")
    if a.get("h_pivot_um"):
        rec.step("Film at the pivot (active face)", r"h_p = \sqrt{\frac{n_t\,\mu\,\omega\,r_o^4\,w'}{W_f}}",
                 {"n_t": g["pads_active"], r"\mu": (a["viscosity_pa_s"], "Pa·s"), r"\omega": (omega, "rad/s"), "r_o": (ro, "m"), "w'": s["w"],
                  "W_f": (a["load_kn"] * 1e3, "N")}, a["h_pivot_um"], "µm", "h_p",
                 note=f"Double-acting bearing: the faces share the axial float s_f = {s_float * 1e3:.2f} mm; the inactive face carries "
                      f"{a['other_load_kn']:.2f} kN at {a['other_h_min_um']:.0f} µm")
        rec.step("Minimum film (active face)", r"h_{min,t} = h_p\,\bar h_{min}", {"h_p": (a["h_pivot_um"] * 1e-6, "m")}, a["h_min_um"], "µm", "h_{min,t}",
                 ui="Thrust hmin µm")
        rec.step("Thrust film temperature scale", r"T^*_t = \frac{\mu\,\omega\,r_o^2}{\rho\,c_p\,h_p^2} = \frac{W_f}{n_t\,\rho\,c_p\,r_o^2\,w'}",
                 {"W_f": (a["load_kn"] * 1e3, "N"), r"\rho": (rho, "kg/m³"), "c_p": (cp, "J/(kg K)")}, a["t_scale_k"], "K", "T^*_t",
                 note="The film temperature rise of a face depends on its load, not on the viscosity")
        rec.step("Thrust pad babbitt temperature (75/75)", r"T_{75,t} = T_{in} + T^*_t\,\bar\Theta(0.75\,\beta_t,\ r_i + 0.75\,(r_o - r_i))",
                 {"T_{in}": (a["t_inlet_c"], "°C"), "T^*_t": (a["t_scale_k"], "K")}, a["babbitt_75_75_c"], "°C", "T_{75,t}",
                 note=f"Inlet with hot-oil carry-over (kappa {a['kappa']:.2f}); peak {a['babbitt_peak_c']:.1f} °C", ui="Thrust babbitt °C")
    for x in (a, r):
        rec.step(f"Load capacity ({x['case']} face)", r"W_{cap} = \min\big(W(h_{min,t} = h_{lim}),\ W(T_{75,t} = T_{lim})\big)",
                 {"h_{lim}": (o["limits"]["min_film_um"] * 1e-6, "m"), "T_{lim}": (o["limits"]["babbitt_c"], "°C")}, x["capacity_kn"], "kN", "W_{cap}",
                 note=f"Governed by the {x['governs']}; applied {x['load_kn']:.1f} kN" + (f", margin {x['margin']:.2f}" if x.get("margin") else ""),
                 ui=f"Capacity kN ({x['case']})")
    rec.step("Thrust bearing loss", r"P_t = \sum_{faces} n_t\,\frac{\mu\,\omega^2 r_o^4}{h_p}\int\!\!\int\Big(\frac{r'^2}{\bar h} + \frac{\bar h^3}{12}|\nabla p'|^2\Big)r'\,dr'\,d\theta",
             {r"\omega": (omega, "rad/s")}, o["loss_kw"], "kW", "P_t", note="Normal operation: loaded active face plus the inactive face running on the rest of the float",
             ui="Thrust loss kW")
    rec.step("Thrust bearing oil flow", r"Q_t = \max\Big(Q_{req},\ \frac{P_t}{\rho\,c_p\,\Delta T}\Big)", {"P_t": (o["loss_kw"] * 1e3, "W"), r"\rho": (rho, "kg/m³"),
             "c_p": (cp, "J/(kg K)"), r"\Delta T": (design.oil_temperature_rise_c, "K"), "Q_{req}": (o["oil_flow_required_lpm"], "L/min")},
             o["oil_flow_lpm"], "L/min", "Q_t", note="Q_req: fresh oil the loaded face draws (the inactive face runs flooded)")
