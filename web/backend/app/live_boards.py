"""The content of a board: what it may hold, and how a short outline becomes a laid-out one.

Everything a browser or a model sends goes through ``clean_doc``. It keeps known fields only, so a board never
carries markup, code or an address from outside, and the page and the PowerPoint file can draw it as it is.
"""

from __future__ import annotations

import math
import re
from typing import Any

from uap.ids import new_id

KINDS = ("slides", "dashboard", "whiteboard", "design")
MAX_PAGES, MAX_ITEMS, MAX_TEXT = 100, 1500, 4000
MAX_ROWS, MAX_COLUMNS = 3000, 30
SHAPES = ("rect", "round", "ellipse", "diamond", "pill", "triangle", "hexagon")
CHARTS = ("bar", "hbar", "line", "area", "donut")
WIDGETS = ("kpi", *CHARTS, "table", "text")
AGGREGATES = ("sum", "avg", "count", "max", "min", "last")
SHOP_FIGURES = ("days", "channels", "products", "totals")

THEMES: dict[str, dict[str, str]] = {
    "teal": {"bg": "#ffffff", "ink": "#12242c", "muted": "#56676f", "accent": "#0b3444", "soft": "#e8f4f6", "on": "#ffffff", "line": "#d3dfe3"},
    "night": {"bg": "#0b1216", "ink": "#f3f7f8", "muted": "#a5b4ba", "accent": "#5fd9e8", "soft": "#17242b", "on": "#07161b", "line": "#2b3b43"},
    "sand": {"bg": "#fbf7f0", "ink": "#2b2320", "muted": "#74675f", "accent": "#a8431f", "soft": "#f3e7d8", "on": "#ffffff", "line": "#e3d6c5"},
    "plain": {"bg": "#ffffff", "ink": "#18181b", "muted": "#62626b", "accent": "#1f4fd1", "soft": "#eef2fd", "on": "#ffffff", "line": "#dcdce1"},
}
NOTE_COLORS = ("#fff0a8", "#ffd9c2", "#ffd3e3", "#cdeed6", "#cfe6fb", "#e2d9fb")
DESIGN_SIZES = {"post": (1080, 1080), "story": (1080, 1920), "cover": (1640, 856), "banner": (1200, 628), "poster": (1240, 1754)}

_COLOR = re.compile(r"\$(?:bg|ink|muted|accent|soft|on|line)|#[0-9a-fA-F]{6}|none")
_ID = re.compile(r"[A-Za-z0-9_-]{1,40}")


class BoardProblem(ValueError):
    """The content cannot be kept as it is."""


# --- Reading one value ---------------------------------------------------------------------------


def _text(value: Any, limit: int = MAX_TEXT) -> str:
    text = value if isinstance(value, str) else "" if value is None or isinstance(value, (dict, list, bool)) else str(value)
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text.replace("\r\n", "\n"))[:limit]


def _line(value: Any, limit: int = 200) -> str:
    return " ".join(_text(value, limit * 2).split())[:limit]


def _number(value: Any, low: float, high: float, default: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return default
    return round(max(low, min(high, float(value))), 2)


def _pick(value: Any, allowed: tuple[str, ...], default: str) -> str:
    return value if isinstance(value, str) and value in allowed else default


def _color(value: Any, default: str) -> str:
    return value if isinstance(value, str) and _COLOR.fullmatch(value) else default


def _id(value: Any, prefix: str = "i") -> str:
    return value if isinstance(value, str) and _ID.fullmatch(value) else new_id(prefix)


def _figure(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or abs(value) > 1e15:
        return None
    return value


def _list(value: Any, limit: int) -> list[Any]:
    return value[:limit] if isinstance(value, list) else []


# --- Items on a page -----------------------------------------------------------------------------


def clean_chart(given: Any) -> dict[str, Any] | None:
    if not isinstance(given, dict):
        return None
    labels = [_line(label, 60) for label in _list(given.get("labels"), 60)]
    series = []
    for row in _list(given.get("series"), 8):
        if isinstance(row, dict):
            values = [_figure(value) for value in _list(row.get("values"), len(labels))]
            series.append({"name": _line(row.get("name"), 60), "values": values + [None] * (len(labels) - len(values))})
    if not labels or not series:
        return None
    return {"type": _pick(given.get("type"), CHARTS, "bar"), "labels": labels, "series": series, "unit": _line(given.get("unit"), 12)}


def _words(given: dict[str, Any], *, size: float, align: str, valign: str, color: str) -> dict[str, Any]:
    return {
        "text": _text(given.get("text")), "size": _number(given.get("size"), 6, 400, size), "bold": given.get("bold") is True,
        "italic": given.get("italic") is True, "align": _pick(given.get("align"), ("left", "center", "right"), align),
        "valign": _pick(given.get("valign"), ("top", "middle", "bottom"), valign), "color": _color(given.get("color"), color),
    }


def clean_item(given: Any) -> dict[str, Any] | None:
    if not isinstance(given, dict):
        return None
    kind = given.get("type")
    item: dict[str, Any] = {"id": _id(given.get("id")), "type": kind}
    if given.get("group") and _ID.fullmatch(str(given["group"])):
        item["group"] = given["group"]
    if given.get("lock") is True:
        item["lock"] = True
    if kind == "line":
        for key in ("x1", "y1", "x2", "y2"):
            item[key] = _number(given.get(key), -1e5, 1e5, 0)
        for key in ("from", "to"):
            if isinstance(given.get(key), str) and _ID.fullmatch(given[key]):
                item[key] = given[key]
        item.update(
            color=_color(given.get("color"), "$ink"), width=_number(given.get("width"), 1, 40, 2.5), dash=given.get("dash") is True,
            head=_pick(given.get("head"), ("none", "end", "both"), "end"), text=_line(given.get("text"), 120),
        )
        return item
    if kind == "pen":
        points = [_figure(value) for value in _list(given.get("points"), 4000)]
        if len(points) < 4 or None in points:
            return None
        points = points[: len(points) // 2 * 2]
        item.update(points=[round(max(-1e5, min(1e5, value)), 1) for value in points], color=_color(given.get("color"), "$ink"),
                    width=_number(given.get("width"), 1, 60, 4), mark=given.get("mark") is True)
        return item
    for key, low, high, default in (("x", -1e5, 1e5, 0), ("y", -1e5, 1e5, 0), ("w", 4, 20000, 200), ("h", 4, 20000, 120)):
        item[key] = _number(given.get(key), low, high, default)
    if kind == "text":
        item.update(_words(given, size=24, align="left", valign="top", color="$ink"))
    elif kind == "shape":
        item.update(_words(given, size=20, align="center", valign="middle", color="$ink"))
        item.update(shape=_pick(given.get("shape"), SHAPES, "rect"), fill=_color(given.get("fill"), "$soft"),
                    stroke=_color(given.get("stroke"), "none"), width=_number(given.get("width"), 0, 40, 2))
    elif kind == "note":
        item.update(_words(given, size=20, align="left", valign="top", color="#2a2512"))
        item["fill"] = _color(given.get("fill"), NOTE_COLORS[0])
    elif kind == "frame":
        item.update(text=_line(given.get("text"), 120), fill=_color(given.get("fill"), "$soft"))
    elif kind == "image":
        if not _ID.fullmatch(str(given.get("image") or "")):
            return None
        item.update(image=given["image"], fit=_pick(given.get("fit"), ("cover", "contain"), "cover"), alt=_line(given.get("alt"), 200),
                    radius=_number(given.get("radius"), 0, 400, 0))
    elif kind == "table":
        rows = [[_line(cell, 300) for cell in _list(row, 12)] for row in _list(given.get("rows"), 40) if isinstance(row, list)]
        width = max((len(row) for row in rows), default=0)
        if not width:
            return None
        item.update(rows=[row + [""] * (width - len(row)) for row in rows], size=_number(given.get("size"), 6, 80, 18), color=_color(given.get("color"), "$ink"))
    elif kind == "chart":
        chart = clean_chart(given.get("chart"))
        if chart is None:
            return None
        item.update(chart=chart, size=_number(given.get("size"), 8, 60, 16))
    else:
        return None
    return item


# --- Dashboards ----------------------------------------------------------------------------------


def clean_source(given: Any) -> dict[str, Any] | None:
    if not isinstance(given, dict):
        return None
    source: dict[str, Any] = {"id": _id(given.get("id"), "s"), "title": _line(given.get("title"), 80) or "Dữ liệu"}
    if given.get("kind") == "shop":
        # The rows are read again each time the dashboard opens, so they are never kept here.
        return {**source, "kind": "shop", "figure": _pick(given.get("figure"), SHOP_FIGURES, "days"),
                "lang": _pick(given.get("lang"), ("vi", "en"), "vi"),
                "days": int(_number(given.get("days"), 1, 365, 30)), "shop": int(_number(given.get("shop"), 0, 1e12, 0))}
    columns: list[str] = []
    for value in _list(given.get("columns"), MAX_COLUMNS):
        name, count = _line(value, 60) or f"Cột {len(columns) + 1}", 2
        base = name
        while name in columns:
            name, count = f"{base} {count}", count + 1
        columns.append(name)
    rows = []
    for row in _list(given.get("rows"), MAX_ROWS):
        if isinstance(row, list):
            cells = [_figure(cell) if isinstance(cell, (int, float)) else _line(cell, 300) for cell in row[: len(columns)]]
            rows.append(cells + [""] * (len(columns) - len(cells)))
    return {**source, "kind": "table", "columns": columns, "rows": rows, "at": _line(given.get("at"), 40)}


def clean_widget(given: Any, sources: set[str]) -> dict[str, Any] | None:
    if not isinstance(given, dict):
        return None
    kind = _pick(given.get("type"), WIDGETS, "")
    if not kind or (kind != "text" and given.get("source") not in sources):
        return None
    widget: dict[str, Any] = {
        "id": _id(given.get("id"), "w"), "type": kind, "title": _line(given.get("title"), 120),
        "span": int(_number(given.get("span"), 2, 12, 3 if kind == "kpi" else 6)),
    }
    if kind == "text":
        return {**widget, "text": _text(given.get("text"))}
    goal = _figure(given.get("goal"))
    return {
        **widget, "source": given["source"], "label": _line(given.get("label"), 60),
        "values": [_line(name, 60) for name in _list(given.get("values"), 8)], "math": _pick(given.get("math"), AGGREGATES, "sum"),
        "unit": _line(given.get("unit"), 12), "top": int(_number(given.get("top"), 0, 60, 0)),
        "order": _pick(given.get("order"), ("given", "high", "low"), "given"), **({"goal": goal} if goal is not None else {}),
    }


# --- The whole board -----------------------------------------------------------------------------


def clean_theme(given: Any) -> dict[str, str]:
    base = THEMES["teal"]
    given = given if isinstance(given, dict) else {}
    return {key: given[key] if re.fullmatch(r"#[0-9a-fA-F]{6}", str(given.get(key) or "")) else base[key] for key in base}


def _unique(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    for row in rows:
        if row["id"] in seen:
            row["id"] = new_id("i")
        seen.add(row["id"])
    return rows


def clean_doc(kind: str, given: Any) -> dict[str, Any]:
    if not isinstance(given, dict):
        raise BoardProblem("the board is empty")
    doc: dict[str, Any] = {"v": 1, "theme": clean_theme(given.get("theme"))}
    if kind == "dashboard":
        sources = _unique([row for row in map(clean_source, _list(given.get("sources"), 12)) if row])
        ids = {row["id"] for row in sources}
        doc["sources"] = sources
        doc["widgets"] = _unique([row for row in (clean_widget(item, ids) for item in _list(given.get("widgets"), 60)) if row])
        return doc
    doc["w"], doc["h"] = _number(given.get("w"), 100, 6000, 1280), _number(given.get("h"), 100, 6000, 720)
    pages = given.get("pages")
    if not isinstance(pages, list) or not pages:
        raise BoardProblem("the board has no page")
    if len(pages) > MAX_PAGES:
        raise BoardProblem("the board has too many pages")
    doc["pages"] = []
    for page in pages:
        page = page if isinstance(page, dict) else {}
        items = page.get("items") if isinstance(page.get("items"), list) else []
        if len(items) > MAX_ITEMS:
            raise BoardProblem("a page has too many items")
        doc["pages"].append({
            "id": _id(page.get("id"), "p"), "bg": _color(page.get("bg"), "$bg"), "notes": _text(page.get("notes")),
            "items": _unique([item for item in map(clean_item, items) if item]),
        })
    _unique(doc["pages"])
    return doc


def image_ids(doc: dict[str, Any]) -> set[str]:
    return {item["image"] for page in doc.get("pages") or [] for item in page["items"] if item["type"] == "image"}


# --- From an outline to a laid-out board ---------------------------------------------------------


def _t(x: float, y: float, w: float, h: float, text: str, size: float, **more: Any) -> dict[str, Any]:
    return {"type": "text", "x": x, "y": y, "w": w, "h": h, "text": text, "size": size, **more}


def _box(x: float, y: float, w: float, h: float, fill: str, shape: str = "rect", **more: Any) -> dict[str, Any]:
    return {"type": "shape", "shape": shape, "x": x, "y": y, "w": w, "h": h, "fill": fill, "text": "", **more}


def _fit(text: str, sizes: tuple[tuple[int, int], ...], last: int) -> int:
    """The largest size whose length limit the text keeps to."""
    return next((size for limit, size in sizes if len(text) <= limit), last)


def lines_needed(text: str, size: float, width: float) -> int:
    """A cautious count of the lines that a text takes. Vietnamese letters are about half as wide as they are tall."""
    room = max(1, int(width / (size * 0.56)))
    return sum(max(1, math.ceil(len(line) / room)) for line in (text or " ").split("\n"))


def _body_size(text: str, width: float, height: float, sizes: tuple[int, ...] = (28, 26, 24, 22, 20, 18, 16, 14)) -> int:
    return next((size for size in sizes if lines_needed(text, size, width) * size * 1.45 <= height), sizes[-1])


def _points(value: Any, limit: int = 8) -> list[str]:
    rows = [value] if isinstance(value, str) else _list(value, limit)
    return [_text(row, 400).strip(" -*•\t\n") for row in rows if _text(row, 400).strip()]


def _bullets(points: list[str]) -> str:
    return "\n".join(f"- {point}" for point in points)


def _pairs(value: Any, limit: int) -> list[tuple[str, str]]:
    out = []
    for row in _list(value, limit):
        if isinstance(row, dict):
            out.append((_line(row.get("title") or row.get("value"), 80), _text(row.get("text") or row.get("label"), 300).strip()))
        elif _line(row):
            out.append((_line(row, 80), ""))
    return [pair for pair in out if any(pair)]


def slide(given: dict[str, Any], *, first: bool = False) -> dict[str, Any]:
    """One slide of 1280 by 720 from its content. The layout follows from what the slide holds."""
    title, sub = _line(given.get("title"), 160), _text(given.get("text"), 700).strip()
    points, notes = _points(given.get("points")), _text(given.get("notes"))
    layout = given.get("layout") if isinstance(given.get("layout"), str) else ""
    if layout in {"cover", "closing"} or first:
        size = _fit(title, ((28, 72), (50, 60), (80, 48)), 40)
        room = size * 1.25 * lines_needed(title, size, 960)
        top = max(120, 330 - room)
        items = [
            _box(0, 0, 1280, 720, "$accent"), _box(96, top - 34, 72, 6, "$on"),
            _t(96, top, 1040, room + 10, title, size, bold=True, color="$on"),
            _t(96, top + room + 24, 960, 160, sub or "\n".join(points), 26, color="$on"),
        ]
        return {"bg": "$accent", "notes": notes, "items": items if sub or points else items[:3]}
    size = _fit(title, ((44, 40), (80, 34)), 28)
    head = size * 1.25 * lines_needed(title, size, 1130)
    items = [_t(72, 56, 1136, head + 6, title, size, bold=True)]
    top = 56 + head + 34
    chart, room = clean_chart(given.get("chart")), 660 - top
    table = [[_line(cell, 200) for cell in _list(row, 7)] for row in _list(given.get("table"), 9) if isinstance(row, list)]
    numbers, steps, columns = _pairs(given.get("numbers"), 4), _pairs(given.get("steps"), 5), _pairs(given.get("columns"), 4)
    words = _bullets(points) if points else sub
    if layout == "quote" and (sub or points):
        quote = sub or points[0]
        items = [_box(0, 0, 14, 720, "$accent"), _t(120, 170, 1040, 320, f"“{quote.strip('“”')}”", _body_size(quote, 1040, 320, (44, 38, 32, 28, 24)), bold=True, valign="middle"),
                 _t(120, 520, 1040, 60, title, 24, color="$muted")]
    elif chart:
        wide = 1136 if not words else 700
        items.append({"type": "chart", "x": 72, "y": top, "w": wide, "h": room, "chart": chart, "size": 17})
        if words:
            items.append(_t(812, top + 6, 396, room, words, _body_size(words, 396, room - 10, (24, 22, 20, 18, 16, 14))))
    elif table:
        if words:
            items.append(_t(72, top, 1136, 70, sub or words, 20, color="$muted"))
            top += 84
        rows = len(table)
        items.append({"type": "table", "x": 72, "y": top, "w": 1136, "h": min(660 - top, rows * 58), "rows": table, "size": 19 if rows < 7 else 17})
    elif numbers:
        wide = (1136 - 24 * (len(numbers) - 1)) / len(numbers)
        tall = 250 if words else 300
        for order, (value, label) in enumerate(numbers):
            x = 72 + order * (wide + 24)
            items += [_box(x, top, wide, tall, "$soft", "round"),
                      _t(x + 28, top + 34, wide - 48, 90, value, min(64, max(26, int((wide - 48) / max(1, len(value)) / 0.6))), bold=True, color="$accent", valign="middle"),
                      _t(x + 28, top + 140, wide - 48, tall - 156, label, 20 if wide > 300 else 18)]
        if words:
            items.append(_t(72, top + tall + 28, 1136, 660 - top - tall - 28, words, _body_size(words, 1136, 660 - top - tall - 28, (24, 22, 20, 18, 16))))
    elif steps or columns:
        cards = steps or columns
        wide, tall = (1136 - 24 * (len(cards) - 1)) / len(cards), min(room, 400)
        for order, (name, text) in enumerate(cards):
            x, y = 72 + order * (wide + 24), top
            items.append(_box(x, y, wide, tall, "$soft", "round"))
            if steps:
                items.append(_box(x + 24, y + 26, 48, 48, "$accent", "ellipse", text=str(order + 1), size=22, bold=True, color="$on"))
                y += 66
            name_size = 24 if wide > 260 else 20
            name_room = name_size * 1.35 * lines_needed(name, name_size, wide - 48)
            items.append(_t(x + 24, y + 26, wide - 48, name_room + 4, name, name_size, bold=True))
            left = top + tall - (y + 26 + name_room + 14) - 16
            items.append(_t(x + 24, y + 26 + name_room + 14, wide - 48, max(30, left), text, _body_size(text, wide - 48, left, (20, 18, 16, 14))))
    elif words:
        items.append(_t(72, top, 1040, room, words, _body_size(words, 1040, room, (30, 28, 26, 24, 22, 20, 18, 16))))
    return {"bg": "$bg", "notes": notes, "items": [item for item in items if item["type"] != "text" or item["text"]]}


def slides_doc(rows: list[Any], theme: str = "teal") -> dict[str, Any]:
    pages = [slide(row, first=order == 0) for order, row in enumerate(row for row in rows[:40] if isinstance(row, dict))]
    return clean_doc("slides", {"w": 1280, "h": 720, "theme": THEMES.get(theme, THEMES["teal"]), "pages": pages or [slide({"title": "", "layout": "cover"})]})


def whiteboard_items(given: dict[str, Any], left: float = 0, top: float = 0) -> list[dict[str, Any]]:
    """Columns of notes, or blocks joined by arrows, placed so that nothing overlaps."""
    items: list[dict[str, Any]] = []
    title, sub = _line(given.get("title"), 120), _text(given.get("text"), 500).strip()
    y = top
    if title:
        items.append(_t(left, y, 1100, 58, title, 40, bold=True))
        y += 66
    if sub:
        tall = 27 * lines_needed(sub, 18, 900)
        items.append(_t(left, y, 900, tall + 6, sub, 18, color="$muted"))
        y += tall + 14
    y += 44 if items else 0
    columns = [row for row in _list(given.get("columns"), 8) if isinstance(row, dict)]
    if columns:
        cells = [_points(column.get("notes") or column.get("points"), 14) for column in columns]
        across = 1 if len(columns) > 4 else 2 if max(map(len, cells), default=0) > 3 else 1
        rows_down = max([math.ceil(len(cell) / across) for cell in cells] + [2])
        wide, tall = across * 184 + 24 + 24, rows_down * 144 + 28
        for order, (column, notes) in enumerate(zip(columns, cells)):
            x = left + order * (wide + 28)
            items.append({"type": "frame", "x": x, "y": y, "w": wide, "h": tall, "text": _line(column.get("title"), 80), "fill": "$soft"})
            for place, note in enumerate(notes):
                items.append({"type": "note", "x": x + 24 + (place % across) * 184, "y": y + 22 + (place // across) * 144, "w": 176, "h": 132,
                              "text": note, "size": 17 if len(note) < 60 else 14 if len(note) < 120 else 12, "fill": NOTE_COLORS[order % len(NOTE_COLORS)]})
        y += tall + 90
    nodes = [row for row in _list(given.get("nodes"), 40) if isinstance(row, dict) and _line(row.get("text"))]
    if nodes:
        items += _flow(nodes, _list(given.get("links"), 80), left, y)
    return items


def _flow(nodes: list[dict[str, Any]], links: list[Any], left: float, top: float) -> list[dict[str, Any]]:
    names = [str(row.get("id") or order) for order, row in enumerate(nodes)]
    ids = {name: new_id("i") for name in names}
    joined = [(str(row.get("from")), str(row.get("to")), _line(row.get("text"), 60)) for row in links if isinstance(row, dict)]
    joined = [row for row in joined if row[0] in ids and row[1] in ids and row[0] != row[1]]
    if not joined and len(names) > 1:
        joined = [(a, b, "") for a, b in zip(names, names[1:])]
    # Two blocks that lead to each other get one arrow with two heads: two arrows would lie on top of each other.
    pairs: dict[tuple[str, str], list[str]] = {}
    for a, b, word in joined:
        pairs.setdefault((b, a) if (b, a) in pairs else (a, b), []).append(word)
    ways = {(a, b) for a, b, _word in joined}
    joined = [(a, b, " / ".join(dict.fromkeys(filter(None, words)))) for (a, b), words in pairs.items()]
    # The level of a block is its longest way from a start. A loop back does not push the blocks further.
    level = {name: 0 for name in names}
    forward = [(a, b) for a, b, _word in joined if names.index(a) < names.index(b)]
    for _round in names:
        for a, b in forward:
            level[b] = max(level[b], level[a] + 1)
    rows: dict[int, list[str]] = {}
    for name in names:
        rows.setdefault(level[name], []).append(name)
    widest = max(len(row) for row in rows.values())
    down = max(level.values()) + 1 > 6 or widest > 4
    out = []
    for step, row in rows.items():
        for order, name in enumerate(row):
            given = nodes[names.index(name)]
            across, along = (order + (widest - len(row)) / 2), step
            x, y = (left + across * 260, top + along * 170) if down else (left + along * 330, top + across * 150)
            text, shape = _text(given.get("text"), 200).strip(), _pick(given.get("shape"), SHAPES, "round")
            main = given.get("main") is True
            out.append({"id": ids[name], "type": "shape", "shape": shape, "x": x, "y": y, "w": 220, "h": 104, "text": text, "size": 18 if len(text) < 50 else 15,
                        "fill": "$accent" if main else "$soft", "color": "$on" if main else "$ink", "stroke": "none" if main else "$line", "width": 1.5, "bold": main})
    return out + [{"type": "line", "from": ids[a], "to": ids[b], "x1": 0, "y1": 0, "x2": 1, "y2": 1, "text": word, "color": "$muted",
                   "head": "both" if (b, a) in ways else "end"} for a, b, word in joined]


def whiteboard_doc(given: dict[str, Any], theme: str = "teal") -> dict[str, Any]:
    return clean_doc("whiteboard", {"w": 1280, "h": 720, "theme": THEMES.get(theme, THEMES["teal"]), "pages": [{"items": whiteboard_items(given)}]})


def design_doc(given: dict[str, Any], size: str = "post", theme: str = "teal") -> dict[str, Any]:
    """A poster: one headline, one line under it, a few facts, one call to act."""
    w, h = DESIGN_SIZES.get(size, DESIGN_SIZES["post"])
    unit, edge = min(w, h) / 1080, min(w, h) * 0.08
    tag, title = _line(given.get("tag"), 40), _line(given.get("title"), 120)
    sub, action = _text(given.get("text"), 300).strip(), _line(given.get("action"), 60)
    points, contact = _points(given.get("points"), 5), _line(given.get("contact"), 160)
    room = w - 2 * edge
    big = _fit(title, ((16, 128), (30, 100), (50, 80), (80, 64)), 52) * unit
    if h < w * 0.7:
        big *= 0.82
    items: list[dict[str, Any]] = [_box(0, 0, w, h * 0.028, "$accent")]
    y = h * 0.028 + edge * 0.8
    if tag:
        wide = min(room, len(tag) * 18 * unit + 56 * unit)
        items.append(_box(edge, y, wide, 54 * unit, "$soft", "pill", text=tag, size=26 * unit, bold=True, color="$accent"))
        y += 86 * unit
    tall = big * 1.22 * lines_needed(title, big, room)
    items.append(_t(edge, y, room, tall, title, big, bold=True))
    y += tall + 26 * unit
    if sub:
        size_ = 36 * unit
        tall = size_ * 1.45 * lines_needed(sub, size_, room)
        items.append(_t(edge, y, room, tall, sub, size_, color="$muted"))
        y += tall + 30 * unit
    foot = h - edge - (96 * unit if action else 0) - (62 * unit if contact else 0)
    if points and foot - y > 60 * unit:
        words = _bullets(points)
        items.append(_t(edge, y, room, foot - y - 20 * unit, words, _body_size(words, room, foot - y - 20 * unit, tuple(round(s * unit) for s in (38, 34, 30, 26, 22)))))
    if action:
        items.append(_box(edge, foot, min(room, max(320 * unit, len(action) * 23 * unit + 90 * unit)), 92 * unit, "$accent", "pill", text=action, size=36 * unit, bold=True, color="$on"))
    if contact:
        items.append(_t(edge, h - edge - 44 * unit, room, 44 * unit, contact, 26 * unit, color="$muted"))
    return clean_doc("design", {"w": w, "h": h, "theme": THEMES.get(theme, THEMES["teal"]), "pages": [{"items": items}]})


# --- Tables of numbers ---------------------------------------------------------------------------


def cell_value(value: str) -> Any:
    from uap.file_maker import _number as read_number

    text = re.sub(r"\*\*|__|`", "", str(value or "")).strip()
    if percent := re.fullmatch(r"(-?\d+(?:[.,]\d+)?)\s*%", text):
        return float(percent[1].replace(",", "."))
    number = read_number(text)
    return text if number is None else number


def table_source(title: str, rows: list[list[str]]) -> dict[str, Any] | None:
    """A source from a table whose first row holds the names. A closing total would be counted twice, so it goes."""
    from uap.file_maker import _is_total

    if len(rows) < 2:
        return None
    body = rows[1:-1] if len(rows) > 3 and _is_total(rows[-1]) else rows[1:]
    return clean_source({"title": title, "columns": rows[0], "rows": [[cell_value(cell) for cell in row] for row in body]})


def numeric_columns(source: dict[str, Any]) -> list[str]:
    out = []
    for place, name in enumerate(source["columns"]):
        cells = [row[place] for row in source["rows"] if row[place] not in ("", None)]
        if cells and sum(isinstance(cell, (int, float)) for cell in cells) >= len(cells) * 0.8:
            out.append(name)
    return out


def starter_widgets(source: dict[str, Any]) -> list[dict[str, Any]]:
    """Totals, one chart and the table: a first view of any data, for the person to change."""
    figures = numeric_columns(source)
    label = next((name for name in source["columns"] if name not in figures), source["columns"][0] if source["columns"] else "")
    figures = [name for name in figures if name != label]
    widgets = [{"type": "kpi", "title": name, "source": source["id"], "values": [name], "span": 3} for name in figures[:4]]
    if figures:
        place = source["columns"].index(label)
        timed = sum(bool(re.search(r"\d{1,4}[/-]\d{1,2}|(?i:th[aá]ng|tu[aầ]n|ng[aà]y|month|week|q[1-4])", str(row[place]))) for row in source["rows"])
        line = timed >= len(source["rows"]) * 0.6 and len(source["rows"]) > 2
        widgets.append({"type": "line" if line else "bar" if len(source["rows"]) < 9 else "hbar", "title": figures[0], "source": source["id"], "label": label,
                        "values": figures[:1], "span": 12, "order": "given" if line else "high", "top": 0 if line else 12})
    return [*widgets, {"type": "table", "title": source["title"], "source": source["id"], "span": 12}]


def dashboard_doc(sources: list[dict[str, Any]], widgets: list[Any] | None = None, theme: str = "teal") -> dict[str, Any]:
    widgets = widgets or [widget for source in sources[:3] for widget in starter_widgets(source)]
    return clean_doc("dashboard", {"theme": THEMES.get(theme, THEMES["teal"]), "sources": sources, "widgets": widgets})


def _same(a: str, b: str) -> bool:
    from uap.text_fold import fold

    return fold(a) == fold(b)


def from_artifact(artifact: dict[str, Any], kind: str) -> dict[str, Any]:
    """A deck or a dashboard from a file that an answer made."""
    from uap import file_maker

    title, text = str(artifact.get("title") or ""), str(artifact.get("text") or "")
    if kind == "slides":
        rows = []
        for page in file_maker.slides(title, text):
            table = next((item["rows"] for item in page["items"] if item["type"] == "table"), None)
            points = [f"{item['label']} {item['text']}" if item["type"] == "number" else item["text"] for item in page["items"] if item["type"] != "table"]
            plain = [re.sub(r"(\*\*|__|`)", "", point) for point in points]
            one = len(plain) == 1 and page["items"][0]["type"] == "text"
            rows.append({"title": page["title"], "table": table, **({"text": plain[0]} if one else {"points": plain})})
        if rows and not _same(rows[0]["title"], title) and (rows[0].get("table") or rows[0].get("points")):
            rows.insert(0, {"title": title})
        return slides_doc(rows)
    sources = []
    for name, _notes, rows in file_maker._sheets(title, text):
        source = table_source(name or title, rows)
        # A sheet that calculates with formulas has no values here to draw.
        if source and not any(str(cell).startswith("=") for row in source["rows"] for cell in row) and numeric_columns(source):
            sources.append(source)
    if not sources:
        raise BoardProblem("no table with numbers")
    return dashboard_doc(sources[:6])


def read_workbook(raw: bytes) -> list[dict[str, Any]]:
    """The sheets of an Excel file as sources, with the values that Excel last worked out."""
    import datetime as dates
    import io
    import zipfile

    from openpyxl import load_workbook

    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as packed:
            if sum(part.file_size for part in packed.infolist()) > 80_000_000:
                raise BoardProblem("the file is too large")
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        out = []
        for sheet in book.worksheets[:6]:
            rows = []
            for cells in sheet.iter_rows(max_row=MAX_ROWS + 20, max_col=MAX_COLUMNS, values_only=True):
                row = [cell.isoformat()[:10] if isinstance(cell, (dates.datetime, dates.date)) else "" if cell is None else cell for cell in cells]
                if any(cell != "" for cell in row):
                    rows.append([cell if isinstance(cell, (int, float)) and not isinstance(cell, bool) else str(cell) for cell in row])
            # A title above the table has one cell. The names of the columns fill at least two.
            while rows and sum(cell != "" for cell in rows[0]) < 2:
                rows.pop(0)
            if len(rows) > 1:
                width = max(place + 1 for row in rows for place, cell in enumerate(row) if cell != "")
                source = clean_source({"title": sheet.title, "columns": rows[0][:width], "rows": [row[:width] for row in rows[1:]]})
                if source:
                    out.append(source)
    except BoardProblem:
        raise
    except Exception as exc:  # noqa: BLE001 - any fault here means that the file is not a workbook that can be read
        raise BoardProblem("the file cannot be read") from exc
    if not out:
        raise BoardProblem("no table with numbers")
    return out
