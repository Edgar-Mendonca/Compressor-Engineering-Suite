"""Application info and one-click updates from GitHub Releases.

The installed (frozen) Windows app downloads the release's Setup.exe and
runs it silently; the installer replaces the program files and starts the
new version. User projects live outside the install folder. When running
from source, the check still reports new releases and links to them.
"""

from __future__ import annotations

import json
import os
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse

from compsuite import APP_NAME, GITHUB_REPO, RELEASE_DATE, __version__
from compsuite.core.paths import FROZEN, data_dir, database_path
from compsuite.core.versions import newer, newest_first, vkey

router = APIRouter(prefix="/api/app")
REPO = os.environ.get("CENTRIFORGE_REPO", GITHUB_REPO)
_state: dict = {"phase": "idle", "progress": 0.0, "message": ""}
_last_check: dict = {}


def _vtuple(v: str) -> tuple:
    """Numeric sort key of a version (core.versions.vkey): 0.7.10 > 0.7.9."""
    return vkey(v)


def changelog() -> list[dict]:
    """Sections of CHANGELOG.md as [{version, date, items}], newest first."""
    path = Path(__file__).resolve().parents[1] / "data" / "CHANGELOG.md"
    out: list[dict] = []
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^## \[?v?([\d.]+)\]?\s*(?:[-–]\s*(.+))?", line)
        if m:
            out.append({"version": m.group(1), "date": (m.group(2) or "").strip(), "items": []})
        elif out and line.strip().startswith(("-", "*")):
            out[-1]["items"].append(line.strip()[1:].strip())
    return newest_first(out, key=lambda x: x["version"])     # newest first by number, whatever the order in the file


@router.get("/info")
def info():
    return {"name": APP_NAME, "version": __version__, "release_date": RELEASE_DATE, "repo": REPO,
            "installed": FROZEN, "platform": sys.platform, "data_dir": str(data_dir()),
            "database": str(database_path()), "changelog": changelog()}


def _ssl_context():
    """System trust store (the Windows certificate store when installed) plus certifi's bundle when available, so the
    check works behind company networks that add their own root certificate and on machines with a stale store."""
    ctx = ssl.create_default_context()
    try:
        import certifi
        ctx.load_verify_locations(certifi.where())
    except Exception:
        pass
    return ctx


def _open(url: str, timeout: float, method: str = "GET", accept: str | None = None):
    headers = {"User-Agent": APP_NAME}
    if accept:
        headers["Accept"] = accept
    req = urllib.request.Request(url, headers=headers, method=method)
    return urllib.request.urlopen(req, timeout=timeout, context=_ssl_context())


def _get_json(url: str) -> dict:
    with _open(url, 10, accept="application/vnd.github+json") as r:
        return json.load(r)


def _reason(exc: Exception) -> tuple[str, str]:
    """(kind, plain reason) of a failed check; kind is offline, limited, blocked or error."""
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code in (403, 429):
            return "limited", f"GitHub is limiting update checks from this network (HTTP {exc.code}); try again later"
        if exc.code == 407:
            return "blocked", "The network proxy asks for a sign-in (HTTP 407)"
        return "error", f"GitHub answered HTTP {exc.code}"
    inner = getattr(exc, "reason", exc)
    if isinstance(inner, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in str(inner):
        return "blocked", "The secure connection to GitHub was not trusted (a firewall or proxy may inspect HTTPS)"
    if isinstance(inner, socket.gaierror):
        return "offline", "No internet connection (GitHub could not be found)"
    if isinstance(inner, (TimeoutError, socket.timeout)) or "timed out" in str(inner).lower():
        return "offline", "GitHub did not answer in time"
    if isinstance(inner, (ConnectionRefusedError, ConnectionResetError)):
        return "blocked", "The connection to GitHub was refused or reset (firewall or proxy)"
    return "error", f"Could not reach GitHub: {inner}"


def _latest_from_web() -> str:
    """Latest version from github.com/<repo>/releases/latest, which redirects to .../tag/vX.Y.Z. The web page is not
    rate limited like the API, so it is the fallback when the API refuses or fails."""
    with _open(f"https://github.com/{REPO}/releases/latest", 15, method="HEAD") as r:
        final = r.geturl()
    m = re.search(r"/tag/v?([\w.\-]+)$", final)
    if not m:
        raise ValueError(f"no release tag in {final}")
    return m.group(1)


@router.get("/update")
def check_update(force: bool = False):
    c = _last_check.get("resp")
    if c and not force and time.time() - c["checked"] < 600:   # the launcher re-opens often; GitHub once per 10 min
        return c
    try:
        rel = _get_json(f"https://api.github.com/repos/{REPO}/releases/latest")
    except Exception as exc:  # offline, rate-limited, proxy, certificate, no release yet
        if isinstance(exc, urllib.error.HTTPError) and exc.code == 404:  # repository has no published release yet
            return {"available": False, "current": __version__, "latest": None, "checked": time.time()}
        kind, why = _reason(exc)
        try:
            latest = _latest_from_web()
        except Exception as exc2:
            if kind == "limited":   # the API only refused; the page failing says more about the network
                kind, why = _reason(exc2)
            return {"available": False, "current": __version__, "error": why, "kind": kind, "checked": time.time()}
        tag = f"v{latest}"
        installer = f"https://github.com/{REPO}/releases/download/{tag}/{APP_NAME}-Setup-{latest}.exe"
        _last_check.update(rel=None, asset={"browser_download_url": installer})
        _last_check["resp"] = {"available": newer(latest, __version__), "current": __version__, "latest": latest,
                               "url": f"https://github.com/{REPO}/releases/tag/{tag}", "installer": installer,
                               "size_mb": None, "can_install": FROZEN and sys.platform == "win32",
                               "checked": time.time(), "via": "web", "note": why}
        return _last_check["resp"]
    latest = rel.get("tag_name", "").lstrip("v")
    asset = next((a for a in rel.get("assets", []) if a["name"].lower().endswith(".exe")), None)
    _last_check.update(rel=rel, asset=asset)
    _last_check["resp"] = {"available": bool(latest) and newer(latest, __version__), "current": __version__,
            "latest": latest, "published": rel.get("published_at"), "notes": rel.get("body", ""),
            "url": rel.get("html_url"), "installer": asset["browser_download_url"] if asset else None,
            "size_mb": round(asset["size"] / 1e6, 1) if asset else None,
            "can_install": FROZEN and sys.platform == "win32" and asset is not None, "checked": time.time()}
    return _last_check["resp"]


_SHA = re.compile(r"^[0-9a-f]{64}$")


def _official_url(url: str) -> bool:
    """Only an installer of this program's own GitHub releases is downloaded."""
    return url.startswith(f"https://github.com/{REPO}/releases/download/") and url.lower().endswith(".exe")


def _expected_sha256(asset: dict) -> str | None:
    """0.7.13 (audit CF-024): the installer's SHA-256 from GitHub's asset digest, else from the <installer>.sha256 file the
    release workflow publishes next to it (the web fallback has no asset data). None = no checksum: do not install."""
    d = (asset.get("digest") or "").lower()
    if d.startswith("sha256:") and _SHA.match(d[7:]):
        return d[7:]
    try:
        with _open(asset["browser_download_url"] + ".sha256", 15) as r:
            v = r.read(200).decode("ascii", "replace").split()[0].lower()
        return v if _SHA.match(v) else None
    except Exception:  # noqa: BLE001 - no checksum file: the install is refused below
        return None


def _download_verified(asset: dict) -> Path:
    """Download the installer to a new private folder and check its SHA-256 (and size); raise if anything does not match."""
    import hashlib
    url = asset["browser_download_url"]
    if not _official_url(url):
        raise ValueError(f"not an installer of this program's releases: {url}")
    want = _expected_sha256(asset)
    if not want:
        raise ValueError("the release has no checksum to verify the installer against; download it from the releases page")
    folder = Path(tempfile.mkdtemp(prefix=f"{APP_NAME}-update-"))
    dest = folder / Path(url).name
    h = hashlib.sha256()
    with _open(url, 30) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while chunk := r.read(1 << 20):
            f.write(chunk)
            h.update(chunk)
            done += len(chunk)
            _state["progress"] = done / total if total else 0.0
    size = asset.get("size")
    if h.hexdigest() != want or (size and done != size):
        dest.unlink(missing_ok=True)
        raise ValueError("the downloaded installer does not match the release checksum; nothing was installed")
    return dest


def _download_and_install(asset: dict) -> None:
    try:
        _state.update(phase="downloading", progress=0.0, message="Downloading update")
        dest = _download_verified(asset)
        _state.update(phase="installing", progress=1.0, message="Checksum verified. Installing - CentriForge will restart")
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen([str(dest), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"],
                         creationflags=flags, close_fds=True)
        time.sleep(1.5)
        os._exit(0)  # release the program files so the installer can replace them
    except Exception as exc:
        _state.update(phase="error", message=f"Update failed: {exc}")


@router.post("/update")
def apply_update():
    if not (FROZEN and sys.platform == "win32"):
        raise HTTPException(400, "One-click install works in the installed Windows app. From source, download the new release.")
    if _state["phase"] in ("downloading", "installing"):
        return _state
    asset = _last_check.get("asset") or (check_update(True) and _last_check.get("asset"))
    if not asset:
        raise HTTPException(404, "No installer found in the latest release.")
    threading.Thread(target=_download_and_install, args=(asset,), daemon=True).start()
    _state.update(phase="downloading", progress=0.0, message="Starting download")
    return _state


@router.get("/update/status")
def update_status():
    return _state


@router.get("/diagnostics", response_class=PlainTextResponse)
def diagnostics() -> str:
    """Plain-text diagnostics for bug reports: versions, platform, data folder and the tail of the logs (no project data)."""
    import platform

    import numpy
    import scipy

    from compsuite import __version__
    from compsuite.core.paths import data_dir
    lines = [f"CentriForge {__version__}", f"Python {sys.version.split()[0]} on {platform.platform()}", f"numpy {numpy.__version__}, scipy {scipy.__version__}",
             f"frozen: {getattr(sys, 'frozen', False)}", f"data folder: {data_dir()}"]
    for name in ("centriforge.log", "server.log"):
        f = data_dir() / name
        if f.exists():
            tail = f.read_text(encoding="utf-8", errors="replace").splitlines()[-120:]
            lines += ["", f"--- {name} (last {len(tail)} lines) ---", *tail]
    return "\n".join(lines)


_DATA = Path(__file__).resolve().parent.parent / "data"


@router.get("/references")
def references() -> list:
    """All references the methods rest on, grouped by subject (shown once, on the home page)."""
    return json.loads((_DATA / "references.json").read_text(encoding="utf-8"))


@router.get("/theory")
def theory_index() -> list:
    """Theory handbook pages: id and title."""
    out = []
    for f in sorted((_DATA / "theory").glob("*.md")):
        first = f.read_text(encoding="utf-8").splitlines()[0]
        out.append({"id": f.stem, "title": first.lstrip("# ").strip()})
    return out


@router.get("/theory/{page}", response_class=PlainTextResponse)
def theory_page(page: str) -> str:
    f = _DATA / "theory" / f"{page}.md"
    if not re.fullmatch(r"[a-z0-9_]+", page) or not f.is_file():
        raise HTTPException(404, f"No theory page '{page}'")
    return f.read_text(encoding="utf-8")
