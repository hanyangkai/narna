"""Keyword replies for comments and messages. The owner's own words win over the AI."""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from .. import guardrails
from ..models import Shop, ShopComment, ShopConversation, ShopPage
from ..orders import extract_contact, load_draft
from ..page_profiles import load_for_conversation, own
from ..textutil import has_phrase, normalize
from . import audience, text
from .models import CareRule

logger = logging.getLogger("nana-shop")


def keywords(rule: CareRule) -> list[str]:
    try:
        return [str(k) for k in json.loads(rule.keywords_json or "[]")]
    except json.JSONDecodeError:
        return []


def matches(rule: CareRule, message: str) -> bool:
    if rule.match == "any":
        return True
    if rule.match == "phone":
        return bool(extract_contact(message).get("phone"))
    said = normalize(message)
    for word in keywords(rule):
        key = normalize(word)
        if not key:
            continue
        if rule.mode == "exact" and said == key:
            return True
        if rule.mode == "phrase" and has_phrase(said, key):
            return True
        if rule.mode == "words" and set(key.split()) <= set(said.split()):
            return True
    return False


def demo_only(db: Session, shop: Shop, page_pk: int | None) -> bool:
    """A Page on a demo shop whose owner has confirmed nothing: the shop-wide sample rules are not its own."""
    page = db.get(ShopPage, page_pk) if shop.is_demo and page_pk is not None else None
    return page is not None and own(db, page) is None


def _find(db: Session, shop: Shop, scope: str, message: str, page_pk: int | None, post_id: str = "") -> CareRule | None:
    rows = db.query(CareRule).filter(
        CareRule.shop_id == shop.id, CareRule.scope == scope, CareRule.enabled.is_(True)).order_by(CareRule.id).all()
    # A rule for one post beats one for the whole Page; keywords beat "any comment".
    rows.sort(key=lambda r: (not r.post_id, r.match == "any", r.page_pk is None, r.id))
    no_profile = bool(rows) and demo_only(db, shop, page_pk)
    for r in rows:
        if r.page_pk is not None and r.page_pk != page_pk:
            continue
        if r.page_pk is None and no_profile:
            continue  # a demo shop's rules never speak for a Page whose owner has confirmed nothing
        if r.post_id and not _same_post(r.post_id, post_id):
            continue
        if matches(r, message):
            return r
    return None


def _same_post(wanted: str, post_id: str) -> bool:
    """Facebook writes a post as PAGEID_POSTID; owners usually copy only the second half."""
    return wanted == post_id or (("_" not in wanted) and post_id.rsplit("_", 1)[-1] == wanted)


def _values(shop: Shop, name: str | None, k: dict[str, Any]) -> dict[str, str]:
    """{shop} is the name the Page introduces itself with."""
    return {"ten": text.customer_name(name), "shop": k.get("shop_name") or shop.name}


# ------------------------------------------------------------------------------- messages
def match_message(db: Session, shop: Shop, conv: ShopConversation, message: str) -> CareRule | None:
    rule = _find(db, shop, "message", message, conv.page_pk)
    if rule is not None and rule.mode != "exact" and load_draft(conv).get("items"):
        return None  # the customer is in the middle of an order: let Nana finish it
    return rule


def message_reply(db: Session, shop: Shop, conv: ShopConversation, rule: CareRule) -> str:
    rule.hits = (rule.hits or 0) + 1
    if rule.tag and conv.channel != "playground":
        audience.add_tag(db, shop.id, conv, rule.tag)
    return render(shop, conv, rule.dm_text, load_for_conversation(db, shop, conv))


def render(shop: Shop, conv: ShopConversation, template: str, k: dict[str, Any]) -> str:
    return text.render(template, _values(shop, conv.customer_name, k))


# ------------------------------------------------------------------------------- comments
def apply_comment(db: Session, shop: Shop, page: ShopPage | None, row: ShopComment, ops: Any,
                  k: dict[str, Any], now: datetime) -> dict[str, Any] | None:
    """Answer a comment with the owner's rule. None = no rule applies, the usual flow goes on."""
    from ..channels import comments

    rule = _find(db, shop, "comment", row.message, page.id if page else None, row.post_id)
    if rule is None:
        return None
    if rule.hide and ops.hide is not None:
        try:
            ops.hide()
        except Exception as e:  # noqa: BLE001
            logger.warning("could not hide comment %s: %s", row.comment_id, e)
    reason = guardrails.detect_handoff(k, row.message)
    if reason and not reason.startswith("unknown_"):
        return comments._to_person(db, shop, row, reason)  # complaints go to a person, not to a canned line
    mark = f"rule:{rule.id}"
    if row.from_id:
        answered = db.query(ShopComment).filter(
            ShopComment.shop_id == shop.id, ShopComment.from_id == row.from_id, ShopComment.status == "replied")
        recent = answered.filter(ShopComment.created_at >= now - timedelta(hours=1)).count()
        if recent >= comments.MAX_AUTOMATIONS_PER_USER_PER_HOUR:
            return _skip(db, row, "skipped_spam", "rate_limit")
        if rule.once and answered.filter(ShopComment.post_id == row.post_id, ShopComment.note == mark).first():
            return _skip(db, row, "ignored", "rule_already_answered")
    # The owner's own words, not an AI reply: nothing is counted, and it still answers when the quota is used up.
    values = _values(shop, row.from_name, k)
    public, dm = text.render(rule.public_text, values), text.render(rule.dm_text, values)
    row.note = mark
    rule.hits = (rule.hits or 0) + 1
    if dm and ops.private_reply is not None:
        out = comments._answer_privately(db, shop, page, row, replace(ops, public_reply=ops.public_reply if public else None),
                                         dm, now, k, public=public, counted=False)
        if out.get("dm_sent") and rule.tag:
            conv = audience.latest_conversation(db, shop.id, ops.conv_channel, row)
            if conv is not None:
                audience.add_tag(db, shop.id, conv, rule.tag)
    else:
        out = comments._answer_publicly(db, shop, row, ops, public or dm, now, counted=False)
    return {**out, "rule_id": rule.id}


def _skip(db: Session, row: ShopComment, status: str, note: str) -> dict[str, Any]:
    row.status, row.note = status, note
    db.commit()
    return {"status": status, "reason": note}
