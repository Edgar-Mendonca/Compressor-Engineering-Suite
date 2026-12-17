"""Tilting-pad journal (finite-length Reynolds, THD) and thrust film models, bearing supports and rotor mass sources.

Reference values: Raimondi & Boyd (1958) full 360 deg journal bearing, L/D = 1 (Reynolds boundary condition); Ocvirk short-bearing
solution (small L/D). The finite-difference solver uses the Guembel (half-Sommerfeld) condition, which carries less load than
the Reynolds condition, so its Sommerfeld numbers are expected to sit somewhat above the Raimondi & Boyd values.
"""

import math

import numpy as np
import pytest

from compsuite.bearings import thrust_film as tf
from compsuite.bearings import tilting_pad as tp
from compsuite.bearings.journal import JournalBearing, bearing_performance
from compsuite.core.model import BearingDesign, Criteria
from compsuite.mechanical.rotor import mass_source
from compsuite.rotordynamics.supports import series, support_params

ISO = (lambda T: (860.0, 1e12))       # rho, cp: practically isothermal film


# ------------------------------------------------------------------ finite-length Reynolds solver
@pytest.mark.parametrize("ecc,s_rb", [(0.2, 0.631), (0.4, 0.264), (0.6, 0.121), (0.8, 0.0446), (0.9, 0.0188)])
def test_full_journal_ld1_vs_raimondi_boyd(ecc, s_rb):
    fd = tp.PadFD(2 * math.pi, 0.5, 1.0, 121, 21)
    P, T = fd.forces(np.array([ecc]), np.array([0.0]))
    w = math.hypot(P[0], T[0])                      # load / (mu omega R^4 / C^2)
    S = 2 * 1.0 / (math.pi * w)                     # Sommerfeld number (mu N / p)(R/C)^2 with L/D = 1
    assert 1.0 < S / s_rb < 1.25


@pytest.mark.parametrize("ecc", [0.2, 0.4, 0.6])
def test_short_bearing_limit_matches_ocvirk(ecc):
    ld = 0.1
    fd = tp.PadFD(2 * math.pi, 0.5, ld, 121, 21)
    P, T = fd.forces(np.array([ecc]), np.array([0.0]))
    L = 2 * ld                                      # R = 1
    w_ocv = L**3 / 4 * ecc / (1 - ecc**2) ** 2 * math.sqrt(math.pi**2 * (1 - ecc**2) + 16 * ecc**2)
    assert math.hypot(P[0], T[0]) / w_ocv == pytest.approx(1.0, abs=0.03)


def test_pad_tilt_equilibrium_and_energy_balance():
    fd = tp.PadFD(math.radians(72), 0.5, 0.5, 61, 17)
    xm = 0.6
    z = fd.tilt(xm)
    _, T = fd.forces(np.array([xm]), np.array([z]))
    assert abs(T[0]) < 1e-8                         # no moment about the pivot
    st = fd.state(xm, z)
    p, h = st["p"], st["h"][:, None]
    qphi = h / 2 - h**3 / 12 * np.gradient(p, fd.phi, axis=0)
    qz = -h**3 / 12 * np.gradient(p, fd.Z, axis=1)
    th = st["theta"]
    out = 2 * np.trapezoid(qphi[-1] * th[-1], fd.Z) + 2 * np.trapezoid(np.maximum(qz[:, -1], 0) * th[:, -1], fd.phi)
    assert out / st["diss"] == pytest.approx(1.0, abs=0.01)   # heat generated = heat carried out (adiabatic film)
    assert st["q_te"] < st["q_le"]                  # side leakage


@pytest.mark.parametrize("pre,W", [(0.0, 50.0), (0.0, 100.0), (0.3, 100.0), (0.3, 200.0)])
def test_tilting_pad_static_stiffness_vs_short_bearing(pre, W):
    """At small L/D and zero excitation frequency the pad-assembly stiffness approaches the short-bearing tilting-pad model."""
    b = JournalBearing(diameter=0.1, length=0.01, clearance=100e-6, n_pads=4, pad_arc_deg=80, preload=pre)
    r = tp.performance(b, W, 1000.0, lambda T: 0.02, ISO, 40.0, 0.0, omega_excite=1e-3)
    c = b.coefficients(W, 0.02, 1000.0)
    assert r["converged"]
    assert r["kyy"] / c["kyy"] == pytest.approx(1.0, abs=0.15)
    assert r["eccentricity"] / c["eccentricity"] == pytest.approx(1.0, abs=0.15)
    assert abs(r["kxy"]) < 1e-6 * r["kxx"]          # a tilting-pad bearing has no static cross-coupling


def test_overloaded_bearing_is_not_converged():
    b = JournalBearing(diameter=0.1, length=0.01, clearance=100e-6, n_pads=4, pad_arc_deg=80, preload=0.0)
    r = tp.performance(b, 2000.0, 1000.0, lambda T: 0.02, ISO, 40.0, 0.0)
    assert not r["converged"]


def _brg():
    return JournalBearing(diameter=0.1, length=0.05, clearance=75e-6, n_pads=5, pad_arc_deg=60, preload=0.25, pivot_offset=0.5)


def test_thd_temperatures_flows_and_carryover():
    b = _brg()
    r = bearing_performance(b, 8000.0, 1000.0, "ISO VG 32", 45.0, 15.0)
    assert r["model"] == "thd" and r["converged"]
    for p in r["pads"]:
        assert 45.0 <= p["t_inlet_c"] <= p["t_75_75_c"] <= p["t_max_c"] + 1e-9
    assert r["babbitt_temperature_est_c"] == pytest.approx(r["babbitt_75_75_c"])
    assert r["babbitt_peak_c"] >= r["babbitt_75_75_c"]
    assert r["oil_flow_lpm"] >= r["oil_flow_required_l_min"] - 1e-9
    assert r["loss_kw"] > 0 and r["oil_out_c"] > 45.0
    # oil drain temperature from the heat balance
    from compsuite.bearings.journal import oil_cp, oil_density
    q = r["oil_flow_lpm"] / 6e4
    assert r["oil_out_c"] == pytest.approx(45.0 + r["loss_kw"] * 1e3 / (oil_density(55.0) * oil_cp(55.0) * q), abs=1.5)
    hot = bearing_performance(JournalBearing(**{**b.__dict__, "carryover": 0.95}), 8000.0, 1000.0, "ISO VG 32", 45.0, 15.0)
    cold = bearing_performance(JournalBearing(**{**b.__dict__, "carryover": 0.0}), 8000.0, 1000.0, "ISO VG 32", 45.0, 15.0)
    assert cold["babbitt_75_75_c"] < r["babbitt_75_75_c"] < hot["babbitt_75_75_c"]


def test_synchronous_reduction_and_speed_trend():
    b = _brg()
    lo = bearing_performance(b, 8000.0, 500.0, "ISO VG 32", 45.0, 15.0)
    hi = bearing_performance(b, 8000.0, 1200.0, "ISO VG 32", 45.0, 15.0)
    assert hi["eccentricity"] < lo["eccentricity"]
    assert hi["loss_kw"] > lo["loss_kw"]
    for r in (lo, hi):
        assert r["kxx"] > 0 and r["kyy"] > 0 and r["cxx"] > 0 and r["cyy"] > 0
        assert abs(r["kxy"]) < 0.2 * r["kyy"]       # small cross-coupling (pad inertia only)


def test_plain_bearing_keeps_fixed_geometry_path():
    b = JournalBearing(diameter=0.1, length=0.05, clearance=75e-6, kind="plain")
    r = bearing_performance(b, 8000.0, 1000.0, "ISO VG 32", 45.0, 15.0)
    assert r["model"] == "short-bearing"
    assert {"loss_kw", "oil_flow_lpm", "oil_out_c"} <= set(r)


# ------------------------------------------------------------------ thrust film
def test_thrust_face_scaling_and_capacity():
    kw = dict(n=8, ro=0.1, ri=0.066, beta=0.8 * 2 * math.pi / 8, gamma=0.6, omega=1000.0, visc=lambda T: 0.02, rho_cp=ISO,
              t_supply=45.0, carryover=0.0)
    f1 = tf.face(W=10e3, **kw)
    f2 = tf.face(W=40e3, **kw)
    assert f2["h_pivot_m"] / f1["h_pivot_m"] == pytest.approx(0.5, rel=1e-6)    # W ~ 1/h^2 at constant viscosity
    assert f1["h_min_m"] < f1["h_pivot_m"]
    assert f2["loss_w"] / f1["loss_w"] == pytest.approx(2.0, rel=1e-6)           # loss ~ 1/h
    cap = tf.capacity(8, 0.1, 0.066, kw["beta"], 0.6, 1000.0, lambda T: 0.02, ISO, 45.0, 0.0, 10e-6, 1e9)
    assert tf.face(W=cap["film_limited_n"], **kw)["h_min_m"] == pytest.approx(10e-6, rel=1e-4)


def test_thrust_bearing_both_directions_and_lube_keys():
    d, c = BearingDesign(), Criteria()
    out = tf.thrust_bearing({"collar_diameter_m": 0.2}, 0.1, d, c, 1000.0, 22e3, 5e3)
    for key in ("active", "reverse"):
        r = out[key]
        assert r["capacity_kn"] > 0 and r["load_fraction"] == pytest.approx(r["load_kn"] / r["capacity_kn"])
        assert r["h_min_um"] > 0 and r["babbitt_peak_c"] >= r["babbitt_75_75_c"] > d.oil_supply_temperature_c
    assert out["active"]["h_min_um"] < out["reverse"]["h_min_um"]
    assert {"loss_kw", "oil_flow_lpm", "oil_out_c"} <= set(out)
    assert out["oil_flow_lpm"] >= out["oil_flow_required_lpm"] - 1e-9
    assert "_doc" in out and callable(out["_doc"])


# ------------------------------------------------------------------ supports and mass sources
def test_support_series_limits():
    w = np.array([500.0, 1000.0])
    rows = [{"kxx": 1e8, "kxy": 1e7, "kyx": -1e7, "kyy": 1.2e8, "cxx": 1e5, "cxy": 0.0, "cyx": 0.0, "cyy": 1.1e5}] * 2
    rigid = series(rows, w, {"model": "rigid", "k_n_m": 0.0})
    assert rigid["kxx"][0] == 1e8
    stiff = series(rows, w, {"model": "stated", "k_n_m": 1e14, "m_kg": 0.0, "eta": 0.0, "c_n_s_m": 0.0})
    assert stiff["kyy"][1] == pytest.approx(1.2e8, rel=1e-4)
    soft = series([{**rows[0], "kxy": 0.0, "kyx": 0.0, "cxx": 0.0, "cyy": 0.0}], np.array([1e-6]),
                  {"model": "stated", "k_n_m": 1e8, "m_kg": 0.0, "eta": 0.0, "c_n_s_m": 0.0})
    assert soft["kxx"][0] == pytest.approx(1e8 * 1e8 / 2e8, rel=1e-6)   # springs in series


def test_support_params_sources():
    d = BearingDesign()
    est = support_params(d, 0.1, 0.05)
    assert est["model"] == "estimated" and est["k_n_m"] == pytest.approx(0.05 * 2.07e11 * 0.1)
    assert est["m_kg"] > 0 and "estimated" in est["k_source"]
    stated = support_params(BearingDesign(support_stiffness_n_m=5e8, support_mass_kg=40.0), 0.1, 0.05)
    assert stated["model"] == "stated" and stated["k_n_m"] == 5e8 and stated["m_source"] == "stated"
    assert support_params(BearingDesign(support_model="rigid"), 0.1, 0.05)["k_n_m"] == 0.0


def test_impeller_mass_sources():
    imps = [{"index": 0, "vendor": {"mass_kg": 30.0}}, {"index": 1}]
    assert mass_source("Impeller 1", "impeller", imps)["source"].startswith("stated")
    s2 = mass_source("Impeller 2", "impeller", imps)
    assert s2["source"].startswith("estimated") and s2["inertia_source"].startswith("estimated")
    assert mass_source("Coupling half", "coupling", imps)["source"].startswith("estimated")
    assert mass_source("x", "impeller", imps, table=True)["source"].startswith("stated")
