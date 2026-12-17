"""0.7.4: seal arrangement and seal pressures from the side-cavity model.

* the seal list follows the machine arrangement (no interstage seal behind the last impeller of a section, division wall in a
  back-to-back rotor, intermediate diaphragm between in-line sections, none on overhung / integrally geared wheels),
* cavity pressures fall inward from the impeller-exit static pressure as a forced vortex at K omega,
* impeller-exit and eye static pressures in the impeller module,
* a reversed pressure difference is computed as reversed flow, never forced.
"""

from __future__ import annotations

import math

import pytest

from compsuite.impeller.geometry import static_pressures
from compsuite.seals.seals import CORE_ROTATION, cavity_pressure, labyrinth_between, labyrinth_leakage, seal_layout


def test_cavity_pressure_forced_vortex_hand_value():
    # p2 = 10 bar, rho = 10 kg/m3, omega = 1000 rad/s, K = 0.5, r2 = 0.2 m, r = 0.1 m:
    # drop = 1/2 * 10 * (500)^2 * (0.04 - 0.01) = 37 500 Pa
    assert cavity_pressure(10e5, 10.0, 1000.0, 0.2, 0.1, 0.5) == pytest.approx(10e5 - 37500.0)
    assert cavity_pressure(10e5, 10.0, 1000.0, 0.2, 0.2) == pytest.approx(10e5)          # at the tip: the exit static pressure
    assert cavity_pressure(10e5, 10.0, 0.0, 0.2, 0.05) == pytest.approx(10e5)            # no rotation: no gradient
    assert CORE_ROTATION == 0.5


def test_core_rotation_through_flow_poncet():
    """Poncet, Chauve & Le Gal (2005): K = 2 (5.9 Cqr + 0.63)^(5/7) - 1; no through-flow 0.438, inward flow spins up,
    outward slows down; the integrated cavity pressure reduces to the forced vortex for a constant K."""
    from compsuite.seals.seals import K_NO_FLOW, core_rotation
    assert K_NO_FLOW == pytest.approx(2 * 0.63 ** (5 / 7) - 1) and K_NO_FLOW == pytest.approx(0.4378, abs=1e-4)
    rho, mu, w, r = 20.0, 1.3e-5, 1000.0, 0.15
    # hand value: Q = 0.01 m3/s, Re_r = w r^2 / nu, Cqr = Q Re^0.2 / (2 pi w r^3)
    re = w * r * r / (mu / rho)
    cq = 0.01 * re**0.2 / (2 * math.pi * w * r**3)
    assert core_rotation(0.01 * rho, rho, mu, w, r) == pytest.approx(2 * (5.9 * cq + 0.63) ** (5 / 7) - 1)
    assert core_rotation(0.2, rho, mu, w, r) > K_NO_FLOW > core_rotation(-0.2, rho, mu, w, r) >= 0.0
    assert core_rotation(-50.0, rho, mu, w, r) == 0.0 and core_rotation(50.0, rho, mu, w, r) == 1.0
    # no through-flow: the numerical integral equals the forced vortex at K = 0.438
    assert cavity_pressure(10e5, 10.0, 1000.0, 0.2, 0.1, m_in=0.0) == pytest.approx(cavity_pressure(10e5, 10.0, 1000.0, 0.2, 0.1, K_NO_FLOW), rel=1e-9)


class _Gas:
    """Ideal gas, M = 20 kg/kmol, for the hand checks."""
    def density(self, T, P):
        return P / (8314.46 / 20 * T)

    def z(self, T, P):
        return 1.0


def test_static_pressures_hand_check():
    st = {"P_in_bara": 30.0, "P_out_bara": 40.0, "T_in_c": 26.85, "T_out_c": 56.85, "head": 52000.0, "eta": 0.8, "rho_in": 24.0}
    imp = {"tip_speed_m_s": 280.0, "inlet_cm_m_s": 60.0, "triangles": {"outlet": {"cm": 0.27 * 280.0}}}
    s = static_pressures(st, imp, _Gas())
    dh0 = 52000.0 / 0.8                                    # 65 000 J/kg
    cu2 = dh0 / 280.0                                      # 232.14 m/s
    c2sq = cu2**2 + (0.27 * 280.0) ** 2
    f = 1 - c2sq / (2 * dh0)
    assert s["cu2_m_s"] == pytest.approx(cu2) and s["static_fraction"] == pytest.approx(f)
    assert 0.5 < f < 0.7                                   # usual degree of reaction of a backswept process impeller
    T2 = 300.0 + f * 30.0
    n = math.log(40 / 30) / math.log(330.0 / 300.0)
    assert s["p2_bara"] == pytest.approx(30.0 * (T2 / 300.0) ** n, rel=1e-9)
    assert 30.0 < s["p2_bara"] < 40.0
    assert s["p1_bara"] == pytest.approx(30.0 - 0.5 * 24.0 * 60.0**2 / 1e5)
    assert s["rho2_kg_m3"] == pytest.approx(s["p2_bara"] * 1e5 / (8314.46 / 20 * T2))


def test_reversed_difference_is_computed_not_forced():
    g = _Gas()
    a = labyrinth_between(20e5, 350.0, 25e5, 330.0, 20.0, g, 0.2, 2e-4, 8, 4e-3)
    ref = labyrinth_leakage(25e5, 20e5, 330.0, 20.0, 1.0, 0.2, 2e-4, 8, 4e-3)
    assert a["reversed"] and a["mass_flow_kg_s"] == pytest.approx(ref["mass_flow_kg_s"])
    assert (a["p_up"], a["p_down"], a["T_up"]) == (25e5, 20e5, 330.0)
    b = labyrinth_between(25e5, 330.0, 20e5, 350.0, 20.0, g, 0.2, 2e-4, 8, 4e-3)
    assert not b["reversed"] and b["mass_flow_kg_s"] == pytest.approx(ref["mass_flow_kg_s"])
    assert labyrinth_between(20e5, 330.0, 20e5, 330.0, 20.0, g, 0.2, 2e-4, 8, 4e-3)["mass_flow_kg_s"] == 0.0


def _st(sec, d=1):
    return {"section": sec, "direction": d}


def _rotor(z, labels=("Balance piston",)):
    return {"impeller_z_m": z, "sections": [{"label": x} for x in labels]}


def test_layout_inline_back_to_back_and_overhung():
    lay = seal_layout([_st(0)] * 4, _rotor([1, 2, 3, 4]))
    assert lay["back"] == ["interstage"] * 3 + ["balance piston"] and lay["boundaries"] == []
    assert lay["balance_piston"] and lay["piston_face"] == "back"
    # back-to-back 4 + 3: section 2 runs the other way, its first impeller sits at the NDE end next to the piston
    st = [_st(0)] * 4 + [_st(1, -1)] * 3
    lay = seal_layout(st, _rotor([1, 2, 3, 4, 7, 6, 5]))
    assert lay["back"] == ["interstage"] * 3 + ["division wall"] + ["interstage"] * 2 + ["division wall"]
    assert lay["boundaries"] == [{"kind": "division_wall", "a": 3, "b": 6}]
    assert lay["piston_stage"] == 4 and lay["piston_face"] == "eye"
    # in-line, two sections: an intermediate diaphragm from the last impeller of section 1 to the inlet of section 2
    lay = seal_layout([_st(0)] * 3 + [_st(1)] * 2, _rotor([1, 2, 3, 4, 5]))
    assert lay["back"] == ["interstage", "interstage", "intermediate diaphragm", "interstage", "balance piston"]
    assert lay["boundaries"] == [{"kind": "intermediate_diaphragm", "a": 2, "b": 3}]
    # overhung / integrally geared wheels: every back disc faces a shaft-end seal
    for mt in ("overhung", "integrally_geared"):
        lay = seal_layout([_st(0, 1), _st(0, -1)], _rotor([0, 1]), mt)
        assert lay["back"] == ["shaft end seal"] * 2 and not lay["balance_piston"] and lay["boundaries"] == []


@pytest.fixture(scope="module")
def ref():
    from compsuite.core.workflow import run_project
    from compsuite.examples import export_gas
    return run_project(export_gas(), "quick")


def test_example_seal_pressures_follow_the_cavity_model(ref):
    cas = ref["casings"][0]
    s, imps, st = cas["seals"], cas["impellers"]["impellers"], [ref["sizing"]["stages"][i] for i in cas["stages"]]
    omega = ref["sizing"]["speed_rpm"] * math.pi / 30
    labs = s["labyrinths"]
    assert [x["interstage_leakage_kg_s"] is None for x in labs] == [False] * (len(labs) - 1) + [True]
    for k, (lab, imp) in enumerate(zip(labs, imps)):
        x = imp["static"]
        assert st[k]["P_in_bara"] > x["p1_bara"] and st[k]["P_in_bara"] < x["p2_bara"] < st[k]["P_out_bara"]
        # 0.7.10: the cavity through-flow is the seal's own leakage (inward for the eye seal), solved together with it
        pf = cavity_pressure(x["p2_bara"] * 1e5, x["rho2_kg_m3"], omega, imp["D2_mm"] / 2e3, lab["eye_diameter_mm"] / 2e3,
                             m_in=lab["eye_leakage_kg_s"]) / 1e5
        assert lab["eye_p_up_bara"] == pytest.approx(pf, rel=1e-6) and lab["eye_p_down_bara"] == pytest.approx(x["p1_bara"])
        # inward leakage spins the core above the no-flow value, so the seal sees less than the fixed-K forced vortex gives
        assert lab["core_rotation_eye"] > 0.438 and pf < cavity_pressure(x["p2_bara"] * 1e5, x["rho2_kg_m3"], omega, imp["D2_mm"] / 2e3,
                                                                         lab["eye_diameter_mm"] / 2e3, 0.438) / 1e5
        assert not lab["eye_reversed"]
        if lab["interstage_leakage_kg_s"] is not None:
            m_i = lab["interstage_leakage_kg_s"] * (-1 if lab["interstage_reversed"] else 1)     # reversed = outward through the cavity
            pb = cavity_pressure(x["p2_bara"] * 1e5, x["rho2_kg_m3"], omega, imp["D2_mm"] / 2e3, lab["interstage_diameter_mm"] / 2e3, m_in=m_i) / 1e5
            p_next = imps[k + 1]["static"]["p1_bara"]
            assert lab["back_cavity_bara"] == pytest.approx(pb, rel=1e-6)
            # the next eye (after diffuser + return channel) sits above the swirl-reduced back cavity: reversed, reported
            assert lab["interstage_reversed"] == (p_next > pb)
            assert (lab["interstage_p_up_bara"], lab["interstage_p_down_bara"]) == pytest.approx((max(pb, p_next), min(pb, p_next)))
            # the old model (stage outlet total to stage inlet total) overstated the difference
            assert abs(p_next - pb) < st[k]["P_out_bara"] - st[k]["P_in_bara"]
    lk = s["leakage"]
    assert lk["interstage_seals"] == len(labs) - 1
    assert lk["reversed"] == [f"Interstage {x['stage']}" for x in labs if x["interstage_reversed"]]


def test_inline_two_sections_have_an_intermediate_diaphragm_seal():
    """In-line rotor with two sections (intercooled): the last impeller of section 1 has no interstage seal; the shaft seal of
    the intermediate diaphragm runs from its disc cavity to the section-2 inlet. The geometry model does not draw this seal
    yet (reported in 0.7.4), so it is flagged as not drawn."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent))
    from fixtures.sample_datasheet import pdf
    from compsuite.casebook.convert import apply
    from compsuite.casebook.extract import extract
    from compsuite.casebook.tokens import read
    from compsuite.core.model import Project
    from compsuite.core.workflow import run_project
    p = Project()
    p.case_book = extract(read(pdf(), "sample.pdf"), {}).book
    p.case_book.bundles[0].arrangement = "in_line"
    p = apply(p, 0, 1)[0]
    r = run_project(p, "quick")
    s = r["casings"][0]["seals"]
    st = r["sizing"]["stages"]
    k = max(i for i, x in enumerate(st) if x["section"] == 0)
    assert s["labyrinths"][k]["back_seal"] == "intermediate diaphragm" and s["labyrinths"][k]["interstage_leakage_kg_s"] is None
    (ss,) = s["section_seals"]
    assert ss["kind"] == "intermediate_diaphragm" and ss["geometry_name"] is None and not ss["recirculates"]
    assert ss["stages"] == [k + 1, k + 2] and ss["leakage_kg_s"] > 0
    assert s["labyrinths"][-1]["back_seal"] == "balance piston"


def test_back_to_back_piston_thrust_and_leakage_use_the_same_pressures():
    """Back-to-back: the NDE piston faces the inlet of section 2 (its first impeller's eye), not the discharge. The rotor's
    thrust balance and the seal module's piston leakage use that same pressure difference to suction."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent))
    from fixtures.sample_datasheet import pdf
    from compsuite.casebook.convert import apply
    from compsuite.casebook.extract import extract
    from compsuite.casebook.tokens import read
    from compsuite.core.model import Project
    from compsuite.core.workflow import run_project
    p = Project()
    p.case_book = extract(read(pdf(), "sample.pdf"), {}).book
    # 0.7.11: a back-to-back rotor has a separate piston at its end only when the datasheet's balance piston is stated as one
    # (by default it is the centre drum, and there is no end piston: test_centre_drum_0711)
    p.case_book.bundles[0].construction_detail.balance_piston_role = "separate_piston"
    r = run_project(apply(p, 0, 1)[0], "quick")
    st = r["sizing"]["stages"]
    cas = r["casings"][0]
    th, ro, bp = cas["rotor"]["thrust"], cas["rotor"], cas["seals"]["balance_piston"]
    k2 = min(i for i, x in enumerate(st) if x["section"] == st[-1]["section"])
    assert st[k2]["direction"] == -1 and th["piston_face"] == "eye"
    assert th["piston_p_up_pa"] == pytest.approx(st[k2]["P_in_bara"] * 1e5)
    assert bp["p_up_bara"] == pytest.approx(th["piston_p_up_pa"] / 1e5) and bp["p_down_bara"] == pytest.approx(st[0]["P_in_bara"])
    dp = th["piston_p_up_pa"] - th["piston_p_down_pa"]
    area = math.pi / 4 * (ro["balance_piston_diameter_m"] ** 2 - ro["seal_diameter_m"] ** 2)
    assert th["balance_piston_n"] == pytest.approx(dp * area)
    assert th["residual_n"] == pytest.approx(th["gross_impeller_n"] - th["balance_piston_n"])
