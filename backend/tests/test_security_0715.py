"""0.7.15, audit CF-014 / CF-024 / CF-038 / CF-039: the local API answers its own window only, the updater installs only
an installer whose SHA-256 matches the release, the PDF printer is tested for real before it is offered, and the
printout page runs no script and loads nothing from elsewhere."""
import hashlib
import io
import os
import stat
import sys

import pytest
from fastapi.testclient import TestClient

from compsuite import GITHUB_REPO
from compsuite.api import appinfo, printing
from compsuite.api.app import app

c = TestClient(app)


# ------------------------------------------------------------------ CF-014
@pytest.mark.parametrize("headers", [
    {"Origin": "https://unrelated.example"},
    {"Origin": "null"},
    {"Host": "evil.example.com"},                       # DNS rebinding: a site name that resolves to this computer
    {"Sec-Fetch-Site": "cross-site"},
])
def test_other_sites_are_refused(headers):
    r = c.get("/api/projects", headers=headers)
    assert r.status_code == 403 and r.headers.get("access-control-allow-origin") is None


def test_destructive_preflight_from_another_site_is_refused():
    r = c.options("/api/projects/1", headers={"Origin": "https://unrelated.example", "Access-Control-Request-Method": "DELETE"})
    assert r.status_code == 403


@pytest.mark.parametrize("origin", [None, "http://127.0.0.1:8765", "http://localhost:5173", "http://[::1]:8000"])
def test_the_app_window_and_dev_server_work(origin):
    r = c.get("/api/projects", headers={"Origin": origin} if origin else {})
    assert r.status_code == 200
    if origin:
        assert r.headers.get("access-control-allow-origin") == origin


def test_a_served_address_can_be_allowed(monkeypatch):
    monkeypatch.setenv("COMPSUITE_ALLOWED_HOSTS", "cf.lan")
    assert c.get("/api/projects", headers={"Host": "cf.lan:8000", "Origin": "http://cf.lan:8000"}).status_code == 200


# ------------------------------------------------------------------ CF-024
URL = f"https://github.com/{GITHUB_REPO}/releases/download/v9.9.9/CentriForge-Setup-9.9.9.exe"
BODY = b"MZ fake installer " * 1000


class _Resp(io.BytesIO):
    headers = {"Content-Length": str(len(BODY))}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _serve(monkeypatch, sha_file=None):
    def fake_open(url, timeout=0, method="GET"):
        if url.endswith(".sha256"):
            if sha_file is None:
                raise OSError("404")
            return _Resp(sha_file.encode())
        return _Resp(BODY)
    monkeypatch.setattr(appinfo, "_open", fake_open)


def test_matching_digest_is_installed(monkeypatch):
    _serve(monkeypatch)
    p = appinfo._download_verified({"browser_download_url": URL, "digest": "sha256:" + hashlib.sha256(BODY).hexdigest(), "size": len(BODY)})
    assert p.read_bytes() == BODY and p.parent.name.startswith("CentriForge-update-")


def test_checksum_file_is_used_when_the_api_gave_none(monkeypatch):
    _serve(monkeypatch, hashlib.sha256(BODY).hexdigest() + "  CentriForge-Setup-9.9.9.exe\n")
    assert appinfo._download_verified({"browser_download_url": URL}).exists()


def test_tampered_download_is_refused_and_removed(monkeypatch):
    _serve(monkeypatch)
    with pytest.raises(ValueError, match="does not match"):
        appinfo._download_verified({"browser_download_url": URL, "digest": "sha256:" + "0" * 64})


def test_no_checksum_means_no_install(monkeypatch):
    _serve(monkeypatch, None)
    with pytest.raises(ValueError, match="no checksum"):
        appinfo._download_verified({"browser_download_url": URL})


def test_only_this_programs_releases(monkeypatch):
    _serve(monkeypatch)
    with pytest.raises(ValueError, match="not an installer"):
        appinfo._download_verified({"browser_download_url": "https://example.com/CentriForge-Setup.exe", "digest": "sha256:" + "0" * 64})


# ------------------------------------------------------------------ CF-038 / CF-039
@pytest.mark.skipif(sys.platform == "win32", reason="shell script stand-in for a broken browser")
def test_broken_browser_is_not_offered(monkeypatch, tmp_path):
    bad = tmp_path / "chromium"
    bad.write_text("#!/bin/sh\necho 'exec: /usr/lib/chromium/chromium: not found' >&2\nexit 127\n")
    bad.chmod(bad.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(printing, "_candidates", lambda: [str(bad)])
    printing._PROBED.clear()
    s = c.get("/api/print/status").json()
    assert s["pdf"] is False and s["problems"] and "not found" in s["problems"][0] and s["fallback"]
    r = c.post("/api/print/pdf", json={"html": "<!doctype html><p>x</p>"})
    assert r.status_code == 501


def test_printout_page_runs_no_script():
    printing._DOCS["t-csp"] = (0.0, "<p>x</p>")
    try:
        r = c.get("/api/print/doc/t-csp")
        csp = r.headers["content-security-policy"]
        assert "script-src 'none'" in csp and "connect-src 'none'" in csp and "default-src 'none'" in csp
    finally:
        printing._DOCS.pop("t-csp", None)
