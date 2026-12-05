"""Machine geometry (0.6.3): stator, casing, nozzles and the cross-section outline. Invented datasheet only."""

import json
import math
import sys
from pathlib import Path

import pytest

from compsuite.casebook.convert import apply
from compsuite.casebook.extract import extract
from compsuite.casebook.tokens import read
from compsuite.core.model import Project
from compsuite.core.trace import jsonable
from compsuite.core.workflow import run_project
from compsuite.geometry.model import flange_class, nozzle_bore_mm

sys.path.insert(0, str(Path(__file__).parent))
from fixtures.sample_datasheet import pdf  # noqa: E402


@pytest.fixture(scope="module")
def bundle_project():
    p = Project()
    p.case_book = extract(read(pdf(), "sample.pdf"), {}).book
    return apply(p, 0, 1)[0]


@pytest.fixture(scope="module")
def geo(bundle_project):
    return run_project(bundle_project, "fast")["geometry"]


def test_stator_and_back_to_back_order(geo):
    st = geo["stages"]
    assert geo["arrangement"] == "back_to_back"
    for s in st:
        assert s["D3_mm"] == pytest.approx(1.55 * s["D2_mm"])
        assert s["stator_outer_mm"] > s["D3_mm"]
    for sec in {s["section"] for s in st}:
        ss = [s for s in st if s["section"] == sec]
        assert ss[-1]["exit"] == "discharge collector" and all(s["exit"] == "return channel" for s in ss[:-1])
    s2 = [s for s in st if s["direction"] < 0]
    assert s2 and s2[0]["z_center_mm"] > s2[-1]["z_center_mm"]          # section 2 starts at the NDE end
    assert geo["casing"]["inner_diameter_mm"] >= max(s["stator_outer_mm"] for s in st)


def test_casing_wall_and_design_pressure(geo, bundle_project):
    c = geo["casing"]
    P, R = (c["design_pressure_bara"] - 1.01325) / 10, c["inner_diameter_mm"] / 2
    t_req = P * R / (c["allowable_mpa"] - 0.6 * P) + 3.0
    assert t_req <= c["shell_mm"] < t_req + 5 or c["shell_mm"] == 15
    assert c["hoop_stress_mpa"] <= c["allowable_mpa"] * 1.0001
    settle = bundle_project.case_book.bundles[0].construction.settle_out_pressure_bara
    if settle:
        assert c["design_pressure_bara"] >= settle
    assert c["outer_diameter_mm"] == pytest.approx(c["inner_diameter_mm"] + 2 * c["shell_mm"])


def test_nozzles(geo):
    assert len(geo["nozzles"]) == 2 * len({s["section"] for s in geo["stages"]})
    for n in geo["nozzles"]:
        assert n["velocity_m_s"] <= n["target_m_s"] * 1.0001 or n["nps_in"] == 48
        assert geo["casing"]["z0_mm"] < n["z_mm"] < geo["casing"]["z1_mm"]
        assert n["class"] == geo["casing"]["flange_class"]
    assert flange_class(15, 40) == 150 and flange_class(60, 40) == 600 and flange_class(50, 300) == 600
    assert nozzle_bore_mm(8) == pytest.approx(219.1 - 2 * 12.7)


def test_outline_masses_and_json(geo):
    layers = {s["layer"] for s in geo["outline"]}
    assert {"SHAFT", "IMPELLER", "PASSAGE", "CASING", "NOZZLE", "BEARING", "SEAL", "CENTRE"} <= layers
    assert all(math.isfinite(v) for s in geo["outline"] for p in s["pts"] for v in p)
    m = geo["masses"]
    assert 0 < m["rotor_kg"] < m["bundle_kg"] < m["total_kg"]
    json.dumps(jsonable(geo))


def test_inputs_override_and_checks(bundle_project):
    p = bundle_project.model_copy(deep=True)
    p.geometry.casing_id_mm = 300
    p.geometry.design_pressure_bara = 120
    p.geometry.casing_type = "horizontal_split"
    g = run_project(p, "fast")["geometry"]
    assert g["casing"]["design_pressure_bara"] == 120 and g["casing"]["type"] == "horizontal_split"
    assert any(c["item"] == "Casing bore" and c["status"] == "fail" for c in g["checks"])


def test_single_section_project():
    g = run_project(Project(), "fast")["geometry"]
    assert g["arrangement"] == "in_line" and len(g["nozzles"]) == 2
    assert all(s["direction"] == 1 for s in g["stages"])
