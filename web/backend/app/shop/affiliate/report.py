"""Read the commission CSV a user exports from Shopee Affiliate.

Shopee publishes no column list, so columns are matched by meaning (Vietnamese or English).
When a needed column is missing the import stops and says which one.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import datetime, tzinfo
from typing import Any

from ..textutil import normalize

MAX_ROWS = 50_000


class ReportError(ValueError):
    code = "bad_report"


def _find(keys: list[str], *patterns: str) -> int | None:
    for pattern in patterns:
        for i, key in enumerate(keys):
            if re.search(pattern, key):
                return i
    return None


def money(raw: str) -> int:
    """`15.120`, `15,120`, `15120.50`, `15.120,5` and `₫15,120` all read as VND."""
    s = re.sub(r"[^\d.,-]", "", raw or "")
    if not s or s == "-":
        return 0
    last = max(s.rfind("."), s.rfind(","))
    if last >= 0:
        head, tail = s[:last], s[last + 1:]
        same_sep_again = s[last] in head
        # Three digits after the last separator are thousands: VND amounts have no such decimals.
        if len(tail) == 3 or same_sep_again:
            s = head + tail
        else:
            s = head + "D" + tail
    s = s.replace(".", "").replace(",", "").replace("D", ".")
    try:
        return round(float(s))
    except ValueError as exc:
        raise ReportError(f"Không đọc được số tiền: {raw[:40]}") from exc


def _when(raw: str, tz: tzinfo) -> datetime | None:
    raw = (raw or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M",
                "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=tz)
        except ValueError:
            continue
    return None


def _status(raw: str) -> str:
    s = normalize(raw)
    if re.search(r"huy|cancel|hoan tra|refund|return|invalid|khong hop le|reject|fraud", s):
        return "rejected"
    # "Completed" is the order's state; Shopee may still adjust it, but the commission is confirmed.
    if re.search(r"hoan thanh|hoan tat|complete|paid|da thanh toan", s) and not re.search(r"chua|un ?paid|not ", s):
        return "approved"
    return "hold"


def parse(text: str, tz: tzinfo) -> list[dict[str, Any]]:
    text = text.lstrip("\ufeff")
    first = text.split("\n", 1)[0]
    delimiter = max(",;\t", key=first.count)
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    keys = [normalize(h) for h in next(reader, [])]
    cols = {
        "order": _find(keys, r"^(id don hang|ma don hang|order id)$", r"^order sn$"),
        "status": _find(keys, r"^trang thai (dat|don) hang$", r"^order status$", r"^trang thai$", r"^status$"),
        "time": _find(keys, r"^thoi gian dat hang$", r"^order time$", r"^purchase time$"),
        "item_money": _find(keys, r"^tong hoa hong san pham", r"^(total )?item (total )?commission"),
        "order_money": _find(keys, r"^tong hoa hong don hang", r"^(total )?order (total )?commission", r"^total commission"),
    }
    names = {"order": "ID đơn hàng", "status": "Trạng thái đơn", "time": "Thời gian đặt hàng"}
    missing = [label for key, label in names.items() if cols[key] is None]
    if cols["item_money"] is None and cols["order_money"] is None:
        missing.append("Tổng hoa hồng")
    if missing:
        raise ReportError("File thiếu cột: " + ", ".join(missing))
    item = _find(keys, r"^(item id|id san pham|ma san pham)$")
    model = _find(keys, r"^(model id|id mau ma|id phan loai)$")
    subs = [i for i, k in enumerate(keys) if re.fullmatch(r"sub ?id ?\d?", k)]

    def cell(row: list[str], i: int | None) -> str:
        return row[i].strip() if i is not None and i < len(row) else ""

    out: dict[str, dict[str, Any]] = {}
    seen_lines: dict[str, int] = {}
    for n, row in enumerate(reader, start=2):
        if n > MAX_ROWS:
            raise ReportError("File quá dài, hãy xuất từng tháng")
        order = cell(row, cols["order"])
        if not order:
            continue
        when = _when(cell(row, cols["time"]), tz)
        if when is None:
            raise ReportError(f"Dòng {n}: không đọc được thời gian đặt hàng")
        by_item = cols["item_money"] is not None
        if by_item:
            line = f"{order}:{cell(row, item)}:{cell(row, model)}"
            seen_lines[line] = seen_lines.get(line, 0) + 1
            ext = line if seen_lines[line] == 1 else f"{line}:{seen_lines[line]}"
        else:
            ext = order  # the order total repeats on every item line: keep it once
        out[ext[:160]] = {
            "external_id": ext[:160], "order_id": order[:80], "codes": [cell(row, i) for i in subs],
            "marketplace": "shopee", "status": _status(cell(row, cols["status"])),
            "commission": money(cell(row, cols["item_money"] if by_item else cols["order_money"])),
            "ordered_at": when,
        }
    if not out:
        raise ReportError("File không có đơn nào")
    return list(out.values())
