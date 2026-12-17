"""0.7.4 speed-ups must not change results.

1. Key results of the built-in examples pinned to the values of the unoptimised 0.7.3 code (examples only, generic data).
2. Each fast path checked against the straightforward computation it replaced:
   - tilting-pad film force: all pads and tilts at once vs pad by pad with scipy's brentq (same algorithm -> same bits),
   - unbalance response: all speeds as one stacked (reduced) system vs one full-size solve per speed,
   - bearing coefficient cache returns the computed values (copies).
"""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy import linalg
from scipy.optimize import brentq

from compsuite.bearings.journal import JournalBearing
from compsuite.core.workflow import run_project
from compsuite.examples import EXAMPLES
from compsuite.rotordynamics import fe

# --------------------------------------------------------------------------- 1. pinned example results
# Values of the 0.7.3 code (before the speed-ups); the 0.7.4 code reproduces them to ~1e-13. The export_gas unbalance
# response values (crit1_af, amax_um_*, bode_peak_um) were re-pinned for the 0.7.4 seal cavity model (side-cavity
# pressures change the labyrinth coefficients), not for the speed-ups. 0.7.10: bearing, rotor and stability pins re-pinned for
# the thermo-hydrodynamic tilting-pad model and the example bearing L/D 0.3 -> 0.4, and for the Neumann labyrinth leakage
# and through-flow cavity rotation (seal coefficients).
PINS = {
    ("export_gas", "full"): {
        "gas_z": 0.9214580502963169, "gas_dew_c": -13.180679240840277, "speed_rpm": 15062.480243866336,
        "shaft_power_kw": 11140.051094678898, "discharge_t_c": 129.9820526584955,
        "brg1_kxx_mcs": 68145673.44573312, "brg1_kyy_mcs": 78294688.72877112, "brg1_cxx_mcs": 52197.591222344774,
        "brg1_cyy_mcs": 55830.121605744134, "brg1_ecc_mcs": 0.2241248653482014, "brg1_hmin_um": 68.70289288442146,
        "brg2_kyy_low": 44617719.233900815, "logdec_qa": 0.30387560208696296, "mode1_cpm": 4827.171806072601,
        "static_max_um": 43.21952414286355,
        "crit1_rpm": 5471.027546355451, "crit1_af": 1.9571585431628837, "amax_um_min": 2.0092760842537616,
        "amax_um_max": 4.222390489629703, "bode_peak_um": 8.578234796579435, "k_mcs_min_clr": 109822169.2458168,
        "q0_n_m": 8518170.736248937,
    },
    ("sour_reinjection", "fast"): {
        "gas_z": 0.9897575825279569, "gas_dew_c": 23.17009352541345, "speed_rpm": 11192.665326126313,
        "shaft_power_kw": 1851.8625703477799, "discharge_t_c": 137.4327651856862,
        "brg1_kxx_mcs": 28664424.623958446, "brg1_kyy_mcs": 41905514.4908853, "brg1_cxx_mcs": 60309.419639211104,
        "brg1_cyy_mcs": 55103.30194830487, "brg1_ecc_mcs": 0.3086428869082945, "brg1_hmin_um": 70.20810099976234,
        "brg2_kyy_low": 49257914.21233617, "logdec_qa": 0.7578785741841726, "mode1_cpm": 3263.850753401502,
        "static_max_um": 87.07023189327734,
    },
}


def _rated(r):
    return list(r["casings"][0]["bearing_rated"].values())[0]


PICK = {
    "gas_z": lambda r: r["gas"]["suction_state"].Z,
    "gas_dew_c": lambda r: r["gas"]["hydrocarbon_dew_point_c"],
    "speed_rpm": lambda r: r["summary"]["speed_rpm"],
    "shaft_power_kw": lambda r: r["summary"]["shaft_power_kw"],
    "discharge_t_c": lambda r: r["summary"]["discharge_temperature_c"],
    "brg1_kxx_mcs": lambda r: _rated(r)["kxx"], "brg1_kyy_mcs": lambda r: _rated(r)["kyy"],
    "brg1_cxx_mcs": lambda r: _rated(r)["cxx"], "brg1_cyy_mcs": lambda r: _rated(r)["cyy"],
    "brg1_ecc_mcs": lambda r: _rated(r)["eccentricity"], "brg1_hmin_um": lambda r: _rated(r)["h_min_m"] * 1e6,
    "brg2_kyy_low": lambda r: list(r["casings"][0]["bearings"]["bearings"].values())[1]["rows"][0]["kyy"],
    "logdec_qa": lambda r: r["summary"]["logdec_with_qa"],
    "mode1_cpm": lambda r: r["casings"][0]["lateral"]["modes_at_mcs"][0]["freq_cpm"],
    "static_max_um": lambda r: r["casings"][0]["static"]["max_deflection_m"] * 1e6,
    "crit1_rpm": lambda r: r["casings"][0]["lateral"]["bearing_cases"][0]["unbalance"][0]["criticals"][0]["speed_rpm"],
    "crit1_af": lambda r: r["casings"][0]["lateral"]["bearing_cases"][0]["unbalance"][0]["criticals"][0]["af"],
    "amax_um_min": lambda r: r["casings"][0]["lateral"]["bearing_cases"][0]["unbalance"][0]["amax_um"],
    "amax_um_max": lambda r: r["casings"][0]["lateral"]["bearing_cases"][-1]["unbalance"][0]["amax_um"],
    "bode_peak_um": lambda r: max(list(r["casings"][0]["lateral"]["bearing_cases"][1]["unbalance"][0]["bode"].values())[0]["amp_pp_um"]),
    "k_mcs_min_clr": lambda r: r["casings"][0]["lateral"]["bearing_cases"][0]["k_at_mcs_n_m"],
    "q0_n_m": lambda r: r["casings"][0]["lateral"]["stability"]["q0_n_m"],
}


@pytest.mark.parametrize("key", list(PINS), ids=[f"{a}-{b}" for a, b in PINS])
def test_examples_match_golden_values(key):
    name, level = key
    r = run_project(EXAMPLES[name]["build"](), level)
    got = {k: float(PICK[k](r)) for k in PINS[key]}
    # Algebraic changes only, and iterative solvers kept on the same path: 1e-6 is a loose bound (observed ~1e-13).
    bad = {k: (got[k], v) for k, v in PINS[key].items() if got[k] != pytest.approx(v, rel=1e-6)}
    assert not bad, bad


# --------------------------------------------------------------------------- 2. fast paths vs reference computations
def _reference_force(b: JournalBearing, x, y, vx, vy, mu, omega):
    """The 0.7.3 pad-by-pad film force: every pad on its own grid, tilt by a 19-point scan + scipy brentq."""
    c = b.clearance
    Fx = Fy = 0.0
    tilts = []

    def pad_force(pad, d):
        lead, trail, pivot = pad
        th = np.linspace(lead, trail, b.n_theta if pivot is None else max(41, b.n_theta // 4))
        if pivot is None:
            h = c - x * np.cos(th) - y * np.sin(th)
            dh_dth = x * np.sin(th) - y * np.cos(th)
        else:
            cp = c / (1 - b.preload)
            h = cp - x * np.cos(th) - y * np.sin(th) - (cp - c) * np.cos(th - pivot) - d * np.sin(th - pivot)
            dh_dth = x * np.sin(th) - y * np.cos(th) + (cp - c) * np.sin(th - pivot) - d * np.cos(th - pivot)
        dh_dt = -vx * np.cos(th) - vy * np.sin(th)
        h = np.maximum(h, 1e-3 * c)
        p = np.maximum(-mu * b.length**3 / (2 * h**3) * (omega * dh_dth + 2 * dh_dt), 0.0)
        M = np.trapezoid(p * np.sin(th - pivot), th) if pivot is not None else 0.0
        return -np.trapezoid(p * np.cos(th), th) * b.R, -np.trapezoid(p * np.sin(th), th) * b.R, M, float(h.min())

    hmin = c
    for pad in b._pads():
        d = None
        if pad[2] is not None:
            f = lambda t, pad=pad: pad_force(pad, t)[2]
            grid = np.linspace(-1.5 * c, 1.5 * c, 19)
            vals = [f(t) for t in grid]
            d = next((brentq(f, grid[i], grid[i + 1], xtol=1e-7 * c) for i in range(18) if vals[i] < 0.0 < vals[i + 1]), None)
            if d is None:
                un = [t for t, v in zip(grid, vals) if v == 0.0]
                d = max(un) if un else 0.0
        tilts.append(d)
        fx, fy, _, hm = pad_force(pad, d)
        Fx, Fy, hmin = Fx + fx, Fy + fy, min(hmin, hm)
    return Fx, Fy, hmin, tilts


@pytest.mark.parametrize("geo", [dict(preload=0.45), dict(preload=0.25, n_pads=4, pad_arc_deg=72, load_between_pads=False),
                                 dict(kind="plain_cylindrical")], ids=["5pad-LBP", "4pad-LOP", "plain"])
def test_vectorised_pad_force_equals_pad_by_pad(geo):
    b = JournalBearing(diameter=0.12, length=0.045, clearance=9e-5, **geo)
    c, mu = b.clearance, 0.012
    for x, y, vx, vy, w in ((0.0, -0.3 * c, 0.0, 0.0, 1200.0), (0.1 * c, -0.55 * c, 0.0, 0.0, 800.0),
                            (0.05 * c, -0.4 * c, 1e-4 * c * 900, -2e-4 * c * 900, 900.0), (0.0, 0.0, 0.0, 0.0, 300.0)):
        Fx, Fy, hmin = b.force(x, y, vx, vy, mu, w)
        rx, ry, rh, rt = _reference_force(b, x, y, vx, vy, mu, w)
        assert (Fx, Fy, hmin) == pytest.approx((rx, ry, rh), rel=1e-12, abs=1e-9)
        assert [t if t is None else pytest.approx(t, rel=1e-12, abs=1e-18) for t in rt] == b._last_tilts


def test_coefficient_cache_returns_the_computed_values():
    b = JournalBearing(diameter=0.1, length=0.03, clearance=7.5e-5, preload=0.45)
    first = b.coefficients(3000.0, 0.015, 1100.0)
    first["kxx"] = -1.0                                  # a caller changing its copy must not change the cache
    again = b.coefficients(3000.0, 0.015, 1100.0)
    fresh = JournalBearing(diameter=0.1, length=0.03, clearance=7.5e-5, preload=0.45)._coefficients(3000.0, 0.015, 1100.0)
    assert again == fresh and again["kxx"] > 0
    # a different clearance is a different bearing
    other = JournalBearing(diameter=0.1, length=0.03, clearance=7.6e-5, preload=0.45).coefficients(3000.0, 0.015, 1100.0)
    assert other["kxx"] != again["kxx"]


def _rotor():
    sup = [fe.Support("A", 0.05, fe.tabulated_support(np.array([200.0, 2000.0]), {
        "kxx": np.array([4e7, 9e7]), "kxy": np.array([1e6, 6e6]), "kyx": np.array([-2e6, -7e6]), "kyy": np.array([5e7, 1.1e8]),
        "cxx": np.array([8e4, 6e4]), "cxy": np.array([0.0, 1e3]), "cyx": np.array([0.0, -1e3]), "cyy": np.array([9e4, 7e4])})),
        fe.Support("B", 1.15, fe.constant_support(kxx=6e7, kyy=7e7, kxy=2e6, kyx=-2e6, cxx=5e4, cyy=6e4))]
    return fe.RotorModel([fe.Section(0, 0.3, 0.07), fe.Section(0.3, 0.9, 0.11, 0.02), fe.Section(0.9, 1.2, 0.07)],
                         [fe.PointMass("disk", 0.6, 80, 1.0, 0.5), fe.PointMass("d2", 0.75, 40, 0.5, 0.25)], sup, 2.1e11, 8e10, 7850)


def test_stacked_unbalance_response_equals_per_speed_solve():
    m = _rotor()
    S = m.assemble_structural()
    M, Ks, G = S
    w = np.linspace(150.0, 2100.0, 13)
    ubs = [{"z": 0.6, "me": 2e-4, "phase_deg": 30.0}, {"z": 0.75, "me": 1e-4, "phase_deg": 200.0}]
    probes = [0.05, 0.6, 1.15]
    full = fe.unbalance_response(m, w, ubs, probes, structural=S)
    B = m.reduction_basis(1000.0, 40, S)
    red = fe.unbalance_response(m, w, ubs, probes, structural=S, basis=B)
    for k, wi in enumerate(w):         # reference: the 0.7.3 per-speed loop on the full and on the reduced model
        Kb, Cb = m.support_matrices(float(wi))
        F = np.zeros(m.ndof, complex)
        for u in ubs:
            i = 4 * m.node_at(u["z"])
            f = u["me"] * wi**2 * np.exp(1j * math.radians(u["phase_deg"]))
            F[i] += f
            F[i + 2] += -1j * f
        q = linalg.solve(Ks + Kb - wi**2 * M + 1j * wi * (Cb + wi * G), F)
        D = B.T @ (Ks + Kb - wi**2 * M) @ B + 1j * wi * (B.T @ Cb @ B + wi * (B.T @ G @ B))
        qr = B @ linalg.solve(D, B.T @ F)
        for p in probes:
            n = m.node_at(p)
            assert full["probes"][f"{p:.4f}"]["x_amp_um"][k] == pytest.approx(abs(q[4 * n]) * 1e6, rel=1e-9)
            assert full["probes"][f"{p:.4f}"]["y_phase_deg"][k] == pytest.approx(np.degrees(np.angle(q[4 * n + 2])), abs=1e-7)
            assert red["probes"][f"{p:.4f}"]["major_um"][k] == pytest.approx(float(fe._major_axis(qr[0::4], qr[2::4])[n] * 1e6), rel=1e-9)
        assert red["deflected_shapes_um"][k] == pytest.approx((fe._major_axis(qr[0::4], qr[2::4]) * 1e6).tolist(), rel=1e-9, abs=1e-12)


def test_support_matrices_unchanged_by_node_cache():
    m = _rotor()
    K, C = m.support_matrices(700.0)
    i = 4 * int(np.argmin(np.abs(m.nodes - 0.05)))
    c = m.supports[0].coefficients(700.0)
    assert K[i, i] == c["kxx"] and K[i, i + 2] == c["kxy"] and K[i + 2, i] == c["kyx"] and C[i + 2, i + 2] == c["cyy"]
    assert np.count_nonzero(K) == 8 and np.count_nonzero(C) == 6

