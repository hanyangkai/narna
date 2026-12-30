"""The saved form of a sheet, how a table becomes one, and what a sheet may contain.

{"sheets": [{"name", "rows", "cols", "cells": {"B2": {"v": "=A2*2", "f": "vnd", "b": 1}}, "widths": {"0": 140}, "tick": 0}]}
"v" is what the person typed. The browser computes; the server only stores and exports.
"""

from __future__ import annotations

import json
import re
from typing import Any

MAX_SHEETS, MAX_ROWS, MAX_COLS, MAX_CELLS, MAX_CELL_CHARS = 20, 2000, 52, 20_000, 5_000
FORMATS = {"number", "vnd", "usd", "percent", "date", "text"}
ALIGNS = {"left", "center", "right"}
_ADDRESS = re.compile(r"([A-Z]{1,2})([1-9]\d{0,3})")
_COLOR = re.compile(r"#[0-9a-f]{6}")


def column_name(index: int) -> str:
    return chr(65 + index) if index < 26 else chr(64 + index // 26) + chr(65 + index % 26)


def position(address: str) -> tuple[int, int] | None:
    """(row, column) from 0, or None when it is outside the largest sheet."""
    match = _ADDRESS.fullmatch(address)
    if not match:
        return None
    column = 0
    for letter in match[1]:
        column = column * 26 + ord(letter) - 64
    row = int(match[2])
    return (row - 1, column - 1) if row <= MAX_ROWS and column <= MAX_COLS else None


def outside_quotes(formula: str, change: Any) -> str:
    """Apply a change to the parts of a formula that are not text or a quoted sheet name."""
    parts = re.split(r"(\"(?:[^\"]|\"\")*\"|'(?:[^']|'')*')", formula)
    return "".join(part if index % 2 else change(part) for index, part in enumerate(parts))


def _cell(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        raise ValueError("a cell must be an object")
    value = str(raw.get("v") if raw.get("v") is not None else "")
    if len(value) > MAX_CELL_CHARS:
        raise ValueError("a cell is too long")
    out: dict[str, Any] = {"v": value} if value else {}
    if raw.get("f") in FORMATS:
        out["f"] = raw["f"]
    if raw.get("a") in ALIGNS:
        out["a"] = raw["a"]
    if isinstance(raw.get("bg"), str) and _COLOR.fullmatch(raw["bg"]):
        out["bg"] = raw["bg"]
    for flag in ("b", "i"):
        if raw.get(flag):
            out[flag] = 1
    return out or None


def _whole(value: Any, low: int, high: int, default: int) -> int:
    return max(low, min(high, value)) if isinstance(value, int) and not isinstance(value, bool) else default


def clean(content: Any) -> str:
    """Check a sheet from the browser and return it as stored. Raises ValueError."""
    data = json.loads(content) if isinstance(content, str) else content
    sheets = data.get("sheets") if isinstance(data, dict) else None
    if not isinstance(sheets, list) or not 1 <= len(sheets) <= MAX_SHEETS:
        raise ValueError(f"a file has 1 to {MAX_SHEETS} sheets")
    out, names, total = [], set(), 0
    for raw in sheets:
        if not isinstance(raw, dict) or not isinstance(raw.get("cells"), dict):
            raise ValueError("a sheet needs cells")
        name = " ".join(re.sub(r"[\[\]:*?/\\'!\"]", " ", str(raw.get("name") or "")).split())[:28]
        if not name or name.lower() in names:
            raise ValueError("each sheet needs its own name")
        names.add(name.lower())
        rows, cols, cells = _whole(raw.get("rows"), 1, MAX_ROWS, 100), _whole(raw.get("cols"), 1, MAX_COLS, 26), {}
        for address, given in raw["cells"].items():
            place = position(str(address))
            if place is None or place[0] >= rows or place[1] >= cols:
                raise ValueError("a cell is outside the sheet")
            if cell := _cell(given):
                cells[address] = cell
        total += len(cells)
        if total > MAX_CELLS:
            raise ValueError("too many cells")
        widths = raw.get("widths") if isinstance(raw.get("widths"), dict) else {}
        out.append({
            "name": name, "rows": rows, "cols": cols, "cells": cells,
            "widths": {key: _whole(value, 40, 600, 110) for key, value in widths.items() if str(key).isdigit() and int(key) < cols},
            "tick": _whole(raw.get("tick"), 0, 10**9, 0),
        })
    return json.dumps({"sheets": out}, ensure_ascii=False, separators=(",", ":"))


def empty() -> str:
    return clean({"sheets": [{"name": "Sheet1", "rows": 100, "cols": 26, "cells": {}}]})


def from_table_text(title: str, text: str) -> str:
    """A sheet from the tables that an answer wrote."""
    from uap.file_maker import _over_rows, _is_total, _number, _plain, _sheet_name, _sheets

    used: set[str] = set()
    sheets = []
    for name, _notes, rows in _sheets(title, text)[:MAX_SHEETS]:
        rows = [[_plain(cell)[:MAX_CELL_CHARS] for cell in row[:MAX_COLS]] for row in rows[:MAX_ROWS]]
        width, cells = max((len(row) for row in rows), default=1), {}
        total = len(rows) > 2 and _is_total(rows[-1])
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                if not value:
                    continue
                cell: dict[str, Any] = {"v": value}
                if r == 0:
                    cell.update(b=1, bg="#d9f0ee")
                elif value.startswith("="):
                    if total and r == len(rows) - 1:
                        cell["v"] = _over_rows(value, len(rows) - 1)
                    cell["f"] = "number"
                elif _number(value) is not None and re.search(r"[.,]\d{3}\b", value):
                    cell["f"] = "number"
                if total and r == len(rows) - 1:
                    cell["b"] = 1
                cells[f"{column_name(c)}{r + 1}"] = cell
        widths = {str(c): min(360, max(90, 9 * max((len(row[c]) for row in rows if c < len(row) and not row[c].startswith("=")), default=8) + 20)) for c in range(width)}
        sheets.append({"name": _sheet_name(name, used), "rows": min(MAX_ROWS, max(100, len(rows) + 30)), "cols": max(12, width), "cells": cells, "widths": widths})
    return clean({"sheets": sheets})


def outline(content: str, limit: int = 24_000) -> str:
    """The sheet as text for the model: one line per row, each cell as typed."""
    lines: list[str] = []
    for sheet in json.loads(content)["sheets"]:
        rows: dict[int, list[tuple[int, str]]] = {}
        for address, cell in sheet["cells"].items():
            if place := position(address):
                if cell.get("v"):
                    rows.setdefault(place[0], []).append((place[1], f"{address}={json.dumps(cell['v'], ensure_ascii=False)}"))
        lines.append(f"## Sheet {json.dumps(sheet['name'], ensure_ascii=False)}" + ("" if rows else " (empty)"))
        lines.extend(" ".join(text for _c, text in sorted(rows[row])) for row in sorted(rows))
    out = "\n".join(lines)
    return out if len(out) <= limit else out[:limit] + "\n(the rest is left out)"


def read_changes(answer: str, content: str) -> dict[str, Any]:
    """The cell changes in a model's answer, checked against the sheet. Raises ValueError when there are none."""
    start, end = answer.find("{"), answer.rfind("}")
    data = json.loads(answer[start : end + 1]) if 0 <= start < end else None
    if not isinstance(data, dict) or not isinstance(data.get("cells"), dict):
        raise ValueError("no cells in the answer")
    names = [sheet["name"] for sheet in json.loads(content)["sheets"]]
    sheet = data.get("sheet") if data.get("sheet") in names else names[0]
    cells: dict[str, dict[str, Any]] = {}
    for address, value in list(data["cells"].items())[:1500]:
        address = str(address).replace("$", "").upper()
        if position(address) is None or isinstance(value, (dict, list)):
            continue
        cells[address] = {"v": "" if value is None else str(value)[:MAX_CELL_CHARS]}
    for key, field in (("formats", "f"), ("bold", "b")):
        given = data.get(key)
        pairs = given.items() if isinstance(given, dict) else [(area, 1) for area in given] if isinstance(given, list) else []
        for area, value in pairs:
            if field == "f" and value not in FORMATS:
                continue
            for address in _area(str(area).replace("$", "").upper()):
                if address in cells:
                    cells[address][field] = value
    if not cells:
        raise ValueError("no usable cells in the answer")
    return {"sheet": sheet, "cells": cells, "note": " ".join(str(data.get("note") or "").split())[:400], "title": " ".join(str(data.get("title") or "").split())[:80]}


def _area(text: str) -> list[str]:
    first, _, last = text.partition(":")
    start, end = position(first), position(last or first)
    if start is None or end is None or (end[0] - start[0] + 1) * (end[1] - start[1] + 1) > MAX_CELLS:
        return []
    return [f"{column_name(c)}{r + 1}" for r in range(start[0], end[0] + 1) for c in range(start[1], end[1] + 1)]
