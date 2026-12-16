"""Builds the drawing sheets of a project and writes them as DXF, PDF, SVG (preview) and DWG (through the ODA File Converter)."""

from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import time
import zipfile
from glob import glob
from pathlib import Path

from compsuite.core.paths import data_dir
from compsuite.drawings import templates
from compsuite.drawings.sheet import (SCALES, TB_H, TB_W, Layout, best_region, builtin_title, fill_template, frame, mark, new_doc,
                                      place, scale_text, setup, sheet_wh)
from compsuite.drawings.views import CODES, TITLES, TITLES_TYPES, M, page_titles, pages

AUTO_SIZES = ["A3", "A2", "A1", "A0"]


def _sheet_cfg(project, kind: str):
    return next((s for s in project.drawings.sheets if s.kind == kind), None)


def included(project) -> list[str]:
    return [s.kind for s in project.drawings.sheets if s.include]


def npages(project, res, kind: str) -> int:
    return len(pages(M(project, res), kind))


def _number(base: str, page: int, own: bool) -> str:
    """Page k of a multi-page drawing: RT-001, RT-002, ... (an own number gets /k)."""
    if not page:
        return base
    if own:
        return f"{base}/{page + 1}"
    head, _, n = base.rpartition("-")
    return f"{head}-{int(n) + page:03d}" if n.isdigit() else f"{base}/{page + 1}"


def fields(project, res, kind: str, size: str, s: float, page: int = 0, counts: dict | None = None) -> dict:
    d, sh = project.drawings, _sheet_cfg(project, kind)
    kinds = included(project) or [kind]
    counts = counts or {k: npages(project, res, k) for k in kinds}
    before = sum(counts.get(k, 1) for k in kinds[:kinds.index(kind)]) if kind in kinds else 0
    revs = [r.model_dump() for r in sh.revisions] or [{"rev": "-", "date": "", "description": "", "by": ""}]
    g = res["geometry"]
    ms = g["masses"]
    imp = None
    if kind == "impeller":
        from compsuite.drawings.detail import impeller_groups
        imp = impeller_groups(M(project, res))[page][0].features.get("mass_kg")
    mass = {"gad": ms["total_kg"], "section": ms["total_kg"], "rotor": ms["rotor_kg"], "stator": ms["stator_kg"],
            "assembly": ms["rotor_kg"] + ms["stator_kg"], "impeller": imp}.get(kind)
    if g.get("machine_type") == "integrally_geared" and kind in ("rotor", "assembly", "stator", "section"):
        from compsuite.drawings.detail import parts_of, rotor_casing, shaft_mass
        pins = g["pinions"]
        k = {"rotor": page // 2, "section": page - 1}.get(kind, page)
        if 0 <= k < len(pins):                         # a pinion page: that pinion's rotor and stator
            mm = M(project, res, pins[k])
            ac = rotor_casing(mm)
            rk = ac["mass_properties"]["mass_kg"] if ac else 0.0
            sk = sum(shaft_mass(q) for q in parts_of(mm, "stator") if not q.rotating)
            mass = {"rotor": rk, "assembly": rk + sk, "stator": sk}.get(kind, mass)
    mt = g.get("machine_type", "between_bearing")
    title = sh.title or (TITLES_TYPES.get(kind, TITLES[kind]) if mt != "between_bearing" else TITLES[kind])
    pt = page_titles(M(project, res), kind) if not sh.title else None
    if pt and page < len(pt):
        title = pt[page]
    elif counts.get(kind, 1) > 1 and not sh.title:
        title = f"{title} ({page + 1} of {counts[kind]})"
    total = sum(counts.get(k, 1) for k in kinds)
    return {"COMPANY": d.company, "CLIENT": d.client, "PROJECT": project.name, "PROJECT_NO": d.project_no, "TAG": d.equipment_tag,
            "TITLE": title, "DWG_NO": _number(sh.number or f"{d.number_prefix}-{CODES[kind]}", page, bool(sh.number)), "REV": revs[-1]["rev"],
            "SCALE": scale_text(s) if kind != "nozzles" else "-", "SIZE": size, "DATE": revs[-1]["date"] or time.strftime("%Y-%m-%d"),
            "SHEET": f"{before + page + 1 if kind in kinds else page + 1} of {total if kind in kinds else counts.get(kind, 1)}", "DRAWN": d.drawn_by,
            "CHECKED": d.checked_by, "APPROVED": d.approved_by, "STATUS": sh.status or ("Preliminary" if d.preliminary_mark else "For information"),
            "MASS": f"{mass:,.0f} kg".replace(",", " ") if mass else "-", "UNITS": "mm",
            "PROJECTION": "First angle" if d.projection == "first" else "Third angle", "_revisions": revs}


def build(project, res, kind: str, page: int = 0, counts: dict | None = None):
    """One page of a drawing as an ezdxf document. Returns (doc, info)."""
    d, sh = project.drawings, _sheet_cfg(project, kind)
    if sh is None:
        raise KeyError(kind)
    m = M(project, res)
    first = d.projection == "first"
    fns = pages(m, kind)
    if not 0 <= page < len(fns):
        raise KeyError(f"{kind} page {page + 1}")
    lay: Layout = fns[page](m, first, page)
    warn = []
    tid = sh.template or d.template or "builtin"
    tpl = templates.get(tid) if tid != "builtin" else None
    if tid != "builtin" and not tpl:
        warn.append(f"Template '{tid}' not found: the built-in title block is used")
    revs = [r.model_dump() for r in sh.revisions]
    gap = 16.0 if d.preliminary_mark else 0.0          # room for the "Preliminary" mark at the top
    if tpl:
        meta, doc = tpl
        setup(doc)
        ex = meta["extents"]
        inner = (ex[0] + 8, ex[1] + 8, ex[2] - 8, ex[3] - 8)
        tb = tuple(meta["reserved"])
        size, orient, (w, h) = meta["size"], meta["orientation"], (ex[2] - ex[0], ex[3] - ex[1])
        rg, s = best_region(lay, inner, tb, sh.scale, gap)
        if rg is None:
            rg, s = best_region(lay, inner, tb, None, gap) if sh.scale else (None, None)
            warn.append("The views do not fit this template at the chosen scale" if sh.scale else "The views do not fit this template")
    else:
        sizes = [sh.size] if sh.size != "auto" else ([lay.fixed_size] if lay.fixed_size else AUTO_SIZES)
        nrev = len(revs[-5:])
        for size in sizes:
            w, h = sheet_wh(size, sh.orientation)
            inner = (20.0, 10.0, w - 10.0, h - 10.0)
            tb = (inner[2] - TB_W, inner[1], inner[2], inner[1] + TB_H + 5.0 * (nrev + 1))
            rg, s = best_region(lay, inner, tb, sh.scale, gap)
            if rg is not None and (s <= lay.target or size == sizes[-1]):
                break
        if rg is None:
            warn.append(f"The views do not fit {size} at the chosen scale" if sh.scale else f"The views do not fit {size}")
        doc = new_doc()
        orient = sh.orientation
    if rg is None:                       # draw anyway at the smallest scale, so the user sees the problem
        rg, s = (inner[0] + 4, tb[3] + 4, inner[2] - 4, inner[3] - 4), sh.scale or SCALES[-1]
    msp = doc.modelspace()
    f = fields(project, res, kind, size, s, page, counts)
    missing = []
    if tpl:
        missing = fill_template(doc, f, meta.get("mapping", {}))
    else:
        frame(msp, w, h)
        builtin_title(msp, inner[2], inner[1], f, f["_revisions"], first)
    place(msp, lay, rg, s)
    if d.preliminary_mark:
        mark(msp, inner, "PRELIMINARY – NOT FOR CONSTRUCTION")
    doc.header["$EXTMIN"], doc.header["$EXTMAX"] = (0, 0, 0), (w, h, 0)
    origin = (meta["extents"][0], meta["extents"][1]) if tpl else (0.0, 0.0)
    return doc, {"kind": kind, "page": page, "pages": len(fns), "title": f["TITLE"], "number": f["DWG_NO"], "rev": f["REV"], "size": size, "orientation": orient,
                 "scale": s if kind != "nozzles" else None, "scale_text": f["SCALE"], "width_mm": w, "height_mm": h, "origin": origin,
                 "template": tid if tpl else "builtin", "missing_tags": missing, "warnings": warn}


# ------------------------------------------------------------------------------------------------------- outputs
def to_dxf(doc) -> bytes:
    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue().encode("utf-8")


def _frontend(doc, backend, finalize=True):
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration, LineweightPolicy
    cfg = Configuration(background_policy=BackgroundPolicy.WHITE, color_policy=ColorPolicy.BLACK,
                        lineweight_policy=LineweightPolicy.ABSOLUTE, min_lineweight=0.13)
    Frontend(RenderContext(doc), backend, config=cfg).draw_layout(doc.modelspace(), finalize=finalize)


def to_svg(doc, info) -> str:
    from ezdxf.addons.drawing import layout, svg
    be = svg.SVGBackend()
    _frontend(doc, be)
    page = layout.Page(info["width_mm"], info["height_mm"], layout.Units.mm, margins=layout.Margins.all(0))
    return be.get_string(page, settings=layout.Settings(fit_page=True))


def to_pdf(sheets: list) -> bytes:
    """Vector PDF, one page per sheet, at true paper size."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    from matplotlib.backends.backend_pdf import PdfPages
    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        for doc, info in sheets:
            w, h = info["width_mm"], info["height_mm"]
            ox, oy = info.get("origin", (0, 0))
            fig = plt.figure(figsize=(w / 25.4, h / 25.4))
            ax = fig.add_axes((0, 0, 1, 1))
            ax.set_axis_off()
            _frontend(doc, MatplotlibBackend(ax, adjust_figure=False), finalize=False)
            fig.set_size_inches(w / 25.4, h / 25.4)
            ax.set_xlim(ox, ox + w)
            ax.set_ylim(oy, oy + h)
            ax.set_aspect("equal")
            pdf.savefig(fig)
            plt.close(fig)
    return buf.getvalue()


# ----------------------------------------------------------------------------------------------- DWG (ODA File Converter)
def _settings_file() -> Path:
    return data_dir() / "settings.json"


def _settings() -> dict:
    f = _settings_file()
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except ValueError:
        return {}


def set_odafc_path(path: str) -> dict:
    s = _settings()
    s["odafc_path"] = path.strip()
    _settings_file().write_text(json.dumps(s, indent=1), encoding="utf-8")
    return odafc_status()


def odafc_path() -> str | None:
    p = _settings().get("odafc_path")
    if p and Path(p).is_file():
        return p
    cands = glob(r"C:\Program Files\ODA\ODAFileConverter*\ODAFileConverter.exe") + glob(r"C:\Program Files (x86)\ODA\ODAFileConverter*\ODAFileConverter.exe")
    if cands:
        return sorted(cands)[-1]
    return shutil.which("ODAFileConverter") or shutil.which("ODAFileConverter.exe")


def odafc_status() -> dict:
    p = odafc_path()
    return {"available": bool(p), "path": p or "", "configured": _settings().get("odafc_path", ""),
            "help": "DWG files are written by the free ODA File Converter (opendesign.com > Guest files). Install it once; CentriForge finds it "
                    "in Program Files, or enter the path to ODAFileConverter.exe."}


def to_dwg(doc, version: str = "R2018") -> bytes:
    p = odafc_path()
    if not p:
        raise RuntimeError("The ODA File Converter is not installed: DWG is not available. Use DXF (every CAD program opens it) or install the converter.")
    from ezdxf.addons import odafc
    key = "win_exec_path" if os.name == "nt" else "unix_exec_path"
    import ezdxf
    ezdxf.options.set("odafc-addon", key, p)
    with tempfile.TemporaryDirectory() as t:
        out = Path(t) / "drawing.dwg"
        odafc.export_dwg(doc, str(out), version=version, replace=True)
        return out.read_bytes()


def all_pages(project, res, kinds: list[str] | None = None) -> list:
    """Every page of the given drawings (default: the included ones) as (doc, info)."""
    kinds = kinds or included(project) or [s.kind for s in project.drawings.sheets]
    counts = {k: npages(project, res, k) for k in dict.fromkeys(included(project) + kinds)}
    return [build(project, res, k, i, counts) for k in kinds for i in range(counts[k])]


def export(project, res, fmt: str, kinds: list[str] | None = None) -> tuple[bytes, str, str, list]:
    """The drawing set (or the given drawings) as one file: DXF / DWG (one drawing, or a zip of several), or one multi-page PDF.
    Returns (data, media type, file name, info)."""
    kinds = kinds or included(project)
    if not kinds:
        raise ValueError("No drawings selected")
    built = all_pages(project, res, kinds)
    infos = [i for _, i in built]
    stem = f"{project.name.replace(' ', '_')}"
    if fmt == "pdf":
        name = f"{stem}_drawings.pdf" if len(infos) > 1 else f"{infos[0]['number']}_rev{infos[0]['rev']}.pdf"
        return to_pdf(built), "application/pdf", name, infos
    if fmt not in ("dxf", "dwg"):
        raise ValueError("Formats: dxf, dwg, pdf")
    files = [(f"{i['number']}_rev{i['rev']}.{fmt}", to_dxf(d) if fmt == "dxf" else to_dwg(d, project.drawings.dwg_version)) for d, i in built]
    if len(files) == 1:
        return files[0][1], "application/dxf" if fmt == "dxf" else "application/acad", files[0][0], infos
    zb = io.BytesIO()
    with zipfile.ZipFile(zb, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in files:
            z.writestr(n, b)
    return zb.getvalue(), "application/zip", f"{stem}_drawings_{fmt}.zip", infos
