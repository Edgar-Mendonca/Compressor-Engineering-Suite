"""0.7.13, audit CF-003: a gas composition is checked before it is normalised; nothing is dropped silently."""
import math

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from compsuite.core.model import GasComposition, Project
from compsuite.thermo.backends import coolprop_available, make_gas


@pytest.mark.parametrize("comp, word", [
    ({"CH4": 90, "H2S": -10}, "H2S"),
    ({"CH4": 90, "C2H6": math.nan}, "C2H6"),
    ({"CH4": math.inf}, "CH4"),
    ({"CH4": 0, "N2": 0}, "zero"),
    ({"CH4": 90, "Methanol-x": 10}, "unknown"),
])
def test_model_rejects_bad_composition(comp, word):
    with pytest.raises(ValidationError) as e:
        GasComposition(components=comp)
    assert word in str(e.value)


@pytest.mark.parametrize("comp", [{"CH4": 90, "H2S": -10}, {"CH4": math.nan}, {"CH4": 0.0}])
def test_property_model_rejects_bad_composition(comp):
    with pytest.raises(ValueError):
        make_gas(comp)


@pytest.mark.skipif(not coolprop_available(), reason="CoolProp not installed")
def test_coolprop_rejects_negative():
    with pytest.raises(ValueError):
        make_gas({"CH4": 90, "H2S": -10}, "coolprop")


def test_zero_entries_are_allowed_and_left_out():
    g = make_gas({"CH4": 90, "H2S": 0, "CO2": 10})
    assert set(g.composition) == {"CH4", "CO2"} and abs(g.composition["CH4"] - 0.9) < 1e-12


def test_api_returns_422_naming_the_component():
    from compsuite.api.app import app
    p = Project().model_dump()
    p["gas"]["components"] = {"CH4": 90, "H2S": -10}
    r = TestClient(app).post("/api/run", json={"project": p, "level": "fast"})
    assert r.status_code == 422 and "H2S" in r.text
