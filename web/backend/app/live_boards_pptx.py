"""A PowerPoint file from a board. Texts, shapes, tables and charts stay editable in PowerPoint."""

from __future__ import annotations

import io
import re
from typing import Any, Callable

SERIES = {
    "light": ("257de0", "f47230", "00b894", "f2a600", "ee7fac", "008a17", "6a4ce2", "ec4647"),
    "dark": ("338ced", "e76624", "00a888", "d28e05", "e24d8b", "0aac23", "9887ef", "eb6263"),
}
_PX = 9525
_LONGEST = 5000  # PowerPoint takes slides of up to 56 inches


def is_dark(color: str) -> bool:
    r, g, b = (int(color[place : place + 2], 16) for place in (1, 3, 5))
    return 0.299 * r + 0.587 * g + 0.114 * b < 110


def route(line: dict[str, Any], boxes: dict[str, dict[str, Any]]) -> list[tuple[float, float]]:
    """The points of a line. Same rules as route() in web/frontend/src/pages/boards/draw.ts."""
    a, b = boxes.get(line.get("from") or ""), boxes.get(line.get("to") or "")
    a = a or {"x": line["x1"], "y": line["y1"], "w": 0, "h": 0}
    b = b or {"x": line["x2"], "y": line["y2"], "w": 0, "h": 0}
    ax, ay, bx, by = a["x"] + a["w"] / 2, a["y"] + a["h"] / 2, b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
    if not line.get("from") and not line.get("to"):
        return [(ax, ay), (bx, by)]
    side = max(b["x"] - a["x"] - a["w"], a["x"] - b["x"] - b["w"])
    down = max(b["y"] - a["y"] - a["h"], a["y"] - b["y"] - b["h"])
    if side < 0 and down < 0:
        return [(ax, ay), (bx, by)]
    if side >= down:
        x1, x2 = (a["x"] + a["w"], b["x"]) if bx > ax else (a["x"], b["x"] + b["w"])
        if abs(ay - by) < 6:
            return [(x1, (ay + by) / 2), (x2, (ay + by) / 2)]
        middle = (x1 + x2) / 2
        return [(x1, ay), (middle, ay), (middle, by), (x2, by)]
    y1, y2 = (a["y"] + a["h"], b["y"]) if by > ay else (a["y"], b["y"] + b["h"])
    if abs(ax - bx) < 6:
        return [((ax + bx) / 2, y1), ((ax + bx) / 2, y2)]
    middle = (y1 + y2) / 2
    return [(ax, y1), (ax, middle), (bx, middle), (bx, y2)]


def _bounds(items: list[dict[str, Any]]) -> tuple[float, float, float, float]:
    boxes = {item["id"]: item for item in items if "w" in item}
    xs, ys = [], []
    for item in items:
        if item["type"] == "line":
            for x, y in route(item, boxes):
                xs.append(x)
                ys.append(y)
        elif item["type"] == "pen":
            xs += item["points"][0::2]
            ys += item["points"][1::2]
        else:
            xs += [item["x"], item["x"] + item["w"]]
            ys += [item["y"] - (34 if item["type"] == "frame" else 0), item["y"] + item["h"]]
    if not xs:
        return 0, 0, 1280, 720
    return min(xs) - 48, min(ys) - 48, max(xs) - min(xs) + 96, max(ys) - min(ys) + 96


def pptx(kind: str, title: str, doc: dict[str, Any], picture: Callable[[str], bytes | None]) -> bytes:
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
    from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.oxml.ns import qn
    from pptx.util import Emu, Pt

    theme, deck = doc["theme"], Presentation()
    left = top = 0.0
    width, height = doc["w"], doc["h"]
    if kind == "whiteboard":
        left, top, width, height = _bounds([item for page in doc["pages"] for item in page["items"]])
    scale = min(1.0, _LONGEST / max(width, height))
    # PowerPoint also refuses slides under one inch.
    deck.slide_width, deck.slide_height = Emu(int(max(96, width * scale) * _PX)), Emu(int(max(96, height * scale) * _PX))

    def px(value: float) -> Any:
        return Emu(int(value * scale * _PX))

    def color(value: str) -> Any:
        return RGBColor.from_string((theme[value[1:]] if value.startswith("$") else value).lstrip("#").upper())

    def size(value: float) -> Any:
        return Pt(max(1, round(value * scale * 0.75, 1)))

    def write(frame: Any, item: dict[str, Any], pad: float) -> None:
        frame.word_wrap = True
        frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = px(pad)
        frame.vertical_anchor = {"top": MSO_ANCHOR.TOP, "middle": MSO_ANCHOR.MIDDLE, "bottom": MSO_ANCHOR.BOTTOM}[item["valign"]]
        for order, line in enumerate(item["text"].split("\n")):
            paragraph = frame.paragraphs[0] if order == 0 else frame.add_paragraph()
            paragraph.alignment = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}[item["align"]]
            paragraph.line_spacing = 1.15
            if bullet := re.match(r"\s*[-•]\s+(.*)$", line):
                line = bullet[1]
                settings, indent = paragraph._p.get_or_add_pPr(), int(item["size"] * scale * 1.1 * _PX)
                settings.set("marL", str(indent))
                settings.set("indent", str(-indent))
                settings.append(settings.makeelement(qn("a:buChar"), {"char": "•"}))
            run = paragraph.add_run()
            run.text = line
            run.font.size, run.font.bold, run.font.italic, run.font.name = size(item["size"]), item["bold"], item["italic"], "Arial"
            run.font.color.rgb = color(item["color"])

    def stroke(line: Any, value: str, wide: float, *, dash: bool = False, heads: str = "none") -> None:
        if value == "none" or not wide:
            line.fill.background()
            return
        line.color.rgb, line.width = color(value), px(wide)
        settings = line._get_or_add_ln()
        if dash:
            settings.append(settings.makeelement(qn("a:prstDash"), {"val": "dash"}))
        if heads == "both":
            settings.append(settings.makeelement(qn("a:headEnd"), {"type": "triangle"}))
        if heads in {"end", "both"}:
            settings.append(settings.makeelement(qn("a:tailEnd"), {"type": "triangle"}))

    def path(slide: Any, points: list[tuple[float, float]]) -> Any:
        spots = [(int((x - left) * scale * _PX), int((y - top) * scale * _PX)) for x, y in points]
        builder = slide.shapes.build_freeform(*spots[0], scale=1.0)
        builder.add_line_segments(spots[1:], close=False)
        shape = builder.convert_to_shape()
        shape.fill.background()
        shape.shadow.inherit = False
        return shape

    forms = {"rect": MSO_SHAPE.RECTANGLE, "round": MSO_SHAPE.ROUNDED_RECTANGLE, "ellipse": MSO_SHAPE.OVAL, "diamond": MSO_SHAPE.DIAMOND,
             "pill": MSO_SHAPE.ROUNDED_RECTANGLE, "triangle": MSO_SHAPE.ISOSCELES_TRIANGLE, "hexagon": MSO_SHAPE.HEXAGON}
    kinds = {"bar": XL_CHART_TYPE.COLUMN_CLUSTERED, "hbar": XL_CHART_TYPE.BAR_CLUSTERED, "line": XL_CHART_TYPE.LINE_MARKERS,
             "area": XL_CHART_TYPE.AREA, "donut": XL_CHART_TYPE.DOUGHNUT}

    def draw_chart(slide: Any, item: dict[str, Any], place: tuple[Any, ...], hues: tuple[str, ...]) -> None:
        given = item["chart"]
        data = CategoryChartData()
        data.categories = given["labels"]
        for row in given["series"][:1] if given["type"] == "donut" else given["series"]:
            data.add_series(row["name"] or title, row["values"])
        chart = slide.shapes.add_chart(kinds[given["type"]], *place, data).chart
        chart.font.size, chart.font.name, chart.font.color.rgb = size(item["size"]), "Arial", color("$muted")
        chart.has_title = False
        chart.has_legend = given["type"] == "donut" or len(given["series"]) > 1
        if chart.has_legend:
            chart.legend.position, chart.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
        if given["type"] == "donut":
            for order in range(len(given["labels"])):
                fill = chart.plots[0].series[0].points[order].format.fill
                fill.solid()
                fill.fore_color.rgb = RGBColor.from_string(hues[order % 8].upper())
            return
        for order, row in enumerate(chart.plots[0].series):
            hue = RGBColor.from_string(hues[order % 8].upper())
            if given["type"] == "line":
                row.format.line.color.rgb, row.format.line.width, row.smooth = hue, Pt(2), False
                row.marker.format.fill.solid()
                row.marker.format.fill.fore_color.rgb = hue
            else:
                row.format.fill.solid()
                row.format.fill.fore_color.rgb = hue
        if given["type"] in {"bar", "hbar"}:
            chart.plots[0].gap_width = 70
        chart.value_axis.major_gridlines.format.line.color.rgb = color("$line")
        chart.value_axis.format.line.fill.background()
        chart.category_axis.format.line.color.rgb = color("$line")
        chart.value_axis.tick_labels.number_format, chart.value_axis.tick_labels.number_format_is_linked = "#,##0.##", False
        if given["type"] == "hbar":
            chart.category_axis.reverse_order = True

    for page in doc["pages"]:
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.background.fill.solid()
        paper = theme[page["bg"][1:]] if page["bg"].startswith("$") else theme["bg"] if page["bg"] == "none" else page["bg"]
        slide.background.fill.fore_color.rgb = RGBColor.from_string(paper[1:].upper())
        hues = SERIES["dark" if is_dark(paper) else "light"]
        boxes = {item["id"]: item for item in page["items"] if "w" in item}
        for item in page["items"]:
            sort = item["type"]
            if sort == "line":
                points = route(item, boxes)
                if len(points) == 2:
                    (x1, y1), (x2, y2) = points
                    shape = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, px(x1 - left), px(y1 - top), px(x2 - left), px(y2 - top))
                else:
                    shape = path(slide, points)
                stroke(shape.line, item["color"], item["width"], dash=item["dash"], heads=item["head"])
                if item["text"]:
                    x, y = (points[0][0] + points[-1][0]) / 2, (points[0][1] + points[-1][1]) / 2
                    label = slide.shapes.add_textbox(px(x - left - 90), px(y - top - 14), px(180), px(28))
                    write(label.text_frame, {"text": item["text"], "size": 15, "bold": False, "italic": False, "align": "center", "valign": "middle", "color": "$ink"}, 2)
                continue
            if sort == "pen":
                shape = path(slide, list(zip(item["points"][0::2], item["points"][1::2])))
                stroke(shape.line, item["color"], item["width"])
                continue
            place = (px(item["x"] - left), px(item["y"] - top), px(item["w"]), px(item["h"]))
            if sort == "text":
                write(slide.shapes.add_textbox(*place).text_frame, item, 0)
            elif sort in {"shape", "note"}:
                shape = slide.shapes.add_shape(forms[item.get("shape", "rect")], *place)
                shape.shadow.inherit = False
                if item.get("shape") in {"round", "pill"}:
                    shape.adjustments[0] = 0.5 if item["shape"] == "pill" else min(0.5, 14 / min(item["w"], item["h"]))
                if item["fill"] == "none":
                    shape.fill.background()
                else:
                    shape.fill.solid()
                    shape.fill.fore_color.rgb = color(item["fill"])
                stroke(shape.line, item.get("stroke", "none"), item.get("width", 0))
                write(shape.text_frame, item, 12)
            elif sort == "frame":
                shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, *place)
                shape.shadow.inherit = False
                shape.fill.solid()
                shape.fill.fore_color.rgb = color("$soft" if item["fill"] == "none" else item["fill"])
                stroke(shape.line, "$line", 1)
                label = slide.shapes.add_textbox(px(item["x"] - left), px(item["y"] - top - 32), px(item["w"]), px(28))
                write(label.text_frame, {"text": item["text"], "size": 20, "bold": True, "italic": False, "align": "left", "valign": "middle", "color": "$ink"}, 0)
            elif sort == "image":
                data = picture(item["image"])
                if data is None:
                    continue
                shape = slide.shapes.add_picture(io.BytesIO(data), *place[:2])
                shown, wanted = shape.width / shape.height, item["w"] / item["h"]
                if item["fit"] == "cover":
                    cut = (1 - wanted / shown) / 2 if shown > wanted else (1 - shown / wanted) / 2
                    if shown > wanted:
                        shape.crop_left = shape.crop_right = cut
                    else:
                        shape.crop_top = shape.crop_bottom = cut
                    shape.width, shape.height = place[2], place[3]
                else:
                    w, h = (item["w"], item["w"] / shown) if shown > wanted else (item["h"] * shown, item["h"])
                    shape.left, shape.top = px(item["x"] - left + (item["w"] - w) / 2), px(item["y"] - top + (item["h"] - h) / 2)
                    shape.width, shape.height = px(w), px(h)
            elif sort == "table":
                rows = item["rows"]
                table = slide.shapes.add_table(len(rows), len(rows[0]), *place).table
                for r, row in enumerate(rows):
                    table.rows[r].height = px(item["h"] / len(rows))
                    for c, value in enumerate(row):
                        cell = table.cell(r, c)
                        write(cell.text_frame, {"text": value, "size": item["size"], "bold": r == 0, "italic": False, "align": "left", "valign": "middle",
                                                "color": "$on" if r == 0 else item["color"]}, 6)
                        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                        cell.fill.solid()
                        cell.fill.fore_color.rgb = color("$accent" if r == 0 else "$soft" if r % 2 == 0 else "$bg")
            elif sort == "chart":
                draw_chart(slide, item, place, hues)
        if page["notes"]:
            slide.notes_slide.notes_text_frame.text = page["notes"]
    deck.core_properties.title, deck.core_properties.author = title, ""
    buffer = io.BytesIO()
    deck.save(buffer)
    return buffer.getvalue()
