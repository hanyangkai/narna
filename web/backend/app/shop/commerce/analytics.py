"""Profit and commerce analytics. Unavailable metrics stay null and are listed as missing."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..models import Shop, ShopOrder
from .canonical import backfill_legacy_orders, index_records
from .catalog import catalog_products
from .locale import shop_locale, zone_for
from .orders_intel import _order_links
from .util import iso, loads


def local_today(shop: Shop) -> date:
    return datetime.now(zone_for(shop)).date()


def _local_date(shop: Shop, dt: datetime | None) -> date | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(zone_for(shop)).date()


_CANCELED = {"canceled", "cancelled"}


def _canceled(status: str | None) -> bool:
    return (status or "").lower() in _CANCELED


def _orders(db: Session, shop: Shop) -> list[dict[str, Any]]:
    """Read canonical order fields when a sync wrote them. Fall back to shop_orders."""
    backfill_legacy_orders(db, shop)
    rows = (db.query(ShopOrder)
            .filter(ShopOrder.shop_id == shop.id, ShopOrder.source != "playground").all())
    links = _order_links(db, shop, [row.id for row in rows])
    canonical = index_records(db, shop, "order")
    linked: set[str] = set()
    facts: list[dict[str, Any]] = []
    for row in rows:
        try:
            items = json.loads(row.items_json or "[]")
        except json.JSONDecodeError:
            items = []
        fact = {
            "source": row.source,
            "status": row.status,
            "total_amount": row.total_amount,
            "created_at": row.created_at,
            "items": items,
            "from_canonical": False,
        }
        external_id = links.get(row.id) or f"shop-{row.id}"
        record = None
        if external_id:
            linked.add(external_id)
            record = canonical.get((row.source, external_id))
            if record is None:
                record = next((item for (_platform, ext), item in canonical.items() if ext == external_id), None)
        if record is not None:
            fields = loads(record.fields_json, {})
            if fields.get("total_amount") is not None:
                fact["total_amount"] = int(fields["total_amount"])
            if fields.get("status"):
                fact["status"] = str(fields["status"])
            if isinstance(fields.get("items"), list):
                fact["items"] = fields["items"]
            if record.source_timestamp is not None:
                fact["created_at"] = record.source_timestamp
            fact["from_canonical"] = True
        facts.append(fact)
    for (_platform, external_id), record in canonical.items():
        if external_id in linked:
            continue
        fields = loads(record.fields_json, {})
        if fields.get("total_amount") is None:
            continue
        facts.append({
            "source": record.platform,
            "status": str(fields.get("status") or ""),
            "total_amount": int(fields["total_amount"]),
            "created_at": record.source_timestamp or record.last_sync_at,
            "items": fields.get("items") if isinstance(fields.get("items"), list) else [],
            "from_canonical": True,
        })
    return facts


def executive(db: Session, shop: Shop, start: date | None = None, end: date | None = None,
              platform: str | None = None, product: str | None = None) -> dict[str, Any]:
    end = end or local_today(shop)
    start = start or (end - timedelta(days=6))
    products = {p["name"]: p for p in catalog_products(db, shop)}
    rows = []
    for o in _orders(db, shop):
        d = _local_date(shop, o["created_at"])
        if d is None or d < start or d > end:
            continue
        source = o["source"]
        if platform and source != platform and (source if source != "messenger" else "facebook") != platform:
            continue
        rows.append(o)

    active = [o for o in rows if not _canceled(o["status"])]
    canceled = [o for o in rows if _canceled(o["status"])]
    revenue = sum(o["total_amount"] for o in active)
    aov = round(revenue / len(active), 2) if active else None

    cogs = 0
    cogs_known = True
    by_product: dict[str, dict[str, Any]] = defaultdict(lambda: {"qty": 0, "revenue": 0, "cost": None})
    by_platform: dict[str, dict[str, Any]] = defaultdict(lambda: {"orders": 0, "revenue": 0})
    trend: dict[str, int] = defaultdict(int)

    for o in active:
        src = "facebook" if o["source"] == "messenger" else o["source"]
        by_platform[src]["orders"] += 1
        by_platform[src]["revenue"] += o["total_amount"]
        d = _local_date(shop, o["created_at"])
        if d:
            trend[d.isoformat()] += o["total_amount"]
        items = o["items"]
        if product:
            items = [i for i in items if product.lower() in (i.get("name") or "").lower()]
        for it in items:
            name = it.get("name") or ""
            qty = int(it.get("qty") or 0)
            line = int(it.get("unit_price") or 0) * qty
            by_product[name]["qty"] += qty
            by_product[name]["revenue"] += line
            cost = (products.get(name) or {}).get("cost")
            if isinstance(cost, (int, float)):
                cogs += int(cost) * qty
                by_product[name]["cost"] = int(cost)
            else:
                cogs_known = False

    gross_profit = (revenue - cogs) if cogs_known and active else None
    missing = []
    if not cogs_known:
        missing.append("product_cost")
    missing.extend(["ad_spend", "fulfillment_cost", "payment_fees"])

    inventory = catalog_products(db, shop)
    low = [p for p in inventory if p.get("stock") is not None and p["stock"] <= 5]

    return {
        "range": {"from": start.isoformat(), "to": end.isoformat(), "timezone": shop_locale(shop)["timezone"]},
        "currency": shop_locale(shop)["currency"],
        "filters": {"platform": platform, "product": product},
        "kpis": {
            "revenue": revenue,
            "orders": len(active),
            "canceled": len(canceled),
            "average_order_value": aov,
            "gross_profit": gross_profit,
            "contribution_margin": None,
            "ad_spend": None,
            "cac": None,
            "roas": None,
            "refunds": None,
        },
        "missing_fields": missing,
        "methodology": {
            "revenue": "Tổng total_amount của đơn không hủy trong khoảng ngày theo múi giờ của shop. Đơn playground bị loại.",
            "gross_profit": "Doanh thu − giá vốn × số lượng, chỉ khi mọi dòng hàng đều có cost trong catalog.",
            "contribution_margin": "Cần giá vốn, phí sàn, ads và phí ship — chưa đủ dữ liệu thì để trống.",
            "roas": "Chỉ tính khi có chi phí ads và doanh thu được xác minh. Không dùng số nền tảng tự báo nếu chưa đối soát.",
        },
        "sources": ["shop_ci_canonical", "shop_orders", "shop_knowledge.products"],
        "freshness": {"orders": "live_db", "generated_at": iso(datetime.now(timezone.utc))},
        "sales_by_platform": dict(by_platform),
        "sales_by_product": dict(by_product),
        "sales_trend": [{"date": k, "revenue": trend[k]} for k in sorted(trend)],
        "inventory_health": {"skus": len(inventory), "low_stock": len(low)},
        "invented": False,
    }


def answer_question(db: Session, shop: Shop, question: str) -> dict[str, Any]:
    q = (question or "").lower()
    today = local_today(shop)
    data = executive(db, shop, start=today.replace(day=1), end=today)
    if "contribution" in q or "biên" in q or "lợi nhuận" in q or "losing" in q or "lỗ" in q:
        return {
            "answer": "Chưa tính được biên đóng góp vì thiếu giá vốn, phí ads hoặc phí vận chuyển trên một phần dữ liệu.",
            "metrics": data["kpis"], "missing_fields": data["missing_fields"],
            "methodology": data["methodology"], "freshness": data["freshness"], "sources": data["sources"],
        }
    if "tiktok" in q and "shopee" in q:
        plat = data["sales_by_platform"]
        return {
            "answer": "So sánh doanh thu đơn đã ghi nhận theo nguồn. Đây là số đơn trong Nana, không phải báo cáo sàn đầy đủ nếu chưa đồng bộ.",
            "comparison": {"tiktok_shop": plat.get("tiktok_shop"), "shopee": plat.get("shopee")},
            "missing_fields": data["missing_fields"], "methodology": data["methodology"],
            "freshness": data["freshness"], "sources": data["sources"],
        }
    if "giảm" in q or "decrease" in q or "sales" in q:
        return {
            "answer": f"Doanh thu kỳ này là {data['kpis']['revenue']} từ {data['kpis']['orders']} đơn. "
                      "Muốn giải thích nguyên nhân cần thêm ads, tồn kho và traffic — các trường còn thiếu được liệt kê.",
            "metrics": data["kpis"], "trend": data["sales_trend"],
            "missing_fields": data["missing_fields"], "methodology": data["methodology"],
            "freshness": data["freshness"], "sources": data["sources"],
        }
    platforms = data["sales_by_platform"]
    top = max(platforms.items(), key=lambda kv: kv[1]["revenue"], default=(None, None))
    return {
        "answer": (f"Kênh doanh thu cao nhất trong dữ liệu đơn hiện có: {top[0]}." if top[0]
                   else "Chưa có đơn trong kỳ để so sánh kênh."),
        "metrics": data["kpis"], "sales_by_platform": platforms,
        "missing_fields": data["missing_fields"], "methodology": data["methodology"],
        "freshness": data["freshness"], "sources": data["sources"],
    }
