"""Hand-off to the Datum apps (0.7.7): CentriForge writes a document in the app's own file format and asks the operating
system to open it. One-way copy (Datum family rule): nothing comes back, and the file is never fetched from a network.

Each app has its own writer module (plot.py, calc.py, schema.py, mesh.py). This module only places and opens the files."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from compsuite.core.paths import data_dir

APPS = {"plot": ("Datum Plot", ".dplot"), "calc": ("Datum Calc", ".dcalc"), "schema": ("Datum Schema", ".dschema"), "mesh": ("Datum Mesh", ".dmesh")}


def handoff_dir() -> Path:
    d = data_dir() / "Datum"
    d.mkdir(parents=True, exist_ok=True)
    return d


def safe_name(name: str, ext: str) -> str:
    """File name from a title: letters, digits, space, - and _ only, at most 80 characters, with the app's extension."""
    base = re.sub(r"[^A-Za-z0-9 _-]+", "_", name).strip(" _") or "CentriForge"
    return base[:80] + ext


def write_doc(app: str, name: str, content: str | bytes) -> Path:
    """Write the document into the hand-off folder (a new name when one exists) and return its path."""
    ext = APPS[app][1]
    p = handoff_dir() / safe_name(name, ext)
    i = 2
    while p.exists():
        p = p.with_name(f"{p.stem.rsplit(' (', 1)[0]} ({i}){ext}")
        i += 1
    p.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return p


def open_file(path: Path) -> bool:
    """Open the file with the app registered for its extension. False when that is not possible here (no desktop, tests,
    CENTRIFORGE_NO_LAUNCH set); the caller then reports the path so the user can open it."""
    if os.environ.get("CENTRIFORGE_NO_LAUNCH"):
        return False
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(path))  # type: ignore[attr-defined]  # noqa: S606 - opens with the registered Datum app
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])  # noqa: S603,S607
        elif os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
            subprocess.Popen(["xdg-open", str(path)])  # noqa: S603,S607
        else:
            return False
        return True
    except OSError:
        return False


def handoff(app: str, name: str, content: str | bytes) -> dict:
    """Write and open; the reply the UI shows: {app, path, opened}."""
    p = write_doc(app, name, content)
    return {"app": APPS[app][0], "path": str(p), "opened": open_file(p)}
