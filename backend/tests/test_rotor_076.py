"""0.7.6 rotor and seal fidelity: stepped shaft from stated diameters, balance piston from a stated area, piston leakage against
the datasheet, and critical speeds at the fast level. Invented data only (tests/fixtures/sample_datasheet.py, built-in examples)."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))

from compsuite.casebook.construction import construction_use  # noqa: E402
from compsuite.casebook.convert import apply  # noqa: E402
from compsuite.casebook.extract import extract  # noqa: E402
from compsuite.casebook.tokens import read  # noqa: E402
from compsuite.core.model import Project  # noqa: E402
from compsuite.core.workflow import run_project  # noqa: E402
from compsuite.mechanical.rotor import _round_up, zone_diameters  # noqa: E402
from compsuite.rotordynamics import fe  # noqa: E402
from compsuite.rotordynamics.lateral import fast_criticals  # noqa: E402
from fixtures.sample_datasheet import pdf  # noqa: E402


@pytest.fixture(scope="module")
def book():
    return extract(read(pdf(), "sample.pdf"), {}).book


def _project(book, bi, si=0):
    p = Project()
    p.case_book = book.model_copy(deep=True)
    return apply(p, bi, si)[0]


def test_zone_diameters_reading():
    """Stated diameters (coupling end first) per impeller, per section, or sections and the zones between them."""
    st = [{"section": 0}, {"section": 0}, {"section": 1}, {"section": 1}, {"section": 1}]
    z = zone_diameters([210, 204], st)
    assert z["stage_m"] == pytest.approx([0.21, 0.21, 0.204, 0.204, 0.204]) and z["gap_m"] == pytest.approx([0.21])
    z = zone_diameters([200, 206, 203], st)
    assert z["stage_m"] == pytest.approx([0.2, 0.2, 0.203, 0.203, 0.203]) and z["gap_m"] == pytest.approx([0.206])
    z = zone_diameters([200, 201, 202, 203, 204], st)
    assert z["stage_m"] == pytest.approx([0.2, 0.201, 0.202, 0.203, 0.204]) and z["gap_m"] == pytest.approx([0.204])
    assert zone_diameters([1, 2, 3, 4], st) is None and zone_diameters([200], st) is None


def test_stepped_shaft_from_the_datasheet(book):
    """Small Bundle states 220/215 mm (one per section): each section's impeller seats, bores and shaft elements carry their own
    diameter. Limiting case: equal stated diameters give exactly the one-diameter rotor. Physics: the thinner second section
    takes out shaft mass rho pi/4 (D^2 - d^2) L over its length and lowers the first natural frequency."""
    p = _project(book, 1)
    assert p.shaft.shaft_diameters_at_impellers_mm == [220.0, 215.0] and p.shaft.shaft_diameter_at_impellers_mm == 220.0
    r = run_project(p, "quick")
    cas = r["casings"][0]
    ro, st = cas["rotor"], r["sizing"]["stages"]
    want = [0.22 if s["section"] == 0 else 0.215 for s in st]
    assert ro["shaft_diameters_impellers_m"] == pytest.approx(want)
    assert [i["bore_mm"] for i in cas["impellers"]["impellers"]] == pytest.approx([w * 1e3 for w in want])
    od = {s["label"]: s["od_m"] for s in ro["sections"]}
    for s, w in zip(st, want):
        assert od[f"Impeller {s['index'] + 1}"] == pytest.approx(w)
    assert od["Division wall"] == pytest.approx(0.22)               # the zone between sections takes the larger neighbour

    q = _project(book, 1)
    q.shaft.shaft_diameters_at_impellers_mm = [220.0, 220.0]
    u = run_project(q, "quick")
    q.shaft.shaft_diameters_at_impellers_mm = []
    u0 = run_project(q, "quick")
    ru, ru0 = u["casings"][0]["rotor"], u0["casings"][0]["rotor"]
    assert ru["sections"] == ru0["sections"] and ru["shaft_mass_kg"] == ru0["shaft_mass_kg"]
    assert u["casings"][0]["lateral"]["modes_at_mcs"][0]["freq_cpm"] == pytest.approx(u0["casings"][0]["lateral"]["modes_at_mcs"][0]["freq_cpm"],
                                                                                      rel=1e-9)
    # same axial layout, thinner second section: shaft mass difference by hand
    assert [z for s in ro["sections"] for z in (s["z0_m"], s["z1_m"])] == pytest.approx([z for s in ru["sections"] for z in (s["z0_m"], s["z1_m"])])
    rho = cas["_shaft_material"]["density_kg_m3"]
    L = sum(s["z1_m"] - s["z0_m"] for s in ro["sections"] if s["od_m"] == pytest.approx(0.215))
    assert L > 0.3
    # the seal-sleeve zones follow the smallest seat (0.95 x 215 -> 205 mm instead of 0.95 x 220 -> 210 mm)
    Ls = sum(s["z1_m"] - s["z0_m"] for s in ro["sections"] if s["label"].startswith("Seal sleeve"))
    assert [s["od_m"] for s in ro["sections"] if s["label"].startswith("Seal sleeve")] == pytest.approx([0.205, 0.205])
    assert ru["shaft_mass_kg"] - ro["shaft_mass_kg"] == pytest.approx(rho * math.pi / 4 * ((0.22**2 - 0.215**2) * L + (0.21**2 - 0.205**2) * Ls), rel=1e-9)
    rigid = lambda c: fe.modal(fe.RotorModel(c["_model"].sections, c["_model"].masses,
                                             [fe.Support(s.label, s.z, fe.constant_support(kxx=1e12, kyy=1e12)) for s in c["_model"].supports],
                                             c["_model"].E, c["_model"].G, c["_model"].rho), 0.0, 2)["modes"][0]["freq_cpm"]
    assert rigid(cas) < rigid(u["casings"][0])


def test_balance_piston_from_the_stated_area(book):
    """Small Bundle states the piston area only: d_bp = sqrt(4 A / pi + d_s^2) (the area as the annulus from the piston land to the
    shaft-end seal sleeve), so the piston force is exactly dp A; the seal module uses the same diameter and the stated clearance.
    Twice the clearance more than doubles the leakage (larger gap and more carry-over between the teeth)."""
    p = _project(book, 1)
    assert p.shaft.balance_piston_area_m2 == pytest.approx(0.012) and p.shaft.balance_piston_diameter_mm is None
    # 0.7.10: on a back-to-back rotor the stated piston data are read as the centre drum's by default; this test is about the
    # end piston, so the role is set to the separate piston (the stated clearance then goes to it).
    p.seals.balance_piston_role = "separate_piston"
    r = run_project(p, "quick")
    cas = r["casings"][0]
    ro, th, bp = cas["rotor"], cas["rotor"]["thrust"], cas["seals"]["balance_piston"]
    d_s = ro["seal_diameter_m"]
    assert ro["balance_piston_diameter_m"] == pytest.approx(math.sqrt(4 * 0.012 / math.pi + d_s**2), rel=1e-12)
    assert th["balance_piston_n"] == pytest.approx((th["piston_p_up_pa"] - th["piston_p_down_pa"]) * 0.012, rel=1e-9)
    assert bp["diameter_mm"] == pytest.approx(ro["balance_piston_diameter_m"] * 1e3) and bp["clearance_mm"] == pytest.approx(0.25)
    assert 2.0 < bp["mass_flow_2x_clearance_kg_s"] / bp["mass_flow_kg_s"] < 3.0
    # Main Bundle states the diameter as well: the diameter is used, the area is shown only
    q = _project(book, 0)
    assert q.shaft.balance_piston_diameter_mm == 236.0 and q.shaft.balance_piston_area_m2 is None
    row = next(x for x in construction_use(q, 0) if x["field"] == "detail.balance_piston_area_m2")
    assert row["target"] is None and "diameter is used" in row["note"]


def test_seal_sleeve_zone_follows_the_stated_journal(book):
    """With the journal stated (Main Bundle 105 mm, shaft 120 mm) the seal-sleeve zone sits 80 % of the way from the journal to
    the impeller seat, the 0.95 d design rule with d_j = 0.75 d: 0.75 d + 0.8 (d - 0.75 d) = 0.95 d."""
    assert 0.75 + 0.8 * (1 - 0.75) == pytest.approx(0.95)
    r = run_project(_project(book, 0), "quick")
    ro = r["casings"][0]["rotor"]
    assert ro["journal_diameter_m"] == pytest.approx(0.105)
    assert ro["seal_diameter_m"] == pytest.approx(_round_up(0.105 + 0.8 * (0.12 - 0.105)))


def test_fast_criticals_of_a_uniform_shaft():
    """Uniform slender steel shaft on very stiff, lightly damped isotropic supports at its ends: the undamped and damped criticals
    of the fast level equal the pinned-pinned beam N1 = (30 / pi) (pi / L)^2 sqrt(E I / (rho A)) (Euler-Bernoulli; shear and
    rotary inertia are below 0.3 % at L/d = 25)."""
    L, d, E, G, rho = 1.5, 0.06, 2.1e11, 8.1e10, 7850.0
    sup = [fe.Support(f"Bearing {i + 1}", z, fe.constant_support(kxx=1e11, kyy=1e11, cxx=2e3, cyy=2e3)) for i, z in enumerate((0.0, L))]
    m = fe.RotorModel([fe.Section(0.0, L, d, 0.0, "shaft")], [], sup, E, G, rho, max_element_length=0.05)
    n1 = 30 / math.pi * (math.pi / L) ** 2 * math.sqrt(E * math.pi * d**4 / 64 / (rho * math.pi * d**2 / 4))
    fc = fast_criticals(m, 0.8 * n1, 2.5 * n1, 2)
    assert fc["undamped"][0]["kxx_rpm"] == pytest.approx(n1, rel=5e-3) and fc["undamped"][0]["kyy_rpm"] == pytest.approx(n1, rel=5e-3)
    c1 = fc["damped"][0]
    assert c1["speed_rpm"] == pytest.approx(n1, rel=5e-3) and c1["af"] > 20


def test_fast_level_reports_criticals_and_the_construction_checks(book):
    """The fast (and quick) level has no unbalance sweep; the damped criticals from the synchronous crossings feed the vendor
    critical-speed check, and the piston leakage is compared with the datasheet's normal and 2x-clearance flows."""
    r = run_project(_project(book, 1), "quick")
    lat = r["casings"][0]["lateral"]
    assert lat["damped_criticals"] and all(c["af"] >= 1 for c in lat["damped_criticals"])
    items = {c["item"] for c in r["bundle"]["checks"]}
    assert "Critical speed" in items and "Balance-piston leakage" in items
    leak = [c["text"] for c in r["bundle"]["checks"] if c["item"] == "Balance-piston leakage"]
    assert len(leak) == 2 and "700 kg/h" in leak[0] and "1,400 kg/h" in leak[1]


def test_fast_criticals_track_the_full_sweep_on_the_example():
    """export_gas: the fast level's first amplified critical (AF >= 2.5) lies within 10 % of the unbalance-response peak of the full
    level (the full level adds the seals and the min / max bearing clearance cases)."""
    from compsuite.examples import EXAMPLES
    proj = EXAMPLES["export_gas"]["build"]()
    proj.bearings.length_to_diameter = 0.3  # short pads: amplified criticals to compare (at the example's 0.4 they are critically damped)
    fast = run_project(proj, "fast")
    crit = [c["speed_rpm"] for c in fast["casings"][0]["lateral"]["damped_criticals"] if c["af"] >= 2.5]
    assert crit and fast["summary"]["critical_speeds_rpm"] == [round(c) for c in crit]
    # full-level first critical (min clearance case) at L/D 0.3 with the 0.7.10 THD tilting-pad bearings (was 6100.49 before 0.7.10)
    assert crit[0] == pytest.approx(5097.54, rel=0.10)
    assert np.all(np.diff(crit) > 0)
