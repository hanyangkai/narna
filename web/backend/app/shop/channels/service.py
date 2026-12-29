"""Channel-level operations used by the HTTP layer: resolve accounts, publish, simulate (mock only)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from .. import config
from ..models import Shop, ShopChannelAccount, ShopChannelPost, ShopConversation, ShopPage
from . import fixtures, registry
from .base import ChannelAccountRef, ChannelAdapter, ChannelError, PublishRequest
from .store import ChannelStoreError, load_meta, posts_in_last_day


def account_names(db: Session, shop: Shop) -> dict[tuple[str, str], str]:
    """(kind, id) -> name of every account this shop has connected, for labelling the inbox."""
    from .tiktok_shop.connection import connections_for_shop

    names = {("page", str(p.id)): p.name for p in db.query(ShopPage).filter(ShopPage.shop_id == shop.id)}
    for a in db.query(ShopChannelAccount).filter(ShopChannelAccount.shop_id == shop.id):
        names[(a.channel, a.external_id)] = a.name
    for t in connections_for_shop(db, shop):
        names[("tiktok_shop", t.tiktok_shop_id)] = t.shop_name
    return names


def account_name(names: dict[tuple[str, str], str], conv: ShopConversation) -> str:
    if conv.page_pk:
        return names.get(("page", str(conv.page_pk)), "")
    return names.get((registry.platform_of(conv.channel) or conv.channel, conv.account_id or ""), "")


def ref_for_conversation(db: Session, shop: Shop, conv: ShopConversation) -> ChannelAccountRef | None:
    adapter = registry.adapter_for_conversation_channel(conv.channel)
    if adapter is None:
        return None
    refs = adapter.accounts(db, shop.id)
    if adapter.key in ("facebook", "instagram"):
        if not conv.page_pk:
            return None
        return next((r for r in refs if r.page is not None and r.page.id == conv.page_pk), None)
    if conv.account_id:
        return next((r for r in refs if r.external_id == conv.account_id), None)
    return refs[0] if refs else None


def pick_account(db: Session, shop: Shop, adapter: ChannelAdapter, account_id: str | None) -> ChannelAccountRef:
    refs = adapter.accounts(db, shop.id)
    if account_id:
        refs = [r for r in refs if r.external_id == account_id]
    if not refs:
        raise ChannelStoreError("no_account", f"Chưa kết nối tài khoản {adapter.title}")
    return refs[0]


def publish(db: Session, shop: Shop, channel: str, req: PublishRequest, account_id: str | None = None) -> ShopChannelPost:
    adapter = registry.get(channel)
    if not adapter.capabilities.publish_post:
        raise ChannelError(f"{adapter.title} không hỗ trợ đăng bài", code="unsupported")
    if req.kind not in adapter.capabilities.publish_kinds:
        raise ChannelError(f"{adapter.title} chỉ hỗ trợ: {', '.join(adapter.capabilities.publish_kinds)}", code="bad_request")
    ref = pick_account(db, shop, adapter, account_id)
    cap = config.channel_posts_per_day_cap()
    if posts_in_last_day(db, shop.id, channel, ref.external_id) >= cap:
        raise ChannelError(f"Đã đạt giới hạn {cap} bài/24 giờ cho kênh này", code="rate_limited")
    post = ShopChannelPost(shop_id=shop.id, channel=channel, account_id=ref.external_id, kind=req.kind,
                           text=req.text, media_url=req.video_url or req.image_url, status="processing")
    db.add(post)
    db.flush()
    try:
        res = adapter.publish(ref, req)
    except ChannelError as e:
        post.status, post.error = "failed", str(e)[:300]
        db.commit()
        raise
    _apply(post, res)
    db.commit()
    return post


def refresh_post(db: Session, shop: Shop, post: ShopChannelPost) -> ShopChannelPost:
    if post.status != "processing" or not post.container_id:
        return post
    adapter = registry.get(post.channel)
    ref = pick_account(db, shop, adapter, post.account_id)
    try:
        res = adapter.refresh_publish(ref, post.container_id)
    except ChannelError as e:
        post.status, post.error = "failed", str(e)[:300]
        db.commit()
        raise
    _apply(post, res)
    db.commit()
    return post


def _apply(post: ShopChannelPost, res: Any) -> None:
    post.container_id = res.container_id or post.container_id
    if res.status == "published":
        post.status, post.error = "published", ""
        post.external_id = res.external_id or post.external_id
        post.permalink = res.permalink or post.permalink
        post.published_at = datetime.now(timezone.utc)
    else:
        post.status = "processing"


def simulate(db: Session, shop: Shop, channel: str, kind: str, text: str, sender: str = "",
             account_id: str | None = None) -> list[dict[str, Any]]:
    """Mock-mode only: feed a documented-shape fixture through the real webhook pipeline."""
    if config.is_live():
        raise ChannelError("Mô phỏng chỉ có trong chế độ thử nghiệm", code="unsupported")
    adapter = registry.get(channel)
    ref = pick_account(db, shop, adapter, account_id)
    who = sender or f"sim_{channel}_customer"
    if channel == "facebook":
        payload = _fb_payload(ref.external_id, who, text, kind)
    elif channel == "instagram":
        payload = (fixtures.instagram_comment(ref.external_id, f"simc_{datetime.now().timestamp()}", who, text)
                   if kind == "comment" else fixtures.instagram_message(ref.external_id, who, text))
    elif channel == "zalo":
        payload = fixtures.zalo_event(ref.external_id, who, text)
    elif channel == "threads":
        payload = fixtures.threads_reply(ref.external_id, f"simr_{datetime.now().timestamp()}", who, text)
        payload["values"]["value"]["root_post"]["username"] = load_meta(ref.account).get("username", "") if ref.account else ""
    else:
        raise ChannelError("Kênh không hợp lệ", code="bad_request")
    return adapter.process_webhook(db, payload)


def _fb_payload(page_id: str, who: str, text: str, kind: str) -> dict[str, Any]:
    if kind == "comment":
        return {"object": "page", "entry": [{"id": page_id, "time": 1, "changes": [{"field": "feed", "value": {
            "item": "comment", "verb": "add", "comment_id": f"simc_{datetime.now().timestamp()}",
            "post_id": f"{page_id}_sim_post", "parent_id": f"{page_id}_sim_post", "from": {"id": who, "name": "Khách thử"},
            "message": text, "created_time": 1}}]}]}
    return {"object": "page", "entry": [{"id": page_id, "time": 1, "messaging": [{
        "sender": {"id": who}, "recipient": {"id": page_id}, "timestamp": 1,
        "message": {"mid": f"simm_{datetime.now().timestamp()}", "text": text}}]}]}
