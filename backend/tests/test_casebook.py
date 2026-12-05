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
from fixtures.sample_datasheet import BAROMETER, CASES, pdf, xlsx  # noqa: E402


@pytest.fixture(scope="module", params=["pdf", "xlsx"])
def result(request):
    data = pdf() if request.param == "pdf" else xlsx()
    return extract(read(data, f"sheet.{request.param}"))


def test_bundles_cases_sections(result):
    b = result.book
    assert [x.name for x in b.bundles] == list(CASES)
    assert [len(x.cases) for x in b.bundles] == [len(v) for v in CASES.values()]
    assert b.bundles[0].section_names == ["Stage 1", "Stage 2"]
    assert b.bundles[0].cases[1].name.startswith("Case B")
    assert b.barometer_bara == pytest.approx(BAROMETER)
    assert not result.missing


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
    bad = [c for c in result.checks if c["status"] != "pass" and c.get("case") is not None]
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
    assert len(q.cases) == 3 and q.cases[0].is_design
    assert q.cases[0].suction_pressure_bara == pytest.approx(19.6 + BAROMETER)
    s = result.book.bundles[0].cases[0].sections[1]
    assert flow(s)[0] == pytest.approx(39.4 / (1 - 0.75 / sum(s.components.values())), rel=1e-9) and q.cases[0].flow_unit == "MMSCFD"
    assert "PS:C7*" in q.gas.components and {x.name for x in q.gas.pseudo} == {"C7*", "C8*"}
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
