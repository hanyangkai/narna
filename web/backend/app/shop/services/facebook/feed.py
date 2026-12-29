"""Page feed service: comment-to-DM automation (`feed` webhook field).

The decision logic lives in `channels.comments` (shared with Instagram / Threads); this module only
parses Facebook's `feed` events and wires Graph calls into that flow.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from ... import comment_orders, security
from ...channels.comments import (  # noqa: F401  (re-exported for backwards compatibility)
    MAX_AUTOMATIONS_PER_USER_PER_HOUR,
    CommentOps,
    build_comment_dm,
    process_comment,
)
from ...models import ShopComment
from ...page_profiles import load_for_page
from .registry import AVAILABLE, FacebookService, ServiceSpec, WebhookContext, registry

logger = logging.getLogger("nana-shop")
PRIVATE_REPLY_WITHIN = timedelta(days=7)  # Meta's limit, counted from the comment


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
        nested = bool(parent_id and parent_id != post_id)
        if nested and not comment_orders.phone_in({}, text):
            return {"status": "ignored", "reason": "nested_reply"}
        if ctx.page.status == "needs_reauth":
            return {"status": "ignored", "reason": "page_needs_reauth"}
        if ctx.page.status != "connected":
            return {"status": "ignored", "reason": "page_not_connected"}
        if ctx.db.query(ShopComment.id).filter(ShopComment.comment_id == comment_id).first():
            return {"status": "duplicate"}

        row = ShopComment(shop_id=ctx.shop.id, page_pk=ctx.page.id, comment_id=comment_id, post_id=post_id,
                          from_id=from_id, from_name=from_name, message=text, status="ignored",
                          is_live=comment_orders.is_live(v), link=comment_orders.permalink(v))
        ctx.db.add(row)
        ctx.db.flush()
        ops = self._ops(ctx, row, _age(ctx, v))
        if nested:  # people talking under a comment are left alone, but a phone number is still saved and hidden
            row.note = "nested_reply"
            comment_orders.on_phone(ctx.db, ctx.shop, ctx.page, row, ops, load_for_page(ctx.db, ctx.shop, ctx.page))
            ctx.db.commit()
            return {"status": "ignored", "reason": "nested_reply"}
        return process_comment(ctx.db, ctx.shop, ctx.page, row, ops, ctx.now)

    def _ops(self, ctx: WebhookContext, row: ShopComment, age: timedelta) -> CommentOps:
        from .graph import GraphError
        from .graph_errors import log_graph_failure
        from .pages import note_graph_error

        token = security.decrypt(ctx.page.token_enc)

        def _private(text: str):
            if age > PRIVATE_REPLY_WITHIN:
                raise GraphError("comment is older than 7 days")
            try:
                return ctx.graph.private_reply(token, ctx.page.page_id, row.comment_id, text)
            except GraphError as e:
                log_graph_failure("private_reply", e, extra={"page_id": ctx.page.page_id, "comment_id": row.comment_id})
                note_graph_error(ctx.db, ctx.page, e)
                raise

        def _public(text: str):
            try:
                return ctx.graph.reply_comment(token, row.comment_id, text)
            except GraphError as e:
                note_graph_error(ctx.db, ctx.page, e)
                raise

        def _hide():
            try:
                ctx.graph.hide_comment(token, row.comment_id)
            except GraphError as e:
                note_graph_error(ctx.db, ctx.page, e)
                raise
            row.hidden = True
            ctx.db.commit()

        return CommentOps(
            private_reply=_private,
            public_reply=_public,
            conv_channel="messenger",
            hide=_hide,
            orders=True,
        )


def _age(ctx: WebhookContext, v: dict[str, Any]) -> timedelta:
    """How long ago the comment was written. Zero when Facebook sent no usable time."""
    try:
        written = datetime.fromtimestamp(int(v.get("created_time") or 0), timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return timedelta(0)
    return ctx.now - written if written.year >= 2010 else timedelta(0)


registry.register(FeedService())
