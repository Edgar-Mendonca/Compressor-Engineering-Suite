"""Charts to Datum Plot (0.7.7): a CentriForge chart as a Datum Plot project (.dplot, Datum Plot's project file format 1,
written for and checked against Datum Plot 0.6.1's own reader, datum-core `Doc::open` / `Project::from_json`).

A one-way copy (Datum family rule): the document carries the values the chart shows, its axes, the look of each series and
the reference lines, and nothing ever comes back. Datum Plan's writer (crates/core/src/io/dplot.rs) is the reference: one
data table, one graph of it, the Info sheet saying where the copy came from.

The chart comes in the app's own chart vocabulary (the Plotly-like spec that reporting/prism.py draws: traces with x, y,
name, mode, line, marker, text, yaxis; layout with title, axis titles, ranges, log axes, a second Y axis, shapes and
annotations) plus the user's own chart edits (`opts`: names, colours, ranges, log scales). prism.render resolves both into
what is on the screen (colours, limits, log flags), so Datum Plot gets the same chart the user sees.

Mapping (model assumptions, stated):
- Numeric X: one XY table. Series that share the same X values share the X column; otherwise each series takes its own
  block of rows (its X in column 0, its Y in its own column, the other columns empty), which Datum Plot draws as separate
  curves. Values are carried as plotted, in the units of the axis titles ("Flow [m³/h]" → title "Flow", units "m³/h");
  nothing is converted, so the copy reads exactly as the chart.
- Text X (categories): a grouped table, one row per category, drawn as bars (bar traces) or lines/points.
- Lines with symbols, symbol shape, size, colour, line width, hidden series and the right Y axis map one to one. Datum Plot
  format 1 has no dash pattern for a data set: a dashed or dotted series is drawn solid and its comment says so.
- Reference lines (shapes): a horizontal line across the plot → a line note from the left to the right axis limit; a
  dashed or dotted vertical line across the plot → a vertical-line note (Datum Plot draws it dashed), a solid one → a line
  note from the bottom to the top limit; any other segment → a line note (solid); a shaded band or rectangle → a box note
  (its outline); a shaded polygon (e.g. a margin band or a severity domain) → its outline as a data set. Text annotations
  → text notes (paper positions converted to data coordinates, log axes included). Point labels (markers + text) → the
  rows' titles and text notes beside the points.
- Ranges: the axis limits the chart shows (fixed, not automatic), linear or log.
"""

from __future__ import annotations

import datetime as _dt
import math
import re
from typing import Any

from compsuite import __version__

FORMAT = 1                       # Datum Plot's project file format (crates/core/src/model.rs FORMAT)
MAX_NOTES = 500                  # Datum Plot keeps at most 500 notes per graph
MAX_SETS = 1000
SYMBOLS = {"o": "circle", "s": "square", "D": "diamond", "^": "triangle", "v": "down", "P": "star", "X": "star", "*": "star"}
DASH_WORDS = {"dash": "dashed", "dot": "dotted", "dashdot": "dash-dotted"}

_UNIT = re.compile(r"^(.*?)\s*\[([^\[\]]*)\]\s*$")
_PUNIT = re.compile(r"^(.*?)\s*\(([^()\s]{1,14})\)\s*$")  # "(rpm)", "(m³/h)": a short unit in brackets with no spaces


def split_title(text: str) -> tuple[str, str]:
    """'Actual inlet flow Q₁ [m³/h]' -> ('Actual inlet flow Q₁', 'm³/h'); a title without a unit keeps it whole."""
    t = " ".join(str(text or "").replace("<br>", " ").split())
    m = _UNIT.match(t) or _PUNIT.match(t)
    if m and m.group(1):
        u = m.group(2).strip()
        return m.group(1).strip(), "" if u in ("-", "–") else u
    return t, ""


def _title(v: Any) -> str:
    return str((v.get("text", "") if isinstance(v, dict) else v) or "")


def _num(v: Any) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    f = float(v)
    return f if math.isfinite(f) else None


def _color(c: Any, fallback: str = "#222222") -> str:
    return c if isinstance(c, str) and re.fullmatch(r"#[0-9A-Fa-f]{3,8}", c) else fallback


def _frac(f: float, lim: list[float], log: bool) -> float:
    """A position given as a fraction of the plot (Plotly 'paper') in data units."""
    lo, hi = lim
    if f in (0, 1):  # the plot's edges exactly (no round-off through the logarithms)
        return hi if f else lo
    if log and lo > 0 and hi > 0:
        return 10 ** (math.log10(lo) + f * (math.log10(hi) - math.log10(lo)))
    return lo + f * (hi - lo)


def _resolve(spec: dict, opts: dict) -> dict:
    """What the screen shows: prism's own resolution of colours, names, limits and log flags."""
    from compsuite.reporting.prism import render
    return render(spec, {"look": "datum", "legend": "none", **opts}, "svg")["meta"]


def _axis(lim: list[float] | None, log: bool, grid: bool, title: str = "") -> dict:
    """A Datum Plot axis fixed at the limits the chart shows (left automatic when there are none)."""
    a = {"title": title, "scale": "log" if log else "lin", "auto": True, "min": None, "max": None, "grid": grid}
    if lim and len(lim) == 2 and all(_num(v) is not None for v in lim):
        lo, hi = sorted(float(v) for v in lim)
        if hi > lo and (not log or lo > 0):
            a.update(auto=False, min=lo, max=hi)
    return a


def document(chart: dict, today: str | None = None) -> dict:
    """The Datum Plot project (a dict, written as JSON) for one chart.

    chart = {spec: {data, layout}, opts: the user's chart edits, title, sub, page, project}."""
    spec = chart.get("spec") or {"data": chart.get("data") or [], "layout": chart.get("layout") or {}}
    opts = dict(chart.get("opts") or {})
    layout = spec.get("layout") or {}
    traces = [t for t in (spec.get("data") or []) if isinstance(t, dict)][:MAX_SETS]
    meta = _resolve({"data": traces, "layout": layout}, opts)
    today = today or _dt.date.today().isoformat()
    title = str(chart.get("title") or opts.get("title") or _title(layout.get("title")) or meta["labels"].get("title") or "Chart").strip()
    sub = str(chart.get("sub") or "").strip()
    project = str(chart.get("project") or "").strip() or "Untitled project"
    page = str(chart.get("page") or "").strip()
    source = f"CentriForge {__version__}, {project}" + (f", {page}" if page else "")

    xt, xu = split_title(opts.get("xlabel") or meta["labels"].get("x") or _title((layout.get("xaxis") or {}).get("title")))
    yt, yu = split_title(opts.get("ylabel") or meta["labels"].get("y") or _title((layout.get("yaxis") or {}).get("title")))
    y2label = opts.get("y2label") or meta["labels"].get("y2") or _title((layout.get("yaxis2") or {}).get("title"))
    y2t, y2u = split_title(y2label or "")
    xlim, ylim, y2lim = meta.get("xlim"), meta.get("ylim"), meta.get("y2lim")
    xlog, ylog = bool(meta.get("xlog")), bool(meta.get("ylog"))
    grid = (opts.get("grid") or "major") in ("major", "both")
    over = {int(k): v for k, v in (opts.get("series") or {}).items()}
    lost: list[str] = []

    # ---- the series as the screen shows them
    series = []
    for i, t in enumerate(traces):
        m = meta["series"][i] if i < len(meta["series"]) else {"name": t.get("name") or f"Series {i + 1}", "color": "#222222", "visible": True,
                                                                   "marker": "", "dash": "solid", "axis": "y", "legend": True}
        so = over.get(i, {})
        mode = str(t.get("mode", "lines"))
        mk, ln = t.get("marker") or {}, t.get("line") or {}
        bar = t.get("type") == "bar"
        xs, ys = list(t.get("x") or []), list(t.get("y") or [])
        n = min(len(xs), len(ys))
        color = m["color"]
        filled = True
        if not isinstance(color, str) or color.lower() in ("none", "transparent", ""):  # an open ring: the colour is its border
            color, filled = _color((mk.get("line") or {}).get("color"), "#222222"), False
        text = t.get("text")
        labels = (text if isinstance(text, list) else [text] * n) if ("text" in mode and text) else [None] * n
        series.append({
            "name": str(m["name"]), "x": xs[:n], "y": ys[:n], "labels": [None if s in (None, "") else str(s) for s in labels[:n]] + [None] * (n - len(labels[:n])),
            "color": _color(color), "filled": filled, "visible": bool(m.get("visible", True)), "legend": bool(m.get("legend", True)),
            "line": ("lines" in mode) and not bar, "symbol": SYMBOLS.get(m.get("marker") or "", "circle") if (m.get("marker") and not bar) else "none",
            "width": float(so.get("width") or ln.get("width") or opts.get("line_width") or 1.6),
            "size": float(so.get("size") or (_num(mk.get("size")) or 0) or opts.get("marker_size") or 6.5),
            "dash": m.get("dash") or "solid", "right": m.get("axis") == "y2", "opacity": _num(mk.get("opacity")), "bar": bar,
        })

    # ---- shaded polygons become outlined data sets (Datum Plot draws no filled region from a note)
    for s in layout.get("shapes") or []:
        if isinstance(s, dict) and s.get("type") == "polygon":
            pts = [p for p in (s.get("points") or []) if isinstance(p, (list, tuple)) and len(p) >= 2 and _num(p[0]) is not None and _num(p[1]) is not None]
            if len(pts) >= 3:
                pts = pts + [pts[0]]
                series.append({"name": str(s.get("name") or "Shaded region"), "x": [p[0] for p in pts], "y": [p[1] for p in pts], "labels": [None] * len(pts),
                               "color": _color(s.get("fillcolor"), "#888888"), "filled": True, "visible": True, "legend": bool(s.get("name")), "line": True,
                               "symbol": "none", "width": 0.8, "size": 4.0, "dash": "solid", "right": s.get("yref") == "y2", "opacity": None, "bar": False,
                               "region": True})

    categorical = any(isinstance(v, str) for s in series for v in s["x"])
    # unique titles (the legend knows its entries by their text)
    seen: dict[str, int] = {}
    for s in series:
        k = seen.get(s["name"], 0)
        seen[s["name"]] = k + 1
        if k:
            s["name"] = f"{s['name']} ({k + 1})"

    # ---- the data table
    nsets = len(series)
    if categorical:
        cats: list[str] = []
        for s in series:
            for v in s["x"]:
                c = "" if v is None else str(v)
                if c not in cats:
                    cats.append(c)
        rows = max(1, len(cats))
        cols: list[list[float | None]] = [[None] * rows]
        for s in series:
            col: list[float | None] = [None] * rows
            for xv, yv in zip(s["x"], s["y"]):
                col[cats.index("" if xv is None else str(xv))] = _num(yv)
            cols.append(col)
        row_titles = cats or [""]
        kind, shared = "grouped", True
    else:
        shared = nsets > 0 and all([_num(v) for v in s["x"]] == [_num(v) for v in series[0]["x"]] for s in series)
        if shared:
            rows = max(1, len(series[0]["x"]))
            cols = [[_num(v) for v in series[0]["x"]] or [None]]
            cols += [[_num(v) for v in s["y"]] or [None] for s in series]
            row_titles = [next((s["labels"][j] for s in series if s["labels"][j]), "") for j in range(len(series[0]["x"]))] or [""]
        else:
            rows = max(1, sum(len(s["x"]) for s in series))
            cols = [[None] * rows for _ in range(nsets + 1)]
            row_titles = [""] * rows
            r = 0
            for k, s in enumerate(series):
                for j, (xv, yv) in enumerate(zip(s["x"], s["y"])):
                    cols[0][r], cols[k + 1][r] = _num(xv), _num(yv)
                    row_titles[r] = s["labels"][j] or s["name"]
                    r += 1
        kind = "xy"

    sets, styles = [], []
    for k, s in enumerate(series):
        notes = []
        if s["dash"] in DASH_WORDS and s["line"]:
            notes.append(f"{DASH_WORDS[s['dash']]} line in CentriForge")
        if s.get("region"):
            notes.append("outline of a shaded region in CentriForge")
        if s["opacity"] is not None and s["opacity"] < 1:
            notes.append(f"drawn at {round(s['opacity'] * 100)} % opacity in CentriForge")
        if not s["visible"]:
            notes.append("hidden in CentriForge")
        sets.append({"title": s["name"], "entry": "rep", "reps": 1, "role": "", "units": y2u if s["right"] else yu,
                     "comment": "; ".join(notes), "formula": "", "uid": k + 1})
        styles.append({"show": s["visible"], "color": s["color"], "symbol": s["symbol"], "size": round(s["size"], 2), "filled": s["filled"],
                       "line": s["line"], "width": round(s["width"], 2), "right": s["right"], "axis": 0,
                       **({"fill": s["color"], "edge": s["color"]} if s["bar"] else {})})
        if s["dash"] in DASH_WORDS and s["line"]:
            lost.append(f"{s['name']}: {DASH_WORDS[s['dash']]} line drawn solid")

    # ---- reference lines, bands and text as notes (data coordinates)
    xl = [float(v) for v in xlim] if xlim else [0.0, 1.0]
    yl = [float(v) for v in ylim] if ylim else [0.0, 1.0]
    notes: list[dict] = []

    def note(kind: str, x: float, y: float, x2: float = 0.0, y2: float = 0.0, text: str = "", color: str = "#222222") -> None:
        if all(math.isfinite(v) for v in (x, y, x2, y2)) and len(notes) < MAX_NOTES:
            notes.append({"kind": kind, "x": x, "y": y, "x2": x2, "y2": y2, "text": text, "color": color, "size": 0.0, "bold": False})

    for s in layout.get("shapes") or []:
        if not isinstance(s, dict) or s.get("type") == "polygon":
            continue
        if s.get("yref") == "y2":
            lost.append("a reference line on the right Y axis (Datum Plot notes use the left axis)")
            continue
        ln = s.get("line") or {}
        col = _color(ln.get("color") or s.get("fillcolor"), "#555555")
        xp, yp = s.get("xref") == "paper", s.get("yref") == "paper"
        x0, x1, y0, y1 = (_num(s.get(k)) for k in ("x0", "x1", "y0", "y1"))
        if x0 is None or x1 is None or y0 is None or y1 is None:
            continue
        lab = str(s.get("name") or s.get("label") or "")
        if xp:
            x0, x1 = _frac(x0, xl, xlog), _frac(x1, xl, xlog)
        if yp:
            y0, y1 = _frac(y0, yl, ylog), _frac(y1, yl, ylog)
        if s.get("type") == "rect":
            note("box", x0, y0, x1, y1, lab, _color(s.get("fillcolor"), col))
        elif yp and s.get("x0") == s.get("x1") and (ln.get("dash") or "solid") != "solid":
            note("vline", x0, y0, x0, y1, lab, col)  # Datum Plot draws its vertical-line note dashed
        else:
            note("line", x0, y0, x1, y1, lab, col)
            if (ln.get("dash") or "solid") != "solid":
                lost.append("dashed or dotted reference lines other than vertical ones drawn solid")

    def right(x: float, text: str) -> float:
        """Datum Plot centres a text note on its point; CentriForge starts it there (left-aligned). The centre moves right
        by half the text's width, estimated at 6 pt a letter on a plot about 310 pt wide (a 160 mm graph at 10 pt)."""
        f = 0.012 + 0.0097 * len(text)
        return x * (xl[1] / xl[0]) ** f if xlog and xl[0] > 0 and x > 0 else x + f * (xl[1] - xl[0])

    for a in layout.get("annotations") or []:
        if not isinstance(a, dict) or _num(a.get("x")) is None or _num(a.get("y")) is None:
            continue
        x, y = float(a["x"]), float(a["y"])
        if a.get("xref") == "paper":
            x, y = _frac(x, xl, xlog), _frac(y, yl, ylog)
        text = " ".join(_title(a.get("text")).split())
        note("text", right(x, text) if a.get("align", "left") == "left" else x, y, text=text, color=_color(a.get("color"), "#222222"))
    # point labels beside their points (up and to the right, as on the chart)
    dy = (lambda v: v * (yl[1] / yl[0]) ** 0.035) if ylog and yl[0] > 0 else (lambda v: v + 0.035 * (yl[1] - yl[0]))
    for s in series:
        if s["right"] or not s["visible"]:
            continue
        for xv, yv, lab in zip(s["x"], s["y"], s["labels"]):
            if lab and _num(xv) is not None and _num(yv) is not None:
                note("text", right(float(xv), lab), dy(float(yv)), text=lab, color="#3B4859")
    if len(notes) >= MAX_NOTES:
        lost.append(f"notes beyond the first {MAX_NOTES}")

    shown = [s for s in series if s["visible"] and s["legend"]]
    legend = {"show": bool(shown), "loc": "outside" if len(shown) > 6 else "best",
              "entries": [{"key": s["name"], "text": "", "show": False, "group": 0} for s in series if not s["legend"]]}
    settings = {
        "title": title, "showTitle": True, "subtitle": sub, "line": False, "points": "mean", "error": "none",
        "column": ("bars" if any(s["bar"] for s in series) else "lines" if any(s["line"] for s in series) else "scatter") if categorical else "scatter",
        "width": 160.0, "height": 100.0, "style": "prism" if opts.get("axis_style") == "prism" else "frame",
        "x": _axis(None if categorical else xlim, xlog, grid),
        "y": _axis(ylim, ylog, grid),
        "y2": _axis(y2lim, (layout.get("yaxis2") or {}).get("type") == "log", False,
                    title=(f"{y2t} ({y2u})" if y2u else y2t) if any(s["right"] for s in series) else ""),
        "legend": legend, "sets": styles, "notes": notes,
    }
    note_text = (f"Source: {source}. Copied on {today}. It is a copy: changes made here do not change the CentriForge project."
                 + (f" {sub}." if sub else "")
                 + " Values as plotted, in the units of the axis titles."
                 + (f" Not carried over: {'; '.join(dict.fromkeys(lost))}." if lost else ""))
    return {
        "format": FORMAT, "name": f"{project} - {title}", "nextId": 3, "analyses": [], "layouts": [], "ui": {},
        "info": {"title": title, "experiment": source, "researcher": "", "organisation": "", "date": today, "notes": note_text},
        "tables": [{
            "id": 1, "name": title, "kind": kind, "xTitle": "" if categorical else xt, "xUnits": "" if categorical else xu,
            "yTitle": yt, "yUnits": yu, "rows": rows, "rowTitles": row_titles, "sets": sets, "cols": cols, "excluded": [], "style": {},
            "notes": note_text,
        }],
        "graphs": [{"id": 2, "table": 1, "name": title, "settings": settings}],
    }


def write(chart: dict) -> dict:
    """Write the chart as a .dplot in the hand-off folder and open it in Datum Plot: the reply {app, path, opened}."""
    import json

    from compsuite.datum import handoff
    doc = document(chart)
    return handoff("plot", doc["name"], json.dumps(doc, ensure_ascii=False, indent=1, allow_nan=False))
