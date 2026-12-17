"""Lateral stability per the structure of API 617-2022 6.8.4 (Level I / Level II).

* Level I: anticipated aerodynamic cross-coupling per impeller
  qA = HP Bc C / (Dc Hc Nr) (rho_d / rho_s), Bc = 3, C = 9.55 (HP kW, Dc and
  Hc mm, Nr rpm; qA kN/mm), summed to QA and applied at mid-span. The
  sensitivity sweep of the first forward log decrement against applied
  cross-coupling gives Q0 (zero log dec) and deltaA (log dec at QA).
  Screening: Q0/QA, deltaA and the CSR vs average gas density chart.
* Level II: rotor + bearings (delta_b), then with the eye-seal and balance
  piston labyrinth coefficients at the minimum and maximum seal clearance
  (delta_f).

Labyrinth coefficients: one-control-volume bulk-flow model (Childs &
Scharrer 1986 structure; isothermal, Neumann leakage with Chaplygin flow
coefficient and Neumann carry-over (0.7.10, the same equation as the seal
module's leakage), Blasius wall shear), solved per cavity for the
circumferential pressure and swirl perturbations at whirl frequencies 0 and
Omega; teeth on the stator or on the rotor (the toothed surface sees the
cavity walls). Damper seals (hole-pattern, honeycomb, pocket damper; 0.7.10,
seals.damper) have strongly frequency-dependent coefficients: Level II then
evaluates them at the whirl frequency of the first forward mode, iterating
the eigenvalue solution until that frequency settles. It is an estimate for
screening: replace with vendor seal coefficients for design.
The Level I region A/B boundary is a digitised approximation of the API
chart and must be checked against the licensed edition.
"""

from __future__ import annotations

import math

import numpy as np
from scipy.optimize import brentq

from compsuite.rotordynamics import fe
from compsuite.seals import damper
from compsuite.seals.seals import neumann_carry_over, neumann_flux

BC, C_API = 3.0, 9.55
# (average gas density kg/m3, CSR) points of the region A / B boundary (region B above).
SCREENING_BOUNDARY = [(0.0, 3.5), (16.0, 3.5), (60.0, 2.5), (200.0, 2.5)]


def anticipated_qa_kn_mm(power_kw: float, dc_mm: float, hc_mm: float, nr_rpm: float, rho_d: float, rho_s: float,
                         bc: float = BC, c: float = C_API) -> float:
    """API 617-2022 6.8.4.7 anticipated cross-coupling of one impeller (kN/mm)."""
    return power_kw * bc * c / (dc_mm * hc_mm * nr_rpm) * (rho_d / rho_s) * 1e3


def screening_boundary_csr(rho_avg: float) -> float:
    xs, ys = zip(*SCREENING_BOUNDARY)
    return float(np.interp(rho_avg, xs, ys))


def level1_screening(q0_over_qa: float | None, delta_a: float, csr: float, rho_avg: float, logdec_min: float = 0.1) -> dict:
    region = "B" if csr > screening_boundary_csr(rho_avg) else "A"
    r = q0_over_qa if q0_over_qa is not None else math.inf
    reasons = []
    if r < 2.0:
        reasons.append("Q0/QA < 2")
    if delta_a < logdec_min:
        reasons.append(f"deltaA < {logdec_min:g}")
    if 2.0 <= r < 10.0 and region == "B":
        reasons.append("2 <= Q0/QA < 10 in region B")
    return {"region": region, "boundary_csr": screening_boundary_csr(rho_avg), "level2_required": bool(reasons),
            "reasons": reasons}


# ------------------------------------------------------------------ labyrinth seal coefficients
def labyrinth_coefficients(R: float, cr: float, n_teeth: int, pitch: float, height: float, p_in: float, p_out: float,
                           rt: float, mu: float, omega: float, swirl_in: float, whirl: float | None = None,
                           teeth_on: str = "stator") -> dict:
    """Direct/cross-coupled stiffness K, k (N/m) and damping C, c (N s/m) of a
    see-through labyrinth, teeth on the stator (default) or on the rotor. rt = p / rho of the gas (Z R T)."""
    n = n_teeth - 1
    if n < 1 or p_in <= p_out:
        return {"K": 0.0, "k": 0.0, "C": 0.0, "c": 0.0, "leakage_kg_s": 0.0}
    q0, pl, _ = neumann_flux(p_in, p_out, rt, cr, n_teeth, neumann_carry_over(n_teeth, cr, pitch))
    p = np.array(pl)
    rho = p / rt
    A = (height + cr) * pitch
    dh = 2 * (height + cr) * pitch / (height + cr + pitch)
    # Wetted lengths per cavity: the toothed surface carries the two tooth flanks as well
    a_r, a_s = (pitch, pitch + 2 * height) if teeth_on != "rotor" else (pitch + 2 * height, pitch)
    nb, mb = 0.079, -0.25
    U = R * omega

    def tau(rho_i, u):
        return 0.5 * rho_i * u * abs(u) * nb * (max(abs(u), 1e-9) * dh * rho_i / mu) ** mb

    V = np.zeros(n_teeth + 1)
    V[0] = swirl_in * U
    for i in range(1, n_teeth):
        f = lambda v: q0 * (v - V[i - 1]) - tau(rho[i], U - v) * a_r + tau(rho[i], v) * a_s
        V[i] = brentq(f, -abs(U) - abs(V[0]) - 1, abs(U) + abs(V[0]) + 1)

    def forces(W):
        # Unknowns: P_1..P_n, Vp_1..Vp_n; clearance perturbation H = -1 (unit displacement).
        H = -1.0
        M = np.zeros((2 * n, 2 * n), complex)
        b = np.zeros(2 * n, complex)
        gu = q0 * p[:-1] / (p[:-1] ** 2 - p[1:] ** 2)  # tooth j (between cavity j-1 and j), j = 1..N -> index j-1
        gd = q0 * p[1:] / (p[:-1] ** 2 - p[1:] ** 2)
        for i in range(1, n + 1):
            r, ip, iv = i - 1, i - 1, n + i - 1
            s = 1j * (V[i] / R - W)
            # continuity: (A/rt) s P + rho Lc s H + i rho A Vp / R + q'_{i+1} - q'_i = 0
            M[r, ip] += A / rt * s
            M[r, iv] += 1j * rho[i] * A / R
            b[r] -= rho[i] * pitch * s * H
            M[r, ip] += gu[i]  # q'_{i+1} = q0 H/cr + gu P_i - gd P_{i+1}
            if i < n:
                M[r, ip + 1] -= gd[i]
            M[r, ip] += gd[i - 1]  # - q'_i = -(q0 H/cr + gu P_{i-1} - gd P_i)
            if i > 1:
                M[r, ip - 1] -= gu[i - 1]
            # momentum: rho A s Vp + q0 (Vp_i - Vp_{i-1}) + (V_i - V_{i-1}) q'_i + (A/R) i P - dtau = 0
            m = n + i - 1
            ur, us = U - V[i], V[i]
            tr, ts = tau(rho[i], ur), tau(rho[i], us)
            M[m, iv] += rho[i] * A * s + q0 + tr * a_r * (2 + mb) / (ur if abs(ur) > 1e-9 else 1e-9) \
                + ts * a_s * (2 + mb) / (us if abs(us) > 1e-9 else 1e-9)
            if i > 1:
                M[m, iv - 1] -= q0
            dv = V[i] - V[i - 1]
            M[m, ip] += 1j * A / R - dv * gd[i - 1] - (1 + mb) / p[i] * (tr * a_r - ts * a_s)
            if i > 1:
                M[m, ip - 1] += dv * gu[i - 1]
            b[m] -= dv * q0 * H / cr
        x = np.linalg.solve(M, b)
        P = x[:n].sum()
        return -math.pi * R * pitch * P.real, math.pi * R * pitch * P.imag

    W = omega if whirl is None else whirl
    fr0, ft0 = forces(0.0)
    fr1, ft1 = forces(W)
    K, k = -fr0, ft0
    c = (-fr1 - K) / W if W else 0.0
    C = (k - ft1) / W if W else 0.0
    return {"K": float(K), "k": float(k), "C": float(C), "c": float(c), "leakage_kg_s": float(q0 * 2 * math.pi * R),
            "swirl_exit_ratio": float(V[n] / U) if U else 0.0}


def seal_supports(seal_rows: list[dict]) -> list[fe.Support]:
    return [fe.Support(s["label"], s["z_m"], fe.constant_support(kxx=s["K"], kyy=s["K"], kxy=s["k"], kyx=-s["k"],
                                                                 cxx=s["C"], cyy=s["C"], cxy=s["c"], cyx=-s["c"]), "seal")
            for s in seal_rows]


def seal_inventory(stages: list[dict], impellers: list[dict], seals: dict, rotor: dict, sd) -> list[dict]:
    """Eye seals (one per impeller), the division wall (back-to-back) and the balance piston, with pressures, nominal radial
    clearance and seal type (labyrinth or damper seal)."""
    out = []
    swirl_eye = 0.0 if getattr(sd, "swirl_brakes", False) else getattr(sd, "pre_swirl_ratio", 0.5)
    swirl_bp = 0.0 if getattr(sd, "balance_piston_swirl_brake", True) else getattr(sd, "pre_swirl_ratio", 0.5)
    for st, imp, lab, z in zip(stages, impellers, seals["labyrinths"], rotor["impeller_z_m"]):
        p_in = st["P_in_bara"] * 1e5
        # upstream / downstream of the eye seal as the seal module has them (front cavity to eye static, 0.7.4)
        p_up, p_dn = (lab["eye_p_up_bara"] * 1e5, lab["eye_p_down_bara"] * 1e5) if "eye_p_up_bara" in lab else \
            (p_in + 0.6 * (st["P_out_bara"] * 1e5 - p_in), p_in)
        out.append({"label": f"Eye seal {lab['stage']}", "kind": "eye", "z_m": z - 0.25 * imp["b2_mm"] / 1e3,
                    "radius_m": lab["eye_diameter_mm"] / 2e3, "clearance_m": lab["eye_clearance_mm"] / 1e3,
                    "teeth": sd.labyrinth_teeth, "p_in": p_up, "p_out": p_dn, "rt": p_in / st["rho_in"], "swirl": swirl_eye,
                    "seal_type": "labyrinth"})
    zdw = next(((x["z0_m"] + x["z1_m"]) / 2 for x in rotor.get("sections", []) if x["label"] == "Division wall"), None)
    for ss in seals.get("section_seals") or []:
        if ss["kind"] == "division_wall" and zdw is not None and ss["p_up_bara"] > ss["p_down_bara"]:
            out.append({"label": "Division wall", "kind": "division_wall", "z_m": zdw, "radius_m": ss["diameter_mm"] / 2e3,
                        "clearance_m": ss["clearance_mm"] / 1e3, "teeth": ss["teeth"], "p_in": ss["p_up_bara"] * 1e5,
                        "p_out": ss["p_down_bara"] * 1e5, "rt": ss.get("rt") or stages[-1]["P_out_bara"] * 1e5 / stages[-1]["rho_out"],
                        "swirl": swirl_bp, "seal_type": ss.get("seal_type", "labyrinth"), "length_m": (ss.get("length_mm") or 0) / 1e3 or None})
    bp = seals["balance_piston"]
    zb = next((m["z_m"] for m in rotor["masses"] if m["kind"] == "balance_piston"), None)
    if zb is not None and stages and bp.get("present", True):
        out.append({"label": "Balance piston", "kind": "balance_piston", "z_m": zb, "radius_m": bp["diameter_mm"] / 2e3,
                    "clearance_m": bp["clearance_mm"] / 1e3, "teeth": sd.balance_piston_teeth,
                    "p_in": (bp.get("p_up_bara") or stages[-1]["P_out_bara"]) * 1e5, "p_out": stages[0]["P_in_bara"] * 1e5,
                    "rt": bp.get("rt") or stages[-1]["P_out_bara"] * 1e5 / stages[-1]["rho_out"], "swirl": swirl_bp,
                    "seal_type": bp.get("seal_type", "labyrinth"), "length_m": (bp.get("length_mm") or 0) / 1e3 or None})
    return out


_DAMPER_BASE: dict = {}


def _damper_base(s: dict, cr: float, omega: float, sd):
    """Zeroth-order (steady) flow of a damper seal, cached per seal, clearance and speed (it does not depend on whirl)."""
    L = s.get("length_m") or s["teeth"] * sd.labyrinth_pitch_mm / 1e3
    geo = damper.geometry(s["seal_type"], s["radius_m"], cr, L, sd)
    mu = getattr(sd, "gas_viscosity_pa_s", 1.3e-5)
    key = (s["seal_type"], round(s["radius_m"], 7), round(cr, 9), round(L, 7), round(s["p_in"], 1), round(s["p_out"], 1), round(s["rt"], 3),
           round(omega, 4), s["swirl"], tuple(sorted((k, v) for k, v in geo.items() if k != "kind")), mu)
    if key not in _DAMPER_BASE:
        if len(_DAMPER_BASE) > 512:
            _DAMPER_BASE.clear()
        _DAMPER_BASE[key] = (geo, damper.steady(geo, s["p_in"], s["p_out"], s["rt"], mu, omega, s["swirl"]))
    return _DAMPER_BASE[key]


def seal_coefficients(s: dict, cr: float, omega: float, sd, whirl: float | None = None) -> dict:
    """K, k, C, c of one inventory seal at radial clearance cr. Labyrinths: K, k at zero whirl, C, c from the whirl at
    `whirl` (running speed by default; their coefficients change little with frequency). Damper seals: all four at `whirl`
    (forward / backward circular orbits), plus C_eff = C - k / whirl."""
    W = omega if whirl is None else whirl
    if s.get("seal_type", "labyrinth") == "labyrinth":
        mu = getattr(sd, "gas_viscosity_pa_s", 1.3e-5)
        h = getattr(sd, "labyrinth_tooth_height_mm", 3.5) / 1e3
        on = "rotor" if getattr(sd, "labyrinth_type", "teeth_on_stator") in ("teeth_on_rotor", "abradable") else "stator"
        co = labyrinth_coefficients(s["radius_m"], cr, s["teeth"], sd.labyrinth_pitch_mm / 1e3, h, s["p_in"], s["p_out"], s["rt"], mu, omega,
                                    s["swirl"], W, teeth_on=on)
        co["C_eff"] = co["C"] - co["k"] / W if W else co["C"]
        co["frequency_dependent"] = False
        return co
    geo, base = _damper_base(s, cr, omega, sd)
    mu = getattr(sd, "gas_viscosity_pa_s", 1.3e-5)
    r = damper.coefficients(geo, s["p_in"], s["p_out"], s["rt"], mu, omega, s["swirl"], [max(W, 1e-3 * omega)], base=base)
    row = r["rows"][0]
    return {"K": row["K"], "k": row["k"], "C": row["C"], "c": row["c"], "C_eff": row["C_eff"], "leakage_kg_s": r["leakage_kg_s"],
            "choked": r["choked"], "frequency_dependent": True, "whirl_rad_s": row["whirl_rad_s"]}


def seal_coefficient_table(inventory: list[dict], omega: float, extra_clearance_m: float, sd, damper_whirl: float | None = None) -> list[dict]:
    """Coefficients of every inventory seal at rotor speed omega; damper seals at the whirl frequency damper_whirl (rad/s;
    default the running speed), labyrinths as labyrinth_coefficients has them."""
    rows = []
    for s in inventory:
        co = seal_coefficients(s, s["clearance_m"] + extra_clearance_m, omega, sd, damper_whirl if s.get("seal_type", "labyrinth") != "labyrinth" else None)
        rows.append({"label": s["label"], "kind": s["kind"], "z_m": s["z_m"], "radial_clearance_mm": (s["clearance_m"] + extra_clearance_m) * 1e3,
                     "pre_swirl_ratio": s["swirl"], "seal_type": s.get("seal_type", "labyrinth"), **co})
    return rows


def frequency_sweep(s: dict, omega: float, sd, ratios=(0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0, 1.2, 1.5)) -> list[dict]:
    """K, k, C, c and the effective damping C_eff = C - k/Omega of one seal against whirl frequency (ratio to running speed)."""
    out = []
    for r in ratios:
        w = r * omega
        co = seal_coefficients(s, s["clearance_m"], omega, sd, w)
        out.append({"ratio": r, "f_hz": w / (2 * math.pi), "K": co["K"], "k": co["k"], "C": co["C"], "c": co["c"],
                    "C_eff": co["C"] - co["k"] / w if w else co["C"]})
    return out


def has_damper(inventory: list[dict]) -> bool:
    return any(s.get("seal_type", "labyrinth") != "labyrinth" for s in inventory)


def first_forward_with_seals(model, omega, inv, extra_clearance_m, sd, structural, basis, start_cpm=None, more=()) -> tuple[dict, list[dict]]:
    """First forward mode with the seal coefficients in the rotor. With damper seals the coefficients depend on the whirl
    frequency: they are evaluated at the mode's damped natural frequency, iterating (at most 8 times, to 0.5 %) from the
    frequency without seals."""
    if not has_damper(inv):
        tab = seal_coefficient_table(inv, omega, extra_clearance_m, sd)
        return first_forward(model, omega, seal_supports(tab) + list(more), structural, basis), tab
    f = (start_cpm or first_forward(model, omega, list(more), structural, basis)["freq_cpm"]) * math.pi / 30
    res, tab = None, None
    for _ in range(8):
        tab = seal_coefficient_table(inv, omega, extra_clearance_m, sd, damper_whirl=f)
        res = first_forward(model, omega, seal_supports(tab) + list(more), structural, basis)
        fn = res["freq_cpm"] * math.pi / 30
        if abs(fn - f) <= 5e-3 * f:
            break
        f = 0.5 * (f + fn) if abs(fn - f) > 0.3 * f else fn
    res = dict(res, whirl_cpm=f * 30 / math.pi)
    return res, tab


# ------------------------------------------------------------------ log dec evaluation
def first_forward(model, omega, extra=None, structural=None, basis=None) -> dict:
    res = fe.modal(model, omega, 8, extra, structural, basis)
    fw = [m for m in res["modes"] if m["whirl"] == "forward"] or res["modes"]
    m = min(fw, key=lambda m: m["freq_cpm"])
    return {"logdec": m["logdec"], "freq_cpm": m["freq_cpm"]}


def sensitivity(model, omega, z_q, qa, structural, basis, extra=None) -> dict:
    """Log dec of the first forward mode vs cross-coupling at z_q; Q0 by bracketing + bisection."""
    def ld(q):
        ex = list(extra or []) + [fe.Support("Q", z_q, fe.constant_support(kxy=q, kyx=-q), "cross_coupling")]
        return first_forward(model, omega, ex, structural, basis)["logdec"]
    d0, da = ld(0.0), ld(qa)
    lo, hi = 0.0, max(qa, 1e6)
    while ld(hi) > 0 and hi < 1e10:
        lo, hi = hi, hi * 2
    q0 = None
    if ld(hi) <= 0:
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            lo, hi = (mid, hi) if ld(mid) > 0 else (lo, mid)
            if hi - lo < 2e-3 * hi:
                break
        q0 = 0.5 * (lo + hi)
    qmax = max(2 * qa, 1.25 * (q0 or qa))
    sweep = [(float(q), ld(q)) for q in np.linspace(0, qmax, 11)]
    return {"delta_b": d0, "delta_a": da, "q0_n_m": q0, "sweep": sweep}


def stability_analysis(cases: list[dict], rotor: dict, stages: list[dict] | None, impellers: list[dict] | None,
                       seals: dict | None, project, n_rated: float, n_mcs: float, fcsr: float, qa_fallback: float) -> dict:
    """cases: [{key, label, model, structural, basis}] (one per bearing case)."""
    cr, sd = project.criteria, project.seals
    w = n_mcs * math.pi / 30
    rows = []
    if stages and impellers:
        for st, imp in zip(stages, impellers):
            hc = min(imp["b2_mm"], imp.get("diffuser_width_mm") or imp["b2_mm"])
            q = anticipated_qa_kn_mm(st["power_kw"], imp["D2_mm"], hc, n_rated, st["rho_out"], st["rho_in"])
            rows.append({"impeller": st["index"] + 1, "power_kw": st["power_kw"], "dc_mm": imp["D2_mm"], "hc_mm": hc,
                         "rho_s": st["rho_in"], "rho_d": st["rho_out"], "qa_kn_mm": q})
    QA = sum(r["qa_kn_mm"] for r in rows) * 1e6 if rows else qa_fallback
    rho_avg = float(np.mean([0.5 * (r["rho_s"] + r["rho_d"]) for r in rows])) if rows else 0.0
    zb = rotor["bearing_z_m"]
    z_mid = 0.5 * (zb[0] + zb[-1])
    csr = n_mcs / fcsr if fcsr else None
    dep = getattr(cr, "lateral_logdec_level2_min", None)
    inv = seal_inventory(stages, impellers, seals, rotor, sd) if (stages and impellers and seals) else []
    tol = getattr(sd, "labyrinth_clearance_tolerance_mm", 0.1) / 1e3
    tables = {"min": seal_coefficient_table(inv, w, 0.0, sd), "max": seal_coefficient_table(inv, w, tol, sd)} if inv else {}
    level1, level2 = [], []
    for c in cases:
        m, S, B = c["model"], c["structural"], c["basis"]
        s = sensitivity(m, w, z_mid, QA, S, B)
        ratio = s["q0_n_m"] / QA if (s["q0_n_m"] and QA) else None
        scr = level1_screening(ratio, s["delta_a"], csr or 0.0, rho_avg, cr.lateral_logdec_min)
        level1.append({"case": c["key"], "label": c["label"], "q0_kn_mm": (s["q0_n_m"] or math.nan) / 1e6, "qa_kn_mm": QA / 1e6,
                       "q0_over_qa": ratio, "delta_a": s["delta_a"], "delta_b": s["delta_b"],
                       "sweep_kn_mm": [(q / 1e6, d) for q, d in s["sweep"]], **scr})
        fb = first_forward(m, w, None, S, B)
        row = {"case": c["key"], "label": c["label"], "delta_b": fb["logdec"], "freq_b_cpm": fb["freq_cpm"]}
        for key, tab in tables.items():
            ex = 0.0 if key == "min" else tol
            ff, tab_m = first_forward_with_seals(m, w, inv, ex, sd, S, B, fb["freq_cpm"])
            fq, _ = first_forward_with_seals(m, w, inv, ex, sd, S, B, ff["freq_cpm"],
                                             [fe.Support("QA", z_mid, fe.constant_support(kxy=QA, kyx=-QA), "cross_coupling")])
            vs = []
            for f in np.linspace(0.7, 1.1, 5):
                ws = f * w
                vs.append({"speed_rpm": ws * 30 / math.pi, **first_forward_with_seals(m, ws, inv, ex, sd, S, B, ff["freq_cpm"])[0]})
            if has_damper(inv):
                row[f"seals_at_mode_{key}"] = [{k: r[k] for k in ("label", "seal_type", "K", "k", "C", "c", "C_eff")} for r in tab_m]
                row[f"whirl_{key}_seal_cpm"] = ff.get("whirl_cpm")
            row[f"delta_f_{key}_seal"] = ff["logdec"]
            row[f"freq_f_{key}_seal_cpm"] = ff["freq_cpm"]
            row[f"delta_f_qa_{key}_seal"] = fq["logdec"]
            row[f"vs_speed_{key}_seal"] = vs
        df = [row[k] for k in ("delta_f_min_seal", "delta_f_max_seal") if k in row] or [row["delta_b"]]
        row["delta_f"] = min(df)
        row["pass_api"] = row["delta_f"] > cr.lateral_logdec_min
        row["pass_dep"] = None if dep is None else row["delta_f"] > dep
        level2.append(row)
    sweep = []
    for x in inv:
        if x["kind"] != "eye":
            try:
                sweep.append({"label": x["label"], "seal_type": x.get("seal_type", "labyrinth"), "rows": frequency_sweep(x, w, sd)})
            except (ValueError, ZeroDivisionError, np.linalg.LinAlgError):
                pass
    return {"qa_table": rows, "qa_total_kn_mm": QA / 1e6, "seal_frequency": sweep, "damper_seals": has_damper(inv), "avg_gas_density_kg_m3": rho_avg, "csr": csr, "fcsr_rpm": fcsr,
            "location_z_m": z_mid, "screening_boundary": SCREENING_BOUNDARY, "level1": level1,
            "seal_coefficients": tables, "level2": level2, "logdec_min_api": cr.lateral_logdec_min, "logdec_min_dep": dep,
            "level2_required": any(r["level2_required"] for r in level1),
            "pass": all(r["pass_api"] and r["pass_dep"] is not False for r in level2)}
