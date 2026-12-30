"""Build real Word, Excel and PowerPoint files from one Markdown text."""

from __future__ import annotations

import io
import re
from typing import Any

from .text_fold import fold

FORMATS = {"xlsx", "docx", "pptx", "pdf", "html", "csv", "md"}
_MAX_EXTRA_ROWS = 500
_INK = "0F172A"
_ACCENT = "0F766E"

_INLINE = re.compile(r"(\*\*.+?\*\*|__.+?__|\*[^*\s][^*]*\*|`[^`]+`)")
_RULE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
# A sheet must only compute. These can fetch from the internet or start a program.
_UNSAFE_FORMULA = re.compile(r"(?i)\b(webservice|hyperlink|importxml|importdata|importhtml|importrange|dde|call|register)\b|\|")


def _one_blank(text: str) -> str:
    """A blank inside a blank, such as [giá: [số liệu của shop]], becomes one blank."""
    return re.sub(r"\[([^\[\]]*?)[\s:]*\[[^\[\]]*\]\]", lambda m: f"[{m[1]}]" if m[1].strip() else m[0], text)


def _plain(text: str) -> str:
    return re.sub(r"(\*\*|__|`)", "", str(text or "")).strip()


def _cells(line: str) -> list[str]:
    body = line.strip()
    body = body[1:] if body.startswith("|") else body
    body = body[:-1] if body.endswith("|") else body
    return [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", body)]


def blocks(text: str) -> list[dict[str, Any]]:
    """Split Markdown into headings, tables, list items, paragraphs, and page breaks."""
    text = _one_blank(str(text or ""))
    out: list[dict[str, Any]] = []
    lines = str(text or "").replace("\r\n", "\n").split("\n")
    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if not stripped or stripped.startswith("```"):
            index += 1
            continue
        if "|" in stripped and index + 1 < len(lines) and "-" in lines[index + 1] and _RULE.match(lines[index + 1]):
            rows = [_cells(stripped)]
            index += 2
            while index < len(lines) and "|" in lines[index]:
                rows.append(_cells(lines[index]))
                index += 1
            out.append({"type": "table", "rows": rows})
            continue
        if re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", stripped):
            out.append({"type": "break"})
        elif heading := re.match(r"^(#{1,6})\s+(.*)$", stripped):
            out.append({"type": "heading", "level": len(heading[1]), "text": _plain(heading[2])})
        elif bullet := re.match(r"^[-*•+]\s+(.*)$", stripped):
            out.append({"type": "bullet", "text": bullet[1], "depth": (len(line) - len(line.lstrip())) // 2})
        elif number := re.match(r"^\d+[.)]\s+(.*)$", stripped):
            out.append({"type": "number", "text": number[1], "label": stripped.split(maxsplit=1)[0]})
        else:
            out.append({"type": "text", "text": stripped})
        index += 1
    return out


def has_table(text: str) -> bool:
    return any(block["type"] == "table" and len(block["rows"]) > 1 for block in blocks(text))


# --- Excel ---------------------------------------------------------------------------------------


def _number(value: str) -> float | int | None:
    """Read 1200000, 1.200.000, 1,200,000 or 12,5. Codes such as 0901 stay text."""
    raw = value.strip().replace("\u00a0", "")
    raw = re.sub(r"(?i)\s*(đ|₫|vnd|vnđ)$", "", raw)
    if not re.fullmatch(r"-?\d[\d.,]*", raw) or re.fullmatch(r"0\d+", raw):
        return None
    if re.fullmatch(r"-?\d{1,3}([.,]\d{3})+", raw):
        return int(re.sub(r"[.,]", "", raw))
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    if re.fullmatch(r"-?\d+[.,]\d+", raw):
        return float(raw.replace(",", "."))
    return None


def _cell_value(value: str) -> Any:
    text = _plain(value)
    if text.startswith("="):
        return "'" + text if _UNSAFE_FORMULA.search(text) else text
    number = _number(text)
    if number is not None:
        return number
    if percent := re.fullmatch(r"(-?\d+(?:[.,]\d+)?)\s*%", text):
        return float(percent[1].replace(",", ".")) / 100
    return text


def _sheets(title: str, text: str) -> list[tuple[str, list[str], list[list[str]]]]:
    sheets: list[tuple[str, list[str], list[list[str]]]] = []
    name, notes = "", []
    for block in blocks(text):
        if block["type"] == "heading":
            name = block["text"]
        elif block["type"] == "table":
            sheets.append((name or (title if not sheets else f"Bảng {len(sheets) + 1}"), notes, block["rows"]))
            name, notes = "", []
        elif block["type"] != "break":
            notes.append(_plain(block["text"]))
    if sheets:
        if notes:
            sheets.append(("Ghi chú", [], [["Ghi chú"], *[[note] for note in notes]]))
        return sheets
    import csv

    lines = [line for line in str(text or "").splitlines() if line.strip() and not line.strip().startswith("```")]
    split = "\t" if any("\t" in line for line in lines) else ","
    return [(title, [], list(csv.reader(lines, delimiter=split)) or [[title]])]


def _sheet_name(name: str, used: set[str]) -> str:
    base = re.sub(r"[\[\]:*?/\\']", " ", _plain(name)).strip()[:28] or "Trang"
    label, count = base, 2
    while label.lower() in used:
        label, count = f"{base[:26]} {count}", count + 1
    used.add(label.lower())
    return label


def _is_total(row: list[str]) -> bool:
    """A closing row: it is named so in any cell, or it adds up the column above it."""
    if any(re.match(r"(tong|total)( cong)?$|cong$", fold(_plain(cell))) for cell in row):
        return True
    first = next((cell for cell in row if cell), "")
    return bool(re.match(r"(tong|total)\b", fold(_plain(first)))) or any(re.match(r"(?i)=\s*(sum|average|subtotal)\(", _plain(cell)) for cell in row)


def _over_rows(formula: str, last: int) -> str:
    """Point the column ranges of a total at rows 2 to last. A range into another sheet stays as written."""
    return re.sub(
        r"(?<![!A-Za-z'])(\$?[A-Z]{1,2}\$?)\d+:(\$?[A-Z]{1,2}\$?)\d+",
        lambda m: f"{m[1]}2:{m[2]}{last}" if m[1].strip("$") == m[2].strip("$") else m[0],
        formula,
    )


def xlsx(title: str, text: str, *, extra_rows: int = 0) -> bytes:
    from openpyxl import Workbook
    from openpyxl.formula.translate import Translator
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    book = Workbook()
    book.remove(book.active)
    used: set[str] = set()
    extra = max(0, min(int(extra_rows or 0), _MAX_EXTRA_ROWS))
    line = Side(style="thin", color="CBD5E1")
    for order, (name, _notes, rows) in enumerate(_sheets(title, text)):
        sheet = book.create_sheet(_sheet_name(name, used))
        width = max(len(row) for row in rows)
        header, body = rows[0], [row + [""] * (width - len(row)) for row in rows[1:]]
        # The header stays on row 1, so that the formulas the text gives point at the right cells.
        total = [body.pop()] if len(body) > 1 and _is_total(body[-1]) else []
        sheet.append([_plain(cell) for cell in header])
        for row in body:
            sheet.append([_cell_value(cell) for cell in row])
        last = len(body) + 1
        if extra and order == 0 and body:
            pattern = [_cell_value(cell) for cell in body[-1]]
            for offset in range(1, extra + 1):
                target = last + offset
                sheet.append(
                    [
                        Translator(value, origin=f"A{last}").translate_formula(f"A{target}")
                        if isinstance(value, str) and value.startswith("=")
                        else None
                        for value in pattern
                    ]
                )
            last += extra
        for row in total:
            values = [_cell_value(cell) for cell in row]
            if body:
                # The total covers all rows above it, the added ones too, and never itself.
                values = [
                    _over_rows(value, last)
                    if isinstance(value, str) and value.startswith("=")
                    else value
                    for value in values
                ]
            if not values[0]:
                values[0] = "Tổng"
            sheet.append(values)
            for cell in sheet[sheet.max_row]:
                cell.font = Font(bold=True)
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor=_ACCENT)
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        for cells in sheet.iter_rows(min_row=1, max_row=sheet.max_row, max_col=width):
            for cell in cells:
                cell.border = Border(top=line, bottom=line, left=line, right=line)
                source = body[0][cell.column - 1] if body else ""
                if cell.row > 1 and (isinstance(cell.value, (int, float)) or str(cell.value or "").startswith("=") or _number(_plain(source)) is not None):
                    percent = "%" in str(source) and not str(source).startswith("=")
                    cell.number_format = "0.0%" if percent else "#,##0.##" if isinstance(cell.value, float) else "#,##0"
        for column in range(1, width + 1):
            longest = max(
                [len(_plain(header[column - 1])) if column <= len(header) else 0]
                + [len(row[column - 1]) for row in body[:50] if not row[column - 1].startswith("=")]
            )
            sheet.column_dimensions[get_column_letter(column)].width = min(48, max(12, longest + 4))
        sheet.freeze_panes = "A2"
    book.calculation.fullCalcOnLoad = True
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


# --- Word ----------------------------------------------------------------------------------------


# The two lines that open every formal Vietnamese document, set in the middle.
_MOTTO = re.compile(r"cong hoa xa hoi chu nghia viet nam|doc lap\s*-\s*tu do")


def _add_runs(paragraph: Any, text: str) -> None:
    for part in _INLINE.split(str(text or "")):
        if not part:
            continue
        if part.startswith(("**", "__")) and len(part) > 4:
            paragraph.add_run(part[2:-2]).bold = True
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            paragraph.add_run(part[1:-1]).italic = True
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            paragraph.add_run(part[1:-1])
        else:
            paragraph.add_run(part)


def new_document() -> Any:
    """An empty A4 document in the style that Vietnamese offices use."""
    from docx import Document
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    document = Document()
    for section in document.sections:
        section.page_width, section.page_height = Cm(21), Cm(29.7)
        section.left_margin, section.right_margin = Cm(2.5), Cm(2)
        section.top_margin = section.bottom_margin = Cm(2)
    names = ["Normal", "Title", *[f"Heading {level}" for level in range(1, 5)]]
    for name in names:
        style = document.styles[name]
        style.font.name = "Times New Roman"
        style.font.color.rgb = RGBColor.from_string("000000")
        fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
        for key in list(fonts.attrib):
            if "Theme" in key or "theme" in key:
                del fonts.attrib[key]
        for key in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            fonts.set(qn(key), "Times New Roman")
    document.styles["Normal"].font.size = Pt(13)
    document.styles["Normal"].paragraph_format.space_after = Pt(6)
    for level, size in ((1, 16), (2, 14), (3, 13), (4, 13)):
        document.styles[f"Heading {level}"].font.size = Pt(size)
    return document


def docx(title: str, text: str) -> bytes:
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt

    document = new_document()
    parts = blocks(text)
    if any(part["type"] == "heading" and part["level"] == 1 for part in parts):
        pass  # The text brings its own title.
    elif not (parts and parts[0]["type"] == "heading" and fold(parts[0]["text"]) == fold(title)):
        parts.insert(0, {"type": "heading", "level": 0, "text": title})
    else:
        parts[0]["level"] = 0
    for block in parts:
        kind = block["type"]
        if kind == "heading":
            if block["level"] <= 1 or _MOTTO.match(fold(block["text"])):
                paragraph = document.add_paragraph()
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                run = paragraph.add_run(block["text"])
                run.bold, run.font.size = True, Pt(13 if _MOTTO.match(fold(block["text"])) else 16)
            else:
                document.add_heading(block["text"], level=min(4, block["level"]))
        elif kind == "table":
            rows = block["rows"]
            width = max(len(row) for row in rows)
            table = document.add_table(rows=0, cols=width)
            table.style = "Table Grid"
            for number, row in enumerate(rows):
                cells = table.add_row().cells
                for column in range(width):
                    paragraph = cells[column].paragraphs[0]
                    _add_runs(paragraph, re.sub(r"(?i)<br\s*/?>", "\n", row[column]) if column < len(row) else "")
                    if number == 0:
                        for run in paragraph.runs:
                            run.bold = True
            document.add_paragraph()
        elif kind == "bullet":
            _add_runs(document.add_paragraph(style="List Bullet 2" if block["depth"] else "List Bullet"), block["text"])
        elif kind == "number":
            # Keep the number as written. Automatic numbering would run on from one section into the next.
            paragraph = document.add_paragraph()
            paragraph.paragraph_format.left_indent = Cm(0.6)
            _add_runs(paragraph, f"{block['label']} {block['text']}")
        elif kind == "text":
            paragraph = document.add_paragraph()
            if _MOTTO.match(fold(_plain(block["text"]).strip("*"))):
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _add_runs(paragraph, block["text"])
    buffer = io.BytesIO()
    document.core_properties.title = title
    document.core_properties.author = ""
    document.save(buffer)
    return buffer.getvalue()


# --- PowerPoint ----------------------------------------------------------------------------------


def slides(title: str, text: str) -> list[dict[str, Any]]:
    """One slide per heading, or per block between two --- lines."""
    out: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for block in blocks(text):
        if block["type"] == "break":
            current = None
            continue
        if block["type"] == "heading" and (current is None or block["level"] <= 2 or not current["title"]):
            if current is None or current["items"] or current["title"]:
                current = {"title": "", "items": []}
                out.append(current)
            current["title"] = re.sub(r"(?i)^(?:(?:slide|trang)\s*)?\d+\s*[:.\-–—)]\s*", "", block["text"])
            continue
        if current is None:
            current = {"title": "", "items": []}
            out.append(current)
        current["items"].append(block)
    if out and not out[0]["items"] and fold(out[0]["title"]) == fold(title):
        out.pop(0)
    pages = [slide for slide in out if slide["title"] or slide["items"]]
    if not pages or not pages[0]["title"]:
        for page in pages[:1]:
            # Plain lines without a heading read better as points.
            page["items"] = [{**item, "type": "bullet"} if item["type"] == "text" else item for item in page["items"]]
        pages.insert(0, {"title": title, "items": []})
    return pages


def pptx(title: str, text: str) -> bytes:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR
    from pptx.oxml.ns import qn
    from pptx.util import Inches, Pt

    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    blank = deck.slide_layouts[6]

    def bar(slide: Any, x: float, y: float, w: float, h: float, color: str) -> None:
        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor.from_string(color)
        shape.line.fill.background()

    def write(frame: Any, value: str, size: int, *, bold: bool = False, color: str = _INK, first: bool = False, prefix: str = "", bullet: bool = False) -> None:
        paragraph = frame.paragraphs[0] if first else frame.add_paragraph()
        paragraph.space_after = Pt(10)
        if bullet:
            settings = paragraph._p.get_or_add_pPr()
            settings.set("marL", "342900")
            settings.set("indent", "-342900")
            mark = settings.makeelement(qn("a:buChar"), {"char": "•"})
            settings.append(mark)
        for part in _INLINE.split(prefix + str(value or "")):
            if not part:
                continue
            strong = part.startswith(("**", "__")) and len(part) > 4
            run = paragraph.add_run()
            run.text = re.sub(r"\*\*|__|`", "", part[1:-1] if part.startswith("*") and not strong else part)
            run.font.size, run.font.bold, run.font.name = Pt(size), bold or strong, "Arial"
            run.font.color.rgb = RGBColor.from_string(color)

    def box(slide: Any, x: float, y: float, w: float, h: float) -> Any:
        frame = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
        frame.word_wrap = True
        return frame

    pages = slides(title, text)
    for number, page in enumerate(pages, start=1):
        slide = deck.slides.add_slide(blank)
        items = page["items"]
        if number == 1:
            bar(slide, 0, 0, 13.333, 7.5, _ACCENT)
            frame = box(slide, 1, 1.9, 11.3, 2.2)
            frame.vertical_anchor = MSO_ANCHOR.BOTTOM
            write(frame, page["title"] or title, 44 if len(page["title"] or title) < 45 else 34, bold=True, color="FFFFFF", first=True)
            frame = box(slide, 1, 4.3, 11.3, 2.6)
            for order, item in enumerate(items[:5]):
                write(frame, item.get("text") or "", 20, color="E2F5F2", first=order == 0)
            continue
        bar(slide, 0, 0, 0.25, 7.5, _ACCENT)
        write(box(slide, 0.8, 0.45, 11.8, 1.0), page["title"], 32 if len(page["title"]) < 50 else 26, bold=True, first=True)
        table = next((item for item in items if item["type"] == "table"), None)
        words = [item for item in items if item["type"] != "table"]
        length = sum(len(str(item.get("text") or "")) for item in words)
        size = 24 if length < 320 and len(words) <= 5 else 20 if length < 620 and len(words) <= 8 else 16
        top = 1.6
        if words:
            frame = box(slide, 0.8, top, 11.8, 2.4 if table else 5.2)
            for order, item in enumerate(words[:14]):
                prefix = f"{item['label']} " if item["type"] == "number" else ""
                write(frame, item["text"], size, bold=item["type"] == "heading", first=order == 0, prefix=prefix, bullet=item["type"] == "bullet")
            top = 4.1
        if table:
            rows = table["rows"][:10]
            width = max(len(row) for row in rows)
            shape = slide.shapes.add_table(len(rows), width, Inches(0.8), Inches(top), Inches(11.8), Inches(0.42 * len(rows)))
            for r, row in enumerate(rows):
                for c in range(width):
                    cell = shape.table.cell(r, c)
                    write(cell.text_frame, row[c] if c < len(row) else "", 14, bold=r == 0, color="FFFFFF" if r == 0 else _INK, first=True)
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = RGBColor.from_string(_ACCENT if r == 0 else "F1F5F9" if r % 2 == 0 else "FFFFFF")
        write(box(slide, 12.3, 6.95, 0.8, 0.4), str(number), 12, color="64748B", first=True)
    buffer = io.BytesIO()
    deck.core_properties.title = title
    deck.save(buffer)
    return buffer.getvalue()


# --- What the person asked for -------------------------------------------------------------------

_ASKED = (
    ("xlsx", r"excel|xlsx|bang tinh|spreadsheet"),
    ("docx", r"(?:file|ban|bang|dang|sang|ra) word|docx|word (?:cho|de|file)|word\b"),
    ("pptx", r"slides?|power ?point|pptx|bai thuyet trinh|pitch deck"),
    ("pdf", r"(?:file|ban|dang|sang|ra) pdf|pdf (?:cho|de|file)|pdf\b"),
    ("csv", r"file csv|ra csv"),
)
_MAKE = r"\b(lam|tao|soan|xuat|viet|lap|thiet ke|dung|chuyen|make|create|build|export|write|prepare|cho (?:anh|chi|em|minh|toi) (?:xin )?(?:\d+ |mot )?(?:file|bo|cai|bang))\b"
_NOT_MAKE = r"\b(lam sao|lam the nao|cach (?:lam|tao|dung|viet)|the nao|how (?:to|do|can)|la gi|what is|doc (?:giup |ho )?(?:file|cai|bo)|tom tat (?:file|bo|slide)|(?:file|bo|bang) (?:excel|word|pdf|slides?|tinh)? ?(?:nay|dinh kem|o tren|kia))\b"


def wanted_format(message: str) -> str | None:
    """The kind of file a message asks for. None when it only talks about a file."""
    text = fold(message)[:1500]
    if not re.search(_MAKE, text) or re.search(_NOT_MAKE, text):
        return None
    for name, words in _ASKED:
        if re.search(rf"\b(?:{words})\b", text):
            return name
    return None


_CLAIM = re.compile(
    r"\b(?:da|vua)\s+(?:\w+\s+){0,4}?(?:tao|luu|xuat|tai len|dinh kem|gui kem)\b[^.!?]{0,80}\b(?:file|tep|workspace|khong gian lam viec)\b"
    r"|\bi(?:'ve| have)?\s+(?:created|saved|exported|attached)\b[^.!?]{0,60}\bfile\b"
)


def claims_file(answer: str) -> bool:
    """True when the answer says a file was already made or saved."""
    return bool(_CLAIM.search(fold(answer)))
