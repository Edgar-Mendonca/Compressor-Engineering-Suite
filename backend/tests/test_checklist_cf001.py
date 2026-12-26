"""0.7.13, audit CF-001: every failure found by the detailed lateral evaluation
(each bearing case x unbalance distribution) must be a fail row of the checklist,
so the verification summary can never be greener than the module itself."""
import pytest

from compsuite.core.model import Project
from compsuite.core.workflow import run_project
from compsuite.examples import EXAMPLES


def _module_failures(res):
    out = []
    for cas in res["casings"]:
        for bc in cas["lateral"].get("bearing_cases") or []:
            for u in bc.get("unbalance") or []:
                out += [("crit", bc["label"], u["label"], c["location"], round(c["speed_rpm"])) for c in u["criticals"] if not c["pass"]]
                out += [("clr", bc["label"], u["label"], s["label"]) for s in u["clearance"] if not s["qualified"]]
    return out


def _check(res):
    fails = [i for i in res["checklist"]["items"] if i["status"] == "fail" and i["category"] == "Lateral rotordynamics"]
    found = _module_failures(res)
    for f in found:
        if f[0] == "crit":
            hit = [i for i in fails if f[1] in i["check"] and f"{f[2]} unbalance" in i["check"]
                   and f"{f[3]} critical {f[4]:.0f} rpm" in i["check"]]
        else:
            hit = [i for i in fails if f[1] in i["check"] and f"{f[2]} unbalance" in i["check"] and i["check"].endswith(f[3])]
        assert hit, f"module failure missing from the checklist: {f}"
    # every bearing case that the module calls failed has at least one fail row
    for cas in res["casings"]:
        for bc in cas["lateral"].get("bearing_cases") or []:
            if not bc["pass"]:
                assert any(bc["label"] in i["check"] for i in fails), bc["label"]
    assert res["checklist"]["counts"]["fail"] >= len(found) and (not found or res["checklist"]["counts"]["fail"] > 0)
    return found


@pytest.fixture(scope="module")
def default_full():
    return run_project(Project(), "full")


def test_default_project_detailed_failures_are_in_checklist(default_full):
    found = _check(default_full)
    assert found, "the default project has max-clearance separation failures in the detailed evaluation"


def test_sour_template_detailed_failures_are_in_checklist():
    _check(run_project(EXAMPLES["sour_reinjection"]["build"](), "full"))


def test_rows_for_every_bearing_case_and_distribution(default_full):
    items = default_full["checklist"]["items"]
    for cas in default_full["casings"]:
        for bc in cas["lateral"]["bearing_cases"]:
            for u in bc["unbalance"]:
                if u["criticals"]:
                    assert any(f"{bc['label']}, {u['label']} unbalance" in i["check"] and i["check"].startswith("Separation margin")
                               for i in items), (bc["label"], u["label"])


def test_fast_run_says_detailed_lateral_not_run():
    res = run_project(Project(), "fast")
    _check(res)
    rows = [i for i in res["checklist"]["items"] if i["check"].startswith("Detailed lateral evaluation")]
    assert rows and all(i["status"] == "review" and i["value"] == "not run" for i in rows)
