"""0.7.2: project targets (surge-margin target, eye + interstage leakage limit, attention at 90 %), the seal results the Seals
page reads, and the Datum Plot chart look."""

from __future__ import annotations

import pytest

from compsuite.core.model import Project, ProjectTargets
from compsuite.examples import export_gas
from compsuite.standards.checklist import build_checklist


def test_targets_defaults_and_old_files():
    t = Project().targets
    assert (t.surge_margin_target_pct, t.leakage_limit_pct, t.attention_fraction) == (15.0, 5.0, 0.9)
    # a project file written before 0.7.2 has no "targets": it loads with the defaults
    old = Project().model_dump()
    old.pop("targets")
    p = Project.model_validate(old)
    assert p.targets == ProjectTargets()
    # edited values round-trip and silly ones are refused
    p2 = Project.model_validate({**old, "targets": {"surge_margin_target_pct": 12, "leakage_limit_pct": 3.5}})
    assert p2.targets.surge_margin_target_pct == 12 and p2.targets.attention_fraction == 0.9
    with pytest.raises(ValueError):
        Project.model_validate({**old, "targets": {"attention_fraction": 1.5}})


@pytest.fixture(scope="module")
def ran():
    from compsuite.core.workflow import run_project
    p = export_gas()
    return p, run_project(p, "quick")


def test_seal_results_for_the_seals_page(ran):
    _, res = ran
    s = res["casings"][0]["seals"]
    lab = s["labyrinths"][0]
    for k in ("eye_p_up_bara", "eye_p_down_bara", "interstage_p_up_bara", "interstage_p_down_bara", "gas_temperature_c",
              "interstage_leakage_pct", "teeth", "pitch_mm"):
        assert k in lab
    assert lab["eye_p_up_bara"] > lab["eye_p_down_bara"]
    lk = s["leakage"]
    m = lk["mass_flow_kg_s"]
    # 0.7.4: the last impeller has no interstage seal (it faces the balance piston): its interstage values are None
    assert s["labyrinths"][-1]["interstage_leakage_kg_s"] is None and s["labyrinths"][-1]["back_seal"] == "balance piston"
    total = sum(x["eye_leakage_kg_s"] + (x["interstage_leakage_kg_s"] or 0) for x in s["labyrinths"])
    assert lk["eye_interstage_kg_s"] == pytest.approx(total)
    assert lk["total_pct"] == pytest.approx(100 * total / m)
    per = [x["eye_leakage_pct"] + (x["interstage_leakage_pct"] or 0) for x in s["labyrinths"]]
    assert lk["eye_interstage_pct"] == pytest.approx(max(per)) and lk["stage_pct"] == pytest.approx(per)
    assert lk["limit_pct"] == 5.0
    bp = s["balance_piston"]
    assert bp["p_up_bara"] > bp["p_down_bara"] and bp["teeth"] == 20
    # the 0.7.1 clearance table is there for the page too
    assert any(r["location"].startswith("Eye labyrinth") for r in res["geometry"]["clearances"])


def _status(pct: float, limit: float, att: float) -> str:
    return "fail" if pct > limit else "attention" if pct >= att * limit else "pass"


def test_leakage_status_follows_the_limit_and_the_90_percent_rule(ran):
    p, res = ran
    lk = res["casings"][0]["seals"]["leakage"]
    assert lk["status"] == _status(lk["eye_interstage_pct"], 5.0, 0.9)
    items = [i for i in build_checklist(p, res)["items"] if i["check"].startswith("Eye + interstage leakage")]
    assert len(items) == len(res["casings"]) and items[0]["module"] == "seals.leakage"
    assert items[0]["status"] == lk["status"]


def test_surge_target_check(ran):
    p, res = ran
    items = [i for i in build_checklist(p, res)["items"] if i["check"].startswith("Surge margin vs project target")]
    ops = [o for o in res["operating_points"] if o.get("surge_margin") is not None]
    assert len(items) == len(ops)
    for i, o in zip(items, ops):
        assert i["module"] == "aero.targets"
        assert i["status"] == ("pass" if o["surge_margin"] >= 0.15 else "attention")
    # a stricter target turns every case into attention, never into a fail (the acceptance limit is a separate check)
    strict = p.model_copy(update={"targets": ProjectTargets(surge_margin_target_pct=59)})
    assert {i["status"] for i in build_checklist(strict, res)["items"] if i["check"].startswith("Surge margin vs project target")} == {"attention"}


def test_datum_chart_look():
    from compsuite.reporting.prism import render
    spec = {"data": [{"x": [1, 2, 3], "y": [3, 1, 2], "name": "Head", "mode": "lines+markers"}],
            "layout": {"xaxis": {"title": "Actual inlet flow Q₁ [m³/h]"}, "yaxis": {"title": "Head [kJ/kg]"}}}
    r = render(spec, {"look": "datum", "legend": "none"})
    assert r["meta"]["series"][0]["color"] == "#0072B2"        # Okabe-Ito blue
    assert "m³/h" in r["content"] and "kJ/kg" in r["content"]   # units kept as written, never upper-cased
    plain = render(spec)
    assert plain["meta"]["series"][0]["color"] == "#0B5CAD"
