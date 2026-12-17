"""Bearing supports (pedestal / casing) of the lateral rotor model: stated or estimated stiffness, damping and mass.

The oil film and the support act in series. The support is a single-degree-of-freedom mass-spring-damper per direction
(isotropic), reduced at the synchronous frequency Omega:

    Z_s = k_s (1 + i eta) + i Omega c_s - m_s Omega^2,
    Z_eff = Z_b - Z_b (Z_b + Z_s I)^-1 Z_b          (2 x 2 complex; Z_b = K_b + i Omega C_b, film coefficients)

so K_eff = Re Z_eff and C_eff = Im Z_eff / Omega. At the synchronous crossing (critical speeds, unbalance response) this
is exact for the 1-DOF pedestal; for non-synchronous modes (Campbell, stability) the support is evaluated at the spin
speed, the usual simplification when the pedestal is not a separate model degree of freedom (API 684 2nd ed. guidance:
support flexibility matters when the support stiffness is below about 3.5 x the bearing stiffness).

Estimate when nothing is stated (a bearing housing carried by the casing end cover):
    k_s = 0.05 E D_j       about 1 GN/m for a 100 mm journal, mid-range of the 0.5-2 GN/m typical of the bearing supports of
                           between-bearing compressors in rotordynamic practice; the housing stiffness scales with its size
    m_s = rho pi/4 ((2.5 D_j)^2 - D_j^2) 1.5 L_j      the housing ring around the bearing (participating mass)
    eta = 0.03             structural loss factor of a bolted steel housing
"""

from __future__ import annotations

import math

import numpy as np

E_STEEL = 2.07e11
RHO_STEEL = 7850.0
K_FACTOR = 0.05          # k_s = K_FACTOR * E * D_j
LOSS_FACTOR = 0.03


def support_params(design, journal_d: float, journal_len: float) -> dict:
    """Support stiffness, damping and mass with where each comes from. model: rigid / stated / estimated."""
    model = getattr(design, "support_model", None)
    ks_stated = float(getattr(design, "support_stiffness_n_m", 0) or 0)
    if model is None:
        model = "stated" if ks_stated > 0 else "estimated"
    if model == "rigid":
        return {"model": "rigid", "k_n_m": 0.0, "c_n_s_m": 0.0, "m_kg": 0.0, "eta": 0.0,
                "k_source": "rigid (chosen)", "m_source": "-", "c_source": "-",
                "text": "Bearing supports rigid (chosen): pedestal / casing flexibility not modelled"}
    k_est = K_FACTOR * E_STEEL * journal_d
    m_est = RHO_STEEL * math.pi / 4 * ((2.5 * journal_d) ** 2 - journal_d**2) * 1.5 * journal_len
    ms_stated = getattr(design, "support_mass_kg", None)
    cs_stated = float(getattr(design, "support_damping_n_s_m", 0) or 0)
    if model == "stated" and ks_stated > 0:
        k, k_src = ks_stated, "stated"
    else:
        k, k_src = k_est, f"estimated: k_s = {K_FACTOR:g} E D_j = {K_FACTOR:g} x {E_STEEL / 1e9:.0f} GPa x {journal_d * 1e3:.0f} mm"
        if model == "stated":
            k_src += " (no stiffness stated)"
    if ms_stated is not None:
        m, m_src = float(ms_stated), "stated"
    else:
        m, m_src = m_est, (f"estimated: housing ring OD 2.5 D_j, length 1.5 L_j ({journal_d * 1e3:.0f} / {journal_len * 1e3:.0f} mm)")
    if cs_stated > 0:
        c, eta, c_src = cs_stated, 0.0, "stated"
    else:
        c, eta, c_src = 0.0, LOSS_FACTOR, f"estimated: structural loss factor {LOSS_FACTOR:g}"
    txt = (f"Bearing supports flexible: k_s {k:.3g} N/m ({k_src}), m_s {m:.0f} kg ({m_src}), "
           + (f"c_s {c:.3g} N s/m (stated)" if c else f"loss factor {eta:g} (estimated)")
           + "; in series with the oil film, reduced at the running speed")
    return {"model": "stated" if k_src == "stated" else "estimated", "k_n_m": k, "c_n_s_m": c, "m_kg": m, "eta": eta,
            "k_source": k_src, "m_source": m_src, "c_source": c_src, "k_estimate_n_m": k_est, "m_estimate_kg": m_est, "text": txt}


def series(rows: list[dict] | dict, w: np.ndarray, sp: dict | None) -> dict:
    """Film coefficients (rows per speed, or {key: array}) in series with the support at each speed w (rad/s, synchronous)."""
    keys = ("kxx", "kxy", "kyx", "kyy", "cxx", "cxy", "cyx", "cyy")
    out = {k: np.array([r[k] for r in rows], dtype=float) for k in keys} if isinstance(rows, list) else {k: np.asarray(rows[k], float) for k in keys}
    if not sp or sp.get("model") == "rigid" or not sp.get("k_n_m"):
        return out
    w = np.maximum(np.asarray(w, float), 1e-9)
    Zb = np.empty((w.size, 2, 2), dtype=complex)
    for a, i in (("x", 0), ("y", 1)):
        for b, j in (("x", 0), ("y", 1)):
            Zb[:, i, j] = out["k" + a + b] + 1j * w * out["c" + a + b]
    zs = sp["k_n_m"] * (1 + 1j * sp.get("eta", 0.0)) + 1j * w * sp.get("c_n_s_m", 0.0) - sp.get("m_kg", 0.0) * w**2
    A = Zb + zs[:, None, None] * np.eye(2)[None]
    Ze = Zb - Zb @ np.linalg.solve(A, Zb)
    for a, i in (("x", 0), ("y", 1)):
        for b, j in (("x", 0), ("y", 1)):
            out["k" + a + b] = Ze[:, i, j].real
            out["c" + a + b] = Ze[:, i, j].imag / w
    return out
