"""Open the compressor train in Datum Schema (0.7.7): writes a .dschema process flow diagram (datum/schema.py) into the hand-off
folder and opens it with the app registered for .dschema. One-way copy: nothing comes back."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from compsuite.core.model import Project
from compsuite.datum import handoff
from compsuite.datum.schema import build

router = APIRouter(prefix="/api/datum", tags=["datum"])


class SchemaReq(BaseModel):
    project: dict[str, Any]
    case: Optional[str] = None      # write this case only; None = every case (the design case active)
    all: bool = True


@router.post("/schema")
def open_schema(req: SchemaReq) -> dict:
    p = Project.model_validate(req.project)
    case = None if (req.all and not req.case) else req.case
    if case is None and not req.all:
        raise HTTPException(422, "Name a case, or ask for all cases")
    design = None
    if not p.case_book.bundles:
        # the designed machine: reuse the analysis already run for this project when the app has it
        from compsuite.api.app import _run_cached
        design = _run_cached(p, "fast")
    try:
        data, info = build(p, case=case, design=design)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    name = f"{p.name or 'CentriForge'} - train" + (f" - {case}" if case else "")
    return {**handoff("schema", name, data), **info}
