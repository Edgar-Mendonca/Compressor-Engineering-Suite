"""Crash recovery (0.7.2): the window keeps a copy of every open document with unsaved changes in the app data folder,
<data>/recovery/<session>/<document>.json. A session is one window (page load). Its folder is removed when the window
closes cleanly; a folder left behind by a session that is no longer alive (the app or its engine stopped) is offered
back on the next start ("Restore N unsaved projects").

A session counts as alive while this server process has heard from it in the last ALIVE_S seconds; sessions of an
earlier server process (a crash, a restarted engine, a closed app) are not alive.
"""

from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from compsuite.core.paths import data_dir

router = APIRouter(prefix="/api/recovery", tags=["recovery"])
ALIVE_S = 150.0                                  # 2.5 × the window's 60 s autosave interval
_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SEEN: dict[str, float] = {}                     # session -> last time this process heard from it


def _root() -> Path:
    d = data_dir() / "recovery"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _ok(*ids: str) -> None:
    for i in ids:
        if not _ID.match(i or ""):
            raise HTTPException(400, f"Not a valid id: {i!r}")


def _alive(session: str) -> bool:
    return time.time() - _SEEN.get(session, -1e9) < ALIVE_S


def _touch(session: str) -> None:
    _SEEN[session] = time.time()


class RecoveryDoc(BaseModel):
    name: str = ""
    path: Optional[str] = None
    project: dict[str, Any]


class DiscardReq(BaseModel):
    sessions: list[str] = []


@router.post("/{session}/alive")
def alive(session: str):
    """Heartbeat of an open window."""
    _ok(session)
    _touch(session)
    return {"ok": True}


@router.put("/{session}/{doc}")
def keep(session: str, doc: str, req: RecoveryDoc):
    """Write (or replace) the recovery copy of one open document."""
    _ok(session, doc)
    _touch(session)
    d = _root() / session
    d.mkdir(exist_ok=True)
    tmp = d / f"{doc}.tmp"
    tmp.write_text(json.dumps({"saved": time.time(), "name": req.name or req.project.get("name", ""), "path": req.path,
                               "project": req.project}), encoding="utf-8")
    tmp.replace(d / f"{doc}.json")
    return {"ok": True}


@router.delete("/{session}/{doc}")
def drop(session: str, doc: str):
    """The document was saved or closed: its copy is no longer needed."""
    _ok(session, doc)
    _touch(session)
    (_root() / session / f"{doc}.json").unlink(missing_ok=True)
    return {"ok": True}


@router.post("/{session}/clear")
def clear(session: str):
    """Clean shutdown of a window (sent as a beacon when the page closes): remove all its copies."""
    _ok(session)
    shutil.rmtree(_root() / session, ignore_errors=True)
    _SEEN.pop(session, None)
    return {"ok": True}


def _orphans(session: str | None) -> list[Path]:
    return [d for d in sorted(_root().iterdir()) if d.is_dir() and _ID.match(d.name) and d.name != session and not _alive(d.name)]


@router.get("")
def offered(session: Optional[str] = None):
    """Unsaved documents left by sessions that did not close cleanly (newest first). `session` is the asking window."""
    if session:
        _ok(session)
        _touch(session)
    out = []
    for d in _orphans(session):
        for f in d.glob("*.json"):
            try:
                x = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(x, dict) and isinstance(x.get("project"), dict):
                out.append({"session": d.name, "doc": f.stem, "name": x.get("name") or x["project"].get("name", ""), "path": x.get("path"),
                            "saved": x.get("saved"), "project": x["project"]})
        if not any(d.iterdir()):
            shutil.rmtree(d, ignore_errors=True)     # an empty folder of a closed session
    return {"items": sorted(out, key=lambda x: -(x["saved"] or 0))}


@router.post("/discard")
def discard(req: DiscardReq):
    """Remove the copies of sessions that are no longer alive (after Restore or Discard); live sessions are kept."""
    _ok(*req.sessions)
    gone = []
    for s in req.sessions:
        if not _alive(s):
            shutil.rmtree(_root() / s, ignore_errors=True)
            gone.append(s)
    return {"removed": gone}
