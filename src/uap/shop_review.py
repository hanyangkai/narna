"""One supervised 30-day shop review. Missing numbers stay missing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_ASK = (
    "30-day shop",
    "30 day shop",
    "last 30 days",
    "review the last 30",
    "shop review",
    "báo cáo 30 ngày",
    "bao cao 30 ngay",
    "xem 30 ngày",
    "xem 30 ngay",
    "doanh thu 30 ngày",
    "doanh thu 30 ngay",
    "đánh giá shop 30",
    "danh gia shop 30",
)


def wants_shop_review(message: str) -> bool:
    text = " ".join(str(message or "").lower().split())
    return any(phrase in text for phrase in _ASK)


def sales_from_files(files: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    for item in files or []:
        if str(item.get("name") or "") != "shop-30-day.json":
            continue
        try:
            data = json.loads(str(item.get("text") or ""))
        except Exception:
            return None
        return data if isinstance(data, dict) else None
    return None


def build_shop_review(sales: dict[str, Any] | None, *, shop_note: str = "") -> dict[str, Any]:
    """Return a report from stored figures only. Do not invent orders or revenue."""
    row = sales if isinstance(sales, dict) else {}
    available = bool(row.get("available"))
    lines = ["30-day shop review"]
    if not available:
        lines.append("Sales data is unavailable. No shop orders are stored for this workspace, so orders and revenue are not estimated.")
    else:
        start = str(row.get("from") or "")
        end = str(row.get("to") or "")
        window = f"{start} to {end}" if start and end else "the last 30 days"
        lines.append(f"Window: {window}.")
        lines.append(f"Shops counted: {int(row.get('shopCount') or 0)}.")
        lines.append(f"Orders: {int(row.get('orders') or 0)}.")
        revenue = row.get("revenue")
        currency = str(row.get("currency") or "").strip()
        if revenue is None:
            lines.append("Revenue: unavailable.")
        else:
            lines.append(f"Revenue: {int(revenue)}" + (f" {currency}" if currency else "") + ".")
    note = " ".join(str(shop_note or "").split())
    if note:
        lines.append(note[:400])
    lines.append("This review does not publish, message customers, or change prices. Those actions still need approval.")
    text = "\n".join(lines)
    return {
        "ok": True,
        "available": available,
        "orders": int(row.get("orders") or 0) if available else None,
        "revenue": row.get("revenue") if available else None,
        "currency": str(row.get("currency") or "") if available else "",
        "text": text,
    }


def save_shop_review(workspace: str | Path, report: dict[str, Any]) -> dict[str, Any]:
    from .agent_artifacts import ArtifactStore

    artifact = ArtifactStore(workspace).save(
        title="30-day shop review",
        text=str(report.get("text") or ""),
        kind="report",
    )
    return artifact
