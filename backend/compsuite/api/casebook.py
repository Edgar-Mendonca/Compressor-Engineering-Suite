"""Datasheet import and case book endpoints. Files are read on this PC and kept in memory only."""

from __future__ import annotations

import base64
import hashlib
import time
from collections import OrderedDict
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from compsuite.casebook import templates
from compsuite.casebook.convert import apply
from compsuite.casebook.extract import FIELDS, extract
from compsuite.casebook.tokens import read, render_png
from compsuite.core.model import Project

router = APIRouter(prefix="/api/casebook", tags=["casebook"])
_CACHE: "OrderedDict[str, dict]" = OrderedDict()   # last few imports: file bytes and parsed pages


class ImportReq(BaseModel):
    filename: str
    data_b64: Optional[str] = None
    import_id: Optional[str] = None     # re-read a file already sent (after mapping a row)
    client: Optional[str] = None


def _run(entry: dict, client: str | None) -> dict:
    r = extract(entry["pages"], templates.labels(client))
    r.book.source = {"file": entry["name"], "client": client or "", "imported": time.strftime("%Y-%m-%d %H:%M")}
    return {"import_id": entry["id"], "book": r.book.model_dump(), "findings": r.findings, "unused": r.unused, "missing": r.missing,
            "checks": r.checks, "pages": r.pages, "construction": r.construction, "kind": entry["pages"][0].kind if entry["pages"] else "pdf",
            "sheets": [{"index": p.index, "name": p.name, "cells": [[t.text, t.x0, t.top] for ln in p.lines for t in ln]} for p in entry["pages"]]
            if entry["pages"] and entry["pages"][0].kind == "excel" else None}


@router.post("/import")
def import_datasheet(req: ImportReq) -> dict:
    if req.import_id:
        entry = _CACHE.get(req.import_id)
        if not entry:
            raise HTTPException(404, "The file is no longer in memory; open it again")
    else:
        if not req.data_b64:
            raise HTTPException(422, "No file")
        data = base64.b64decode(req.data_b64)
        if len(data) > 60e6:
            raise HTTPException(413, "File over 60 MB")
        try:
            pages = read(data, req.filename)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        iid = hashlib.sha1(data).hexdigest()[:16]
        entry = {"id": iid, "name": req.filename, "data": data, "pages": pages}
        _CACHE[iid] = entry
        while len(_CACHE) > 4:
            _CACHE.popitem(last=False)
    return _run(entry, req.client)


@router.get("/page/{import_id}/{page}.png")
def page_png(import_id: str, page: int) -> Response:
    entry = _CACHE.get(import_id)
    if not entry or entry["pages"][0].kind != "pdf":
        raise HTTPException(404, "Not available")
    key = f"png{page}"
    if key not in entry:
        entry[key] = render_png(entry["data"], page)
    return Response(entry[key], media_type="image/png", headers={"Cache-Control": "max-age=3600"})


class LearnReq(BaseModel):
    client: str
    key: str
    field: str = ""


@router.post("/learn")
def learn(req: LearnReq) -> dict:
    if req.field and req.field not in FIELDS:
        raise HTTPException(422, f"Unknown field {req.field}")
    if not req.client.strip():
        raise HTTPException(422, "Name the client first")
    return templates.learn(req.client.strip(), req.key, req.field)


@router.get("/clients")
def clients() -> list:
    return templates.clients()


@router.get("/fields")
def fields() -> dict:
    return FIELDS


class ApplyReq(BaseModel):
    project: dict[str, Any]
    bundle: Optional[int] = None
    section: Optional[int] = None


@router.post("/apply")
def apply_book(req: ApplyReq) -> dict:
    try:
        p, notes = apply(Project.model_validate(req.project), req.bundle, req.section)
    except (ValueError, IndexError) as e:
        raise HTTPException(422, str(e)) from e
    return {"project": p.model_dump(mode="json"), "notes": notes}


class ConstructionReq(BaseModel):
    project: dict[str, Any]
    bundle: int = 0


@router.post("/construction")
def construction_rows(req: ConstructionReq) -> dict:
    """What the analysis does with each construction item of a bundle (vendor mode): the input it replaces, the value written
    there (materials mapped to the database) or why it is not used."""
    from compsuite.casebook.construction import construction_use
    p = Project.model_validate(req.project)
    if not 0 <= req.bundle < len(p.case_book.bundles):
        raise HTTPException(422, f"No bundle {req.bundle + 1} in the case book")
    return {"rows": construction_use(p, req.bundle), "mode": p.case_book.bundles[req.bundle].mode}


class RunAllReq(BaseModel):
    project: dict[str, Any]
    maps: bool = True


def _runall(project: dict, maps: bool = True) -> tuple[Project, dict]:
    from compsuite.casebook.runall import run_all
    from compsuite.core.trace import jsonable
    p = Project.model_validate(project)
    try:
        return p, jsonable(run_all(p, with_maps=maps))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@router.post("/runall")
def runall(req: RunAllReq) -> dict:
    """Every bundle x section x case, each with its own gas, on the machine sized for the section's design case."""
    return _runall(req.project, req.maps)[1]


class SheetReq(BaseModel):
    project: dict[str, Any]
    run: dict[str, Any]
    bundle: int = 0
    section: int = 0
    case: Optional[str] = None


@router.post("/datasheet")
def datasheet(req: SheetReq) -> dict:
    from compsuite.casebook.datasheet import build
    try:
        return build(Project.model_validate(req.project), req.run, req.bundle, req.section, req.case)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@router.post("/report/{fmt}")
def report(fmt: str, req: RunAllReq) -> Response:
    """Performance report of all cases: docx, pdf or xlsx (the cases are run again so the report matches the inputs)."""
    from compsuite.reporting import runall_report as R
    kinds = {"docx": (R.report_docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
             "pdf": (R.report_pdf, "application/pdf"), "xlsx": (R.report_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    if fmt not in kinds:
        raise HTTPException(404, "Use docx, pdf or xlsx")
    p, run = _runall(req.project, True)
    fn, mime = kinds[fmt]
    name = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in p.name)[:60] or "project"
    return Response(fn(p, run), media_type=mime, headers={"Content-Disposition": f'attachment; filename="{name}_performance_all_cases.{fmt}"'})
