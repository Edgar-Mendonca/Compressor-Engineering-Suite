"""0.7.5: materials database lookup, casing pressure / temperature / MDMT checks and sour service (invented data only)."""

from __future__ import annotations

import pytest

from compsuite.core.model import Construction, Project
from compsuite.materials.database import allowable_stress, find_material, find_materials, get_material, iso15156, mdmt_rating
from compsuite.materials.service import sour_service
from compsuite.mechanical.pressure import blowdown_temperature, pressure_design
from compsuite.thermo.backends import make_gas


@pytest.mark.parametrize("text,key", [
    ("AISI 4340", "AISI 4340 Q&T"), ("ASTM A350 LF2", "ASTM A350 LF2"), ("B637 UNS N07718", "Alloy 718"), ("ASTM B637-Gr.718", "Alloy 718"),
    ("17-4 PH", "17-4PH H1150"), ("17-4PH H1150D", "17-4PH H1150D"), ("A350 LF2 Class 1 (note 3)", "ASTM A350 LF2"),
    ("ASTM A352 LCC", "ASTM A352 LCC"), ("SA-516 Gr. 70", "ASTM A516 Gr.70"), ("A182 F22 Cl.3", "ASTM A182 F22"), ("F6NM", "ASTM A182 F6NM"),
    ("CA6NM", "ASTM A352 CA6NM"), ("AISI 410", "AISI 410"), ("420 SS", "AISI 420"), ("Duplex 2205", "22Cr Duplex (F51)"),
    ("UNS S31803", "22Cr Duplex (F51)"), ("4140 max 22 HRC", "AISI 4140 A668 Cl L <=22 HRC"), ("AISI 4340 with NACE MR0175 / ISO 15156", "AISI 4340 Q&T"),
    ("Super duplex 2507", None), ("17-4PH H1025", None), ("ASTM A105", None), ("", None)])
def test_find_material(text, key):
    assert find_material(text) == key


def test_find_materials_order():
    assert find_materials("A350 LF2 / A352 LCB / UNS N06625") == ["ASTM A350 LF2", "ASTM A352 LCB (Mod)", "Alloy 625"]


def test_database_entries():
    # the 0.7.4 finding: -50 °F grades are rated -46 °C (not -45)
    assert mdmt_rating("ASTM A182 F6NM") == -46 and mdmt_rating("17-4PH H1150") == -46 and mdmt_rating("ASTM A350 LF3") == -101
    assert iso15156("AISI 4340 Q&T")["status"] == "qualification"            # Ni > 1 %: hardness alone is not enough
    assert iso15156("ASTM A350 LF2")["status"] == "acceptable" and iso15156("ASTM A350 LF2")["max_hrc"] == 22
    assert iso15156("17-4PH H1150D")["max_hrc"] == 33 and iso15156("Alloy 718")["max_hrc"] == 40
    for m in ("ASTM A352 CA6NM", "AISI 410", "AISI 420", "17-4PH H1150D"):
        assert get_material(m)["source"] and get_material(m)["strength_table"]


def test_allowable_stress_ratio_hand_values():
    # 316L: S20 = min(485/3.5, 170/1.5) = 113.33 MPa; 200 °C: min(430/3.5, 128/1.5) = 85.33 MPa
    assert allowable_stress("AISI 316L", 20)["S_mpa"] == pytest.approx(113.333, abs=1e-3)
    assert allowable_stress("AISI 316L", 200)["S_mpa"] == pytest.approx(85.333, abs=1e-3)
    # LF2: tensile governs (485/3.5) and holds flat to 300 °C: no hydrotest correction
    assert allowable_stress("ASTM A350 LF2", 180)["S_mpa"] == pytest.approx(485 / 3.5)


def test_blowdown_limits():
    n2 = make_gas({"N2": 100.0})
    # near-ideal nitrogen at 2 bara: isenthalpic nearly no change, isentropic T2 = T1 (P2/P1)^((k-1)/k) = 300 (0.5)^(0.4/1.4) = 246.1 K
    assert abs(blowdown_temperature(n2, 2.0, 26.85, 1.0, "isenthalpic") - 26.85) < 0.3
    assert blowdown_temperature(n2, 2.0, 26.85, 1.0, "isentropic") == pytest.approx(246.1 - 273.15, abs=1.0)
    # methane 50 bara, 15 °C to 1 atm through a valve: Joule-Thomson about 0.4-0.5 K/bar -> roughly -10 to -15 °C
    t = blowdown_temperature(make_gas({"CH4": 100.0}), 50.0, 15.0, 1.01325, "isenthalpic")
    assert -16.0 < t < -8.0


def _rows(gas, p_out=40.0, t_out=120.0, t_in=30.0):
    return [{"case": "A", "section": "", "casing": 0, "P_in_bara": 10.0, "T_in_c": t_in, "P_out_bara": p_out, "T_out_c": t_out, "gas": gas}]


def _sop(gas, p=20.0):
    return {"P_bara": p, "T_c": 15.0, "gas": gas, "source": "test"}


def test_pressure_design_stated_values():
    p = Project()
    gas = make_gas({"CH4": 95.0, "N2": 5.0})
    con = Construction(mawp_barg=45.0, relief_set_barg=43.0, hydrotest_barg=67.5, max_design_temperature_c=180.0, mdmt_c=-46.0,
                       casing_material="ASTM A350 LF2 Class 1", settle_out_pressure_bara=20.0)
    r = pressure_design(p, {}, _rows(gas), _sop(gas), con)
    st = {c["check"]: c["status"] for c in r["checks"]}
    assert all(v == "pass" for v in st.values()), r["checks"]
    assert r["summary"]["hydrotest_required_barg"] == pytest.approx(1.5 * 45.0)     # LF2: stress ratio 1
    # hydrotest corrected for the allowable ratio: 316L casing at 200 °C -> 1.5 x 45 x 113.33/85.33
    con2 = con.model_copy(update={"casing_material": "316L", "max_design_temperature_c": 200.0})
    r2 = pressure_design(p, {}, _rows(gas), _sop(gas), con2)
    assert r2["summary"]["hydrotest_required_barg"] == pytest.approx(1.5 * 45.0 * 113.333 / 85.333, rel=1e-4)
    assert next(c for c in r2["checks"] if c["check"] == "Hydrotest pressure")["status"] == "fail"
    # relief above MAWP and MAWP below the highest discharge both fail on stated values
    r3 = pressure_design(p, {}, _rows(gas, p_out=50.0), _sop(gas), con.model_copy(update={"relief_set_barg": 47.0}))
    st3 = {c["check"]: c["status"] for c in r3["checks"]}
    assert st3["Casing MAWP vs relief set pressure"] == "fail" and st3["Casing MAWP vs highest discharge pressure"] == "fail"
    # design temperature below the hottest discharge
    r4 = pressure_design(p, {}, _rows(gas, t_out=185.0), _sop(gas), con)
    assert next(c for c in r4["checks"] if c["check"].startswith("Max design temperature"))["status"] == "fail"


def test_mdmt_uses_stated_casing_material_and_tolerance():
    p = Project()
    gas = make_gas({"CH4": 95.0, "N2": 5.0})
    con = Construction(mawp_barg=45.0, mdmt_c=-60.0, casing_material="ASTM A350 LF3")
    r = pressure_design(p, {}, _rows(gas), _sop(gas), con)
    m = {c["check"]: c for c in r["checks"]}
    assert m["MDMT rating - Casing: ASTM A350 LF3"]["status"] == "pass"          # stated LF3 (-101 °C), not the project's LF2 (-46 °C)
    r2 = pressure_design(p, {}, _rows(gas), _sop(gas), con.model_copy(update={"casing_material": "A350 LF2"}))
    assert next(c for c in r2["checks"] if c["check"].startswith("MDMT rating"))["status"] == "fail"
    # -46 °C MDMT with a -50 °F grade passes
    r3 = pressure_design(p, {}, _rows(gas), _sop(gas), con.model_copy(update={"mdmt_c": -46.0, "casing_material": "F6NM"}))
    assert next(c for c in r3["checks"] if c["check"].startswith("MDMT rating"))["status"] == "pass"
    # MDMT above the blowdown temperature of a 100 bar settle-out fails on a stated value
    r4 = pressure_design(p, {}, _rows(gas, p_out=110.0), _sop(gas, 100.0), Construction(mawp_barg=120.0, mdmt_c=-10.0))
    md = next(c for c in r4["checks"] if c["check"] == "MDMT vs lowest metal temperature")
    assert md["status"] == "fail" and r4["summary"]["blowdown_c"] < -10.0


def test_sour_service():
    p = Project()
    g = make_gas({"CH4": 97.8, "CO2": 2.0, "H2S": 0.2})
    rows = _rows(g)                                                      # 0.2 % x 40 bara = 8 kPa: sour
    con = Construction(sour_service=False, impeller_material="AISI 4140", shaft_material="AISI 4340", casing_material="ASTM A350 LF2")
    r = sour_service(p, rows, _sop(g), con, {"conditions": [{"wet": True, "sop": False, "ph": 4.0}]})
    assert r["sour"] and r["max_ph2s_kpa"] == pytest.approx(8.0, rel=1e-6)
    st = {c["check"]: c["status"] for c in r["checks"]}
    assert st["Datasheet sour-service flag"] == "attention"
    assert st["ISO 15156 - Impellers: AISI 4140 Q&T"] == "fail"           # 655 MPa yield above the 620 MPa impeller limit
    assert st["ISO 15156 - Shaft: AISI 4340 Q&T"] == "attention"          # Ni > 1 %: qualification
    assert st["ISO 15156 - Casing: ASTM A350 LF2"] == "pass"
    # 17-4PH: pH2S 8 kPa above its 3.4 kPa screening limit in wet service -> fail; dry -> the limits do not govern
    con2 = Construction(impeller_material="17-4PH H1150D")
    assert {c["check"]: c["status"] for c in sour_service(p, rows, _sop(g), con2, {"conditions": [{"wet": True, "sop": False, "ph": 5}]})["checks"]}[
        "ISO 15156 - Impellers: 17-4PH H1150D"] == "fail"
    dry = {c["check"]: c["status"] for c in sour_service(p, rows, _sop(g), con2, {"conditions": [{"wet": False, "sop": False, "ph": 5}]})["checks"]}
    assert dry["ISO 15156 - Impellers: 17-4PH H1150D"] == "pass"
    # 0.001 % H2S at 20 bara = 0.02 kPa: not sour
    g2 = make_gas({"CH4": 99.999, "H2S": 0.001})
    r3 = sour_service(p, _rows(g2, p_out=20.0), _sop(g2), None, None)
    assert not r3["sour"] and r3["checks"][0]["status"] == "pass"


def test_workflow_has_pressure_and_sour():
    from compsuite import examples
    from compsuite.core.workflow import run_project
    res = run_project(examples.EXAMPLES["sour_reinjection"]["build"](), "quick")
    assert res["sour_service"]["sour"] and res["pressure_design"]["summary"]["mawp_barg"] > res["pressure_design"]["summary"]["max_discharge_barg"]
    mods = {i["module"] for i in res["checklist"]["items"]}
    assert {"materials.pressure", "materials.sour"} <= mods
