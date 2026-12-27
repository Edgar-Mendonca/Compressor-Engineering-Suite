"""0.7.13, audit CF-004: the phase of a state is the one the model finds, not the one asked for, and a suction
state that is not a gas is a failed check and an infeasible operating point."""
import pytest

from compsuite.core.model import GasComposition, OperatingCase, Project
from compsuite.core.workflow import run_project
from compsuite.thermo.backends import coolprop_available, make_gas

CASES = [  # pure methane: (T K, P Pa, expected) against CoolProp's reference phase
    (120.0, 2e6, "liquid"),          # audit case: CoolProp liquid, 411.9 kg/m3
    (150.0, 1e5, "vapor"),
    (308.15, 3e6, "vapor"),
    (308.15, 9e6, "supercritical"),
]


@pytest.mark.parametrize("T,P,want", CASES)
def test_peng_robinson_identifies_phase(T, P, want):
    st = make_gas({"CH4": 100}).state(T, P)
    assert st.phase == want and st.phase_requested == "vapor"


@pytest.mark.skipif(not coolprop_available(), reason="CoolProp not installed")
@pytest.mark.parametrize("T,P,want", CASES)
def test_coolprop_reports_its_phase(T, P, want):
    st = make_gas({"CH4": 100}, "coolprop").state(T, P)
    assert st.phase == want
    if want == "liquid":
        assert st.rho == pytest.approx(411.883, rel=1e-4) and not st.single_phase_gas


@pytest.mark.skipif(not coolprop_available(), reason="CoolProp not installed")
def test_coolprop_mixture_two_phase_and_dense_gas():
    g = Project().gas.components
    assert make_gas(g, "coolprop").state(120.0, 2e6).phase in ("two-phase", "liquid")
    assert make_gas(g, "coolprop").state(320.0, 200e5).single_phase_gas     # a dense gas, not 'liquid'


def test_default_gas_is_vapour_at_every_suction():
    res = run_project(Project(), "fast")
    rows = [i for i in res["checklist"]["items"] if i["check"].startswith("Suction state is a single-phase gas")]
    assert len(rows) == len(res["cases"]) and all(i["status"] == "pass" for i in rows)


def test_liquid_suction_fails_and_is_not_feasible():
    p = Project(gas=GasComposition(components={"CH4": 100}),
                cases=[OperatingCase(name="Cold", is_design=True, suction_pressure_bara=20, suction_temperature_c=-153.15,
                                     discharge_pressure_bara=40, flow_value=20)])
    res = run_project(p, "fast")
    items = {i["check"]: i for i in res["checklist"]["items"]}
    assert items["Suction state is a single-phase gas - Cold"]["status"] == "fail"
    assert items["Operating point - Cold"]["status"] == "fail" and "not a gas" in items["Operating point - Cold"]["value"]
    assert "phase" in res["operating_points"][0]["reasons"]
