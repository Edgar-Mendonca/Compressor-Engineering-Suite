"""0.7.7 hand-off to Datum Calc: the LaTeX → Calc translation, the .dcalc structure (format 1) and the endpoint.

The sheets were also loaded and worked out by Datum Calc's own engine (crates/core: Doc::open + eval::run) on both example
projects: every translated step's check passed and no line had an error. These tests pin the structure and the physics of
the translation so it stays that way."""

from __future__ import annotations

import json
import math
import os

import pytest

from compsuite.datum import calc
from compsuite.examples import EXAMPLES

os.environ.setdefault("CENTRIFORGE_NO_LAUNCH", "1")


def step(formula, given, result, unit="", symbol="", name="Step"):
    return {"name": name, "formula": formula, "given": {k: list(v) if isinstance(v, tuple) else [v, ""] for k, v in given.items()},
            "result": result, "unit": unit, "symbol": symbol, "row": None, "note": ""}


# ------------------------------------------------------------------ units and names
@pytest.mark.parametrize("u, text, factor", [
    ("m³/h", "(m^3/h)", 1 / 3600), ("J/(kg K)", "(J/(kg*K))", 1.0), ("kg m²", "(kg*m^2)", 1.0), ("1/K", "(K^-1)", 1.0),
    ("N·m", "(N*m)", 1.0), ("bara", "bar", 1e5), ("cpm", "rpm", 2 * math.pi / 60), ("mPa·s", "cP", 1e-3), ("%", "%", 0.01),
    ("µm pk-pk", "µm", 1e-6), ("kg/(m² s)", "(kg/(m^2*s))", 1.0), ("mm/y", "(mm/yr)", 1e-3 / 31_557_600), ("", "", 1.0)])
def test_units(u, text, factor):
    q = calc.unit(u)
    assert q is not None and q[0] == text and q[1] == pytest.approx(factor)


def test_unknown_unit_and_temperatures():
    assert calc.unit("furlong") is None
    assert calc.si(30.0, "°C") == pytest.approx(303.15)
    assert calc.si(30.0, "°C", diff=True) == pytest.approx(30.0)        # a temperature difference: no offset
    assert calc.is_diff(r"\Delta T_{lm}", "°C") and not calc.is_diff("T_2", "°C")


@pytest.mark.parametrize("sym, out", [(r"\dot m", "mdot"), ("U_{2,max}", "U_2_max"), (r"\eta_{p,S}", "η_p_S"), ("f_y(T)", "f_y_T"),
                                      (r"\Delta h_0", "Δh_0"), ("p_{H_2S}", "p_H2S"), ("min", "min_v"), ("P_{d}", "P_d")])
def test_names(sym, out):
    assert calc.name(calc.norm(sym)) == out


# ------------------------------------------------------------------ translation (hand-checked values)
def test_tip_speed_live_formula():
    # U2 = ω D2 / 2 = 1577.34 × 0.351765 / 2 = 277.427 m/s
    t = calc.translate(step(r"U_2 = \omega\,D_2/2", {r"\omega": (1577.34, "rad/s"), "D_2": (0.351765, "m")}, 277.427, "m/s", "U_2"))
    assert t["ok"] and calc.text(t["main"]) == "ω*D_2/2"
    assert t["value"].v == pytest.approx(277.427, rel=1e-5)


def test_fractions_roots_functions_and_sub_definitions():
    # σ = 1 − √cos βbs / Zb^0.7 (Wiesner): βbs = 40°, Zb = 17 → 1 − √0.76604 / 7.2828 = 0.879548
    t = calc.translate(step(r"\sigma = 1 - \frac{\sqrt{\cos\beta_{bs}}}{Z_b^{0.7}}", {r"\beta_{bs}": (40.0, "°"), "Z_b": 17}, 0.879548, "", r"\sigma"))
    assert t["ok"] and calc.text(t["main"]) == "1 - sqrt(cos(β_bs))/Z_b^0.7"
    # a sub-definition after \quad is written as its own line before the step
    t = calc.translate(step(r"c_{u2} = \frac{\Delta h_0}{U_2},\quad \Delta h_0 = H_{st}/\eta",
                            {"H_{st}": (38482.7, "J/kg"), r"\eta": 0.844514, "U_2": (277.427, "m/s")}, 164.252, "m/s", "c_{u2}"))
    assert t["ok"] and [n for n, _ in t["defs"]] == ["Δh_0"] and calc.text(t["main"]) == "Δh_0/U_2"


def test_reciprocal_left_side_and_percent_and_share():
    # 1/n = σa/Se + σm/Su → n = 1/(0.2 + 0.05) = 4
    t = calc.translate(step(r"\frac{1}{n_f} = \frac{\sigma_a}{S_e} + \frac{\sigma_m}{S_u}",
                            {r"\sigma_a": (20e6, "Pa"), "S_e": (100e6, "Pa"), r"\sigma_m": (25e6, "Pa"), "S_u": (500e6, "Pa")}, 4.0, "", "n_f"))
    assert t["ok"] and t["value"].v == pytest.approx(4.0)
    # SM = 100 (N − Nc)/N in %: the ×100 is in the formula, so the sheet compares plain numbers
    t = calc.translate(step(r"SM = 100\,\frac{N_{min} - N_c}{N_{min}}", {"N_{min}": (10000, "rpm"), "N_c": (6000, "rpm")}, 40.0, "%", "SM"))
    assert t["ok"] and t["pct"]
    # a leakage reported as % of the flow: kg/s from the formula, compared with 2 % × ṁc = 1.2 kg/s
    t = calc.translate(step(r"\dot m = C\,A", {"C": (600.0, "kg/(m² s)"), "A": (0.002, "m²"), r"\dot m_c": (60.0, "kg/s")}, 2.0, "%", r"\dot m"))
    assert t["ok"] and t["share"] == "mdot_c"


def test_temperature_difference_and_unit_literal():
    t = calc.translate(step(r"\Delta T_{lm} = \frac{\Delta T_1 - \Delta T_2}{\ln(\Delta T_1/\Delta T_2)}",
                            {r"\Delta T_1": (30.0, "°C"), r"\Delta T_2": (15.0, "°C")}, 15 / math.log(2), "°C", r"\Delta T_{lm}"))
    assert t["ok"] and t["diff"]
    # c = ½ (0.0025 D + 0.1 mm), D = 0.262 m → 0.3775 mm
    t = calc.translate(step(r"c = \tfrac{1}{2}\,(0.0025\,D + 0.1\ \mathrm{mm})", {"D": (0.262, "m")}, 0.3775, "mm", "c"))
    assert t["ok"] and "(0.1 mm)" in calc.text(t["main"])


@pytest.mark.parametrize("formula, reason", [
    (r"H_p = \int_{P_1}^{P_2} v\,dP", "an integral"), (r"F_g = \sum F_i", "a sum over many terms"),
    (r"h(T_2, P_2) = h_1 + \Delta h", "implicit equation"), (r"n_{f,min} = \min_i n_{f,i}", "a minimum or maximum over many values"),
    (r"N = \frac{60}{2\pi}\,\frac{2\,U_2}{D_2}", "unit factor")])
def test_steps_that_stay_text_say_why(formula, reason):
    s = step(formula, {"P_1": (1e5, "Pa"), "P_2": (3e5, "Pa"), "U_2": (277.427, "m/s"), "D_2": (0.351765, "m"), r"\Delta h": (1e5, "J/kg")},
             15062.5, "rpm", "N")
    t = calc.translate(s)
    assert not t["ok"] and reason in t["reason"]


def test_wrong_record_value_is_not_written_as_formula():
    # the formula's own numbers give 6, the record says 7: not a live formula that would fail on the sheet
    t = calc.translate(step("x = a\\,b", {"a": 2, "b": 3}, 7.0, "", "x"))
    assert not t["ok"] and "gives 6" in t["reason"]


# ------------------------------------------------------------------ the sheet on the example projects
@pytest.fixture(scope="module")
def records():
    from compsuite.core.trace import jsonable
    from compsuite.core.workflow import run_project
    from compsuite.api.datum_calc import _walk
    out = {}
    for k in EXAMPLES:
        ts: list = []
        _walk(jsonable(run_project(EXAMPLES[k]["build"](), level="full")), ts)
        out[k] = ts
    return out


def test_dcalc_structure_and_coverage(records):
    for k, ts in records.items():
        docs, st, rep = calc.build(ts, k, "all", project=k)
        assert st["steps"] == sum(len(t["steps"]) for t in ts) == len(rep)
        assert st["translated"] / st["steps"] > 0.6, (k, st)          # 65.6 % over both examples at 0.7.7
        for d in docs:
            assert d["format"] == calc.FORMAT == 1 and d["units"] == "SI"
            regs = d["regions"]
            assert len(regs) <= calc.MAX_REGIONS < 5000
            assert [r["id"] for r in regs] == list(range(1, len(regs) + 1)) and d["next_id"] == len(regs) + 1
            assert {r["kind"] for r in regs} <= {"text", "math", "check"}
            assert set(r["style"] for r in regs) <= {"", "heading", "subheading", "note", "ref", "input"}
            json.loads(calc.dumps(d))
        n_checks = sum(r["kind"] == "check" for d in docs for r in d["regions"])
        assert n_checks == st["translated"]
        # every check compares a result line with its CentriForge value
        for d in docs:
            for i, r in enumerate(d["regions"]):
                if r["kind"] == "check":
                    name = d["regions"][i - 2]["text"].split(" = ")[0]
                    assert d["regions"][i - 1]["text"].startswith(f"{name}_CF = ")
                    assert r["text"].startswith(f"check abs({name}")


def test_required_steps_translate(records):
    want = [("compression", "Polytropic head (Schultz check)"), ("compression", "Polytropic efficiency (Schultz check)"),
            ("impeller", "Tip speed U2"), ("seals", "Eye seal leakage"), ("seals", "Interstage leakage"),
            ("bearings", "Sommerfeld number"), ("rotordynamics.lateral", "Separation margin")]
    for mod, nm in want:
        t = next(t for t in records["export_gas"] if t["module"] == mod and any(s["name"] == nm for s in t["steps"]))
        i = next(i for i, s in enumerate(t["steps"]) if s["name"] == nm)
        docs, st, rep = calc.build([t], nm, "step", i)
        assert st["translated"] == 1, (mod, nm, rep)
        texts = [r["text"] for r in docs[0]["regions"]]
        assert any(x.startswith("check abs(") for x in texts)


def test_large_hand_off_is_split_below_calc_limit(records):
    docs, st, _ = calc.build(records["sour_reinjection"], "all", "all")
    assert len(docs) >= 2 and all(len(d["regions"]) <= calc.MAX_REGIONS for d in docs)
    assert all("part" in d["name"] for d in docs)


# ------------------------------------------------------------------ the endpoint
def test_endpoint_writes_and_reports(records, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from compsuite.api.app import app
    monkeypatch.setenv("CENTRIFORGE_HOME", str(tmp_path))
    monkeypatch.setenv("CENTRIFORGE_NO_LAUNCH", "1")
    c = TestClient(app)
    seal = next(t for t in records["export_gas"] if t["module"] == "seals")
    r = c.post("/api/datum/calc", json={"module": "seals", "scope": "page", "traces": [seal], "project_name": "Demo"})
    assert r.status_code == 200
    j = r.json()
    assert j["app"] == "Datum Calc" and j["opened"] is False and j["path"].endswith(".dcalc") and j["format"] == 1
    doc = json.loads(open(j["path"], encoding="utf-8").read())
    assert doc["format"] == 1 and doc["title"]["project"] == "Demo" and j["translated"] + j["text"] == j["steps"] == len(seal["steps"])
    r = c.post("/api/datum/calc", json={"module": "seals", "scope": "step", "traces": [seal], "step": 999})
    assert r.status_code == 422
    assert c.post("/api/datum/calc", json={"module": "x", "scope": "page", "traces": []}).status_code == 422
