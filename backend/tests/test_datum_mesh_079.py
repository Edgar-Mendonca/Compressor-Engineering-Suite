"""0.7.9: impeller and disc stress solved by Datum Mesh (structural/mesh_link.py, datum/mesh.py, api/datum_mesh.py) and
the incompatible-mode brick of our own solver. Invented impellers only.

The generator tests pin the physics of the models CentriForge writes: a conforming full wheel of positive 10-node
tetrahedra, centrifugal body forces whose resultant is m ω² r_cg and whose moment is ∫ r × ρω²r dV, the three
superposed parts that add up to the centrifugal load, the material at temperature and the restraints. The integration
test runs only when CENTRIFORGE_MESH_CLI points to a datum-mesh-cli binary."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path

import numpy as np
import pytest

from compsuite.datum import APPS
from compsuite.datum import mesh as DM
from compsuite.materials.database import at_temperature
from compsuite.structural import impeller3d as I
from compsuite.structural import mesh_link as L

E, NU, RHO = 2.0e11, 0.3, 7850.0
RI, RO, T, W = 0.05, 0.2, 0.008, 1000.0
IMP = {"D2_mm": 400, "D1_eye_mm": 250, "hub_mm": 170, "b2_mm": 20, "blades": 15, "backsweep_deg": 40, "index": 0}
STAGE = {"P_in_bara": 20, "P_out_bara": 30, "rho_out": 20, "power_kw": 1000, "T_out_c": 90, "T_in_c": 30}
COARSE = {"level": 1, "convergence": False, "max_nd": 2, "n_modes": 1}
CLI = os.environ.get("CENTRIFORGE_MESH_CLI")


def _disc():
    m = I.disk_mesh(RI, RO, T, Z=24, nr=12, nt=3, nz=2)
    tag_of = {}
    for e, (i, j, k) in enumerate(m["ijk"]):
        if i == 0:
            tag_of[(e, "xmin")] = "bore"
        if i == 11:
            tag_of[(e, "xmax")] = "tip"
        if k == 0:
            tag_of[(e, "zmin")] = "back"
        if k == 1:
            tag_of[(e, "zmax")] = "front"
    return m, tag_of


def _tet_volumes(nodes, tets):
    a, b, c, d = (nodes[tets[:, i]] for i in range(4))
    return np.einsum("ij,ij->i", np.cross(b - a, c - a), d - a) / 6


@pytest.fixture(scope="module")
def disc():
    m, tag_of = _disc()
    return m, L.build(m, tag_of, {"E": E, "nu": NU, "rho": RHO, "name": "Test steel"}, W, None, "Disc")


@pytest.fixture(scope="module")
def solved():
    return I.analyse(IMP, STAGE, at_temperature("17-4PH H1150", 90), {"mcs_rpm": 12000}, COARSE)


@pytest.fixture(scope="module")
def models(solved):
    return L.impeller(solved, None, Path("."))


# ----------------------------------------------------------------------------------------------- the wheel
def test_wheel_is_a_conforming_full_ring_of_positive_quadratic_tets(disc):
    m, b = disc
    w = b["wheel"]
    nodes, tets = w["nodes"], w["tets"]
    assert tets.shape[1] == 10 and len(tets) == 6 * len(m["elements"]) * 24
    assert (_tet_volumes(nodes, tets) > 0).all()
    # the same body as the bricks: the annulus between the polygonal bore and rim (72 chords each)
    n = 72
    poly = 0.5 * n * math.sin(2 * math.pi / n) * (RO**2 - RI**2) * T
    assert _tet_volumes(nodes, tets).sum() == pytest.approx(poly, rel=1e-9)
    # conforming and closed: only the true outer faces are single (bore, rim: 2 x 72 x 2; faces: 2 x 12 x 72 quads, 2 facets each)
    assert len(L.outer_facets(w)) == 2 * (2 * 72 * 2 + 2 * 12 * 72)
    # every node used, corner nodes merged across the sector cuts: (13 radial) x (72 round) x (3 axial)
    corners = np.unique(tets[:, :4])
    assert len(corners) == 13 * 72 * 3 and len(np.unique(tets)) == len(nodes)
    # mid-side nodes of straight radial and axial edges sit half way
    for t in tets[:50]:
        for q, (i, j) in enumerate(L.TET_EDGES):
            a, c = nodes[t[i]], nodes[t[j]]
            if abs(math.hypot(*a[:2]) - math.hypot(*c[:2])) > 1e-12 and abs(math.atan2(a[1], a[0]) - math.atan2(c[1], c[0])) < 1e-12:
                assert np.allclose(nodes[t[4 + q]], (a + c) / 2, atol=1e-12)


def test_faces_cover_the_outside_and_name_the_holds(disc):
    _, b = disc
    names = [f["name"] for f in b["faces"]]
    for n in ("bore", "Tangential hold 1", "Tangential hold 2", "Tangential hold 3", "Bore, back layer"):
        assert n in names
    outer = {tuple(x) for x in L.outer_facets(b["wheel"]).tolist()}
    covered = {tuple(x) for f in b["faces"] if not f["name"].startswith(("Tangential", "Bore, back")) for x in f["facets"]}
    assert outer <= covered


# ----------------------------------------------------------------------------------------------- loads
def test_consistent_centrifugal_load_has_the_exact_resultant_and_moment():
    rng = np.random.default_rng(7)
    # a few straight-sided quadratic tets well off the axis (an unbalanced lump): sum F = m w^2 r_cg, sum x x F = int x x b dV
    corners = rng.uniform(0.05, 0.15, (3, 4, 3))
    corners[:, :, 1] += 0.1
    nodes, tets = [], []
    for c in corners:
        if _tet_volumes(c, np.arange(4)[None])[0] < 0:
            c = c[[1, 0, 2, 3]]
        base = len(nodes)
        nodes += list(c) + [(c[i] + c[j]) / 2 for i, j in L.TET_EDGES]
        tets.append(list(range(base, base + 10)))
    nodes, tets = np.array(nodes), np.array(tets)
    F = L.consistent_centrifugal(nodes, tets, RHO, W)
    R6 = L.resultant(nodes, F)
    xg, wd, _ = L.gauss(nodes, tets, L.RULE4)
    vol = wd.sum(1)
    mass = RHO * vol.sum()
    r_cg = np.einsum("tg,tgj->j", wd, xg) / vol.sum()
    assert np.allclose(R6[:2], mass * W**2 * r_cg[:2], rtol=1e-10) and abs(R6[2]) < 1e-9 * abs(R6[:2]).max()
    b = RHO * W**2 * np.concatenate([xg[..., :2], np.zeros(xg.shape[:2] + (1,))], -1)
    M = np.einsum("tg,tgj->j", wd, np.cross(xg, b))
    assert np.allclose(R6[3:], M, rtol=1e-10, atol=1e-9 * abs(M).max())


def test_three_gravity_parts_add_up_to_the_centrifugal_load(disc):
    _, b = disc
    lc = b["loads_check"]
    w = b["wheel"]
    xg, wd, _ = L.gauss(w["nodes"], w["tets"], L.RULE4)
    vol = wd.sum(1)
    mass = RHO * vol.sum()
    assert lc["mass_kg"] == pytest.approx(mass)
    # part X: density rho (x + R) / 2R under gravity 2 R w^2 along x pushes the wheel with m w^2 R along x (x_cg = 0)
    R = b["R"]
    assert lc["parts"]["x"][0] == pytest.approx(mass * W**2 * R, rel=1e-9) and lc["parts"]["y"][1] == pytest.approx(mass * W**2 * R, rel=1e-9)
    assert lc["parts"]["c"][0] == pytest.approx(-mass * W**2 * R, rel=1e-9)
    # the sum is the spin load: balanced wheel, zero resultant, like the consistent one and m w^2 r_cg
    scale = lc["radial_sum_N"]
    assert scale >= mass * W**2 * (2 / 3) * (RO**3 - RI**3) / (RO**2 - RI**2)        # sum of |nodal radial force| >= int |b| dV
    for v in (lc["applied"], lc["consistent"], lc["m_w2_rcg_N"]):
        assert np.abs(np.asarray(v)[:3]).max() < 1e-9 * scale
    # each part is balanced by its own remote load on the bore, so the supports carry nothing
    for k in ("x", "y"):
        loads = b["models"][k]["loads"]
        g = next(x for x in loads if x["kind"]["kind"] == "gravity")["kind"]
        rem = next(x for x in loads if x["kind"]["kind"] == "remote")["kind"]
        assert np.allclose(np.asarray(rem["f"]), -np.asarray(lc["parts"][k][:3]))
        assert np.allclose(np.asarray(rem["m"]), -np.asarray(lc["parts"][k][3:]), atol=1e-9 * scale)
        assert [g["gx"], g["gy"], g["gz"]].count(0.0) == 2
    # element densities of the parts stay positive (R over the rim) and average rho / 2
    mats = b["models"]["x"]["materials"]
    dens = np.array([x["rho"] for x in mats[1:]])
    assert len(dens) == len(w["tets"]) and dens.min() > 0 and np.average(dens, weights=vol) == pytest.approx(RHO / 2, rel=1e-9)
    assert b["models"]["x"]["volume"]["mats"] == list(range(2, len(w["tets"]) + 2))


def test_material_restraints_and_cases_of_the_impeller_model(solved, models):
    b = models["_build"]
    u = solved["_units"]
    c = b["models"]["c"]
    mat = c["materials"][0]
    assert (mat["e"], mat["nu"], mat["rho"]) == (u["E"], u["nu"], u["rho"])         # at the operating temperature, as ours
    assert mat["fy"] == u["Sy"]
    names = {i: f["name"] for i, f in enumerate(b["faces"])}
    sup = [(names[s["at"]["face"]], s["kind"]) for s in c["supports"]]
    assert sup[0] == ("Bore, back layer", {"kind": "hold", "x": False, "y": False, "z": True})
    assert sorted(n for n, k in sup[1:] if k["kind"] == "symmetry") == ["Tangential hold 1", "Tangential hold 2", "Tangential hold 3"]
    assert [x["name"] for x in c["cases"]] == ["Centrifugal, uniform part", "Shrink fit, 1 MPa on the bore", "Gas pressure"]
    fit = [x for x in c["loads"] if x["kind"]["kind"] == "pressure" and names[x["at"]["face"]] == "bore"]
    assert len(fit) == 1 and fit[0]["kind"]["p"] == 1e6
    assert models["model"]["nodes"] <= L.NODE_LIMIT < DM.MAX_NODES and models["model"]["element"] == "10-node tetrahedron"
    # same mass as our model; the wheel is balanced
    assert models["loads_check"]["mass_kg"] == pytest.approx(solved["summary"]["fe_mass_kg"], rel=0.002)
    assert np.abs(models["loads_check"]["applied"][:3]).max() < 1e-9 * models["loads_check"]["radial_sum_N"]
    # unique ids, a model Datum Mesh's format reads (format 1, SI, 10-node volume)
    ids = [x["id"] for k in ("materials", "supports", "loads", "cases") for x in c[k]]
    assert len(ids) == len(set(ids)) and c["next"] > max(ids)
    d = json.loads(DM.dumps(c))
    assert d["format"] == 1 and d["units"] == "SI" and d["analysis"] == "solid" and d["volume"]["order"] == 2


def test_native_centrifugal_load_is_used_when_available(solved):
    b = L.impeller(solved, None, Path("."), native=True)["_build"]
    assert set(b["models"]) == {"c"}
    cen = [x for x in b["models"]["c"]["loads"] if x["kind"]["kind"] == "centrifugal"]
    assert len(cen) == 1 and cen[0]["kind"]["omega"] == pytest.approx(solved["_units"]["w"]) and cen[0]["kind"]["axis"] == [0.0, 0.0, 1.0]
    assert DM.native_supported(0, '{"step": 1}\n{"step": 2, "result": {}}', "")
    assert not DM.native_supported(1, '{"step": 1}', "That is not an edit Datum Mesh knows")


# ----------------------------------------------------------------------------------------------- finding the program
def test_apps_status_and_options_path(tmp_path, monkeypatch):
    assert APPS["mesh"] == ("Datum Mesh", ".dmesh")
    monkeypatch.delenv("CENTRIFORGE_MESH_CLI", raising=False)
    monkeypatch.setattr(DM, "_registered", lambda: [])
    monkeypatch.setenv("PATH", str(tmp_path))
    DM.set_cli_path("")
    st = DM.status()
    assert st["available"] is False and st["download"] == DM.DOWNLOAD
    fake = tmp_path / "custom" / DM.EXE
    fake.parent.mkdir()
    fake.write_text("")
    DM.set_cli_path(str(fake))
    assert DM.find_cli() == (str(fake), "Options")
    assert DM.status()["available"] is False                          # not a working program: its error is shown
    monkeypatch.setenv("CENTRIFORGE_MESH_CLI", str(fake))
    assert DM.find_cli() == (str(fake), "CENTRIFORGE_MESH_CLI")
    DM.set_cli_path("")


# ----------------------------------------------------------------------------------------------- comparison and acceptance
def test_comparison_rows_and_acceptance_by_solver():
    ours = {"vm_max_mpa": 500.0, "hoop_bore_mpa": 300.0, "hoop_max_mpa": 520.0, "ur_bore_um": 100.0, "ur_bore_max_um": 160.0, "ur_tip_um": 2.0, "u_max_um": 400.0}
    mesh = {**ours, "vm_max_mpa": 545.0, "hoop_bore_mpa": 318.0, "ur_tip_um": 6.0, "u_max_um": 450.0}
    rows = {r["key"]: r for r in L.compare_rows("MCS", ours, mesh)}
    assert rows["vm_max_mpa"]["diff_pct"] == pytest.approx(45 / 545 * 100) and rows["vm_max_mpa"]["agree"]      # 8.3 % of the larger, tolerance 10 %
    assert not rows["u_max_um"]["agree"]                              # 11.1 % > 10 %
    assert not rows["hoop_bore_mpa"]["agree"]                         # 5.7 % > 5 %
    assert rows["ur_tip_um"]["agree"]                                 # near zero: 4 um judged on the case's 400 um (1 %)
    acc = [{"criterion": "a", "status": "pass", "status_centriforge": "pass", "status_datum_mesh": "fail"},
           {"criterion": "b", "status": "pass", "status_centriforge": "pass", "status_datum_mesh": None}]
    assert [r["status"] for r in L.with_solver(acc, "centriforge")] == ["pass", "pass"]
    assert [r["status"] for r in L.with_solver(acc, "datum_mesh")] == ["fail", "pass"]
    assert [(r["status"], r["judged_by"]) for r in L.with_solver(acc, "both")] == [("fail", "both"), ("pass", "CentriForge")]


# ----------------------------------------------------------------------------------------------- our brick: incompatible modes
def test_incompatible_modes_fix_the_disc_and_pass_the_patch_test():
    """The plain 2x2x2 brick locks in bending; with Wilson's incompatible modes (Taylor's QM6 form) the rotating disc's bore
    hoop stress is within 2 % of the closed form, and a uniform strain and a free thermal expansion stay exact."""
    m, _ = _disc()
    ex = L.disc_exact(E, NU, RHO, RI, RO, W, RI)["st"]
    err = {}
    for inc in (False, True):
        sec = I.Sector(m, E, NU, RHO, 1.2e-5, incompatible=inc)
        u = sec.solve(sec.f_centrifugal(W))
        X = sec.nodes
        hoop = I._gauss_to_nodes(m, I.cylindrical(sec.stresses(u), sec.Xg)[1])
        err[inc] = hoop[np.abs(np.hypot(X[:, 0], X[:, 1]) - RI) < 1e-9].mean() / ex - 1
        f, eps0 = sec.f_thermal(np.full(sec.n, 100.0))
        assert I.von_mises(sec.stresses(sec.solve(f), eps0=eps0)).max() < 1e-3          # free expansion: no stress
    assert abs(err[True]) < 0.02 < abs(err[False])


# ----------------------------------------------------------------------------------------------- with Datum Mesh itself
needs_cli = pytest.mark.skipif(not (CLI and Path(CLI).is_file()), reason="set CENTRIFORGE_MESH_CLI to a datum-mesh-cli binary")


@needs_cli
def test_rotating_disc_in_both_solvers_against_the_closed_form(tmp_path):
    d = L.disc_check(E, NU, RHO, RI, RO, W, CLI, tmp_path)
    ex = d["exact"]
    assert ex["hoop_bore_mpa"] == pytest.approx(262.48, abs=0.01) and ex["ur_bore_um"] == pytest.approx(65.62, abs=0.01)
    for s in ("datum_mesh", "centriforge"):
        e = d["error_pct"][s]
        assert abs(e["hoop_bore_mpa"]) < (1.0 if s == "datum_mesh" else 2.0) and abs(e["ur_bore_um"]) < 1.0 and abs(e["ur_rim_um"]) < 1.0


@needs_cli
def test_impeller_agrees_with_datum_mesh(tmp_path):
    # at our medium mesh (the coarse one is for quick looks: its bore hoop stress is some 6 % off)
    solved = I.analyse(IMP, STAGE, at_temperature("17-4PH H1150", 90), {"mcs_rpm": 12000}, {**COARSE, "level": 2})
    out = L.impeller(solved, CLI, tmp_path)
    # the centrifugal case is compared in full. This parametric hub ends at the bore's front in a sharp wedge, where the
    # radial movement under the fit pressure keeps growing as either mesh is refined (a ring of vanishing section), so
    # the fit cases are compared in full on the default project's impeller below (24 of 24), not here
    bad = [(r["case"], r["quantity"], r["centriforge"], r["datum_mesh"]) for r in out["rows"] if not r["agree"] and r["case"] == "Centrifugal MCS"]
    assert not bad, bad
    assert sum(r["agree"] for r in out["rows"]) >= 20
    # the supports carry (almost) nothing: every part is balanced by its own loads
    for k, p in out["parts"].items():
        assert p["imbalance"] < 1e-6 * out["loads_check"]["radial_sum_N"], k
    acc = L.acceptance(solved, out)
    assert acc[0]["datum_mesh"] == pytest.approx(out["cases"]["datum_mesh"]["MCS mechanical (centrifugal, fit, gas)"]["vm_max_mpa"])
    assert acc[1]["datum_mesh"] == pytest.approx(acc[0]["datum_mesh"] * solved["summary"]["overspeed_ratio_sq"])


@needs_cli
def test_page_job_and_ai_link_read_both_solvers(monkeypatch):
    from fastapi.testclient import TestClient

    from compsuite.ai import assist
    from compsuite.api.app import app
    from compsuite.core.model import Project
    import time

    c = TestClient(app)
    st = c.get("/api/datum/mesh").json()
    assert st["available"] and st["found_in"] == "CENTRIFORGE_MESH_CLI" and st["version"]
    body = {"project": Project().model_dump(mode="json"), "casing": 0, "impeller": 0, "opts": {"level": 2}}
    job = c.post("/api/fea3d/mesh", json=body).json()["job"]
    for _ in range(600):
        j = c.get(f"/api/fea3d/mesh/{job}").json()
        if j["state"] != "running":
            break
        time.sleep(1)
    assert j["state"] == "done", j.get("error")
    r = j["result"]
    assert r["available"] and r["n_rows"] == len(r["rows"]) == 24 and r["agree"], [x for x in r["rows"] if not x["agree"]]
    assert abs(r["disc"]["error_pct"]["datum_mesh"]["hoop_bore_mpa"]) < 1
    d = assist.Doc(project=Project().model_dump(mode="json"))
    f = assist.call(d, "impeller_fea", {"mesh": "medium", "solver": "both"})["result"]
    assert f["solver"] == "both" and f["datum_mesh"]["agree"] and len(f["datum_mesh"]["comparison"]) == 24
    assert {a["judged_by"] for a in f["acceptance"]} == {"both", "CentriForge"}
    o = c.post("/api/fea3d/mesh/open", json=body).json()
    assert o["installed"] and len(o["files"]) == 3 and all(Path(p).suffix == ".dmesh" for p in o["files"])


def test_calculix_deck_joins_the_sectors(solved):
    """The CalculiX deck of the full wheel shares the cyclic-face nodes between neighbouring sectors (one connected body)."""
    import scipy.sparse as sp
    from scipy.sparse.csgraph import connected_components
    deck = I.to_calculix(solved, {"E_pa": 2e11, "poisson": 0.3, "density_kg_m3": 7850}, 10000)
    lines = deck.splitlines()
    a, b = lines.index("*NODE, NSET=NALL"), lines.index("*ELEMENT, TYPE=C3D8I, ELSET=EALL")
    ids = [int(x.split(",")[0]) for x in lines[a + 1:b]]
    els = []
    for x in lines[b + 1:]:
        if x.startswith("*"):
            break
        els.append([int(v) for v in x.split(",")[1:]])
    els = np.array(els)
    m = solved["_sector"].m
    assert ids == list(range(1, len(ids) + 1)) and len(ids) == int(m["Z"]) * (len(m["nodes"]) - len(np.asarray(m["pairs"]).reshape(-1, 2)))
    assert els.min() == 1 and els.max() == len(ids) and len(els) == int(m["Z"]) * len(m["elements"])
    r = np.repeat(np.arange(len(els)), 8)
    g = sp.coo_matrix((np.ones(r.size), (r, els.ravel() - 1)), shape=(len(els), len(ids))).tocsr()
    assert connected_components(g @ g.T, directed=False)[0] == 1
