"""0.7.11: the centre drum of a back-to-back rotor. When the vendor's balance piston is read as the centre drum
(seals.balance_piston_role, auto on back-to-back) the rotor has no separate piston at its end: the drum between the two section
discharges balances the thrust and has its own leakage criterion. Invented data only (examples and the invented sample sheet)."""

import math
import sys
from pathlib import Path

import pytest

from compsuite.mechanical.rotor import centre_drum, division_wall_pair, drum_land_diameter


def _sample(update=None, bundle=0, project_update=None):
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
    p = apply(p, bundle, 1)[0]
    for k, v in (project_update or {}).items():
        obj, f = k.split(".")
        setattr(getattr(p, obj), f, v)
    return p


# ---------------------------------------------------------------------------------------------------- role and pair
def test_division_wall_pair_from_the_stage_directions():
    st = [{"section": 0, "direction": 1}] * 3 + [{"section": 1, "direction": -1}] * 2
    assert division_wall_pair(st) == (2, 4)                 # last impeller of each section, stage order
    inl = [{"section": 0, "direction": 1}] * 2 + [{"section": 1, "direction": 1}] * 2
    assert division_wall_pair(inl) is None                  # in-line: an intermediate diaphragm, no drum


# ---------------------------------------------------------------------------------------------------- hand check of the drum force
def _drum_case():
    """Two impellers at the drum: section 1 (eyes toward the coupling, s = +1) discharging at 30 bar, section 2 (s = -1) at 50 bar."""
    stages = [{"index": 0, "section": 0, "direction": 1, "P_in_bara": 20.0, "P_out_bara": 30.0, "rho_out": 25.0},
              {"index": 1, "section": 1, "direction": -1, "P_in_bara": 40.0, "P_out_bara": 50.0, "rho_out": 40.0}]
    imps = [{"D2_mm": 400.0, "hub_mm": 150.0, "bore_mm": 120.0}, {"D2_mm": 380.0, "hub_mm": 150.0, "bore_mm": 120.0}]
    return stages, imps


def test_centre_drum_force_without_rotation_is_the_section_pressure_difference_on_the_annulus():
    """omega = 0: no cavity vortex, every back face at p_tip = P_in + 0.6 (P_out - P_in) = 26 and 46 bar. The drum takes the
    annulus pi/4 (d_cd^2 - d_h^2) off both back faces, so F = (46 - 26) bar x A toward the coupling (the low-pressure side)."""
    stages, imps = _drum_case()
    sd = type("S", (), {"balance_piston_diameter_mm": 200.0, "balance_piston_area_m2": None})
    dr = centre_drum(sd, stages, imps, (0, 1), 0.13, 0.0)
    A = math.pi / 4 * (0.200**2 - 0.150**2)                  # 0.013744 m2
    assert dr["area_m2"] == pytest.approx(A, rel=1e-12)
    assert dr["force_n"] == pytest.approx(20e5 * A, rel=1e-12)          # 27.49 kN toward the coupling
    assert dr["force_n"] == pytest.approx(27488.9, abs=0.1)
    assert (dr["high_section"], dr["low_section"]) == (2, 1)
    # mirrored machine (high-pressure section with its eyes toward the coupling): the force flips sign
    st2 = [dict(stages[0], direction=-1), dict(stages[1], direction=1)]
    assert centre_drum(sd, st2, imps, (0, 1), 0.13, 0.0)["force_n"] == pytest.approx(-20e5 * A, rel=1e-12)


def test_centre_drum_force_with_the_cavity_vortex_hand_value():
    """With rotation each side takes the area-mean of the forced vortex of the impeller thrust model (K = 0.5):
    p_mean = p_tip - rho2 (K w)^2 (R2^2/2 - (Rh^2 + Rcd^2)/4)."""
    stages, imps = _drum_case()
    w = 1000.0
    sd = type("S", (), {"balance_piston_diameter_mm": None, "balance_piston_area_m2": 0.012})
    dr = centre_drum(sd, stages, imps, (0, 1), 0.13, w)
    d = math.sqrt(4 * 0.012 / math.pi + 0.150**2)            # the stated area is the annulus over the hubs
    assert dr["diameter_m"] == pytest.approx(d, rel=1e-12) and dr["area_m2"] == 0.012
    k2 = (0.5 * w) ** 2
    pa = 26e5 - 25.0 * k2 * (0.200**2 / 2 - (0.075**2 + (d / 2) ** 2) / 4)
    pb = 46e5 - 40.0 * k2 * (0.190**2 / 2 - (0.075**2 + (d / 2) ** 2) / 4)
    assert dr["force_n"] == pytest.approx(-(1 * pa + (-1) * pb) * 0.012, rel=1e-12)
    # numbers: d_cd = 194.4 mm, p_a = 24.99 bar, p_b = 44.57 bar, F = 19.59 bar x 0.012 m2 = 23.5 kN toward the coupling
    assert dr["force_n"] == pytest.approx(23503.5, abs=0.5)
    # without a stated drum: the division-wall land (sleeve over the 130 mm shaft, at least the hub land)
    sd0 = type("S", (), {"balance_piston_diameter_mm": None, "balance_piston_area_m2": None})
    assert centre_drum(sd0, stages, imps, (0, 1), 0.13, w)["diameter_m"] == pytest.approx(drum_land_diameter(imps[0], 0.13))
    assert drum_land_diameter(imps[0], 0.13) == pytest.approx(max(0.150, 0.13 + 2 * max(0.06 * 0.13, 6e-3)))


# ---------------------------------------------------------------------------------------------------- the machine
@pytest.fixture(scope="module")
def runs():
    from compsuite.core.workflow import run_project
    a = _sample()                                             # auto: back-to-back -> centre drum
    b = _sample({"balance_piston_role": "separate_piston"})   # the end piston kept (0.7.10 path)
    return a, run_project(a, "quick"), b, run_project(b, "quick")


def test_centre_drum_rotor_has_no_end_piston(runs):
    pa, ra, pb, rb = runs
    assert pa.seals.balance_piston_role == "centre_drum"
    ca, cb = ra["casings"][0], rb["casings"][0]
    ro, se = ca["rotor"], ca["seals"]
    labels = [s["label"] for s in ro["sections"]]
    assert "Balance piston" not in labels and "Division wall" in labels
    assert not any(m["kind"] == "balance_piston" for m in ro["masses"])
    assert ro["balance_piston_diameter_m"] is None and ro["balance_element"] == "centre_drum"
    assert se["balance_piston"]["present"] is False and se["layout"]["balance_piston"] is False
    assert "balance piston" not in se["layout"]["back"]
    # the drum is the vendor's piston, the seal module uses the rotor's drum (here the stated 236 mm diameter)
    (dw,) = se["section_seals"]
    assert dw["diameter_mm"] == pytest.approx(ro["centre_drum"]["diameter_m"] * 1e3) == pytest.approx(236.0)
    assert dw["clearance_mm"] == pytest.approx(pa.seals.balance_piston_clearance_mm) and dw["balances_thrust"]
    assert se["vendor_piston"]["seal"] == "Division wall"
    # recirculation: eye seals and the drum only
    assert se["internal_recirculation_kg_s"] == pytest.approx(sum(x["eye_leakage_kg_s"] for x in se["labyrinths"]) + dw["leakage_kg_s"])
    # close-clearance list and stability seal inventory: the drum, no piston
    assert any(c["label"] == "Division wall" for c in ro["close_clearance_locations"])
    assert not any(c["label"].startswith("Balance") for c in ro["close_clearance_locations"])
    from compsuite.rotordynamics.stability import seal_inventory
    inv = seal_inventory([ra["sizing"]["stages"][i] for i in ca["stages"]], ca["impellers"]["impellers"], se, ro, pa.seals)
    assert [s["label"] for s in inv if s["kind"] != "eye"] == ["Division wall"]
    # separate piston kept: the end piston exists and the drum is a seal only
    assert "Balance piston" in [s["label"] for s in cb["rotor"]["sections"]] and cb["seals"]["balance_piston"]["present"]
    assert cb["rotor"]["thrust"]["balance_element"] == "balance_piston" and cb["rotor"]["centre_drum"] is None
    assert not cb["seals"]["section_seals"][0]["balances_thrust"]


def test_centre_drum_thrust_balance_hand_check(runs):
    """F_r = F_g + F_cd with F_cd = -(s_a p_a + s_b p_b) pi/4 (d_cd^2 - d_h^2), the back-cavity pressures recomputed here from the
    stage pressures and impeller data; the thrust module and the bearing load use that residual."""
    pa, ra, _, _ = runs
    cas = ra["casings"][0]
    ro, th = cas["rotor"], cas["rotor"]["thrust"]
    st, imps = [ra["sizing"]["stages"][i] for i in cas["stages"]], cas["impellers"]["impellers"]
    a, b = division_wall_pair(st)
    dr = ro["centre_drum"]
    d_h = (imps[a]["hub_mm"] + imps[b]["hub_mm"]) / 2e3
    A = math.pi / 4 * (0.236**2 - d_h**2)
    w = ra["sizing"]["speed_rpm"] * math.pi / 30

    def p_mean(k):
        p1, p2 = st[k]["P_in_bara"] * 1e5, st[k]["P_out_bara"] * 1e5
        return p1 + 0.6 * (p2 - p1) - st[k]["rho_out"] * (0.5 * w) ** 2 * ((imps[k]["D2_mm"] / 2e3) ** 2 / 2 - (d_h**2 + 0.236**2) / 16)
    F = -(st[a]["direction"] * p_mean(a) + st[b]["direction"] * p_mean(b)) * A
    assert dr["area_m2"] == pytest.approx(A, rel=1e-9) and dr["force_n"] == pytest.approx(F, rel=1e-9)
    gross = sum(i["thrust_n"] * s.get("direction", 1) for i, s in zip(imps, st))
    assert th["gross_impeller_n"] == pytest.approx(gross, rel=1e-12)
    assert th["balance_piston_n"] == 0.0 and th["centre_drum_n"] == pytest.approx(F, rel=1e-9)
    assert th["residual_n"] == pytest.approx(gross + F, rel=1e-9)
    # section 2 (eyes away from the coupling) is the high-pressure one: the drum pushes toward the coupling
    assert st[b]["direction"] == -1 and dr["high_section"] == 2 and F > 0
    t = cas["thrust"]
    assert t["balance_element"] == "centre_drum" and t["residual_kn"] == pytest.approx((gross + F) / 1e3, rel=1e-9)
    names = [s["name"] for s in ro["trace"].steps]
    assert "Centre drum force" in names and "Balance piston force" not in names


def test_centre_drum_from_the_stated_area():
    from compsuite.core.workflow import run_project
    p = _sample(bundle=1)                                     # Small Bundle states the area only (0.012 m2)
    assert p.shaft.balance_piston_area_m2 == pytest.approx(0.012)
    r = run_project(p, "quick")
    ro = r["casings"][0]["rotor"]
    dr = ro["centre_drum"]
    assert dr["area_m2"] == pytest.approx(0.012) and dr["diameter_m"] == pytest.approx(math.sqrt(4 * 0.012 / math.pi + dr["hub_diameter_m"] ** 2))
    assert r["casings"][0]["seals"]["section_seals"][0]["diameter_mm"] == pytest.approx(dr["diameter_m"] * 1e3)


def test_centre_drum_leakage_criterion(runs):
    """The drum is held to its own limit (share of the flow of the section it passes again), not the 3 % piston limit."""
    from compsuite.standards.checklist import build_checklist
    pa, ra, _, _ = runs
    (dw,) = ra["casings"][0]["seals"]["section_seals"]
    assert dw["limit_pct"] == pa.criteria.seal_centre_drum_leakage_max_pct == 5.0 and dw["basis_section"] == 2
    items = [i for i in ra["checklist"]["items"] if i["check"].startswith("Division wall (centre drum) leakage")]
    assert len(items) == 1 and "section 2" in items[0]["criterion"] and "<= 5 %" in items[0]["criterion"]
    assert not any(i["check"].startswith("Balance piston leakage") for i in ra["checklist"]["items"])
    v = float(items[0]["value"].split()[0])
    assert items[0]["status"] == ("pass" if v <= 5.0 else "fail")
    # a tighter criterion fails it
    pa2 = pa.model_copy(deep=True)
    pa2.criteria.seal_centre_drum_leakage_max_pct = v / 2
    it2 = [i for i in build_checklist(pa2, ra)["items"] if i["check"].startswith("Division wall (centre drum) leakage")]
    assert it2[0]["status"] == "fail"


def test_examples_keep_their_end_piston():
    """In-line examples: the separate piston, unchanged (residual = gross - piston force)."""
    from compsuite.core.workflow import run_project
    from compsuite.examples import export_gas
    r = run_project(export_gas(), "quick")
    ro = r["casings"][0]["rotor"]
    assert ro["balance_element"] == "balance_piston" and ro["centre_drum"] is None
    assert "Balance piston" in [s["label"] for s in ro["sections"]] and r["casings"][0]["seals"]["balance_piston"]["present"]
    th = ro["thrust"]
    assert th["residual_n"] == pytest.approx(th["gross_impeller_n"] - th["balance_piston_n"])


def test_ai_get_seals_reports_the_thrust_balance(runs):
    from compsuite.ai import assist  # noqa: F401  (loads the pages' tools)
    from compsuite.ai.pages import _thrust_balance
    _, ra, _, rb = runs
    tb = _thrust_balance(ra["casings"][0])
    assert tb["element"] == "centre_drum" and tb["centre_drum"]["diameter_mm"] == pytest.approx(236.0) and "balance_piston" not in tb
    assert _thrust_balance(rb["casings"][0])["element"] == "balance_piston"
