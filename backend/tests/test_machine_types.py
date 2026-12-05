"""Overhung and integrally geared machines (0.6.5): geometry and drawings. Invented data only."""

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
    assert items["Analysis"] == "attention" and items["Machine type"] == "fail"       # the default design has four impellers
    assert g["rotor"]["overhang_mm"] > 0 and json.dumps(jsonable(g))


def test_integrally_geared_geometry(ig):
    p, r = ig
    g = r["geometry"]
    pins, n = g["pinions"], len(r["casings"][0]["stages"])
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
    for kind in ("gad", "section", "rotor", "stator", "nozzles"):
        doc, info = B.build(p, r, kind)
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
    n = len(r["casings"][0]["stages"])
    assert len(r["geometry"]["pinions"]) == math.ceil(n / 2)                      # two impellers per pinion at most
