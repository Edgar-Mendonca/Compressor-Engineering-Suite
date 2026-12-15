"""Drawing sheets: ISO paper sizes, frame, title block (built-in or the user's own template), layers, scaled views,
dimensions, tables and the layout of views on the sheet.

Everything is drawn in model space in paper millimetres. A view is drawn at its scale (1:s) and its dimensions carry
DIMLFAC = s, so they show the true size. This keeps the DXF, the PDF and the DWG identical sheet for sheet.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Callable

import ezdxf
from ezdxf.enums import TextEntityAlignment

SIZES = {"A0": (1189, 841), "A1": (841, 594), "A2": (594, 420), "A3": (420, 297), "A4": (297, 210)}   # ISO 216, landscape
SCALES = [1, 2, 2.5, 5, 10, 15, 20, 25, 50, 75, 100, 150, 200]                                         # ISO 5455 (reduction)
FONT = "OpenSans"
# layer: (colour, linetype, lineweight 1/100 mm)
LAYERS = {"FRAME": (7, "CONTINUOUS", 50), "TITLE": (7, "CONTINUOUS", 25), "VISIBLE": (7, "CONTINUOUS", 50),
          "THIN": (8, "CONTINUOUS", 18), "HIDDEN": (8, "HIDDEN2", 25), "CENTRE": (1, "CENTER2", 18), "HATCH": (8, "CONTINUOUS", 13),
          "DIM": (3, "CONTINUOUS", 18), "TEXT": (7, "CONTINUOUS", 25), "MARK": (1, "CONTINUOUS", 35), "TABLE": (7, "CONTINUOUS", 25),
          "LEADER": (7, "CONTINUOUS", 18), "PHANTOM": (8, "PHANTOM2", 18)}
TB_W = 180.0                     # built-in title block width (ISO 7200)
TB_H = 50.0
FIELDS = ["COMPANY", "CLIENT", "PROJECT", "PROJECT_NO", "TAG", "TITLE", "DWG_NO", "REV", "SCALE", "SIZE", "SHEET", "DATE",
          "DRAWN", "CHECKED", "APPROVED", "STATUS", "MASS", "UNITS", "PROJECTION"]
ALIASES = {"DRAWINGNO": "DWG_NO", "DRAWINGNUMBER": "DWG_NO", "DWGNO": "DWG_NO", "DRGNO": "DWG_NO", "DOCNO": "DWG_NO",
           "REVISION": "REV", "REVNO": "REV", "DRAWINGTITLE": "TITLE", "DESCRIPTION": "TITLE", "PROJECTNAME": "PROJECT",
           "PROJECTNUMBER": "PROJECT_NO", "JOBNO": "PROJECT_NO", "CUSTOMER": "CLIENT", "EQUIPMENTTAG": "TAG", "ITEMNO": "TAG",
           "DRAWNBY": "DRAWN", "CHECKEDBY": "CHECKED", "APPROVEDBY": "APPROVED", "WEIGHT": "MASS", "SHEETNO": "SHEET",
           "PAPERSIZE": "SIZE", "FORMAT": "SIZE", "COMPANYNAME": "COMPANY"}
_TAG = re.compile(r"\{\{\s*([A-Za-z0-9_\-]+)\s*\}\}")


def norm_tag(tag: str) -> str:
    """Map a template tag to a CentriForge field (REVISION -> REV); unknown tags keep their own upper-case name."""
    t = re.sub(r"[^A-Z0-9_]", "", tag.upper())
    if t in FIELDS:
        return t
    return ALIASES.get(t.replace("_", ""), t)


def sheet_wh(size: str, orientation: str) -> tuple[float, float]:
    w, h = SIZES[size]
    return (w, h) if orientation == "landscape" else (h, w)


def scale_text(s: float) -> str:
    return "1:1" if s == 1 else f"{1 / s:g}:1" if s < 1 else f"1:{s:g}"


def setup(doc) -> None:
    """Line types, text style, dimension style and layers (added to a template only where missing)."""
    try:
        from ezdxf.tools.standards import setup_drawing
        setup_drawing(doc, topics=("linetypes", "styles"))
    except Exception:   # noqa: BLE001 – a template may already carry them
        pass
    if FONT not in doc.styles:
        doc.styles.add(FONT, font="OpenSans-Regular.ttf")
    for name, (col, lt, lw) in LAYERS.items():
        if name not in doc.layers:
            doc.layers.add(name, color=col, linetype=lt if lt in doc.linetypes else "CONTINUOUS", lineweight=lw)
    if "CF" not in doc.dimstyles:
        doc.dimstyles.add("CF", dxfattribs={"dimtxt": 2.5, "dimasz": 2.5, "dimexe": 1.5, "dimexo": 1.0, "dimgap": 0.8, "dimdec": 0,
                                            "dimtad": 1, "dimclrd": 3, "dimclre": 3, "dimclrt": 7, "dimtxsty": FONT, "dimtih": 0,
                                            "dimtoh": 0, "dimzin": 8, "dimlfac": 1.0, "dimscale": 1.0})
    doc.header["$LTSCALE"] = 1.0
    doc.header["$INSUNITS"] = 4
    doc.header["$MEASUREMENT"] = 1


class Pen:
    """Draws model coordinates (mm, z along the shaft, y up) at scale 1:s with the origin of the view at (ox, oy) on paper."""

    def __init__(self, msp, ox: float, oy: float, s: float):
        self.msp, self.ox, self.oy, self.s = msp, ox, oy, s

    def P(self, x: float, y: float) -> tuple[float, float]:
        return (self.ox + x / self.s, self.oy + y / self.s)

    def poly(self, pts, layer="VISIBLE", closed=False):
        if len(pts) >= 2:
            self.msp.add_lwpolyline([self.P(*p) for p in pts], close=closed, dxfattribs={"layer": layer})

    def line(self, a, b, layer="VISIBLE"):
        self.msp.add_line(self.P(*a), self.P(*b), dxfattribs={"layer": layer})

    def rect(self, x0, y0, x1, y1, layer="VISIBLE"):
        self.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], layer, True)

    def circle(self, c, r, layer="VISIBLE"):
        self.msp.add_circle(self.P(*c), r / self.s, dxfattribs={"layer": layer})

    def hatch(self, pts, angle=45.0, spacing=1.0, layer="HATCH", holes=()):
        if len(pts) < 3:
            return
        h = self.msp.add_hatch(color=8, dxfattribs={"layer": layer, "hatch_style": 0})     # normal style: holes stay empty
        h.set_pattern_fill("ANSI31", scale=spacing, angle=angle - 45)      # ANSI31 is drawn at 45° already
        h.paths.add_polyline_path([self.P(*p) for p in pts], is_closed=True, flags=1)
        for ring in holes:
            if len(ring) >= 3:
                h.paths.add_polyline_path([self.P(*p) for p in ring], is_closed=True, flags=16)

    def text(self, p, txt, h=2.5, align=TextEntityAlignment.MIDDLE_CENTER, layer="TEXT", paper=False, rot=0.0):
        q = p if paper else self.P(*p)
        self.msp.add_text(txt, height=h, rotation=rot, dxfattribs={"layer": layer, "style": FONT}).set_placement(q, align=align)

    def dim(self, a, b, off: float, vertical=False, prefix="", factor=1.0):
        """Linear dimension a-b (model), dimension line `off` paper-mm from a (up for horizontal, right for vertical)."""
        pa, pb = self.P(*a), self.P(*b)
        base = (pa[0] + off, pa[1]) if vertical else (pa[0], pa[1] + off)
        d = self.msp.add_linear_dim(base=base, p1=pa, p2=pb, angle=90 if vertical else 0, dimstyle="CF",
                                    override={"dimlfac": self.s * factor, "dimpost": f"{prefix}<>"}, dxfattribs={"layer": "DIM"})
        d.render()


@dataclass
class View:
    name: str
    x0: float          # model extents (mm)
    y0: float
    x1: float
    y1: float
    draw: Callable[[Pen], None]
    pad: tuple = (14.0, 14.0, 14.0, 18.0)   # paper space kept free around the view for dimensions: left, right, bottom, top
    scale: float | None = None              # own scale (detail views: 0.5 = 2:1); None = the sheet scale

    def size(self, s: float) -> tuple[float, float]:
        s = self.scale or s
        return ((self.x1 - self.x0) / s + self.pad[0] + self.pad[1], (self.y1 - self.y0) / s + self.pad[2] + self.pad[3] + 6)


@dataclass
class Table:
    title: str
    cols: list            # [(header, width mm)]
    rows: list            # [[cell, ...]]
    row_h: float = 5.5

    @property
    def w(self) -> float:
        return sum(c[1] for c in self.cols)

    @property
    def h(self) -> float:
        return (len(self.rows) + 1) * self.row_h + 7


def draw_table(msp, t: Table, x: float, y_top: float) -> float:
    """Table with its title above, top-left at (x, y_top); returns its height."""
    def txt(s, p, h=2.2, al=TextEntityAlignment.MIDDLE_LEFT, layer="TEXT"):
        msp.add_text(str(s), height=h, dxfattribs={"layer": layer, "style": FONT}).set_placement(p, align=al)
    txt(t.title, (x, y_top - 3), 3.0, TextEntityAlignment.MIDDLE_LEFT)
    y = y_top - 7
    n = len(t.rows) + 1
    msp.add_lwpolyline([(x, y), (x + t.w, y), (x + t.w, y - n * t.row_h), (x, y - n * t.row_h)], close=True, dxfattribs={"layer": "TABLE"})
    for i in range(1, n):
        msp.add_line((x, y - i * t.row_h), (x + t.w, y - i * t.row_h), dxfattribs={"layer": "TABLE" if i == 1 else "THIN"})
    cx = x
    for j, (head, w) in enumerate(t.cols):
        if j:
            msp.add_line((cx, y), (cx, y - n * t.row_h), dxfattribs={"layer": "THIN"})
        txt(head, (cx + 1.2, y - t.row_h / 2), 2.2)
        for i, r in enumerate(t.rows):
            s = "" if j >= len(r) or r[j] is None else str(r[j])
            while len(s) > 3 and len(s) * 1.3 > w - 2:      # keep the text inside its cell
                s = s[:-2] + "…"
            txt(s, (cx + 1.2, y - (i + 1.5) * t.row_h), 2.2)
        cx += w
    return t.h


def proj_symbol(msp, cx: float, cy: float, first: bool, k: float = 1.0) -> None:
    """ISO 128 projection symbol: truncated cone and its end view (circles right of the cone = first angle)."""
    d1, d2, L = 5 * k, 10 * k, 10 * k
    cone_x = cx - 9 * k if first else cx + 3 * k
    circ_x = cx + 7 * k if first else cx - 7 * k
    msp.add_lwpolyline([(cone_x, cy - d1 / 2), (cone_x + L, cy - d2 / 2), (cone_x + L, cy + d2 / 2), (cone_x, cy + d1 / 2)], close=True,
                       dxfattribs={"layer": "TITLE"})
    msp.add_circle((circ_x, cy), d2 / 2, dxfattribs={"layer": "TITLE"})
    msp.add_circle((circ_x, cy), d1 / 2, dxfattribs={"layer": "TITLE"})
    msp.add_line((cone_x - 2 * k, cy), (circ_x + d2 / 2 + 2 * k, cy), dxfattribs={"layer": "CENTRE"})


def builtin_title(msp, x1: float, y0: float, f: dict, revs: list, first: bool) -> tuple[float, float, float, float]:
    """ISO 7200-style title block at the bottom-right corner (x1, y0) with the revision table above it.
    Returns the occupied rectangle (x0, y0, x1, y1)."""
    x0 = x1 - TB_W
    rows = [(10, [("COMPANY", "", 100), ("PROJECTION", "Projection", 30), ("SCALE", "Scale", 25), ("SIZE", "Size", 25)]),
            (14, [("TITLE", "Title", 130), ("MASS", "Mass", 50)]),
            (8, [("PROJECT", "Project", 90), ("TAG", "Tag", 40), ("STATUS", "Status", 50)]),
            (9, [("DWG_NO", "Drawing number", 100), ("REV", "Rev", 20), ("SHEET", "Sheet", 20), ("DATE", "Date", 40)]),
            (9, [("DRAWN", "Drawn", 60), ("CHECKED", "Checked", 60), ("APPROVED", "Approved", 60)])]
    y = y0 + TB_H
    msp.add_lwpolyline([(x0, y0), (x1, y0), (x1, y), (x0, y)], close=True, dxfattribs={"layer": "FRAME"})
    for h, cells in rows:
        msp.add_line((x0, y), (x1, y), dxfattribs={"layer": "TITLE"})
        cx = x0
        for key, label, w in cells:
            if cx > x0:
                msp.add_line((cx, y), (cx, y - h), dxfattribs={"layer": "TITLE"})
            if label:
                msp.add_text(label, height=1.6, dxfattribs={"layer": "TITLE", "style": FONT}).set_placement((cx + 1, y - 1), align=TextEntityAlignment.TOP_LEFT)
            if key == "PROJECTION":
                proj_symbol(msp, cx + w / 2, y - h / 2 - 0.8, first, 0.55)
            else:
                v = str(f.get(key, "") or "")
                th = 5.0 if key == "TITLE" else 4.0 if key in ("COMPANY", "DWG_NO") else 2.6
                while len(v) > 4 and len(v) * th * 0.62 > w - 3:
                    th = max(th - 0.3, 1.8) if th > 1.8 else th
                    if th == 1.8:
                        v = v[:-2] + "…"
                msp.add_text(v, height=th, dxfattribs={"layer": "TEXT", "style": FONT}).set_placement(
                    (cx + 1.5, y - h / 2 - (0.6 if label else 0)), align=TextEntityAlignment.MIDDLE_LEFT)
            cx += w
        y -= h
    # revision table (latest at the bottom, up to five)
    rv = revs[-5:]
    rh, ytop = 5.0, y0 + TB_H + 5.0 * (len(rv) + 1)
    t = Table("", [("Rev", 15), ("Description", 95), ("Date", 30), ("By", 20), ("Chk", 20)], [[r.get("rev"), r.get("description"), r.get("date"),
                                                                                                 r.get("by"), r.get("checked", "")] for r in rv], rh)
    yb = y0 + TB_H
    msp.add_lwpolyline([(x0, yb), (x1, yb), (x1, ytop), (x0, ytop)], close=True, dxfattribs={"layer": "TITLE"})
    cx = x0
    for j, (head, w) in enumerate(t.cols):
        if j:
            msp.add_line((cx, yb), (cx, ytop), dxfattribs={"layer": "THIN"})
        msp.add_text(head, height=2.0, dxfattribs={"layer": "TITLE", "style": FONT}).set_placement((cx + 1, yb + rh / 2), align=TextEntityAlignment.MIDDLE_LEFT)
        for i, r in enumerate(reversed(t.rows)):
            msp.add_text(str(r[j] or ""), height=2.2, dxfattribs={"layer": "TEXT", "style": FONT}).set_placement(
                (cx + 1, yb + (i + 1.5) * rh), align=TextEntityAlignment.MIDDLE_LEFT)
        cx += w
    for i in range(1, len(rv) + 1):
        msp.add_line((x0, yb + i * rh), (x1, yb + i * rh), dxfattribs={"layer": "THIN"})
    return (x0, y0, x1, ytop)


def frame(msp, w: float, h: float) -> tuple[float, float, float, float]:
    """ISO 5457 border: 20 mm filing margin on the left, 10 mm elsewhere, centring marks."""
    x0, y0, x1, y1 = 20.0, 10.0, w - 10.0, h - 10.0
    msp.add_lwpolyline([(0, 0), (w, 0), (w, h), (0, h)], close=True, dxfattribs={"layer": "THIN"})
    msp.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": "FRAME"})
    for a, b in (((w / 2, 0), (w / 2, y0)), ((w / 2, y1), (w / 2, h)), ((0, h / 2), (x0, h / 2)), ((x1, h / 2), (w, h / 2))):
        msp.add_line(a, b, dxfattribs={"layer": "FRAME"})
    return (x0, y0, x1, y1)


def fill_template(doc, values: dict, mapping: dict) -> list[str]:
    """Write the field values into the template: attributes of block references, attribute definitions in model space and
    {{TAG}} placeholders in texts (also inside blocks). Returns the tags that had no value."""
    msp, missing = doc.modelspace(), set()

    def val(tag: str):
        key = mapping.get(tag) or norm_tag(tag)
        if key in values:
            return str(values[key] or "")
        missing.add(tag)
        return None

    for ins in msp.query("INSERT"):
        for a in ins.attribs:
            v = val(a.dxf.tag)
            if v is not None:
                a.dxf.text = v
    for ad in list(msp.query("ATTDEF")):
        v = val(ad.dxf.tag)
        if v is not None:
            t = msp.add_text(v, height=ad.dxf.height, rotation=ad.dxf.get("rotation", 0),
                             dxfattribs={"layer": ad.dxf.layer, "style": ad.dxf.get("style", FONT)})
            t.dxf.insert, t.dxf.halign, t.dxf.valign = ad.dxf.insert, ad.dxf.get("halign", 0), ad.dxf.get("valign", 0)
            if ad.dxf.hasattr("align_point"):
                t.dxf.align_point = ad.dxf.align_point
            msp.delete_entity(ad)

    def sub(m):
        v = val(m.group(1))
        return m.group(0) if v is None else v

    spaces = [msp] + [doc.blocks.get(i.dxf.name) for i in msp.query("INSERT") if doc.blocks.get(i.dxf.name)]
    for sp in spaces:
        for e in sp.query("TEXT MTEXT"):
            s = e.text if e.dxftype() == "MTEXT" else e.dxf.text
            if "{{" in s:
                s2 = _TAG.sub(sub, s)
                if e.dxftype() == "MTEXT":
                    e.text = s2
                else:
                    e.dxf.text = s2
    return sorted(missing)


@dataclass
class Layout:
    """Rows of views plus a column of tables, placed in the free area of a sheet."""
    rows: list                        # [[View, ...], ...] top row first
    tables: list = field(default_factory=list)
    target: float = 10.0              # largest scale denominator wanted (auto sheet size)
    fixed_size: str = ""              # tables-only sheets: this size when automatic


def fit_scale(lay: Layout, region: tuple, s_fixed: float | None = None) -> float | None:
    """Smallest standard scale denominator at which the rows of views fit the region next to the table column."""
    x0, y0, x1, y1 = region
    tw = max((t.w for t in lay.tables), default=0) + (8 if lay.tables else 0)
    th = sum(t.h + 4 for t in lay.tables)
    if th > y1 - y0 or tw > x1 - x0:
        return None
    if not lay.rows:
        return 1.0
    for s in ([s_fixed] if s_fixed else SCALES):
        W = max(sum(v.size(s)[0] for v in r) for r in lay.rows)
        H = sum(max(v.size(s)[1] for v in r) for r in lay.rows)
        if W <= x1 - x0 - tw and H <= y1 - y0:
            return s
    return None


def place(msp, lay: Layout, region: tuple, s: float) -> None:
    x0, y0, x1, y1 = region
    tw = max((t.w for t in lay.tables), default=0) + (8 if lay.tables else 0)
    ty = y1
    for t in lay.tables:                                   # table column at the right
        ty -= draw_table(msp, t, x1 - tw + 8, ty) + 4
    if not lay.rows:
        return
    W = x1 - x0 - tw
    hs = [max(v.size(s)[1] for v in r) for r in lay.rows]
    gap = max((y1 - y0 - sum(hs)) / (len(hs) + 1), 0)
    y = y1 - gap
    for r, hr in zip(lay.rows, hs):
        ws = [v.size(s)[0] for v in r]
        gx = max((W - sum(ws)) / (len(ws) + 1), 0)
        x = x0 + gx
        for v, wv in zip(r, ws):
            vh = v.size(s)[1]
            yv = y - (hr - vh) / 2                         # centre the view in its row
            sv = v.scale or s
            ox = x + v.pad[0] - v.x0 / sv
            oy = yv - 6 - v.pad[3] - v.y1 / sv
            pen = Pen(msp, ox, oy, sv)
            v.draw(pen)
            pen.text((x + wv / 2, yv - 2.5), f"{v.name}  ({scale_text(sv)})", 3.5, paper=True)
            x += wv + gx
        y -= hr + gap


def regions(inner: tuple, tb: tuple, top_gap: float = 0.0) -> list[tuple]:
    """Free areas of the sheet: above the title block (full width) and left of it (full height)."""
    x0, y0, x1, y1 = inner
    y1 -= top_gap
    out = []
    if y1 - tb[3] > 60:
        out.append((x0 + 4, tb[3] + 4, x1 - 4, y1 - 4))
    if tb[0] - x0 > 60:
        out.append((x0 + 4, y0 + 4, tb[0] - 4, y1 - 4))
    return out or [(x0 + 4, y0 + 4, x1 - 4, y1 - 4)]


def best_region(lay: Layout, inner: tuple, tb: tuple, s_fixed: float | None, top_gap: float = 0.0) -> tuple[tuple | None, float | None]:
    best = (None, None)
    for rg in regions(inner, tb, top_gap):
        s = fit_scale(lay, rg, s_fixed)
        if s is not None and (best[1] is None or s < best[1]):
            best = (rg, s)
    return best


def mark(msp, inner: tuple, text: str) -> None:
    x0, _, x1, y1 = inner
    w = len(text) * 3.6 + 10
    cx = (x0 + x1) / 2
    msp.add_lwpolyline([(cx - w / 2, y1 - 4), (cx + w / 2, y1 - 4), (cx + w / 2, y1 - 14), (cx - w / 2, y1 - 14)], close=True,
                       dxfattribs={"layer": "MARK"})
    msp.add_text(text, height=5.0, dxfattribs={"layer": "MARK", "style": FONT}).set_placement((cx, y1 - 9), align=TextEntityAlignment.MIDDLE_CENTER)


def new_doc():
    doc = ezdxf.new("R2018", units=4)
    setup(doc)
    return doc


def iso_size(w: float, h: float) -> tuple[str, str]:
    for k, (a, b) in SIZES.items():
        if abs(w - a) / a < 0.03 and abs(h - b) / b < 0.03:
            return k, "landscape"
        if abs(w - b) / b < 0.03 and abs(h - a) / a < 0.03:
            return k, "portrait"
    return "custom", "landscape" if w >= h else "portrait"


def clamp_round(x: float, step: float) -> float:
    return math.ceil(x / step - 1e-9) * step
