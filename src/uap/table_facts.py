"""Exact totals for a table a person pastes or attaches.

Language models add long columns wrongly. The sums are computed here and handed to the model as facts.
"""

from __future__ import annotations

import csv
import re
from collections import defaultdict
from typing import Any

from .file_maker import _cells, _number, _RULE
from .knowledge_files import CUT
from .text_fold import fold

_QTY = r"(so luong|sl|qty|quantity|so don|da ban|units?)"
_PRICE = r"(gia ban|don gia|gia|price|unit price|selling price)"
_COST = r"(gia von|gia nhap|von|cost|unit cost|cogs)"
_NOT_ADDED = re.compile(r"\b(id|ma|stt|no|sdt|dien thoai|phone|nam|year|thang|month|ngay|date)\b")
_DATE = re.compile(r"^(?:(\d{4})[-/](\d{1,2})[-/]\d{1,2}|\d{1,2}[-/](\d{1,2})[-/](\d{4}))")
_MAX_ROWS = 20000


def _split(line: str, mark: str) -> list[str]:
    if mark == "|":
        return _cells(line)
    try:
        return [cell.strip() for cell in next(csv.reader([line], delimiter=mark))]
    except (csv.Error, StopIteration):
        return []


def _value(text: str) -> float | None:
    raw = text.strip()
    if short := re.fullmatch(r"(?i)(-?\d+(?:[.,]\d+)?)\s*(k|tr|triệu)", raw):
        return float(short[1].replace(",", ".")) * (1_000 if short[2].lower() == "k" else 1_000_000)
    number = _number(raw)
    return float(number) if number is not None else None


def tables(text: str) -> list[list[list[str]]]:
    """Runs of lines that split into the same number of cells, with a header and at least two rows."""
    found: list[list[list[str]]] = []
    lines = str(text or "").splitlines()
    index = 0
    while index < len(lines):
        best: list[list[str]] = []
        for mark in ("\t", "|", ";", ","):
            if mark not in lines[index]:
                continue
            header = _split(lines[index], mark)
            if len(header) < 2 or any(len(cell) > 40 for cell in header) or any(_value(cell) is not None for cell in header):
                continue
            rows = [header]
            cursor = index + 1
            while cursor < len(lines) and len(rows) <= _MAX_ROWS:
                if mark == "|" and _RULE.match(lines[cursor]) and "-" in lines[cursor]:
                    cursor += 1
                    continue
                cells = _split(lines[cursor], mark) if mark in lines[cursor] else []
                if len(cells) != len(header):
                    break
                rows.append(cells)
                cursor += 1
            if len(rows) > len(best):
                best, end = rows, cursor
        if len(best) >= 3:
            found.append(best)
            index = end
        else:
            index += 1
    return found


def _show(value: float) -> str:
    return f"{value:,.0f}".replace(",", ".") if value == int(value) else f"{value:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")


def _find(names: list[str], numeric: set[int], pattern: str, skip: set[int]) -> int | None:
    for index, name in enumerate(names):
        if index in numeric and index not in skip and re.fullmatch(rf"{pattern}(\W.*)?", name):
            return index
    return None


def _describe(rows: list[list[str]]) -> list[str]:
    header = rows[0]
    body = [row for row in rows[1:] if not re.match(r"(tong|total)\b", fold(row[0]))]
    if len(body) < 2:
        return []
    names = [fold(name.replace("_", " ")) for name in header]
    values = [[_value(cell) for cell in row] for row in body]
    numeric = {
        column
        for column in range(len(header))
        if all(row[column] is not None or not body[r][column].strip() for r, row in enumerate(values))
        and any(row[column] is not None for row in values)
    }
    if not numeric:
        return []
    out = [f"Rows: {len(body)}"]
    cost = _find(names, numeric, _COST, set())
    quantity = _find(names, numeric, _QTY, set())
    price = _find(names, numeric, _PRICE, {cost} if cost is not None else set())
    rates = {price, cost} if quantity is not None else set()
    measures: dict[str, list[float]] = {}
    for column in sorted(numeric):
        if _NOT_ADDED.search(names[column]):
            continue
        numbers = [row[column] for row in values if row[column] is not None]
        if column in rates:
            out.append(f"{header[column]}: lowest {_show(min(numbers))}, highest {_show(max(numbers))}")
            continue
        measures[header[column]] = [row[column] or 0.0 for row in values]
        out.append(
            f"{header[column]}: total {_show(sum(numbers))}, average {_show(round(sum(numbers) / len(numbers), 2))}, "
            f"lowest {_show(min(numbers))}, highest {_show(max(numbers))}"
        )
    if quantity is not None and price is not None:
        revenue = [(row[quantity] or 0) * (row[price] or 0) for row in values]
        name = f"Revenue ({header[quantity]} x {header[price]})"
        measures[name] = revenue
        out.append(f"{name}: total {_show(sum(revenue))}")
        if cost is not None:
            profit = [sales - (row[quantity] or 0) * (row[cost] or 0) for sales, row in zip(revenue, values)]
            name = f"Gross profit ({header[quantity]} x ({header[price]} - {header[cost]}))"
            measures[name] = profit
            share = f", margin {_show(round(100 * sum(profit) / sum(revenue), 1))}%" if sum(revenue) else ""
            out.append(f"{name}: total {_show(sum(profit))}{share}")
    for column in range(len(header)):
        if column in numeric or not measures:
            continue
        keys = [row[column].strip() for row in body]
        dates = [_DATE.match(key) for key in keys]
        label = header[column]
        if all(dates):
            keys = [f"{m[1] or m[4]}-{int(m[2] or m[3]):02d}" for m in dates if m]
            label = "month"
        groups: dict[str, list[int]] = defaultdict(list)
        for position, key in enumerate(keys):
            groups[key or "(blank)"].append(position)
        if not 1 < len(groups) <= 60 or (len(groups) == len(body) and len(body) > 12):
            continue
        main = list(measures)[-1]
        ranked = sorted(groups.items(), key=lambda item: -sum(measures[main][i] for i in item[1]))
        if label == "month":
            ranked = sorted(groups.items())
        out.append(f"By {label}:")
        for key, positions in ranked[:20]:
            out.append(f"  - {key}: " + "; ".join(f"{name} {_show(sum(series[i] for i in positions))}" for name, series in measures.items()))
    return out


def table_facts(message: str, files: list[dict[str, Any]] | None = None) -> str:
    """Facts about every table in the message and its files. Empty when there is none."""
    texts = [("the message", message), *[(str(item.get("name") or "file"), str(item.get("text") or "")) for item in files or []]]
    out: list[str] = []
    for source, text in texts:
        if text.startswith(CUT):
            continue  # It carries the totals of the whole file. A sum over the rows that are left would be wrong.
        for rows in tables(text)[:3]:
            lines = _describe(rows)
            if lines:
                out.append(f"Table in {source}, columns {', '.join(rows[0])}:")
                out.extend(lines)
    return "\n".join(out)[:6000]
