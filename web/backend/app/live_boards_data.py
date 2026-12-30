"""Live figures of the account's own shop, as tables that a dashboard can draw."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from .models import Organization

_NAMES = {
    "vi": {"day": "Ngày", "revenue": "Doanh thu", "orders": "Số đơn", "channel": "Kênh", "product": "Sản phẩm", "qty": "Số lượng", "period": "Kỳ", "before": "Kỳ trước",
           "now": "Kỳ này", "average": "Giá trị mỗi đơn", "new": "Khách mới", "back": "Khách quay lại"},
    "en": {"day": "Day", "revenue": "Revenue", "orders": "Orders", "channel": "Channel", "product": "Product", "qty": "Quantity", "period": "Period", "before": "Previous",
           "now": "Current", "average": "Average order", "new": "New customers", "back": "Returning customers"},
}
_CHANNELS = {"messenger": "Facebook", "facebook": "Facebook", "instagram": "Instagram", "zalo": "Zalo", "tiktok": "TikTok Shop", "tiktok_shop": "TikTok Shop",
             "shopee": "Shopee", "lazada": "Lazada", "threads": "Threads", "telegram": "Telegram", "manual": "Nhập tay"}


def shops(db: Session, org: Organization) -> list[dict[str, Any]]:
    from .shop.models import Shop

    rows = db.query(Shop).filter(Shop.org_id == org.id).order_by(Shop.is_demo, Shop.id).all()
    return [{"id": shop.id, "name": shop.name, "currency": shop.currency} for shop in rows]


def fill(db: Session, org: Organization, sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The sources with their rows. A shop that is gone, or belongs to someone else, gives no rows and says so."""
    from .shop.crm.dashboard import build_dashboard, resolve_range
    from .shop.models import Shop

    made: dict[tuple[int, int], dict[str, Any]] = {}
    out = []
    for source in sources:
        if source["kind"] != "shop":
            out.append(source)
            continue
        query = db.query(Shop).filter(Shop.org_id == org.id)
        shop = (query.filter(Shop.id == source["shop"]) if source["shop"] else query.order_by(Shop.is_demo, Shop.id)).first()
        if shop is None:
            out.append({**source, "columns": [], "rows": [], "problem": "no_shop"})
            continue
        key = (shop.id, source["days"])
        if key not in made:
            _start, end = resolve_range(None, None)
            made[key] = build_dashboard(db, shop, end - timedelta(days=source["days"] - 1), end, "day" if source["days"] <= 92 else "week")
        figures, names = made[key], _NAMES[source["lang"]]
        if source["figure"] == "days":
            columns = ["day", "revenue", "orders"]
            rows = [[row["bucket"], row["revenue"], row["orders"]] for row in figures["series"]]
        elif source["figure"] == "channels":
            columns = ["channel", "revenue", "orders"]
            rows = [[_CHANNELS.get(row["channel"], row["channel"]), row["revenue"], row["orders"]] for row in figures["by_channel"]]
        elif source["figure"] == "products":
            columns = ["product", "revenue", "qty"]
            rows = [[row["name"], row["revenue"], row["qty"]] for row in figures["top_products"]]
        else:
            columns, now, before = ["period", "revenue", "orders", "average", "new", "back"], figures["kpis"], figures["kpis"]["previous"]
            keys = ("revenue", "orders", "avg_order_value", "new_customers", "returning_customers")
            rows = [[names["before"], *[before[name] for name in keys]], [names["now"], *[now[name] for name in keys]]]
        out.append({**source, "columns": [names[column] for column in columns], "rows": rows, "at": figures["generated_at"], "currency": figures["currency"], "shopName": shop.name})
    return out


def shop_sources(lang: str = "vi", days: int = 30, shop: int = 0) -> list[dict[str, Any]]:
    titles = {"vi": {"totals": "Tổng quan", "days": "Doanh thu theo ngày", "channels": "Theo kênh bán", "products": "Sản phẩm bán chạy"},
              "en": {"totals": "Overview", "days": "Revenue by day", "channels": "By sales channel", "products": "Top products"}}[lang]
    return [{"id": f"shop_{figure}", "title": title, "kind": "shop", "figure": figure, "days": days, "shop": shop, "lang": lang} for figure, title in titles.items()]


def shop_widgets(lang: str = "vi", currency: str = "VND") -> list[dict[str, Any]]:
    n, unit = _NAMES[lang], "đ" if currency == "VND" else currency
    kpis = [("revenue", unit), ("orders", ""), ("average", unit), ("new", "")]
    title = {source["figure"]: source["title"] for source in shop_sources(lang)}
    return [
        *[{"type": "kpi", "title": n[name], "source": "shop_totals", "label": n["period"], "values": [n[name]], "math": "last", "unit": mark, "span": 3} for name, mark in kpis],
        {"type": "line", "title": title["days"], "source": "shop_days", "label": n["day"], "values": [n["revenue"]], "unit": unit, "span": 12},
        {"type": "hbar", "title": title["products"], "source": "shop_products", "label": n["product"], "values": [n["revenue"]], "unit": unit, "order": "high", "top": 8, "span": 6},
        {"type": "bar", "title": title["channels"], "source": "shop_channels", "label": n["channel"], "values": [n["revenue"]], "unit": unit, "order": "high", "span": 6},
    ]
