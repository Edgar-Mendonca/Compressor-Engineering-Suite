"""File › Print (0.7.3): Save as PDF without the system print dialog.

The window lays out the printout itself (print preview: fixed-size sheets with the title block, the check summary, the
results and the calculation steps) and posts the finished, paginated HTML here. The server hands it to a headless
Chromium-based browser that is already on the machine - Microsoft Edge on Windows (always installed with Windows 10/11),
else Chrome or Chromium - and returns that browser's PDF of it. The browser loads the page from this server
(GET /api/print/doc/<token>), so the app's fonts (IBM Plex, KaTeX) come with it and the PDF matches the preview sheet
for sheet. No new Python dependency and nothing to bundle in the installer: matplotlib (the other PDF writer in the
dependencies) cannot lay out HTML, and the existing PDF routes are fixed report layouts.

The browser is found in this order: the CENTRIFORGE_BROWSER environment variable, Edge, Chrome, Chromium (standard
install folders and PATH), a Playwright browser (PLAYWRIGHT_BROWSERS_PATH). Without one the route answers 501 and the
window offers its Print button (system dialog, which can also print to PDF).
"""

from __future__ import annotations

import glob
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/print", tags=["print"])

_DOCS: dict[str, tuple[float, str]] = {}          # token -> (time, html), for the browser to load once
_LOCK = threading.Lock()
TIMEOUT_S = 120.0
MAX_HTML = 60_000_000


def _candidates() -> list[str]:
    out: list[str] = []
    env = os.environ.get("CENTRIFORGE_BROWSER")
    if env:
        out.append(env)
    if sys.platform == "win32":
        for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
            if base:
                out += [os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                        os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"),
                        os.path.join(base, "Chromium", "Application", "chrome.exe")]
    elif sys.platform == "darwin":
        out += ["/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Chromium.app/Contents/MacOS/Chromium"]
    for name in ("msedge", "microsoft-edge", "google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"):
        w = shutil.which(name)
        if w:
            out.append(w)
    pw = os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or str(Path.home() / ".cache" / "ms-playwright")
    for pat in ("chromium-*/chrome-linux*/chrome", "chromium-*/chrome-win*/chrome.exe", "chromium-*/chrome-mac*/Chromium.app/Contents/MacOS/Chromium"):
        out += sorted(glob.glob(os.path.join(pw, pat)), reverse=True)
    return out


def find_browser() -> Optional[str]:
    """Path of a Chromium-based browser that can print to PDF, or None."""
    for c in _candidates():
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def html_to_pdf(url: str, browser: str, timeout: float = TIMEOUT_S) -> bytes:
    """Print the page at `url` to PDF with a headless browser (page size and margins from the page's CSS @page)."""
    with tempfile.TemporaryDirectory(prefix="cfprint-") as d:
        out = Path(d) / "out.pdf"
        args = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
                "--hide-scrollbars", "--mute-audio", "--disable-component-update", "--disable-background-networking", "--disable-sync", "--no-pdf-header-footer", "--print-to-pdf-no-header",
                "--run-all-compositor-stages-before-draw", "--virtual-time-budget=15000",
                f"--user-data-dir={Path(d) / 'profile'}", f"--print-to-pdf={out}", url]
        if sys.platform.startswith("linux"):
            # Chromium's sandbox fails as root and under AppArmor user-namespace limits (containers, Ubuntu 24 CI);
            # the page printed is our own local printout, never a web page
            args.insert(1, "--no-sandbox")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            run = subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=timeout, creationflags=flags, check=False)
        except subprocess.TimeoutExpired as exc:
            raise HTTPException(504, "The PDF printer did not finish in time") from exc
        data = out.read_bytes() if out.exists() else b""
    if not data.startswith(b"%PDF"):
        tail = run.stderr.decode("utf-8", "replace").strip().splitlines()[-3:] if run.stderr else []
        raise HTTPException(500, "The browser did not write a PDF" + (": " + " | ".join(tail) if tail else ""))
    return data


class PdfRequest(BaseModel):
    html: str = Field(..., description="The paginated printout: a whole HTML document")
    name: str = Field("CentriForge_print", description="File name without .pdf")


@router.get("/status")
def status():
    b = find_browser()
    return JSONResponse({"pdf": b is not None, "browser": Path(b).name if b else None})


@router.get("/doc/{token}", include_in_schema=False)
def doc(token: str):
    with _LOCK:
        item = _DOCS.get(token)
    if not item:
        raise HTTPException(404, "No such printout")
    return HTMLResponse(item[1], headers={"Cache-Control": "no-store"})


@router.post("/pdf")
def pdf(req: PdfRequest, request: Request):
    if len(req.html) > MAX_HTML:
        raise HTTPException(413, "The printout is too large")
    browser = find_browser()
    if not browser:
        raise HTTPException(501, "Save as PDF needs Microsoft Edge, Chrome or Chromium on this computer. Use Print and choose a PDF printer.")
    token = secrets.token_urlsafe(18)
    now = time.time()
    with _LOCK:
        for k in [k for k, (t, _) in _DOCS.items() if now - t > 2 * TIMEOUT_S]:
            _DOCS.pop(k, None)
        _DOCS[token] = (now, req.html)
    base = str(request.base_url).rstrip("/")
    host = request.url.hostname or "127.0.0.1"
    if host in ("localhost", "0.0.0.0", "::"):
        base = base.replace(host, "127.0.0.1", 1)
    try:
        data = html_to_pdf(f"{base}/api/print/doc/{token}", browser)
    finally:
        with _LOCK:
            _DOCS.pop(token, None)
    safe = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in req.name)[:120] or "CentriForge_print"
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{safe}.pdf"'})
