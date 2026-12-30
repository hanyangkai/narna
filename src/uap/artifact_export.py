"""Export a saved artifact as markdown, HTML, CSV, PDF, or Office files."""

from __future__ import annotations

import csv
import html
import io
import re
import zipfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def text_pdf(title: str, text: str) -> bytes:
    lines = [title, ""] + str(text or "").splitlines()
    content_lines = ["BT", "/F1 11 Tf", "50 780 Td", "14 TL"]
    for line in lines[:48]:
        content_lines.append(f"({_pdf_escape(line[:110])}) '")
    content_lines.append("ET")
    stream = "\n".join(content_lines).encode("latin-1", errors="replace")
    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        b"4 0 obj << /Length " + str(len(stream)).encode() + b" >> stream\n" + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode())
    out.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        out.extend(f"{offset:010d} 00000 n \n".encode())
    out.extend(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(out)


_OFFICE = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}


def _built(kind: str, title: str, text: str, extra_rows: int) -> bytes | None:
    """Formatted Office file. None when the libraries are not installed, as in the small desktop build."""
    if kind not in _OFFICE:
        return None
    from . import file_maker

    try:
        if kind == "xlsx":
            return file_maker.xlsx(title, text, extra_rows=extra_rows)
        return file_maker.docx(title, text) if kind == "docx" else file_maker.pptx(title, text)
    except ImportError:
        return None


_KIT_TAG = re.compile(r"<script\b[^>]*\bsrc\s*=\s*[\"']?[^\"'\s>]*visual-kit\.js[^>]*>\s*</script\s*>", re.I)


def visual_kit() -> str:
    """The player and the MP4, GIF, and STL writers for pages that move or show 3D."""
    return (Path(__file__).parent / "visual_kit.js").read_text(encoding="utf-8")


def with_kit(page: str) -> str:
    """Writes the kit into a page that names it, so the file also works as a download and in a shared app, which may not load other sites."""
    if not _KIT_TAG.search(page):
        return page
    code = f"<script>\n{visual_kit()}</script>"
    return _KIT_TAG.sub("", _KIT_TAG.sub(lambda _found: code, page, count=1))


def export_artifact(artifact: dict[str, Any], fmt: str) -> tuple[bytes, str, str]:
    title = str(artifact.get("title") or "artifact")
    text = str(artifact.get("text") or "")
    kind = str(fmt or "md").lower()
    built = _built(kind, title, text, int(artifact.get("extraRows") or 0))
    if built is not None:
        return built, _OFFICE[kind], f"{title}.{kind}"
    if kind in {"md", "markdown"}:
        body = f"# {title}\n\n{text}\n".encode("utf-8")
        return body, "text/markdown; charset=utf-8", f"{title}.md"
    if kind == "html" and "<html" in text.lower():
        page = text.split("```html", 1)[-1].split("```", 1)[0] if "```html" in text else text
        return with_kit(page.strip()).encode("utf-8"), "text/html; charset=utf-8", f"{title}.html"
    if kind == "html":
        body = (
            "<!doctype html><html><head><meta charset='utf-8'><title>"
            + html.escape(title)
            + "</title></head><body><h1>"
            + html.escape(title)
            + "</h1><pre>"
            + html.escape(text)
            + "</pre></body></html>"
        ).encode("utf-8")
        return body, "text/html; charset=utf-8", f"{title}.html"
    if kind == "csv" and artifact.get("kind", "csv") == "csv" and ("," in text or "|" in text):
        from .file_maker import blocks

        table = next((block["rows"] for block in blocks(text) if block["type"] == "table"), None)
        buffer = io.StringIO()
        if table:
            csv.writer(buffer).writerows(table)
        # The mark at the start makes Excel read the Vietnamese letters correctly.
        body = (buffer.getvalue() or text).encode("utf-8-sig")
        return body, "text/csv; charset=utf-8", f"{title}.csv"
    if kind == "csv":
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["title", "line"])
        for line in text.splitlines() or [""]:
            writer.writerow([title, line])
        return buffer.getvalue().encode("utf-8"), "text/csv; charset=utf-8", f"{title}.csv"
    if kind == "pdf":
        return text_pdf(title, text), "application/pdf", f"{title}.pdf"
    if kind == "docx":
        return _docx(title, text), "application/vnd.openxmlformats-officedocument.wordprocessingml.document", f"{title}.docx"
    if kind == "xlsx":
        return _xlsx(title, text), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"{title}.xlsx"
    if kind == "pptx":
        return _pptx(title, text), "application/vnd.openxmlformats-officedocument.presentationml.presentation", f"{title}.pptx"
    if kind in {"svg", "chart"}:
        return chart_svg(title, text), "image/svg+xml", f"{title}.svg"
    if kind == "diagram":
        return diagram_svg(title, text), "image/svg+xml", f"{title}.svg"
    if kind == "dashboard":
        return dashboard_html(title, text), "text/html; charset=utf-8", f"{title}.html"
    if kind in {"zip", "code"}:
        return code_zip(title, text), "application/zip", f"{title}.zip"
    raise ValueError("format must be md, html, csv, pdf, docx, xlsx, pptx, svg, diagram, dashboard, or zip")


def chart_svg(title: str, text: str) -> bytes:
    values: list[tuple[str, float]] = []
    for line in str(text or "").splitlines():
        parts = [part.strip() for part in line.replace(":", ",").split(",") if part.strip()]
        if len(parts) < 2:
            continue
        try:
            values.append((parts[0][:24], float(parts[-1])))
        except ValueError:
            continue
    if not values:
        values = [("nội dung", float(max(1, len(str(text or "").split()))))]
    peak = max(value for _label, value in values) or 1.0
    bars = []
    for index, (label, value) in enumerate(values[:8]):
        height = int(140 * (value / peak))
        x = 40 + index * 50
        y = 180 - height
        bars.append(
            f'<rect x="{x}" y="{y}" width="32" height="{height}" fill="#1d4e89"/>'
            f'<text x="{x}" y="198" font-size="10">{html.escape(label)}</text>'
        )
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="480" height="220">'
        f'<text x="16" y="24" font-size="16">{html.escape(title)}</text>'
        + "".join(bars)
        + "</svg>"
    )
    return svg.encode("utf-8")


def diagram_svg(title: str, text: str) -> bytes:
    edges: list[tuple[str, str]] = []
    for line in str(text or "").splitlines():
        if "->" not in line:
            continue
        left, right = line.split("->", 1)
        start = " ".join(left.split())[:24]
        end = " ".join(right.split())[:24]
        if start and end:
            edges.append((start, end))
    if not edges:
        edges = [("Bắt đầu", " ".join(str(text or title).split())[:24] or "Bước")]
    height = 48 + len(edges[:8]) * 36
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="520" height="{height}">',
        f'<text x="16" y="24" font-size="16">{html.escape(title)}</text>',
    ]
    for index, (start, end) in enumerate(edges[:8]):
        y = 48 + index * 36
        parts.append(f'<rect x="16" y="{y}" width="180" height="28" rx="4" fill="#e2e8f0"/>')
        parts.append(f'<text x="24" y="{y + 18}" font-size="12">{html.escape(start)}</text>')
        parts.append(f'<text x="210" y="{y + 18}" font-size="12">→</text>')
        parts.append(f'<rect x="240" y="{y}" width="180" height="28" rx="4" fill="#dbeafe"/>')
        parts.append(f'<text x="248" y="{y + 18}" font-size="12">{html.escape(end)}</text>')
    parts.append("</svg>")
    return "".join(parts).encode("utf-8")


def dashboard_html(title: str, text: str) -> bytes:
    rows = []
    for line in str(text or "").splitlines():
        cells = [html.escape(part.strip()) for part in line.split("|") if part.strip()]
        if cells:
            rows.append("<tr>" + "".join(f"<td>{cell}</td>" for cell in cells) + "</tr>")
    table = "<table border='1' cellpadding='6'>" + "".join(rows or ["<tr><td>Chưa có số liệu</td></tr>"]) + "</table>"
    chart = chart_svg(title, text).decode("utf-8")
    body = (
        "<!doctype html><html><head><meta charset='utf-8'><title>"
        + html.escape(title)
        + "</title></head><body><h1>"
        + html.escape(title)
        + "</h1>"
        + table
        + chart
        + "</body></html>"
    )
    return body.encode("utf-8")


def code_zip(title: str, text: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("README.md", f"# {title}\n\n{text}\n")
        current = "main.txt"
        block: list[str] = []
        in_block = False
        for line in str(text or "").splitlines():
            if line.startswith("```"):
                if in_block:
                    archive.writestr(current, "\n".join(block) + "\n")
                    block = []
                    in_block = False
                else:
                    lang = line.strip("`").strip() or "txt"
                    current = f"snippet.{lang[:12]}"
                    in_block = True
                continue
            if in_block:
                block.append(line)
        if in_block and block:
            archive.writestr(current, "\n".join(block) + "\n")
    return buffer.getvalue()



def _zip(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _docx(title: str, text: str) -> bytes:
    paragraphs = "".join(
        f"<w:p><w:r><w:t xml:space=\"preserve\">{escape(line)}</w:t></w:r></w:p>"
        for line in [title, "", *str(text or "").splitlines()]
    )
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{paragraphs}</w:body></w:document>"
    )
    return _zip(
        {
            "[Content_Types].xml": (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                '<Override PartName="/word/document.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                "</Types>"
            ),
            "_rels/.rels": (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                "</Relationships>"
            ),
            "word/document.xml": document,
        }
    )


def _col(index: int) -> str:
    name = ""
    current = index + 1
    while current:
        current, rem = divmod(current - 1, 26)
        name = chr(65 + rem) + name
    return name


def _xlsx(title: str, text: str) -> bytes:
    lines = [line for line in str(text or "").splitlines() if line.strip()] or [""]
    parsed = []
    for line in lines:
        if "\t" in line:
            parsed.append([cell.strip() for cell in line.split("\t")])
        elif "," in line:
            parsed.append([cell.strip() for cell in line.split(",")])
        else:
            parsed.append([title, line])
    width = max(len(row) for row in parsed)
    header = [f"c{index}" for index in range(1, width + 1)]
    rows = [header, *[row + [""] * (width - len(row)) for row in parsed]]
    sheet_rows = []
    for index, row in enumerate(rows, start=1):
        cells = "".join(
            f'<c r="{_col(col)}{index}" t="inlineStr"><is><t>{escape(str(value))}</t></is></c>'
            for col, value in enumerate(row)
        )
        sheet_rows.append(f'<row r="{index}">{cells}</row>')
    sheet = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{''.join(sheet_rows)}</sheetData></worksheet>"
    )
    return _zip(
        {
            "[Content_Types].xml": (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                "</Types>"
            ),
            "_rels/.rels": (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                "</Relationships>"
            ),
            "xl/workbook.xml": (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Artifact" sheetId="1" r:id="rId1"/></sheets></workbook>'
            ),
            "xl/_rels/workbook.xml.rels": (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                "</Relationships>"
            ),
            "xl/worksheets/sheet1.xml": sheet,
        }
    )


def _shape(shape_id: int, name: str, x: int, y: int, cx: int, cy: int, paragraphs: str) -> str:
    return (
        "<p:sp><p:nvSpPr>"
        f"<p:cNvPr id=\"{shape_id}\" name=\"{escape(name)}\"/>"
        "<p:cNvSpPr txBox=\"1\"/><p:nvPr/></p:nvSpPr>"
        "<p:spPr><a:xfrm>"
        f"<a:off x=\"{x}\" y=\"{y}\"/><a:ext cx=\"{cx}\" cy=\"{cy}\"/>"
        "</a:xfrm><a:prstGeom prst=\"rect\"><a:avLst/></a:prstGeom></p:spPr>"
        f"<p:txBody><a:bodyPr wrap=\"square\"/><a:lstStyle/>{paragraphs}</p:txBody></p:sp>"
    )


def _run(text: str, size: int, bold: bool = False) -> str:
    weight = ' b="1"' if bold else ""
    return (
        f"<a:r><a:rPr lang=\"vi-VN\" sz=\"{size}\"{weight} dirty=\"0\">"
        "<a:solidFill><a:srgbClr val=\"0F172A\"/></a:solidFill>"
        "<a:latin typeface=\"Calibri\"/></a:rPr>"
        f"<a:t>{escape(text)}</a:t></a:r>"
    )


def _slide_xml(title: str, body: str, *, cover: bool = False) -> str:
    lines = [line.strip(" -*\t") for line in str(body or "").splitlines() if line.strip()] or [str(body or "").strip()]
    if cover:
        paragraphs = f"<a:p>{_run(title, 3600, True)}</a:p>"
        if lines and lines[0]:
            paragraphs += f"<a:p>{_run(lines[0][:180], 1800)}</a:p>"
        shapes = _shape(2, "Title", 685800, 1600200, 7772400, 2286000, paragraphs)
    else:
        bullets = "".join(
            "<a:p><a:pPr marL=\"342900\" indent=\"-228600\"><a:buFont typeface=\"Arial\"/><a:buChar char=\"•\"/></a:pPr>"
            f"{_run(line[:180], 1800)}</a:p>"
            for line in lines[:8]
        ) or f"<a:p>{_run(title, 1800)}</a:p>"
        shapes = (
            _shape(2, "Title", 457200, 274320, 8229600, 914400, f"<a:p>{_run(title, 2800, True)}</a:p>")
            + _shape(3, "Body", 457200, 1371600, 8229600, 3200400, bullets)
        )
    accent = (
        "<p:sp><p:nvSpPr><p:cNvPr id=\"4\" name=\"Accent\"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>"
        "<p:spPr><a:xfrm><a:off x=\"0\" y=\"0\"/><a:ext cx=\"9144000\" cy=\"114300\"/></a:xfrm>"
        "<a:prstGeom prst=\"rect\"><a:avLst/></a:prstGeom>"
        "<a:solidFill><a:srgbClr val=\"0F766E\"/></a:solidFill></p:spPr>"
        "<p:txBody><a:bodyPr/><a:lstStyle/><a:p/></p:txBody></p:sp>"
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        "<p:cSld><p:spTree>"
        "<p:nvGrpSpPr><p:cNvPr id=\"1\" name=\"\"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>"
        "<p:grpSpPr/>"
        f"{accent}{shapes}"
        "</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>"
    )


def _pptx(title: str, text: str) -> bytes:
    chunks = [part.strip() for part in str(text or "").split("\n\n") if part.strip()] or [str(text or "")]
    slides = [title] + chunks[:7]
    files = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
            + "".join(
                f'<Override PartName="/ppt/slides/slide{index}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
                for index in range(1, len(slides) + 1)
            )
            + "</Types>"
        ),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
            "</Relationships>"
        ),
        "ppt/presentation.xml": (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            "<p:sldIdLst>"
            + "".join(
                f'<p:sldId id="{255 + index}" r:id="rId{index}"/>' for index in range(1, len(slides) + 1)
            )
            + "</p:sldIdLst><p:sldSz cx=\"9144000\" cy=\"5143500\"/></p:presentation>"
        ),
        "ppt/_rels/presentation.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(
                f'<Relationship Id="rId{index}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{index}.xml"/>'
                for index in range(1, len(slides) + 1)
            )
            + "</Relationships>"
        ),
    }
    for index, chunk in enumerate(slides, start=1):
        lines = [line.strip(" -*\t") for line in chunk.splitlines() if line.strip()]
        if index == 1:
            files["ppt/slides/slide1.xml"] = _slide_xml(title, chunks[0] if chunks else "", cover=True)
            continue
        heading = lines[0][:80] if lines else f"{title} ({index})"
        body = "\n".join(lines[1:] if len(lines) > 1 else lines)[:800]
        files[f"ppt/slides/slide{index}.xml"] = _slide_xml(heading, body or " ".join(chunk.split())[:500])
    return _zip(files)
