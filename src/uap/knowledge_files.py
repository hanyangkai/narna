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
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from xml.etree import ElementTree


class _HTMLText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        text = data.strip()
        if text:
            self.parts.append(text)


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8", "utf-16", "latin-1"):
        try:
            return raw.decode(encoding)
        except Exception:
            continue
    return raw.decode("utf-8", errors="replace")


def _pdf_text(raw: bytes) -> str:
    chunks = re.findall(rb"\((?:\\.|[^\\)])*\)", raw)
    texts: list[str] = []
    for chunk in chunks:
        body = chunk[1:-1].decode("latin-1", errors="ignore")
        body = body.replace("\\n", "\n").replace("\\(", "(").replace("\\)", ")")
        if body.strip():
            texts.append(body)
    text = "\n".join(texts).strip()
    if len(text) < 8:
        raise ValueError("PDF text could not be extracted")
    return text


def _zip_xml_text(raw: bytes, member_suffix: str) -> str:
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        parts: list[str] = []
        for name in archive.namelist():
            if not name.endswith(member_suffix):
                continue
            xml = archive.read(name)
            root = ElementTree.fromstring(xml)
            parts.extend(node.text.strip() for node in root.iter() if node.text and node.text.strip())
    text = "\n".join(parts).strip()
    if not text:
        raise ValueError("document text could not be extracted")
    return text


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


def extract_text(filename: str, raw: bytes) -> dict[str, Any]:
    name = str(filename or "upload.txt")
    suffix = name.rsplit(".", 1)[-1].lower() if "." in name else "txt"
    if suffix in {"txt", "md", "markdown", "csv"}:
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
    elif suffix == "pdf":
        text = _pdf_text(raw)
    elif suffix == "docx":
        text = _zip_xml_text(raw, "word/document.xml")
    elif suffix in {"xlsx", "pptx"}:
        text = _zip_xml_text(raw, ".xml")
    elif suffix in {"png", "jpg", "jpeg", "webp", "tif", "tiff"}:
        text = _ocr_text(raw, suffix)
    else:
        raise ValueError("supported files: txt, md, csv, html, json, pdf, docx, xlsx, pptx, png, jpg, webp")
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("file contained no text")
    return {"filename": name, "text": cleaned[:50000], "kind": suffix}


def decode_upload(*, filename: str, text: str | None = None, content_base64: str | None = None) -> dict[str, Any]:
    if text and text.strip() and not content_base64:
        return extract_text(filename or "upload.txt", text.encode("utf-8"))
    if not content_base64:
        raise ValueError("text or contentBase64 is required")
    raw = base64.b64decode(content_base64)
    return extract_text(filename, raw)
