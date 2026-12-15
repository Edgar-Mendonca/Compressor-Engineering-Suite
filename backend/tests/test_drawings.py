"""2D drawings (0.6.4; parts-based kinds and multi-page drawings 0.7.1): sheets, title block, templates, DXF / PDF / DWG.
Invented data only."""

import base64
import io
import re
import sys
import zipfile
from pathlib import Path

import ezdxf
import pytest
from fastapi.testclient import TestClient

from compsuite.core.model import DrawingRevision, Project
from compsuite.core.workflow import run_project
from compsuite.drawings import build as B
from compsuite.drawings import templates as T

sys.path.insert(0, str(Path(__file__).parent))
from fixtures.sample_datasheet import pdf  # noqa: E402

KINDS = ["gad", "section", "rotor", "stator", "assembly", "impeller", "nozzles"]


@pytest.fixture(scope="module")
def pr():
    p = Project()
    p.drawings.company, p.drawings.drawn_by = "Example Engineering", "AB"
    return p, run_project(p, "fast")


def _texts(doc):
    msp = doc.modelspace()
    return [e.dxf.text for e in msp.query("TEXT")] + [e.text for e in msp.query("MTEXT")]


@pytest.mark.parametrize("kind", KINDS)
def test_each_drawing_is_a_valid_dxf(pr, kind):
    p, r = pr
    doc, info = B.build(p, r, kind)
    re_doc = ezdxf.read(io.StringIO(B.to_dxf(doc).decode()))
    assert not re_doc.audit().has_errors
    msp = re_doc.modelspace()
    assert {"FRAME", "VISIBLE", "CENTRE", "DIM", "TEXT"} <= {l.dxf.name for l in re_doc.layers}
    t = _texts(re_doc)
    assert f"CF-{B.CODES[kind]}" in t and "Example Engineering" in t and "PRELIMINARY – NOT FOR CONSTRUCTION" in t
    if kind != "nozzles":
        assert len(msp.query("DIMENSION")) >= 2 and info["scale"] in B.SCALES
    if kind == "section":
        assert len(msp.query("HATCH")) > 4 and "Parts list" in t
    assert info["size"] in ("A0", "A1", "A2", "A3", "A4") and not info["warnings"]


def test_pdf_true_paper_size_and_options(pr):
    p, r = pr
    p = p.model_copy(deep=True)
    sh = next(s for s in p.drawings.sheets if s.kind == "rotor")
    sh.size, sh.orientation = "A1", "landscape"
    sh.revisions.append(DrawingRevision(rev="B", date="2026-12-01", description="Shaft revised"))
    p.drawings.preliminary_mark, p.drawings.projection = False, "third"
    doc, info = B.build(p, r, "rotor")
    t = _texts(doc)
    assert info["size"] == "A1" and info["rev"] == "B" and "Shaft revised" in t and "PRELIMINARY – NOT FOR CONSTRUCTION" not in t
    data = B.to_pdf([(doc, info), B.build(p, r, "nozzles")])
    boxes = re.findall(rb"/MediaBox \[\s*0 0 ([\d.]+) ([\d.]+)", data)
    assert len(boxes) == 2
    assert float(boxes[0][0]) == pytest.approx(841 / 25.4 * 72, rel=1e-3) and float(boxes[0][1]) == pytest.approx(594 / 25.4 * 72, rel=1e-3)
    gad, _ = B.build(p, r, "gad")                      # third angle builds too
    assert len(gad.modelspace().query("DIMENSION")) > 3


def test_too_small_sheet_is_reported(pr):
    p, r = pr
    p = p.model_copy(deep=True)
    sh = next(s for s in p.drawings.sheets if s.kind == "section")
    sh.size, sh.scale = "A4", 2
    assert B.build(p, r, "section")[1]["warnings"]


def _template_bytes() -> bytes:
    doc = ezdxf.new("R2018")
    msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (420, 0), (420, 297), (0, 297)], close=True)
    blk = doc.blocks.new("TB")
    for i, tag in enumerate(("DRAWING_NO", "REVISION", "CUSTOMER", "FOO")):
        blk.add_attdef(tag, (5, 5 + 8 * i), dxfattribs={"height": 3})
    blk.add_text("{{PROJECT}}", dxfattribs={"height": 3, "insert": (60, 5)})
    msp.add_blockref("TB", (300, 5)).add_auto_attribs({})
    msp.add_text("Sheet {{SHEET}}", dxfattribs={"height": 3, "insert": (300, 50)})
    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue().encode()


def test_own_template(pr, tmp_path, monkeypatch):
    monkeypatch.setenv("CENTRIFORGE_HOME", str(tmp_path))
    meta = T.add("Client A3", _template_bytes())
    assert meta["size"] == "A3" and meta["orientation"] == "landscape"
    assert meta["mapping"]["DRAWING_NO"] == "DWG_NO" and meta["mapping"]["CUSTOMER"] == "CLIENT" and meta["unknown"] == ["FOO"]
    assert meta["reserved"][1] <= 12 and meta["reserved"][0] >= 290
    p, r = pr
    p = p.model_copy(deep=True)
    p.drawings.template, p.drawings.client = meta["id"], "ACME"
    doc, info = B.build(p, r, "nozzles")
    ins = next(e for e in doc.modelspace().query("INSERT") if e.dxf.name == "TB")
    at = {a.dxf.tag: a.dxf.text for a in ins.attribs}
    assert at["DRAWING_NO"] == "CF-NZ-001" and at["CUSTOMER"] == "ACME" and info["missing_tags"] == ["FOO"]
    assert any(e.dxf.text == p.name for e in doc.blocks.get("TB").query("TEXT"))
    n = sum(B.npages(p, r, k) for k in KINDS)
    assert n > len(KINDS) and any(t.startswith(f"Sheet {n} of {n}") for t in _texts(doc))
    assert T.update(meta["id"], {"mapping": {**meta["mapping"], "FOO": "TAG"}})["unknown"] == []
    T.remove(meta["id"])
    assert [t["id"] for t in T.listing()] == ["builtin"]


def test_dwg_needs_the_converter(pr, monkeypatch):
    p, r = pr
    doc, _ = B.build(p, r, "rotor")
    monkeypatch.setattr(B, "odafc_path", lambda: None)
    with pytest.raises(RuntimeError, match="ODA File Converter"):
        B.to_dwg(doc)
    from ezdxf.addons import odafc
    monkeypatch.setattr(B, "odafc_path", lambda: "/opt/oda/ODAFileConverter")
    monkeypatch.setattr(odafc, "export_dwg", lambda d, f, version, replace: Path(f).write_bytes(b"AC1032" + version.encode()))
    assert B.to_dwg(doc, "R2013") == b"AC1032R2013"


def test_back_to_back_set_and_api(monkeypatch, tmp_path):
    monkeypatch.setenv("CENTRIFORGE_HOME", str(tmp_path))
    from compsuite.api.app import app
    from compsuite.casebook.convert import apply
    from compsuite.casebook.extract import extract
    from compsuite.casebook.tokens import read
    p = Project()
    p.case_book = extract(read(pdf(), "sample.pdf"), {}).book
    p = apply(p, 0, 1)[0]
    c = TestClient(app)
    body = {"project": p.model_dump(mode="json"), "level": "fast"}
    sheets = c.post("/api/drawings/sheets", json=body).json()
    assert list(dict.fromkeys(s["kind"] for s in sheets)) == KINDS and all(not s["warnings"] for s in sheets)
    assert [s["number"] for s in sheets if s["kind"] == "rotor"] == ["CF-RT-001", "CF-RT-002"]
    pv2 = c.post("/api/drawings/preview", json={**body, "kind": "impeller", "page": 1}).json()
    assert pv2["info"]["number"] == "CF-IM-002" and pv2["info"]["pages"] == sum(s["kind"] == "impeller" for s in sheets)
    assert c.post("/api/drawings/preview", json={**body, "kind": "impeller", "page": 99}).status_code == 404
    pv = c.post("/api/drawings/preview", json={**body, "kind": "section"}).json()
    assert "<svg" in pv["svg"][:200] and pv["info"]["kind"] == "section"
    rp = c.post("/api/drawings/export/pdf", json=body)
    assert rp.status_code == 200 and rp.content[:5] == b"%PDF-" and rp.content.count(b"/Type /Page\n") + rp.content.count(b"/Type /Page ") >= 1
    rz = c.post("/api/drawings/export/dxf", json=body)
    assert sorted(zipfile.ZipFile(io.BytesIO(rz.content)).namelist())[0].endswith(".dxf")
    r1 = c.post("/api/drawings/export/dxf", json={**body, "kinds": ["nozzles"]})
    assert r1.headers["content-disposition"].endswith('CF-NZ-001_revA.dxf"')
    r2 = c.post("/api/drawings/export/dxf", json={**body, "kinds": ["rotor"]})
    assert sorted(zipfile.ZipFile(io.BytesIO(r2.content)).namelist()) == ["CF-RT-001_revA.dxf", "CF-RT-002_revA.dxf"]
    assert c.get("/api/drawings/templates").json()[0]["id"] == "builtin"
    up = c.post("/api/drawings/templates", json={"name": "T", "data_b64": base64.b64encode(_template_bytes()).decode()}).json()
    assert up["size"] == "A3"
    assert c.delete(f"/api/drawings/templates/{up['id']}").json()["ok"]
    assert c.post("/api/drawings/templates", json={"name": "bad", "data_b64": base64.b64encode(b"not a dxf").decode()}).status_code == 422
    assert "available" in c.get("/api/drawings/dwg").json()
