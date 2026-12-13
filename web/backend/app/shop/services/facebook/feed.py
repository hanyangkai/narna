"""Page feed service: comment-to-DM automation (`feed` webhook field)."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from ... import guardrails, security
from ...addons import emit
from ...engine import add_message, get_or_create_conversation
from ...knowledge import load_knowledge, match_products, product_price_line
from ...models import ShopComment
from ...plans import plan_spec
from ...usage import consume, get_usage
from .registry import AVAILABLE, FacebookService, ServiceSpec, WebhookContext, registry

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


class FeedService(FacebookService):
    spec = ServiceSpec(
        key="feed",
        title="Bình luận → Tin nhắn riêng",
        description="Tự trả lời công khai bình luận hỏi giá và gửi tin nhắn riêng (private reply) kèm thông tin.",
        status=AVAILABLE,
        permissions=("pages_read_engagement", "pages_manage_engagement", "pages_messaging"),
        webhook_fields=("feed",),
        requires="page",
    )

    def handle_webhook(self, ctx: WebhookContext, field: str, v: dict[str, Any]) -> dict[str, Any]:
        if v.get("item") != "comment" or v.get("verb") != "add":
            return {"status": "ignored", "reason": "not_new_comment"}
        comment_id = str(v.get("comment_id") or "")
        post_id = str(v.get("post_id") or "")
        parent_id = str(v.get("parent_id") or "")
        frm = v.get("from") or {}
        from_id, from_name = str(frm.get("id") or ""), str(frm.get("name") or "")
        text = str(v.get("message") or "").strip()
        if not comment_id or not text:
            return {"status": "ignored", "reason": "empty"}
        if from_id == ctx.page.page_id:
            return {"status": "ignored", "reason": "own_comment"}
        if parent_id and parent_id != post_id:
            return {"status": "ignored", "reason": "nested_reply"}
        if ctx.page.status != "connected":
            return {"status": "ignored", "reason": "page_not_connected"}
        if ctx.db.query(ShopComment.id).filter(ShopComment.comment_id == comment_id).first():
            return {"status": "duplicate"}

        row = ShopComment(shop_id=ctx.shop.id, page_pk=ctx.page.id, comment_id=comment_id, post_id=post_id,
                          from_id=from_id, from_name=from_name, message=text, status="ignored")
        ctx.db.add(row)
        ctx.db.flush()
        return self._process(ctx, row)

    def _process(self, ctx: WebhookContext, row: ShopComment) -> dict[str, Any]:
        db, shop, page, now = ctx.db, ctx.shop, ctx.page, ctx.now
        k = load_knowledge(db, shop.id)

        spam = guardrails.spam_reason(row.message)
        if spam:
            row.status, row.note = "skipped_spam", spam
            db.commit()
            return {"status": row.status, "reason": spam}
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
            row.status, row.note = "needs_human", reason
            db.commit()
            emit(db, shop, "handoff", {"psid": row.from_id, "customer_name": row.from_name, "reason": f"comment:{reason}",
                                       "text": row.message})
            return {"status": "needs_human", "reason": reason}

        usage = get_usage(db, shop, now)
        limit = plan_spec(shop, now)["monthly_replies"]
        if usage.ai_replies >= limit:
            row.status = "skipped_quota"
            notify = not usage.exhausted_notified
            usage.exhausted_notified = True
            db.commit()
            if notify:
                emit(db, shop, "quota_exhausted", {"used": usage.ai_replies, "limit": limit})
            return {"status": "skipped_quota"}
        bad = guardrails.invalid_amounts(k, dm)
        if bad:
            row.status, row.note = "needs_human", "unverified_price"
            db.commit()
            return {"status": "needs_human", "reason": "unverified_price"}

        token = security.decrypt(page.token_enc)
        reply_text = k.get("comment_reply_template") or DEFAULT_PUBLIC_REPLY
        row.reply_text, row.dm_text = reply_text, dm
        recipient = row.from_id
        try:
            out = ctx.graph.private_reply(token, row.comment_id, dm)
            recipient = str(out.get("recipient_id") or row.from_id)
            row.dm_sent = True
        except Exception as e:  # noqa: BLE001
            logger.warning("private reply failed for %s: %s", row.comment_id, e)
            row.note = f"private_reply_failed: {str(e)[:120]}"
        try:
            ctx.graph.reply_comment(token, row.comment_id, reply_text)
        except Exception as e:  # noqa: BLE001
            logger.warning("public reply failed for %s: %s", row.comment_id, e)
            row.note = (row.note + "; " if row.note else "") + f"public_reply_failed: {str(e)[:120]}"


        row.status = "replied" if row.dm_sent else "error"

        if row.dm_sent and recipient:
            conv = get_or_create_conversation(db, shop, page, recipient, "messenger", row.from_name)
            add_message(db, conv, "customer", row.message, meta={"source": "comment", "comment_id": row.comment_id}, now=now)
            add_message(db, conv, "bot", dm, meta={"source": "private_reply"}, now=now)
            conv.last_customer_at = now
            _, crossed = consume(db, shop, now)
            db.commit()
            if crossed:
                emit(db, shop, "quota_warning", {"used": usage.ai_replies, "limit": limit})
        else:
            db.commit()
        return {"status": row.status, "dm_sent": row.dm_sent}


registry.register(FeedService())
