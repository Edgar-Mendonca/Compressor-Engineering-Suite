"""CFD-lite: physically sensible meridional field, blade loading, diffuser, cascade; API, export and report."""

import io
import zipfile

import numpy as np
from fastapi.testclient import TestClient

import math

import pytest

from compsuite.aero.cfdlite import GCI_LIMIT_PCT, _gas, _isentrope, _level, analyse, cascade, meridional, skin_friction
from compsuite.aero.gci import gci
from compsuite.standards.checklist import cfdlite_items
from compsuite.api.app import app
from compsuite.core.trace import jsonable
from compsuite.core.workflow import run_project
from compsuite.examples import export_gas


@pytest.fixture(scope="module")
def eg_raw():
    return run_project(export_gas(), "full")


@pytest.fixture(scope="module")
def eg(eg_raw):
    raw = eg_raw
    r = jsonable(raw)
    imp = r["casings"][0]["impellers"]["impellers"][0]
    st = next(s for s in r["sizing"]["stages"] if s["index"] == imp["index"])
    return imp, st, r["cases"][0]["suction"], raw["_gas"]


def test_cfdlite_physics(eg):
    imp, st, suction, gm = eg
    o = analyse(imp, st, suction, gas_model=gm)
    m = o["meridional"]
    Wm, p = np.array(m["Wm"]), np.array(m["p_bara"])
    assert (Wm > 0).all() and np.array(m["Mrel"]).max() < 1.2
    assert p[m["i_te"]].mean() > p[m["i_le"]].mean() > 0.8 * st["P_in_bara"]          # the impeller raises the static pressure
    le = Wm[m["i_le"] + 2]
    assert le[-1] > le[0]                                                               # faster flow at the shroud in the inlet bend
    b = o["blade_to_blade"]["streamlines"]["mid"]
    assert max(b["W_ss"]) > max(b["W_ps"]) and 1.0 < o["blade_to_blade"]["max_diffusion_ratio"] < 4
    s = o["stator"]
    assert 0 < s["cp_recovery"] < 1 and s["diffuser"][-1]["alpha_deg"] > 0
    c = o["cascade"]
    assert 0 <= c["exit_flow_deg"] < c["inlet_flow_deg"] and len(c["streamlines"]) > 10
    assert {x["status"] for x in o["checks"]} <= {"pass", "review"}


def test_cascade_more_vanes_less_deviation():
    assert cascade(30, solidity=2.0)["deviation_deg"] < cascade(30, solidity=0.8)["deviation_deg"]


def test_cfd_api_export_report():
    c = TestClient(app)
    body = {"project": export_gas().model_dump(), "impeller": 0}
    assert c.post("/api/cfd", json=body).status_code == 200
    z = zipfile.ZipFile(io.BytesIO(c.post("/api/cfd/export.zip", json=body).content))
    assert {"hub.curve", "shroud.curve", "profile.curve", "boundary_conditions.txt", "meridional_field.csv"} <= set(z.namelist())
    assert c.post("/api/cfd/report.pdf", json=body).content[:4] == b"%PDF"
    assert c.post("/api/cfd", json={**body, "impeller": 99}).status_code == 404


def test_gci_matches_celik_table1():
    """Port of the Datum Flow gci.rs cases: an exact second-order series and Celik et al. (2008) Table 1."""
    f = lambda h: 2.0 + 0.5 * h * h                                                       # noqa: E731
    g = gci((1.0, 1.5, 2.25), (f(1.0), f(1.5), f(2.25)), 3.0)
    assert abs(g["order"] - 2) < 1e-9 and abs(g["extrapolated"] - 2) < 1e-9 and not g["oscillating"]
    assert abs(g["gci"] - 0.25) < 1e-9                                                     # 1.25 x 0.625 / 2.5 / (1.5^2 - 1)
    h = tuple(1 / math.sqrt(n) for n in (18000, 8000, 4500))
    g = gci(h, (6.063, 5.972, 5.863), 2.0)
    assert abs(g["order"] - 1.53) < 0.01 and abs(g["extrapolated"] - 6.1685) < 2e-3 and abs(g["gci"] - 0.022) < 1e-3
    g = gci((1.0, 2.0, 4.286), (10.7880, 10.7250, 10.6050), 2.0)
    assert abs(g["order"] - 0.75) < 0.01 and abs(g["extrapolated"] - 10.8801) < 2e-3 and abs(g["gci"] - 0.011) < 1e-3 and not g["oscillating"]
    g = gci((1.0, 2.0, 4.286), (6.0042, 5.9624, 6.0909), 2.0)
    assert abs(g["order"] - 1.51) < 0.01 and abs(g["extrapolated"] - 6.0269) < 2e-3 and abs(g["gci"] - 0.005) < 5e-4 and g["oscillating"]
    assert gci((1.0, 1.5, 2.25), (1.0, 1.0, 1.0), 2.0)["gci"] == 0.0


def test_skin_friction_colebrook_limits():
    # laminar: Fanning 16 / Re
    assert skin_friction(1000, 0.0, 0.01) == pytest.approx(0.016)
    # smooth turbulent, Re 1e6: Colebrook Darcy f = 0.01165 (Moody chart), Fanning a quarter of it
    assert skin_friction(1e6, 0.0, 0.01) == pytest.approx(0.01165 / 4, rel=3e-3)
    # fully rough (von Karman): 1 / sqrt(f) = -2 log10(eps / 3.7 D), eps / D = 1e-3 -> f = 0.01963
    assert skin_friction(1e12, 1e-5, 0.01) == pytest.approx((-2 * math.log10(1e-3 / 3.7)) ** -2 / 4, rel=1e-4)


def test_choke_margin_uses_real_gas_exponent(eg):
    """k at the throat is the gas model's isentropic volume exponent at the leading-edge static state, and the choke
    margin follows A/A* by hand with that k."""
    imp, st, suction, gm = eg
    o = analyse(imp, st, suction, gas_model=gm, grid_convergence=False)
    th, b = o["throat"], o["blade_to_blade"]
    s_ = gm.state(th["T"], th["p"])
    assert b["k_throat"] == pytest.approx(s_.n_s) and 1.2 < s_.n_s < 1.33 < s_.k                  # natural gas at 30 bara: n_s < cp/cv
    t = imp["triangles"]["inlet"]
    M, k = t["mean"]["relative_mach"], s_.n_s
    ar = (1 / M) * ((2 / (k + 1)) * (1 + (k - 1) / 2 * M * M)) ** ((k + 1) / (2 * (k - 1)))
    A1 = math.pi * ((imp["D1_eye_mm"] / 2e3) ** 2 - (imp["hub_mm"] / 2e3) ** 2) * math.sin(math.radians(t["mean"]["beta_deg"]))
    assert b["choke_margin"] == pytest.approx(b["throat_area_mm2"] / 1e6 / (A1 / ar), rel=1e-9)
    # diffuser friction from Re: turbulent, rough-wall regime, below the old fixed 0.005
    fr = o["stator"]["friction"]
    assert fr["re_in"] > 1e6 and 0.002 < fr["cf_in"] < 0.005
    assert fr["cf_in"] == pytest.approx(skin_friction(fr["re_in"], fr["ks_m"], 2 * imp["b2_mm"] / 1e3))


def test_convergence_checks_flag_bad_solutions(eg):
    imp, st, suction, gm = eg
    gas = _gas(st, suction)
    m = meridional(imp, gas, iters=2)
    assert not m["converged"] and m["residual"] > 1e-5
    choked = meridional(imp, {**gas, "mdot": 3 * gas["mdot"]})         # three times the flow cannot pass the eye
    assert choked["mass_error_pct"] > 0.5
    o = analyse(imp, {**st, "Q_in_m3_s": 3 * st["Q_in_m3_s"]}, suction, gas_model=gm, grid_convergence=False)
    mb = next(c for c in o["checks"] if c["check"].startswith("Meridional mass balance"))
    assert mb["status"] == "fail"
    items = cfdlite_items(o)
    assert any(i["status"] == "fail" and i["module"].startswith("cfd") for i in items)


def test_grid_convergence_study(eg):
    imp, st, suction, gm = eg
    o = analyse(imp, st, suction, gas_model=gm)
    gs = o["grid_convergence"]
    assert [lv["factor"] for lv in gs["levels"]] == [1.0, 1.5, 2.25] and 1.4 < gs["r21"] < 1.6 and 1.4 < gs["r32"] < 1.6
    assert gs["all_converged"] and gs["levels"][0]["grid"] == o["meridional"]["grid"]
    rows = {x["key"]: x for x in gs["outputs"]}
    # the base-grid values are the ones shown on the page
    assert rows["choke_margin"]["coarse"] == pytest.approx(o["blade_to_blade"]["choke_margin"])
    assert rows["cascade_exit_deg"]["coarse"] == pytest.approx(o["cascade"]["exit_flow_deg"])
    # cascade exit angle: first order in the panel count (observed p about 1), extrapolated below the fine value
    c = rows["cascade_exit_deg"]
    assert 0.8 < c["order"] < 1.2 and c["extrapolated"] < c["fine"] < c["medium"] < c["coarse"]
    g = next(x for x in o["checks"] if x["check"].startswith("Grid convergence index"))
    assert g["status"] == ("pass" if gs["max_gci_pct"] <= GCI_LIMIT_PCT else "attention") and gs["max_gci_pct"] < GCI_LIMIT_PCT
    assert _level(2.25)["panels"] == 135


def test_real_gas_isentrope_and_sound_speed(eg):
    # ideal-gas limit: p v^k = const from (p0, rho0) gives p / p0 = (T / T0)^(k / (k - 1)) with T = T0 - dh / cp
    k, R, T0, p0, dh = 1.4, 287.0, 300.0, 1e5, 2e4
    cp = k * R / (k - 1)
    p, rho = _isentrope(p0, p0 / (R * T0), k, dh)
    assert p == pytest.approx(p0 * ((T0 - dh / cp) / T0) ** (k / (k - 1)), rel=1e-12)
    assert p / rho == pytest.approx(R * (T0 - dh / cp), rel=1e-12)
    # in the solve: a^2 = n_s p v, close to the gas model's own sound speed at the local static state
    imp, st, suction, gm = eg
    gas = _gas(st, suction)
    m = meridional(imp, gas, gas_model=gm)
    raw, i, j = m["_raw"], m["i_le"], 4
    s_ = gm.state(float(raw["T"][i, j]), float(raw["p"][i, j]))
    assert raw["a"][i, j] == pytest.approx(s_.sound, rel=0.01)
    assert raw["a"][i, j] < math.sqrt(s_.k * s_.Z * gas["R"] * s_.T)          # 0.7.3 used sqrt(k Z R T) with cp/cv: too high here
    assert m["stations"]["source"].startswith("gas model")


def test_full_run_has_cfdlite_checklist_rows(eg_raw):
    r = eg_raw
    assert len(r["cfdlite"]) == len(r["casings"][0]["impellers"]["impellers"])
    studied = [e["impeller"] for e in r["cfdlite"] if e["grid"]]
    assert studied == [1, len(r["cfdlite"])]                                     # first and last impeller of the section
    rows = [i for i in r["checklist"]["items"] if i["category"] == "CFD-lite"]
    assert len(rows) == 10 and all(i["module"].startswith("cfd") for i in rows)
    assert {i["status"] for i in rows} <= {"pass", "review", "attention"}
    assert r["cfdlite_elapsed_s"] < 10


def test_diffuser_roughness_is_a_project_input(eg):
    from compsuite.core.model import Project
    p = Project.model_validate({**export_gas().model_dump(), "geometry": {}})       # an old file without the field
    assert p.geometry.diffuser_wall_roughness_um == 10.0
    imp, st, suction, gm = eg
    smooth = analyse(imp, st, suction, gas_model=gm, ks_m=0.0, grid_convergence=False)["stator"]
    rough = analyse(imp, st, suction, gas_model=gm, ks_m=100e-6, grid_convergence=False)["stator"]
    assert smooth["friction"]["cf_in"] < rough["friction"]["cf_in"] and smooth["loss_coefficient"] < rough["loss_coefficient"]
