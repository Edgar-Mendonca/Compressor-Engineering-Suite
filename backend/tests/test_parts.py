"""Machine parts, rotor-stator fit, parts-based drawings and 3D bodies (0.7.1). Invented data only: the built-in example,
the other machine types and the sample datasheet (back-to-back)."""

import io
import itertools
import math
import sys
from pathlib import Path

import ezdxf
import pytest
from shapely.geometry import LineString
from shapely.ops import unary_union

from compsuite.cad import model3d as M3
from compsuite.core.model import Project
from compsuite.core.workflow import run_project
from compsuite.drawings import build as B

sys.path.insert(0, str(Path(__file__).parent))
from fixtures.sample_datasheet import pdf  # noqa: E402


def _btb():
    from compsuite.casebook.convert import apply
    from compsuite.casebook.extract import extract
    from compsuite.casebook.tokens import read
    p = Project()
    p.case_book = extract(read(pdf(), "sample.pdf"), {}).book
    return apply(p, 0, 1)[0]


def _type(mt):
    p = Project()
    p.geometry.machine_type = mt
    return p


CASES = {"inline": Project, "btb": _btb, "overhung": lambda: _type("overhung"), "geared": lambda: _type("integrally_geared")}


@pytest.fixture(scope="module", params=list(CASES))
def case(request):
    p = CASES[request.param]()
    return request.param, p, run_project(p, "fast")


def test_parts_are_valid_closed_polygons(case):
    name, _, r = case
    parts = r["geometry"]["parts"]
    assert len(parts) > 15 and len({p.item for p in parts}) == len(parts)
    for p in parts:
        assert p.poly.is_valid and not p.poly.is_empty and p.poly.area > 0, p.name
        for g in getattr(p.poly, "geoms", [p.poly]):
            assert g.exterior.is_closed and g.bounds[1] >= -1e-6, p.name
        assert p.group in ("rotor", "stator", "casing", "bearings_seals")
    if name in ("inline", "btb"):
        assert any(p.features.get("vanes") for p in parts) and any(p.features.get("labyrinth") for p in parts)
        assert sum("imp-" in p.id for p in parts) == len(r["geometry"]["stages"])


def test_rotor_and_stator_never_overlap(case):
    _, _, r = case
    parts = r["geometry"]["parts"]
    for pin in {p.pinion for p in parts}:
        rot = unary_union([p.poly for p in parts if p.rotating and p.pinion == pin])
        sta = unary_union([p.poly for p in parts if not p.rotating and p.pinion == pin])
        assert rot.intersection(sta).area < 1e-3
    rows = r["geometry"]["clearances"]
    assert rows and all(x["status"] == "pass" for x in rows)
    assert all(x["cold_mm"] == 0 for x in rows if x["type"] == "overlap")
    fit = next(c for c in r["geometry"]["checks"] if c["item"] == "Rotor-stator fit")
    assert fit["status"] == "pass"


def test_clearances_equal_the_seal_module(case):
    name, _, r = case
    if name not in ("inline", "btb"):
        pytest.skip("overhung and geared: test_overhung_and_pinion_clearances_follow_their_own_analysis")
    s = r["casings"][0]["seals"]
    rows = {x["location"]: x for x in r["geometry"]["clearances"]}
    want = {}
    for lab in s["labyrinths"]:
        want[f"Eye labyrinth {lab['stage']}"] = lab["eye_clearance_mm"]
        if f"Interstage labyrinth {lab['stage']}" in rows:
            want[f"Interstage labyrinth {lab['stage']}"] = lab["interstage_clearance_mm"]
    if "Balance piston labyrinth" in rows:
        want["Balance piston labyrinth"] = s["balance_piston"]["clearance_mm"]
    for ss in s.get("section_seals") or []:
        if ss["geometry_name"]:
            want[ss["geometry_name"]] = ss["clearance_mm"]
    for side in ("DE", "NDE"):
        want[f"Process-side labyrinth {side}"] = s["end_seals"]["process_labyrinth_clearance_mm"]
    assert len(want) >= 2 * len(r["geometry"]["stages"])
    for loc, c in want.items():
        assert rows[loc]["cold_mm"] == pytest.approx(c, abs=0.01), loc
        assert rows[loc]["float_min_mm"] == pytest.approx(c, abs=0.01) and rows[loc]["float_max_mm"] == pytest.approx(c, abs=0.01)
    thrust = rows["Thrust bearing (each side)"]
    assert thrust["float_min_mm"] == pytest.approx(0, abs=1e-6) and thrust["float_max_mm"] == pytest.approx(0.4, abs=1e-6)


def test_section_hatches_balloons_and_parts_list(case):
    """Every part in section, hatched, ballooned with leaders that never cross, and in the parts list; a geared machine has one
    section sheet per pinion (after the gearbox arrangement), each with its own parts."""
    name, p, r = case
    pages = range(1, B.npages(p, r, "section")) if name == "geared" else [0]
    n_lead = 0
    for k in pages:
        doc, info = B.build(p, r, "section", k)
        re_doc = ezdxf.read(io.StringIO(B.to_dxf(doc).decode()))
        assert not re_doc.audit().has_errors and not info["warnings"]
        msp = re_doc.modelspace()
        hatches = msp.query("HATCH")
        assert len(hatches) > 10 and all(h.dxf.pattern_name == "ANSI31" and len(h.paths) >= 1 for h in hatches)
        leaders = [LineString([tuple(v)[:2] for v in e.get_points("xy")]) for e in msp.query("LWPOLYLINE") if e.dxf.layer == "LEADER"]
        n_lead += len(leaders)
        for a, b in itertools.combinations(leaders, 2):
            assert not a.intersects(b)
        texts = {e.dxf.text for e in msp.query("TEXT")}
        own = [q for q in r["geometry"]["parts"] if name != "geared" or q.pinion == r["geometry"]["pinions"][k - 1]["pinion"]]
        assert len(leaders) == len(own)
        for q in own:
            assert str(q.item) in texts and q.name in texts, q.name
        if name in ("overhung", "geared"):                    # eye seal, end seal and journal bearing details
            assert {"Detail A: Eye seal", "Detail C: Journal bearing"} <= {t.split("  (")[0] for t in texts} or \
                {"Detail A: Eye seal", "Detail D: Journal bearing"} <= {t.split("  (")[0] for t in texts}
    assert n_lead == len(r["geometry"]["parts"])


def test_overhung_and_pinion_clearances_follow_their_own_analysis(case):
    """Overhung and geared rotors (0.7.4): the parts are made again after the rotors are analysed, so each eye and process-side
    labyrinth stands at its own rotor's seal-module clearance and each journal at its bearing-module clearance (measured with
    Shapely within 0.01 mm); the axial side gap is each rotor's own max(0.010 D2,max, 2.5 mm); part ids are unique, also across
    pinions (left / right ends named, pinion prefix)."""
    name, _, r = case
    if name not in ("overhung", "geared"):
        pytest.skip("between-bearing: test_clearances_equal_the_seal_module")
    g = r["geometry"]
    ids = [q.id for q in g["parts"]]
    assert len(ids) == len(set(ids))
    for cas in r["casings"]:
        pin = cas.get("pinion")
        rows = {x["location"]: x for x in g["clearances"] if x.get("pinion") == pin}
        s = cas["seals"]
        want = {f"Eye labyrinth {lab['stage']}": lab["eye_clearance_mm"] for lab in s["labyrinths"]}
        ends = [k for k in rows if k.startswith("Process-side labyrinth")]
        assert ends and len(ends) == (1 if name == "overhung" else 2)
        want.update({k: s["end_seals"]["process_labyrinth_clearance_mm"] for k in ends})
        for i, (lb, t) in enumerate(cas["bearings"]["bearings"].items()):
            want[f"Journal bearing {i + 1}"] = t["geometry"]["radial_clearance_um"] / 1e3
        for loc, c in want.items():
            assert rows[loc]["design_mm"] == pytest.approx(c, rel=1e-9), loc
            assert rows[loc]["cold_mm"] == pytest.approx(c, abs=0.01) and rows[loc]["status"] == "pass", loc
            assert rows[loc]["source"] in ("seal module, eye seal", "seal module, process-side labyrinth", "bearing module"), loc
        # hand check of the journal clearance: radial clearance ratio x journal radius
        dj = cas["rotor"]["journal_diameter_m"] * 1e3
        assert rows["Journal bearing 1"]["design_mm"] == pytest.approx(0.0018 * dj / 2, rel=1e-9)
        d2 = max(q.features["D2"] for q in g["parts"] if "imp-" in q.id and q.pinion == pin)
        gap = max(0.010 * d2, 2.5)
        ax = [x for x in rows.values() if x["type"] == "axial" and x["source"] == "side gap"]
        assert ax and all(x["design_mm"] == pytest.approx(gap) and x["cold_mm"] == pytest.approx(gap, abs=0.01) for x in ax)
    if name == "geared":
        assert {q.id for q in g["parts"] if "dgs-left" in q.id} == {f"p{x['pinion']}-dgs-left" for x in g["pinions"]}


def test_every_drawing_of_every_type_builds(case):
    name, p, r = case
    counts = {k: B.npages(p, r, k) for k in B.included(p)}
    assert counts["impeller"] >= 1 and counts["rotor"] >= 2
    for k, n in counts.items():
        for i in range(n):
            doc, info = B.build(p, r, k, i, counts)
            assert not ezdxf.read(io.StringIO(B.to_dxf(doc).decode())).audit().has_errors, (k, i)
            assert info["page"] == i and info["pages"] == n
    if name == "inline":
        texts = [e.dxf.text for e in B.build(p, r, "assembly")[0].modelspace().query("TEXT")]
        assert "Clearances (cold; at both float ends)" in texts and "Eye labyrinth 1" in texts
        texts = [e.dxf.text for e in B.build(p, r, "rotor", 1)[0].modelspace().query("TEXT")]
        assert "A-B" in texts and any(t.startswith("API 617 runout") for t in texts)


def test_3d_bodies_follow_the_parts(case):
    """Each revolved body has the volume of its (z, r) area turned a full turn (Pappus); blades and vanes are closed solids."""
    _, _, r = case
    bodies = M3.machine_parts(r["geometry"])
    for q in r["geometry"]["parts"]:
        nz = q.features.get("nozzle")
        if (nz and not nz.get("axial")) or q.features.get("volute") or q.features.get("housing") or q.features.get("split_bolts"):
            continue
        g = q.poly.difference(q.features["passage"]) if q.features.get("passage") is not None else q.poly
        pappus = sum(2 * math.pi * x.area * x.centroid.y for x in getattr(g, "geoms", [g]))
        vol = sum(M3.volume(b) for b in bodies if b["part"] == f"{q.item} {q.name}" and b["kind"] == "rev")
        assert vol == pytest.approx(pappus, rel=0.01, abs=50.0), q.name
    thin = [b for b in bodies if " blade " in b["name"] or " return vane " in b["name"]]
    assert thin and all(M3.volume(b) > 0 for b in thin)


def test_seal_list_is_the_geometry_labyrinth_list(case):
    """0.7.4: the seal module computes exactly the labyrinths the geometry model draws (interstage seals only where a diaphragm
    shaft seal exists, the division wall of a back-to-back rotor, a balance piston only on between-bearing rotors), each at the
    drawn diameter."""
    name, _, r = case
    drawn = {}
    for p in r["geometry"]["parts"]:
        f = p.features.get("labyrinth")
        if f and not p.name.startswith(("Process-side", "Shaft end", "Separation")):
            drawn[p.name] = f["diameter_mm"]
    calc = {}
    for c in r["casings"]:
        s = c["seals"]
        for lab in s["labyrinths"]:
            calc[f"Eye labyrinth {lab['stage']}"] = lab["eye_diameter_mm"]
            if lab["interstage_leakage_kg_s"] is not None:
                calc[f"Interstage labyrinth {lab['stage']}"] = lab["interstage_diameter_mm"]
        if s["balance_piston"]["present"]:
            calc["Balance piston labyrinth"] = s["balance_piston"]["diameter_mm"]
        for ss in s["section_seals"]:
            calc[ss["geometry_name"] or ss["name"]] = ss["diameter_mm"]
    assert set(calc) == set(drawn), (name, sorted(set(calc) ^ set(drawn)))
    for k, d in calc.items():
        if not k.startswith(("Balance", "Eye")):          # eye seal: lip drawn at the cover radius; piston: drum wall rule
            assert drawn[k] == pytest.approx(d, abs=0.05), k
    if name == "btb":
        assert any(ss["kind"] == "division_wall" for ss in r["casings"][0]["seals"]["section_seals"])
    if name in ("overhung", "geared"):
        assert all(not c["seals"]["balance_piston"]["present"] for c in r["casings"])
