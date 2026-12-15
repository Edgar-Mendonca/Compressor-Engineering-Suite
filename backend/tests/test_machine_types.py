"""Overhung and integrally geared machines (0.6.5 geometry and drawings, 0.6.6 analysis). Invented data only."""

import io
import json
import math

import ezdxf
import pytest

from compsuite.core.model import Project
from compsuite.core.trace import jsonable
from compsuite.core.workflow import run_project
from compsuite.drawings import build as B


def _run(mt, **kw):
    p = Project()
    p.geometry.machine_type = mt
    for k, v in kw.items():
        setattr(p.geometry, k, v)
    return p, run_project(p, "fast")


@pytest.fixture(scope="module")
def oh():
    return _run("overhung")


@pytest.fixture(scope="module")
def ig():
    return _run("integrally_geared", bull_gear_rpm=1500.0)


def test_overhung_geometry(oh):
    p, r = oh
    g = r["geometry"]
    assert g["machine_type"] == "overhung" and len(g["stages"]) == 1 and len(g["nozzles"]) == 2
    e = g["stages"][0]
    assert e["direction"] == -1 and e["z_suction_mm"] > e["z_exit_mm"] > max(g["rotor"]["bearing_z_mm"])   # impeller outboard of both bearings
    assert e["volute_velocity_m_s"] >= p.geometry.volute_velocity_m_s
    assert e["volute_throat_mm2"] == pytest.approx(r["sizing"]["stages"][0]["Q_in_m3_s"] * r["sizing"]["stages"][0]["rho_in"]
                                                   / r["sizing"]["stages"][0]["rho_out"] / e["volute_velocity_m_s"] * 1e6)
    items = {c["item"]: c["status"] for c in g["checks"]}
    assert "Analysis" not in items and items["Machine type"] == "fail"       # the default design has four impellers
    assert g["rotor"]["overhang_mm"] > 0 and json.dumps(jsonable(g))


def test_integrally_geared_geometry(ig):
    p, r = ig
    g = r["geometry"]
    pins, n = g["pinions"], r["sizing"]["n_stages"]
    assert len(pins) == math.ceil(n / 2) and sum(len(x["stages"]) for x in pins) == n
    U2 = r["sizing"]["tip_speed_m_s"]
    for x in pins:
        assert x["ratio"] == pytest.approx(x["speed_rpm"] / 1500.0)
        assert x["U2_m_s"][0] == pytest.approx(U2, rel=1e-6)                      # first impeller keeps the tip speed
        assert x["pitch_diameter_mm"] == pytest.approx(g["gearbox"]["bull_gear_mm"] / x["ratio"])
    assert pins[-1]["speed_rpm"] > pins[0]["speed_rpm"]                           # later stages, less flow, faster pinions
    assert g["gearbox"]["pitch_velocity_m_s"] == pytest.approx(math.pi * g["gearbox"]["bull_gear_mm"] / 1e3 * 1500 / 60)
    assert len(g["nozzles"]) == 2 * n and {s["pinion"] for s in g["stages"]} == {x["pinion"] for x in pins}
    assert any(c["item"] == "Bull gear" for c in g["checks"])


@pytest.mark.parametrize("which", ["oh", "ig"])
def test_drawings_for_each_type(which, request):
    p, r = request.getfixturevalue(which)
    for kind, page in [(k, i) for k in ("gad", "section", "rotor", "stator", "assembly", "impeller", "nozzles") for i in range(B.npages(p, r, k))]:
        doc, info = B.build(p, r, kind, page)
        assert not ezdxf.read(io.StringIO(B.to_dxf(doc).decode())).audit().has_errors
        assert not info["warnings"]
        texts = [e.dxf.text for e in doc.modelspace().query("TEXT")]
        if kind == "stator":
            assert info["title"] == "Volutes" and "Stages and volutes (mm)" in texts
        if kind == "gad" and which == "ig":
            assert "Pinions" in texts and any(t.startswith("Front view") for t in texts)
    assert B.to_pdf([B.build(p, r, "section")])[:5] == b"%PDF-"


def test_two_pinions_minimum_and_cap():
    p, r = _run("integrally_geared", pinions=1)
    n = r["sizing"]["n_stages"]
    assert len(r["geometry"]["pinions"]) == math.ceil(n / 2)                      # two impellers per pinion at most


# ------------------------------------------------------------------------------------------------- 0.6.6 analysis
def test_overhung_rotor_analysis(oh):
    p, r = oh
    assert r["geometry"]["analysis_note"] is None and len(r["casings"]) == 1
    c = r["casings"][0]
    ro = c["rotor"]
    z_imp = ro["impeller_z_m"][0]
    assert z_imp > max(ro["bearing_z_m"]) and c["label"] == "Overhung rotor"         # impeller beyond the inboard bearing
    assert ro["thrust"]["balance_piston_n"] == 0 and ro["thrust"]["residual_n"] < 0  # eye away from the coupling: thrust away from it
    assert len(c["stages"]) == 1 and c["speed_rpm"] == pytest.approx(r["sizing"]["speed_rpm"])
    loads = c["bearing_rated"]
    assert loads["Bearing 2"]["unit_load_mpa"] > loads["Bearing 1"]["unit_load_mpa"]  # the inboard bearing carries the impeller
    assert c["lateral"]["stability"]["logdec_with_qa"] is not None and r["torsional"]["natural"]["modes"]


def test_overhung_unbalance_case():
    from compsuite.rotordynamics import fe
    from compsuite.rotordynamics.lateral import unbalance_distributions
    import numpy as np
    sec = [fe.Section(0, 0.5, 0.1, 0, "Shaft")]
    m = [fe.PointMass("Impeller 1", 0.48, 30, 0.3, 0.2, "impeller")]
    sup = [fe.Support(f"Bearing {i + 1}", z, fe.constant_support(kxx=1e8, kyy=1e8)) for i, z in enumerate((0.05, 0.3))]
    model = fe.RotorModel(sec, m, sup, 2.1e11, 8e10, 7850)
    rotor = {"masses": [{"label": "Impeller 1", "kind": "impeller", "z_m": 0.48, "mass_kg": 30}]}
    d = unbalance_distributions(model, rotor, [{"shape": np.ones(len(model.nodes))}], model.static_bearing_loads(), 10000.0)
    assert d[-1]["label"] == "Overhung impeller 1" and d[-1]["unbalances"][0]["z"] == pytest.approx(0.48, abs=0.05)
    assert np.isfinite(d[-1]["unbalances"][0]["g_mm"])


def test_pinion_analysis_and_gear(ig):
    p, r = ig
    g = r["geometry"]
    pins = g["pinions"]
    assert g["analysis_note"] is None and len(r["casings"]) == len(pins)
    for c, x in zip(r["casings"], pins):
        assert c["label"] == f"Pinion {x['pinion']}" and c["speed_rpm"] == pytest.approx(x["speed_rpm"])
        assert c["lateral"]["speeds"]["rated_rpm"] == pytest.approx(x["speed_rpm"])
        assert c["rotor"]["torque_input_z_m"] is not None and c["rotor"]["journal_ld"] == 0.8
        d2 = [i["D2_mm"] for i in c["impellers"]["impellers"]]
        assert d2 == pytest.approx(x["D2_mm"])                                         # pinion impellers scaled to the pinion diameters
    gr = r["gear"]
    assert len(gr["meshes"]) == len(pins) and gr["loss_kw"] == pytest.approx(0.01 * gr["power_kw"])
    for m, x in zip(gr["meshes"], pins):
        T = x["power_kw"] * 1e3 * (1 + p.design_basis.mechanical_loss_fraction) / (x["speed_rpm"] * math.pi / 30)
        assert m["tangential_kn"] == pytest.approx(2 * T / (x["pitch_diameter_mm"] / 1e3) / 1e3, rel=1e-6)
    # the gear mesh force, not the weight, loads the pinion bearings
    c0, x0 = r["casings"][0], pins[0]
    W = c0["mass_properties"]["mass_kg"] * 9.81
    dj, ld = c0["rotor"]["journal_diameter_m"], c0["rotor"]["journal_ld"]
    assert sum(b["unit_load_mpa"] for b in c0["bearing_rated"].values()) * 1e6 * dj * dj * ld > 3 * W
    t = r["torsional"]
    lines = t["model"]["lines"]
    assert lines["1"]["rated_rpm"] == pytest.approx(1500.0) and len(lines) == len(pins) + 1
    names = {c["name"] for c in t["model"]["components"]}
    assert {f"Pinion {x['pinion']}" for x in pins} <= names and {f"Mesh {x['pinion']}" for x in pins} <= names
    assert any(c["item"] == "Gear mesh" for c in g["checks"]) and json.dumps(jsonable(r["gear"]))
