"""Datasheet import and case book: both readers, unit handling, pseudo-components, hand-over to the analysis.
Uses an invented datasheet (tests/fixtures/sample_datasheet.py); no client document is used."""

import base64
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from compsuite.casebook.convert import apply, flow, mw_of, to_bara
from compsuite.casebook.extract import extract
from compsuite.casebook.tokens import read
from compsuite.core.model import Project
from compsuite.thermo.components import COMPONENTS
from compsuite.thermo.pseudo import estimate
sys.path.insert(0, str(Path(__file__).parent))   # works whichever folder pytest is started from
from fixtures.sample_datasheet import BAROMETER, CASES, VARIANTS, pdf, xlsx  # noqa: E402


@pytest.fixture(scope="module", params=["pdf", "xlsx"])
def result(request):
    data = pdf() if request.param == "pdf" else xlsx()
    return extract(read(data, f"sheet.{request.param}"))


def test_bundles_cases_sections(result):
    b = result.book
    assert [x.name for x in b.bundles] == list(CASES)
    assert [len(x.cases) for x in b.bundles] == [len(v) * (1 + len(VARIANTS.get(k, []))) for k, v in CASES.items()]
    assert b.bundles[0].section_names == ["Stage 1", "Stage 2"]
    assert b.bundles[0].cases[1].name.startswith("Case B")
    assert b.barometer_bara == pytest.approx(BAROMETER)
    # only the max-flow case lacks something: its gas analysis column is blank on the datasheet
    assert {(m["bundle"], b.bundles[m["bundle"]].cases[m["case"]].name, tuple(m["items"])) for m in result.missing} == {(0, "MAX FLOW CASE", ("gas composition",))}


def test_variant_names_unique_with_their_label(result):
    """The Small Bundle's MW+3 / MW-3 pages name the variant only in the page title: each variant keeps its label in its name,
    and no two cases of a bundle share a name (the design case, the run-all rows and the datasheet are keyed by it)."""
    small = result.book.bundles[1]
    names = [c.name for c in small.cases]
    assert names == ["Case D - Early Life", "Case D - Early Life MW+3", "Case D - Early Life MW-3"]
    assert [c.group for c in small.cases] == ["", "MW+3", "MW-3"]
    for b in result.book.bundles:
        assert len({c.name for c in b.cases}) == len(b.cases)
    mws = [c.sections[0].mw for c in small.cases]
    assert mws[1] == pytest.approx(mws[0] + 3, abs=0.05) and mws[2] == pytest.approx(mws[0] - 3, abs=0.05)


def test_each_case_and_section_its_own_gas(result):
    """Per-case compositions (different MW) and a stage-2 gas different from the stage-1 gas are read per column."""
    a, _b, c = result.book.bundles[0].cases[:3]
    assert mw_of(a.sections[0].components) == pytest.approx(a.sections[0].mw, rel=2e-3)
    assert mw_of(c.sections[0].components) == pytest.approx(a.sections[0].mw - 1.0, abs=0.05)        # Case C is 1 kg/kmol lighter
    assert mw_of(a.sections[1].components) < mw_of(a.sections[0].components) - 0.5                  # stage 2 after the knockout
    assert a.sections[0].components != a.sections[1].components


def test_values_units_and_basis(result):
    s1, s2 = result.book.bundles[0].cases[0].sections
    assert (s1.suction_pressure, s1.suction_pressure_unit, s1.suction_temperature) == (5.0, "barg", 38.0)
    assert (s2.discharge_pressure, s2.discharge_pressure_unit) == (52.0, "barg")
    assert (s1.flow_value, s1.flow_unit, s1.flow_basis) == (40.2, "MMSCFD", "dry")
    assert s1.vendor["head_kj_kg"] == pytest.approx(98.0) and s1.vendor["eta_p_pct"] == pytest.approx(80.5)
    assert s1.components["CH4"] == 68.0 and s1.components["PS:C7*"] == 0.4 and s1.components["H2O"] == 1.2
    assert {p.name for p in result.book.pseudo} == {"C7*", "C8*"}


def test_vendor_power_rows_read_per_case(result):
    # 0.7.6: train BHP, the power with the vendor's tolerance and the power at the driver are three different lines, one per case
    for c in result.book.bundles[0].cases:
        for s in c.sections:
            assert (s.vendor["train_power_kw"], s.vendor["tolerance_power_kw"], s.vendor["driver_power_kw"]) == (3850, 4004, 4084)
            assert s.vendor["power_kw"] in (2100, 1650)


def test_every_value_has_its_source(result):
    assert result.findings and all(f["page"] is not None and len(f["box"]) == 4 for f in result.findings)


def test_mw_cross_check_flags_the_wrong_case(result):
    # Case B states a wrong MW (Main Bundle); the Small Bundle's MW-3 page repeats the stage-1 analysis in the stage-2 column (0.7.6)
    bad = [c for c in result.checks if c["status"] != "pass" and c.get("case") is not None and "MW from the composition" in c["text"]]
    assert {(c["bundle"], c["case"]) for c in bad if c["bundle"] == 0} == {(0, 1)}
    small = result.book.bundles[1]
    cp = [c for c in bad if c["bundle"] == 1]
    assert len(cp) == 1 and cp[0]["section"] == 1 and cp[0]["kind"] == "copied_composition" and "MW-3" in small.cases[cp[0]["case"]].name
    assert "Stage 1 is repeated in this column" in cp[0]["text"] and "Likely cause" in cp[0]["text"]


def test_unknown_row_is_listed_then_learned(tmp_path, monkeypatch):
    monkeypatch.setenv("CENTRIFORGE_HOME", str(tmp_path))
    c = TestClient(__import__("compsuite.api.app", fromlist=["app"]).app)
    r = c.post("/api/casebook/import", json={"filename": "s.pdf", "data_b64": base64.b64encode(pdf()).decode(), "client": "Example client"}).json()
    row = next(u for u in r["unused"] if "margin" in u["label"].lower())
    assert c.post("/api/casebook/learn", json={"client": "Example client", "key": row["key"], "field": "vendor.turndown_pct"}).status_code == 200
    r2 = c.post("/api/casebook/import", json={"filename": "s.pdf", "import_id": r["import_id"], "client": "Example client"}).json()
    assert not [u for u in r2["unused"] if "margin" in u["label"].lower()]
    assert r2["book"]["bundles"][0]["cases"][0]["sections"][0]["vendor"]["turndown_pct"] == 12.0
    png = c.get(f"/api/casebook/page/{r['import_id']}/0.png")
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"
    assert c.get("/api/casebook/clients").json() == [{"name": "Example client", "labels": 1}]


def test_apply_converts_gauge_dry_and_runs(result):
    p = Project()
    p.case_book = result.book
    q, notes = apply(p, 0, 1)
    assert len(q.cases) == 4 and q.cases[0].is_design
    assert q.cases[0].suction_pressure_bara == pytest.approx(19.6 + BAROMETER)
    s = result.book.bundles[0].cases[0].sections[1]
    assert flow(s)[0] == pytest.approx(39.4 / (1 - 0.75 / sum(s.components.values())), rel=1e-9) and q.cases[0].flow_unit == "MMSCFD"
    assert "PS:C7*" in q.gas.components and {x.name for x in q.gas.pseudo} == {"C7*", "C8*"}
    assert q.gas.components == q.cases[0].gas.components                                    # the project gas is the design case's
    assert any("water" in n for n in notes)
    # the hand-over project is valid input for the analysis, pseudo-components included
    from compsuite.core.workflow import run_project
    res = run_project(Project.model_validate(q.model_dump(mode="json")), level="fast")
    assert res["summary"]["shaft_power_kw"] > 0


def test_units():
    assert to_bara(3.0, "barg", 1.011) == pytest.approx(4.011)
    assert to_bara(100.0, "psia", 1.0) == pytest.approx(6.89476)
    assert to_bara(300.0, "kPa(g)", 1.0) == pytest.approx(4.0)


def test_pseudo_component_estimate_close_to_heptane():
    c = estimate("C7 cut", 100.2, 684.0)          # n-heptane: MW 100.2, liquid density 684 kg/m3
    ref = COMPONENTS["nC7H16"]
    assert abs(c.tc - ref.tc) / ref.tc < 0.03
    assert abs(c.pc - ref.pc) / ref.pc < 0.12
    assert abs(c.omega - ref.omega) < 0.06
    assert mw_of({"CH4": 50, "C2H6": 50}) == pytest.approx((16.043 + 30.070) / 2)


def test_construction_pages(result):
    """Mechanical datasheet page: two-column lines, impeller count from the vane list, shaft and impeller diameters,
    critical speeds, casing, nozzles, and the settle-out note (gauge, so the barometer is added)."""
    b = {x.name: x for x in result.book.bundles}
    main, small = b["Main Bundle"].construction, b["Small Bundle"].construction
    assert main.impellers_total == 7 and small.impellers_total == 8
    assert b["Main Bundle"].mode == "vendor"
    assert main.impeller_diameters_mm == [340, 330, 320] and main.shaft_diameters_impellers_mm == [120] and main.shaft_diameter_coupling_mm == 95
    assert main.critical_speeds_rpm == [4200, 11800] and small.critical_speeds_rpm == [5100]
    assert main.casing_split == "radial" and main.max_casing_capacity_am3_h == 12000
    assert main.settle_out_pressure_bara == pytest.approx(18 + BAROMETER)
    assert [n.service for n in main.nozzles] == ["Suction - 1st stage", "Discharge - 2nd stage"] and main.nozzles[1].rating == "Class 600"
    assert "vanes" in main.source and {"page", "box", "label"} <= set(main.source["vanes"])


def test_case_without_composition_inherits_closest_mw(result):
    """The max-flow case has no gas analysis: each section takes the composition of the case of the same bundle and section
    whose stated MW is closest (Case A: 24.61 vs 24.66 in stage 1), with a visible note; it is run, not skipped."""
    from compsuite.casebook.convert import effective
    b = result.book.bundles[0]
    mx = b.cases[3]
    for si in (0, 1):
        s, note = effective(b, mx, si)
        assert s.components == b.cases[0].sections[si].components and "closest stated MW" in note and b.cases[0].name in note
        assert not mx.sections[si].components                                  # the case book itself is unchanged
    assert any(c["case"] == 3 and "is used" in c["text"] for c in result.checks)
    q, notes = apply(Project(case_book=result.book), 0, 0)
    oc = next(c for c in q.cases if c.name == "MAX FLOW CASE")
    assert oc.gas.components == b.cases[0].sections[0].components and "closest stated MW" in oc.gas_note
    # set on the case book: another base case
    bk = result.book.model_copy(deep=True)
    bk.bundles[0].cases[3].sections[0].gas_from = bk.bundles[0].cases[2].name
    assert effective(bk.bundles[0], bk.bundles[0].cases[3], 0)[0].components == bk.bundles[0].cases[2].sections[0].components


def test_apply_gives_every_case_its_own_gas(result):
    """Hand-over of a section: each operating case carries the composition of that case at that section's inlet; stage 2 uses
    the stage-2 gas. The analysis then computes each case with its own gas: the lighter Case C has a lower MW at suction."""
    p = Project(case_book=result.book)
    q1, _ = apply(p, 0, 0)
    q2, _ = apply(p, 0, 1)
    b = result.book.bundles[0]
    for q, si in ((q1, 0), (q2, 1)):
        for oc, c in zip(q.cases, b.cases):
            want = c.sections[si].components or b.cases[0].sections[si].components
            assert oc.gas.components == {k: v for k, v in want.items() if v}
    assert mw_of(q2.cases[0].gas.components) < mw_of(q1.cases[0].gas.components)
    from compsuite.core.workflow import run_project
    res = run_project(q1, level="fast")
    mw = {r["case"]: r["mw"] for r in res["case_gas"]}
    assert mw["Case C - Turndown"] == pytest.approx(mw_of(b.cases[2].sections[0].components), rel=1e-3)
    assert mw["Case C - Turndown"] < mw[q1.cases[0].name] - 0.9
    assert all(r["k1"] > 1.0 and 0.8 < r["z1"] <= 1.0 for r in res["case_gas"])


def test_old_project_files_get_their_case_gas(result):
    """A project saved before 0.7.4 (operating cases from the case book without a gas) loads with each case's gas again."""
    q, _ = apply(Project(case_book=result.book), 1, 0)
    d = q.model_dump(mode="json")
    for c in d["cases"]:
        del c["gas"], c["gas_note"]
    r = Project.model_validate(d)
    assert [c.gas.components for c in r.cases] == [c.gas.components for c in q.cases]
    d["case_book"]["bundle_analysis"] = False           # a project that does not use the case book keeps the project gas
    assert all(c.gas is None for c in Project.model_validate(d).cases)


def test_gas_cache_and_cubic_roots():
    """make_gas returns one set-up per composition (normalised); the closed-form cubic gives the companion-matrix roots."""
    import numpy as np
    from compsuite.thermo.backends import make_gas
    from compsuite.thermo.eos import PengRobinson
    assert make_gas({"CH4": 90, "C2H6": 10}) is make_gas({"CH4": 0.9, "C2H6": 0.1})
    assert make_gas({"CH4": 90, "C2H6": 10}) is not make_gas({"CH4": 80, "C2H6": 20})
    for A, B in ((0.05, 0.01), (0.9, 0.08), (2.0, 0.1), (0.4, 0.05)):
        r = np.roots([1.0, -(1 - B), A - 3 * B**2 - 2 * B, -(A * B - B**2 - B**3)])
        ref = np.sort(r[np.abs(r.imag) < 1e-9].real)
        ref = ref[ref > B]
        assert np.allclose(PengRobinson._roots(A, B), ref, rtol=1e-12, atol=1e-14)


def test_long_variant_names_stay_unique(result):
    """Case labels are not cut: three variants of a long case name stay three operating cases (before 0.7.4 the name was cut at
    60 characters, which merged them and their datasheet values)."""
    bk = result.book.model_copy(deep=True)
    long = "Case 15 - Invented Long Description - Summer - Year 2099 Max. Mol. Wt. Case"
    for c in bk.bundles[1].cases:
        c.name = long + (f" {c.group}" if c.group else "")
    q, _ = apply(Project(case_book=bk), 1, 0)
    assert len({c.name for c in q.cases}) == len(q.cases) == 3 and q.cases[1].name.endswith("MW+3")


def test_construction_form_pages(result):
    """API 617-style two-column form: a MATERIAL row belongs to the heading above it in the same half (impeller, shaft, balance
    piston, casing, diaphragms; labyrinth sub-labels and bearing radial / thrust go to `materials`); torsional critical speeds are
    not lateral ones; speeds, pressure design, service, seal, bearings and weights; MPa(g) converted to barg."""
    b = {x.name: x for x in result.book.bundles}
    m, s = b["Main Bundle"].construction, b["Small Bundle"].construction
    assert m.critical_speeds_rpm == [4200, 11800]                      # 1350 / 6100 rpm are torsional
    d = b["Main Bundle"].construction_detail
    assert d.torsional_critical_speeds_rpm == [1350, 6100] and d.relief_set_barg_per_section == [31, 58]
    assert (m.impeller_material, m.shaft_material, m.balance_piston_material) == ("ASTM A182 F6NM", "AISI 4140", "17-4PH")
    assert (m.casing_material, m.diaphragm_material) == ("ASTM A216 WCB", "ASTM A216 WCB")
    assert m.materials["labyrinths – interstage"] == "AA 6082" and m.materials["labyrinths – balance piston"] == "FILLED PTFE"
    assert m.materials["bearings – thrust (pad)"] == "copper backed"   # the ticked option
    assert (m.mcs_rpm, m.trip_rpm, m.balance_piston_diameter_mm) == (11550, 12700, 236)
    assert (m.mawp_barg, m.hydrotest_barg, m.relief_set_barg, m.max_design_temperature_c, m.mdmt_c) == (62, 93, 58, 175, -29)
    assert m.sour_service is True and m.h2s_mol_pct == pytest.approx(0.15) and m.chlorides_ppm == 35000
    assert m.end_seal_type == "tandem dry gas seal" and (m.bearing_journal_type, m.bearing_thrust_type) == ("tilting pad", "tapered land")
    assert m.weights_kg == {"compressor": 9800, "driver": 14500, "base": 6200, "rotor": 410, "driver rotor": 2900, "total shipping": 31800}
    assert s.impellers_total == 8 and s.impeller_diameters_mm == [360, 360, 350, 350, 350, 340, 340, 340] and s.mawp_barg == pytest.approx(46.0)
    assert s.impeller_material == "UNS N07718" and s.mcs_rpm == 13900 and s.materials == {}
    assert {"page", "box", "label"} <= set(m.source["mawp_barg"]) and "ALLOWABLE" in m.source["mawp_barg"]["label"].upper()
    assert any(c["status"] == "attention" and "3 impeller diameters for 7" in c["text"] for c in result.checks)


def test_material_mapping():
    from compsuite.casebook.construction import material_key
    for txt, key in (("AISI 4340 with NACE MR0175", "AISI 4340 Q&T"), ("ASTM A350 LF2 CLASS 1", "ASTM A350 LF2"), ("ASTM B637-Gr.718", "Alloy 718"),
                     ("B637 / 718", "Alloy 718"), ("17-4PH", "17-4PH H1150"), ("ASTM A182 F6NM", "ASTM A182 F6NM"), ("UNS N07718", "Alloy 718"),
                     ("ASTM A350 LF2 / ASTM A352 LCB / UNS N06625", "ASTM A350 LF2"), ("ASTM A216 WCB", "ASTM A216 WCB")):
        assert material_key(txt)[0] == key, txt
    assert material_key("ASTM B209")[0] is None and "not in the materials database" in material_key("ASTM B209")[1]
    assert material_key("ASTM A350 LF2", "impeller")[0] is None                   # listed for casing, not impeller use


def test_apply_vendor_construction(result):
    """Vendor mode: the stated construction replaces the estimates, each with a note; MCS / trip become % of the rated speed
    (11550 / 11000 rpm = 105 %); impeller data per impeller. Design mode: nothing is replaced."""
    book = result.book.model_copy(deep=True)
    book.bundles[0].speed_rated_rpm = 11000
    p, notes = apply(Project(case_book=book), 0, 0)
    assert (p.shaft.impeller_material, p.shaft.material, p.casing_material) == ("ASTM A182 F6NM", "AISI 4140 Q&T", "ASTM A216 WCB")
    assert p.design_basis.max_continuous_speed_pct == pytest.approx(105.0) and p.design_basis.trip_speed_pct == pytest.approx(100 * 12700 / 11000, abs=1e-3)
    assert p.shaft.balance_piston_diameter_mm == 236 and p.shaft.shaft_diameter_at_impellers_mm == 120
    assert p.seals.shaft_end_seal == "dry_gas_tandem" and p.bearings.journal_type == "tilting_pad" and p.bearings.rotor_weight_drawing_kg == 410
    assert [v.blades for v in p.impeller_vendor] == [15, 15, 17, 15, 13, 13, 11] and all(v.D2_mm is None for v in p.impeller_vendor)  # 3 diameters for 7
    assert any("Impeller material from the vendor datasheet" in n for n in notes) and any("Maximum continuous speed" in n for n in notes)
    book.bundles[0].mode = "design"
    q, notes2 = apply(Project(case_book=book), 0, 0)
    assert q.shaft.impeller_material == Project().shaft.impeller_material and not any("vendor datasheet" in n for n in notes2)


def test_march_per_impeller_diameters():
    """Limiting cases of the per-impeller march: equal diameters give the one-diameter result; unequal ones share the section head
    in proportion to D2^2 at one head coefficient, and the heads still add up to the section head."""
    from compsuite.aero.sizing import _march
    from compsuite.core.model import DesignBasis
    from compsuite.thermo.backends import make_gas
    gas = make_gas({"CH4": 90, "C2H6": 10}, "pr")
    sec = {"T_in": 300.0, "P_in": 20e5, "head": 120e3}
    a1, db = gas.state(300.0, 20e5).sound, DesignBasis()
    one = _march(gas, 10.0, [sec], [3], 0.40, 230.0, db, a1)
    same = _march(gas, 10.0, [sec], [3], 0.40, 230.0, db, a1, [0.40, 0.40, 0.40])
    assert [x["head"] for x in same] == pytest.approx([x["head"] for x in one], rel=1e-12)
    assert [x["eta"] for x in same] == pytest.approx([x["eta"] for x in one], rel=1e-12)
    d = [0.42, 0.40, 0.38]
    st = _march(gas, 10.0, [sec], [3], 0.40, 230.0, db, a1, d)
    assert sum(x["head"] for x in st) == pytest.approx(120e3, rel=1e-12)
    assert [x["U2_m_s"] for x in st] == pytest.approx([230.0 * di / 0.40 for di in d])
    assert len({round(x["psi"], 12) for x in st}) == 1 and st[0]["head"] / st[2]["head"] == pytest.approx((0.42 / 0.38) ** 2)


def test_vendor_construction_in_the_analysis():
    """One run of the Small Bundle in vendor mode: every impeller at the vendor's tip diameter, MCS and trip at the vendor's
    speeds, casing design pressure = MAWP + barometer, design temperature, impeller material, and the replacements in the record."""
    from compsuite.core.workflow import run_project
    r = extract(read(pdf(), "sheet.pdf"))
    r.book.bundles[1].speed_rated_rpm = 13000
    p, _ = apply(Project(case_book=r.book), 1, 0)
    res = run_project(p, "fast")
    cas = res["casings"][0]
    assert [i["D2_mm"] for i in cas["impellers"]["impellers"]] == pytest.approx([360, 360, 350, 350, 350, 340, 340, 340])
    st = res["sizing"]["stages"]
    assert [x["U2_m_s"] for x in st] == pytest.approx([13000 * 3.141592653589793 / 30 * d / 2e3 for d in (360, 360, 350, 350, 350, 340, 340, 340)])
    sp = cas["lateral"]["speeds"]
    assert sp["mcs_rpm"] == pytest.approx(13900, rel=1e-6) and sp["trip_rpm"] == pytest.approx(15290, rel=1e-6)
    c = res["geometry"]["casing"]
    assert c["design_pressure_bara"] == pytest.approx(46.0 + BAROMETER) and c["design_pressure_from"] == "vendor MAWP" and c["type"] == "barrel"
    assert res["materials"]["impeller"]["selected"]["key"] == "Alloy 718"
    assert any("from the vendor datasheet" in a for a in res["sizing"]["trace"].assumptions)


def test_stated_balance_piston_sets_the_thrust():
    """A stated balance-piston diameter replaces the sized one; the piston force is dp pi/4 (d_bp^2 - d_s^2) and the residual
    thrust = gross - piston force (hand check of the rotor's thrust balance)."""
    import math
    from compsuite.core.workflow import run_project
    r = extract(read(pdf(), "sheet.pdf"))
    p, _ = apply(Project(case_book=r.book), 1, 0)
    p.shaft.balance_piston_diameter_mm = 260.0
    p.seals.balance_piston_role = "separate_piston"    # 0.7.11: back-to-back, so the end piston only when stated as one
    rot = run_project(p, "fast")["casings"][0]["rotor"]
    th = rot["thrust"]
    assert rot["balance_piston_diameter_m"] == pytest.approx(0.260)
    f = max(th["piston_p_up_pa"] - th["piston_p_down_pa"], 0) * math.pi / 4 * (0.260**2 - rot["seal_diameter_m"] ** 2)
    assert th["balance_piston_n"] == pytest.approx(f, rel=1e-9) and th["residual_n"] == pytest.approx(th["gross_impeller_n"] - f, rel=1e-9)


def test_fit_span_shrinks_seal_zones_then_gap_then_pitches():
    """A stated bearing span: seal zones shrink to 0.20 m first, then the gap between sections to 0.3 D2, then the pitches."""
    from compsuite.mechanical.rotor import _fit_span
    pitches = [0.15] * 6
    nat = 0.06 + 0.10 + 0.10 + 2 * 0.33 + 0.9 + 0.25                     # L_j + 0.10 + L_bp + 2 end zones + pitches + one gap
    f = _fit_span(nat - 0.10, 0.06, 0.10, 0.33, pitches, 0.25, 1, 0.5)
    assert f["natural_span"] == pytest.approx(nat) and f["end_zone"] == pytest.approx(0.28) and f["pitch_factor"] == 1.0
    f = _fit_span(nat - 0.40, 0.06, 0.10, 0.33, pitches, 0.25, 1, 0.5)   # 0.26 from the zones, 0.10 from the gap, 0.04 from the pitches
    assert (f["end_zone"], f["gap"]) == pytest.approx((0.20, 0.15)) and sum(f["pitches"]) == pytest.approx(0.86)
    f = _fit_span(nat + 0.2, 0.06, 0.10, 0.33, pitches, 0.25, 1, 0.5)    # longer: every zone stretched alike
    k = (nat + 0.2 - 0.26) / (nat - 0.26)
    assert f["end_zone"] == pytest.approx(0.33 * k) and f["pitch_factor"] == pytest.approx(k)


def test_vendor_rotor_data_in_the_rotor_model(result):
    """Journal diameter and length, bearing span and balance-piston clearance stated on the sheet set the rotor and seal model in
    vendor mode; the rotor mass is compared with the stated rotor weight (without the coupling half)."""
    from compsuite.casebook.convert import apply
    from compsuite.core.workflow import run_project
    d = result.book.bundles[0].construction_detail
    assert (d.journal_diameter_mm, d.journal_length_mm, d.bearing_span_mm) == (105, 66, 1650)
    assert d.balance_piston_clearance_diametral_mm == pytest.approx(0.48) and d.balance_piston_leakage_kg_h == [900]
    p = Project()
    p.case_book = result.book.model_copy(deep=True)
    q, notes = apply(p, 0, 1)
    assert q.shaft.bearing_span_mm == 1650 and q.shaft.journal_diameter_mm == 105 and q.seals.balance_piston_clearance_mm == pytest.approx(0.24)
    assert q.bearings.length_to_diameter == pytest.approx(66 / 105, abs=1e-4) and any("Bearing span from the vendor datasheet" in n for n in notes)
    x = run_project(q, "fast")
    ro = x["casings"][0]["rotor"]
    assert ro["bearing_span_m"] == pytest.approx(1.65) and ro["journal_diameter_m"] == pytest.approx(0.105)
    assert ro["bearing_z_m"][0] == pytest.approx(q.shaft.coupling_overhang_mm / 1e3)
    # 0.7.10: the stated clearance goes to the seal the vendor's "balance piston" is read as (seals.balance_piston_role):
    # the centre drum (division wall) on a back-to-back rotor by default, the end piston otherwise.
    se = x["casings"][0]["seals"]
    held = (next(s for s in se["section_seals"] if s["kind"] == "division_wall") if se["piston_role"] == "centre_drum"
            else se["balance_piston"])
    assert held["clearance_mm"] == pytest.approx(0.24)
    m = ro["shaft_mass_kg"]
    assert ro["mass_without_coupling_kg"] == pytest.approx(m + sum(a["mass_kg"] for a in ro["masses"] if a["kind"] != "coupling"))
    w = next(c for c in x["bundle"]["checks"] if c["item"] == "Rotor weight")
    assert "410 kg" in w["text"] and w["status"] == "attention"
    assert any("Bearing span 1650 mm as entered" in a for a in ro["trace"].assumptions)
