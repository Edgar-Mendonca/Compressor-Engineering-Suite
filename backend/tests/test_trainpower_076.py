"""0.7.6: train power loss by loss (casebook.trainpower) and the like-for-like vendor power comparison. Invented data only."""

import math

import pytest

from compsuite.bearings.journal import oil_dynamic_viscosity
from compsuite.casebook import trainpower as TP
from compsuite.casebook.machine import gas_of
from compsuite.casebook.vendorcmp import BY_KEY, bundle_case_items, vendor_driver_power
from compsuite.core.model import Bundle, Construction, ConstructionDetail, Project

GAS = {"CH4": 85.0, "C2H6": 8.0, "C3H8": 4.0, "N2": 1.5, "CO2": 1.5}


def _bundle(**det):
    return Bundle(name="B", section_names=["Stage 1", "Stage 2"], mode="vendor", arrangement="back_to_back",
                  construction=Construction(shaft_diameters_impellers_mm=[150.0], end_seal_type="tandem dry gas seal"),
                  construction_detail=ConstructionDetail(**det))


def _secs():
    g = gas_of(GAS, "builtin")
    # (gas power kW, machine flow kg/s, P1, T1, P2, T2): two sections, back-to-back
    return [{"gp": 2000.0, "m": 20.0, "gas": g, "P1": 5e5, "T1": 310.0, "P2": 15e5, "T2": 400.0},
            {"gp": 1500.0, "m": 19.0, "gas": g, "P1": 14.5e5, "T1": 313.0, "P2": 40e5, "T2": 395.0}]


def test_losses_by_hand():
    p = Project()
    b = _bundle(journal_diameter_mm=110.0, journal_length_mm=55.0)
    sizing = {"impeller_diameter_m": 0.4}
    secs = _secs()
    n = 10000.0
    o = TP.case_losses(p, b, sizing, secs, n)
    w = n * math.pi / 30
    bd = p.bearings
    mu = oil_dynamic_viscosity(bd.oil_grade, bd.oil_supply_temperature_c + 0.8 * bd.oil_temperature_rise_c)
    # journal: Petroff over the pad arcs (5 pads x 60 deg), effective clearance c/(1 - m) x 0.8
    R, L = 0.055, 0.055
    c_e = bd.radial_clearance_ratio * R / (1 - bd.preload) * 0.8
    pj = mu * (w * R) ** 2 / c_e * R * bd.pads * math.radians(60) * L
    assert o["journal_kw"] == pytest.approx(2 * pj / 1e3, rel=1e-9)
    # thrust: Couette shear on the pad annulus, loaded and unloaded faces
    ri, ro = TP.THRUST_RI * 0.11, TP.THRUST_RO * 0.11
    pt = mu * w**2 * math.pi / 2 * (ro**4 - ri**4) * TP.THRUST_COVERAGE * (1 / TP.THRUST_FILM_LOADED_M + 1 / TP.THRUST_FILM_UNLOADED_M)
    assert o["thrust_kw"] == pytest.approx(pt / 1e3, rel=1e-9)
    # back-to-back: the division-wall leak (last discharge -> first discharge) passes the last section again
    lk = TP.leak_flow(p, b, sizing, secs)
    assert lk["back_to_back"] and lk["p_down"] == 15e5
    assert o["leak_kw"] == pytest.approx(lk["kg_s"] * 1500.0 / 19.0, rel=1e-9)
    assert o["sections"][0]["leak_kw"] == 0.0
    # a tight 2x-clearance division wall: a leak of a few per cent of the flow, power of the same order
    assert 0.002 < lk["kg_s"] / 19.0 < 0.08
    # the shaft power closes; bearing losses shared by gas power
    assert o["shaft_kw"] == pytest.approx(3500.0 + o["leak_kw"] + o["seal_kw"] + o["bearing_kw"], rel=1e-12)
    assert sum(s["bearing_kw"] for s in o["sections"]) == pytest.approx(o["bearing_kw"])
    assert sum(s["leak_kw"] + s["seal_kw"] + s["bearing_kw"] for s in o["sections"]) == pytest.approx(o["shaft_kw"] - 3500.0)
    # Petroff losses go with the square of the speed
    o2 = TP.case_losses(p, b, sizing, secs, n / 2)
    assert o2["journal_kw"] == pytest.approx(o["journal_kw"] / 4, rel=1e-9) and o2["thrust_kw"] == pytest.approx(o["thrust_kw"] / 4, rel=1e-9)


def test_leak_scales_with_clearance_and_vendor_scale():
    p = Project()
    secs = _secs()
    a = TP.leak_flow(p, _bundle(balance_piston_clearance_diametral_mm=0.4), {"impeller_diameter_m": 0.4}, secs)["kg_s"]
    b2 = TP.leak_flow(p, _bundle(balance_piston_clearance_diametral_mm=0.8), {"impeller_diameter_m": 0.4}, secs)["kg_s"]
    assert 2.0 < b2 / a < 3.0           # a little more than proportional to the clearance: the carry-over grows with it
    o1 = TP.case_losses(p, _bundle(), {"impeller_diameter_m": 0.4}, secs, 9000.0, leak_scale=1.0)
    o2 = TP.case_losses(p, _bundle(), {"impeller_diameter_m": 0.4}, secs, 9000.0, leak_scale=0.5)
    assert o2["leak_kw"] == pytest.approx(0.5 * o1["leak_kw"], rel=1e-12)


def test_no_journal_size_falls_back_to_the_design_basis_fraction():
    p = Project()
    o = TP.case_losses(p, _bundle(), {"impeller_diameter_m": 0.4}, _secs(), 9000.0)
    assert o["bearing_basis"] == "fraction" and o["bearing_kw"] == pytest.approx(p.design_basis.mechanical_loss_fraction * 3500.0)


def test_vendor_driver_power_takes_out_the_commercial_tolerance():
    v = {"train_power_kw": 3850.0, "tolerance_power_kw": 4004.0, "driver_power_kw": 4084.0, "speed_rpm": 9000.0}
    d, how = vendor_driver_power(v)
    assert d == pytest.approx(3850.0 + 80.0) and "gear" in how
    assert vendor_driver_power({"driver_power_kw": 4084.0})[0] == 4084.0
    tol = {k: t[4] for k, t in BY_KEY.items()}
    out = {x["key"]: x for x in bundle_case_items({"speed_rpm": 9000.0, "power_kw": 3900.0, "driver_power_kw": 3958.5}, v, tol)}
    assert out["shaft_power"]["vendor"] == 3850.0 and out["shaft_power"]["diff"] == pytest.approx(100 * 50 / 3850)
    assert out["driver_power"]["vendor"] == pytest.approx(3930.0) and out["driver_power"]["status"] == "pass"


def test_run_bundle_train_power(tmp_path):
    import sys
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
    from fixtures.sample_datasheet import pdf
    from compsuite.casebook.convert import apply
    from compsuite.casebook.extract import extract
    from compsuite.casebook.runall import run_bundle
    from compsuite.casebook.tokens import read
    p = Project()
    p.case_book = extract(read(pdf(), "s.pdf")).book
    p, _ = apply(p)
    secs, sm = run_bundle(p, 0, with_maps=False, keep_stages=True)
    b = p.case_book.bundles[0]
    assert b.construction_detail.journal_diameter_mm                       # the fixture states the journals: losses from the model
    rows = {}
    for s in secs:
        for r in s["cases"]:
            rows.setdefault(r["case"], []).append(r)
    for bc in sm["cases"]:
        rs = rows[bc["case"]]
        assert bc["power_kw"] == pytest.approx(sum(r["power_kw"] for r in rs))
        assert bc["losses"]["bearing_basis"] == "model" and bc["losses"]["leak_kw"] > 0
        assert bc["power_kw"] == pytest.approx(bc["losses"]["gas_kw"] + bc["losses"]["leak_kw"] + bc["losses"]["seal_kw"] + bc["losses"]["bearing_kw"])
        assert rs[-1]["leak_power_kw"] > 0 and rs[0]["leak_power_kw"] == 0      # back-to-back: the division-wall leak passes the last section
        for r in rs:
            assert r["gas_power_total_kw"] == pytest.approx(r["gas_power_kw"] + r["leak_power_kw"] + r["seal_power_kw"])
        keys = {x["key"] for x in bc["compare"]}
        assert {"shaft_power", "driver_power"} <= keys
    # the fixture states the piston leakage at normal clearance (900 kg/h): our model is scaled to it at that clearance and
    # used at twice the clearance (the worn basis) in every case
    from compsuite.casebook.machine import build_machine
    from compsuite.casebook.trainpower import leak_flow
    des = next(r for s in secs[-1:] for r in s["cases"] if r["is_design"])
    bc = next(x for x in sm["cases"] if x["case"] == des["case"])
    dsec = [next(r for r in s["cases"] if r["case"] == des["case"]) for s in secs]
    sx = [{"gas": r["_gas"], "P1": r["suction_bara"] * 1e5, "T1": r["suction_c"] + 273.15,
           "P2": r["discharge_bara"] * 1e5, "T2": r["discharge_c"] + 273.15} for r in dsec]
    mach = build_machine(p, 0)
    k = 900.0 / (leak_flow(p, b, mach, sx, 1.0)["kg_s"] * 3600)
    assert sm["train_power"]["leak_scale"] == pytest.approx(k, rel=1e-9)
    assert 1.8 < bc["losses"]["leak_kg_h"] / 900.0 < 3.2


def test_phi_check_rating_vs_design():
    from compsuite.standards.checklist import phi_item
    st = [{"phi": 0.04, "section": 0}, {"phi": 0.02, "section": 0}, {"phi": 0.009, "section": 1}, {"phi": 0.006, "section": 1}]
    secs = [{"name": "LP"}, {"name": "HP"}]
    d = phi_item({"stages": st, "sections": secs})
    assert d["status"] == "fail" and "impeller 4 (HP) 0.0060" in d["note"]
    v = phi_item({"stages": st, "sections": secs, "bundle": {"mode": "vendor"}})
    assert v["status"] == "attention" and "vendor's selection" in v["note"] and "impeller 3 (HP) 0.0090" in v["note"]
    assert phi_item({"stages": st[:2]})["status"] == "pass"
    assert phi_item({"stages": [{"phi": 0.012}]})["status"] == "attention"           # within range, close to its low end
    # phi = Q/((pi/4) D2^2 u2): a vendor quoting Q/(D2^2 u2) states pi/4 of ours (a 0.0786 stage is "0.06" on such a datasheet)
    Q, D2, u2 = 3.0, 0.45, 240.0
    assert Q / (math.pi / 4 * D2**2 * u2) == pytest.approx(0.0786, abs=5e-4) and round(Q / (D2**2 * u2), 2) == 0.06


# ---------------------------------------------------------------- data warnings (0.7.6)
def _book():
    from compsuite.core.model import BookCase, CaseBook, SectionCase
    g1 = {"CH4": 80.0, "C2H6": 10.0, "C3H8": 6.0, "nC4H10": 2.0, "CO2": 2.0}
    g2 = {"CH4": 84.0, "C2H6": 9.0, "C3H8": 4.5, "nC4H10": 0.5, "CO2": 2.0}
    from compsuite.casebook.convert import mw_of
    m1, m2 = mw_of(g1), mw_of(g2)
    lighter = {"CH4": 83.0, "C2H6": 10.0, "C3H8": 5.0, "nC4H10": 0.0, "CO2": 2.0}       # about 1.2 kg/kmol below g1
    wet = dict(g1, H2O=10.0)
    sc = lambda comp, mw: SectionCase(components=comp, mw=round(mw, 2))  # noqa: E731
    cases = [BookCase(name="Case 1 Rated", sections=[sc(g1, m1), sc(g2, m2)]),
             BookCase(name="Case 2 Normal", sections=[sc(g1, m1), sc(g1, m2)]),                      # stage 2 repeats stage 1
             BookCase(name="Case 1 Rated MW-1", group="MW-1", sections=[sc(g1, m1 - 1.0), sc(g2, m2 - 1.0)]),   # the base gas again
             BookCase(name="Case 3 Wet", sections=[sc(wet, m1), sc(g2, m2)]),                         # MW stated dry
             BookCase(name="Case 4 Light", sections=[sc(lighter, m1 + 3.0), sc(g2, m2)])]            # a typing error
    return CaseBook(bundles=[Bundle(name="B", section_names=["Stage 1", "Stage 2"], cases=cases)]), (m1, m2)


def test_data_warnings_name_case_values_and_cause():
    from compsuite.casebook.datacheck import data_warnings
    book, (m1, m2) = _book()
    w = {(x["case_name"], x["section_name"]): x for x in data_warnings(book)}
    assert set(w) == {("Case 2 Normal", "Stage 2"), ("Case 1 Rated MW-1", "Stage 1"), ("Case 1 Rated MW-1", "Stage 2"),
                      ("Case 3 Wet", "Stage 1"), ("Case 4 Light", "Stage 1")}
    cp = w[("Case 2 Normal", "Stage 2")]
    assert cp["kind"] == "copied_composition" and cp["computed"] == pytest.approx(m1) and cp["stated"] == pytest.approx(round(m2, 2))
    assert cp["diff_pct"] == pytest.approx(100 * (m1 - round(m2, 2)) / round(m2, 2)) and "Stage 1 is repeated" in cp["cause"]
    v = w[("Case 1 Rated MW-1", "Stage 1")]
    assert v["kind"] == "mw_mismatch" and "+0.00 kg/kmol from its base case Case 1 Rated" in v["cause"] and "another variant" in v["cause"]
    assert "dry basis" in w[("Case 3 Wet", "Stage 1")]["cause"]
    assert "typing error" in w[("Case 4 Light", "Stage 1")]["cause"]
    assert all(x["status"] == "attention" and "Likely cause" in x["text"] for x in w.values())
    # within the tolerance: no warning (datasheet rounding)
    book.bundles[0].cases[0].sections[0].mw = round(m1 * 1.009, 2)
    assert ("Case 1 Rated", "Stage 1") not in {(x["case_name"], x["section_name"]) for x in data_warnings(book)}
