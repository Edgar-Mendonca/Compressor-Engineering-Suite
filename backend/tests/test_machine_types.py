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
        if kind == "stator":       # 0.7.4: parts-based stator (suction cover, back wall, volute, eye labyrinth), one per pinion
            assert info["title"] == ("Stator (suction cover, volute)" if which == "oh" else f"Pinion {page + 1} stator")
            assert {"Stages and volutes (mm)", "Stator parts", "Labyrinths"} <= set(texts) and any(t.startswith("Detail") for t in texts)
        if kind in ("assembly", "stator") or (kind == "rotor" and page % 2 == 0) or (kind == "section" and (which == "oh" or page > 0)):
            assert len(doc.modelspace().query("HATCH")) > 5 and any(e.dxf.layer == "LEADER" for e in doc.modelspace().query("LWPOLYLINE"))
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


# ------------------------------------------------------------------------------------------------- 0.7.4 drawings
def test_geared_sheet_sets_per_pinion(ig):
    """One section, rotor (assembly + shaft), stator and assembly sheet set per pinion, plus the gearbox arrangement; each pinion
    sheet lists only its own parts and clearances."""
    p, r = ig
    pins = r["geometry"]["pinions"]
    n = len(pins)
    assert [B.npages(p, r, k) for k in ("section", "rotor", "stator", "assembly")] == [n + 1, 2 * n, n, n]
    titles = [i["title"] for _, i in B.all_pages(p, r, ["section", "rotor"])]
    assert titles[0] == "Gearbox arrangement" and titles[1] == "Pinion 1 cross-section"
    assert titles[n + 1:n + 3] == ["Pinion 1 rotor assembly", "Pinion 1 shaft"]
    parts = r["geometry"]["parts"]
    for k, x in enumerate(pins):
        doc, _ = B.build(p, r, "assembly", k)
        texts = [e.dxf.text for e in doc.modelspace().query("TEXT")]
        own = [q for q in parts if q.pinion == x["pinion"]]
        others = {f"Pinion {y['pinion']} shaft" for y in pins if y is not x}
        assert f"Pinion {x['pinion']} shaft" in texts and not others & set(texts)
        rows = [c for c in r["geometry"]["clearances"] if c.get("pinion") == x["pinion"] and c["type"] == "radial"]
        assert rows and all(c["location"] in texts for c in rows)
        items = {q.item for q in own}
        assert max(items) - min(items) + 1 == len(items)          # item numbers run on within a pinion


def test_gearbox_centre_distances_from_the_gear_model(ig):
    """a = (D_bull + d_pinion) / 2 with d_pinion = D_bull / u (hand check), and the plan dimensions measure it."""
    p, r = ig
    g = r["geometry"]
    D, pins = g["gearbox"]["bull_gear_mm"], g["pinions"]
    doc, info = B.build(p, r, "section", 0)
    meas = []
    for d in doc.modelspace().query("DIMENSION"):
        ov = d.override()
        if str(ov.get("dimpost", "")).startswith("a = "):
            meas.append(d.get_measurement() * info["scale"])
    for x in pins:
        a = (D + D / x["ratio"]) / 2
        assert x["centre_distance_mm"] == pytest.approx(a, rel=1e-9)
        assert x["pitch_diameter_mm"] * x["ratio"] == pytest.approx(D)
        assert any(abs(mv - a) < 0.5 for mv in meas), (a, meas)
    texts = [e.dxf.text for e in doc.modelspace().query("TEXT")]
    assert "Gear meshes (gear model)" in texts and all(f"{x['centre_distance_mm']:.1f}" in texts for x in pins)


def _sour_ig():
    from compsuite import examples
    p = examples.EXAMPLES["sour_reinjection"]["build"]()
    p.geometry.machine_type = "integrally_geared"
    return p, run_project(p, "fast")


@pytest.fixture(scope="module")
def sour_ig():
    return _sour_ig()


def test_gear_layout_clears_the_volutes(ig, sour_ig):
    """The bull gear is sized so that volutes of different pinions on the same side of the gearbox clear each other, and
    every volute clears the bull gear bearing housing, by VOLUTE_GAP_MM; the speed ratios stay exact (d_k = D / u_k).
    Hand check of the governing constraint: D_req = (r_k + r_l + gap) / s_kl or (r_k + r_housing + gap) / h_k, and D is
    D_req rounded up to 10 mm. The sour gas example (3 000 rpm bull gear) needed Ø370 for its shafts but its volutes
    (up to Ø937) collided; it now gets a larger bull gear with its pitch-line velocity checked against the limits."""
    from compsuite.geometry import geared as GG
    for p, r in (ig, sour_ig):
        g = r["geometry"]
        gb, L, pins = g["gearbox"], g["gearbox"]["layout"], g["pinions"]
        D, gap = gb["bull_gear_mm"], GG.VOLUTE_GAP_MM
        assert D == pytest.approx(math.ceil(L["D_required_mm"] / 10 - 1e-9) * 10)
        h = [(1 + 1 / x["ratio"]) / 2 for x in pins]
        vr, rh = L["volute_outer_radius_mm"], L["bearing_housing_mm"] / 2
        req = [L["D_from_shafts_mm"]] + [(max(vr[k]) + rh + gap) / h[k] for k in range(len(pins))]
        for k in range(len(pins)):
            assert pins[k]["pitch_diameter_mm"] * pins[k]["ratio"] == pytest.approx(D)          # ratio exact
            assert pins[k]["centre_distance_mm"] - max(vr[k]) - rh >= gap - 1e-6                 # clears the bull gear housing
            for l in range(k + 1, len(pins)):
                d = math.hypot(pins[k]["x_mm"] - pins[l]["x_mm"], pins[k]["y_mm"] - pins[l]["y_mm"])
                for side in range(min(len(vr[k]), len(vr[l]))):
                    assert d - vr[k][side] - vr[l][side] >= gap - 1e-6
                    req.append((vr[k][side] + vr[l][side] + gap) / GG._sep(h[k], h[l], pins[k]["angle_deg"] - pins[l]["angle_deg"]))
        assert max(req) == pytest.approx(L["D_required_mm"], rel=1e-9)                       # the governing constraint is active
        v = math.pi * D / 1e3 * gb["bull_gear_rpm"] / 60
        assert gb["pitch_velocity_m_s"] == pytest.approx(v)
        bg = next(c for c in g["checks"] if c["item"] == "Bull gear")
        assert bg["status"] == ("pass" if v <= GG.V_PITCH_MAX else "attention" if v <= GG.V_PITCH_HARD else "fail")
        vs = [c for c in g["checks"] if c["item"] == "Volute spacing"]
        assert vs and vs[0]["status"] == "pass"                                               # the parts-based safety net agrees
    g = sour_ig[1]["geometry"]
    assert g["gearbox"]["bull_gear_mm"] > 370 and "volute" in g["gearbox"]["layout"]["governing"]


def test_volute_spacing_check_and_gearbox_labels(ig, sour_ig):
    """Volute casings of different pinions on the same side of the gearbox collide when r_i + r_j > |c_i - c_j| (end-view
    envelopes at the gear-model centre distances). The check is computed on the parts; with the gear layout sizing the bull
    gear neither example collides. On the gearbox sheet the pinion labels keep clear of every dimension text."""
    from compsuite.drawings import geared_detail as G
    from compsuite.geometry.parts import volute_envelopes, volute_gaps, volute_interference
    for p, r in (ig, sour_ig):
        g = r["geometry"]
        env = volute_envelopes(g["parts"], g["pinions"])
        assert len(env) == len(g["stages"])
        hand = []
        for i, a in enumerate(env):
            for b in env[i + 1:]:
                if a["pinion"] != b["pinion"] and min(a["z1"], b["z1"]) > max(a["z0"], b["z0"]):
                    hand.append(math.hypot(a["x"] - b["x"], a["y"] - b["y"]) - a["r"] - b["r"])
        assert sorted(v["gap_mm"] for v in volute_gaps(g["parts"], g["pinions"])) == pytest.approx(sorted(hand))
        assert not volute_interference(g["parts"], g["pinions"]) and min(hand) > 0
        chk = [c for c in g["checks"] if c["item"] == "Volute spacing"]
        assert chk[0]["status"] == "pass" and f"{min(hand):.0f} mm clear" in chk[0]["text"]
        doc, info = B.build(p, r, "section", 0)
        msp = doc.modelspace()
        lab = [G._text_box(e) for e in msp.query("TEXT") if e.dxf.text.startswith("Pinion ") and len(e.dxf.text) <= 9]
        dims = [G._text_box(v) for d in msp.query("DIMENSION") for v in d.virtual_entities() if v.dxftype() == "MTEXT"]
        assert len(lab) == len(g["pinions"]) + sum(abs(x["y_mm"]) < 1.0 for x in g["pinions"]) and dims     # front view + plan
        assert all(not a.intersects(b) for a in lab for b in dims + [x for x in lab if x is not a])
        texts = [e.dxf.text for e in msp.query("TEXT")]
        assert not any(t.startswith("VOLUTES COLLIDE") for t in texts)
