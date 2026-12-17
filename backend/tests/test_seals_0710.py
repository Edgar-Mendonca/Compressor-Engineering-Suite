"""0.7.10 seals: Neumann labyrinth leakage, damper seals (hole-pattern / honeycomb bulk-flow, pocket damper), the reading of a
vendor's balance piston on a back-to-back rotor (centre drum or separate piston) and damper seals in the Level II stability.
Invented data only (examples and the invented sample datasheet)."""

import math
import sys
from pathlib import Path

import numpy as np
import pytest

from compsuite.core.units import R
from compsuite.seals import damper as D
from compsuite.seals.seals import (chaplygin, critical_ratio, labyrinth_leakage, neumann_carry_over, piston_role, tooth_pressures)

RT = 0.95 * R / 0.02 * 320.0          # Z R T of a 20 kg/kmol gas at 320 K
MU = 1.3e-5


# ---------------------------------------------------------------------------------------------------- labyrinth leakage
def test_neumann_coefficients_hand_values():
    # Chaplygin: pi/(pi+2) for a vanishing pressure drop; beta from the tooth pressure ratio
    assert chaplygin(1e6, 1e6 - 1e-3) == pytest.approx(math.pi / (math.pi + 2), rel=1e-6)
    b = (1.2) ** (0.3 / 1.3) - 1
    assert chaplygin(1.2e6, 1e6) == pytest.approx(math.pi / (math.pi + 2 - 5 * b + 2 * b * b))
    # Neumann carry-over: j = 1 - (1 + 16.6 c/s)^-2, mu2 = sqrt(N / (N (1 - j) + j)); one tooth has none
    j = 1 - (1 + 16.6 * 0.1) ** -2
    assert neumann_carry_over(8, 0.4e-3, 4e-3) == pytest.approx(math.sqrt(8 / (8 * (1 - j) + j)))
    assert neumann_carry_over(1, 0.4e-3, 4e-3) == pytest.approx(1.0)
    assert critical_ratio(1.3) == pytest.approx((2 / 2.3) ** (1.3 / 0.3))


def test_labyrinth_leakage_small_pressure_drop_hand_value():
    """Small drop per tooth: mu1 -> 0.611 and sum(p_(i-1)^2 - p_i^2) = p_u^2 - p_d^2, so
    m = 0.611 mu2 pi D c sqrt((p_u^2 - p_d^2) / (N Z R T)) within the small mu1 change."""
    D_, c, n, s = 0.25, 0.3e-3, 10, 4e-3
    r = labyrinth_leakage(20e5, 19.5e5, 320.0, 20.0, 0.95, D_, c, n, s)
    hand = 0.611 * neumann_carry_over(n, c, s) * math.pi * D_ * c * math.sqrt((20e5**2 - 19.5e5**2) / (n * RT))
    assert r["mass_flow_kg_s"] == pytest.approx(hand, rel=5e-3)
    assert not r["last_tooth_choked"] and r["cavity_pressures_pa"][-1] == pytest.approx(19.5e5, rel=1e-8)
    # the tooth pressures march down monotonically and every tooth passes the same flow
    ps = tooth_pressures(r["mass_flow_kg_s"] / (math.pi * D_), 20e5, RT, c, n, r["carry_over"])
    assert all(a > b for a, b in zip(ps, ps[1:]))


def test_labyrinth_leakage_last_tooth_chokes():
    """One tooth against a near vacuum: the flow stops rising at the tooth's critical pressure ratio."""
    c, D_ = 0.3e-3, 0.2
    a = labyrinth_leakage(20e5, 1e5, 320.0, 20.0, 0.95, D_, c, 1, 4e-3)
    b = labyrinth_leakage(20e5, 0.5e5, 320.0, 20.0, 0.95, D_, c, 1, 4e-3)
    assert a["last_tooth_choked"] and b["mass_flow_kg_s"] == pytest.approx(a["mass_flow_kg_s"], rel=1e-6)
    pc = critical_ratio()
    mu1 = chaplygin(20e5, pc * 20e5)
    assert a["mass_flow_kg_s"] == pytest.approx(mu1 * math.pi * D_ * c * 20e5 * math.sqrt((1 - pc**2) / RT), rel=1e-4)


def test_neumann_is_below_the_old_martin_estimate():
    """0.7.9 used Martin with Cd 0.71 and Hodkinson's carry-over; Neumann (Chaplygin about 0.61) is about 10-14 % lower."""
    from compsuite.seals.seals import hodkinson_carry_over
    p_u, p_d, D_, c, n, s = 16e5, 4e5, 0.19, 0.2875e-3, 20, 4e-3
    pr = p_d / p_u
    martin = 0.71 * hodkinson_carry_over(n, c, s) * math.pi * D_ * c * p_u / math.sqrt(RT) * math.sqrt((1 - pr**2) / (n - math.log(pr)))
    new = labyrinth_leakage(p_u, p_d, 320.0, 20.0, 0.95, D_, c, n, s)["mass_flow_kg_s"]
    assert 0.82 < new / martin < 0.95


# ---------------------------------------------------------------------------------------------------- damper seals
HP = dict(kind="hole_pattern", radius=0.0575, clearance=0.2e-3, length=0.0857, cell_depth=3.3e-3, area_ratio=0.69, taper=1.0)


def _strip_K(geo, p_in, p_out):
    """Quasi-static strip theory (no circumferential flow, no rotation): K = -pi R int dp/dh dz, dp/dh from two steady solves
    with the whole clearance shifted by +-dh (a rotor displacement shifts inlet and exit clearance alike)."""
    c, tr = geo["clearance"], geo["taper"]
    diff = 2 * c * (tr - 1) / (1 + tr)

    def g(cn):
        q = diff / (2 * cn)
        return dict(geo, clearance=cn, taper=(1 + q) / (1 - q))
    d = 1e-3 * c
    bp = D.annular_steady(g(c + d), p_in, p_out, RT, MU, 0.0, 0.0)
    bm = D.annular_steady(g(c - d), p_in, p_out, RT, MU, 0.0, 0.0)
    return -math.pi * geo["radius"] * np.trapezoid((bp["p"] - bm["p"]) / (2 * d), bp["z"])


@pytest.mark.parametrize("taper", [1.0, 1.5, 0.8])
def test_bulk_flow_zero_frequency_stiffness_matches_strip_theory_for_a_short_seal(taper):
    """Limiting case: a short seal (L/D = 0.1) without rotation has almost no circumferential flow, so the perturbation
    solution at a vanishing whirl frequency must give the quasi-static strip-theory stiffness (independent calculation)."""
    geo = dict(HP, length=0.0115, area_ratio=0.0, taper=taper)
    b = D.annular_steady(geo, 70e5, 50e5, RT, MU, 0.0, 0.0)
    K = D.coefficients(geo, 70e5, 50e5, RT, MU, 0.0, 0.0, [1.0], base=b)["rows"][0]["K"]
    assert K == pytest.approx(_strip_K(geo, 70e5, 50e5), rel=0.03)


def test_bulk_flow_leakage_incompressible_hand_check():
    """Small pressure drop, no rotation: dp = rho W^2 / 2 (1 + xi + (f_s + f_r) L / h) with the Hirs friction factors at the
    solved Reynolds number (straight seal, density nearly constant)."""
    geo = dict(HP, area_ratio=0.0)
    b = D.annular_steady(geo, 70e5, 69.5e5, RT, MU, 0.0, 0.0)
    rho = 69.75e5 / RT
    W = b["G"] / (rho * geo["clearance"])
    re = 2 * rho * W * geo["clearance"] / MU
    f = D.STATOR_N * re**D.STATOR_M + D.ROTOR_N * re**D.ROTOR_M
    dp = 0.5 * rho * W**2 * (1 + D.XI_IN + f * geo["length"] / geo["clearance"])
    assert dp == pytest.approx(0.5e5, rel=0.02)


def test_hole_pattern_seal_frequency_dependence_and_taper():
    """Kleynhans & Childs (1997) / Childs & Wade (2004) behaviour of a hole-pattern seal (114.7 mm, L = 85.7 mm, c = 0.2 mm,
    3.3 mm holes at 0.69 area ratio, 70 bar, half the pressure, 20 200 rpm): the hole volume makes the direct stiffness rise
    and the direct damping fall strongly with whirl frequency; without the holes' storage the same seal is nearly frequency
    independent; a convergent taper raises the stiffness. Magnitudes: K from a few MN/m at low frequency to some tens of MN/m
    at 300 Hz, C some tens of kN s/m at low frequency falling to a few - the order the tests report (wide bands: these are
    model checks, not a fit to the measured tables)."""
    w = 20200 * math.pi / 30
    fr = [2 * math.pi * f for f in (20, 100, 300)]
    hp = D.coefficients(HP, 70e5, 35e5, RT, MU, w, 0.5, fr)["rows"]
    K = [r["K"] for r in hp]
    C = [r["C"] for r in hp]
    assert K[0] < K[1] < K[2] and K[2] > 3 * K[0]
    assert C[0] > C[1] > C[2] and C[0] > 3 * C[2]
    assert 1e6 < K[0] < 15e6 and 10e6 < K[2] < 60e6 and 10e3 < C[0] < 60e3 and 1e3 < C[2] < 15e3
    smooth = D.coefficients(dict(HP, area_ratio=0.0), 70e5, 35e5, RT, MU, w, 0.5, fr)["rows"]
    assert max(r["K"] for r in smooth) < 1.5 * min(r["K"] for r in smooth)
    assert max(r["C"] for r in smooth) < 1.2 * min(r["C"] for r in smooth)
    # positive pre-swirl: cross-coupled stiffness destabilises, effective damping negative at low frequency
    assert hp[0]["k"] > 0 and hp[0]["C_eff"] < 0 < hp[2]["C_eff"]
    conv = D.coefficients(dict(HP, taper=1.5), 70e5, 35e5, RT, MU, w, 0.5, fr[:1])["rows"][0]
    div = D.coefficients(dict(HP, taper=0.7), 70e5, 35e5, RT, MU, w, 0.5, fr[:1])["rows"][0]
    assert conv["K"] > K[0] > div["K"] and div["K"] < 0        # diverging: negative direct stiffness at low frequency


def test_bulk_flow_grid_converged():
    w = 20200 * math.pi / 30
    a = D.coefficients(HP, 70e5, 35e5, RT, MU, w, 0.5, [2 * math.pi * 100])["rows"][0]
    b2 = D.annular_steady(HP, 70e5, 35e5, RT, MU, w, 0.5, n_steps=160)
    b = D.coefficients(HP, 70e5, 35e5, RT, MU, w, 0.5, [2 * math.pi * 100], base=b2)["rows"][0]
    for k in ("K", "k", "C"):
        assert a[k] == pytest.approx(b[k], rel=0.03)


def test_pocket_damper_one_pocket_analytic_and_signs():
    """One pocket between an inlet blade c1 and an exit blade c2: the linear chamber balance gives
    p' = (dq2/dc - dq1/dc) h' / (dq1/dp_d - dq2/dp_u + i W V / (Z R T)); partitioned: no cross-coupling. Diverging pockets
    (c2 > c1) damp (C > 0) with negative stiffness (Vance's pocket damper seal); converging ones the opposite."""
    geo = dict(kind="pocket_damper", radius=0.08, clearance=0.25e-3, length=0.03, pockets=1, pocket_ratio=2.0, pocket_depth=0.01)
    b = D.pds_steady(geo, 40e5, 25e5, RT)
    G, p, (c1, c2) = b["G"], b["p"], b["blades"]
    W = 2 * math.pi * 80
    V = geo["length"] * geo["pocket_depth"]
    den1, den2 = p[0] ** 2 - p[1] ** 2, p[1] ** 2 - p[2] ** 2
    pp = (G / c2 - G / c1) * -1.0 / (-G * p[1] / den1 - G * p[1] / den2 + 1j * W * V / RT)
    fr, ft = D.pds_forces(b, geo, RT, W)
    assert fr == pytest.approx(-math.pi * geo["radius"] * pp.real * geo["length"], rel=1e-9)
    assert ft == pytest.approx(math.pi * geo["radius"] * pp.imag * geo["length"], rel=1e-9)
    co = D.coefficients(dict(geo, pockets=4, length=0.08), 40e5, 25e5, RT, MU, 1000.0, 0.0, [W])["rows"][0]
    assert co["C"] > 0 and co["K"] < 0 and co["k"] == pytest.approx(0.0, abs=1e-6 * abs(co["K"]))
    cv = D.coefficients(dict(geo, pockets=4, length=0.08, pocket_ratio=0.5), 40e5, 25e5, RT, MU, 1000.0, 0.0, [W])["rows"][0]
    assert cv["C"] < 0 < cv["K"]


# ---------------------------------------------------------------------------------------------------- vendor reading
def _sample(update=None, bundle=0):
    sys.path.insert(0, str(Path(__file__).parent))
    from fixtures.sample_datasheet import pdf
    from compsuite.casebook.convert import apply
    from compsuite.casebook.extract import extract
    from compsuite.casebook.tokens import read
    from compsuite.core.model import Project
    p = Project()
    p.case_book = extract(read(pdf(), "sample.pdf"), {}).book
    for k, v in (update or {}).items():
        setattr(p.case_book.bundles[bundle].construction_detail, k, v)
    return apply(p, bundle, 1)[0]


def test_piston_role_from_the_arrangement():
    lay_btb = {"boundaries": [{"kind": "division_wall", "a": 1, "b": 3}]}
    lay_inl = {"boundaries": []}
    sd = type("S", (), {"balance_piston_role": "auto"})
    assert piston_role(sd, lay_btb) == "centre_drum" and piston_role(sd, lay_inl) == "separate_piston"
    sd.balance_piston_role = "separate_piston"
    assert piston_role(sd, lay_btb) == "separate_piston"
    sd.balance_piston_role = "centre_drum"
    assert piston_role(sd, lay_inl) == "separate_piston"      # no centre drum on an in-line rotor


@pytest.fixture(scope="module")
def btb_runs():
    from compsuite.core.workflow import run_project
    a = _sample()
    b = _sample({"balance_piston_role": "separate_piston"})
    return a, run_project(a, "quick"), b, run_project(b, "quick")


def test_back_to_back_stated_piston_is_the_centre_drum_by_default(btb_runs):
    pa, ra, pb, rb = btb_runs
    assert pa.seals.balance_piston_role == "centre_drum" and pb.seals.balance_piston_role == "separate_piston"
    sa, sb = ra["casings"][0]["seals"], rb["casings"][0]["seals"]
    (dwa,), (dwb,) = sa["section_seals"], sb["section_seals"]
    c_stated = pa.seals.balance_piston_clearance_mm
    # centre drum: the stated clearance goes to the division wall, and (0.7.11) there is no end piston; separate piston: the
    # stated clearance goes to the end piston and the division wall takes the clearance rule
    assert dwa["clearance_mm"] == pytest.approx(c_stated) and sa["balance_piston"]["present"] is False
    assert sb["balance_piston"]["clearance_mm"] == pytest.approx(c_stated) and dwb["clearance_mm"] != pytest.approx(c_stated)
    assert sa["vendor_piston"]["seal"] == "Division wall" and sa["vendor_piston"]["kg_s"] == pytest.approx(dwa["leakage_kg_s"])
    assert sb["vendor_piston"]["seal"] == "Balance piston" and sb["vendor_piston"]["kg_s"] == pytest.approx(sb["balance_piston"]["mass_flow_kg_s"])
    # the division wall's share is of the flow of the section it passes again (the high-pressure one)
    st = ra["sizing"]["stages"]
    assert dwa["leakage_basis_kg_s"] == pytest.approx(st[-1]["mass_flow_kg_s"])
    assert dwa["leakage_pct"] == pytest.approx(100 * dwa["leakage_kg_s"] / dwa["leakage_basis_kg_s"])
    # the bundle check names the seal it compares
    chk = [c["text"] for c in ra["bundle"]["checks"] if c["item"] == "Balance-piston leakage"]
    assert chk and all("division wall" in t for t in chk)


def test_vendor_twice_clearance_convention():
    """A stated 2x-clearance flow of exactly twice the normal flow is the vendor scaling the flow: compared with twice ours."""
    from compsuite.casebook.machine import construction_checks
    from compsuite.core.model import Bundle
    b = Bundle()
    b.construction_detail.balance_piston_leakage_kg_h = [1000.0, 2000.0]
    out = construction_checks(b, piston_leakage_kg_h=(900.0, 2400.0, "Division wall"))
    assert "(-10 %" in out[0]["text"] and "(-10 %" in out[1]["text"] and "twice ours" in out[1]["text"]
    b.construction_detail.balance_piston_leakage_kg_h = [1000.0, 2500.0]
    out = construction_checks(b, piston_leakage_kg_h=(900.0, 2400.0, "Division wall"))
    assert "(-4 %" in out[1]["text"] and "twice ours" not in out[1]["text"]


# ---------------------------------------------------------------------------------------------------- Level II with damper seals
def test_level2_with_a_hole_pattern_balance_piston():
    """A hole-pattern balance piston: its coefficients are taken at the first forward mode's whirl frequency (iterated), the
    record shows them, and the frequency sweep is reported for the page chart."""
    from compsuite.core.workflow import run_project
    from compsuite.examples import export_gas
    p = export_gas()
    p.seals.balance_piston_seal = "hole_pattern"
    r = run_project(p, "full")
    cas = r["casings"][0]
    s2 = cas["lateral"]["stability_api617"]
    assert s2["damper_seals"]
    row = s2["level2"][0]
    at = {x["label"]: x for x in row["seals_at_mode_min"]}
    assert at["Balance piston"]["seal_type"] == "hole_pattern"
    # converged: the whirl frequency the seal was evaluated at is the mode's damped natural frequency
    assert row["whirl_min_seal_cpm"] == pytest.approx(row["freq_f_min_seal_cpm"], rel=0.01)
    sw = {x["label"]: x for x in s2["seal_frequency"]}["Balance piston"]["rows"]
    assert sw[-1]["K"] > sw[0]["K"] and sw[0]["C"] > sw[-1]["C"]
    se = cas["seals"]
    assert se["balance_piston"]["seal_type"] == "hole_pattern" and se["coefficients"][0]["label"] == "Balance piston"
    assert any("hole-pattern damper seal stiffness and damping" in s["name"] for s in se["trace"].steps)
