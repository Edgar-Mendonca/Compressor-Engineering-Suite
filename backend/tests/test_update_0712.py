"""0.7.12: the update check falls back to the GitHub web page when the API refuses (rate limit, proxy) and says why
it failed when both routes fail."""

import socket
import urllib.error

from compsuite import __version__
from compsuite.api import appinfo


def _refuse(code):
    def f(*a, **k):
        raise urllib.error.HTTPError("https://api.github.com", code, "refused", {}, None)
    return f


def test_api_limit_falls_back_to_the_release_page(monkeypatch):
    monkeypatch.setattr(appinfo, "_get_json", _refuse(403))
    monkeypatch.setattr(appinfo, "_latest_from_web", lambda: "99.0.0")
    r = appinfo.check_update(force=True)
    assert r["available"] and r["latest"] == "99.0.0" and r["via"] == "web" and "error" not in r
    assert r["installer"].endswith("/releases/download/v99.0.0/CentriForge-Setup-99.0.0.exe")
    assert appinfo._last_check["asset"]["browser_download_url"] == r["installer"]


def test_both_routes_failing_says_why(monkeypatch):
    def offline(*a, **k):
        raise urllib.error.URLError(socket.gaierror(11001, "getaddrinfo failed"))
    monkeypatch.setattr(appinfo, "_get_json", offline)
    monkeypatch.setattr(appinfo, "_latest_from_web", offline)
    r = appinfo.check_update(force=True)
    assert r["kind"] == "offline" and "No internet" in r["error"] and r["current"] == __version__
    monkeypatch.setattr(appinfo, "_get_json", _refuse(403))
    r = appinfo.check_update(force=True)
    assert r["kind"] == "offline"     # the page failing too says more than the API limit


def test_reason_kinds():
    assert appinfo._reason(urllib.error.HTTPError("u", 429, "x", {}, None))[0] == "limited"
    assert appinfo._reason(urllib.error.HTTPError("u", 407, "x", {}, None))[0] == "blocked"
    assert appinfo._reason(urllib.error.URLError(TimeoutError("timed out")))[0] == "offline"
