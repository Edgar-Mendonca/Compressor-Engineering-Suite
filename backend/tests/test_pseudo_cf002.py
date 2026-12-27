"""0.7.13, audit CF-002: pseudo-components travel with their gas. Two gases that use the same pseudo-component
name with different properties never change each other's results, whatever the order or threads."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from compsuite.core.model import GasComposition, OperatingCase, Project
from compsuite.core.workflow import case_gas
from compsuite.thermo.backends import make_gas

MW_A = 0.8 * 16.043 + 0.2 * 100     # 32.8344
MW_B = 0.8 * 16.043 + 0.2 * 200     # 52.8344


def g(mw):
    return GasComposition(components={"CH4": 80, "PS:C7+": 20}, pseudo=[{"name": "C7+", "mw": mw, "liquid_density_kg_m3": 750}])


def mw(gc):
    return make_gas(gc.components, gc.backend, gc.pseudo).mw()


def test_a_b_a_order_does_not_matter():
    a = g(100)
    first = mw(a)
    b = g(200)
    assert mw(b) == pytest.approx(MW_B, abs=1e-3)
    assert mw(a) == pytest.approx(first) == pytest.approx(MW_A, abs=1e-3)


def test_two_cases_of_one_project_keep_their_own_pseudo():
    p = Project(gas=g(100), cases=[OperatingCase(name="A", is_design=True, gas=g(100)), OperatingCase(name="B", gas=g(200))])
    mws = [case_gas(p, c).mw() for c in p.cases]
    assert mws[0] == pytest.approx(MW_A, abs=1e-3) and mws[1] == pytest.approx(MW_B, abs=1e-3)


def test_case_without_definitions_uses_the_project_gas_ones():
    p = Project(gas=g(100), cases=[OperatingCase(name="A", is_design=True, gas=GasComposition(components={"CH4": 80, "PS:C7+": 20}))])
    g(200)          # another gas with the same name validated elsewhere
    assert case_gas(p, p.cases[0]).mw() == pytest.approx(MW_A, abs=1e-3)


def test_concurrent_calls_are_isolated():
    a, b = g(100), g(200)
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(lambda i: (i % 2, mw(a if i % 2 == 0 else b)), range(64)))
    for k, v in res:
        assert v == pytest.approx(MW_A if k == 0 else MW_B, abs=1e-3)


def test_validation_has_no_side_effect_on_the_shared_table():
    from compsuite.thermo.components import COMPONENTS
    before = COMPONENTS.get("PS:ZZ-test")
    GasComposition(components={"CH4": 80, "PS:ZZ-test": 20}, pseudo=[{"name": "ZZ-test", "mw": 150}])
    assert COMPONENTS.get("PS:ZZ-test") is before
