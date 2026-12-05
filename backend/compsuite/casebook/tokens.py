"""Positioned text from a client datasheet: PDF (with a text layer) or Excel.

Both become the same thing: pages of lines of tokens, each token with its text and box, so one
reader handles both. For Excel a "page" is a sheet and a cell is a token placed on a grid
(100 units per column, 10 per row). Everything runs on this PC; nothing is sent anywhere.
"""

from __future__ import annotations

import io
import threading
from dataclasses import dataclass, field


@dataclass
class Tok:
    text: str
    x0: float
    x1: float
    top: float
    bottom: float

    @property
    def xc(self) -> float:
        return (self.x0 + self.x1) / 2


@dataclass
class Page:
    index: int
    name: str
    width: float
    height: float
    lines: list[list[Tok]] = field(default_factory=list)
    kind: str = "pdf"

    def text(self) -> str:
        return "\n".join(" ".join(t.text for t in ln) for ln in self.lines)


def _lines(toks: list[Tok], tol: float) -> list[list[Tok]]:
    toks = sorted(toks, key=lambda t: (round(t.top), t.x0))
    out: list[list[Tok]] = []
    for t in toks:
        if out and abs(out[-1][0].top - t.top) <= tol:
            out[-1].append(t)
        else:
            out.append([t])
    return [sorted(ln, key=lambda t: t.x0) for ln in out]


def read_pdf(data: bytes) -> list[Page]:
    import pdfplumber
    pages = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for i, pg in enumerate(pdf.pages):
            words = pg.extract_words(keep_blank_chars=False, use_text_flow=False, x_tolerance=1.5, y_tolerance=2)
            toks = [Tok(w["text"], w["x0"], w["x1"], w["top"], w["bottom"]) for w in words
                    if w.get("upright", True) and w["text"].strip()]
            pages.append(Page(i, f"Page {i + 1}", float(pg.width), float(pg.height), _lines(toks, 2.5)))
    if not any(p.lines for p in pages):
        raise ValueError("This PDF has no text layer (a scan). Scanned datasheets cannot be read; ask for the PDF as issued or for the Excel file")
    return pages


def read_excel(data: bytes) -> list[Page]:
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    pages = []
    for i, ws in enumerate(wb.worksheets):
        toks = []
        for r, row in enumerate(ws.iter_rows(values_only=True)):
            for c, v in enumerate(row):
                if v is None or str(v).strip() == "":
                    continue
                txt = f"{v:g}" if isinstance(v, float) else str(v).strip()
                toks.append(Tok(txt, c * 100.0 + 5, c * 100.0 + 95, r * 10.0, r * 10.0 + 8))
        lines = _lines(toks, 1)
        w = max((t.x1 for t in toks), default=100) + 5
        pages.append(Page(i, ws.title, w, max((t.bottom for t in toks), default=10) + 2, lines, kind="excel"))
    return pages


def read(data: bytes, filename: str) -> list[Page]:
    name = filename.lower()
    if name.endswith(".pdf") or data[:5] == b"%PDF-":
        return read_pdf(data)
    if name.endswith((".xlsx", ".xlsm")):
        return read_excel(data)
    raise ValueError("Use a PDF with text or an Excel file (.xlsx, .xlsm)")


_PDFIUM = threading.Lock()   # pdfium is not thread-safe: the review screen requests several pages at once


def render_png(data: bytes, page: int, scale: float = 1.6) -> bytes:
    """One PDF page as PNG, for the review screen."""
    with _PDFIUM:
        return _render_png(data, page, scale)


def _render_png(data: bytes, page: int, scale: float) -> bytes:
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(data)
    img = doc[page].render(scale=scale).to_pil()
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
