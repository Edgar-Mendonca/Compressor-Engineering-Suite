"""0.7.13, audit CF-006 to CF-013: impossible or ambiguous inputs are rejected with a clear message (HTTP 422 with the
field path), a misspelt field is reported instead of being dropped, and the limits reach the JSON schema."""
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from compsuite.api.app import app
from compsuite.core.model import Project

BAD = {
    "empty_cases": ({"cases": []}, "at least one operating case"),
    "two_design_cases": ({"cases": [{"name": "A", "is_design": True}, {"name": "B", "is_design": True}]}, "only one case can be the design case"),
    "duplicate_names": ({"cases": [{"name": "A", "is_design": True}, {"name": "A"}]}, "unique"),
    "negative_shaft_length": ({"shaft": {"sections_override": [{"length_mm": -10, "od_mm": 20}]}}, "greater than 0"),
    "bore_above_od": ({"shaft": {"sections_override": [{"length_mm": 10, "od_mm": 20, "id_mm": 30}]}}, "bore"),
    "negative_mass": ({"shaft": {"masses_override": [{"label": "x", "position_mm": 0, "mass_kg": -1, "ip_kgm2": 0, "it_kgm2": 0}]}}, "greater than or equal"),
    "zero_stages": ({"design_basis": {"stages_override": 0}}, "stages_override"),
    "inverted_speeds": ({"design_basis": {"min_operating_speed_pct": 100, "max_continuous_speed_pct": 90, "trip_speed_pct": 95}}, "ordered"),
    "trip_not_above_mcs": ({"design_basis": {"max_continuous_speed_pct": 110, "trip_speed_pct": 110}}, "ordered"),
    "negative_clearance_limit": ({"criteria": {"clearance_ratio_limit": -1}}, "clearance_ratio_limit"),
    "negative_unbalance_multiplier": ({"criteria": {"unbalance_multiplier": -1}}, "unbalance_multiplier"),
}


@pytest.mark.parametrize("name", BAD)
def test_model_rejects(name):
    data, word = BAD[name]
    with pytest.raises(ValidationError) as e:
        Project.model_validate(data)
    assert word in str(e.value)


@pytest.mark.parametrize("name", ["empty_cases", "two_design_cases", "zero_stages", "inverted_speeds", "negative_clearance_limit"])
def test_api_returns_422_not_500(name):
    p = Project().model_dump()
    for k, v in BAD[name][0].items():
        if isinstance(v, dict):
            p[k].update(v)
        else:
            p[k] = v
    r = TestClient(app, raise_server_exceptions=False).post("/api/run", json={"project": p, "level": "fast"})
    assert r.status_code == 422, r.text[:300]


def test_valid_edge_values_are_accepted():
    Project.model_validate({"design_basis": {"min_operating_speed_pct": 100, "max_continuous_speed_pct": 100, "trip_speed_pct": 105,
                                             "stages_override": 1}})
    Project.model_validate({"cases": [{"name": "A"}]})          # no design case: the first is the design case
    Project.model_validate({"shaft": {"sections_override": [{"length_mm": 10, "od_mm": 20, "id_mm": 0}]}})


def test_unknown_field_is_reported_not_dropped_silently():
    p = Project.model_validate({"cases": [{"name": "Rated", "suction_pressure_bar": 15}], "design_basis": {"tip_speed": 1}})
    assert p._unknown == ["cases[0].suction_pressure_bar", "design_basis.tip_speed"]
    assert Project.model_validate(Project().model_dump())._unknown == []
    body = Project().model_dump()
    body["cases"][0]["suction_pressure_bar"] = 15
    j = TestClient(app).post("/api/run", json={"project": body, "level": "fast"}).json()
    assert j["input_warnings"] == ["cases[0].suction_pressure_bar"]
    row = [i for i in j["checklist"]["items"] if i["check"] == "Unrecognised input fields (not used)"]
    assert row and row[0]["status"] == "review" and "suction_pressure_bar" in row[0]["note"]


def test_limits_are_in_the_json_schema():
    d = Project.model_json_schema()["$defs"]
    sp = d["OperatingCase"]["properties"]["suction_pressure_bara"]
    assert sp["minimum"] == 0.05 and sp["maximum"] == 1000
    st = d["DesignBasis"]["properties"]["stages_override"]["anyOf"][0]
    assert st["minimum"] == 1
    assert d["Criteria"]["properties"]["unbalance_multiplier"]["exclusiveMinimum"] == 0
