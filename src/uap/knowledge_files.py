"""Parse uploaded knowledge files into plain text."""

from __future__ import annotations

import base64
import csv
import io
import json
import re
import shutil
import subprocess
import tempfile
import zipfile
from collections.abc import Callable
from datetime import datetime, time
from html.parser import HTMLParser
from pathlib import Path
from typing import IO, Any


class _HTMLText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        text = data.strip()
        if text:
            self.parts.append(text)


def _decode(raw: bytes) -> str:
    for encoding in ("utf-16",) if raw[:2] in {b"\xff\xfe", b"\xfe\xff"} else ("utf-8-sig", "cp1258", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


# ------------------------------------------------------------------ Office files and PDF. Each reader takes a path or an open file.

Source = Path | IO[bytes]
MAX_UNPACKED = 60_000_000


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value == int(value):
        return str(int(value))
    if isinstance(value, datetime) and value.time() == time():
        value = value.date()
    return " ".join(str(value).replace("|", "/").split())


def sheet_text(source: Source, *, numbered: bool = False) -> str:
    """Rows as "a | b | c". A row with one filled cell is a title, so it stands alone and does not break the table under it."""
    from openpyxl import load_workbook

    book = load_workbook(source, read_only=True, data_only=True)
    try:
        parts: list[str] = []
        for sheet in book.worksheets:
            parts.append(f"## Sheet {sheet.title}")
            sheet.reset_dimensions()  # Some programs save a wrong size, and the rows past it would be lost.
            rows = [(number, [_cell(value) for value in row]) for number, row in enumerate(sheet.iter_rows(values_only=True), 1)]
            rows = [(number, cells) for number, cells in rows if any(cells)]
            used = [column for column in range(max((len(cells) for _number, cells in rows), default=0)) if any(len(cells) > column and cells[column] for _number, cells in rows)]
            for number, cells in rows:
                filled = [cell for cell in cells if cell]
                line = filled[0] if len(filled) == 1 else " | ".join(cells[column] if column < len(cells) else "" for column in used)
                parts.append(f"{number}: {line}" if numbered else line)
        return "\n".join(parts) if len(parts) > len(book.worksheets) else ""
    finally:
        book.close()


def doc_text(source: Source) -> str:
    from docx import Document
    from docx.table import Table

    parts: list[str] = []
    for block in Document(source).iter_inner_content():
        if isinstance(block, Table):
            parts.extend(" | ".join(_cell(cell.text) for cell in row.cells) for row in block.rows)
        elif block.text.strip():
            parts.append(block.text)
    return "\n".join(parts)


def slides_text(source: Source) -> str:
    from pptx import Presentation

    parts: list[str] = []
    for number, slide in enumerate(Presentation(source).slides, 1):
        parts.append(f"## Slide {number}")
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                parts.append(shape.text_frame.text)
            if getattr(shape, "has_table", False) and shape.has_table:
                parts.extend(" | ".join(_cell(cell.text) for cell in row.cells) for row in shape.table.rows)
    return "\n".join(parts)


class OnlyPictures(ValueError):
    """The file holds pictures of text and no text."""


def pdf_text(source: Source) -> str:
    from pypdf import PdfReader

    reader = PdfReader(source)
    if reader.is_encrypted and not reader.decrypt(""):
        raise ValueError("The PDF has a password.")
    pages = [page.extract_text() or "" for page in reader.pages]
    letters = sum(len("".join(page.split())) for page in pages)
    # A scanned page can still carry a stamp or a page number as text.
    if not letters or (letters < 20 * len(pages) and any(page.images.keys() for page in reader.pages)):
        raise OnlyPictures("The PDF holds only pictures of pages, so there is no text to read.")
    return "\n".join(f"## Page {number}\n{page}" for number, page in enumerate(pages, 1))


READERS: dict[str, Callable[[Any], str]] = {"xlsx": sheet_text, "xlsm": sheet_text, "docx": doc_text, "pptx": slides_text, "pdf": pdf_text}


def check_office_file(raw: bytes) -> None:
    """Office files are zip files. Refuses one that unpacks to too much, or that defines XML entities."""
    if raw[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise ValueError("old or locked file")  # .doc, .xls, or a file with a password
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            parts = archive.infolist()
            if len(parts) > 5000 or sum(part.file_size for part in parts) > MAX_UNPACKED:
                raise ValueError("the file is too large")
            for part in parts:
                if part.filename.lower().endswith((".xml", ".rels")) and b"<!DOCTYPE" in archive.read(part).replace(b"\0", b"").upper():
                    raise ValueError("the file could not be read")
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError) as exc:
        raise ValueError("the file could not be read") from exc


def _file_text(suffix: str, raw: bytes) -> str:
    if suffix != "pdf":
        check_office_file(raw)
    try:
        return READERS[suffix](io.BytesIO(raw))
    except (ValueError, MemoryError, ImportError):
        raise
    except Exception as exc:  # noqa: BLE001 - a broken file fails in many ways inside the readers
        raise ValueError("the file could not be read") from exc


def _ocr_text(raw: bytes, suffix: str) -> str:
    binary = shutil.which("tesseract")
    if not binary:
        raise ValueError("OCR is unavailable because tesseract is not installed")
    with tempfile.TemporaryDirectory() as tmp:
        image = Path(tmp) / f"upload.{suffix}"
        image.write_bytes(raw)
        completed = subprocess.run(
            [binary, str(image), "stdout", "-l", "eng"],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    text = (completed.stdout or "").strip()
    if completed.returncode != 0 or len(text) < 2:
        raise ValueError("image text could not be extracted")
    return text


MAX_TEXT = 50000
CUT = "[Only the first part of this file is below.]"


def fit(text: str) -> str:
    """A long file loses its end. The totals are taken first, so that they still cover every row."""
    if len(text) <= MAX_TEXT:
        return text
    from .table_facts import table_facts

    facts = table_facts("", [{"name": "the whole file", "text": text}])
    head = CUT + (f"\nExact totals over the whole file:\n{facts}" if facts else "") + "\n\n"
    return head + text[: MAX_TEXT - len(head)]


def extract_text(filename: str, raw: bytes) -> dict[str, Any]:
    name = str(filename or "upload.txt")
    suffix = name.rsplit(".", 1)[-1].lower() if "." in name else "txt"
    if suffix in {"txt", "md", "markdown", "csv", "tsv", "yaml", "yml"}:
        text = _decode(raw)
        if suffix == "csv":
            rows = list(csv.reader(io.StringIO(text)))
            text = "\n".join(" | ".join(cell.strip() for cell in row) for row in rows)
    elif suffix in {"html", "htm"}:
        parser = _HTMLText()
        parser.feed(_decode(raw))
        text = "\n".join(parser.parts)
    elif suffix == "json":
        text = json.dumps(json.loads(_decode(raw)), ensure_ascii=False, indent=2)
    elif suffix in READERS:
        text = _file_text(suffix, raw)
    elif suffix in {"png", "jpg", "jpeg", "webp", "tif", "tiff"}:
        text = _ocr_text(raw, suffix)
    else:
        raise ValueError("supported files: txt, md, csv, html, json, pdf, docx, xlsx, pptx, png, jpg, webp")
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("file contained no text")
    return {"filename": name, "text": fit(cleaned), "kind": suffix}


def decode_upload(*, filename: str, text: str | None = None, content_base64: str | None = None) -> dict[str, Any]:
    if text and text.strip() and not content_base64:
        return extract_text(filename or "upload.txt", text.encode("utf-8"))
    if not content_base64:
        raise ValueError("text or contentBase64 is required")
    raw = base64.b64decode(content_base64)
    return extract_text(filename, raw)
