"""Library of the user's drawing templates (frame + title block as DXF), kept in the CentriForge data folder.

On upload the template is read once: its sheet size (from its extents), the field tags it carries (block attributes,
attribute definitions, {{TAG}} placeholders) and the area its title block takes, which the views keep clear of.
"""

from __future__ import annotations

import io
import json
import re
import time
import uuid
from pathlib import Path

import ezdxf
from ezdxf import bbox, recover

from compsuite.core.paths import data_dir
from compsuite.drawings.sheet import _TAG, FIELDS, iso_size, norm_tag


def folder() -> Path:
    d = data_dir() / "drawing_templates"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _index() -> dict:
    f = folder() / "index.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}


def _save_index(ix: dict) -> None:
    (folder() / "index.json").write_text(json.dumps(ix, indent=1), encoding="utf-8")


def read_dxf(data: bytes):
    try:
        doc, _ = recover.read(io.BytesIO(data))
    except Exception as e:   # noqa: BLE001
        raise ValueError(f"Not a readable DXF file ({type(e).__name__}). Save the template as DXF (AutoCAD 2000 or later).") from e
    return doc


def analyse(doc) -> dict:
    msp = doc.modelspace()
    ext = bbox.extents(msp, fast=True)
    if not ext.has_data:
        raise ValueError("The template is empty")
    x0, y0, x1, y1 = ext.extmin.x, ext.extmin.y, ext.extmax.x, ext.extmax.y
    tags, carriers = [], []
    for ins in msp.query("INSERT"):
        if ins.attribs:
            tags += [a.dxf.tag for a in ins.attribs]
            carriers.append(ins)
        blk = doc.blocks.get(ins.dxf.name)
        if blk:
            for e in blk.query("TEXT MTEXT"):
                s = e.text if e.dxftype() == "MTEXT" else e.dxf.text
                if "{{" in s:
                    tags += _TAG.findall(s)
                    carriers.append(ins)
    for ad in msp.query("ATTDEF"):
        tags.append(ad.dxf.tag)
        carriers.append(ad)
    for e in msp.query("TEXT MTEXT"):
        s = e.text if e.dxftype() == "MTEXT" else e.dxf.text
        if "{{" in s:
            tags += _TAG.findall(s)
            carriers.append(e)
    tags = sorted(set(tags))
    w, h = x1 - x0, y1 - y0
    if carriers:
        cb = bbox.extents(carriers, fast=True)
        r = [cb.extmin.x - 3, cb.extmin.y - 3, cb.extmax.x + 3, cb.extmax.y + 3]
        r = [max(r[0], x0), max(r[1], y0), min(r[2], x1), min(r[3], y1)]
        r[3] = min(max(r[3], r[1] + 20), y1)
        r[1] = min(r[1], y0 + 12)        # a title block sits on the bottom border
    else:
        r = [x1 - 190, y0, x1, y0 + 70]
    size, orient = iso_size(w, h)
    return {"extents": [x0, y0, x1, y1], "width_mm": w, "height_mm": h, "size": size, "orientation": orient,
            "tags": tags, "mapping": {t: norm_tag(t) for t in tags}, "unknown": [t for t in tags if norm_tag(t) not in FIELDS],
            "reserved": r}


def add(name: str, data: bytes) -> dict:
    doc = read_dxf(data)
    meta = analyse(doc)
    tid = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:24] + "-" + uuid.uuid4().hex[:6]
    buf = io.StringIO()
    doc.write(buf)
    (folder() / f"{tid}.dxf").write_text(buf.getvalue(), encoding="utf-8")
    meta.update({"id": tid, "name": name, "added": time.strftime("%Y-%m-%d %H:%M")})
    ix = _index()
    ix[tid] = meta
    _save_index(ix)
    return meta


def update(tid: str, changes: dict) -> dict:
    ix = _index()
    if tid not in ix:
        raise KeyError(tid)
    for k in ("name", "mapping", "reserved"):
        if k in changes:
            ix[tid][k] = changes[k]
    ix[tid]["unknown"] = [t for t, f in ix[tid]["mapping"].items() if f not in FIELDS]
    _save_index(ix)
    return ix[tid]


def remove(tid: str) -> None:
    ix = _index()
    ix.pop(tid, None)
    _save_index(ix)
    (folder() / f"{tid}.dxf").unlink(missing_ok=True)


def listing() -> list[dict]:
    return [{"id": "builtin", "name": "CentriForge (built-in, ISO 7200)", "size": "any", "orientation": "any", "tags": [], "unknown": []}] + \
        sorted(_index().values(), key=lambda m: m.get("name", ""))


def get(tid: str) -> tuple[dict, object] | None:
    ix = _index()
    if tid not in ix or not (folder() / f"{tid}.dxf").is_file():
        return None
    return ix[tid], ezdxf.readfile(str(folder() / f"{tid}.dxf"))
