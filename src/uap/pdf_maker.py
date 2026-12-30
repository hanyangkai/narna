"""Build a real PDF from the same Markdown that makes the Word file: any length, Vietnamese letters included."""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

from .file_maker import _ACCENT, _INLINE, _INK, _MOTTO, _number, _is_total, _plain, blocks
from .text_fold import fold

_FONTS = Path(__file__).parent / "fonts"
_LINE = 6.2


def _rgb(color: str) -> tuple[int, int, int]:
    return int(color[:2], 16), int(color[2:4], 16), int(color[4:], 16)


def _runs(pdf: Any, text: str) -> None:
    for part in _INLINE.split(str(text or "")):
        bold = part.startswith(("**", "__")) and len(part) > 4
        if not bold and len(part) > 2 and part[0] == part[-1] and part[0] in "*`":
            part = part[1:-1]
        pdf.set_font(style="B" if bold else "")
        pdf.write(_LINE, part[2:-2] if bold else part)
    pdf.set_font(style="")
    pdf.ln(_LINE)


def _table(pdf: Any, rows: list[list[str]]) -> None:
    from fpdf.enums import TableBordersLayout
    from fpdf.fonts import FontFace

    width = max(len(row) for row in rows)
    rows = [[_plain(re.sub(r"(?i)<br\s*/?>", "\n", cell)) for cell in row] + [""] * (width - len(row)) for row in rows]
    # A column gets room for its longest word first, then for its text.
    share = [
        max(6, min(40, max(len(row[c]) for row in rows)), max(len(w) for row in rows for w in (row[c].split() or [""])) * 1.15)
        for c in range(width)
    ]
    numeric = [len(rows) > 1 and all(_number(row[c]) is not None or not row[c] for row in rows[1:]) for c in range(width)]
    pdf.set_font(size=9 if width > 5 else 10)
    pdf.set_draw_color(203, 213, 225)
    with pdf.table(
        col_widths=share,
        text_align=["RIGHT" if right else "LEFT" for right in numeric],
        line_height=5.4,
        padding=1.4,
        borders_layout=TableBordersLayout.ALL,
        headings_style=FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=_rgb(_ACCENT)),
    ) as table:
        for number, cells in enumerate(rows):
            style = FontFace(emphasis="BOLD") if number and number == len(rows) - 1 and _is_total(cells) else None
            row = table.row(style=style)
            for cell in cells:
                row.cell(cell)
    pdf.set_font(size=11)
    pdf.ln(3)


def pdf(title: str, text: str, *, picture: bytes | None = None) -> bytes:
    """The document as PDF on A4. picture is a PNG, such as a payment code, that closes the document."""
    from fpdf import FPDF

    class Paper(FPDF):
        def footer(self) -> None:
            self.set_y(-13)
            self.set_font(size=9)
            self.set_text_color(100, 116, 139)
            self.cell(0, 6, f"{self.page_no()}/{{nb}}", align="R")

    paper = Paper(format="A4")
    paper.add_font("main", "", _FONTS / "BeVietnamPro-Regular.ttf")
    paper.add_font("main", "B", _FONTS / "BeVietnamPro-Bold.ttf")
    paper.add_font("signs", "", _FONTS / "DejaVuSans.ttf")
    paper.set_fallback_fonts(["signs"], exact_match=False)
    paper.set_margins(20, 18, 18)
    paper.set_auto_page_break(True, margin=18)
    paper.set_title(title)
    paper.set_font("main", size=11)
    paper.add_page()
    paper.set_text_color(*_rgb(_INK))

    parts = blocks(text)
    if not any(part["type"] == "heading" and part["level"] == 1 for part in parts):
        if parts and parts[0]["type"] == "heading" and fold(parts[0]["text"]) == fold(title):
            parts[0]["level"] = 1
        else:
            parts.insert(0, {"type": "heading", "level": 1, "text": title})
    left = paper.l_margin
    for block in parts:
        kind = block["type"]
        if kind == "table":
            _table(paper, block["rows"])
            continue
        if kind == "break":
            paper.ln(3)
            continue
        motto = bool(_MOTTO.match(fold(_plain(block["text"]).strip("*"))))
        if kind == "heading" or motto:
            size = 11 if motto else {1: 17, 2: 13.5}.get(block["level"], 11.5)
            # A heading must not stand alone at the foot of a page.
            if paper.will_page_break(26):
                paper.add_page()
            elif not motto:
                paper.ln(2)
            paper.set_font(style="B", size=size)
            centered = motto or block["level"] == 1
            paper.multi_cell(0, size * 0.55, _plain(block["text"]).strip("*"), align="C" if centered else "L", new_x="LMARGIN", new_y="NEXT")
            paper.set_font(style="", size=11)
            paper.ln(1.5)
            continue
        if kind in {"bullet", "number"}:
            start = left + (4 + 5 * min(block.get("depth", 0), 3) if kind == "bullet" else 0)
            mark = "•" if kind == "bullet" else block["label"]
            paper.set_x(start)
            paper.write(_LINE, mark)
            paper.set_left_margin(start + max(4.5, paper.get_string_width(mark) + 2))
        _runs(paper, block["text"])
        paper.set_left_margin(left)
        paper.set_x(left)
        paper.ln(1.2)
    if picture:
        if paper.will_page_break(70):
            paper.add_page()
        paper.image(io.BytesIO(picture), x="CENTER", w=62)
    return bytes(paper.output())
