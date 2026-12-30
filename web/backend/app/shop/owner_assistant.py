"""Trợ lý Nana: the owner's chat assistant. Command-oriented, deterministic, grounded in shop data.

It can read orders/conversations/ads, draft posts, edit knowledge and run vouchers and points. It can NOT publish
posts or spend ad budget. It messages customers in one case only: a voucher for old customers, after showing how many
people it reaches and getting the owner's "gửi".
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from . import page_profiles
from .knowledge import load_knowledge, match_products, public_products, save_knowledge
from .llm import LLMProvider
from .loyalty import commands as loyalty_commands
from .models import Shop, ShopConversation, ShopOrder, ShopOwnerChat
from .orders import order_dict
from .plans import plan_allows, plan_spec
from .services.facebook import ads as ads_service
from .services.facebook import pages as pages_service
from .services.facebook.graph import FacebookGraph
from .textutil import extract_amounts, first_phrase, format_vnd, local_time, normalize
from .usage import quota_status

VN_TZ = timezone(timedelta(hours=7))

HELP = (
    "Mình có thể giúp bạn:\n"
    "• «Tóm tắt đơn hôm nay»\n"
    "• «Hội thoại nào cần người xử lý?»\n"
    "• «Soạn bài đăng về <sản phẩm/chủ đề>» (mình tạo bản nháp, bạn tự duyệt và đăng)\n"
    "• «Hiệu quả quảng cáo 7 ngày qua»\n"
    "• «Cập nhật giá <sản phẩm> thành 135k»\n"
    "• «Thêm FAQ: câu hỏi? câu trả lời»\n"
    "• «Tạo voucher giảm 10% cho đơn từ 300k, hết hạn 31/12»\n"
    "• «Tặng voucher 50k cho khách cũ 60 ngày chưa mua»\n"
    "• «Bật tích điểm, mua 10k được 1 điểm, 1 điểm = 300đ»\n"
    "• «Còn bao nhiêu hạn mức AI?»"
)


def _reply(text: str, action: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"reply": text, "action": action, "data": data or {}}


def _today_start_utc(now: datetime, shop: Shop | None = None) -> datetime:
    from .commerce.locale import zone_for

    zone = zone_for(shop) if shop is not None else VN_TZ
    local = now.astimezone(zone).replace(hour=0, minute=0, second=0, microsecond=0)
    return local.astimezone(timezone.utc)


def _orders_today(db: Session, shop: Shop, now: datetime) -> dict[str, Any]:
    since = _today_start_utc(now, shop)
    orders = db.query(ShopOrder).filter(ShopOrder.shop_id == shop.id, ShopOrder.created_at >= since, ShopOrder.source != "playground").order_by(
        ShopOrder.id.desc()).all()
    active = [o for o in orders if o.status != "canceled"]
    if not orders:
        return _reply("Hôm nay chưa có đơn hàng nào.", "orders_today", {"count": 0, "revenue": 0})
    revenue = sum(o.total_amount for o in active)
    lines = []
    for o in orders[:5]:
        items = ", ".join(f"{i['qty']}x {i['name']}" for i in json.loads(o.items_json or "[]"))
        lines.append(f"• #{o.id} {o.customer_name or 'Khách'} · {o.phone} · {items} · {format_vnd(o.total_amount)} [{o.status}]")
    text = f"Hôm nay có {len(orders)} đơn ({len(active)} đơn hiệu lực), tạm tính {format_vnd(revenue)}.\n" + "\n".join(lines)
    return _reply(text, "orders_today", {"count": len(orders), "revenue": revenue, "orders": [order_dict(o) for o in orders]})


def _needs_human(db: Session, shop: Shop) -> dict[str, Any]:
    convs = db.query(ShopConversation).filter(
        ShopConversation.shop_id == shop.id, ShopConversation.status == "needs_human"
    ).order_by(ShopConversation.last_message_at.desc()).all()
    if not convs:
        return _reply("Hiện không có hội thoại nào cần người xử lý.", "needs_human", {"count": 0})
    lines = [f"• #{c.id} {c.customer_name or c.psid} — lý do: {c.handoff_reason or 'cần người'}" for c in convs[:8]]
    return _reply(f"Có {len(convs)} hội thoại đang chờ bạn:\n" + "\n".join(lines), "needs_human",
                  {"count": len(convs), "conversation_ids": [c.id for c in convs]})


def _draft_post(db: Session, shop: Shop, text: str, provider: LLMProvider) -> dict[str, Any]:
    k = load_knowledge(db, shop.id)
    topic = re.sub(r"(?i)^\s*(soạn|viết|tạo|làm|draft)\s+(giúp\s+)?(mình\s+)?(một\s+)?(bài\s+(đăng|viết)?|post)?\s*(về|cho)?\s*", "", text).strip(" .:") or ""
    name = k.get("shop_name") or shop.name
    body = None
    try:
        out = provider.complete_json(
            "Bạn viết bài đăng Facebook tiếng Việt cho shop. Chỉ dùng giá/khuyến mãi có trong dữ liệu. Trả JSON {\"message\": str}.",
            json.dumps({"shop": name, "topic": topic, "products": public_products(k), "promos": k.get("promos"),
                        "website": k.get("website"), "tone": k.get("tone")}, ensure_ascii=False))
        body = (out or {}).get("message") if isinstance(out, dict) else None
    except Exception:  # noqa: BLE001
        body = None
    if not body:
        matches, amb = match_products(k, topic) if topic else ([], False)
        if matches and not amb:
            p = matches[0]
            price = f" chỉ {format_vnd(p['price'])}" if p.get("price") else ""
            old = f" (giá cũ {format_vnd(p['old_price'])})" if p.get("old_price") else ""
            body = f"✨ {name} — {p['name']}{price}{old}!\nInbox ngay để được tư vấn và chốt đơn nhanh nhé ❤️"
        elif k.get("business_type") == "service" and k.get("website"):
            body = f"🌙 {name}: {k.get('description') or topic}\nXem thêm tại {k['website']}"
        else:
            body = f"{name} xin chào! {topic}".strip() + "\nInbox shop để được tư vấn nhé ❤️"
    post = pages_service.create_draft(db, shop, body)
    return _reply(f"Mình đã soạn bản nháp #{post.id}:\n\n{post.message}\n\nVào tab «Page & Nội dung» để chỉnh sửa, lên lịch hoặc đăng. "
                  "Mình chưa đăng gì lên Page.", "draft_post", {"post": pages_service.post_dict(post)})


def _ads(db: Session, shop: Shop, text: str, graph: FacebookGraph) -> dict[str, Any]:
    if not plan_allows(shop, "ads"):
        return _reply("Trợ lý Quảng cáo mở trên gói Pro và Business. Bạn nâng cấp ở mục «Thanh toán» giúp bạn nhé.", "ads_locked")
    preset = "last_30d" if first_phrase(text, ["30 ngay", "thang"]) else "today" if first_phrase(text, ["hom nay"]) else \
        "yesterday" if first_phrase(text, ["hom qua"]) else "last_7d"
    try:
        s = ads_service.summarize(db, shop, graph, "campaign", preset)
    except ads_service.AdsError as e:
        return _reply(str(e), "ads_error", {"code": e.code})
    return _reply(s["summary_vi"], "ads_summary", {"summary": s})


_PRICE_TRIGGERS = ["cap nhat gia", "doi gia", "sua gia", "chinh gia", "dat gia", "update gia"]


def _update_price(db: Session, shop: Shop, text: str) -> dict[str, Any]:
    k = load_knowledge(db, shop.id)
    amounts = extract_amounts(text)
    if not amounts:
        return _reply("Bạn cho mình biết giá mới nhé, ví dụ: «Cập nhật giá tã quần XXL thành 135k».", "price_update_failed")
    price = sorted(amounts)[-1]
    seg = re.sub(r"(?i)(thành|là|=|:).*$", "", text)
    matches, amb = match_products(k, seg)
    if not matches:
        names = "; ".join(p["name"] for p in k["products"]) or "(chưa có sản phẩm)"
        return _reply(f"Mình không tìm thấy sản phẩm đó. Sản phẩm hiện có: {names}", "price_update_failed")
    if amb:
        names = "; ".join(p["name"] for p in matches)
        return _reply(f"Có nhiều sản phẩm khớp: {names}. Bạn nói rõ hơn giúp mình nhé.", "price_update_failed")
    p = matches[0]
    old = p.get("price")
    for prod in k["products"]:
        if prod["name"] == p["name"]:
            prod["price"] = price
    save_knowledge(db, shop.id, k)
    was = f" (trước đó {format_vnd(old)})" if old else ""
    return _reply(f"Đã cập nhật giá «{p['name']}» thành {format_vnd(price)}{was}. Bot sẽ dùng giá mới ngay.", "price_updated",
                  {"product": p["name"], "old_price": old, "new_price": price})


def _add_faq(db: Session, shop: Shop, text: str) -> dict[str, Any]:
    body = re.split(r"(?i)faq\s*[:\-]?", text, maxsplit=1)[-1].strip()
    if "|" in body:
        q, a = body.split("|", 1)
    elif "?" in body:
        q, a = body.split("?", 1)
        q += "?"
    else:
        return _reply("Cú pháp: «Thêm FAQ: câu hỏi? câu trả lời» (hoặc dùng dấu | để ngăn cách).", "faq_failed")
    q, a = q.strip(), a.strip()
    if not q or not a:
        return _reply("Cần có cả câu hỏi và câu trả lời.", "faq_failed")
    k = load_knowledge(db, shop.id)
    k["faq"].append({"q": q.rstrip("?").strip(), "a": a})
    save_knowledge(db, shop.id, k)
    others = page_profiles.add_faq(db, shop, q.rstrip("?").strip(), a)
    note = f" Page có hồ sơ riêng ({', '.join(others)}) chưa có câu này: bạn thêm trong mục Hồ sơ của Page đó nhé." if others else ""
    return _reply(f"Đã thêm FAQ: «{q}» → «{a}».{note}", "faq_added", {"faq_count": len(k["faq"])})


def _quota(db: Session, shop: Shop, now: datetime) -> dict[str, Any]:
    q = quota_status(db, shop, now)
    sess = q.get("session") or {}
    week = q.get("week") or {}
    text = (
        f"Gói {plan_spec(shop, now)['name']}. "
        f"Phiên 5 giờ: đã dùng {round(sess.get('percent') or 0)}%, làm mới lúc {local_time(sess.get('reset_at'), shop.timezone)}. "
        f"Tuần này: đã dùng {round(week.get('percent') or 0)}%, làm mới lúc {local_time(week.get('reset_at'), shop.timezone)}."
    )
    return _reply(text, "quota", q)


def handle(db: Session, shop: Shop, text: str, graph: FacebookGraph, provider: LLMProvider,
           now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    text = (text or "").strip()
    if not text:
        raise ValueError("empty message")
    db.add(ShopOwnerChat(shop_id=shop.id, role="owner", text=text, created_at=now))
    db.commit()  # a refused voucher command rolls back
    nt = normalize(text)
    faq = first_phrase(text, ["them faq", "add faq", "faq"])
    post = re.match(r"^\s*(soạn|soan|viết|viet|tạo|tao|làm|lam|draft)\b.*\b(bài|bai|post)\b", text, re.I)
    loyalty = None if faq or post else loyalty_commands.handle(db, shop, text, now, provider)
    if loyalty is not None:
        out = loyalty
    elif first_phrase(text, _PRICE_TRIGGERS):
        out = _update_price(db, shop, text)
    elif faq:
        out = _add_faq(db, shop, text)
    elif post:
        out = _draft_post(db, shop, text, provider)
    elif "quang cao" in nt and first_phrase(text, ["hieu qua", "bao cao", "tom tat", "chi phi", "phan tich", "so lieu", "chi bao nhieu"]):
        out = _ads(db, shop, text, graph)
    elif first_phrase(text, ["can nguoi", "can xu ly", "chuyen nhan vien", "needs human", "khach dang cho", "can toi tra loi"]) \
            or ("hoi thoai" in nt and first_phrase(text, ["nao", "xu ly", "cho"])):
        out = _needs_human(db, shop)
    elif "don" in nt.split() and first_phrase(text, ["hom nay", "tom tat", "don moi", "moi nhat"]):
        out = _orders_today(db, shop, now)
    elif first_phrase(text, ["tin nhan ai", "con bao nhieu tin", "han muc", "quota", "da dung bao nhieu"]):
        out = _quota(db, shop, now)
    else:
        out = _reply(HELP, "help")
    db.add(ShopOwnerChat(shop_id=shop.id, role="nana", text=out["reply"], created_at=now))
    db.commit()
    return out
