"""CFD-lite: fast flow solvers for one centrifugal stage (seconds, not hours).

A  Meridional (hub-to-shroud) flow by streamline curvature: quasi-orthogonals across the inlet duct, impeller and
   vaneless diffuser; meridional velocity from dWm/dn = kappa_n Wm, continuity with real-gas density, streamlines
   re-placed at equal mass fractions; swirl from the Euler work, r cu rising smoothly through the impeller.
B  Blade-to-blade loading on hub / mid / shroud streamlines (Stanitz: W_ss - W_ps = (2 pi / Z) d(r cu)/dm),
   diffusion ratio, pressure-side reversal check, inducer throat choke margin and a plan-view relative-velocity field.
C  Vaneless diffuser (1-D with wall friction, Johnston-Dean), flow angle, pressure recovery and loss; rotating
   stall margin from the critical inlet angle (Senoo-type fit) against flow; volute radial force (Stepanoff).
D  Return-channel vane cascade by a lumped-vortex panel method with the periodic (cascade) kernel: loading,
   exit angle and deviation, streamlines.
E  Export of the geometry (TurboGrid-style curves) and boundary conditions for a full CFD run.
Preliminary design tool: inviscid core with simple loss / blockage models; confirm with 3-D CFD.
"""

from __future__ import annotations

import io
import math
import zipfile

import numpy as np

from compsuite.core.trace import record

RU = 8314.462618


def _gas(stage: dict, suction: dict) -> dict:
    T, P = stage["T_in_c"] + 273.15, stage["P_in_bara"] * 1e5
    R = RU / suction["mw"]
    return {"R": R, "Z": suction["Z"], "cp": suction["cp"], "k": suction["k"], "n_s": suction.get("n_s"), "mu": suction.get("mu"), "T01": T, "p01": P, "rho1": stage["rho_in"],
            "mdot": stage["Q_in_m3_s"] * stage["rho_in"], "eta": stage.get("eta", 0.82)}


def geometry(imp: dict, n_duct=6, n_imp=25, n_dif=12) -> dict:
    """Parametric meridional contour: inlet duct, impeller (quarter-ellipse hub and shroud), parallel-wall vaneless diffuser."""
    r1h, r1s, r2, b2 = imp["hub_mm"] / 2e3, imp["D1_eye_mm"] / 2e3, imp["D2_mm"] / 2e3, imp["b2_mm"] / 1e3
    L = max(imp["axial_length_mm"] * 0.75e-3, 1.4 * b2 + (r1s - r1h))
    Ls = L - b2
    t = np.linspace(0, 1, n_imp)
    hub = np.c_[r1h + (r2 - r1h) * (1 - np.cos(t * np.pi / 2)), L * np.sin(t * np.pi / 2)]
    shr = np.c_[r1s + (r2 - r1s) * (1 - np.cos(t * np.pi / 2)), Ls * np.sin(t * np.pi / 2)]
    zd = np.linspace(-0.5 * L, 0, n_duct + 1)[:-1]
    rd = np.linspace(r2, 1.6 * r2, n_dif + 1)[1:]
    hub = np.r_[np.c_[np.full(n_duct, r1h), zd], hub, np.c_[rd, np.full(n_dif, L)]]
    shr = np.r_[np.c_[np.full(n_duct, r1s), zd], shr, np.c_[rd, np.full(n_dif, Ls)]]
    region = ["inlet"] * n_duct + ["impeller"] * n_imp + ["diffuser"] * n_dif
    return {"hub": hub, "shroud": shr, "region": region, "r2": r2, "b2": b2, "L": L, "i_le": n_duct, "i_te": n_duct + n_imp - 1}


MER_TOL = 1e-5          # streamline-curvature stop: largest streamline shift (fraction of the passage width) in a pass
MASS_TOL_PCT = 0.5      # largest station mass-flow error accepted (%)
CAS_TOL = 1e-6          # cascade exit tangential velocity change accepted in the last pass (-, per unit axial velocity)
GCI_LIMIT_PCT = 3.0     # fine-grid GCI above which a result is marked for attention (%)
KS_DEFAULT_M = 10e-6    # equivalent sand-grain roughness of machined diffuser walls when the project gives none (m)


def station_props(gas: dict, dh0: np.ndarray, gas_model=None) -> dict:
    """Total state and real-gas isentropic properties at every station from the Euler work done up to it.

    T0 = T01 + dh0 / cp; p0 from the polytropic relation the stage calculation uses (aero.sizing._poly_step):
    p0 / p01 = (1 + eta dh0 / (m Z1 R T01))^m, m = eta n_s1 / (n_s1 - 1), with the polytropic head eta dh0.
    At each station total state the gas model gives n_s = -(v/p)(dp/dv)_s and Z; the expansion from the total to the
    static state then follows p v^n_s = const (h0 - h = n/(n-1) p0 v0 [1 - (p/p0)^((n-1)/n)]) and a^2 = n_s p v.
    Without a gas model n_s is the suction-state value (or cp/cv) and Z the suction value."""
    cp, R, T01, p01, eta = gas["cp"], gas["R"], gas["T01"], gas["p01"], gas["eta"]
    if gas_model is not None:
        s1 = gas_model.state(T01, p01)
        n1, Z1 = (s1.n_s if s1.n_s > 1.0 else s1.k), s1.Z
    else:
        n1, Z1 = (gas.get("n_s") or gas["k"]), gas["Z"]
    m = eta * n1 / (n1 - 1)
    T0 = T01 + dh0 / cp
    p0 = p01 * (1 + eta * dh0 / (m * Z1 * R * T01)) ** m
    if gas_model is not None:
        st = [gas_model.state(float(t), float(p_)) for t, p_ in zip(T0, p0)]
        n = np.array([x.n_s if x.n_s > 1.0 else x.k for x in st])
        Zs = np.array([x.Z for x in st])
    else:
        n, Zs = np.full(len(T0), n1), np.full(len(T0), Z1)
    return {"T0": T0, "p0": p0, "n": n, "Z": Zs, "rho0": p0 / (Zs * R * T0), "n1": n1, "Z1": Z1, "m": m,
            "source": "gas model at each station's total state" if gas_model is not None else "suction state (no gas model given)"}


def _isentrope(p0, rho0, n, dh):
    """Static p and rho after an isentropic drop dh (= C^2 / 2) from (p0, rho0) along p v^n = const."""
    x = np.maximum(1 - (n - 1) / n * dh * rho0 / p0, 0.02)
    p = p0 * x ** (n / (n - 1))
    return p, rho0 * (p / p0) ** (1 / n)


def meridional(imp: dict, gas: dict, ns: int = 9, iters: int = 40, grid: tuple[int, int, int] = (6, 25, 12), gas_model=None) -> dict:
    g = geometry(imp, *grid)
    hub, shr, reg = g["hub"], g["shroud"], g["region"]
    nq = len(hub)
    w = imp["rpm"] * math.pi / 30
    U2 = w * g["r2"]
    rcu2 = imp["work_coefficient"] * U2 * g["r2"]
    i0, i1 = g["i_le"], g["i_te"]
    x = np.clip((np.arange(nq) - i0) / max(i1 - i0, 1), 0, 1)
    frac = 3 * x ** 2 - 2 * x ** 3
    rcu = rcu2 * frac                                    # per QO (uniform across the span)
    dh0 = w * rcu                                        # Euler work done up to each QO
    B = np.where(np.array(reg) == "impeller", 0.92, 1.0)  # blade blockage
    cp = gas["cp"]
    q = np.tile(np.linspace(0, 1, ns), (nq, 1))
    d = shr - hub

    def wall_k(c):
        # wall curvature as turning angle over arc length (d theta / ds between the neighbouring segments). The index-space
        # form (r'z'' - z'r'') / |r'|^3 of 0.7.3 spiked where the point spacing jumps (duct / impeller / diffuser joints) and
        # the spike grew without bound on finer grids; this form stays bounded and converges with the grid.
        dc = np.gradient(c, axis=0)
        seg = np.diff(c, axis=0)
        ls = np.linalg.norm(seg, axis=1) + 1e-12
        th_ = np.unwrap(np.arctan2(seg[:, 1], seg[:, 0]))
        kap_ = np.zeros(len(c))
        kap_[1:-1] = np.diff(th_) / (0.5 * (ls[1:] + ls[:-1]))
        side_ = np.sign(-dc[:, 1] * d[:, 0] + dc[:, 0] * d[:, 1])
        return np.convolve(kap_ * side_, np.ones(3) / 3, mode="same")
    kw = np.c_[wall_k(hub), wall_k(shr)]
    Lq = np.hypot(d[:, 0], d[:, 1])
    sp_ = station_props(gas, dh0, gas_model)                            # real-gas total state and n_s per station
    T0, p0, ns_, rho0 = sp_["T0"], sp_["p0"], sp_["n"], sp_["rho0"]
    history = []
    mflow = np.zeros(nq)
    wh_last = np.full(nq, 1.0)
    for it in range(iters):
        P = hub[:, None, :] + q[:, :, None] * d[:, None, :]          # (nq, ns, 2): r, z
        # curvature: interpolated between the hub and shroud wall curvatures (stable form), signed positive when the
        # centre of curvature lies toward the shroud; QO-to-streamline angle from the current streamlines
        dP = np.gradient(P, axis=0)
        sp = np.linalg.norm(dP, axis=2) + 1e-12
        T_ = dP / sp[..., None]
        kn = (1 - q) * kw[:, None, 0] + q * kw[:, None, 1]
        sinq = np.abs(T_[..., 0] * d[:, None, 1] - T_[..., 1] * d[:, None, 0]) / Lq[:, None]
        n = q * Lq[:, None]                                          # (nq, ns) distance along each quasi-orthogonal
        grow = np.exp(np.concatenate([np.zeros((nq, 1)), np.cumsum(0.5 * (kn[:, 1:] + kn[:, :-1]) * np.diff(n, axis=1), axis=1)], axis=1))
        r = P[..., 0]
        cu = rcu[:, None] / r

        def mass(wh):
            """Mass flow through every station for hub velocities wh (nq,); all stations at once."""
            wm = wh[:, None] * grow
            C2 = wm ** 2 + cu ** 2
            T = np.maximum(T0[:, None] - C2 / (2 * cp), 0.3 * T0[:, None])
            p, ro = _isentrope(p0[:, None], rho0[:, None], ns_[:, None], C2 / 2)
            f = ro * wm * sinq * 2 * np.pi * r * B[:, None]
            return np.trapezoid(f, n, axis=1), wm, ro, T, p

        lo, hi, nb = np.full(nq, 1.0), np.full(nq, 600.0), 50
        if it:                                    # warm start: bracket the last pass's hub velocity when it still brackets the flow
            lo_w, hi_w = 0.9 * wh_last, np.minimum(1.1 * wh_last, 600.0)
            m_lo, m_hw = mass(lo_w)[0], mass(hi_w)[0]
            if np.all((m_lo < gas["mdot"]) & (m_hw >= gas["mdot"]) & (mass(np.minimum(hi_w * 1.02, 600.0))[0] >= m_hw)):
                lo, hi, nb = lo_w, hi_w, 34
        for _ in range(nb):                       # subsonic branch: mass rises with Wm below choke (bisection per station)
            mid = 0.5 * (lo + hi)
            m_mid = mass(mid)[0]
            if nb == 50:                          # cold bracket: test the side of the mass-flow maximum as well
                m_hi = mass(np.minimum(mid * 1.02, hi))[0]
                down = (m_hi < m_mid) | (m_mid >= gas["mdot"])     # past the mass-flow maximum (choke side) or enough flow
            else:                                 # warm bracket lies wholly on the subsonic side (checked above)
                down = m_mid >= gas["mdot"]
            hi = np.where(down, mid, hi)
            lo = np.where(down, lo, mid)
        wh_last = 0.5 * (lo + hi)
        mflow, Wm, rho, Tst, pst = mass(wh_last)
        # re-place the streamlines at equal mass fractions
        qn = np.zeros_like(q)
        for i in range(nq):
            f = rho[i] * Wm[i] * P[i, :, 0]
            cm_ = np.concatenate([[0], np.cumsum(0.5 * (f[1:] + f[:-1]) * np.diff(q[i]))])
            cm_ /= cm_[-1] or 1
            qn[i] = np.interp(np.linspace(0, 1, ns), cm_, q[i])
        dq = float(np.max(np.abs(qn - q)))
        history.append({"pass": it + 1, "dq": dq, "mass_error_pct": float(np.max(np.abs(mflow / gas["mdot"] - 1)) * 100)})
        if dq < MER_TOL:
            break
        q = 0.6 * q + 0.4 * qn
    r = P[..., 0]
    U = w * r
    cu = rcu[:, None] / r
    Wu = U - cu
    W = np.hypot(Wm, Wu)
    C = np.hypot(Wm, cu)
    a = np.sqrt(ns_[:, None] * pst / rho)                               # real-gas speed of sound a^2 = n_s p v
    out = {"r_mm": (r * 1e3), "z_mm": (P[..., 1] * 1e3), "Wm": Wm, "W": W, "C": C, "Mrel": W / a, "Mabs": C / a, "p_bara": pst / 1e5,
           "T_c": Tst - 273.15, "beta_deg": np.degrees(np.arctan2(Wm, Wu)), "alpha_deg": np.degrees(np.arctan2(Wm, cu + 1e-9)), "rcu": np.repeat(rcu[:, None], ns, 1)}
    res = {k_: np.round(v, 4).tolist() for k_, v in out.items()}
    res.update(region=reg, i_le=i0, i_te=i1, hub_mm=(hub * 1e3).round(3).tolist(), shroud_mm=(shr * 1e3).round(3).tolist(), U2=U2, rpm=imp["rpm"])
    res.update(iterations=it + 1, residual=dq, converged=dq < MER_TOL, max_iterations=iters, history=history,
               mass_error_pct=float(np.max(np.abs(mflow / gas["mdot"] - 1)) * 100), grid=[nq, ns])
    res["_raw"] = {**out, "r": r, "z": P[..., 1], "T": Tst, "p": pst, "rho": rho, "a": a}
    res["stations"] = {"n_s": ns_.round(5).tolist(), "Z": sp_["Z"].round(5).tolist(), "T0": T0.round(3).tolist(), "p0_bara": (p0 / 1e5).round(5).tolist(),
                       "n1": sp_["n1"], "Z1": sp_["Z1"], "m": sp_["m"], "source": sp_["source"]}
    return res


def throat_state(mer: dict, gas: dict, gas_model=None) -> dict:
    """Static state at the impeller leading edge (mid streamline of the meridional solution) and the real-gas isentropic
    exponent there, from the project's gas model: n_s = -(v/p)(dp/dv)_s, the same exponent the stage calculation uses
    (aero.sizing: k = n_s when n_s > 1). Without a gas model (stand-alone use) the suction-state value is taken."""
    raw = mer["_raw"]
    j = raw["T"].shape[1] // 2
    T, p = float(raw["T"][mer["i_le"], j]), float(raw["p"][mer["i_le"], j])
    if gas_model is not None:
        st = gas_model.state(T, p)
        k = st.n_s if st.n_s > 1.0 else st.k
        return {"T": T, "p": p, "k": k, "cp_cv": st.k, "mu": st.mu, "source": "gas model at the leading-edge static state"}
    k = gas.get("n_s") or gas["k"]
    return {"T": T, "p": p, "k": k, "cp_cv": gas["k"], "mu": gas.get("mu"), "source": "suction state (no gas model given)"}


def blade_to_blade(imp: dict, mer: dict, k: float = 1.33) -> dict:
    """Blade loading on hub / mid / shroud streamlines, plan-view field on the mid streamline, throat and choke check.
    ``k`` is the isentropic exponent at the throat used for the sonic area ratio."""
    raw, Zb = mer["_raw"], imp["blades"]
    i0, i1 = mer["i_le"], mer["i_te"]
    ns = raw["W"].shape[1]
    rows = {}
    for nm, j in (("hub", 0), ("mid", ns // 2), ("shroud", ns - 1)):
        r, z = raw["r"][i0:i1 + 1, j], raw["z"][i0:i1 + 1, j]
        m = np.concatenate([[0], np.cumsum(np.hypot(np.diff(r), np.diff(z)))])
        W = raw["W"][i0:i1 + 1, j]
        dW = 2 * np.pi / Zb * np.gradient(raw["rcu"][i0:i1 + 1, j], m)
        Wss, Wps = W + dW / 2, W - dW / 2
        rows[nm] = {"m_frac": (m / m[-1]).round(4).tolist(), "W": W.round(2).tolist(), "W_ss": Wss.round(2).tolist(), "W_ps": Wps.round(2).tolist(),
                    "diffusion_ratio": float(Wss.max() / W[-1]), "min_ps": float(Wps.min()), "reversal": bool(Wps.min() < 0),
                    "_m": m, "_r": r, "_Wm": raw["Wm"][i0:i1 + 1, j], "_Wu": (raw["W"][i0:i1 + 1, j] ** 2 - raw["Wm"][i0:i1 + 1, j] ** 2) ** 0.5}
    # plan view on the mid streamline: camber from the relative flow direction, pitch 2 pi r / Z, W linear PS -> SS
    md = rows["mid"]
    m, r = md["_m"], md["_r"]
    th = -np.concatenate([[0], np.cumsum(0.5 * ((md["_Wu"] / (r * md["_Wm"]))[1:] + (md["_Wu"] / (r * md["_Wm"]))[:-1]) * np.diff(m))])
    y0 = r * th
    K = 9
    s = 2 * np.pi * r / Zb
    field = {"x_mm": (m * 1e3).round(2).tolist(), "y_ps_mm": (y0 * 1e3).round(2).tolist(), "pitch_mm": (s * 1e3).round(2).tolist(),
             "W": [[round(float(md["W_ps"][i] + (md["W_ss"][i] - md["W_ps"][i]) * kk / (K - 1)), 2) for kk in range(K)] for i in range(len(m))]}
    # inducer throat (shroud): throat ~ pitch * sin(beta_blade) * blade height; choke margin = A_throat / A*
    t = imp["triangles"]["inlet"]
    bb = math.radians(t["tip"]["beta_blade_deg"])
    h1 = (imp["D1_eye_mm"] - imp["hub_mm"]) / 2e3
    rm = t["mean"]["r_mm"] / 1e3
    A_th = Zb * (2 * np.pi * rm / Zb * math.sin(bb) - 0.004) * h1
    M1 = t["mean"]["relative_mach"]
    A_ratio = (1 / M1) * ((2 / (k + 1)) * (1 + (k - 1) / 2 * M1 ** 2)) ** ((k + 1) / (2 * (k - 1)))   # A / A* at the inlet relative Mach
    A1 = math.pi * ((imp["D1_eye_mm"] / 2e3) ** 2 - (imp["hub_mm"] / 2e3) ** 2) * math.sin(math.radians(t["mean"]["beta_deg"]))
    choke = A_th / (A1 / A_ratio)
    for v in rows.values():
        for k_ in [k_ for k_ in v if k_.startswith("_")]:
            v.pop(k_)
    return {"streamlines": rows, "plan": field, "blades": Zb, "throat_area_mm2": A_th * 1e6, "choke_margin": choke, "k_throat": k, "A_ratio": A_ratio,
            "max_diffusion_ratio": max(v["diffusion_ratio"] for v in rows.values()), "reversal": any(v["reversal"] for v in rows.values())}


def skin_friction(re: float, ks_m: float, dh_m: float) -> float:
    """Fanning skin-friction coefficient of the diffuser walls: Colebrook-White (fully developed turbulent channel flow,
    smooth to fully rough) on the hydraulic diameter, Darcy f / 4; laminar 16 / Re below Re = 2300."""
    from compsuite.piping.flow import colebrook
    return colebrook(re, ks_m / dh_m) / 4.0


def stator(imp: dict, gas: dict, mer: dict, stage: dict, mu: float | None = None, ks_m: float = KS_DEFAULT_M, n_r: int = 40) -> dict:
    """Vaneless diffuser 1-D with wall friction, rotating-stall margin against flow, volute radial force against flow.
    Wall friction c_f from the local Reynolds number on the hydraulic diameter 2 b and the wall roughness (Colebrook);
    ``mu`` is the gas viscosity at the diffuser inlet (Pa s); without one the fixed c_f = 0.005 of 0.7.3 is used."""
    raw = mer["_raw"]
    i = mer["i_te"]
    r2, b = imp["D2_mm"] / 2e3, imp["b2_mm"] / 1e3
    R, md = gas["R"], gas["mdot"]
    stn = mer["stations"]
    n, Zt = stn["n_s"][i], stn["Z"][i]                    # real-gas isentropic exponent and Z at the impeller exit total state
    cu = float(np.mean(raw["rcu"][i])) / r2
    T0 = stn["T0"][i]
    p0 = stn["p0_bara"][i] * 1e5
    p = float(np.mean(raw["p_bara"][i])) * 1e5
    dh = 2 * b                                           # hydraulic diameter of a parallel-wall channel with b << 2 pi r
    rs = np.linspace(r2, 1.6 * r2, n_r)
    rows, rcu, p2 = [], cu * r2, p
    rho = float(np.mean(raw["rho"][i]))
    for j, r in enumerate(rs):
        rho0 = p0 / (Zt * R * T0)                        # total density (T0 constant: adiabatic walls; p0 falls with friction)
        for _ in range(4):
            cm = md / (2 * np.pi * r * b * rho)
            cuu = rcu / r
            C = math.hypot(cm, cuu)
            p, rho = (float(v) for v in _isentrope(p0, rho0, n, C * C / 2))
        re = rho * C * dh / mu if mu else None
        cf = skin_friction(re, ks_m, dh) if mu else 0.005
        rows.append({"r_mm": r * 1e3, "alpha_deg": math.degrees(math.atan2(cm, cuu)), "C": C, "p_bara": p / 1e5,
                     "cp_recovery": (p - p2) / max(p0 - p2, 1), "p0_bara": p0 / 1e5, "re": re, "cf": cf, "rho": rho})
        if j < len(rs) - 1:
            dr = rs[j + 1] - r
            rcu += -cf * r * C * cuu / (b * cm) * dr
            p0 += -cf * rho * C ** 3 / (cm * b) * dr
    loss = (rows[0]["p0_bara"] - rows[-1]["p0_bara"]) / max(rows[0]["p0_bara"] - rows[0]["p_bara"], 1e-9)
    # rotating stall: diffuser inlet angle against flow vs the critical angle (Senoo-type fit on b2 / r2)
    U2 = mer["U2"]
    b2b = math.radians(90 - imp["backsweep_deg"])
    sig = imp["slip_factor"]
    cm2d = float(np.mean(raw["Wm"][i]))
    a_crit = float(np.clip(4 + 85 * b / r2, 8, 22))
    qf = np.linspace(0.4, 1.3, 19)
    alpha = [math.degrees(math.atan2(cm2d * f, sig * U2 - cm2d * f / math.tan(b2b))) for f in qf]
    stall_q = next((float(f) for f, a in zip(qf, alpha) if a >= a_crit), None)
    dp = (stage["P_out_bara"] - stage["P_in_bara"]) * 1e5
    vol = [{"q_frac": float(f), "radial_force_n": float(0.36 * abs(1 - f * f) * dp * imp["D2_mm"] / 1e3 * b)} for f in qf]
    cfs = [x["cf"] for x in rows[:-1]]
    return {"diffuser": rows, "loss_coefficient": loss, "cf_mean": float(np.mean(cfs)), "friction": {"mu": mu, "ks_m": ks_m, "dh_m": dh,
            "re_in": rows[0]["re"], "cf_in": rows[0]["cf"], "re_out": rows[-1]["re"], "cf_out": rows[-1]["cf"], "steps": n_r}, "cp_recovery": rows[-1]["cp_recovery"], "alpha2_deg": rows[0]["alpha_deg"],
            "stall": {"q_frac": qf.tolist(), "alpha_deg": alpha, "alpha_crit_deg": a_crit, "stall_q_frac": stall_q,
                      "margin_pct": (1 - stall_q) * 100 if stall_q else None},
            "volute": vol, "volute_force_design_n": vol[int(np.argmin(np.abs(qf - 1)))]["radial_force_n"]}


def _kernel(dx, dy, s):
    """Velocity induced at (dx, dy) by a row of unit point vortices spaced s in y (counter-clockwise positive)."""
    a, b = 2 * np.pi * dx / s, 2 * np.pi * dy / s
    den = np.cosh(a) - np.cos(b) + 1e-12
    return -np.sin(b) / (2 * s * den), np.sinh(a) / (2 * s * den)


def cascade(alpha_in_deg: float, solidity: float = 1.3, n: int = 60, n_lines: int = 11) -> dict:
    """Return-channel vanes as a 2-D cascade (x through-flow, y pitch-wise; chord = 1): circular-arc camber from the
    inlet flow direction to axial exit, lumped-vortex panels with the cascade kernel, iterated on the vector-mean velocity."""
    g1 = math.radians(90 - alpha_in_deg)               # inflow angle from the through-flow direction
    s = 1 / solidity
    theta = np.linspace(g1, 0.0, n + 1)                # camber-line slope from inlet metal angle to 0
    xs = np.concatenate([[0], np.cumsum(np.cos(0.5 * (theta[1:] + theta[:-1])) / n)])
    ys = np.concatenate([[0], np.cumsum(np.sin(0.5 * (theta[1:] + theta[:-1])) / n)])
    xs, ys = xs / xs[-1], ys / xs[-1]
    xv, yv = xs[:-1] + 0.25 * np.diff(xs), ys[:-1] + 0.25 * np.diff(ys)
    xc, yc = xs[:-1] + 0.75 * np.diff(xs), ys[:-1] + 0.75 * np.diff(ys)
    tx, ty = np.diff(xs), np.diff(ys)
    ln = np.hypot(tx, ty)
    nx, ny = -ty / ln, tx / ln
    u, v = _kernel(xc[:, None] - xv[None], yc[:, None] - yv[None], s)
    A = u * nx[:, None] + v * ny[:, None]
    V1 = np.array([1.0, math.tan(g1)])
    vy2 = 0.0
    for it in range(30):
        Vm = np.array([1.0, 0.5 * (V1[1] + vy2)])
        G = np.linalg.solve(A, -(Vm[0] * nx + Vm[1] * ny))
        vy2_new = V1[1] + G.sum() / s
        dv = abs(vy2_new - vy2)
        if dv < 1e-7:
            break
        vy2 = 0.5 * vy2 + 0.5 * vy2_new
    Vmag = math.hypot(*Vm)
    dcp = np.abs(2 * G / (ln * Vmag))
    def vel(x, y):
        uu, vv = _kernel(x[..., None] - xv, y[..., None] - yv, s)
        return Vm[0] + (uu * G).sum(-1), Vm[1] + (vv * G).sum(-1)
    lines = []
    for y0 in np.linspace(-s, 2 * s, n_lines * 3):
        x, y = np.array(-0.5), np.array(float(y0 - 0.5 * math.tan(g1)))
        pts = [(float(x), float(y))]
        for _ in range(500):
            a, b = vel(x, y)
            sp = math.hypot(float(a), float(b)) or 1
            xm, ym = x + 0.012 * a / sp, y + 0.012 * b / sp
            a2, b2 = vel(xm, ym)
            sp2 = math.hypot(float(a2), float(b2)) or 1
            x, y = x + 0.024 * a2 / sp2, y + 0.024 * b2 / sp2
            pts.append((round(float(x), 4), round(float(y), 4)))
            if x > 1.8:
                break
        lines.append({"pts": pts, "speed": float(math.hypot(*vel(np.array(0.5), np.array(float(y0)))))})
    exit_deg = math.degrees(math.atan(vy2))
    return {"camber": [[round(float(a), 4), round(float(b), 4)] for a, b in zip(xs, ys)], "pitch": s, "x_load": xc.round(4).tolist(), "dcp": dcp.round(4).tolist(),
            "inlet_flow_deg": math.degrees(g1), "exit_flow_deg": exit_deg, "deviation_deg": exit_deg, "turning_deg": math.degrees(g1) - exit_deg,
            "zweifel": float(2 * s * math.cos(math.atan(vy2)) ** 2 * abs(math.tan(g1) - vy2)), "streamlines": lines, "solidity": solidity,
            "panels": n, "iterations": it + 1, "residual": dv, "circulation": float(G.sum())}


GRID_LEVELS = (1.0, 1.5, 2.25)   # refinement factors of the grid study (base grid x 1, 1.5, 2.25 in each direction)
GCI_OUTPUTS = (("choke_margin", "Inducer throat choke margin", "-"), ("max_diffusion_ratio", "Max diffusion ratio", "-"),
               ("max_mrel", "Max relative Mach number", "-"), ("p2_bara", "Impeller exit static pressure (mean)", "bara"),
               ("cp_recovery", "Diffuser pressure recovery Cp", "-"), ("alpha3_deg", "Diffuser exit flow angle", "°"),
               ("cascade_exit_deg", "Return-vane exit flow angle", "°"))


def _level(f: float) -> dict:
    """Grid of refinement factor f: quasi-orthogonal intervals (duct, impeller, diffuser), streamlines, radial diffuser steps,
    cascade panels, all scaled by f from the base grid 6 / 25 / 12 x 9, 40 steps, 60 panels. The cascade exit angle converges
    to first order in the panel count (the slope of the last panel, g1 / 2n, sets the Kutta condition); 60 panels (30 in 0.7.3)
    keep its fine-grid GCI near 2 %."""
    return {"grid": (round(6 * f), round(24 * f) + 1, round(12 * f)), "ns": round(8 * f) + 1, "n_r": round(39 * f) + 1, "panels": round(60 * f)}


def _solve(imp, gas, stage, gas_model, ks_m, lv, n_lines=11):
    mer = meridional(imp, gas, ns=lv["ns"], grid=lv["grid"], gas_model=gas_model)
    th = throat_state(mer, gas, gas_model)
    b2b = blade_to_blade(imp, mer, th["k"])
    raw, i = mer["_raw"], mer["i_te"]
    T2, p2 = float(np.mean(raw["T"][i])), float(np.mean(raw["p"][i]))
    mu = gas_model.state(T2, p2).mu if gas_model is not None else gas.get("mu")
    st = stator(imp, gas, mer, stage, mu=mu, ks_m=ks_m, n_r=lv["n_r"])
    cas = cascade(st["diffuser"][-1]["alpha_deg"], n=lv["panels"], n_lines=n_lines)
    nq, ns = mer["grid"]
    key = {"choke_margin": b2b["choke_margin"], "max_diffusion_ratio": b2b["max_diffusion_ratio"], "max_mrel": float(np.max(raw["Mrel"])),
           "p2_bara": p2 / 1e5, "cp_recovery": st["cp_recovery"], "alpha3_deg": st["diffuser"][-1]["alpha_deg"], "cascade_exit_deg": cas["exit_flow_deg"]}
    return {"mer": mer, "throat": th, "b2b": b2b, "st": st, "cas": cas, "mu": mu, "key": key, "h": 1 / math.sqrt((nq - 1) * (ns - 1)),
            "cells": (nq - 1) * (ns - 1)}


def grid_study(imp: dict, gas: dict, stage: dict, gas_model=None, ks_m: float = KS_DEFAULT_M, base: dict | None = None) -> dict:
    """Three-grid study (GRID_LEVELS) with the GCI of Celik et al. (2008) on the key outputs. ``base`` reuses the x1 solution."""
    import time
    from compsuite.aero.gci import gci
    t0 = time.perf_counter()
    sols = [base or _solve(imp, gas, stage, gas_model, ks_m, _level(GRID_LEVELS[0]), 0)]
    sols += [_solve(imp, gas, stage, gas_model, ks_m, _level(f), 0) for f in GRID_LEVELS[1:]]
    fine, med, coarse = sols[2], sols[1], sols[0]
    h = (fine["h"], med["h"], coarse["h"])
    rows = []
    for k_, label, unit in GCI_OUTPUTS:
        phi = (fine["key"][k_], med["key"][k_], coarse["key"][k_])
        g = gci(h, phi, 2.0)
        ext = g["extrapolated"]
        rows.append({"key": k_, "label": label, "unit": unit, "coarse": phi[2], "medium": phi[1], "fine": phi[0],
                     "order": g["order"], "order_used": g["order_used"], "extrapolated": ext, "gci_pct": 100 * g["gci"], "oscillating": g["oscillating"],
                     "base_error_pct": 100 * abs(phi[2] - ext) / max(abs(ext), 1e-12)})
    worst = max(rows, key=lambda r_: r_["gci_pct"])
    return {"levels": [{"factor": f, "grid": [s_["mer"]["grid"][0], s_["mer"]["grid"][1]], "cells": s_["cells"], "h": s_["h"], "panels": s_["cas"]["panels"],
                        "diffuser_steps": s_["st"]["friction"]["steps"], "iterations": s_["mer"]["iterations"], "residual": s_["mer"]["residual"],
                        "converged": s_["mer"]["converged"], "mass_error_pct": s_["mer"]["mass_error_pct"]} for f, s_ in zip(GRID_LEVELS, sols)],
            "r21": h[1] / h[0], "r32": h[2] / h[1], "outputs": rows, "max_gci_pct": worst["gci_pct"], "governing": worst["label"],
            "limit_pct": GCI_LIMIT_PCT, "all_converged": all(s_["mer"]["converged"] for s_ in sols), "elapsed_s": time.perf_counter() - t0,
            "formal_order": 2.0, "safety_factor": 1.25}


def _check(check, criterion, value, status, module, reference, note=""):
    v = value if isinstance(value, str) or value is None else float(value)
    return {"check": check, "criterion": criterion, "value": v if isinstance(v, str) or v is None else (round(v, 3) if abs(v) >= 1e-3 or v == 0 else float(f"{v:.3g}")),
            "status": status, "module": module, "reference": reference, "note": note}


def analyse(imp: dict, stage: dict, suction: dict, gas_model=None, ks_m: float | None = None, grid_convergence: bool = True, n_lines: int = 11) -> dict:
    """CFD-lite of one impeller. ``gas_model`` is the project's gas (thermo backend) for the throat isentropic exponent and the
    viscosity; ``ks_m`` the wall roughness (default KS_DEFAULT_M); ``grid_convergence`` adds the three-grid GCI study."""
    gas = _gas(stage, suction)
    ks = KS_DEFAULT_M if ks_m is None else ks_m
    sol = _solve(imp, gas, stage, gas_model, ks, _level(1.0), n_lines)
    mer, b2b, st, cas, th = sol["mer"], sol["b2b"], sol["st"], sol["cas"], sol["throat"]
    gs = grid_study(imp, gas, stage, gas_model, ks, base=sol) if grid_convergence else None
    mx = float(np.max(mer["_raw"]["Mrel"]))
    pf = lambda ok: "pass" if ok else "review"         # noqa: E731  (design checks: not met -> engineering review)
    checks = [_check("Max diffusion ratio W_ss,max / W2 <= 2.0 (Rodgers)", "<= 2.0", b2b["max_diffusion_ratio"], pf(b2b["max_diffusion_ratio"] <= 2.0), "cfd.loading", "Rodgers"),
              _check("No pressure-side flow reversal", "none", "none" if not b2b["reversal"] else "reversal", pf(not b2b["reversal"]), "cfd.loading", "Stanitz loading"),
              _check("Inducer throat choke margin >= 1.05", ">= 1.05", b2b["choke_margin"], pf(b2b["choke_margin"] >= 1.05), "cfd.choke", "1-D isentropic A/A*"),
              _check("Max relative Mach number < 0.9", "< 0.9", mx, pf(mx < 0.9), "cfd.mach", "Industrial practice"),
              _check("Diffuser inlet angle above stall angle at design", f"> {st['stall']['alpha_crit_deg']:.1f} deg", st["alpha2_deg"],
                     pf(st["alpha2_deg"] > st["stall"]["alpha_crit_deg"]), "cfd.stall", "Senoo-type fit"),
              _check("Rotating-stall onset at or below 75 % of design flow", "<= 0.75", st["stall"]["stall_q_frac"], pf((st["stall"]["stall_q_frac"] or 0) <= 0.75),
                     "cfd.stall", "Senoo-type fit")]
    # solver checks: an unconverged or mass-losing solution is not a result
    res_ = mer["residual"]
    checks.append(_check(f"Meridional solution converged (dq <= {MER_TOL:g})", f"<= {MER_TOL:g} (attention to 1e-3)", res_,
                         "pass" if mer["converged"] else "attention" if res_ <= 1e-3 else "fail", "cfd.convergence", "Solver tolerance",
                         f"{mer['iterations']} of {mer['max_iterations']} passes"))
    checks.append(_check(f"Meridional mass balance error <= {MASS_TOL_PCT:g} %", f"<= {MASS_TOL_PCT:g} %", mer["mass_error_pct"],
                         "pass" if mer["mass_error_pct"] <= MASS_TOL_PCT else "fail", "cfd.convergence", "Continuity",
                         "" if mer["mass_error_pct"] <= MASS_TOL_PCT else "A station cannot pass the mass flow (choked) or the solve stalled"))
    checks.append(_check(f"Cascade panel solution converged (dVy <= {CAS_TOL:g})", f"<= {CAS_TOL:g} (attention to 1e-4)", cas["residual"],
                         "pass" if cas["residual"] <= CAS_TOL else "attention" if cas["residual"] <= 1e-4 else "fail", "cfd.convergence", "Solver tolerance",
                         f"{cas['iterations']} passes"))
    if gs:
        ok = gs["max_gci_pct"] <= GCI_LIMIT_PCT and gs["all_converged"]
        checks.append(_check(f"Grid convergence index (fine grid) <= {GCI_LIMIT_PCT:g} %", f"<= {GCI_LIMIT_PCT:g} %", gs["max_gci_pct"],
                             "pass" if ok else "attention", "cfd.grid", "Celik et al. (2008)",
                             f"Largest: {gs['governing']}" + ("" if gs["all_converged"] else "; a refined grid did not converge")))
    rec = record("aero.cfdlite", "Streamline curvature (meridional), Stanitz blade loading, 1-D vaneless diffuser, cascade panel method",
                 [imp.get("index"), stage, suction], assumptions=["Inviscid core flow with blade blockage 0.92 in the impeller; efficiency sets the total-pressure rise",
                                                                  f"Real-gas isentropic exponent n_s and Z at each station's total state ({mer['stations']['source']}); "
                                                                  "static states along p v^n_s = const, speed of sound a^2 = n_s p v; cp held at the suction value for the static temperature",
                                                                  f"Choke margin with the real-gas isentropic exponent at the impeller leading edge ({th['source']})",
                                                                  "Diffuser wall friction from Colebrook-White on the hydraulic diameter 2 b, gas viscosity at the diffuser inlet"
                                                                  if sol["mu"] else "Diffuser wall friction c_f = 0.005 (no gas viscosity available)",
                                                                  f"Diffuser wall roughness k_s = {ks * 1e6:g} µm" + (" (default for machined walls)" if ks_m is None else " (project input: Geometry, diffuser wall roughness)"),
                                                                  "Swirl r cu rises smoothly from leading to trailing edge"],
                 references=["Celik, Ghia, Roache, Freitas, Coleman, Raad, J. Fluids Eng. 130 (2008) 078001: grid convergence index",
                             "Roache, J. Fluids Eng. 116 (1994): GCI", "Colebrook, J. ICE 11 (1939): turbulent pipe friction",
                             "Johnston and Dean, J. Eng. Power 88 (1966): vaneless diffuser with wall friction"])
    _steps(rec, imp, gas, mer, b2b, st, cas, (stage["P_out_bara"] - stage["P_in_bara"]) * 1e5, th, gs)
    mer.pop("_raw")
    return {"impeller": imp["index"] + 1, "meridional": mer, "blade_to_blade": b2b, "stator": st, "cascade": cas, "gas": gas, "trace": rec,
            "throat": th, "grid_convergence": gs, "checks": checks}


def design_case(cases: list) -> dict:
    """The case CFD-lite runs at: the rated case when there is one, else the first (same rule as the API)."""
    return next((c for c in cases if str(c.get("case", "")).lower().startswith("rated")), cases[0])


def project_screen(res: dict, gas_model=None, ks_m: float | None = None) -> list[dict]:
    """CFD-lite of every impeller for the project checklist (run_project, full level). Slim entries: checks and the grid
    study summary only (the CFD-lite page recomputes the full fields on demand). To keep the run cheap the grid study is
    done on the first and last impeller of each section of each casing (the extreme flow coefficients); the others get
    the base-grid solve only, and the cascade streamlines are not traced."""
    import time
    from compsuite.core.trace import jsonable
    stages = {s["index"]: s for s in jsonable(res["sizing"]["stages"])}
    case = design_case(jsonable([{"case": c.get("case"), "suction": c["suction"]} for c in res["cases"]]))
    out = []
    for ci, cas in enumerate(res["casings"]):
        imps = jsonable(cas["impellers"]["impellers"])
        tag = cas.get("label") or f"casing {ci + 1}"
        by_sec: dict = {}
        for imp in imps:
            by_sec.setdefault(stages[imp["index"]].get("section", 0), []).append(imp["index"])
        studied = {v[0] for v in by_sec.values()} | {v[-1] for v in by_sec.values()}
        for imp in imps:
            from compsuite.core.jobs import checkpoint
            checkpoint(f"CFD-lite - {tag} impeller {imp['index'] + 1}")
            t0 = time.perf_counter()
            o = analyse(imp, stages[imp["index"]], case["suction"], gas_model=gas_model, ks_m=ks_m,
                        grid_convergence=imp["index"] in studied, n_lines=0)
            gs = o["grid_convergence"]
            out.append({"casing": ci, "impeller": o["impeller"], "tag": tag, "checks": o["checks"], "elapsed_s": time.perf_counter() - t0,
                        "grid": {"max_gci_pct": gs["max_gci_pct"], "governing": gs["governing"], "elapsed_s": gs["elapsed_s"]} if gs else None})
    return out


def _steps(rec, imp: dict, gas: dict, mer: dict, b2b: dict, st: dict, cas: dict, dp: float, th: dict, gs: dict | None) -> None:
    """Document the four solvers with the values already computed."""
    raw = mer["_raw"]
    rec.sym(**{"W_m": ("Meridional velocity", "m/s"), r"\kappa_n": ("Streamline curvature seen along the quasi-orthogonal", "1/m"), "n": ("Distance along the quasi-orthogonal", "m"),
               r"\dot m": ("Mass flow", "kg/s"), r"\rho": ("Static density", "kg/m³"), "r": ("Radius", "m"), "B": ("Blade blockage factor", "-"),
               r"\psi": ("Angle between quasi-orthogonal and streamline", "rad"), "N_{qo}": ("Quasi-orthogonals (stations)", "-"), "N_s": ("Streamlines", "-"),
               r"\Delta q": ("Largest streamline shift in the last pass", "-"), r"e_m": ("Largest mass-flow error over all stations", "%"),
               "W": ("Relative velocity", "m/s"), "W_{ss}": ("Suction-side relative velocity", "m/s"), "W_{ps}": ("Pressure-side relative velocity", "m/s"),
               "W_2": ("Relative velocity at the impeller exit", "m/s"), "Z_b": ("Number of blades", "-"), "c_u": ("Swirl velocity", "m/s"), "m": ("Meridional distance", "m"),
               "DR": ("Diffusion ratio", "-"), "M_{rel}": ("Relative Mach number", "-"), "a": ("Speed of sound", "m/s"), "Z": ("Compressibility factor", "-"),
               "k": ("Isentropic exponent", "-"), "R": ("Specific gas constant", "J/(kg K)"), "T": ("Static temperature", "K"),
               "A_{th}": ("Inducer throat area", "m²"), "A^*": ("Sonic (choke) area at the inlet relative Mach number", "m²"), "A_1": ("Inlet flow area normal to W", "m²"),
               "M_1": ("Inlet relative Mach number (mean)", "-"), "CM": ("Choke margin", "-"), r"\alpha": ("Flow angle from tangential", "°"),
               r"\alpha_c": ("Critical (stall) inlet angle", "°"), "b": ("Diffuser width", "m"), "r_2": ("Impeller tip radius", "m"), "C": ("Absolute velocity", "m/s"),
               "c_m": ("Meridional velocity in the diffuser", "m/s"), "c_f": ("Wall friction coefficient", "-"), "p_0": ("Total pressure", "Pa"), "p": ("Static pressure", "Pa"),
               r"C_p": ("Static pressure recovery", "-"), r"\zeta": ("Total-pressure loss coefficient", "-"), "q": ("Flow as a fraction of design", "-"),
               "F_r": ("Volute radial force", "N"), r"\Delta p": ("Stage static pressure rise", "Pa"), "D_2": ("Impeller diameter", "m"),
               r"\Gamma_j": ("Strength of panel vortex j", "m²/s"), "s": ("Pitch / chord", "-"), r"\sigma": ("Solidity (chord / pitch)", "-"),
               "N_p": ("Panels", "-"), r"V_{y2}": ("Exit tangential velocity / axial velocity", "-"), r"\Delta V_y": ("Change of exit velocity in the last pass", "-"),
               r"\alpha_2": ("Cascade exit flow angle", "°"), r"\alpha_1": ("Cascade inlet flow angle", "°"), r"\Delta C_p": ("Vane loading", "-")})
    nq, ns = mer["grid"]
    rec.step("Governing equations (meridional)", r"\frac{dW_m}{dn} = \kappa_n\,W_m,\qquad \dot m = \int_0^{L} \rho\,W_m \sin\psi\;2\pi r\,B\;dn",
             {r"\dot m": (gas["mdot"], "kg/s"), "B": 0.92, "N_{qo}": nq, "N_s": ns}, nq * ns, "grid points", note=
             "Streamline curvature: velocity across each station from the curvature equation, its level by bisection until continuity holds")
    rec.step("Convergence (meridional)", r"\Delta q = \max|q_{new} - q| \le 10^{-5}", {"N_{qo}": nq, "N_s": ns}, mer["residual"], "", r"\Delta q",
             note=f"{mer['iterations']} of {mer['max_iterations']} passes; streamlines moved to equal mass fractions with 0.4 relaxation. "
                  "Check: pass when the stop tolerance 1e-5 is reached, attention up to 1e-3 (streamlines within 0.1 % of the passage width), fail above",
             ui=[f"Meridional solution converged (dq <= {MER_TOL:g})", "Meridional convergence"])
    rec.sym(**{"q": ("Streamline position as a fraction of the passage width", "-"), "q_{new}": ("Position at equal mass fractions", "-"), "L": ("Quasi-orthogonal length", "m")})
    rec.step("Mass balance", r"e_m = \max_i \left|\frac{\dot m_i}{\dot m} - 1\right| \le 0.5\,\%", {r"\dot m": (gas["mdot"], "kg/s")}, mer["mass_error_pct"], "%", "e_m",
             note="Mass flow integrated across every station against the stage mass flow. Continuity is solved at each station by bisection, "
                  "so an error above 0.5 % means a station reached its mass-flow maximum (choked) and the solution is not valid: fail",
             ui=[f"Meridional mass balance error <= {MASS_TOL_PCT:g} %", "Meridional mass balance"])
    rec.sym(**{r"\dot m_i": ("Mass flow through station i", "kg/s")})
    sl = b2b["streamlines"]
    jd = max(sl, key=lambda k_: sl[k_]["diffusion_ratio"])
    rec.step("Blade loading (Stanitz)", r"W_{ss,ps} = W \pm \frac{\pi}{Z_b}\,\frac{d(r\,c_u)}{dm}", {"Z_b": imp["blades"]}, max(sl[jd]["W_ss"]), "m/s", "W_{ss}",
             note=f"On hub, mid and shroud streamlines; highest suction-side velocity ({jd}) shown")
    rec.step("Diffusion ratio", r"DR = W_{ss,\max} / W_2", {"W_{ss}": (max(sl[jd]["W_ss"]), "m/s"), "W_2": (sl[jd]["W"][-1], "m/s")},
             b2b["max_diffusion_ratio"], "", "DR", note=f"Largest of the three streamlines ({jd})", ui=["Max diffusion ratio W_ss,max / W2 <= 2.0 (Rodgers)", "Max diffusion ratio"])
    rec.step("Lowest pressure-side velocity", r"\min W_{ps} > 0", {}, min(v["min_ps"] for v in sl.values()), "m/s", "W_{ps}", ui=["No pressure-side flow reversal", "Pressure-side flow reversal"])
    t = imp["triangles"]["inlet"]
    rec.step("Isentropic exponent at the throat", r"k = n_s = -\frac{v}{p}\left(\frac{\partial p}{\partial v}\right)_s \;(T_1,\,p_1)",
             {"T_1": (th["T"], "K"), "p_1": (th["p"], "Pa")}, th["k"], "", "k",
             note=f"Real-gas isentropic volume exponent from the {th['source']} (mid streamline at the leading edge), as the stage "
                  f"calculation uses it; cp/cv there is {th['cp_cv']:.4f}. Replaces the fixed k = 1.33 of 0.7.3")
    rec.sym(**{"T_1": ("Static temperature at the impeller leading edge", "K"), "p_1": ("Static pressure at the impeller leading edge", "Pa"),
               "n_s": ("Real-gas isentropic volume exponent", "-"), "v": ("Specific volume", "m³/kg")})
    rec.step("Choke margin", r"CM = \frac{A_{th}}{A^*},\quad \frac{A_1}{A^*} = \frac{1}{M_1}\left[\frac{2}{k+1}\left(1+\frac{k-1}{2}M_1^2\right)\right]^{\frac{k+1}{2(k-1)}}",
             {"A_{th}": (b2b["throat_area_mm2"] / 1e6, "m²"), "M_1": t["mean"]["relative_mach"], "k": b2b["k_throat"], r"A_1/A^*": b2b["A_ratio"]}, b2b["choke_margin"], "", "CM",
             note="Throat = blades × (pitch × sin of blade angle − 4 mm) × blade height", ui=["Inducer throat choke margin >= 1.05", "Inducer throat choke margin"])
    stn = mer["stations"]
    rec.step("Station total state (real gas)", r"\frac{p_0}{p_{01}} = \left(1 + \frac{\eta\,\Delta h_0}{m\,Z_1 R T_{01}}\right)^{m},\quad m = \frac{\eta\,n_{s1}}{n_{s1}-1},\quad T_0 = T_{01} + \frac{\Delta h_0}{c_p}",
             {r"\eta": gas["eta"], r"n_{s1}": stn["n1"], "Z_1": stn["Z1"], "R": (gas["R"], "J/(kg K)"), "T_{01}": (gas["T01"], "K")}, stn["p0_bara"][mer["i_te"]], "bar", "p_0",
             note=f"Impeller exit total pressure shown. Polytropic relation of the stage calculation; n_s and Z at every station from the "
                  f"{stn['source']}: n_s {min(stn['n_s']):.4f}–{max(stn['n_s']):.4f}, Z {min(stn['Z']):.4f}–{max(stn['Z']):.4f}")
    rec.step("Static state (real-gas isentrope)", r"\frac{p}{p_0} = \left[1 - \frac{n_s-1}{n_s}\,\frac{C^2/2}{p_0 v_0}\right]^{\frac{n_s}{n_s-1}},\quad \rho = \rho_0\left(\frac{p}{p_0}\right)^{1/n_s}",
             {"n_s": stn["n_s"][mer["i_le"]], "p_0": (stn["p0_bara"][mer["i_le"]] * 1e5, "Pa")}, float(np.mean(raw["p_bara"][mer["i_le"]])), "bar", "p",
             note="From h_0 - h = C²/2 = ∫v dp along p vⁿ = const; mean static pressure at the leading edge shown. 0.7.3 used the ideal-gas T-p isentrope with cp/cv at suction")
    rec.sym(**{"p_{01}": ("Stage inlet total pressure", "Pa"), "T_{01}": ("Stage inlet total temperature", "K"), r"\Delta h_0": ("Euler work done up to the station", "J/kg"),
               "Z_1": ("Compressibility at the stage inlet", "-"), r"n_{s1}": ("Isentropic exponent at the stage inlet", "-"), r"\eta": ("Stage efficiency", "-"),
               "c_p": ("Isobaric heat capacity (suction)", "J/(kg K)"), "v_0": ("Total specific volume", "m³/kg"), r"\rho_0": ("Total density", "kg/m³")})
    Mr = raw["Mrel"]
    im, jm = np.unravel_index(int(np.argmax(Mr)), Mr.shape)
    rec.step("Peak relative Mach number", r"M_{rel} = \frac{W}{a},\quad a = \sqrt{n_s\,p\,v}",
             {"W": (raw["W"][im, jm], "m/s"), "n_s": stn["n_s"][im], "p": (raw["p_bara"][im, jm] * 1e5, "Pa"), r"\rho": (raw["rho"][im, jm], "kg/m³")}, float(Mr.max()), "", "M_{rel}",
             note=f"Highest over the meridional grid (station {im}, streamline {jm}); real-gas speed of sound {raw['a'][im, jm]:.1f} m/s (0.7.3: √(k Z R T) with cp/cv)",
             ui=["Max relative Mach number < 0.9", "Max relative Mach number"])
    d0, d1 = st["diffuser"][0], st["diffuser"][-1]
    b = imp["b2_mm"] / 1e3
    fr = st["friction"]
    if fr["mu"]:
        rec.step("Diffuser Reynolds number", r"Re = \frac{\rho\,C\,D_h}{\mu},\quad D_h = 2\,b", {r"\rho": (d0["rho"], "kg/m³"), "C": (d0["C"], "m/s"),
                 "b": (b, "m"), r"\mu": (fr["mu"], "Pa·s")}, fr["re_in"], "", "Re",
                 note=f"At the diffuser inlet; {fr['re_out']:.3g} at the exit. Viscosity from the gas model (Lee-Gonzalez-Eakin) at the diffuser inlet state")
        rec.step("Wall friction coefficient", r"\frac{1}{\sqrt{f}} = -2\log_{10}\left(\frac{k_s/D_h}{3.7} + \frac{2.51}{Re\sqrt{f}}\right),\quad c_f = \frac{f}{4}",
                 {"Re": fr["re_in"], "k_s": (fr["ks_m"], "m"), "D_h": (fr["dh_m"], "m")}, fr["cf_in"], "", "c_f",
                 note=f"Colebrook-White, fully developed turbulent channel flow between the two walls (the wall boundary layers fill a narrow "
                      f"vaneless diffuser within a short distance of the tip), smooth to fully rough. c_f {fr['cf_in']:.5f} at the inlet, "
                      f"{fr['cf_out']:.5f} at the exit, mean {st['cf_mean']:.5f} (0.7.3: fixed 0.005)")
        rec.sym(**{"Re": ("Reynolds number on the hydraulic diameter", "-"), "D_h": ("Hydraulic diameter of the diffuser channel", "m"),
                   r"\mu": ("Gas dynamic viscosity", "Pa·s"), "k_s": ("Equivalent sand-grain wall roughness", "m"), "f": ("Darcy friction factor", "-")})
    rec.step("Vaneless diffuser", r"\frac{d(r c_u)}{dr} = -\frac{c_f\,r\,C\,c_u}{b\,c_m},\quad \frac{dp_0}{dr} = -\frac{c_f\,\rho\,C^3}{c_m\,b}",
             {"c_f": st["cf_mean"], "b": (b, "m"), r"\dot m": (gas["mdot"], "kg/s")}, d1["alpha_deg"], "°", r"\alpha",
             note=f"Marched outward in {fr['steps']} radial steps to 1.6 r₂, 4 passes per step for density, c_f from the local Reynolds number "
                  f"(mean shown); exit flow angle shown (inlet {d0['alpha_deg']:.1f}°)")
    rec.step("Pressure recovery", r"C_p = \frac{p - p_2}{p_{0,2} - p_2}", {"p": (d1["p_bara"] * 1e5, "Pa"), "p_2": (d0["p_bara"] * 1e5, "Pa"), "p_{0,2}": (d0["p0_bara"] * 1e5, "Pa")},
             st["cp_recovery"], "", r"C_p")
    rec.step("Diffuser loss", r"\zeta = \frac{p_{0,2} - p_{0,3}}{p_{0,2} - p_2}", {"p_{0,2}": (d0["p0_bara"] * 1e5, "Pa"), "p_{0,3}": (d1["p0_bara"] * 1e5, "Pa"), "p_2": (d0["p_bara"] * 1e5, "Pa")},
             st["loss_coefficient"], "", r"\zeta")
    rec.sym(**{"p_2": ("Static pressure at the diffuser inlet", "Pa"), "p_{0,2}": ("Total pressure at the diffuser inlet", "Pa"), "p_{0,3}": ("Total pressure at the diffuser exit", "Pa")})
    rec.step("Diffuser inlet flow angle", r"\alpha_c = 4 + 85\,b/r_2 \;(8 \ldots 22°)", {"b": (b, "m"), "r_2": (imp["D2_mm"] / 2e3, "m")},
             st["alpha2_deg"], "°", r"\alpha", note=f"Critical angle {st['stall']['alpha_crit_deg']:.1f}°; the diffuser inlet angle must be larger", ui="Diffuser inlet angle above stall angle at design")
    rec.step("Rotating-stall onset flow", r"\alpha(q) = \arctan\frac{c_m\,q}{\sigma_s U_2 - c_m\,q\cot\beta_{2b}} = \alpha_c",
             {r"\alpha_c": (st["stall"]["alpha_crit_deg"], "°"), r"\sigma_s": imp["slip_factor"], "U_2": (mer["U2"], "m/s")}, st["stall"]["stall_q_frac"], "", "q",
             note="Flow fraction where the diffuser inlet angle first reaches the critical angle (scan from 40 % to 130 %)", ui="Rotating-stall onset at or below 75 % of design flow")
    rec.sym(**{r"\sigma_s": ("Slip factor", "-"), "U_2": ("Tip speed", "m/s"), r"\beta_{2b}": ("Exit blade angle from tangential", "rad")})
    rec.step("Volute radial force", r"F_r = 0.36\,|1 - q^2|\,\Delta p\,D_2\,b", {r"\Delta p": (dp, "Pa"), "D_2": (imp["D2_mm"] / 1e3, "m"), "b": (b, "m"), "q": 1.0},
             st["volute_force_design_n"], "N", "F_r", note="Near zero at design flow, rising toward low and high flow")
    rec.step("Cascade panel method", r"\sum_j \Gamma_j\,\mathbf{v}_{ij}\cdot\mathbf{n}_i = -\mathbf{V}_m\cdot\mathbf{n}_i,\quad V_{y2} = V_{y1} + \frac{\sum\Gamma_j}{s}",
             {"N_p": cas["panels"], r"\sigma": cas["solidity"], r"\alpha_1": (cas["inlet_flow_deg"], "°"), r"\Delta V_y": cas["residual"]}, cas["exit_flow_deg"], "°", r"\alpha_2",
             note=f"Lumped vortices at quarter panel, control points at three-quarter panel, periodic row kernel; {cas['iterations']} passes on the mean velocity")
    rec.sym(**{r"\mathbf{v}_{ij}": ("Velocity at point i from a row of unit vortices at j", "1/m"), r"\mathbf{n}_i": ("Panel normal", "-"),
               r"\mathbf{V}_m": ("Vector-mean of inlet and exit velocity", "-"), r"V_{y1}": ("Inlet tangential velocity / axial velocity", "-")})
    rec.step("Vane loading", r"\Delta C_p = \frac{2\,\Gamma_j}{\Delta l_j\,|V_m|}", {"N_p": cas["panels"]}, max(cas["dcp"]), "", r"\Delta C_p", note="Peak over the chord")
    rec.sym(**{r"\Delta l_j": ("Panel length", "-"), "|V_m|": ("Mean velocity magnitude", "-")})
    rec.step("Turning", r"\alpha_1 - \alpha_2", {r"\alpha_1": (cas["inlet_flow_deg"], "°"), r"\alpha_2": (cas["exit_flow_deg"], "°")}, cas["turning_deg"], "°")
    rec.step("Convergence (cascade)", r"\Delta V_y = |V_{y2}^{new} - V_{y2}| \le 10^{-6}", {"N_p": cas["panels"]}, cas["residual"], "", r"\Delta V_y",
             note=f"{cas['iterations']} passes (stop at 1e-7); attention up to 1e-4, fail above",
             ui=[f"Cascade panel solution converged (dVy <= {CAS_TOL:g})", "Cascade convergence"])
    if gs:
        rec.sym(**{r"\phi_{1,2,3}": ("Output on the fine, medium and coarse grid", "-"), "h": ("Representative cell size (N cells)^-1/2", "-"),
                   "r_{21}": ("Grid refinement ratio h_2 / h_1", "-"), "r_{32}": ("Grid refinement ratio h_3 / h_2", "-"), "p": ("Apparent order of accuracy", "-"),
                   r"\phi_{ext}": ("Richardson-extrapolated value (zero cell size)", "-"), "GCI": ("Grid convergence index of the fine grid", "%"),
                   "e_{21}": ("phi_2 - phi_1", "-"), "e_{32}": ("phi_3 - phi_2", "-"), "s": ("sign(e_32 / e_21)", "-")})
        lv = gs["levels"]
        rec.step("Grid study", r"h = N^{-1/2},\quad r_{21} = h_2/h_1,\; r_{32} = h_3/h_2",
                 {"N_1": lv[2]["cells"], "N_2": lv[1]["cells"], "N_3": lv[0]["cells"]}, gs["r21"], "", "r_{21}",
                 note=f"Base grid x 1 (coarse, the result shown), x 1.5 (medium), x 2.25 (fine) in every direction: quasi-orthogonals × streamlines "
                      f"{lv[0]['grid']}, {lv[1]['grid']}, {lv[2]['grid']}; diffuser steps and cascade panels refined alike. r32 = {gs['r32']:.3f}. "
                      f"Extra solves {gs['elapsed_s']:.2f} s")
        rec.sym(**{"N_1": ("Cells, fine grid", "-"), "N_2": ("Cells, medium grid", "-"), "N_3": ("Cells, coarse grid", "-")})
        for row_i, o in enumerate(gs["outputs"]):
            rec.step(f"GCI · {o['label']}", r"p = \frac{\left|\ln|e_{32}/e_{21}| + \ln\frac{r_{21}^p - s}{r_{32}^p - s}\right|}{\ln r_{21}},\quad "
                     r"\phi_{ext} = \frac{r_{21}^p\phi_1 - \phi_2}{r_{21}^p - 1},\quad GCI = \frac{1.25\,|(\phi_1-\phi_2)/\phi_1|}{r_{21}^p - 1}",
                     {r"\phi_1": o["fine"], r"\phi_2": o["medium"], r"\phi_3": o["coarse"], "r_{21}": gs["r21"], "r_{32}": gs["r32"], "p": o["order"]},
                     o["gci_pct"], "%", "GCI", row=row_i,
                     note=f"Apparent order {o['order']:.2f} (used {o['order_used']:.2f}, held between 0.5 and the formal order 2); extrapolated "
                          f"{o['extrapolated']:.5g} {o['unit']}; the base (coarse) grid is {o['base_error_pct']:.2f} % from it"
                          + ("; oscillatory convergence (s < 0): band indicative only" if o["oscillating"] else ""),
                     ui=[f"Grid convergence index (fine grid) <= {GCI_LIMIT_PCT:g} %", "Grid convergence index"] if o["label"] == gs["governing"] else "")


def export_zip(imp: dict, res: dict, project_name: str) -> bytes:
    """Geometry (TurboGrid-style hub / shroud / mid-span camber curves in mm, x y z) and boundary conditions for a full CFD run."""
    mer, g = res["meridional"], res["gas"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nm, key in (("hub.curve", "hub_mm"), ("shroud.curve", "shroud_mm")):
            z.writestr(nm, "# x y z (mm), meridional contour at theta = 0\n" + "\n".join(f"{r:.4f} 0.0000 {zz:.4f}" for r, zz in mer[key]))
        pl = res["blade_to_blade"]["plan"]
        ns = len(mer["r_mm"][0])
        i0, i1 = mer["i_le"], mer["i_te"]
        rr = [row[ns // 2] for row in mer["r_mm"][i0:i1 + 1]]
        zz = [row[ns // 2] for row in mer["z_mm"][i0:i1 + 1]]
        prof = [f"{r * math.cos(y / r):.4f} {r * math.sin(y / r):.4f} {z_:.4f}" for r, z_, y in zip(rr, zz, pl["y_ps_mm"])]
        z.writestr("profile.curve", "#Profile 1 (mid-span camber, mm)\n" + "\n".join(prof))
        z.writestr("boundary_conditions.txt", "\n".join([
            f"Project: {project_name}, impeller {res['impeller']}", f"Rotational speed: {mer['rpm']:.1f} rpm", f"Blades: {imp['blades']}",
            f"Inlet total pressure: {g['p01'] / 1e5:.4f} bara", f"Inlet total temperature: {g['T01']:.2f} K", f"Mass flow (full wheel): {g['mdot']:.4f} kg/s",
            f"Mass flow per passage: {g['mdot'] / imp['blades']:.5f} kg/s", f"Gas: R {g['R']:.2f} J/kg K, cp {g['cp']:.1f} J/kg K, k {g['k']:.4f}, Z {g['Z']:.4f}",
            "Outlet: mass flow or average static pressure at the diffuser exit", "Walls: hub and blade rotating, shroud stationary (shrouded impeller: shroud rotating)",
            "Turbulence: SST k-omega, y+ ~ 1 on walls; periodic boundaries at +/- 180/Z deg"]))
        z.writestr("meridional_field.csv", "qo,streamline,r_mm,z_mm,Wm,W,C,Mrel,p_bara,T_c\n" + "\n".join(
            f"{i},{j},{mer['r_mm'][i][j]},{mer['z_mm'][i][j]},{mer['Wm'][i][j]},{mer['W'][i][j]},{mer['C'][i][j]},{mer['Mrel'][i][j]},{mer['p_bara'][i][j]},{mer['T_c'][i][j]}"
            for i in range(len(mer["r_mm"])) for j in range(ns)))
        z.writestr("README.txt", "CentriForge CFD-lite export. Curves: TurboGrid-style point lists (x y z in mm). The camber line is the mid-span "
                   "streamline from the CFD-lite blade-to-blade solution; add the blade thickness distribution in the mesher. Boundary conditions "
                   "are for the design point of the stage.")
    return buf.getvalue()
