"""0.7.13, audit CF-005: a not-feasible operating point always fails the checklist, even
when a speed and a surge margin could be computed; those values are only diagnostics."""
import pytest

from compsuite.core.model import Project
from compsuite.core.workflow import run_project
from compsuite.standards.checklist import build_checklist


@pytest.fixture(scope="module")
def run():
    p = Project()
    return p, run_project(p, "fast")


def _rows(ck, case):
    return [i for i in ck["items"] if i["category"] == "Aerodynamics" and case in i["check"]]


def test_feasible_points_have_a_passing_reachability_row(run):
    _, res = run
    for op in res["operating_points"]:
        rows = [i for i in res["checklist"]["items"] if i["check"] == f"Operating point - {op['case']}"]
        assert len(rows) == 1 and rows[0]["status"] == "pass"


@pytest.mark.parametrize("reason", ["stage", "stonewall", "pressure", "surge", None])
def test_infeasible_point_with_speed_and_margin_fails(run, reason):
    p, res = run
    op = res["operating_points"][0]
    saved = dict(op)
    try:
        op.update(feasible=False, speed_frac=1.0, surge_margin=0.5, reasons=[reason] if reason else [], notes=["synthetic invalid stack"])
        ck = build_checklist(p, res)
        rows = _rows(ck, op["case"])
        reach = [i for i in rows if i["check"] == f"Operating point - {op['case']}"]
        assert reach and reach[0]["status"] == "fail" and reach[0]["value"].startswith("not reachable")
        assert not [i for i in rows if i["status"] in ("pass", "attention")], rows
    finally:
        op.clear(); op.update(saved)


def test_unreachable_without_speed_still_fails(run):
    p, res = run
    op = res["operating_points"][0]
    saved = dict(op)
    try:
        op.clear(); op.update(case=saved["case"], feasible=False, reasons=["pressure_unreachable"], notes=["x"])
        ck = build_checklist(p, res)
        rows = _rows(ck, saved["case"])
        assert [i["status"] for i in rows] == ["fail"]
    finally:
        op.clear(); op.update(saved)


def test_operating_point_reports_reasons():
    from compsuite.core.model import OperatingCase
    p = Project()
    p.cases.append(p.cases[0].model_copy(update={"name": "Too big", "flow_value": p.cases[0].flow_value * 2.5, "is_design": False}))
    res = run_project(p, "fast")
    op = next(o for o in res["operating_points"] if o["case"] == "Too big")
    assert not op["feasible"] and op["reasons"]
    row = next(i for i in res["checklist"]["items"] if i["check"] == "Operating point - Too big")
    assert row["status"] == "fail"
