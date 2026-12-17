"""Run-all cases, vendor comparison, datasheet and the all-cases report. Uses the invented datasheet only."""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from compsuite.casebook import datasheet as DS
from compsuite.casebook.extract import extract
from compsuite.casebook.runall import SURGE_CONTROL, compare, run_all
from compsuite.casebook.tokens import read
from compsuite.core.model import DatasheetLine, Project
from compsuite.core.trace import jsonable

sys.path.insert(0, str(Path(__file__).parent))
from fixtures.sample_datasheet import pdf  # noqa: E402


@pytest.fixture(scope="module")
def project():
    p = Project()
    p.case_book = extract(read(pdf(), "sample.pdf"), {}).book
    return p


@pytest.fixture(scope="module")
def run(project):
    return jsonable(run_all(project, n_points=5))


def test_every_case_runs_with_its_own_gas(project, run):
    book = project.case_book
    assert len(run["sections"]) == sum(len(b.section_names) for b in book.bundles)
    assert run["summary"]["cases"] == sum(len(b.cases) * len(b.section_names) for b in book.bundles)
    for s in run["sections"]:
        m = s["machine"]
        assert m["stages"] >= 1 and m["speed_rpm"] > 0
        assert sum(c["is_design"] for c in s["cases"]) == 1
        for c in s["cases"]:
            assert c["mw"] > 0 and c.get("map", {}).get("lines")
            if c["feasible"]:
                assert c["discharge_bara"] >= c["discharge_req_bara"] * 0.995
                if c["governs"]:
                    assert c["discharge_bara"] == pytest.approx(c["discharge_req_bara"], rel=2e-3)
                assert c["power_kw"] > c["gas_power_kw"] > 0


def test_design_case_on_the_same_machine(run):
    s = run["sections"][0]
    d = next(c for c in s["cases"] if c["is_design"])
    assert d["speed_rpm"] == pytest.approx(s["machine"]["speed_rpm"], rel=5e-3)   # the design case needs design speed


def test_low_flow_case_recycles(project):
    p = project.model_copy(deep=True)
    sec = p.case_book.bundles[0].cases[0].sections[0]
    p.case_book.bundles[0].cases.append(p.case_book.bundles[0].cases[0].model_copy(deep=True, update={"name": "Low flow"}))
    low = p.case_book.bundles[0].cases[-1].sections[0]
    if low.mass_flow_kg_h:
        low.mass_flow_kg_h *= 0.4
    else:
        low.flow_value = sec.flow_value * 0.4
    r = run_all(p, with_maps=False)
    c = next(c for c in r["sections"][0]["cases"] if c["name"] == "Low flow")
    assert c["recycle_kg_h"] > 0 and c["turndown_pct"] == pytest.approx(SURGE_CONTROL * 100, abs=0.5)
    assert any("recycle" in n.lower() for n in c["notes"])


def test_compare_statuses():
    # 0.7.5: the vendor's power line is gas power (the datasheet's "gas power" row): compared with our gas power, not shaft power
    out = {x["key"]: x for x in compare({"gas_power_kw": 1030.0, "power_kw": 1045.0, "eta_p_pct": 78.0, "speed_rpm": None},
                                        {"power_kw": 1000, "eta_p_pct": 82, "speed_rpm": 9000})}
    assert out["gas_power"]["status"] == "pass" and out["gas_power"]["diff"] == pytest.approx(3.0)
    assert out["speed"]["status"] == "review"
    assert out["eta_p"]["status"] == "attention" and out["eta_p"]["diff_unit"] == "points"
    # 0.7.6: the vendor's gas power holds the internal leakage and seal losses: ours is compared with the same losses added
    out = {x["key"]: x for x in compare({"gas_power_kw": 1030.0, "gas_power_total_kw": 1060.0, "power_kw": 1075.0}, {"power_kw": 1000})}
    assert out["gas_power"]["ours"] == 1060.0 and out["gas_power"]["diff"] == pytest.approx(6.0)


def test_datasheet_vendors_custom_lines_and_checks(project, run):
    p = project.model_copy(deep=True)
    s = run["sections"][0]
    c = s["cases"][0]
    p.datasheet.vendors = ["Vendor A", "Vendor B"]
    p.datasheet.custom = [DatasheetLine(key="noise", label="Noise at 1 m", unit="dB(A)")]
    k = lambda line: DS.key(s["bundle"], s["section"], c["case"], line)  # noqa: E731
    p.datasheet.values = {k("power_kw"): [f"{c['gas_power_total_kw']:.0f}", f"{c['gas_power_total_kw'] * 1.2:.0f}"],
                          k("discharge_out_bara"): ["", f"{c['discharge_req_bara'] * 0.9:.2f}"], k("noise"): ["85", None]}
    d = DS.build(p, run, 0, 0, c["case"])
    assert d["vendors"] == ["Vendor A", "Vendor B"]
    lines = {ln["key"]: ln for ln in d["lines"]}
    assert lines["noise"]["custom"] and lines["noise"]["vendors"] == ["85", None]
    assert lines["suction_bara"]["specified"] is not None and lines["power_kw"]["ours"] == pytest.approx(c["gas_power_total_kw"])
    txt = " ".join(x["text"] for x in d["checks"])
    assert "Vendor B" in txt and "below the required" in txt
    assert not any(x["vendor"] == "Vendor A" and x["line"].startswith("Gas power") for x in d["checks"])
    p.datasheet.hidden = ["stages"]
    assert "stages" not in {ln["key"] for ln in DS.build(p, run, 0, 0)["lines"]}


def test_us_units():
    assert DS.show(10.0, "bara", "US") == "145.0" and DS.unit_label("bara", "US") == "psia"
    assert DS.show(100.0, "°C", "US") == "212.0" and DS.show(1000.0, "kW", "US") == "1,341"
    assert DS.show(4, "", "US") == "4" and DS.show("n/a", "kW", "SI") == "n/a"


def test_reports(project, run):
    from compsuite.reporting.runall_report import report_docx, report_pdf, report_xlsx
    assert report_pdf(project, run)[:5] == b"%PDF-"
    for fn in (report_docx, report_xlsx):
        assert fn(project, run)[:2] == b"PK"


def test_api(project):
    from compsuite.api.app import app
    cl = TestClient(app)
    pj = project.model_dump(mode="json")
    r = cl.post("/api/casebook/runall", json={"project": pj, "maps": False})
    assert r.status_code == 200 and r.json()["summary"]["cases"] > 0
    d = cl.post("/api/casebook/datasheet", json={"project": pj, "run": r.json(), "bundle": 0, "section": 1})
    assert d.status_code == 200 and d.json()["section"] == project.case_book.bundles[0].section_names[1]
    assert cl.post("/api/casebook/runall", json={"project": Project().model_dump(mode="json")}).status_code == 422
    assert cl.post("/api/casebook/report/txt", json={"project": pj}).status_code == 404


def test_one_speed_per_bundle_case(run):
    for b in run["bundles"]:
        for bc in b["cases"]:
            rows = [c for s in run["sections"] if s["bundle"] == b["bundle"] for c in s["cases"] if c["case"] == bc["case"]]
            assert len(rows) == bc["sections"] and sum(r["governs"] for r in rows) == 1
            for r in rows:
                assert r["speed_rpm"] == pytest.approx(bc["speed_rpm"], rel=2.5e-3)   # within 0.2 % a section keeps its own solution
                if not r["governs"]:
                    assert r["own_speed_pct"] <= bc["speed_pct"] + 0.2
            assert bc["power_kw"] == pytest.approx(sum(r["power_kw"] for r in rows))


def test_bundle_machine_split_and_back_to_back(project):
    from compsuite.casebook.machine import build_machine
    from compsuite.core.model import SectionMachine
    p = project.model_copy(deep=True)
    b = p.case_book.bundles[0]
    b.mode, b.construction.impellers_total = "vendor", 7
    s = build_machine(p, 0)
    assert s["n_stages"] == 7 and len(s["stages_per_section"]) == 2
    h = [x["head"] for x in s["sections"]]
    assert (s["stages_per_section"][0] >= s["stages_per_section"][1]) == (h[0] >= h[1])     # split follows the head
    assert {x["direction"] for x in s["stages"] if x["section"] == 1} == {-1}                  # back-to-back: second section reversed
    b.machine = [SectionMachine(impellers=5), SectionMachine()]
    assert build_machine(p, 0)["stages_per_section"] == [5, 2]                                  # an edited count is kept
    b.arrangement = "in_line"
    assert {x["direction"] for x in build_machine(p, 0)["stages"]} == {1}


def test_full_analysis_on_the_whole_bundle(project):
    from compsuite.casebook.convert import apply
    from compsuite.core.workflow import run_project
    p = project.model_copy(deep=True)
    p.case_book.bundles[0].mode, p.case_book.bundles[0].construction.impellers_total = "vendor", 7
    p, _ = apply(p, 0, 1)
    r = run_project(p, "fast")
    cas = r["casings"][0]
    assert len(cas["impellers"]["impellers"]) == 7 and r["bundle"]["arrangement"] == "back_to_back"
    labels = [x["label"] for x in cas["rotor"]["sections"]]
    assert "Division wall" in labels and labels.index("Division wall") == labels.index("Impeller 7") - 1   # section 2 starts at the NDE end
    assert all(len(o) and o.get("case") for o in r["operating_points"])
    # the stages of each section use that section's own gas and mass flow (stage 2: after the interstage knockout)
    sz = r["sizing"]
    lab = cas["seals"]["labyrinths"]
    for st, row in zip(sz["stages"], lab):
        assert row["mw"] == pytest.approx(sz["sections"][st["section"]]["mw"], rel=1e-9)
        assert row["mass_flow_kg_s"] == pytest.approx(sz["section_mass_flow_kg_s"][st["section"]], rel=1e-9)
    assert sz["sections"][0]["mw"] - sz["sections"][1]["mw"] > 0.5
    assert {o["case"] for o in r["operating_points"]} == {c.name for c in p.cases}
    mws = {g["case"]: g["mw"] for g in r["case_gas"]}
    assert len({round(v, 3) for v in mws.values()}) >= 2                      # the cases of stage 2 run with different gases


def test_each_case_head_from_its_own_gas(project, run):
    """Small Bundle: the base case and its MW+3 / MW-3 variants have the same pressures and temperatures. Each governing row's
    polytropic head must be the head of that case's own gas between its suction and the discharge it reaches, at its own
    efficiency (an independent integration of the polytropic path); with one gas for every case the variants would show the
    same head. For about the same pressure ratio the head scales close to Z/MW: the lightest gas needs the most head."""
    from compsuite.casebook.machine import gas_of
    from compsuite.compression.process import polytropic_path
    from compsuite.core.units import bar_to_pa, c_to_k
    book = project.case_book
    small = next(s for s in run["sections"] if s["bundle_index"] == 1 and s["section_index"] == 0)
    rows = {r["case"]: r for r in small["cases"]}
    assert set(rows) == {c.name for c in book.bundles[1].cases}
    for c in book.bundles[1].cases:
        r = rows[c.name]
        g = gas_of(c.sections[0].components)
        assert r["mw"] == pytest.approx(g.mw(), rel=1e-9)
        ref = polytropic_path(g, c_to_k(r["suction_c"]), bar_to_pa(r["suction_bara"]), bar_to_pa(r["discharge_bara"]), r["eta_p_pct"] / 100)
        assert r["head_kj_kg"] == pytest.approx(ref["head"] / 1e3, rel=0.01)
    h = {k: rows[k]["head_kj_kg"] for k in rows}
    base, hi, lo = (c.name for c in book.bundles[1].cases)
    assert h[lo] > h[base] > h[hi]
    assert h[lo] / h[hi] == pytest.approx(rows[hi]["mw"] / rows[lo]["mw"], rel=0.08)


def test_case_without_composition_runs_with_inherited_gas(run):
    sec = next(s for s in run["sections"] if s["bundle_index"] == 0 and s["section_index"] == 0)
    assert not sec["skipped"]
    mx = next(r for r in sec["cases"] if r["case"] == "MAX FLOW CASE")
    a = next(r for r in sec["cases"] if r["case"].startswith("Case A"))
    assert mx["mw"] == pytest.approx(a["mw"]) and mx["gas_note"] and "closest stated MW" in mx["notes"][0]
    assert mx["k1"] > 1 and 0.8 < mx["z1"] <= 1


def test_bundle_summaries_side_by_side(run):
    assert [b["bundle"] for b in run["bundles"]] == ["Main Bundle", "Small Bundle"]
    for b in run["bundles"]:
        sm = b["summary"]
        rows = [r for s in run["sections"] if s["bundle_index"] == b["bundle_index"] for r in s["cases"]]
        assert sm["rows"] == len(rows) and sm["cases"] == len(b["cases"]) and sm["mw_min"] <= sm["mw_max"]
        assert sm["max_power_kw"] == pytest.approx(max(c["power_kw"] for c in b["cases"]))
    assert run["bundles"][1]["summary"]["mw_max"] - run["bundles"][1]["summary"]["mw_min"] > 5.5
    assert all(c.get("bundle_index") is not None for c in run["checks"] if c["where"])


# ---------------------------------------------------------------- anti-surge recycle (invented values only)

def test_recycle_runs_on_the_control_line_and_power_includes_it(project):
    """A case far left of surge on the Main Bundle machine: with the anti-surge control line at 15 % the machine runs exactly
    15 % from surge at the speed that meets the discharge pressure; the recycle is the machine flow minus the case's net flow,
    and the gas power is the machine flow times the enthalpy rise (it includes the recycle)."""
    from compsuite.aero.performance import operating_point, stack
    from compsuite.casebook.machine import build_machine, complete_cases, gas_of, section_sizing
    from compsuite.compression.process import mass_flow
    from compsuite.core.units import bar_to_pa, c_to_k
    p = project.model_copy(deep=True)
    b = p.case_book.bundles[0]
    sub = section_sizing(build_machine(p, 0), 0)
    c, s, oc = complete_cases(p.case_book, b, 0)[0]
    oc = oc.model_copy(update={"flow_value": oc.flow_value * 0.3})
    gas = gas_of(s.components)
    p.cases = [oc]
    free = operating_point(gas, sub, p, oc)
    assert free["surge_margin"] < 0                                 # without recycle the case is inside surge
    op = operating_point(gas, sub, p, oc, control=0.15)
    m_net = mass_flow(gas, oc)
    assert op["surge_margin"] == pytest.approx(0.15, abs=2e-3)
    assert op["net_flow_kg_s"] == pytest.approx(m_net, rel=1e-9)
    assert op["recycle_kg_h"] == pytest.approx((op["mass_flow_kg_s"] - m_net) * 3600, rel=1e-9) and op["recycle_kg_h"] > 0
    assert op["discharge_bara"] == pytest.approx(oc.discharge_pressure_bara, rel=2e-3)
    T1, P1 = c_to_k(oc.suction_temperature_c), bar_to_pa(oc.suction_pressure_bara)
    res = stack(gas, sub, p.design_basis, op["mass_flow_kg_s"], T1, P1, op["speed_frac"])
    assert op["power_kw"] == pytest.approx(res["power_kw"], rel=1e-9)
    assert op["power_kw"] == pytest.approx(op["mass_flow_kg_s"] * op["head_kj_kg"] / op["eta_p"], rel=1e-6)
    assert op["power_kw"] > free["power_kw"]                         # more flow through the machine
    assert any("recycle" in n for n in op["notes"])
    assert any(x["name"] == "Anti-surge recycle" for x in sub["_op_rec"].steps)


def test_control_margin_and_loops_from_the_datasheet(project):
    from compsuite.casebook.machine import control_margin, recycle_arrangement
    p = project.model_copy(deep=True)
    b = p.case_book.bundles[0]
    db = p.design_basis
    c = b.cases[2]
    assert control_margin(db, b, c, 0) == (db.surge_control_margin, "design basis 10 %")
    c.sections[0].vendor.update({"recycle_flow_kg_h": 9000.0, "turndown_pct": 17.5})
    c.sections[1].vendor.update({"recycle_flow_kg_h": 9000.0, "turndown_pct": 31.0})
    assert control_margin(db, b, c, 0)[0] == pytest.approx(0.175)       # the vendor's point sits on its control line
    assert control_margin(db, b, c, 1)[0] == pytest.approx(0.31)
    # the two sections have different net flows (interstage knockout) but the same recycle: one loop around the bundle
    assert recycle_arrangement(b, c)[0] == "overall" and recycle_arrangement(b)[0] == "overall"
    c.sections[1].vendor["recycle_flow_kg_h"] = 7000.0
    assert recycle_arrangement(b, c)[0] == "section"
    b.surge_control_pct, b.recycle = 12.0, "overall"
    assert control_margin(db, b, c, 0)[0] == pytest.approx(0.12) and recycle_arrangement(b, c)[0] == "overall"


def test_one_loop_around_the_bundle_recycles_the_same_flow_in_every_section(project):
    p = project.model_copy(deep=True)
    b = p.case_book.bundles[0]
    low = b.cases[0].model_copy(deep=True, update={"name": "Low flow"})
    for s in low.sections:
        s.flow_value *= 0.35
    b.cases.append(low)
    b.recycle = "overall"
    r = run_all(p, with_maps=False)
    rows = [next(x for x in s["cases"] if x["name"] == "Low flow") for s in r["sections"] if s["bundle_index"] == 0]
    assert len(rows) == 2 and all(x["recycle_arrangement"] == "overall" for x in rows)
    rc = [x["recycle_kg_h"] for x in rows]
    assert min(rc) > 0 and max(rc) == pytest.approx(min(rc), rel=5e-3)
    for x in rows:
        assert x["mass_flow_kg_h"] == pytest.approx(x["net_flow_kg_h"] + x["recycle_kg_h"], rel=1e-9)
        assert x["turndown_pct"] >= 10.0 - 0.3                        # no section left of its control line
    b.recycle = "section"
    r2 = run_all(p, with_maps=False)
    rows2 = [next(x for x in s["cases"] if x["name"] == "Low flow") for s in r2["sections"] if s["bundle_index"] == 0]
    assert sum(x["recycle_kg_h"] for x in rows2) <= sum(rc) + 1.0     # separate loops never recycle more in total


def test_vendor_machine_surge_line_anchored_on_vendor_surge_flows(project):
    """Vendor mode: the stage surge ratio of each section is scaled so that the surge flow at the vendor's speed matches the
    vendor's stated surge flows (median); with surge flows invented 12 % above the generic curves the scale is 1.12."""
    from compsuite.aero.performance import _limit_flow
    from compsuite.casebook.machine import build_machine, complete_cases, gas_of, section_sizing
    from compsuite.core.units import bar_to_pa, c_to_k
    p = project.model_copy(deep=True)
    b = p.case_book.bundles[0]
    b.mode = "vendor"
    sz = build_machine(p, 0)
    sub = section_sizing(sz, 0)
    for c, s, oc in complete_cases(p.case_book, b, 0):
        g = gas_of(s.components)
        T1, P1 = c_to_k(oc.suction_temperature_c), bar_to_pa(oc.suction_pressure_bara)
        nv = s.vendor.get("speed_rpm") or sz["speed_rpm"]
        q = _limit_flow(g, sub, p.design_basis, T1, P1, nv / sz["speed_rpm"], sub["mass_flow_kg_s"], "surge") / g.density(T1, P1) * 3600
        s.vendor.update({"surge_flow_m3_h": 1.12 * q, "speed_rpm": nv})
    sz2 = build_machine(p, 0)
    a = next(x for x in sz2["bundle"]["surge_anchor"] if x["section"] == b.section_names[0])
    assert a["scale"] == pytest.approx(1.12, rel=0.01)
    assert all(k == pytest.approx(1.12, rel=0.01) for k in a["per_case"].values())      # 0.7.5: one scale per case
    assert all(x.get("surge_scale") == a["scale"] for x in sz2["stages"] if x["section"] == 0)
    assert any(x["name"].startswith("Surge line of the map") for x in sz2["trace"].steps)


def test_surge_line_anchored_per_case_meets_each_vendor_surge_point(project):
    """0.7.5 open item (c): each case runs on its own surge line. With vendor surge flows invented at different factors of the
    generic curves per case (0.95 ... 1.25, as a MW / temperature dependence would give), the case's own surge line passes through
    its vendor surge point (to 0.5 %), where one median scale would miss them by up to about 15 %."""
    from compsuite.aero.performance import _limit_flow
    from compsuite.casebook.convert import case_label
    from compsuite.casebook.machine import build_machine, case_section_sizing, complete_cases, gas_of, section_sizing
    from compsuite.core.units import bar_to_pa, c_to_k
    p = project.model_copy(deep=True)
    b = p.case_book.bundles[0]
    b.mode = "vendor"
    sz = build_machine(p, 0)
    sub = section_sizing(sz, 0)
    want = {}
    for i, (c, s, oc) in enumerate(complete_cases(p.case_book, b, 0)):
        g = gas_of(s.components)
        T1, P1 = c_to_k(oc.suction_temperature_c), bar_to_pa(oc.suction_pressure_bara)
        nv = s.vendor.get("speed_rpm") or sz["speed_rpm"]
        q = _limit_flow(g, sub, p.design_basis, T1, P1, nv / sz["speed_rpm"], sub["mass_flow_kg_s"], "surge") / g.density(T1, P1) * 3600
        s.vendor.update({"surge_flow_m3_h": (0.95 + 0.1 * i) * q, "speed_rpm": nv})
        want[case_label(c)] = (g, T1, P1, nv, s.vendor["surge_flow_m3_h"], oc.suction_temperature_c)
    sz2 = build_machine(p, 0)
    for lab, (g, T1, P1, nv, qv, t1) in want.items():
        sc, how = case_section_sizing(sz2, 0, lab, g.mw(), t1)
        assert "anchored" in how
        q = _limit_flow(g, sc, p.design_basis, T1, P1, nv / sz2["speed_rpm"], sc["mass_flow_kg_s"], "surge") / g.density(T1, P1) * 3600
        assert q == pytest.approx(qv, rel=5e-3)


def test_surge_scale_fit_recovers_a_linear_law():
    """Cases without a vendor surge flow: the least-squares line in molar mass and suction temperature recovers an exact law
    k = 1.10 + 0.02 (M - 25) - 0.001 (T - 30), and is held inside the anchored range (no extrapolation)."""
    from compsuite.casebook.machine import _fit_k, scale_for
    pts = [(m, t, 1.10 + 0.02 * (m - 25) - 0.001 * (t - 30)) for m, t in ((22, 20), (25, 40), (28, 30), (24, 25), (27, 45), (26, 35))]
    f = _fit_k(pts)
    assert f["b"] == pytest.approx(0.02, abs=1e-9) and f["c"] == pytest.approx(-0.001, abs=1e-9)
    sz = {"bundle": {"surge_anchor": [{"section_index": 0, "scale": 1.1, "per_case": {"A": 1.2}, "fit": f}]}}
    assert scale_for(sz, 0, "A")[0] == 1.2
    assert scale_for(sz, 0, "B", 26.0, 30.0)[0] == pytest.approx(1.12, abs=1e-9)
    assert scale_for(sz, 0, "B", 60.0, 30.0)[0] == pytest.approx(f["hi"])               # held inside the anchored range
    assert scale_for(sz, 1, "B", 26.0, 30.0) == (None, "")


def test_vendor_comparison_table_tolerances_and_summary(project):
    """0.7.5: every vendor value per case and section in one table with deviation, tolerance and status; hand-checked items."""
    from types import SimpleNamespace
    from compsuite.casebook.vendorcmp import item, rotor_items, section_items, summarise, tolerances
    p = project.model_copy(deep=True)
    tol = tolerances(p)
    assert tol["gas_power"] == 4.0 and tol["discharge_t"] == 5.0
    p.targets.vendor_tolerances = {"gas_power": 2.5}
    assert tolerances(p)["gas_power"] == 2.5
    x = item("discharge_t", 131.0, 125.0, tol)
    assert x["diff"] == pytest.approx(6.0) and x["diff_unit"] == "K" and x["status"] == "attention"
    sec = SimpleNamespace(vendor={"mass_flow_kg_h": 1000.0, "recycle_flow_kg_h": 400.0, "power_kw": 100.0}, inlet_flow_am3_h=500.0,
                          discharge_temperature=257.0, temperature_unit="°F")
    r = {"q_am3_h": 520.0, "net_flow_kg_h": 600.0, "mass_flow_kg_h": 1030.0, "recycle_kg_h": 430.0, "gas_power_kw": 103.0, "discharge_c": 127.0}
    got = {x["key"]: x for x in section_items(r, sec, tol)}
    assert got["net_mass_flow"]["vendor"] == 600.0 and got["net_mass_flow"]["diff"] == pytest.approx(0.0)
    assert got["recycle"]["diff"] == pytest.approx(7.5) and got["recycle"]["status"] == "pass"
    assert got["discharge_t"]["vendor"] == pytest.approx(125.0) and got["discharge_t"]["diff"] == pytest.approx(2.0)   # 257 °F = 125 °C
    assert got["inlet_flow"]["diff"] == pytest.approx(4.0)
    db = p.design_basis
    con = SimpleNamespace(mcs_rpm=10500.0, trip_rpm=11800.0, critical_speeds_rpm=[4000.0, 900.0])
    rot = {x["key"] + str(x["vendor"]): x for x in rotor_items(con, 10000.0, db, tol, [4300.0, 13000.0])}
    assert rot["mcs10500.0"]["status"] == "pass" and rot["trip11800.0"]["diff"] == pytest.approx((11000 - 11800) / 11800 * 100)
    assert rot["critical4000.0"]["diff"] == pytest.approx(7.5) and rot["critical900.0"]["status"] == "review"
    sm = summarise(list(got.values()))
    assert sm["within"] == 6 and sm["worst"]["item"] == "Inlet volume flow (machine)" and sm["worst"]["ratio"] == pytest.approx(4.0 / 5.0)


def test_run_all_carries_the_vendor_comparison(run):
    vc = run["vendor_comparison"]
    assert vc["rows"] and {x["section"] for x in vc["rows"]} >= {"Stage 1", "Stage 2"}
    assert vc["summary"]["compared"] == len(vc["rows"]) == run["summary"]["compared"]
    assert {t["key"] for t in vc["tolerances"]} >= {"gas_power", "head", "discharge_t", "recycle", "critical", "mcs"}
    assert all(r["case"] for r in vc["rows"] if r["section"] != "Rotor")


def test_detailed_analysis_runs_every_section_and_worst_cases(project):
    """The detailed analysis of a bundle: every case in every section on the machine (each with its own gas), the seals checked
    on the worst case of the bundle and the materials on the envelope of all cases; thrust momentum per section flow."""
    from compsuite.casebook.convert import apply
    from compsuite.core.workflow import run_project
    p, _ = apply(project.model_copy(deep=True), 0, 0)
    r = run_project(p, "fast")
    op = r["bundle"]["operating"]
    assert len(op["sections"]) == 2 and all(len(s["rows"]) == len(p.case_book.bundles[0].cases) for s in op["sections"])
    s2 = {x["case"]: x["mw"] for x in op["sections"][1]["rows"]}
    s1 = {x["case"]: x["mw"] for x in op["sections"][0]["rows"]}
    assert any(abs(s1[k] - s2[k]) > 0.3 for k in s1)                 # stage 2 runs with its own (knocked-out) gas
    wc = r["casings"][0]["seals"]["worst_case"]
    assert wc["cases"] == len(p.case_book.bundles[0].cases)
    assert wc["eye_interstage_pct"] >= r["casings"][0]["seals"]["leakage"]["eye_interstage_pct"] - 1e-9
    item = next(i for i in r["checklist"]["items"] if i["check"].startswith("Eye + interstage leakage"))
    assert float(item["value"].split()[0]) == pytest.approx(wc["eye_interstage_pct"], abs=0.01)
    assert any("highest pressure and temperature of any" in a for a in r["material_assessment"]["trace"].assumptions)
    th = r["casings"][0]["thrust"]["impellers"]
    flows = {round(x["mass_flow_kg_s"], 6) for x in th}
    assert len(flows) == 2                                            # each section's impellers carry that section's flow


def test_detailed_analysis_one_shaft_speed_and_worst_seal_case(project):
    """0.7.5 open items (a) and (b): in the detailed analysis every case of the analysed section runs at its bundle's speed (one
    shaft; a section that does not set it throttles), and the lateral analysis states which case its seal coefficients come
    from - the one with the highest destabilising cross-coupling, never less than the design case's."""
    from compsuite.casebook.convert import apply
    from compsuite.core.workflow import run_project
    q = project.model_copy(deep=True)
    q.case_book.bundles[0].cases[1].sections[0].discharge_pressure *= 0.9     # stage 1 of Case B needs less: stage 2 sets the speed
    p, _ = apply(q, 0, 0)
    r = run_project(p, "fast")
    rows = {x["case"]: x for x in r["bundle"]["operating"]["sections"][0]["rows"]}
    led = 0
    for op in r["operating_points"]:
        row = rows.get(op["case"])
        if row and row.get("speed_pct") and op.get("speed_frac"):
            assert op["speed_frac"] * 100 == pytest.approx(row["speed_pct"], abs=0.11)
            if not row["governs"] and row["own_speed_pct"] < row["speed_pct"] - 0.2:
                led += 1
                assert op["discharge_bara"] >= row["discharge_req_bara"] * 0.995 and any("one shaft" in n for n in op["notes"])
    assert led >= 1                                                   # the fixture has cases set by the other section
    sc = r["casings"][0]["lateral"]["seal_case"]
    assert sc["text"] and sc["design"]["total_n_m"] > 0
    if sc["case"]:
        assert sc["worst"]["total_n_m"] > sc["design"]["total_n_m"]
    assert r["bundle"]["vendor_rotor"]["rows"] is not None


def test_data_warnings_in_the_run(run):
    # 0.7.6: Case B's wrong MW and the Small Bundle MW-3 copied stage-2 analysis show on the run (All cases page) and in its checks
    dw = run["data_warnings"]
    assert {(w["bundle_name"], w["kind"]) for w in dw} == {("Main Bundle", "mw_mismatch"), ("Small Bundle", "copied_composition")}
    assert run["summary"]["data_warnings"] == len(dw)
    chk = [c for c in run["checks"] if c["text"].startswith("Data warning")]
    assert len(chk) == len(dw) and all(c["status"] == "attention" and c["case"] for c in chk)
    row = next(r for s in run["sections"] if s["bundle"] == "Small Bundle" and s["section"] == "Stage 2" for r in s["cases"] if r.get("data_warning"))
    assert "MW-3" in row["case"] and not any(n.startswith("MW from the composition") for n in row["notes"])
