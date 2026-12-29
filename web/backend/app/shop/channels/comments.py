"""Comment automation shared by every channel that has public comments.

Decision logic (spam -> intent -> per-user rate limit -> handoff -> knowledge-only answer -> price guard
-> quota) is identical for Facebook, Instagram and Threads; only the *delivery* differs and is injected
via `CommentOps`:

* Facebook / Instagram: one private reply (DM) with the details + a short public "check your inbox".
* Threads (no DMs exist): a single public reply carrying the answer.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable

from sqlalchemy.orm import Session

from .. import comment_orders, disclosure, guardrails
from ..addons import emit
from ..care import rules as care_rules
from ..engine import add_message, get_or_create_conversation
from ..knowledge import load_knowledge, match_products, product_price_line
from ..models import Shop, ShopComment, ShopPage
from ..usage import consume, get_usage, quota_status

logger = logging.getLogger("nana-shop")

DEFAULT_PUBLIC_REPLY = "Dạ shop đã inbox bạn chi tiết rồi ạ, bạn kiểm tra tin nhắn giúp shop nhé! ❤️"
MAX_AUTOMATIONS_PER_USER_PER_HOUR = 3


def build_comment_dm(k: dict[str, Any], comment: str) -> str | None:
    """Private-reply text built only from knowledge; None => a human must answer."""
    redirect = guardrails.detect_redirect(k, comment)
    if redirect:
        return redirect
    products, ambiguous = match_products(k, comment)
    name = k.get("shop_name") or "shop"
    if products and not ambiguous:
        return (f"Dạ {name} gửi bạn thông tin ạ:\n• {product_price_line(products[0])}\n"
                "Bạn muốn lấy size/số lượng nào cứ nhắn lại để shop lên đơn nhé!")
    if k.get("products"):
        lines = "\n".join(f"• {product_price_line(p)}" for p in k["products"][:6])
        promos = ("\nƯu đãi:\n" + "\n".join(f"• {x}" for x in k["promos"][:3])) if k.get("promos") else ""
        return f"Dạ {name} gửi bạn bảng giá ạ:\n{lines}{promos}\nBạn quan tâm loại nào nhắn lại để shop tư vấn nhé!"
    if k.get("greeting"):
        return k["greeting"]
    return None


@dataclass
class CommentOps:
    """Delivery side of the comment flow. `private_reply=None` => the channel has no DMs."""

    private_reply: Callable[[str], dict[str, Any]] | None
    public_reply: Callable[[str], Any] | None
    conv_channel: str = "messenger"
    max_public_chars: int | None = None
    account_id: str = ""  # set for channels without a Page
    hide: Callable[[], Any] | None = None  # hide the comment from other visitors, where the channel allows it
    orders: bool = False  # turn "chốt 2 cái" into a saved order (see comment_orders)


def _fit_public(text: str, limit: int | None) -> str:
    if limit is None or len(text) <= limit:
        return text
    out = ""
    for line in text.split("\n"):
        cand = f"{out}\n{line}" if out else line
        if len(cand) > limit:
            break
        out = cand
    return out or text[:limit]


def process_comment(db: Session, shop: Shop, page: ShopPage | None, row: ShopComment, ops: CommentOps,
                    now: datetime) -> dict[str, Any]:
    k = load_knowledge(db, shop.id)
    if ops.orders:
        ops = comment_orders.on_phone(db, shop, page, row, ops, k)

    spam = guardrails.spam_reason(row.message)
    if spam:
        row.status, row.note = "skipped_spam", spam
        db.commit()
        return {"status": row.status, "reason": spam}
    order = comment_orders.capture(db, shop, page, row, k, now) if ops.orders else None
    ruled = care_rules.apply_comment(db, shop, page, row, ops, k, now)
    if ruled is not None:
        if order is not None:  # the owner's own words answered it; the order is still saved and reported
            comment_orders.after_rule(db, shop, row, ops, order[0], ruled, k)
        return ruled
    if order is not None:
        return comment_orders.answer(db, shop, page, row, ops, k, now, *order)
    if not guardrails.comment_wants_info(k, row.message):
        row.note = "no_intent"
        db.commit()
        return {"status": "ignored", "reason": "no_intent"}

    since = now - timedelta(hours=1)
    recent = db.query(ShopComment).filter(
        ShopComment.shop_id == shop.id, ShopComment.from_id == row.from_id,
        ShopComment.status == "replied", ShopComment.created_at >= since,
    ).count()
    if row.from_id and recent >= MAX_AUTOMATIONS_PER_USER_PER_HOUR:
        row.status, row.note = "skipped_spam", "rate_limit"
        db.commit()
        return {"status": row.status, "reason": "rate_limit"}

    reason = guardrails.detect_handoff(k, row.message)
    dm = None if reason else build_comment_dm(k, row.message)
    if reason or dm is None:
        reason = reason or "no_knowledge_match"
        return _to_person(db, shop, row, reason)

    stopped = _quota_stop(db, shop, row, now)
    if stopped:
        return stopped
    bad = guardrails.invalid_amounts(k, dm)
    if bad:
        row.status, row.note = "needs_human", "unverified_price"
        db.commit()
        return {"status": "needs_human", "reason": "unverified_price"}

    if ops.private_reply is None:
        return _answer_publicly(db, shop, row, ops, dm, now)
    return _answer_privately(db, shop, page, row, ops, dm, now, k)


def _to_person(db: Session, shop: Shop, row: ShopComment, reason: str) -> dict[str, Any]:
    row.status, row.note = "needs_human", reason
    db.commit()
    emit(db, shop, "handoff", {"psid": row.from_id, "customer_name": row.from_name,
                               "reason": f"comment:{reason}", "text": row.message})
    return {"status": "needs_human", "reason": reason}


def _quota_stop(db: Session, shop: Shop, row: ShopComment, now: datetime) -> dict[str, Any] | None:
    usage = get_usage(db, shop, now)
    quota = quota_status(db, shop, now)
    if not quota["exhausted"]:
        return None
    row.status = "skipped_quota"
    notify = not usage.exhausted_notified
    usage.exhausted_notified = True
    db.commit()
    if notify:
        emit(db, shop, "quota_exhausted", quota)
    return {"status": "skipped_quota"}


def _answer_privately(db: Session, shop: Shop, page: ShopPage | None, row: ShopComment, ops: CommentOps,
                      dm: str, now: datetime, k: dict[str, Any], public: str | None = None) -> dict[str, Any]:
    """`public`: the owner's own public line for this comment (None = the shop's usual one)."""
    reply_text = public if public is not None else k.get("comment_reply_template") or DEFAULT_PUBLIC_REPLY
    line = disclosure.intro(k)
    dm = line + dm
    row.reply_text, row.dm_text = reply_text, dm
    recipient = row.from_id
    try:
        out = ops.private_reply(dm)  # type: ignore[misc]
        recipient = str(out.get("recipient_id") or row.from_id)
        row.dm_sent = True
    except Exception as e:  # noqa: BLE001
        logger.warning("private reply failed for %s: %s", row.comment_id, e)
        row.note = f"private_reply_failed: {str(e)[:120]}"
    if ops.public_reply is not None:
        try:
            ops.public_reply(reply_text)
        except Exception as e:  # noqa: BLE001
            logger.warning("public reply failed for %s: %s", row.comment_id, e)
            row.note = (row.note + "; " if row.note else "") + f"public_reply_failed: {str(e)[:120]}"

    row.status = "replied" if row.dm_sent else "error"

    if row.dm_sent and recipient:
        conv = get_or_create_conversation(db, shop, page, recipient, ops.conv_channel, row.from_name, ops.account_id)
        add_message(db, conv, "customer", row.message, meta={"source": "comment", "comment_id": row.comment_id}, now=now)
        add_message(db, conv, "bot", dm, meta={"source": "private_reply", disclosure.META_KEY: len(line)}, now=now)
        conv.last_customer_at = now
        _, crossed = consume(db, shop, now)
        db.commit()
        if crossed:
            emit(db, shop, "quota_warning", quota_status(db, shop, now))
    else:
        db.commit()
    return {"status": row.status, "dm_sent": row.dm_sent}


def _answer_publicly(db: Session, shop: Shop, row: ShopComment, ops: CommentOps, answer: str,
                     now: datetime) -> dict[str, Any]:
    note = f"\n{disclosure.PUBLIC_NOTE}"
    text = _fit_public(answer, ops.max_public_chars and ops.max_public_chars - len(note)) + note
    row.reply_text = text
    ok = False
    try:
        if ops.public_reply is None:
            raise RuntimeError("channel cannot reply to comments")
        ops.public_reply(text)
        ok = True
    except Exception as e:  # noqa: BLE001
        logger.warning("public reply failed for %s: %s", row.comment_id, e)
        row.note = f"public_reply_failed: {str(e)[:120]}"
    row.status = "replied" if ok else "error"
    crossed = False
    if ok:
        _, crossed = consume(db, shop, now)
    db.commit()
    if crossed:
        emit(db, shop, "quota_warning", quota_status(db, shop, now))
    return {"status": row.status, "dm_sent": False, "public_reply": ok}
