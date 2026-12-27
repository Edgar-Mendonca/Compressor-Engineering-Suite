"""3D model and STEP export (0.6.7; bodies from the machine parts 0.7.1). Invented data only."""

import math
import struct
import tempfile

import pytest

from compsuite.cad import model3d as M
from compsuite.core.model import Project
from compsuite.core.workflow import run_project

TYPES = ("between_bearing", "overhung", "integrally_geared")


@pytest.fixture(scope="module")
def runs():
    out = {}
    for mt in TYPES:
        p = Project()
        p.geometry.machine_type = mt
        out[mt] = (p, run_project(p, "fast"))
    return out


def test_volume_of_simple_solids():
    cyl = {"kind": "rev", "profile": M._clean([(0, 0), (100, 0), (100, 50), (0, 50)])}
    assert M.volume(cyl) == pytest.approx(math.pi * 50**2 * 100)
    ring = {"kind": "rev", "profile": M._clean([(0, 40), (0, 50), (100, 50), (100, 40)])}      # clockwise input is re-ordered
    assert M.volume(ring) == pytest.approx(math.pi * (50**2 - 40**2) * 100)
    b = M.box("b", "GEARBOX", (0, 0, 0), (10, 20, 30))
    assert M.volume(b) == pytest.approx(6000)
    v = M.volute_tube("v", {"D3_mm": 600, "volute_section_mm": 120, "diaphragm_wall_mm": 10}, (0, 0), 0)
    assert M.volume(v) > 0


def test_clean_profile_moves_apex_off_axis():
    p = M._clean([(0, 0), (10, 5), (20, 0)])           # a double cone touching the axis
    assert min(r for _, r in p) == pytest.approx(0.5)
    shaft = M._clean([(0, 0), (0, 10), (50, 10), (50, 0)])  # radial ends on the axis stay discs
    assert min(r for _, r in shaft) == 0


@pytest.mark.parametrize("mt", TYPES)
def test_parts_step_and_stl(runs, mt):
    p, r = runs[mt]
    parts = M.machine_parts(r["geometry"])
    names = [x["name"] for x in parts]
    pnames = list(dict.fromkeys(x["part"] for x in parts))
    assert len(names) == len(set(names)) and all(M.volume(x) > 0 for x in parts)
    assert {x["group"] for x in parts} <= {"rotor", "stator", "casing", "bearings_seals"}
    modelled = {int(n.split()[0]) for n in pnames if n[0].isdigit()}           # every part (pinion bores: the gearbox box)
    assert {it.item for it in r["geometry"]["parts"] if not (mt == "integrally_geared" and it.features.get("housing"))} <= modelled
    layers = {x["layer"] for x in parts}
    assert {"SHAFT", "IMPELLER", "BEARING"} <= layers and any(" blade " in n for n in names)
    if mt == "between_bearing":
        assert any(" return vane " in n for n in names) and "DIAPHRAGM" in layers
    else:
        assert "VOLUTE" in layers and sum(x["layer"] == "VOLUTE" for x in parts) == len(r["geometry"]["stages"])
    if mt == "integrally_geared":
        assert {"GEAR", "GEARBOX"} <= layers and sum(n.endswith(" shaft") for n in pnames) == len(r["geometry"]["pinions"])
    step = M.to_step(parts, "Test model", "tester", "ACME").decode("ascii")
    assert step.startswith("ISO-10303-21;") and "AUTOMOTIVE_DESIGN" in step and step.rstrip().endswith("END-ISO-10303-21;")
    assert step.count("MANIFOLD_SOLID_BREP(") == len(parts) and step.count("NEXT_ASSEMBLY_USAGE_OCCURRENCE(") == len(pnames)
    assert step.count("STYLED_ITEM(") == len(parts) and "SI_UNIT(.MILLI.,.METRE.)" in step
    stl = M.to_stl(parts, "t")
    n = struct.unpack("<I", stl[80:84])[0]
    assert len(stl) == 84 + 50 * n and n == sum(len(m["indices"]) // 3 for m in M.mesh(parts))
    md = M.model(p, r)
    assert len(md["mesh"]) == len(md["parts"]) == len(pnames) and md["machine_type"] == mt
    assert all(m["group"] == q["group"] for m, q in zip(md["mesh"], md["parts"]))


@pytest.mark.parametrize("mt", TYPES)
def test_step_solids_valid_in_opencascade(runs, mt):
    """Each body reads back as a valid solid with the expected volume (OpenCASCADE, when installed)."""
    pytest.importorskip("OCP")
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    parts = M.machine_parts(runs[mt][1]["geometry"])
    with tempfile.NamedTemporaryFile(suffix=".step", delete=False) as f:
        f.write(M.to_step(parts))
    # 0.7.13 (audit CF-037): OCP 7.8 has only the static TopoDS.Solid_s; older bindings have TopoDS.Solid
    to_solid = getattr(TopoDS, "Solid_s", None) or getattr(TopoDS, "Solid", None)
    assert to_solid is not None, "this OCP binding has neither TopoDS.Solid_s nor TopoDS.Solid"
    rd = STEPControl_Reader()
    assert int(rd.ReadFile(f.name)) == 1
    rd.TransferRoots()
    ex, sol = TopExp_Explorer(rd.OneShape(), TopAbs_SOLID), []
    while ex.More():
        sol.append(to_solid(ex.Current()))
        ex.Next()
    assert len(sol) == len(parts)
    for s, p in zip(sol, parts):
        g = GProp_GProps()
        BRepGProp.VolumeProperties_s(s, g)
        assert BRepCheck_Analyzer(s).IsValid(), p["name"]
        assert g.Mass() == pytest.approx(M.volume(p), rel=0.01), p["name"]


def test_api_model3d(runs):
    from fastapi.testclient import TestClient

    from compsuite.api.app import app
    p, _ = runs["overhung"]
    c = TestClient(app)
    body = {"project": p.model_dump(mode="json"), "level": "fast"}
    m = c.post("/api/model3d", json=body).json()
    assert m["machine_type"] == "overhung" and m["parts"] and len(m["mesh"]) == len(m["parts"])
    r = c.post("/api/model3d/export/step", json=body)
    assert r.status_code == 200 and r.content.startswith(b"ISO-10303-21;") and ".step" in r.headers["content-disposition"]
    assert c.post("/api/model3d/export/stl", json=body).status_code == 200
    assert c.post("/api/model3d/export/obj", json=body).status_code == 422
