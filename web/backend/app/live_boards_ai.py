"""NARNA writes a board from a request, or changes the part the person points at.

The model returns content only. The layout comes from ``live_boards``, so a small model still gives a clean board.
Numbers that the person did not give are taken out: a made-up chart looks as true as a real one.
"""

from __future__ import annotations

import json
import re
from typing import Any

from uap.untrusted import fence_untrusted

from . import live_boards as boards

_RULES = (
    "Write in the language of the request, with correct Vietnamese tone marks. Use only facts and numbers that the person gave. "
    "Write real wording, not a template. Only where one number, name or date is missing inside a line, write a blank such as [doanh thu tháng]. A line is never only a blank. Never make up figures, customers, quotes, reviews, or prices. "
    "Return one JSON object and nothing else."
)

_NEW = {
    "slides": (
        "Write a slide deck. Return {\"title\": deck name, \"theme\": \"teal\"|\"night\"|\"sand\"|\"plain\", \"slides\": [slide, ...]}. "
        "Make 6 to 12 slides unless the person gives a count. The first has layout \"cover\" with title and text (one line). The last has layout \"closing\" with the next step. "
        "Every other slide has \"title\" (one sentence that states the point), \"notes\" (two or three sentences to say aloud) and exactly one body: "
        "\"points\": [2 to 5 short lines], or \"numbers\": [{\"value\": \"120 đơn\", \"label\": \"...\"}] up to 4, or \"steps\": [{\"title\", \"text\"}] up to 5 for things in order, "
        "or \"columns\": [{\"title\", \"text\"}] 2 to 4 for things side by side, or \"table\": [[header...], [row...]], "
        "or \"chart\": {\"type\": \"bar\"|\"hbar\"|\"line\"|\"donut\", \"labels\": [...], \"series\": [{\"name\", \"values\": [numbers]}], \"unit\"} only from numbers the person gave. "
        "Use different bodies through the deck."
    ),
    "whiteboard": (
        "Lay out a whiteboard. Return {\"title\", \"text\": one or two sentences with the main point, and one or both of "
        "\"columns\": [{\"title\", \"notes\": [short notes]}] for groups, lists, a brainstorm, SWOT or a kanban board, "
        "\"nodes\": [{\"id\", \"text\": up to 8 words, \"shape\": \"round\"|\"diamond\"|\"pill\"|\"ellipse\", \"main\": true for the one that matters most}] with "
        "\"links\": [{\"from\", \"to\", \"text\": optional short label}] for a process, a flow, an organisation or a mind map}. "
        "A diamond is a decision, and its links say yes or no. Pick what shows the idea best. Up to 24 blocks and 6 columns."
    ),
    "design": (
        "Write the words of one poster or social picture. Return {\"title\": headline of 2 to 7 words, \"tag\": short label or \"\", \"text\": one line under the headline, "
        "\"points\": up to 4 short facts, \"action\": 2 to 5 words on a button, \"contact\": the contact details that the person gave or \"\", \"theme\": \"teal\"|\"night\"|\"sand\"|\"plain\"}. "
        "No unproven claims such as best or number one."
    ),
}

_WIDGETS = (
    "Choose what a dashboard shows. Return {\"title\", \"widgets\": [...]}. A widget is {\"type\": \"kpi\"|\"bar\"|\"hbar\"|\"line\"|\"area\"|\"donut\"|\"table\", \"title\": what it tells, \"source\": source id, "
    "\"label\": the column with names or dates, \"values\": [number columns, exactly as named], \"math\": \"sum\"|\"avg\"|\"count\"|\"max\"|\"min\"|\"last\", \"unit\": \"đ\" or other or \"\", "
    "\"order\": \"given\"|\"high\"|\"low\", \"top\": how many rows or 0 for all, \"span\": 3, 4, 6, 8 or 12 of 12}. "
    "Start with 2 to 4 kpi of span 3 or 4, then 1 to 4 charts, then a table. line is for dates, hbar for a ranking, donut only for up to 6 parts of one whole. "
    "Never put columns with different units in one chart. Do not write numbers yourself: they come from the data."
)

_EDIT = (
    "Change a page of a {kind} as the person asks, and nothing else. The page is {w} by {h} units, with x and y from the top left. "
    "Return {{\"say\": one short sentence on what you changed, \"change\": [{{\"id\": existing id, and only the fields that change}}], \"add\": [new items without id], \"remove\": [ids]{slides}}}. "
    "Item types: text {{x,y,w,h,text,size,bold,italic,align,color}}, shape {{x,y,w,h,shape,fill,text,size,color}}, note {{x,y,w,h,text,fill}}, "
    "table {{x,y,w,h,rows,size}}, chart {{x,y,w,h,chart:{{type,labels,series:[{{name,values}}],unit}}}}, line {{from,to,text}}. "
    "Colors are $bg, $ink, $muted, $accent, $soft, $on or #rrggbb. A line that starts with \"- \" is a bullet. "
    "Text must fit its box: about w / (size * 0.56) letters a line, and size * 1.45 a line in height. Keep new items inside the page and off the others."
)


class AskProblem(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _complete(router: Any, system: str, user: str) -> dict[str, Any]:
    if getattr(router, "provider", "") == "mock":
        raise AskProblem("no_model")
    messages = [{"role": "system", "content": f"{system}\n{_RULES}"}, {"role": "user", "content": user}]
    for _attempt in range(2):
        try:
            text = router.complete(messages=messages, task="reason", max_tokens=8192, response_format="json").content
        except Exception as exc:  # noqa: BLE001 - the person gets one plain message for every provider fault
            raise AskProblem("busy") from exc
        try:
            found = json.loads(text[text.index("{") : text.rindex("}") + 1])
        except ValueError:
            continue
        if isinstance(found, dict):
            return found
    raise AskProblem("unclear")


# --- Numbers -------------------------------------------------------------------------------------


def _digits(value: Any) -> str:
    """1.200.000, 1,2 and 1200 share their digits, so that "1,2 triệu" covers 1200000."""
    return re.sub(r"\D", "", f"{value:f}" if isinstance(value, float) else str(value)).strip("0")


def known_digits(text: str) -> set[str]:
    return {_digits(found) for found in re.findall(r"\d[\d.,]*", text)} | {""}


def _honest_chart(chart: Any, known: set[str]) -> dict[str, Any] | None:
    cleaned = boards.clean_chart(chart)
    if cleaned is None:
        return None
    values = [value for row in cleaned["series"] for value in row["values"] if value is not None]
    return cleaned if values and any(values) and all(_digits(value) in known for value in values) else None


def _honest_slides(rows: Any, known: set[str]) -> list[dict[str, Any]]:
    out = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        row = dict(row)
        if row.get("chart"):
            row["chart"] = _honest_chart(row["chart"], known)
        if isinstance(row.get("numbers"), list):
            for pair in row["numbers"]:
                if isinstance(pair, dict) and any(_digits(found) not in known for found in re.findall(r"\d[\d.,]*", str(pair.get("value") or ""))):
                    pair["value"] = "[số liệu]"
        out.append(row)
    return out


# --- New boards ----------------------------------------------------------------------------------


def write_board(router: Any, kind: str, ask: str, material: str, *, size: str = "post") -> tuple[str, dict[str, Any]]:
    """The title and content of a new board."""
    user = f"Request:\n{ask}"
    if material:
        user += f"\n\n{fence_untrusted('material from the person', material)}"
    given = _complete(router, _NEW[kind], user)
    title, theme = boards._line(given.get("title"), 120), str(given.get("theme") or "teal")
    if kind == "slides":
        rows = _honest_slides(given.get("slides"), known_digits(f"{ask}\n{material}"))
        if len(rows) < 2:
            raise AskProblem("unclear")
        return title, boards.slides_doc(rows, theme)
    doc = boards.whiteboard_doc(given, theme) if kind == "whiteboard" else boards.design_doc(given, size, theme)
    if len(doc["pages"][0]["items"]) < 2:
        raise AskProblem("unclear")
    return title, doc


def read_tables(text: str) -> list[dict[str, Any]]:
    """Tables that the person pasted: Markdown, tabs from a spreadsheet, or commas."""
    import csv

    from uap.file_maker import blocks

    found = [boards.table_source("", block["rows"]) for block in blocks(text) if block["type"] == "table"]
    if not found:
        lines = [line for line in text.splitlines() if line.strip()]
        for split in ("\t", ";", ","):
            rows = list(csv.reader(lines, delimiter=split))
            width = len(rows[0]) if rows else 0
            if width > 1 and len(rows) > 1 and all(len(row) == width for row in rows):
                found = [boards.table_source("", rows)]
                break
    return [source for source in found if source and boards.numeric_columns(source)]


def _described(sources: list[dict[str, Any]]) -> str:
    rows = [{"source": s["id"], "title": s["title"], "columns": s["columns"], "number columns": boards.numeric_columns(s),
             "rows": len(s["rows"]), "first rows": s["rows"][:5]} for s in sources]
    return fence_untrusted("data", json.dumps(rows, ensure_ascii=False))


def _checked_widgets(given: Any, sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep the widgets whose columns are really there."""
    by_id, out = {source["id"]: source for source in sources}, []
    for row in given if isinstance(given, list) else []:
        if not isinstance(row, dict):
            continue
        if row.get("type") == "text":
            out.append(row)
            continue
        source = by_id.get(str(row.get("source"))) or (sources[0] if len(sources) == 1 else None)
        if source is None:
            continue
        kind, values = row.get("type"), [name for name in boards._list(row.get("values"), 8) if name in source["columns"]]
        if kind != "table" and row.get("math") != "count":
            values = [name for name in values if name in boards.numeric_columns(source)]
            if not values:
                continue
        if kind in boards.CHARTS and row.get("label") not in source["columns"]:
            continue
        out.append({**row, "source": source["id"], "values": values})
    return out


def write_dashboard(router: Any, ask: str, material: str, sources: list[dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    """``sources`` are live figures with their rows, used when the person pasted no numbers."""
    tables = read_tables(material) or read_tables(ask)
    text = f"{ask}\n{material}"
    if not tables and len(re.findall(r"\d[\d.,]*", text)) >= 3:
        found = _complete(router, "Read the numbers in the text into one table. Return {\"title\", \"columns\": [names], \"rows\": [[cells]]}, with numbers as plain numbers "
                          "in full (1,2 triệu is 1200000) and an empty text where a value is missing.", fence_untrusted("text from the person", text))
        known, rows = known_digits(text), found.get("rows")
        rows = [["" if isinstance(cell, (int, float)) and _digits(cell) not in known else cell for cell in row] for row in rows if isinstance(row, list)] if isinstance(rows, list) else []
        source = boards.clean_source({"title": found.get("title"), "columns": found.get("columns"), "rows": rows})
        tables = [source] if source and source["rows"] and boards.numeric_columns(source) else []
    tables = tables or sources
    if not tables:
        raise AskProblem("need_data")
    given = _complete(router, _WIDGETS, f"Request:\n{ask}\n\n{_described(tables)}")
    widgets = _checked_widgets(given.get("widgets"), tables)
    return boards._line(given.get("title"), 120), boards.dashboard_doc(tables, widgets)


# --- Changing a part -----------------------------------------------------------------------------

_LOOKS = {"italic": False, "align": "left", "valign": "top", "bold": False}


def _short(item: dict[str, Any]) -> dict[str, Any]:
    """An item without the fields that have their usual value. Pen strokes only say where they are."""
    if item["type"] == "pen":
        return {"id": item["id"], "type": "pen", "x": min(item["points"][0::2]), "y": min(item["points"][1::2])}
    return {key: value for key, value in item.items() if _LOOKS.get(key, "\0") != value and key not in {"group", "lock"}}


def change_page(router: Any, kind: str, doc: dict[str, Any], page_id: str, chosen: list[str], ask: str) -> tuple[str, dict[str, Any]]:
    page = next((row for row in doc["pages"] if row["id"] == page_id), doc["pages"][0])
    place = doc["pages"].index(page)
    items = [_short(item) for item in page["items"][:250]]
    more = "" if kind != "slides" else (
        ", \"notes\": new speaker notes if asked, \"after\": number of the slide that new ones follow (this one unless the person says where, the last one for the end), \"slides\": whole new slides, only if asked, each {{\"title\", \"notes\"}} with one of "
        "\"points\", \"numbers\": [{{value,label}}], \"steps\": [{{title,text}}], \"columns\": [{{title,text}}], \"table\", \"chart\"")
    where = f"\nThe person selected these items, and \"this\" means them: {json.dumps(chosen)}" if chosen else ""
    # What the other slides say, so that a new one (questions, a summary) can be written from them.
    others = [{"slide": n, "text": "\n".join(item["text"] for item in row["items"] if item.get("text"))[:600]} for n, row in enumerate(doc["pages"], 1)] if kind == "slides" else []
    context = json.dumps({"page": place + 1, "all slides": others, "notes": page["notes"], "items": items}, ensure_ascii=False)
    size = ("no edge, so any", "size") if kind == "whiteboard" else (doc["w"], doc["h"])
    given = _complete(router, _EDIT.format(kind=kind, w=size[0], h=size[1], slides=more.replace("{{", "{").replace("}}", "}")),
                      f"Request:\n{ask}{where}\n\n{fence_untrusted('page', context)}")
    known = known_digits(f"{ask}\n{context}")
    allowed = set(chosen)
    by_id = {item["id"]: item for item in page["items"]}
    changed = 0
    for row in boards._list(given.get("change"), 300):
        old = by_id.get(str(row.get("id"))) if isinstance(row, dict) else None
        if old is None or old.get("lock") or (allowed and old["id"] not in allowed):
            continue
        if "chart" in row:
            row["chart"] = _honest_chart({**old.get("chart", {}), **row["chart"]} if isinstance(row["chart"], dict) else None, known)
            if row["chart"] is None:
                continue
        fresh = boards.clean_item({**old, **row, "type": old["type"]})
        if fresh and fresh != old:
            page["items"][page["items"].index(old)] = fresh
            changed += 1
    gone = {str(row) for row in boards._list(given.get("remove"), 300) if not allowed or str(row) in allowed}
    kept = [item for item in page["items"] if item["id"] not in gone or item.get("lock")]
    changed += len(page["items"]) - len(kept)
    page["items"] = kept
    for row in boards._list(given.get("add"), 60):
        if isinstance(row, dict):
            row = {key: value for key, value in row.items() if key != "id"}
            if row.get("type") == "chart":
                row["chart"] = _honest_chart(row.get("chart"), known)
            fresh = boards.clean_item(row)
            if fresh:
                page["items"].append(fresh)
                changed += 1
    if kind == "slides":
        if isinstance(given.get("notes"), str) and given["notes"].strip():
            page["notes"], changed = given["notes"], changed + 1
        extra = [boards.slide(row) for row in _honest_slides(given.get("slides"), known)[:15]]
        after = given.get("after")
        spot = after if type(after) is int and 0 <= after <= len(doc["pages"]) else place + 1
        doc["pages"][spot:spot] = extra
        changed += len(extra)
    if not changed:
        raise AskProblem("nothing_changed")
    return boards._line(given.get("say"), 240), boards.clean_doc(kind, doc)


def change_dashboard(router: Any, doc: dict[str, Any], sources: list[dict[str, Any]], chosen: list[str], ask: str) -> tuple[str, dict[str, Any]]:
    """``sources`` are those of the dashboard with their rows filled in."""
    known = [{key: value for key, value in widget.items()} for widget in doc["widgets"]]
    where = f"\nThe person selected these, and \"this\" means them: {json.dumps(chosen)}" if chosen else ""
    given = _complete(
        router, f"{_WIDGETS}\nThis dashboard exists already. Return {{\"say\": one short sentence on what you changed, \"widgets\": the whole list in its new order, "
        "with the id of each one that stays}}. Keep everything that the person did not ask about exactly as it is. A widget {\"type\": \"text\", \"title\", \"text\"} holds a note.",
        f"Request:\n{ask}{where}\n\n{fence_untrusted('widgets', json.dumps(known, ensure_ascii=False))}\n\n{_described(sources)}",
    )
    old = {widget["id"]: widget for widget in doc["widgets"]}
    rows = [{**old.get(str(row.get("id")), {}), **row} for row in boards._list(given.get("widgets"), 60) if isinstance(row, dict)]
    fresh = boards.clean_doc("dashboard", {**doc, "widgets": _checked_widgets(rows, sources)})
    if not fresh["widgets"] or fresh["widgets"] == doc["widgets"]:
        raise AskProblem("nothing_changed")
    return boards._line(given.get("say"), 240), fresh
