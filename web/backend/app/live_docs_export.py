"""Word, Excel and PDF files from the documents and sheets that people edit in the browser."""

from __future__ import annotations

import html
import io
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from uap.file_maker import _MOTTO, _UNSAFE_FORMULA, new_document
from uap.text_fold import fold

from .live_docs_sheet import outside_quotes, position

_FONTS = Path(__file__).with_name("live_docs_fonts")
_SAFE_LINK = re.compile(r"(?i)(?:https?://|mailto:|tel:)\S+")

# ------------------------------------------------------------------ reading the document

Run = dict[str, Any]


def _runs(token: Any) -> list[Run]:
    """The pieces of one line of text, each with its marks."""
    out: list[Run] = []
    marks = {"b": 0, "i": 0, "s": 0, "u": 0}
    link = ""
    for child in token.children or []:
        kind, text = child.type, child.content
        if kind in {"strong_open", "strong_close"}:
            marks["b"] += 1 if kind.endswith("open") else -1
        elif kind in {"em_open", "em_close"}:
            marks["i"] += 1 if kind.endswith("open") else -1
        elif kind in {"s_open", "s_close"}:
            marks["s"] += 1 if kind.endswith("open") else -1
        elif kind == "link_open":
            href = str(child.attrGet("href") or "")
            link = href if _SAFE_LINK.fullmatch(href) else ""
        elif kind == "link_close":
            link = ""
        elif kind == "html_inline":
            tag = text.lower().replace(" ", "")
            if tag in {"<u>", "</u>"}:
                marks["u"] = 1 if tag == "<u>" else 0
            elif tag in {"<br>", "<br/>"}:
                out.append({"text": "\n"})
            else:
                out.append({"text": text})
        elif kind == "hardbreak":
            out.append({"text": "\n"})
        elif kind == "softbreak":
            out.append({"text": " "})
        elif text:
            out.append({"text": text.replace("\u00a0", " "), "link": link, **{key: value > 0 for key, value in marks.items()}})
    return out


def read(text: str) -> list[dict[str, Any]]:
    """Blocks in order: heading, text, item, code, table, rule. A quote or list level is on the block."""
    from markdown_it import MarkdownIt

    # Written HTML other than <u> and <br> stays as visible text.
    tokens = MarkdownIt("commonmark").enable(["table", "strikethrough"]).disable("html_block").parse(text)
    out: list[dict[str, Any]] = []
    lists: list[dict[str, Any]] = []
    quote, label, table, row, heading = 0, "", None, [], 0
    for token in tokens:
        kind = token.type
        if kind in {"bullet_list_open", "ordered_list_open"}:
            lists.append({"number": int(token.attrGet("start") or 1) if kind[0] == "o" else None})
        elif kind in {"bullet_list_close", "ordered_list_close"}:
            lists.pop()
        elif kind == "list_item_open":
            number = lists[-1]["number"]
            label = "•" if number is None else f"{number}."
            if number is not None:
                lists[-1]["number"] = number + 1
        elif kind in {"blockquote_open", "blockquote_close"}:
            quote += 1 if kind.endswith("open") else -1
        elif kind == "heading_open":
            heading = int(token.tag[1])
        elif kind == "table_open":
            table = []
        elif kind == "tr_open":
            row = []
        elif kind == "tr_close" and table is not None:
            table.append(row)
        elif kind in {"th_open", "td_open"}:
            align = re.search(r"text-align:(\w+)", str(token.attrGet("style") or ""))
            row.append({"runs": [], "align": align[1] if align else ""})
        elif kind == "table_close":
            out.append({"type": "table", "rows": table or []})
            table = None
        elif kind == "inline":
            runs = _runs(token)
            if table is not None:
                row[-1]["runs"] = runs
                continue
            if heading:
                out.append({"type": "heading", "level": heading, "runs": runs})
                heading = 0
            elif lists:
                if label == "•" and runs and (task := re.match(r"\[([ xX])\]\s+", runs[0]["text"])):
                    runs[0]["text"], label = runs[0]["text"][task.end() :], "☐" if task[1] == " " else "☑"
                out.append({"type": "item", "depth": len(lists) - 1, "label": label, "runs": runs})
                label = ""
            else:
                out.append({"type": "text", "runs": runs, "quote": quote > 0})
        elif kind in {"fence", "code_block"}:
            out.append({"type": "code", "text": token.content.rstrip("\n")})
        elif kind == "hr":
            out.append({"type": "rule"})
    return out


def plain(runs: list[Run]) -> str:
    return "".join(run["text"] for run in runs).strip()


def _centered(block: dict[str, Any]) -> bool:
    return (block["type"] == "heading" and block["level"] == 1) or bool(_MOTTO.match(fold(plain(block["runs"]))))


# ------------------------------------------------------------------ Word


def _word_runs(paragraph: Any, runs: list[Run], bold: bool = False) -> None:
    from docx.opc.constants import RELATIONSHIP_TYPE
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import RGBColor

    for piece in runs:
        run = paragraph.add_run(piece["text"])
        run.bold, run.italic = (bold or piece.get("b")) or None, piece.get("i") or None
        run.underline, run.font.strike = (piece.get("u") or bool(piece.get("link"))) or None, piece.get("s") or None
        if piece.get("link"):
            run.font.color.rgb = RGBColor.from_string("0E7490")
            link = OxmlElement("w:hyperlink")
            link.set(qn("r:id"), paragraph.part.relate_to(piece["link"], RELATIONSHIP_TYPE.HYPERLINK, is_external=True))
            paragraph._p.replace(run._r, link)
            link.append(run._r)


def docx(title: str, text: str) -> bytes:
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt

    document = new_document()
    aligns = {"center": WD_ALIGN_PARAGRAPH.CENTER, "right": WD_ALIGN_PARAGRAPH.RIGHT}
    for block in read(text):
        kind = block["type"]
        if kind == "table":
            width = max(len(row) for row in block["rows"])
            table = document.add_table(rows=0, cols=width)
            table.style = "Table Grid"
            for number, row in enumerate(block["rows"]):
                cells = table.add_row().cells
                for column, cell in enumerate(row):
                    paragraph = cells[column].paragraphs[0]
                    paragraph.alignment = aligns.get(cell["align"])
                    paragraph.paragraph_format.space_after = Pt(2)
                    _word_runs(paragraph, cell["runs"], bold=number == 0)
            document.add_paragraph()
        elif kind == "rule":
            paragraph = document.add_paragraph()
            border, line = OxmlElement("w:pBdr"), OxmlElement("w:bottom")
            for key, value in (("val", "single"), ("sz", "6"), ("space", "1"), ("color", "94A3B8")):
                line.set(qn(f"w:{key}"), value)
            border.append(line)
            paragraph._p.get_or_add_pPr().append(border)
        elif kind == "code":
            run = document.add_paragraph().add_run(block["text"])
            run.font.name, run.font.size = "Courier New", Pt(10)
        elif kind == "heading":
            paragraph = document.add_heading("", level=min(4, block["level"]))
            _word_runs(paragraph, block["runs"], bold=True)
            if _centered(block):
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        else:
            paragraph = document.add_paragraph()
            if kind == "item":
                # The number is written as it is seen, so that it cannot run on into the next list.
                form = paragraph.paragraph_format
                form.left_indent, form.first_line_indent = Cm(0.8 * (block["depth"] + 1)), Cm(-0.6)
                form.tab_stops.add_tab_stop(form.left_indent)
                form.space_after = Pt(3)
                paragraph.add_run(f"{block['label']}\t")
            elif block["quote"]:
                paragraph.paragraph_format.left_indent = Cm(1)
            elif _centered(block):
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _word_runs(paragraph, block["runs"])
    document.core_properties.title, document.core_properties.author = title, ""
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


# ------------------------------------------------------------------ PDF


def _fonts() -> set[int]:
    """Load the fonts once and return the letters they have."""
    from reportlab.lib.fonts import addMapping
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    names = {(0, 0): "Regular", (1, 0): "Bold", (0, 1): "Italic", (1, 1): "BoldItalic"}
    if "Tinos-Regular" not in pdfmetrics.getRegisteredFontNames():
        for (bold, italic), name in names.items():
            pdfmetrics.registerFont(TTFont(f"Tinos-{name}", str(_FONTS / f"Tinos-{name}.ttf")))
            addMapping("Tinos", bold, italic, f"Tinos-{name}")
    return set(pdfmetrics.getFont("Tinos-Regular").face.charToGlyph)


def _markup(text: str, known: set[int]) -> str:
    text = text.replace("☐", "[ ]").replace("☑", "[x]").replace("\t", "    ")
    return html.escape("".join(ch for ch in text if ch == "\n" or ord(ch) in known), quote=True).replace("\n", "<br/>")


def _pdf_runs(runs: list[Run], known: set[int], bold: bool = False) -> str:
    out = []
    for run in runs:
        piece = _markup(run["text"], known)
        for key, tag in (("b", "b"), ("i", "i"), ("u", "u"), ("s", "strike")):
            if run.get(key) or (key == "b" and bold):
                piece = f"<{tag}>{piece}</{tag}>"
        if run.get("link"):
            piece = f'<a href="{html.escape(run["link"], quote=True)}" color="#0e7490"><u>{piece}</u></a>'
        out.append(piece)
    return "".join(out)


def _build(title: str, story: list[Any], landscape: bool = False) -> bytes:
    from reportlab.lib import pagesizes
    from reportlab.lib.units import cm
    from reportlab.platypus import SimpleDocTemplate, Spacer

    def footer(canvas: Any, page: Any) -> None:
        canvas.setFont("Tinos-Regular", 9)
        canvas.setFillGray(0.45)
        canvas.drawCentredString(page.pagesize[0] / 2, 1.1 * cm, str(canvas.getPageNumber()))

    buffer = io.BytesIO()
    size = pagesizes.landscape(pagesizes.A4) if landscape else pagesizes.A4
    side = 1.5 * cm if landscape else 2.2 * cm
    page = SimpleDocTemplate(buffer, pagesize=size, leftMargin=side, rightMargin=side, topMargin=2 * cm, bottomMargin=2 * cm, title=title, author="")
    page.build(story or [Spacer(1, 1)], onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


def _grid(rows: list[list[Any]], widths: list[float], header: bool, padding: int = 4) -> Any:
    from reportlab.lib import colors
    from reportlab.platypus import LongTable, TableStyle

    style = [
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#94a3b8")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), padding - 2), ("BOTTOMPADDING", (0, 0), (-1, -1), padding),
        ("LEFTPADDING", (0, 0), (-1, -1), padding), ("RIGHTPADDING", (0, 0), (-1, -1), padding),
    ]
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2f3f1")))
    return LongTable(rows, colWidths=widths, repeatRows=0, splitInRow=1, style=TableStyle(style))


def pdf(title: str, text: str) -> bytes:
    from reportlab.lib.enums import TA_CENTER, TA_RIGHT
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import HRFlowable, Paragraph, Spacer

    known = _fonts()
    base = ParagraphStyle("base", fontName="Tinos-Regular", fontSize=12.5, leading=17.5, spaceAfter=6)
    aligns = {"center": TA_CENTER, "right": TA_RIGHT}
    full, story = 21 * cm - 4.4 * cm - 12, []
    for block in read(text):
        kind = block["type"]
        if kind == "table":
            width = max(len(row) for row in block["rows"])
            weights = [max([4] + [min(40, len(plain(row[c]["runs"]))) for row in block["rows"] if c < len(row)]) for c in range(width)]
            size = 11.5 if width <= 6 else max(6.5, 11.5 - (width - 6))
            cell = ParagraphStyle("cell", parent=base, fontSize=size, leading=size * 1.3, spaceAfter=0)
            rows = [
                [Paragraph(_pdf_runs(item["runs"], known, bold=number == 0), ParagraphStyle("c", parent=cell, alignment=aligns.get(item["align"], 0))) for item in row]
                + [""] * (width - len(row))
                for number, row in enumerate(block["rows"])
            ]
            story += [_grid(rows, [full * weight / sum(weights) for weight in weights], True), Spacer(1, 8)]
        elif kind == "rule":
            story.append(HRFlowable(width="100%", thickness=0.7, color="#94a3b8", spaceBefore=4, spaceAfter=8))
        elif kind == "code":
            lines = _markup(block["text"], known).replace("  ", "&nbsp;&nbsp;")
            story.append(Paragraph(lines, ParagraphStyle("code", parent=base, fontSize=10.5, leading=14, leftIndent=10)))
        elif kind == "heading":
            size = {1: 17, 2: 14.5, 3: 13}.get(block["level"], 12.5)
            style = ParagraphStyle("h", parent=base, fontSize=size, leading=size * 1.35, spaceBefore=8, keepWithNext=1, alignment=TA_CENTER if _centered(block) else 0)
            story.append(Paragraph(_pdf_runs(block["runs"], known, bold=True), style))
        elif kind == "item":
            indent = 18 * (block["depth"] + 1)
            style = ParagraphStyle("li", parent=base, leftIndent=indent + 4, bulletIndent=indent - 12, spaceAfter=3)
            label = "" if block["label"] in {"•", ""} else _markup(block["label"], known)
            story.append(Paragraph(_pdf_runs(block["runs"], known), style, bulletText=label or ("•" if block["label"] else None)))
        else:
            style = ParagraphStyle("p", parent=base, leftIndent=18 if block["quote"] else 0, alignment=TA_CENTER if _centered(block) else 0)
            story.append(Paragraph(_pdf_runs(block["runs"], known), style))
    return _build(title, story)


def sheet_pdf(title: str, sheets: Any) -> bytes:
    """A PDF from what the browser shows: [{"name", "rows": [[text]], "right": [[bool]]}]. Only the browser computes."""
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import PageBreak, Paragraph, Spacer

    known, full, story, seen = _fonts(), 29.7 * cm - 3 * cm - 12, [], 0
    head = ParagraphStyle("h", fontName="Tinos-Bold", fontSize=14, leading=19, spaceAfter=6)
    for sheet in sheets if isinstance(sheets, list) else []:
        rows = [[str(cell)[:2000] for cell in row] for row in sheet.get("rows") or [] if isinstance(row, list)]
        width = max((len(row) for row in rows), default=0)
        seen += width * len(rows)
        if not width:
            continue
        if seen > 20_000:
            raise ValueError("too many cells")
        right = sheet.get("right") or []
        if story:
            story.append(PageBreak())
        story.append(Paragraph(_markup(str(sheet.get("name") or title)[:80], known), head))
        # A wide sheet goes on in a second table below, with at most ten columns in each.
        for start in range(0, width, 10):
            part = [row[start : start + 10] + [""] * (min(width, start + 10) - start - len(row[start : start + 10])) for row in rows]
            if not any(any(row) for row in part):
                continue
            columns = len(part[0])
            size = 11 if columns <= 6 else 9
            styles = [ParagraphStyle(name, fontName="Tinos-Regular", fontSize=size, leading=size * 1.3, alignment=align) for name, align in (("l", 0), ("r", TA_RIGHT))]
            weights = [max([5] + [min(34, len(row[c])) for row in part]) for c in range(columns)]
            cells = [
                [Paragraph(_markup(value, known), styles[bool(r < len(right) and start + c < len(right[r]) and right[r][start + c])]) for c, value in enumerate(row)]
                for r, row in enumerate(part)
            ]
            story += [_grid(cells, [full * weight / sum(weights) for weight in weights], True, 3), Spacer(1, 10)]
    return _build(title, story, landscape=True)


# ------------------------------------------------------------------ Excel

_EXCEL = {"number": "#,##0.##", "vnd": '#,##0 "₫"', "usd": '"$"#,##0.00', "percent": "0.0%", "date": "dd/mm/yyyy", "text": "@"}
# Excel keeps these under another name in the file and shows an error without it.
_NEWER = re.compile(r"\b(IFS|TEXTJOIN|CONCAT|XLOOKUP|MAXIFS|MINIFS)(?=\s*\()", re.I)


def _excel_value(cell: dict[str, Any]) -> tuple[Any, str]:
    from uap.file_maker import _number

    raw, form = cell.get("v", ""), cell.get("f", "")
    if form == "text" or not raw:
        return ("'" + raw if raw.startswith("=") else raw or None), _EXCEL.get(form, "")
    if raw.startswith("=") and len(raw) > 1:
        # A bracket is a link to another file.
        code = re.sub(r'"[^"]*"', "", raw)
        if _UNSAFE_FORMULA.search(code) or "[" in code:
            return "'" + raw, ""
        formula = outside_quotes(raw, lambda part: _NEWER.sub(lambda m: f"_xlfn.{m[1].upper()}", part.replace(";", ",")))
        return formula, _EXCEL.get(form, "")
    if date := re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", raw):
        try:
            return datetime(int(date[3]), int(date[2]), int(date[1])), _EXCEL["date"]
        except ValueError:
            return raw, ""
    if percent := re.fullmatch(r"(-?\d+(?:[.,]\d+)?)\s*%", raw):
        return float(percent[1].replace(",", ".")) / 100, _EXCEL["percent"]
    number = _number(raw)
    if number is None:
        return raw, ""
    if not form and raw.strip()[-1] in "đ₫dD":
        form = "vnd"
    return number, _EXCEL.get(form, "#,##0" if re.search(r"[.,]\d{3}\b", raw) else "")


def xlsx(title: str, content: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    book = Workbook()
    book.remove(book.active)
    line = Side(style="thin", color="D5DCE4")
    for sheet in json.loads(content)["sheets"]:
        page = book.create_sheet(sheet["name"])
        for address, cell in sheet["cells"].items():
            if position(address) is None:
                continue
            target = page[address]
            value, number_format = _excel_value(cell)
            target.value = value
            if isinstance(value, str) and value.startswith("'="):
                target.value, target.data_type = value[1:], "s"
            if number_format:
                target.number_format = number_format
            if cell.get("b") or cell.get("i"):
                target.font = Font(bold=bool(cell.get("b")), italic=bool(cell.get("i")))
            if cell.get("bg"):
                target.fill = PatternFill("solid", fgColor=cell["bg"][1:].upper())
            target.alignment = Alignment(horizontal=cell.get("a"), vertical="center", wrap_text="\n" in str(value or "") or None)
            target.border = Border(top=line, bottom=line, left=line, right=line)
        for index, width in sheet["widths"].items():
            page.column_dimensions[get_column_letter(int(index) + 1)].width = round(width / 7.5, 1)
    book.calculation.fullCalcOnLoad = True
    book.properties.title = title
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()
