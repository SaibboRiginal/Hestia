"""A file as pictures of its pages (the «Documents» page: small pictures, preview, reading without leaving the site) and as text
the assistant can read and change. PDF pages are drawn as they are; Word, Excel and plain texts are read into blocks and
laid out with the same renderer the documents are made with, so a preview shows the content, not Word's exact layout."""
from __future__ import annotations

import io
import threading
from collections import OrderedDict
from html import escape

from .parse import parse
from .render import render

IMAGES = {"jpg", "jpeg", "png", "webp", "gif", "bmp"}
TEXTS = {"txt", "md", "csv", "html", "htm", "json", "log"}
MAX_PAGES = 60
MAX_ROWS = 200                                                   # of an Excel sheet in a preview
_CACHE = 300                                                     # pictures kept in memory (about 60 KB each)
_pdfium = threading.Lock()                                       # PDFium is not thread safe


def readable(fmt: str) -> bool:
    return fmt in {"pdf", "docx", "xlsx"} | IMAGES | TEXTS


def to_html(fmt: str, data: bytes) -> str:
    """The content of a file as the simple HTML of ``document_create``; '' when it has no text to read."""
    if fmt == "docx":
        from docx import Document
        out = []
        for el in Document(io.BytesIO(data)).iter_inner_content():
            if hasattr(el, "rows"):
                out.append(_table([[c.text for c in r.cells] for r in el.rows]))
            elif el.text.strip():
                style = (el.style.name or "") if el.style is not None else ""
                tag = "h1" if style == "Title" else f"h{min(3, int(style[-1]))}" if style.startswith("Heading ") and style[-1].isdigit() else "p"
                out.append(f"<{tag}>{escape(el.text)}</{tag}>")
        return "".join(out)
    if fmt == "xlsx":
        from openpyxl import load_workbook
        out = []
        for ws in load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets:
            rows = [["" if v is None else str(v) for v in row] for _, row in zip(range(MAX_ROWS), ws.iter_rows(values_only=True))]
            rows = [r for r in rows if any(r)]
            if rows:
                out.append(f"<h2>{escape(ws.title)}</h2>{_table(rows)}")
        return "".join(out)
    if fmt == "pdf":
        from pypdf import PdfReader
        return "".join(f"<p>{escape(line)}</p>" for p in PdfReader(io.BytesIO(data)).pages for line in (p.extract_text() or "").splitlines() if line.strip())
    if fmt == "csv":
        import csv
        text = _text(data)
        dialect = ";" if text[:2000].count(";") > text[:2000].count(",") else ","
        return _table([r for _, r in zip(range(MAX_ROWS), csv.reader(io.StringIO(text), delimiter=dialect)) if any(r)])
    if fmt in ("html", "htm"):
        return _text(data)
    if fmt in TEXTS:
        return "".join(f"<p>{escape(line)}</p>" for line in _text(data).splitlines() if line.strip())
    return ""


def _text(data: bytes) -> str:
    """UTF-8 as today's programs write it, else the Windows letters of the older ones."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def _table(rows: list[list[str]]) -> str:
    return "<table>" + "".join("<tr>" + "".join(f"<{t}>{escape(c)}</{t}>" for c in r) + "</tr>"
                               for n, r in enumerate(rows) for t in ["td" if n else "th"]) + "</table>"


def as_pdf(fmt: str, data: bytes, title: str, theme: str) -> bytes | None:
    if fmt == "pdf":
        return data
    blocks = parse(to_html(fmt, data)) if fmt not in IMAGES else []
    return render("pdf", blocks, title, theme) if blocks else None


class Pictures:
    """Pages as JPEG, kept in memory by file (a changed document is another file)."""

    def __init__(self):
        self._kept: OrderedDict[tuple, bytes] = OrderedDict()
        self._pdfs: OrderedDict[str, bytes | None] = OrderedDict()
        self._lock = threading.Lock()

    def _keep(self, box: OrderedDict, key, value, limit: int):
        with self._lock:
            box[key] = value
            while len(box) > limit:
                box.popitem(last=False)
        return value

    def _pdf(self, blob_id: str, fmt: str, load, title: str, theme: str) -> bytes | None:
        if blob_id in self._pdfs:
            return self._pdfs[blob_id]
        return self._keep(self._pdfs, blob_id, as_pdf(fmt, load(), title, theme), 6)

    def count(self, blob_id: str, fmt: str, load, title: str, theme: str) -> int:
        """How many pages can be looked at (0 = no preview for this kind of file)."""
        if not readable(fmt):
            return 0
        if fmt in IMAGES:
            return 1
        import pypdfium2
        pdf = self._pdf(blob_id, fmt, load, title, theme)
        if not pdf:
            return 0
        with _pdfium:
            doc = pypdfium2.PdfDocument(pdf)
            try:
                return min(MAX_PAGES, len(doc))
            finally:
                doc.close()

    def page(self, blob_id: str, fmt: str, load, title: str, theme: str, n: int = 0, width: int = 900) -> bytes | None:
        if not readable(fmt):
            return None
        width = max(120, min(1600, int(width)))
        key = (blob_id, n, width)
        if key in self._kept:
            return self._kept[key]
        from PIL import Image, ImageOps
        if fmt in IMAGES:
            im = ImageOps.exif_transpose(Image.open(io.BytesIO(load()))).convert("RGB")
            im.thumbnail((width, width * 2))
        else:
            import pypdfium2
            pdf = self._pdf(blob_id, fmt, load, title, theme)
            if not pdf:
                return None
            with _pdfium:
                doc = pypdfium2.PdfDocument(pdf)
                try:
                    if not 0 <= n < min(MAX_PAGES, len(doc)):
                        return None
                    page = doc[n]
                    im = page.render(scale=width / max(1.0, page.get_width())).to_pil().convert("RGB")
                finally:
                    doc.close()
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=82)
        return self._keep(self._kept, key, buf.getvalue(), _CACHE)
