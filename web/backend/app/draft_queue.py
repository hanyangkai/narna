"""Put the posts of a finished company run where the owner approves them. Nothing here publishes anything."""

from __future__ import annotations

import logging
import re
import secrets
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from uap.text_fold import fold

log = logging.getLogger(__name__)

_LINK_BLANK = re.compile(r"\[link (?:của bài|sản phẩm|tiếp thị)[^\]\n]*\]", re.I)


def queue_run_drafts(workspace: str | Path, org_id: int, company_id: str, delegation_id: str) -> None:
    """A failure here must not turn a finished run into a failed one: the posts are still in the report."""
    from uap.company_store import CompanyStore

    from .database import SessionLocal

    db = SessionLocal()
    try:
        store = CompanyStore(workspace)
        company = store.get(company_id) or {}
        run = next((row for row in company.get("delegations") or [] if row.get("delegationId") == delegation_id), None)
        if run is None or run.get("queued") is not None:
            return
        queued = {"shop": 0, "affiliate": 0, "report": 0}
        for output in run.get("outputs") or []:
            kind = output.get("draftsFor")
            for draft in output.get("drafts") or []:
                place = {"shop": _shop_post, "affiliate": _affiliate_post}.get(str(kind))
                done = bool(place and place(db, org_id, draft, str(company.get("name") or "")))
                queued[str(kind) if done else "report"] += 1
        if any(queued.values()):
            store.note_queued_drafts(company_id, delegation_id, queued)
    except Exception:  # noqa: BLE001
        log.exception("could not queue the drafts of run %s", delegation_id)
        db.rollback()
    finally:
        db.close()


def _shops(db: Session, org_id: int) -> list[Any]:
    from .shop.models import Shop

    return db.query(Shop).filter(Shop.org_id == org_id).order_by(Shop.id).all()


def _same(left: str, right: str) -> bool:
    left, right = fold(left), fold(right)
    return bool(left and right) and (left == right or f" {left} " in f" {right} " or f" {right} " in f" {left} ")


def _shop_post(db: Session, org_id: int, draft: dict[str, Any], company: str) -> bool:
    """Only a Facebook post fits the Page's list. A video script there could be published as a post by mistake."""
    from .shop.knowledge import load_knowledge
    from .shop.models import ShopPost
    from .shop.services.facebook import pages
    from .shop.workspace import spec_ops
    from .shop.workspace.models import ShopApproval

    if draft.get("channel") != "facebook":
        return False
    shops = _shops(db, org_id)
    if len(shops) > 1:
        shops = [
            shop
            for shop in shops
            if any(_same(str(item.get("name") or ""), str(draft.get("product") or "")) for item in load_knowledge(db, shop.id).get("products") or [])
        ]
    text = str(draft.get("text") or "").strip()
    if len(shops) != 1 or not text:
        return False
    shop = shops[0]
    if db.query(ShopPost).filter(ShopPost.shop_id == shop.id, ShopPost.message == text).first():
        return False
    post = pages.create_draft(db, shop, text)
    title = str(draft.get("product") or text)[:255]
    db.add(ShopApproval(shop_id=shop.id, subject_type="post", subject_id=post.id, title=title, status="pending", note=company[:200]))
    db.commit()
    spec_ops.notify(db, shop, "approval", "Bài chờ duyệt", title, "approvals")
    return True


def _affiliate_post(db: Session, org_id: int, draft: dict[str, Any], _company: str) -> bool:
    """One more post for a product the owner already promotes, with its own code so its sales can be told apart."""
    from .shop.affiliate import drafting, service
    from .shop.affiliate.models import AffiliateItem, AffiliatePost

    channel = str(draft.get("channel") or "")
    shops = {shop.id: shop for shop in _shops(db, org_id)}
    items = [
        item
        for item in db.query(AffiliateItem).filter(AffiliateItem.shop_id.in_(shops)).order_by(AffiliateItem.id.desc())
        if _same(item.name, str(draft.get("product") or ""))
    ]
    if channel not in drafting.CHANNELS or not items:
        return False
    item = next((row for row in items if fold(row.name) == fold(str(draft.get("product") or ""))), items[0])
    shop = shops[item.shop_id]
    where = "link ở trang cá nhân" if channel == "tiktok" else "link bên dưới"
    body = drafting.with_disclosure(_LINK_BLANK.sub(where, str(draft.get("text") or "")), service._lang(shop))
    if len(body) > drafting.MAX_CHARS[channel]:
        return False
    others = db.query(AffiliatePost).filter(AffiliatePost.item_id == item.id).all()
    if any(row.body == body for row in others):
        return False
    # The owner's own affiliate link is the same for every post of the product.
    own_link = item.url if any(row.tracking_url == item.url for row in others) else ""
    post = AffiliatePost(shop_id=shop.id, item_id=item.id, channel=channel, code="nr" + secrets.token_hex(5), body=body,
                         generation="model", tracking_url=own_link)
    db.add(post)
    db.commit()
    service.make_links(db, shop, item, [post])
    return True
