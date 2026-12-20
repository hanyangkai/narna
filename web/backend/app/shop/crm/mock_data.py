"""Clearly-fake fixture data so the CRM and dashboard render in NANA_SHOP_MODE=mock.

Everything is marked: names end with "(mẫu)", phones are 09000xxxxx, handles start with "demo-",
order notes start with "[DEMO]". Deterministic (seeded RNG) and anchored to `now`. Mock mode only.

    python -m app.shop.crm.mock_data --shop-id 1 [--reset] [--clear]
"""

from __future__ import annotations

import argparse
import json
import random
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..models import Shop, ShopConversation, ShopMessage, ShopOrder, ShopUsageMonthly
from .identity import sync_shop
from .models import CrmCustomer, CrmIdentity, CrmNote, CrmOrderExt, CrmReminder
from .privacy import purge_customers

DEMO_NOTE = "[DEMO] dữ liệu mẫu"
HISTORY_DAYS = 88
FIRST = ["Lan", "Hùng", "Mai", "Tuấn", "Hoa", "Nam", "Thảo", "Dũng", "Linh", "Khoa", "Vy", "Phúc", "Ngọc", "Bảo",
         "Trang", "Quân", "Yến", "Sơn", "Hà", "Minh", "Nhung", "Đạt", "Thủy", "Long", "Chi", "Việt", "Oanh", "Hải"]
PRODUCTS = [("Trà thảo mộc mẫu A", 85_000), ("Bánh gạo mẫu B", 45_000), ("Nến thơm mẫu C", 189_000),
            ("Combo quà tặng mẫu D", 450_000), ("Khăn lụa mẫu E", 320_000), ("Hộp quà Tết mẫu F", 990_000),
            ("Mỹ phẩm thiên nhiên mẫu G", 260_000), ("Túi vải mẫu H", 120_000)]
CHAT_CHANNELS = (["messenger"] * 11) + (["instagram"] * 3) + (["zalo"] * 3)
MARKET_CHANNELS = ["tiktok_shop", "shopee", "shopee", "lazada"]
OPENERS = ["Cho mình hỏi {p} còn hàng không ạ?", "Shop ơi {p} giá sao vậy?", "Mình muốn đặt {p}"]
BOT_REPLIES = ["Dạ {p} còn hàng ạ, bạn cho mình xin tên, SĐT và địa chỉ nhận hàng nhé.", "Dạ giá {p} đang có ưu đãi ạ."]
CLOSERS = ["Lấy {q} {p} nhé. Tên {n}, SĐT {ph}, địa chỉ: Số {a} Đường Mẫu, Quận Demo"]

# Curated buyer threads for App Review / TikTok Shop Go Live (stock, sizing, shipping).
# Seeded idempotently so reviewers always see a realistic Customer Support inbox.
SUPPORT_THREADS: list[dict[str, Any]] = [
    {
        "psid": "demo-support-stock-001",
        "channel": "messenger",
        "customer_name": "Lan (mẫu) CS01",
        "status": "needs_human",
        "handoff_reason": "Khách hỏi tồn kho size cụ thể",
        "messages": [
            ("customer", "Shop ơi tã quần size XXL còn hàng không ạ?"),
            ("bot", "Dạ shop còn hàng size XXL ạ. Bạn cần lấy mấy bịch và giao khu vực nào ạ?"),
            ("customer", "Mình lấy 2 bịch, giao Quận 7. Có ship trong ngày không?"),
        ],
    },
    {
        "psid": "demo-support-size-002",
        "channel": "instagram",
        "customer_name": "Minh (mẫu) CS02",
        "status": "open",
        "handoff_reason": "",
        "messages": [
            ("customer", "Con mình nặng 12kg thì mặc size nào shop?"),
            ("bot", "Dạ với bé ~12kg thường dùng size L–XL ạ. Shop gửi bảng size chi tiết giúp bạn nhé."),
            ("customer", "Ok shop gửi bảng size với giá từng size luôn ạ."),
            ("bot", "Dạ size L 285.000đ, XL 295.000đ, XXL 305.000đ (giá mẫu). Bạn chọn size nào ạ?"),
        ],
    },
    {
        "psid": "demo-support-ship-003",
        "channel": "zalo",
        "customer_name": "Hà (mẫu) CS03",
        "status": "needs_human",
        "handoff_reason": "Khách hỏi phí ship / đổi địa chỉ",
        "messages": [
            ("customer", "Đơn hôm qua mình muốn đổi địa chỉ nhận hàng được không?"),
            ("bot", "Dạ shop chuyển người xử lý giúp bạn về đổi địa chỉ / phí ship ạ."),
            ("customer", "Mình chuyển từ Q.1 sang Thủ Đức, phí ship có đổi không ạ?"),
        ],
    },
    {
        "psid": "demo-support-tiktok-004",
        "channel": "tiktok_shop",
        "customer_name": "Vy (mẫu) CS04",
        "status": "open",
        "handoff_reason": "",
        "messages": [
            ("customer", "Shop ơi sữa chua uống mẫu A còn hàng trên TikTok Shop không?"),
            ("bot", "Dạ còn hàng ạ. Bạn đặt trên TikTok Shop, shop sẽ đóng gói và bàn giao đơn vị vận chuyển sớm nhất."),
            ("customer", "Ship về Đà Nẵng mất mấy ngày và phí bao nhiêu ạ?"),
        ],
    },
]


def _is_demo_conv(c: ShopConversation) -> bool:
    return c.psid.startswith("demo-")


def has_demo(db: Session, shop_id: int) -> bool:
    return any(_is_demo_conv(c) for c in db.query(ShopConversation).filter(ShopConversation.shop_id == shop_id)) or \
        db.query(ShopOrder.id).filter(ShopOrder.shop_id == shop_id, ShopOrder.notes.like("[DEMO]%")).first() is not None


def clear_demo(db: Session, shop_id: int) -> dict[str, int]:
    convs = [c for c in db.query(ShopConversation).filter(ShopConversation.shop_id == shop_id) if _is_demo_conv(c)]
    orders = db.query(ShopOrder).filter(ShopOrder.shop_id == shop_id, ShopOrder.notes.like("[DEMO]%")).all()
    oids = [o.id for o in orders]
    cids = [c.id for c in convs]
    if oids:
        db.query(CrmOrderExt).filter(CrmOrderExt.order_id.in_(oids)).delete(synchronize_session=False)
    if cids:
        db.query(ShopMessage).filter(ShopMessage.conversation_id.in_(cids)).delete(synchronize_session=False)
    if oids:
        db.query(ShopOrder).filter(ShopOrder.id.in_(oids)).delete(synchronize_session=False)
    if cids:
        db.query(ShopConversation).filter(ShopConversation.id.in_(cids)).delete(synchronize_session=False)
    demo_customers = {i.customer_id for i in db.query(CrmIdentity).filter(CrmIdentity.shop_id == shop_id)
                      if i.value.startswith("demo-") or i.value.startswith("09000")}
    purge_customers(db, demo_customers)
    db.commit()
    return {"orders": len(oids), "conversations": len(cids), "customers": len(demo_customers)}


def seed_support_inbox(db: Session, shop: Shop, now: datetime | None = None) -> dict[str, Any]:
    """Idempotent curated Customer Support threads (stock / sizing / shipping) for reviewers.

    Safe to call repeatedly: existing `demo-support-*` conversations are left alone.
    Works in mock mode without a live TikTok Shop CS connection.
    """
    now = now or datetime.now(timezone.utc)
    created_c, created_m = 0, 0
    for i, thread in enumerate(SUPPORT_THREADS):
        existing = (db.query(ShopConversation)
                    .filter(ShopConversation.shop_id == shop.id, ShopConversation.psid == thread["psid"])
                    .first())
        if existing is not None:
            continue
        t0 = now - timedelta(hours=2 + i, minutes=15)
        conv = ShopConversation(
            shop_id=shop.id, psid=thread["psid"], channel=thread["channel"],
            customer_name=thread["customer_name"], status=thread["status"],
            bot_paused=thread["status"] == "needs_human",
            handoff_reason=thread.get("handoff_reason") or "",
            created_at=t0, last_message_at=t0, last_customer_at=t0,
            paused_until=(now + timedelta(hours=4)) if thread["status"] == "needs_human" else None,
        )
        db.add(conv)
        db.flush()
        created_c += 1
        for j, (role, text) in enumerate(thread["messages"]):
            at = t0 + timedelta(minutes=j * 3)
            db.add(ShopMessage(conversation_id=conv.id, role=role, text=text, created_at=at))
            created_m += 1
            conv.last_message_at = at
            if role == "customer":
                conv.last_customer_at = at
    if created_c:
        db.commit()
    return {"seeded": created_c > 0, "conversations": created_c, "messages": created_m}


def seed_demo(db: Session, shop: Shop, now: datetime | None = None, reset: bool = False, seed: int = 20260101) -> dict[str, Any]:
    if has_demo(db, shop.id):
        if not reset:
            # Still ensure curated support threads exist for App Review / TikTok CS demos.
            support = seed_support_inbox(db, shop, now=now)
            out: dict[str, Any] = {"seeded": False, "reason": "already_seeded"}
            if support.get("conversations"):
                out["support_inbox"] = support
            return out
        clear_demo(db, shop.id)
    now = now or datetime.now(timezone.utc)
    rnd = random.Random(seed)
    stats = {"customers": 0, "orders": 0, "conversations": 0, "messages": 0}
    convs: dict[tuple[str, int], ShopConversation] = {}

    def conv_for(channel: str, i: int, name: str, at: datetime) -> ShopConversation:
        c = convs.get((channel, i))
        if c is None:
            c = ShopConversation(shop_id=shop.id, psid=f"demo-{channel}-{i:03d}", channel=channel, customer_name=name,
                                 created_at=at, last_message_at=at, last_customer_at=at)
            db.add(c)
            db.flush()
            convs[(channel, i)] = c
            stats["conversations"] += 1
        return c

    def msg(c: ShopConversation, role: str, text: str, at: datetime) -> None:
        db.add(ShopMessage(conversation_id=c.id, role=role, text=text, created_at=at))
        stats["messages"] += 1
        if at > aware_utc(c.last_message_at):
            c.last_message_at = at
        if role == "customer":
            c.last_customer_at = at

    def reply_pair(c: ShopConversation, text: str, answer: str, at: datetime) -> None:
        msg(c, "customer", text, at)
        if rnd.random() < 0.82:
            msg(c, "bot", answer, at + timedelta(seconds=rnd.uniform(1.2, 5.0)))
        else:
            msg(c, "owner", answer, at + timedelta(minutes=rnd.uniform(2, 55)))

    n_people = 150
    for i in range(1, n_people + 1):
        name = f"{rnd.choice(FIRST)} (mẫu) {i:02d}"
        phone = f"09000{i:05d}"
        r = rnd.random()
        n_orders = 0 if r < 0.12 else 1 if r < 0.40 else 2 if r < 0.62 else rnd.randint(3, 6) if r < 0.92 else rnd.randint(7, 12)
        chat = rnd.choice(CHAT_CHANNELS)
        second_chat = rnd.choice([c for c in ("messenger", "instagram", "zalo") if c != chat]) if i % 7 == 0 else ""
        start_days = rnd.uniform(1, HISTORY_DAYS)
        t = now - timedelta(days=start_days, hours=rnd.uniform(0, 10))
        if n_orders == 0:
            c = conv_for(chat, i, name, t)
            reply_pair(c, rnd.choice(OPENERS).format(p=rnd.choice(PRODUCTS)[0]), BOT_REPLIES[0].format(p="sản phẩm"), t)
            stats["customers"] += 1
            continue
        stats["customers"] += 1
        market_buyer = i % 5 == 0
        for k in range(n_orders):
            if t > now - timedelta(hours=1):
                break
            channel = rnd.choice(MARKET_CHANNELS) if market_buyer else (second_chat if second_chat and k % 2 else chat)
            picks = rnd.sample(PRODUCTS, rnd.choice([1, 1, 2, 3]))
            items = [{"name": p, "qty": rnd.choice([1, 1, 2, 3]), "unit_price": price} for p, price in picks]
            total = sum(it["qty"] * it["unit_price"] for it in items)
            age_d = (now - t).total_seconds() / 86400
            roll = rnd.random()
            if roll < 0.07:
                status, ship = "canceled", ("returned" if rnd.random() < 0.4 else "pending")
            elif age_d < 1.2:
                status, ship = rnd.choice([("new", "pending"), ("confirmed", "packed")])
            elif age_d < 4:
                status, ship = ("shipping", "in_transit") if roll < 0.6 else ("completed", "delivered")
            else:
                status, ship = ("completed", "delivered") if roll < 0.95 else ("shipping", "in_transit")
            carrier = rnd.choice(["GHN", "GHTK"])
            if channel in MARKET_CHANNELS:
                method = "marketplace"
            else:
                method = rnd.choices(["vietqr", "cod", "bank_transfer"], [0.42, 0.43, 0.15])[0]
            paid_amount, paid_at, pay = 0, None, "unpaid"
            if status == "canceled":
                pay = "refunded" if method in ("vietqr", "bank_transfer") and rnd.random() < 0.3 else "unpaid"
            elif method == "cod":
                if status == "completed" and rnd.random() < 0.88:
                    pay, paid_amount, paid_at = "paid", total, t + timedelta(days=rnd.uniform(2, 4))
                else:
                    pay = "cod"
            elif status in ("confirmed", "shipping", "completed") and rnd.random() < 0.94:
                pay, paid_amount, paid_at = "paid", total, t + timedelta(minutes=rnd.uniform(3, 90))
            if pay == "paid" and paid_at and paid_at > now:
                paid_at = now
            order = ShopOrder(shop_id=shop.id, customer_name=name, phone=phone,
                              address=f"Số {rnd.randint(1, 99)} Đường Mẫu, Quận Demo", items_json=json.dumps(items, ensure_ascii=False),
                              total_amount=total, notes=DEMO_NOTE, status=status, source=channel, created_at=t, updated_at=t)
            if channel not in MARKET_CHANNELS:
                c = conv_for(channel, i, name, t - timedelta(minutes=rnd.uniform(5, 120)))
                reply_pair(c, rnd.choice(OPENERS).format(p=picks[0][0]), BOT_REPLIES[1].format(p=picks[0][0]),
                           t - timedelta(minutes=rnd.uniform(3, 30)))
                reply_pair(c, CLOSERS[0].format(q=items[0]["qty"], p=picks[0][0], n=name, ph=phone, a=rnd.randint(1, 99)),
                           "Dạ NaNa đã ghi nhận đơn, shop sẽ xác nhận sớm ạ.", t)
                order.conversation_id = c.id
            db.add(order)
            db.flush()
            shipped = t + timedelta(hours=rnd.uniform(8, 30))
            db.add(CrmOrderExt(shop_id=shop.id, order_id=order.id, channel=channel, payment_status=pay,
                               payment_method=method, paid_amount=paid_amount or None, paid_at=paid_at,
                               shipping_status=ship, carrier=carrier, tracking_code=f"DEMO-{carrier}-{order.id:05d}",
                               shipped_at=shipped if ship != "pending" else None))
            stats["orders"] += 1
            t += timedelta(days=rnd.uniform(6, 38), hours=rnd.uniform(-6, 6))
    for j in range(190):
        at = now - timedelta(days=rnd.uniform(0, HISTORY_DAYS), hours=rnd.uniform(0, 12))
        c = conv_for(rnd.choice(CHAT_CHANNELS), 500 + j, f"Người xem (mẫu) {j:03d}", at)
        reply_pair(c, rnd.choice(OPENERS).format(p=rnd.choice(PRODUCTS)[0]), BOT_REPLIES[1].format(p="sản phẩm"), at)
    stuck = [c for c in convs.values() if c.channel == "messenger"][:3]
    for c in stuck:
        c.status, c.bot_paused, c.handoff_reason, c.paused_until = "needs_human", True, "Khách yêu cầu gặp người", now + timedelta(hours=4)
    support = seed_support_inbox(db, shop, now=now)
    stats["conversations"] += support.get("conversations", 0)
    stats["messages"] += support.get("messages", 0)
    db.flush()

    people = sync_shop(db, shop.id)
    by_phone = people.phones
    for idx, phone in enumerate(["0900000003", "0900000010", "0900000021", "0900000034", "0900000046", "0900000052", "0900000061", "0900000075"]):
        cid = by_phone.get(phone)
        if cid is None:
            continue
        cust = db.get(CrmCustomer, cid)
        cust.tags_json = json.dumps(["Khách quen"] if idx % 2 == 0 else ["Hay đổi trả"], ensure_ascii=False)
        db.add(CrmNote(shop_id=shop.id, customer_id=cid, created_at=now - timedelta(days=idx + 1),
                       text="[DEMO] Thích giao giờ hành chính, ưu tiên gói quà." if idx % 2 == 0 else "[DEMO] Hỏi về chính sách đổi trả lần trước."))
        db.add(CrmReminder(shop_id=shop.id, customer_id=cid, text="[DEMO] Gọi hỏi thăm sau khi nhận hàng",
                           due_at=now + timedelta(days=idx - 2), created_at=now - timedelta(days=3)))
    db.commit()

    bot_by_period: dict[str, int] = {}
    for mrow in db.query(ShopMessage).join(ShopConversation, ShopConversation.id == ShopMessage.conversation_id).filter(
            ShopConversation.shop_id == shop.id, ShopMessage.role == "bot"):
        p = aware_utc(mrow.created_at).strftime("%Y-%m")
        bot_by_period[p] = bot_by_period.get(p, 0) + 1
    for p, n in bot_by_period.items():
        row = db.query(ShopUsageMonthly).filter(ShopUsageMonthly.shop_id == shop.id, ShopUsageMonthly.period == p).first()
        if row is None:
            db.add(ShopUsageMonthly(shop_id=shop.id, period=p, ai_replies=n))
        else:
            row.ai_replies = max(row.ai_replies, n)
    db.commit()
    return {"seeded": True, **stats}


def aware_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def main() -> None:
    from ..database import SessionLocal, init_db

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--shop-id", type=int, required=True)
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--clear", action="store_true")
    args = ap.parse_args()
    from .. import config

    if config.is_live():
        raise SystemExit("refusing to seed fake data when NANA_SHOP_MODE=live")
    init_db()
    db = SessionLocal()
    try:
        shop = db.get(Shop, args.shop_id)
        if shop is None:
            raise SystemExit("shop not found")
        print(json.dumps(clear_demo(db, shop.id) if args.clear else seed_demo(db, shop, reset=args.reset)))
    finally:
        db.close()


if __name__ == "__main__":
    main()
