"""0.7.10: the API 614 lube oil console (auxiliary/lube.py): consumers, heat balance, pumps and valves, coolers, reservoir,
coast-down, set points, checks and the AI Link tool. Hand-checked values and limiting cases on invented data."""

import math

import pytest

from compsuite.auxiliary.lube import (coastdown_time, cv_liquid, f_correction_12, lube_system, temperature_for_viscosity)
from compsuite.bearings.journal import oil_cp, oil_density, oil_kinematic_viscosity_cst
from compsuite.core.model import Project


def _cas(speed=10000.0, thd=False, label=None, thrust_thd=False):
    """An invented analysed casing: two journal bearings of 5 kW each at 10.4 L/min and a 150 mm thrust collar."""
    jr = {"power_loss_kw": 5.0, "oil_flow_l_min": 10.4}
    if thd:
        jr = {**jr, "loss_kw": 6.0, "oil_flow_lpm": 20.0, "oil_out_c": 63.0}
    c = {"speed_rpm": speed, "bearing_rated": {"Bearing 1": dict(jr), "Bearing 2": dict(jr)},
         "rotor": {"journal_diameter_m": 0.1, "thrust": {"collar_diameter_m": 0.15, "thrust_bearing_load_n": 10000.0}},
         "thrust": {"bearing_load_kn": 10.0, **({"loss_kw": 9.0, "oil_flow_lpm": 25.0, "oil_out_c": 70.0} if thrust_thd else {})},
         "mass_properties": {"ip_kgm2": 2.0}}
    if label:
        c["label"] = label
    return c


def _project(**lube):
    p = Project()
    p.train.gear_ratio = 1.0
    p.design_basis.driver_type = "vfd_motor"
    p.seals.shaft_end_seal = "dry_gas_tandem"
    for k, v in lube.items():
        setattr(p.lube, k, v)
    return p


SIZING = {"shaft_power_kw": 5000.0, "driver_rating_kw": 5500.0}


def test_walther_inverse_and_valve_and_f_factor_hand_checks():
    for g in ("ISO VG 32", "ISO VG 46", "ISO VG 68"):
        assert temperature_for_viscosity(g, oil_kinematic_viscosity_cst(g, 23.0)) == pytest.approx(23.0, abs=1e-6)
    assert temperature_for_viscosity("ISO VG 46", 46.0) == pytest.approx(40.0, abs=1e-6)
    # 100 US gpm of water through 25 psi: Cv = 100 * sqrt(1/25) = 20
    assert cv_liquid(100 / 15850.3, 25 / 1.450377e-4, 1.0) == pytest.approx(20.0, rel=1e-4)
    # 1-2 exchanger: tends to 1 when the coolant hardly warms (P -> 0); textbook point R = 1, P = 0.5 gives F ~ 0.80
    assert f_correction_12(70, 50, 30, 30.01) == pytest.approx(1.0, abs=1e-3)
    assert f_correction_12(80, 60, 40, 60) == pytest.approx(math.sqrt(2) / math.log((2 - 0.5 * (2 - math.sqrt(2))) / (2 - 0.5 * (2 + math.sqrt(2)))), rel=1e-9)
    assert f_correction_12(80, 60, 40, 60) == pytest.approx(0.802, abs=1e-3)
    assert f_correction_12(80, 60, 40, 60.000001) == pytest.approx(0.802, abs=1e-3)   # R slightly off 1: the general branch agrees


def test_coastdown_matches_numerical_integration_and_limits():
    J, w0, Pg, Pm = 12.0, 1600.0, 3.0e6, 0.2e6
    t = coastdown_time(J, w0, Pg, Pm)
    # explicit integration of J dw/dt = -(a w^2 + b w)
    a, b = Pg / w0**3, Pm / w0**2
    w, tt, dt = w0, 0.0, 1e-3
    while w > 0.05 * w0:
        w -= (a * w * w + b * w) / J * dt
        tt += dt
    assert t == pytest.approx(tt, rel=2e-3)
    # mechanical losses only: exponential decay, t = J w0^2 / P_m * ln(20)
    assert coastdown_time(J, w0, 0.0, Pm) == pytest.approx(J * w0**2 / Pm * math.log(20), rel=1e-9)


def test_consumers_fall_back_to_the_journal_model_and_couette_thrust():
    p = _project()
    r = lube_system(p, [_cas()], sizing=SIZING)
    rows = {c["consumer"]: c for c in r["consumers"]}
    assert rows["Compressor · Bearing 1"]["flow_l_min"] == pytest.approx(10.4) and rows["Compressor · Bearing 1"]["loss_kw"] == 5.0
    assert "Couette" in rows["Compressor · Thrust bearing"]["source"]
    # driver bearings 0.06 % of 5500 kW = 3.3 kW; no gearbox (direct drive), dry couplings, no seal oil
    assert rows["Driver bearings"]["loss_kw"] == pytest.approx(3.3)
    assert {c["kind"] for c in r["consumers"]} == {"journal", "thrust", "driver"}
    assert r["normal_flow_l_min"] == pytest.approx(sum(c["flow_l_min"] for c in r["consumers"]))
    # thrust: Couette shear at the maximum continuous speed with the drain viscosity, 30 µm, 80 % coverage
    bd = p.bearings
    T = bd.oil_supply_temperature_c + bd.oil_temperature_rise_c
    mu = oil_kinematic_viscosity_cst(bd.oil_grade, T) * 1e-6 * oil_density(T)
    w = 10000 * math.pi / 30 * p.design_basis.max_continuous_speed_pct / 100
    ri = 0.1 * 1.1 / 2
    pt = 0.8 * mu * w**2 * math.pi / 2 * (0.075**4 - ri**4) / 30e-6
    assert rows["Compressor · Thrust bearing"]["loss_kw"] == pytest.approx(pt / 1e3, rel=1e-9)


def test_thd_bearing_results_are_used_as_given():
    p = _project()
    r = lube_system(p, [_cas(thd=True, thrust_thd=True)], sizing=SIZING)
    rows = {c["consumer"]: c for c in r["consumers"]}
    b1, th = rows["Compressor · Bearing 1"], rows["Compressor · Thrust bearing"]
    assert (b1["loss_kw"], b1["flow_l_min"], b1["oil_out_c"]) == (6.0, 20.0, 63.0)
    assert (th["loss_kw"], th["flow_l_min"], th["oil_out_c"]) == (9.0, 25.0, 70.0) and "thermo-hydrodynamic" in th["source"]
    # mixed return temperature: flow-weighted drains
    q = [c["flow_l_min"] for c in r["consumers"]]
    t = [c["oil_out_c"] for c in r["consumers"]]
    assert r["return_temperature_c"] == pytest.approx(sum(a * b for a, b in zip(q, t)) / sum(q))
    assert r["journal_loss_kw"] == 12.0 and r["thrust_loss_kw"] == 9.0


def test_pumps_valves_cooler_and_reservoir_hand_check():
    p = _project(pump_margin=1.2, pump_discharge_pressure_barg=8.0, pump_efficiency=0.7)
    r = lube_system(p, [_cas()], sizing=SIZING)
    lb, bd = p.lube, p.bearings
    qn = r["normal_flow_l_min"] / 60000
    qp = 1.2 * qn
    assert r["pump_rated_flow_l_min"] == pytest.approx(qp * 60000)
    assert r["pump_shaft_kw"] == pytest.approx(qp * 8e5 / 0.7 / 1e3)
    assert r["relief_set_barg"] == pytest.approx(9.72)                           # 8 + 1.72 > 1.1 x 8
    assert r["pumps"]["power_at_relief_kw"] == pytest.approx(qp * 9.72e5 / 0.7 / 1e3)
    assert r["pump_motor_kw"] >= r["pumps"]["power_at_relief_kw"]
    assert r["pumps"]["required_discharge_barg"] == pytest.approx(1.5 + 1.0 + 0.7 + 0.5 + 0.5 + 0.5)
    sg = oil_density(bd.oil_supply_temperature_c) / 999.0
    q_spill = (2 * qp - qn) * 15850.3
    assert r["valves"]["pcv"]["cv_max"] == pytest.approx(q_spill * math.sqrt(sg / (8e5 / 6894.76)), rel=1e-6)
    # cooler: duty = losses + pump power; area = duty / (U_d F LMTD)
    co = r["coolers"]
    assert co["duty_kw"] == pytest.approx(r["total_loss_kw"] + r["pump_shaft_kw"])
    t_in = bd.oil_supply_temperature_c
    Tm = t_in + bd.oil_temperature_rise_c / 2
    t_hi = t_in + co["duty_kw"] * 1e3 / (oil_density(Tm) * oil_cp(Tm) * qn)
    d1, d2 = t_hi - 40.0, t_in - 32.0
    lmtd = (d1 - d2) / math.log(d1 / d2)
    ud = 1 / (1 / 350 + 0.00018 + 0.00035)
    assert co["lmtd_c"] == pytest.approx(lmtd) and co["u_fouled_w_m2k"] == pytest.approx(ud)
    assert co["area_m2"] == pytest.approx(co["duty_kw"] * 1e3 / (ud * co["f_correction"] * lmtd))
    assert 0.85 < co["f_correction"] <= 1.0
    # reservoir: retention 8 min, working 5 min, rundown = 1.1 (hold-up 2 min + rundown tank), 10 % vapour space
    rs = r["reservoir"]
    assert rs["retention_l"] == pytest.approx(qn * 8 * 60e3) and rs["working_l"] == pytest.approx(qn * 5 * 60e3)
    assert rs["rundown_l"] == pytest.approx(1.1 * (qn * 2 * 60e3 + r["rundown_tank_l"]))
    assert rs["total_l"] == pytest.approx((rs["retention_l"] + rs["rundown_l"]) / 0.9)
    assert rs["free_surface_m2"] >= 0.25 * qn * 1000 - 1e-12
    assert rs["start_temperature_c"] == pytest.approx(temperature_for_viscosity(bd.oil_grade, 100.0))
    # rundown tank: the longer of the coast-down and 3 min
    assert r["rundown_tank_l"] == pytest.approx(qn * 60e3 * max(r["coastdown_s"] / 60, 3.0))


def test_heater_limit_no_heat_when_the_site_is_warm():
    p = _project(min_ambient_c=35.0)
    r = lube_system(p, [_cas()], sizing=SIZING)
    assert r["heater_kw"] == 0.0 and r["reservoir"]["start_temperature_c"] == 35.0


def test_options_gearbox_couplings_seal_oil_air_cooler_accumulator():
    p = _project(coastdown_supply="both", cooler_medium="air")
    p.train.gear_ratio, p.train.coupling_type, p.seals.shaft_end_seal = 3.0, "gear", "oil_film"
    r = lube_system(p, [_cas(label="Casing 1"), _cas(label="Casing 2")], sizing=SIZING)
    kinds = [c["kind"] for c in r["consumers"]]
    assert kinds.count("gear") == 1 and kinds.count("coupling") == 3 and kinds.count("seal oil") == 4 and kinds.count("thrust") == 2
    gear = next(c for c in r["consumers"] if c["kind"] == "gear")
    assert gear["loss_kw"] == pytest.approx(0.012 * 5000)
    assert "air_kg_s" in r["coolers"] and r["cooling_water_m3_h"] == 0.0
    acc = r["coastdown"]["accumulator"]
    assert acc and acc["oil_l"] == pytest.approx(r["normal_flow_l_min"] / 60 * 4.0)
    p0, p1, p2 = acc["precharge_bara"], acc["p1_bara"], acc["p2_bara"]
    assert acc["gas_volume_l"] == pytest.approx(acc["oil_l"] / ((p0 / p2) ** (1 / 1.4) - (p0 / p1) ** (1 / 1.4)))
    st = {c["check"]: c["status"] for c in r["checks"]}
    assert st["Seal oil system"] == "review" and st["Gear coupling lubrication"] == "review"
    # gas turbine driver: its own oil system
    p.design_basis.driver_type = "gas_turbine"
    assert "driver" not in {c["kind"] for c in lube_system(p, [_cas()], sizing=SIZING)["consumers"]}


def test_checks_flag_a_temperature_cross_a_short_pump_and_no_rundown():
    p = _project(cooling_water_inlet_c=52.0, pump_discharge_pressure_barg=3.0, pump_margin=1.05, coastdown_supply="accumulator")
    r = lube_system(p, [_cas()], sizing=SIZING)
    st = {c["check"]: c["status"] for c in r["checks"]}
    assert st["Oil cooler temperature approach"] == "fail" and math.isnan(r["cooler_area_m2"])
    assert st["Pump discharge pressure"] == "fail" and st["Pump capacity margin"] == "attention"
    assert st["Coast-down oil supply"] == "attention"
    assert r["trace"].warnings


def test_examples_in_the_workflow_checklist_and_ai_tool():
    from compsuite.ai import assist
    from compsuite.core.trace import jsonable
    from compsuite.core.workflow import run_project
    from compsuite.examples import export_gas
    res = run_project(export_gas(), level="fast")
    lu = res["lube"]
    kinds = {c["kind"] for c in lu["consumers"]}
    assert {"journal", "thrust", "gear", "driver"} <= kinds                   # export gas: separate gearbox and a VFD motor
    assert lu["total_loss_kw"] == pytest.approx(sum(c["loss_kw"] for c in lu["consumers"]))
    assert lu["coastdown"]["train_inertia_kgm2"] > res["casings"][0]["mass_properties"]["ip_kgm2"]  # driver and gear referred
    assert 20 < lu["coastdown_s"] < 600
    items = [i for i in res["checklist"]["items"] if i["module"] == "auxiliary.lube"] if isinstance(res.get("checklist"), dict) else \
        [i for i in res["checklist"] if i["module"] == "auxiliary.lube"]
    assert len(items) >= 9 and all(i["status"] == "pass" for i in items), items
    d = assist.Doc(project=export_gas().model_dump(mode="json"))
    d.results = jsonable(res)
    out = assist.call(d, "lube_oil_system", {})["result"]
    assert out["totals"]["normal_flow_l_min"] == pytest.approx(lu["normal_flow_l_min"], rel=1e-5) and out["pumps"]["motor_kw"] > 0
    assert {p["part"] for p in out["parts"]} >= {"consumers", "instruments", "checks", "steps"}
    st = assist.call(d, "lube_oil_system", {"part": "steps", "limit": 3})["result"]
    assert st["module"] == "auxiliary.lube" and st["steps"][0]["formula"]


def test_a_close_approach_is_attention_not_fail():
    r = lube_system(_project(cooling_water_inlet_c=47.0), [_cas()], sizing=SIZING)
    st = {c["check"]: c["status"] for c in r["checks"]}
    assert st["Oil cooler temperature approach"] == "attention" and r["coolers"]["approach_k"] == pytest.approx(3.0)
