"""0.7.13, audit CF-015 / 016 / 018 / 022: consistent edition label, a fast run that says what it did not run, an
example described as it is, and a value that could not be calculated never passing a check."""
import math

from compsuite.core.model import IMPLEMENTED_EDITION, Criteria, Project
from compsuite.core.workflow import run_project
from compsuite.examples import EXAMPLES, export_gas
from compsuite.standards.checklist import _item, edition_items


def test_default_edition_is_the_implemented_one_and_old_default_migrates():
    assert Criteria().edition.startswith(IMPLEMENTED_EDITION)
    assert Criteria(edition="API 617 8th ed. (2014) - criteria to be verified by user").edition == Criteria().edition
    assert edition_items(Criteria()) == []


def test_another_edition_asks_for_a_review():
    rows = edition_items(Criteria(edition="API 617 8th ed. (2014), contract edition"))
    assert rows and rows[0]["status"] == "review" and IMPLEMENTED_EDITION in rows[0]["note"]


def test_fast_run_lists_what_it_did_not_run():
    ck = run_project(Project(), "fast")["checklist"]
    assert ck["level"] == "fast" and len(ck["not_run"]) >= 4
    for name in ck["not_run"]:
        row = next(i for i in ck["items"] if i["check"] == name)
        assert row["status"] == "review" and row["value"] == "not run"


def test_export_gas_example_is_not_called_sweet():
    gas = export_gas().gas.components
    assert gas.get("H2S", 0) > 0
    s = EXAMPLES["export_gas"]["summary"].lower()
    assert "sweet" not in s and "h2s" in s


def test_nonfinite_value_is_never_a_pass():
    for v in ("nan %", "inf um", "-inf", math.nan):
        r = _item("X", "check", "<= 1", v, True, "-", "-")
        assert r["status"] == "review" and r["value"] == "not calculated"
    assert _item("X", "check", "<= 1", "Infinite life", True, "-", "-")["status"] == "pass"
