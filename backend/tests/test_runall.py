"""Run-all cases, vendor comparison, datasheet and the all-cases report. Uses the invented datasheet only."""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from compsuite.casebook import datasheet as DS
from compsuite.casebook.extract import extract
from compsuite.casebook.runall import SURGE_CONTROL, compare, run_all
from compsuite.casebook.tokens import read
from compsuite.core.model import DatasheetLine, Project
from compsuite.core.trace import jsonable

sys.path.insert(0, str(Path(__file__).parent))
from fixtures.sample_datasheet import pdf  # noqa: E402


@pytest.fixture(scope="module")
def project():
    p = Project()
    p.case_book = extract(read(pdf(), "sample.pdf"), {}).book
    return p


@pytest.fixture(scope="module")
def run(project):
    return jsonable(run_all(project, n_points=5))


def test_every_case_runs_with_its_own_gas(project, run):
    book = project.case_book
    assert len(run["sections"]) == sum(len(b.section_names) for b in book.bundles)
    assert run["summary"]["cases"] == sum(len(b.cases) * len(b.section_names) for b in book.bundles)
    for s in run["sections"]:
        m = s["machine"]
        assert m["stages"] >= 1 and m["speed_rpm"] > 0
        assert sum(c["is_design"] for c in s["cases"]) == 1
        for c in s["cases"]:
            assert c["mw"] > 0 and c.get("map", {}).get("lines")
            if c["feasible"]:
                assert c["discharge_bara"] >= c["discharge_req_bara"] * 0.995
                if c["governs"]:
                    assert c["discharge_bara"] == pytest.approx(c["discharge_req_bara"], rel=2e-3)
                assert c["power_kw"] > c["gas_power_kw"] > 0


def test_design_case_on_the_same_machine(run):
    s = run["sections"][0]
    d = next(c for c in s["cases"] if c["is_design"])
    assert d["speed_rpm"] == pytest.approx(s["machine"]["speed_rpm"], rel=5e-3)   # the design case needs design speed


def test_low_flow_case_recycles(project):
    p = project.model_copy(deep=True)
    sec = p.case_book.bundles[0].cases[0].sections[0]
    p.case_book.bundles[0].cases.append(p.case_book.bundles[0].cases[0].model_copy(deep=True, update={"name": "Low flow"}))
    low = p.case_book.bundles[0].cases[-1].sections[0]
    if low.mass_flow_kg_h:
        low.mass_flow_kg_h *= 0.4
    else:
        low.flow_value = sec.flow_value * 0.4
    r = run_all(p, with_maps=False)
    c = next(c for c in r["sections"][0]["cases"] if c["name"] == "Low flow")
    assert c["recycle_kg_h"] > 0 and c["turndown_pct"] == pytest.approx(SURGE_CONTROL * 100, abs=0.5)
    assert any("Recycle" in n for n in c["notes"])


def test_compare_statuses():
    out = {x["item"]: x for x in compare({"power_kw": 1030.0, "eta_p_pct": 78.0, "speed_rpm": None}, {"power_kw": 1000, "eta_p_pct": 82, "speed_rpm": 9000})}
    assert out["Shaft power"]["status"] == "pass" and out["Shaft power"]["diff"] == pytest.approx(3.0)
    assert out["Polytropic efficiency"]["status"] == "attention" and out["Polytropic efficiency"]["diff_unit"] == "points"
    assert out["Speed"]["status"] == "review"


def test_datasheet_vendors_custom_lines_and_checks(project, run):
    p = project.model_copy(deep=True)
    s = run["sections"][0]
    c = s["cases"][0]
    p.datasheet.vendors = ["Vendor A", "Vendor B"]
    p.datasheet.custom = [DatasheetLine(key="noise", label="Noise at 1 m", unit="dB(A)")]
    k = lambda line: DS.key(s["bundle"], s["section"], c["case"], line)  # noqa: E731
    p.datasheet.values = {k("power_kw"): [f"{c['power_kw']:.0f}", f"{c['power_kw'] * 1.2:.0f}"],
                          k("discharge_out_bara"): ["", f"{c['discharge_req_bara'] * 0.9:.2f}"], k("noise"): ["85", None]}
    d = DS.build(p, run, 0, 0, c["case"])
    assert d["vendors"] == ["Vendor A", "Vendor B"]
    lines = {ln["key"]: ln for ln in d["lines"]}
    assert lines["noise"]["custom"] and lines["noise"]["vendors"] == ["85", None]
    assert lines["suction_bara"]["specified"] is not None and lines["power_kw"]["ours"] == pytest.approx(c["power_kw"])
    txt = " ".join(x["text"] for x in d["checks"])
    assert "Vendor B" in txt and "below the required" in txt
    assert not any(x["vendor"] == "Vendor A" and x["line"] == "Shaft power" for x in d["checks"])
    p.datasheet.hidden = ["stages"]
    assert "stages" not in {ln["key"] for ln in DS.build(p, run, 0, 0)["lines"]}


def test_us_units():
    assert DS.show(10.0, "bara", "US") == "145.0" and DS.unit_label("bara", "US") == "psia"
    assert DS.show(100.0, "°C", "US") == "212.0" and DS.show(1000.0, "kW", "US") == "1,341"
    assert DS.show(4, "", "US") == "4" and DS.show("n/a", "kW", "SI") == "n/a"


def test_reports(project, run):
    from compsuite.reporting.runall_report import report_docx, report_pdf, report_xlsx
    assert report_pdf(project, run)[:5] == b"%PDF-"
    for fn in (report_docx, report_xlsx):
        assert fn(project, run)[:2] == b"PK"


def test_api(project):
    from compsuite.api.app import app
    cl = TestClient(app)
    pj = project.model_dump(mode="json")
    r = cl.post("/api/casebook/runall", json={"project": pj, "maps": False})
    assert r.status_code == 200 and r.json()["summary"]["cases"] > 0
    d = cl.post("/api/casebook/datasheet", json={"project": pj, "run": r.json(), "bundle": 0, "section": 1})
    assert d.status_code == 200 and d.json()["section"] == project.case_book.bundles[0].section_names[1]
    assert cl.post("/api/casebook/runall", json={"project": Project().model_dump(mode="json")}).status_code == 422
    assert cl.post("/api/casebook/report/txt", json={"project": pj}).status_code == 404


def test_one_speed_per_bundle_case(run):
    for b in run["bundles"]:
        for bc in b["cases"]:
            rows = [c for s in run["sections"] if s["bundle"] == b["bundle"] for c in s["cases"] if c["case"] == bc["case"]]
            assert len(rows) == bc["sections"] and sum(r["governs"] for r in rows) == 1
            for r in rows:
                assert r["speed_rpm"] == pytest.approx(bc["speed_rpm"], rel=2.5e-3)   # within 0.2 % a section keeps its own solution
                if not r["governs"]:
                    assert r["own_speed_pct"] <= bc["speed_pct"] + 0.2
            assert bc["power_kw"] == pytest.approx(sum(r["power_kw"] for r in rows))


def test_bundle_machine_split_and_back_to_back(project):
    from compsuite.casebook.machine import build_machine
    from compsuite.core.model import SectionMachine
    p = project.model_copy(deep=True)
    b = p.case_book.bundles[0]
    b.mode, b.construction.impellers_total = "vendor", 7
    s = build_machine(p, 0)
    assert s["n_stages"] == 7 and len(s["stages_per_section"]) == 2
    h = [x["head"] for x in s["sections"]]
    assert (s["stages_per_section"][0] >= s["stages_per_section"][1]) == (h[0] >= h[1])     # split follows the head
    assert {x["direction"] for x in s["stages"] if x["section"] == 1} == {-1}                  # back-to-back: second section reversed
    b.machine = [SectionMachine(impellers=5), SectionMachine()]
    assert build_machine(p, 0)["stages_per_section"] == [5, 2]                                  # an edited count is kept
    b.arrangement = "in_line"
    assert {x["direction"] for x in build_machine(p, 0)["stages"]} == {1}


def test_full_analysis_on_the_whole_bundle(project):
    from compsuite.casebook.convert import apply
    from compsuite.core.workflow import run_project
    p = project.model_copy(deep=True)
    p.case_book.bundles[0].mode, p.case_book.bundles[0].construction.impellers_total = "vendor", 7
    p, _ = apply(p, 0, 1)
    r = run_project(p, "fast")
    cas = r["casings"][0]
    assert len(cas["impellers"]["impellers"]) == 7 and r["bundle"]["arrangement"] == "back_to_back"
    labels = [x["label"] for x in cas["rotor"]["sections"]]
    assert "Division wall" in labels and labels.index("Division wall") == labels.index("Impeller 7") - 1   # section 2 starts at the NDE end
    assert all(len(o) and o.get("case") for o in r["operating_points"])
