"""Review replies: sync -> AI draft -> owner approval -> post. There is no auto-post path."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from ...knowledge import load_knowledge
from ...models import Shop
from ...plans import aware
from ...usage import consume, quota_status
from . import drafting
from .base import MarketplaceAdapter, MarketplaceError, NotSupported
from .models import ShopMpAccount, ShopMpReview
from .service import call_with_tokens, utcnow


def review_dict(r: ShopMpReview) -> dict[str, Any]:
    return {
        "id": r.id, "account_id": r.account_id, "channel": r.channel, "external_id": r.external_id,
        "item_id": r.item_id, "order_id": r.order_id, "rating": r.rating, "buyer": r.buyer, "text": r.text,
        "status": r.status, "draft_text": r.draft_text, "draft_note": r.draft_note, "final_text": r.final_text,
        "error": r.error, "review_created_at": aware(r.review_created_at).isoformat() if r.review_created_at else None,
        "sent_at": aware(r.sent_at).isoformat() if r.sent_at else None,
    }


def _require(adapter: MarketplaceAdapter) -> None:
    cap = adapter.capabilities().get("reviews")
    if cap is None or not cap.enabled:
        raise NotSupported(cap.reason if cap else f"{adapter.display_name} review replies are not available",
                           "reviews_not_supported")


def sync_reviews(db: Session, acc: ShopMpAccount, adapter: MarketplaceAdapter, now: datetime | None = None) -> dict[str, int]:
    _require(adapter)
    now = now or utcnow()
    counts = {"new": 0, "already_replied": 0, "existing": 0}

    def run(t):
        for rv in adapter.iter_reviews(t, None):
            row = db.query(ShopMpReview).filter(
                ShopMpReview.account_id == acc.id, ShopMpReview.external_id == rv.external_id).first()
            if row is not None:
                counts["existing"] += 1
                continue
            status = "replied_elsewhere" if rv.already_replied else "new"
            db.add(ShopMpReview(
                account_id=acc.id, shop_id=acc.shop_id, channel=acc.channel, external_id=rv.external_id,
                item_id=rv.item_id, order_id=rv.order_id, rating=rv.rating, buyer=rv.buyer, text=rv.text,
                review_created_at=rv.created_at, status=status))
            counts["already_replied" if rv.already_replied else "new"] += 1

    call_with_tokens(db, acc, adapter, run)
    acc.last_review_sync_at = now
    db.commit()
    return counts


def make_draft(db: Session, shop: Shop, review: ShopMpReview) -> ShopMpReview:
    if review.status in ("sent", "replied_elsewhere"):
        raise MarketplaceError("this review already has a reply", "already_replied", 409)
    now = utcnow()
    if quota_status(db, shop, now)["exhausted"]:
        raise MarketplaceError("monthly AI reply quota exhausted", "quota_exhausted", 402)
    k = load_knowledge(db, shop.id)
    text, note = drafting.draft_review_reply(k, review.rating, review.text, review.buyer)
    consume(db, shop, now)
    review.draft_text, review.draft_note, review.status, review.error = text, note, "drafted", ""
    db.commit()
    return review


def approve_and_send(db: Session, shop: Shop, acc: ShopMpAccount, adapter: MarketplaceAdapter,
                     review: ShopMpReview, text: str | None) -> ShopMpReview:
    """The owner's explicit approval. `text` overrides the draft (owner edits); otherwise the draft is used."""
    _require(adapter)
    if review.status in ("sent", "replied_elsewhere"):
        raise MarketplaceError("this review already has a reply", "already_replied", 409)
    final = (text if text is not None else review.draft_text).strip()
    if not final:
        raise MarketplaceError("no reply text: generate a draft or provide text", "no_text", 409)
    bad = drafting.review_guard(load_knowledge(db, shop.id), final, review.rating)
    if bad:
        raise MarketplaceError(f"reply rejected by guardrail: {bad}", "guardrail", 422)
    review.final_text, review.status = final, "approved"
    db.commit()
    try:
        call_with_tokens(db, acc, adapter, lambda t: adapter.reply_review(t, review.external_id, final))
    except MarketplaceError as e:
        review.status, review.error = "error", str(e)[:500]
        db.commit()
        raise
    review.status, review.sent_at, review.error = "sent", utcnow(), ""
    db.commit()
    return review


def skip_review(db: Session, review: ShopMpReview) -> ShopMpReview:
    if review.status in ("sent", "replied_elsewhere"):
        raise MarketplaceError("this review already has a reply", "already_replied", 409)
    review.status = "skipped"
    db.commit()
    return review
