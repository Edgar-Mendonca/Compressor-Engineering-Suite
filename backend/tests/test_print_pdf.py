"""File › Print (0.7.3): the title-block data of the project and Save as PDF through a headless browser."""

import json
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest
from fastapi.testclient import TestClient

from compsuite.api import printing
from compsuite.api.app import app
from compsuite.core.model import Project
from compsuite.core.trace import input_hash

c = TestClient(app)

DOC = """<!doctype html><html><head><meta charset="utf-8"><style>
@page { size: A4 landscape; margin: 0 } body { margin: 0; font-family: sans-serif }
.ppage { width: 297mm; height: 210mm; box-sizing: border-box; padding: 15mm; break-after: page; overflow: hidden }
.ppage:last-child { break-after: auto }</style></head><body>
<div class="ppage"><h1>Sheet 1 of 2</h1><p>Tip speed u2 = 269.8 m/s</p></div><div class="ppage"><h1>Sheet 2 of 2</h1></div></body></html>"""


def test_title_block_fields_default_and_old_files_load():
    p = Project()
    assert p.report.doc_revision == "A" and p.report.document_no == "" and p.report.approved_by == ""
    old = Project().model_dump()
    old.pop("report")
    q = Project.model_validate(old)          # a file saved before 0.7.3
    assert q.report.prepared_by == ""
    # the title block labels the printout only: it does not change the results
    r = Project.model_validate({**old, "report": {"document_no": "K101-CF-004", "doc_revision": "B", "prepared_by": "A. Engineer"}})
    assert r.report.document_no == "K101-CF-004"
    assert input_hash(r) == input_hash(q)
    assert "report" in c.get("/api/schema").json()["properties"]


def test_status_and_unknown_token():
    s = c.get("/api/print/status").json()
    assert {"pdf", "browser"} <= set(s) and set(s) <= {"pdf", "browser", "problems", "fallback"}
    assert c.get("/api/print/doc/nope").status_code == 404


def test_pdf_without_a_browser_says_why(monkeypatch):
    monkeypatch.setattr(printing, "find_browser", lambda: None)
    r = c.post("/api/print/pdf", json={"html": DOC})
    assert r.status_code == 501 and "Print" in r.json()["detail"]


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.mark.skipif(printing.find_browser() is None, reason="no Chromium-based browser on this machine")
def test_save_as_pdf_prints_the_sheets():
    import uvicorn
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/print/pdf", data=json.dumps({"html": DOC, "name": "K-101 print"}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=150) as r:
            data = r.read()
            disp = r.headers["Content-Disposition"]
        assert data.startswith(b"%PDF") and len(data) > 1000
        assert 'filename="K-101_print.pdf"' in disp
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(data)
        assert len(doc) == 2
        w, h = doc[0].get_size()
        assert abs(w - 841.9) < 2 and abs(h - 595.3) < 2          # A4 landscape from the page's own CSS
        assert "Sheet 1 of 2" in doc[0].get_textpage().get_text_range()
        assert not printing._DOCS                                   # the one-time page is gone
    finally:
        server.should_exit = True
        t.join(10)
