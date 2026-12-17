"""Charts to Datum Plot (0.7.7): POST /api/datum/plot {chart} writes the chart as a .dplot in <data>/Datum/ and opens it
with Datum Plot (a one-way copy; nothing comes back). The reply {app, path, opened} is shown to the user as a note."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/api/datum", tags=["datum"])


class PlotHandoff(BaseModel):
    """A chart as the window shows it: the chart spec (traces and layout), the user's own chart edits, the frame's title and
    subtitle, the page it is on and the project's name (for the document's notes)."""
    chart: dict[str, Any]


@router.post("/plot")
def datum_plot(req: PlotHandoff):
    from compsuite.datum.plot import write
    spec = req.chart.get("spec") or {}
    if not isinstance(spec, dict) or not isinstance(spec.get("data") or [], list):
        raise HTTPException(422, "The chart has no data to copy.")
    try:
        return write(req.chart)
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(422, f"The chart could not be written for Datum Plot: {exc}") from exc
    except OSError as exc:
        raise HTTPException(500, f"The Datum Plot file could not be saved: {exc}") from exc
