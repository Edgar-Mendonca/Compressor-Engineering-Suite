"""Impeller FEA on Datum Mesh (0.7.9).

GET  /api/datum/mesh               where datum-mesh-cli is, its version and capabilities, the download page
POST /api/datum/mesh {path}        File › Options: the path of datum-mesh-cli
POST /api/fea3d/mesh               start a Datum Mesh solve of one impeller (FEARequest): {job}
GET  /api/fea3d/mesh/{job}         its progress and, when done, the comparison with our solver
POST /api/fea3d/mesh/open          write the impeller's Datum Mesh models (.dmesh) and open them in Datum Mesh

The solve runs in a background thread (about a minute at Datum Mesh's largest mesh), one at a time; results are kept per
impeller, options and program, so a second look does not solve again."""

from __future__ import annotations

import hashlib
import json
import threading
import time
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from compsuite.core.paths import data_dir
from compsuite.datum import handoff, write_doc
from compsuite.datum import mesh as DM

router = APIRouter(tags=["datum"])
_JOBS: "OrderedDict[str, dict]" = OrderedDict()
_DONE: "OrderedDict[str, dict]" = OrderedDict()
_LOCK = threading.Lock()          # one Datum Mesh solve at a time (it uses every core)


class PathReq(BaseModel):
    path: str


@router.get("/api/datum/mesh")
def mesh_status() -> dict:
    return DM.status()


@router.post("/api/datum/mesh")
def mesh_set_path(req: PathReq) -> dict:
    if req.path.strip() and not Path(req.path.strip().strip('"')).is_file():
        raise HTTPException(422, f"No file at {req.path}")
    return DM.set_cli_path(req.path)


def _key(req, cli: str, version: str | None) -> str:
    from compsuite.core.trace import input_hash
    return hashlib.sha1(json.dumps([input_hash(req.project), req.casing, req.impeller, req.opts, cli, version], sort_keys=True,
                                   default=str).encode()).hexdigest()


def cached(req) -> bool:
    """True when this impeller and options were already solved by the installed Datum Mesh."""
    st = DM.status()
    return bool(st["available"]) and _key(req, st["path"], st.get("version")) in _DONE


def solve(req, progress=None, timeout: float = 900.0) -> dict:
    """Solve one impeller with Datum Mesh and compare with ours (blocking). The page calls it through a job; AI Link directly."""
    from compsuite.api.app import _fea
    from compsuite.structural import mesh_link as L
    st = DM.status()
    if not st["available"]:
        return {"available": False, "download": DM.DOWNLOAD, "error": st.get("error"),
                "message": "Datum Mesh is not installed (datum-mesh-cli not found): the results are CentriForge's own. Install Datum Mesh, "
                           "or give the path of datum-mesh-cli in File › Options."}
    cli = st["path"]
    key = _key(req, cli, st.get("version"))
    if key in _DONE:
        return _DONE[key]
    res, _ = _fea(req)
    work = data_dir() / "Datum" / "mesh-runs" / key[:12]
    with _LOCK:
        info = DM.probe(cli)
        out = L.impeller(res, cli, work, timeout, progress, native=bool(info.get("native_centrifugal")))
        if progress:
            progress(-1, -1, "rotating disc hand check")
        u = res["_units"]
        rb, rt = res["mesh"]["r_bore_mm"] / 1e3, res["mesh"]["r_tip_mm"] / 1e3
        disc = L.disc_check(u["E"], u["nu"], u["rho"], rb, rt, u["w"], cli, work / "disc", timeout=timeout)
    page = L.page_result(res, out, disc, {**info, "found_in": st.get("found_in")})
    from compsuite.core.trace import jsonable
    page = jsonable(page)
    _DONE[key] = page
    while len(_DONE) > 20:
        _DONE.popitem(last=False)
    return page


def _run(job: str, req) -> None:
    j = _JOBS[job]

    def progress(step: int, steps: int, msg: str) -> None:
        if step >= 0:
            j.update(step=step, steps=steps)
        j["message"] = msg

    try:
        j["result"] = solve(req, progress)
        j["state"] = "done"
    except Exception as exc:  # noqa: BLE001 - the page shows Datum Mesh's own message
        j.update(state="error", error=str(exc))
    j["elapsed"] = time.time() - j["t0"]


@router.post("/api/fea3d/mesh")
def mesh_start(req: dict[str, Any]) -> dict:
    from compsuite.api.app import FEARequest
    r = FEARequest.model_validate(req)
    job = uuid.uuid4().hex[:12]
    _JOBS[job] = {"state": "running", "step": 0, "steps": 0, "message": "building the Datum Mesh models", "t0": time.time()}
    while len(_JOBS) > 20:
        _JOBS.popitem(last=False)
    threading.Thread(target=_run, args=(job, r), daemon=True).start()
    return {"job": job}


@router.get("/api/fea3d/mesh/{job}")
def mesh_job(job: str) -> dict:
    j = _JOBS.get(job)
    if j is None:
        raise HTTPException(404, "No such Datum Mesh job")
    return {**{k: v for k, v in j.items() if k != "t0"}, "elapsed": j.get("elapsed") or time.time() - j["t0"]}


@router.post("/api/fea3d/mesh/open")
def mesh_open(req: dict[str, Any]) -> dict:
    """Write the impeller's Datum Mesh models into the hand-off folder and open the main one (part C: the uniform part of
    the centrifugal load, the shrink fit and the gas pressure); parts X and Y are written beside it."""
    from compsuite.api.app import FEARequest, _fea
    from compsuite.structural import mesh_link as L
    r = FEARequest.model_validate(req)
    res, _ = _fea(r)
    info = DM.status()
    out = L.impeller(res, None, Path("."), native=bool(info.get("native_centrifugal")))
    b = out["_build"]
    base = f"{r.project.name or 'CentriForge'} - impeller {res['impeller']}"
    files = [str(write_doc("mesh", f"{base} - part {k.upper()}", DM.dumps(b["models"][k]))) for k in ("x", "y") if k in b["models"]]
    main = handoff("mesh", base + ("" if b["native"] else " - part C"), DM.dumps(b["models"]["c"]))
    return {**main, "files": files + [main["path"]], "installed": info["available"], "download": DM.DOWNLOAD,
            "model": out["model"], "note": b["models"]["c"]["notes"]}
