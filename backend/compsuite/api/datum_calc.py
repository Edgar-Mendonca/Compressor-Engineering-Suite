"""Hand a page's calculation records to Datum Calc (0.7.7): POST /api/datum/calc writes a .dcalc calc sheet that Calc works
out itself (inputs, live formulas, CentriForge's results as checks) and opens it. One-way copy: nothing comes back."""

from __future__ import annotations

from typing import Any, Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from compsuite.core.model import Project
from compsuite.core.trace import jsonable
from compsuite.datum import handoff
from compsuite.datum import calc as dcalc

router = APIRouter(prefix="/api/datum", tags=["datum"])


class CalcReq(BaseModel):
    module: str = Field("", description="The page (view id) or calculation module the records come from; names the sheet")
    scope: Literal["step", "page", "all"] = "page"
    traces: list[dict[str, Any]] = Field(default_factory=list, description="Calculation records as the run returns them")
    step: Optional[int] = Field(None, description="Scope step: index of the step in traces[0]")
    title: str = ""
    project_name: str = ""
    cases: list[str] = Field(default_factory=list, description="Operating case of each record ('' when none)")
    project: Optional[Project] = Field(None, description="Scope all without traces: the project is run and every record sent")


def _walk(o: Any, out: list, depth: int = 0) -> None:
    """Every calculation record in a run result (a dict with module and steps)."""
    if depth > 12:
        return
    if isinstance(o, dict):
        if isinstance(o.get("steps"), list) and isinstance(o.get("module"), str) and o["steps"]:
            if not any(x is o for x in out):
                out.append(o)
            return
        for v in o.values():
            _walk(v, out, depth + 1)
    elif isinstance(o, list):
        for v in o:
            _walk(v, out, depth + 1)


@router.post("/calc")
def to_calc(req: CalcReq):
    traces = [t for t in req.traces if isinstance(t, dict) and t.get("steps")]
    name = req.project_name or (req.project.name if req.project else "")
    if not traces and req.project is not None and req.scope == "all":
        from compsuite.core.workflow import run_project
        try:
            _walk(jsonable(run_project(req.project, level="full")), traces)
        except (ValueError, KeyError) as exc:
            raise HTTPException(422, f"Calculation failed: {exc}") from exc
    if not traces:
        raise HTTPException(422, "No calculation records to send: run the project first.")
    if req.scope == "step":
        steps = traces[0].get("steps") or []
        if req.step is None or not 0 <= req.step < len(steps):
            raise HTTPException(422, "Step not found in the record.")
        traces = traces[:1]
    title = req.title or (str(traces[0]["steps"][req.step].get("name") or "Step") if req.scope == "step"
                          else "All calculation records" if req.scope == "all" else req.module or "Calculation records")
    docs, stats, _ = dcalc.build(traces, title, req.scope, req.step, name, req.cases or None)
    base = f"{name} - {title}" if name else title
    outs = [handoff("calc", base + (f" part {k}" if len(docs) > 1 else ""), dcalc.dumps(d)) for k, d in enumerate(docs, 1)]
    return {**outs[0], "paths": [o["path"] for o in outs], "steps": stats["steps"], "translated": stats["translated"],
            "text": stats["text"], "reasons": stats["reasons"], "format": dcalc.FORMAT}
