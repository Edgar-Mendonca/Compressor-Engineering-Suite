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


def test_every_value_has_its_source(result):
    assert result.findings and all(f["page"] is not None and len(f["box"]) == 4 for f in result.findings)


def test_mw_cross_check_flags_the_wrong_case(result):
    bad = [c for c in result.checks if c["status"] != "pass" and c.get("case") is not None and "MW from the composition" in c["text"]]
    assert bad and {c["case"] for c in bad} == {1} and {c["bundle"] for c in bad} == {0}


def test_unknown_row_is_listed_then_learned(tmp_path, monkeypatch):
    monkeypatch.setenv("CENTRIFORGE_HOME", str(tmp_path))
    c = TestClient(__import__("compsuite.api.app", fromlist=["app"]).app)
    r = c.post("/api/casebook/import", json={"filename": "s.pdf", "data_b64": base64.b64encode(pdf()).decode(), "client": "Example client"}).json()
    row = next(u for u in r["unused"] if "tolerance" in u["label"].lower())
    assert c.post("/api/casebook/learn", json={"client": "Example client", "key": row["key"], "field": "vendor.train_power_kw"}).status_code == 200
    r2 = c.post("/api/casebook/import", json={"filename": "s.pdf", "import_id": r["import_id"], "client": "Example client"}).json()
    assert not [u for u in r2["unused"] if "tolerance" in u["label"].lower()]
    assert r2["book"]["bundles"][0]["cases"][0]["sections"][0]["vendor"]["train_power_kw"] == 2180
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
