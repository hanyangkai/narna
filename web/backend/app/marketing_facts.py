"""The figures a company run may use for marketing and sales: the last 30 days against the 30 days before.

Code counts everything here, and what is not stored is named as missing. No customer name, phone, or message goes in.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from .shop_routines import _channel, _money

log = logging.getLogger(__name__)

DAYS = 30
TOP_PRODUCTS = 12
UNSOLD_PRODUCTS = 8
TOP_POSTS = 12
MARKETPLACES = {"shopee": "Shopee", "lazada": "Lazada", "tiktok_shop": "TikTok Shop", "other": "Sàn khác"}


def marketing_files(db: Session, org_id: int) -> list[dict[str, str]]:
    from .shop.models import Shop

    shops = db.query(Shop).filter(Shop.org_id == org_id).order_by(Shop.id.asc()).limit(3).all()
    files: list[dict[str, str]] = []
    for shop in shops:
        parts = []
        for build in (_shop_facts, _affiliate_facts):
            try:
                parts.append(build(db, shop))
            except Exception:  # noqa: BLE001 - a run without figures is better than no run
                log.exception("marketing facts failed for shop %s", shop.id)
                db.rollback()
                parts.append("Có lỗi khi đọc một phần số liệu. Coi phần đó là chưa biết, không phải bằng 0.")
        text = "\n\n".join(part for part in parts if part)
        files.append({"name": f"marketing-facts:{shop.name or shop.id}", "text": text[:11000]})
    return files


def _change(now: int, before: int) -> str:
    if not before:
        return "kỳ trước không có"
    percent = round(100 * (now - before) / before)
    return "không đổi" if percent == 0 else f"{'tăng' if percent > 0 else 'giảm'} {abs(percent)}%"


def _shop_facts(db: Session, shop: Any) -> str:
    from .shop.commerce.analytics import executive, local_today
    from .shop.commerce.catalog import catalog_products
    from .shop.crm.dashboard import build_dashboard

    end = local_today(shop)
    start = end - timedelta(days=DAYS - 1)
    before_end = start - timedelta(days=1)
    now = executive(db, shop, start, end)
    before = executive(db, shop, before_end - timedelta(days=DAYS - 1), before_end)
    catalog = {str(item.get("name") or ""): item for item in catalog_products(db, shop)}
    currency = str(now["currency"] or "")

    def money(value: Any) -> str:
        return _money(value, currency)

    lines = [f"# Số bán của shop, {start:%d/%m/%Y} đến {end:%d/%m/%Y}, so với 30 ngày trước đó"]
    kpis, old = now["kpis"], before["kpis"]
    if not kpis["orders"] and not old["orders"]:
        lines.append("Chưa có đơn nào được lưu trong 60 ngày. Đây là thiếu số liệu trong NARNA, chưa chắc là shop không bán được.")
    else:
        lines.append(f"Đơn: {kpis['orders']} ({_change(kpis['orders'], old['orders'])}, kỳ trước {old['orders']}). Đơn hủy: {kpis['canceled']}.")
        lines.append(f"Doanh thu: {money(kpis['revenue'])} ({_change(kpis['revenue'], old['revenue'])}, kỳ trước {money(old['revenue'])}).")
        if kpis["average_order_value"]:
            lines.append(f"Trung bình một đơn: {money(kpis['average_order_value'])}.")

    channels = sorted(now["sales_by_platform"].items(), key=lambda row: -row[1]["revenue"])
    if channels:
        lines.append("\n## Theo kênh")
        lines += [f"- {_channel(key)}: {row['orders']} đơn, {money(row['revenue'])}" for key, row in channels]

    sold = {name: row for name, row in now["sales_by_product"].items() if name}
    if sold:
        lines.append("\n## Theo sản phẩm")
        lines.append("Giá vốn và lãi chỉ để chủ xem, không đưa vào bài đăng hay tin nhắn cho khách.")
        lines.append("Doanh thu ở đây là giá nhân số lượng, chưa trừ giảm giá cả đơn. Lãi gộp mới trừ giá vốn.")
        for name, row in sorted(sold.items(), key=lambda item: -item[1]["revenue"])[:TOP_PRODUCTS]:
            old_qty = int((before["sales_by_product"].get(name) or {}).get("qty") or 0)
            bits = [f"bán {row['qty']} ({_change(row['qty'], old_qty)})", f"doanh thu {money(row['revenue'])}"]
            if row["cost"] is None:
                bits.append("chưa có giá vốn")
            else:
                bits.append(f"lãi gộp {money(row['revenue'] - row['cost'] * row['qty'])}")
            bits.append(_stock(catalog.get(name)))
            bits.append(_features((catalog.get(name) or {}).get("note")))
            lines.append(f"- {name}: {', '.join(bits)}")

    unsold = [item for name, item in catalog.items() if name and name not in sold]
    if unsold:
        lines.append(f"\n## Đang có mà 30 ngày chưa bán được ({len(unsold)} món)")
        for item in unsold[:UNSOLD_PRODUCTS]:
            bits = [f"giá {money(item['price'])}" if item.get("price") else "chưa ghi giá"]
            if item.get("cost") is None:
                bits.append("chưa có giá vốn")
            else:
                bits.append(f"giá vốn {money(item['cost'])}")
                if item.get("price"):
                    bits.append(f"lãi gộp {money(item['price'] - item['cost'])} một món")
            lines.append(f"- {item['name']}: {', '.join([*bits, _stock(item), _features(item.get('note'))])}")

    board = build_dashboard(db, shop, start, end)["kpis"]
    lines.append("\n## Khách")
    if board["conversations"]:
        lines.append(
            f"- {board['conversations']} cuộc trò chuyện, {board['converted']} cuộc ra đơn ({board['conversion_rate']:g}%)."
        )
    else:
        lines.append("- Chưa có cuộc trò chuyện nào được lưu, nên chưa biết tỷ lệ chốt.")
    if board["new_customers"] or board["returning_customers"]:
        lines.append(f"- {board['new_customers']} khách mới, {board['returning_customers']} khách mua lại.")

    missing = ["chi phí quảng cáo", "phí sàn", "phí ship shop chịu", "lượt xem và lượt bấm của từng bài đăng"]
    no_cost = [name for name in {**sold, **catalog} if name and (catalog.get(name) or {}).get("cost") is None]
    if no_cost:
        missing.append(f"giá vốn của {len(no_cost)} món ({', '.join(no_cost[:5])}{'...' if len(no_cost) > 5 else ''})")
    lines.append("\n## Số còn thiếu, không được tự nghĩ ra")
    lines += [f"- {item}" for item in missing]
    return "\n".join(lines)


def _stock(item: dict[str, Any] | None) -> str:
    stock = (item or {}).get("stock")
    if stock is None:
        return "chưa ghi tồn kho"
    return f"còn {stock}" if stock > 0 else "HẾT HÀNG"


def _features(note: Any) -> str:
    """What the owner wrote about the product. Without it, a writer must not make up features."""
    text = " ".join(str(note or "").split())[:200]
    return f"đặc điểm chủ ghi: {text}" if text else "chủ chưa ghi đặc điểm"


def _affiliate_facts(db: Session, shop: Any) -> str:
    """Commission per post for the last 30 days. Empty when the shop does no affiliate work."""
    from .shop.affiliate.models import AffiliateConversion, AffiliateItem, AffiliatePost

    items = db.query(AffiliateItem).filter(AffiliateItem.shop_id == shop.id).order_by(AffiliateItem.id.desc()).all()
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=DAYS)
    sales = (
        db.query(AffiliateConversion)
        .filter(AffiliateConversion.shop_id == shop.id, AffiliateConversion.ordered_at >= start - timedelta(days=DAYS))
        .all()
    )
    if not items and not sales:
        return ""
    names = {item.id: item for item in items}
    posts = {post.id: post for post in db.query(AffiliatePost).filter(AffiliatePost.shop_id == shop.id)}

    def when(row: Any) -> datetime:
        value = row.ordered_at
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)

    def total(rows: list[Any], status: str) -> int:
        return sum(int(row.commission or 0) for row in rows if row.status == status)

    def orders(rows: list[Any]) -> int:
        return len({(row.provider, row.order_id or row.external_id) for row in rows if row.status != "rejected"})

    def money(value: Any) -> str:
        return _money(value, "VND")

    now = [row for row in sales if when(row) >= start]
    before = [row for row in sales if when(row) < start]
    lines = ["# Tiếp thị liên kết, 30 ngày gần nhất"]
    if now or before:
        lines.append(
            f"Hoa hồng đã duyệt {money(total(now, 'approved'))}, đang chờ {money(total(now, 'hold'))} (chưa phải tiền đã có), "
            f"bị hủy {money(total(now, 'rejected'))}. {orders(now)} đơn, kỳ trước {orders(before)} đơn."
        )
        groups: dict[int | None, list[Any]] = defaultdict(list)
        markets: dict[str, list[Any]] = defaultdict(list)
        for row in now:
            groups[row.post_id].append(row)
            markets[row.marketplace].append(row)

        def earned(rows: list[Any]) -> int:
            return total(rows, "approved") + total(rows, "hold")

        def figures(rows: list[Any]) -> str:
            return (
                f"{orders(rows)} đơn, đã duyệt {money(total(rows, 'approved'))}, "
                f"đang chờ {money(total(rows, 'hold'))}, bị hủy {money(total(rows, 'rejected'))}"
            )

        if markets:
            lines.append("\n## Theo sàn")
            for key, rows in sorted(markets.items(), key=lambda row: -earned(row[1])):
                lines.append(f"- {MARKETPLACES.get(key, key)}: {figures(rows)}")
        if groups:
            lines.append("\n## Theo bài")
            for post_id, rows in sorted(groups.items(), key=lambda row: (row[0] is None, -earned(row[1])))[:TOP_POSTS]:
                post = posts.get(post_id) if post_id is not None else None
                item = names.get(post.item_id) if post else None
                label = f"{item.name if item and item.name else 'Bài'} trên {_channel(post.channel)}" if post else "Đơn không gắn được với bài nào"
                lines.append(f"- {label}: {figures(rows)}")
    else:
        lines.append("Chưa có đơn hoa hồng nào được lưu trong 60 ngày. Hãy nhập báo cáo hoặc kết nối mạng tiếp thị để có số.")
    if items:
        lines.append(f"\n## Sản phẩm đang làm ({len(items)})")
        for item in items[:TOP_PRODUCTS]:
            bits = [MARKETPLACES.get(item.marketplace, item.marketplace)]
            bits.append(f"giá {money(item.price)}" if item.price else "chưa nhập giá")
            # The rate is a percent, as the owner typed it.
            bits.append(f"hoa hồng {item.commission_rate:g}%" if item.commission_rate else "chưa nhập tỷ lệ hoa hồng")
            if item.price and item.commission_rate:
                bits.append(f"khoảng {money(round(item.price * item.commission_rate / 100))} một đơn")
            made = [post for post in posts.values() if post.item_id == item.id]
            live = sum(1 for post in made if post.status == "published")
            bits.append(f"{len(made)} bài, {live} đã đăng")
            bits.append(_features(item.notes))
            lines.append(f"- {item.name or 'Chưa đặt tên'}: {', '.join(bits)}")
    lines.append("\n## Số còn thiếu, không được tự nghĩ ra")
    lines += ["- lượt xem và lượt bấm link của từng bài", "- giá và tỷ lệ hiện tại trên sàn, vì số ở trên do chủ nhập"]
    return "\n".join(lines)
