"""Turn a Word, Excel, CSV or text file that a person already has into a document or sheet to edit."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any
from urllib.parse import unquote

from .live_docs_sheet import MAX_CELL_CHARS, MAX_CELLS, MAX_COLS, MAX_ROWS, MAX_SHEETS, clean, column_name, position

MAX_FILE = 10_000_000
MAX_UNPACKED = 60_000_000
_MAX_TEXT = 800_000


class ImportProblem(ValueError):
    """The words tell the browser which message to show."""


def _open_zip(raw: bytes) -> zipfile.ZipFile:
    """Office files are zip files. Refuses one that unpacks to too much, or that defines XML entities."""
    if raw[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise ImportProblem("old or locked file")  # .doc, .xls, or a file with a password
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
        parts = archive.infolist()
        if len(parts) > 5000 or sum(part.file_size for part in parts) > MAX_UNPACKED:
            raise ImportProblem("the file is too large")
        for part in parts:
            if part.filename.lower().endswith((".xml", ".rels")) and b"<!DOCTYPE" in archive.read(part).replace(b"\0", b"").upper():
                raise ImportProblem("the file could not be read")
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError) as exc:
        raise ImportProblem("the file could not be read") from exc
    return archive


def _decode(raw: bytes) -> str:
    codes = ("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1258", "latin-1")
    for code in codes:
        try:
            return raw.decode(code).replace("\0", "")
        except UnicodeDecodeError:
            continue
    raise ImportProblem("the file could not be read")


def read_file(filename: str, raw: bytes) -> dict[str, Any]:
    """{"kind", "title", "content", "left": {"pictures", "rows", "values"}}: "left" counts what did not come along."""
    name = " ".join(unquote(filename).replace("\\", "/").rsplit("/", 1)[-1].split())
    stem, _dot, suffix = name.rpartition(".")
    kind, title, left = suffix.lower(), (stem or name)[:160], {"pictures": 0, "rows": 0, "values": 0}
    if kind in {"doc", "xls"}:
        raise ImportProblem("old or locked file")
    if kind not in {"docx", "xlsx", "xlsm", "csv", "tsv", "md", "markdown", "txt"}:
        raise ImportProblem("unknown kind of file")
    try:
        if kind == "docx":
            content = _Word(raw, left).text()
        elif kind in {"xlsx", "xlsm"}:
            content = _excel(raw, left)
        elif kind in {"csv", "tsv"}:
            content = _csv(title, _decode(raw), left)
        elif kind == "txt":
            content = "\n\n".join(_start(_escape(line)) for line in _decode(raw).splitlines() if line.strip())
        else:
            content = _decode(raw)
    except (ImportProblem, MemoryError):
        raise
    except Exception as exc:  # noqa: BLE001 - a broken file fails in many ways inside the readers
        raise ImportProblem("the file could not be read") from exc
    return {"kind": "sheet" if kind in {"xlsx", "xlsm", "csv", "tsv"} else "doc", "title": title, "content": content, "left": left}


# ------------------------------------------------------------------ Word

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_STARTS = re.compile(r"(#{1,6}(?=\s|$)|[-+](?=\s|$)|(?:-{3,}|={3,})(?=\s*$))")
_SKIPPED = {f"{_W}del", f"{_W}moveFrom", f"{_W}txbxContent", "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"}
_PICTURES = {f"{_W}drawing", f"{_W}pict", f"{_W}object"}


def _escape(text: str) -> str:
    text = re.sub(r"([\\`*_\[\]~])", r"\\\1", text)
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _start(text: str) -> str:
    """Typed text such as "1. Bên A" must not become a list."""
    text = _STARTS.sub(r"\\\1", text, count=1) if _STARTS.match(text) else text
    return re.sub(r"^(\d{1,9})([.)])(?=\s|$)", r"\1\\\2", text)


def _on(element: Any, name: str) -> bool | None:
    """An on/off setting: None when it is not there."""
    found = element.find(_W + name) if element is not None else None
    if found is None:
        return None
    return found.get(_W + "val") not in {"0", "false", "none", "off"}


def _roman(number: int) -> str:
    out = ""
    for value, letters in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        out += letters * (number // value)
        number %= value
    return out


def _count(number: int, form: str) -> str:
    if form in {"lowerLetter", "upperLetter"}:
        out = chr(97 + (number - 1) % 26) * ((number - 1) // 26 + 1)
    elif form in {"lowerRoman", "upperRoman"}:
        out = _roman(min(number, 3999))
    else:
        return f"{number:02d}" if form == "decimalZero" else str(number)
    return out.upper() if form.startswith("upper") else out


class _Word:
    def __init__(self, raw: bytes, left: dict[str, int]) -> None:
        from docx import Document

        _open_zip(raw).close()
        self.left = left
        self.document = Document(io.BytesIO(raw))
        self.links = {key: rel.target_ref for key, rel in self.document.part.rels.items() if rel.is_external}
        self.styles = {style.get(_W + "styleId"): style for style in self.document.styles.element.iter(_W + "style")}
        self.levels, self.counts, self.titled = self._numbering(), {}, False

    def _numbering(self) -> dict[str, tuple[str, dict[int, tuple[str, str, int]]]]:
        """numId -> (list it belongs to, level -> (format, pattern, first number))."""
        try:
            root = self.document.part.numbering_part.element
        except (KeyError, NotImplementedError, AttributeError):
            return {}
        lists = {}
        for item in root.iter(_W + "abstractNum"):
            levels = {}
            for level in item.iter(_W + "lvl"):
                get = lambda name, default: (level.find(_W + name).get(_W + "val") if level.find(_W + name) is not None else None) or default  # noqa: E731,B023
                levels[int(level.get(_W + "ilvl") or 0)] = (get("numFmt", "decimal"), get("lvlText", ""), int(get("start", "1")))
            lists[item.get(_W + "abstractNumId")] = levels
        out = {}
        for item in root.iter(_W + "num"):
            base = item.find(_W + "abstractNumId")
            if base is not None:
                # A list that says where it starts counts on its own.
                own = item.find(f"{_W}lvlOverride/{_W}startOverride") is not None
                key = base.get(_W + "val")
                out[item.get(_W + "numId")] = (f"n{item.get(_W + 'numId')}" if own else key, lists.get(key, {}))
        return out

    def _chain(self, style_id: str | None) -> list[Any]:
        out: list[Any] = []
        while style_id in self.styles and len(out) < 12:
            style = self.styles[style_id]
            out.append(style)
            base = style.find(_W + "basedOn")
            style_id = base.get(_W + "val") if base is not None else None
        return out

    # ---------------------------------------------------------------- one line of text

    def _pieces(self, paragraph: Any, chain: list[Any], heading: bool) -> list[tuple[str, frozenset[str], str]]:
        """(text, marks, link) in order."""
        out: list[tuple[str, frozenset[str], str]] = []
        dotted = any(tab.get(_W + "leader") in {"dot", "underscore", "hyphen", "middleDot"} for tab in paragraph.iterfind(f"{_W}pPr/{_W}tabs/{_W}tab"))

        def walk(node: Any, link: str) -> None:
            for child in node:
                if child.tag in _SKIPPED or not isinstance(child.tag, str):
                    continue
                if child.tag == _W + "r":
                    run(child, link)
                elif child.tag == _W + "hyperlink":
                    target = self.links.get(child.get(_R + "id"), "")
                    walk(child, target if re.fullmatch(r"(?i)(?:https?://|mailto:|tel:)[^\s<>()]+", target) else "")
                elif child.tag != _W + "pPr":
                    walk(child, link)

        def run(node: Any, link: str) -> None:
            own = node.find(_W + "rPr")
            named = own.find(_W + "rStyle") if own is not None else None
            order = [own, *(style.find(_W + "rPr") for style in [*self._chain(named.get(_W + "val") if named is not None else None), *chain])]
            if _on(own, "vanish"):
                return
            marks = set()
            for name, mark in (("b", "b"), ("i", "i"), ("strike", "s"), ("u", "u")):
                if next((value for element in order if (value := _on(element, name)) is not None), False) and not (heading and mark == "b") and not (link and mark == "u"):
                    marks.add(mark)
            text = ""
            for child in node:
                if child.tag == _W + "t":
                    text += child.text or ""
                elif child.tag == _W + "tab":
                    text += " ........................ " if dotted else " "
                elif child.tag in {_W + "br", _W + "cr"} and child.get(_W + "type") in {None, "textWrapping"}:
                    text += "\n"
                elif child.tag == _W + "noBreakHyphen":
                    text += "-"
                elif child.tag in _PICTURES or child.tag.endswith("}AlternateContent"):
                    if any(part.tag.endswith(("}blip", "}imagedata")) for part in child.iter() if isinstance(part.tag, str)):
                        self.left["pictures"] += 1
            if text:
                out.append((text.replace("\u00a0", " ").replace("\u00ad", ""), frozenset(marks), link))

        walk(paragraph, "")
        return out

    def _line(self, paragraph: Any, chain: list[Any], heading: bool = False) -> str:
        joined: list[list[Any]] = []
        for text, marks, link in self._pieces(paragraph, chain, heading):
            if joined and joined[-1][1:] == [marks, link]:
                joined[-1][0] += text
            else:
                joined.append([text, marks, link])
        # Stars that touch cannot be told apart: keep what both pieces have.
        for before, after in zip(joined, joined[1:]):
            if before[1] & {"b", "i"} and after[1] & {"b", "i"} and not before[0][-1:].isspace() and not after[0][:1].isspace():
                before[1] = after[1] = before[1] & after[1]
        merged: list[list[Any]] = []
        for piece in joined:
            if merged and merged[-1][1:] == piece[1:]:
                merged[-1][0] += piece[0]
            else:
                merged.append(piece)
        out = ""
        for index, (text, marks, link) in enumerate(merged):
            after = merged[index + 1][0][:1] if index + 1 < len(merged) else ""
            start, end = 0, len(text)
            edge = lambda char, near: char.isspace() or (near.isalnum() and not char.isalnum())  # noqa: E731
            if marks or link:
                while start < end and edge(text[start], out[-1:]):
                    start += 1
                while end > start and edge(text[end - 1], after):
                    end -= 1
            inner = _escape(text[start:end])
            if any(char.isalnum() for char in inner):
                for mark, sign in (("i", "*"), ("b", "**"), ("s", "~~")):
                    if mark in marks:
                        inner = "".join(part if not part.strip() else f"{sign}{part}{sign}" for part in re.split(r"(\s*\n\s*)", inner))
                if "u" in marks:
                    inner = f"<u>{inner}</u>"
                if link:
                    inner = f"[{inner}]({link})"
            out += _escape(text[:start]) + inner + _escape(text[end:])
        return re.sub(r"[ \t]+", " ", out).strip()

    # ---------------------------------------------------------------- blocks

    def _paragraph(self, node: Any) -> tuple[str, int, str]:
        """(kind, depth or level, text). Kinds: heading, item, text."""
        own = node.find(_W + "pPr")
        named = own.find(_W + "pStyle") if own is not None else None
        chain = self._chain(named.get(_W + "val") if named is not None else None)
        names = [(style.find(_W + "name").get(_W + "val") or "").lower() for style in chain if style.find(_W + "name") is not None]
        if names and re.match(r"toc \d", names[0]):
            return "text", 0, ""
        settings = [own, *(style.find(_W + "pPr") for style in chain)]
        level = next((1 if name == "title" else int(name[8:]) for name in names if name == "title" or re.fullmatch(r"heading \d", name)), 0)
        line = self._line(node, chain, heading=level > 0)
        numbering = next((found for item in settings if item is not None and (found := item.find(_W + "numPr")) is not None), None)
        label, depth, listed = self._label(numbering) if line else ("", 0, False)
        if level or (not label and self._looks_like_title(line, settings)):
            self.titled = True
            line = re.sub(r"\s*\n\s*", " ", line)
            return "heading", min(4, level or 1), f"{_escape(label)} {line}".strip() if level else line.strip("*")
        if listed:
            # "List Bullet 2" is one step in, but Word saves it as a list of its own.
            if names and (step := re.fullmatch(r"list (?:bullet|number) (\d)", names[0])):
                depth += int(step[1]) - 1
            return "item", depth, f"{label} {line}"
        return "text", 0, _start(f"{_escape(label)} {line}".strip())

    def _looks_like_title(self, line: str, settings: list[Any]) -> bool:
        """Most contracts have no heading style: the first centered bold line in capitals is the name of the document."""
        from uap.file_maker import _MOTTO
        from uap.text_fold import fold

        if self.titled or not re.fullmatch(r"\*\*[^*\n]{6,120}\*\*", line):
            return False
        side = next((found.get(_W + "val") for item in settings if item is not None and (found := item.find(_W + "jc")) is not None), "")
        words = line.strip("*")
        return side == "center" and words == words.upper() and not _MOTTO.match(fold(words))

    def _label(self, numbering: Any) -> tuple[str, int, bool]:
        """What Word prints before a paragraph, its depth, and whether it is an ordinary list."""
        number, level = (numbering.find(_W + name) if numbering is not None else None for name in ("numId", "ilvl"))
        key, levels = self.levels.get(number.get(_W + "val") if number is not None else "", ("", {}))
        depth = int(level.get(_W + "val") or 0) if level is not None else 0
        if depth not in levels:
            return "", 0, False
        form, pattern, _first = levels[depth]
        if form == "bullet":
            return "-", depth, True
        if form == "none":
            return pattern if "%" not in pattern else "", 0, False
        counts = self.counts.setdefault(key, {})
        counts[depth] = counts.get(depth, levels[depth][2] - 1) + 1
        for deeper in [other for other in counts if other > depth]:
            del counts[deeper]
        shown = re.sub(r"%(\d)", lambda m: _count(counts.get(int(m[1]) - 1, levels.get(int(m[1]) - 1, ("", "", 1))[2]), levels.get(int(m[1]) - 1, ("decimal",))[0]), pattern)
        if re.fullmatch(r"\d{1,9}[.)]", shown):
            return f"{shown[:-1]}.", depth, True
        return shown.strip(), depth, False

    def _cell(self, node: Any) -> str:
        lines = [text for kind, _depth, text in (self._paragraph(item) for item in node.iter(_W + "p")) if text]
        return re.sub(r"\s*\n\s*", "<br>", "<br>".join(lines)).replace("|", "\\|")

    def _table(self, node: Any) -> str:
        rows = []
        for row in node.iterfind(_W + "tr"):
            cells: list[str] = []
            for cell in [*row.iterfind(_W + "tc"), *row.iterfind(f"{_W}sdt/{_W}sdtContent/{_W}tc")]:
                own = cell.find(_W + "tcPr")
                span = own.find(_W + "gridSpan") if own is not None else None
                merged = own.find(_W + "vMerge") if own is not None else None
                cells.append("" if merged is not None and merged.get(_W + "val") != "restart" else self._cell(cell))
                cells += [""] * (min(60, int(span.get(_W + "val") or 1)) - 1 if span is not None else 0)
            rows.append(cells)
        if not any(any(row) for row in rows):
            return ""
        width = max(len(row) for row in rows)
        if width == 1:
            return "\n\n".join(part for row in rows for part in row[0].split("<br>") if part)
        lines = ["| " + " | ".join([*row, *[""] * (width - len(row))]) + " |" for row in rows]
        return "\n".join([lines[0], "|" + " --- |" * width, *lines[1:]])

    def _blocks(self, node: Any):
        for child in node:
            if child.tag == _W + "p":
                yield self._paragraph(child)
            elif child.tag == _W + "tbl":
                yield "table", 0, self._table(child)
            elif child.tag in {_W + "sdt", _W + "sdtContent", _W + "ins", _W + "customXml", _W + "moveTo"}:
                yield from self._blocks(child)

    def text(self) -> str:
        out, size, stack = "", 0, []
        for kind, depth, text in self._blocks(self.document.element.body):
            if not text:
                continue
            if kind == "item":
                depth = min(depth, len(stack))
                between = "\n" if stack else "\n\n"
                indent = sum(stack[:depth])
                stack = [*stack[:depth], len(text.split(" ", 1)[0]) + 1]
                text = " " * indent + re.sub(r"\s*\n\s*", "  \n" + " " * sum(stack), text)
            else:
                between, stack = "\n\n", []
                text = "#" * depth + " " + text if kind == "heading" else text if kind == "table" else re.sub(r"\s*\n\s*", "  \n", text)
            out += (between if out else "") + text
            size += len(text)
            if size > _MAX_TEXT:
                raise ImportProblem("the file is too large")
        return out


# ------------------------------------------------------------------ Excel and CSV

# The functions that the browser can compute. A test compares this with formula.ts.
FUNCTIONS = set(
    (
        "ABS AND AVERAGE AVERAGEIF AVERAGEIFS CEILING COLUMNS CONCAT CONCATENATE COUNT COUNTA COUNTBLANK COUNTIF COUNTIFS DATE DAY DAYS "
        "EOMONTH FIND FLOOR HLOOKUP IF IFERROR IFS INDEX INT ISBLANK ISERROR ISNUMBER LARGE LEFT LEN LOWER MATCH MAX MAXIFS MEDIAN MID MIN "
        "MINIFS MOD MONTH NOT OR PMT POWER PRODUCT PROPER RANK REPT RIGHT ROUND ROUNDDOWN ROUNDUP ROWS SEARCH SMALL SQRT STDEV SUBSTITUTE "
        "SUM SUMIF SUMIFS SUMPRODUCT TEXTJOIN TODAY TRIM TRUNC UPPER VALUE VLOOKUP WEEKDAY XLOOKUP YEAR"
    ).split()
)
_NAME = re.compile(r"[^\W\d][\w.]*")
_REF = re.compile(r"\$?[A-Z]{1,3}\$?\d+")


def _digits(value: Any) -> str:
    """A number as it is typed. 0.125 becomes 0.1250, because 0.125 with three digits reads as thousands."""
    text = format(Decimal(repr(value) if isinstance(value, float) else str(value)), "f")
    if "." in text:
        text = str(format(round(Decimal(text), 12), "f")).rstrip("0").rstrip(".")
    return text + "0" if re.fullmatch(r"-?\d{1,3}\.\d{3}", text) else text


def _typed(text: str) -> str:
    """1,234.50 and 1.234,50 from a file, as the sheet reads them."""
    for thousands, point in ((",", "."), (".", ",")):
        if re.fullmatch(rf"-?\d{{1,3}}(?:\{thousands}\d{{3}})+\{point}\d+", text.strip()):
            return _digits(Decimal(text.strip().replace(thousands, "").replace(point, ".")))
    return text


def _reads_as_number(text: str) -> bool:
    text = text.strip().replace("\u00a0", "")
    bare = re.sub(r"(?i)\s*(đ|₫|vnd|vnđ|%)$", "", text)
    return text.startswith("=") or bool(re.fullmatch(r"(?i)true|false|\d{1,2}/\d{1,2}/\d{4}", text) or (re.fullmatch(r"-?\d[\d.,]*", bare) and not re.fullmatch(r"0\d+", bare)))


def _can_compute(formula: str, names: set[str], renamed: bool) -> bool:
    code = re.sub(r'"(?:[^"]|"")*"', '""', formula)
    if "[" in code or "#" in code or "{" in code or (renamed and "!" in code):
        return False
    if re.search(r"'(?:[^']|'')*'", code):
        for name in re.findall(r"'((?:[^']|'')*)'", code):
            if name.replace("''", "'").lower() not in names:
                return False
        code = re.sub(r"'(?:[^']|'')*'!", "", code)
    code = re.sub(r"[^\W\d][\w.]*!", lambda m: "" if m[0][:-1].lower() in names else m[0], code)
    if "!" in code:
        return False
    if any(position(ref.replace("$", "")) is None for ref in _REF.findall(code.upper())):
        return False
    code = re.sub(r"\$?[A-Za-z]{1,2}:\$?[A-Za-z]{1,2}(?!\w)", "", _REF.sub("", code.upper()))
    return all(name in FUNCTIONS or name in {"TRUE", "FALSE", "E"} for name in _NAME.findall(code))


def _look(cell: Any) -> dict[str, Any]:
    """Bold, italic, side and fill. A dark fill is made light, because the letters on it are dark."""
    out: dict[str, Any] = {}
    font, side, fill = cell.font, cell.alignment, cell.fill
    if font is not None and font.b:
        out["b"] = 1
    if font is not None and font.i:
        out["i"] = 1
    if side is not None and side.horizontal in {"left", "center", "right"}:
        out["a"] = side.horizontal
    color = fill.fgColor.rgb if fill is not None and fill.fill_type == "solid" and fill.fgColor is not None and fill.fgColor.type == "rgb" else None
    if isinstance(color, str) and re.fullmatch(r"[0-9A-Fa-f]{8}", color) and color[2:].upper() != "FFFFFF":
        parts = [int(color[at : at + 2], 16) for at in (2, 4, 6)]
        light = (0.299 * parts[0] + 0.587 * parts[1] + 0.114 * parts[2]) / 255
        mix = 0 if light >= 0.6 else (0.8 - light) / (1 - light)
        out["bg"] = "#" + "".join(f"{round(part + (255 - part) * mix):02x}" for part in parts)
    return out


def _format(number_format: str) -> str:
    form = re.sub(r"\[\$([^\]-]*)[^\]]*\]", r"\1", str(number_format or "").split(";")[0]).lower()
    form = form.replace("\\", "").replace('"', "")
    if "%" in form:
        return "percent"
    if "₫" in form or "đ" in form or "vnd" in form:
        return "vnd"
    if "$" in form:
        return "usd"
    return "number" if "#,##0" in form else ""


def _value(value: Any, number_format: str) -> dict[str, Any]:
    if isinstance(value, bool):
        return {"v": "TRUE" if value else "FALSE"}
    if isinstance(value, datetime) and (value.hour or value.minute):
        return {"v": value.strftime("%d/%m/%Y %H:%M"), "f": "text"}
    if isinstance(value, (datetime, date)):
        return {"v": f"{value.day:02d}/{value.month:02d}/{value.year:04d}", "f": "date"}
    if isinstance(value, time):
        return {"v": value.strftime("%H:%M"), "f": "text"}
    if isinstance(value, (int, float, Decimal)):
        form = _format(number_format)
        if form == "percent":
            return {"v": _digits(round(Decimal(str(value)) * 100, 10))+ "%", "f": "percent"}
        return {"v": _digits(value), **({"f": form} if form else {})}
    if hasattr(value, "total_seconds"):
        minutes = int(value.total_seconds() // 60)
        return {"v": f"{minutes // 60}:{minutes % 60:02d}", "f": "text"}
    text = str(value).replace("_x000D_", "").replace("\r", "")[:MAX_CELL_CHARS]
    return {"v": text, **({"f": "text"} if _reads_as_number(text) else {})}


def _sheet(name: str, cells: dict[str, dict[str, Any]]) -> dict[str, Any]:
    rows, cols, wide = 0, 0, {}
    for address, cell in cells.items():
        row, col = position(address) or (0, 0)
        rows, cols = max(rows, row + 1), max(cols, col + 1)
        text = cell.get("v", "")
        money = cell.get("f") in {"number", "vnd", "usd"}
        if text.startswith("="):
            size = 14 if money else 0  # room for a total such as 79.700.000 ₫
        else:
            size = max(len(line) for line in text.split("\n")) + (len(text) // 3 + 2 if money else 0)
        wide[col] = max(wide.get(col, 0), size)
    return {
        "name": name, "rows": min(MAX_ROWS, max(100, rows + 30)), "cols": min(MAX_COLS, max(12, cols)), "cells": cells,
        "widths": {str(col): min(360, max(90, 8 * size + 24)) for col, size in wide.items()},
    }


def _finish(sheets: list[dict[str, Any]]) -> str:
    return clean({"sheets": sheets or [_sheet("Sheet1", {})]})


def _excel(raw: bytes, left: dict[str, int]) -> str:
    from openpyxl import load_workbook
    from uap.file_maker import _sheet_name

    with _open_zip(raw) as archive:
        left["pictures"] = sum(part.filename.startswith(("xl/media/", "xl/charts/chart")) for part in archive.infolist())
    book, results = (load_workbook(io.BytesIO(raw), read_only=True, data_only=flag, keep_links=False) for flag in (False, True))
    pages, shown = book.worksheets, results.worksheets
    used: set[str] = set()
    titles = [_sheet_name(page.title.replace('"', " ").replace("!", " "), used) for page in pages[:MAX_SHEETS]]
    titles = [" ".join(title.split()) or f"Trang {at + 1}" for at, title in enumerate(titles)]
    renamed = titles != [page.title for page in pages]
    names, out, total = {title.lower() for title in titles}, [], 0
    left["rows"] = sum(1 for page in pages[MAX_SHEETS:])
    for title, page, values in zip(titles, pages, shown):
        cells: dict[str, dict[str, Any]] = {}
        area = {"min_row": 1, "max_row": MAX_ROWS + 1, "max_col": MAX_COLS + 1}
        for r, (row, known) in enumerate(zip(page.iter_rows(**area), values.iter_rows(**area, values_only=True))):
            if r == MAX_ROWS:
                left["rows"] += any(cell.value is not None for cell in row)
                break
            for c, cell in enumerate(row):
                value = cell.value
                if c == MAX_COLS:
                    left["rows"] += value is not None
                    break
                if value is None and not getattr(cell, "has_style", False):
                    continue
                look = _look(cell)
                if value is None:
                    if "bg" in look:
                        cells[f"{column_name(c)}{r + 1}"] = {"bg": look["bg"]}
                    continue
                result = known[c] if c < len(known) else None
                formula = getattr(value, "text", value) if cell.data_type == "f" else None
                if cell.data_type == "f" and not isinstance(formula, str):
                    formula = None
                    value = "" if result is None else result
                if formula is not None:
                    formula = "=" + re.sub(r"_xl(?:fn|ws|udf)\.", "", formula.lstrip("="))
                    # Without a saved result the formula stays, so that the cell shows an error instead of being silently empty.
                    if len(formula) <= MAX_CELL_CHARS and (result is None or _can_compute(formula, names, renamed)):
                        form = "date" if isinstance(result, (date, datetime)) else _format(cell.number_format)
                        made = {"v": formula, **({"f": form} if form else {})}
                    else:
                        left["values"] += 1
                        made = _value("" if result is None else result, cell.number_format)
                else:
                    made = _value(value, cell.number_format)
                if made["v"]:
                    cells[f"{column_name(c)}{r + 1}"] = {**made, **look}
        total += len(cells)
        if total > MAX_CELLS:
            raise ImportProblem("the file is too large")
        out.append(_sheet(title, cells))
    return _finish(out)


def _csv(title: str, text: str, left: dict[str, int]) -> str:
    from uap.file_maker import _sheet_name

    head = "\n".join(text.splitlines()[:20])
    split = max("\t;,|", key=head.count)
    csv.field_size_limit(1_000_000)
    cells: dict[str, dict[str, Any]] = {}
    for r, row in enumerate(csv.reader(io.StringIO(text), delimiter=split)):
        if r >= MAX_ROWS:
            left["rows"] += 1
            continue
        left["rows"] += any(row[MAX_COLS:])
        for c, value in enumerate(row[:MAX_COLS]):
            if value.strip():
                # A formula in a CSV file came from a stranger's list, so it stays text.
                value = _typed(value)[:MAX_CELL_CHARS]
                cells[f"{column_name(c)}{r + 1}"] = {"v": value, **({"f": "text"} if value.startswith("=") else {})}
    if len(cells) > MAX_CELLS:
        raise ImportProblem("the file is too large")
    return _finish([_sheet(_sheet_name(title, set()), cells)])
