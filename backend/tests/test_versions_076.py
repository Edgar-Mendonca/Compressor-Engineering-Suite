"""0.7.6: versions compare as numbers - the series goes 0.7.9, 0.7.10, 0.7.11 (a string comparison puts 0.7.10 before 0.7.9)."""

import pytest

from compsuite.api import appinfo
from compsuite.core.versions import newer, newest_first, vkey


def test_numeric_order():
    seq = ["0.6.7", "0.7.1", "0.7.2", "0.7.9", "0.7.10-rc1", "0.7.10", "v0.7.11", "0.8.0", "1.0"]
    assert sorted(reversed(seq), key=vkey) == seq
    assert "0.7.10" < "0.7.9"                     # what a string comparison does
    assert newer("0.7.10", "0.7.9") and newer("v0.7.10", "0.7.9") and not newer("0.7.9", "0.7.10")
    assert newer("0.7.10", "0.7.10-rc2") and newer("0.7.10-rc10", "0.7.10-rc9")
    assert not newer("0.7.10", "0.7.10") and vkey("1.0") == vkey("1.0.0")
    assert newest_first([{"version": "0.7.9"}, {"version": "0.7.10"}, {"version": "0.7.1"}], key=lambda x: x["version"])[0]["version"] == "0.7.10"


def test_changelog_newest_first():
    cl = appinfo.changelog()
    assert cl and [c["version"] for c in cl] == [c["version"] for c in newest_first(cl, key=lambda c: c["version"])]


@pytest.mark.parametrize("current,latest,available", [("0.7.9", "v0.7.10", True), ("0.7.10", "v0.7.9", False),
                                                       ("0.7.10", "v0.7.10", False), ("0.7.10", "v0.7.11", True)])
def test_update_check_compares_numbers(monkeypatch, current, latest, available):
    monkeypatch.setattr(appinfo, "__version__", current)
    monkeypatch.setattr(appinfo, "_get_json", lambda url: {"tag_name": latest, "assets": []})
    appinfo._last_check.clear()
    r = appinfo.check_update(force=True)
    assert r["available"] is available and r["latest"] == latest.lstrip("v")
    appinfo._last_check.clear()
