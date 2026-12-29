"""Orders left in Facebook comments ("chốt 2 cái", "lấy 1 size M", or just a phone number).

A comment that orders something becomes a lead tied to the comment. The person gets at most one private reply per
comment, which repeats what was understood and asks for what is missing. Once they write back in Messenger, the normal
engine turns the same draft into an order. Nothing here messages a person who has not written back.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, Session, mapped_column

from ..database import Base
from . import guardrails
from .crm.models import CrmCustomer, CrmIdentity
from .crm.records import norm_phone
from .knowledge import match_products
from .models import Shop, ShopComment, ShopConversation, ShopOrder, ShopPage
from .orders import draft_missing, extract_contact, extract_items, load_draft, merge_draft
from .textutil import extract_amounts, first_phrase, normalize, strip_accents

logger = logging.getLogger("nana-shop")

STATUSES = ("lead", "waiting_customer", "converted", "needs_human")
JOIN_WITHIN = timedelta(hours=24)  # a second comment on the same post adds to the first one


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ------------------------------------------------------------------------------- tables
class CommentOrder(Base):
    """One person's order on one post. Ids of chats and orders carry no foreign key so erasing them never blocks."""

    __tablename__ = "shop_comment_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    page_pk: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    comment_id: Mapped[str] = mapped_column(String(128), unique=True)
    post_id: Mapped[str] = mapped_column(String(128), default="")
    link: Mapped[str] = mapped_column(String(512), default="")
    source: Mapped[str] = mapped_column(String(16), default="comment")
    from_id: Mapped[str] = mapped_column(String(128), default="", index=True)
    from_name: Mapped[str] = mapped_column(String(255), default="")
    message: Mapped[str] = mapped_column(Text, default="")
    draft_json: Mapped[str] = mapped_column(Text, default="{}")  # same shape as ShopConversation.order_draft_json
    # lead (saved, not messaged) | waiting_customer (private reply sent) | converted | needs_human
    status: Mapped[str] = mapped_column(String(20), default="lead", index=True)
    reason: Mapped[str] = mapped_column(String(64), default="")
    conversation_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    order_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_live: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class CommentSettings(Base):
    """Switches of one Page. No row = everything off."""

    __tablename__ = "shop_comment_settings"

    page_pk: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    hide_phone_comments: Mapped[bool] = mapped_column(Boolean, default=False)
    order_public_reply: Mapped[bool] = mapped_column(Boolean, default=False)


SETTINGS = ("hide_phone_comments", "order_public_reply")


def settings_for(db: Session, shop_id: int, page_pk: int | None) -> dict[str, bool]:
    row = db.get(CommentSettings, page_pk) if page_pk is not None else None
    if row is None or row.shop_id != shop_id:  # the Page may have belonged to another shop
        return dict.fromkeys(SETTINGS, False)
    return {k: bool(getattr(row, k)) for k in SETTINGS}


def save_settings(db: Session, page: ShopPage, changes: dict[str, bool]) -> dict[str, bool]:
    current = {**settings_for(db, page.shop_id, page.id), **changes}
    row = db.get(CommentSettings, page.id)
    if row is None:
        row = CommentSettings(page_pk=page.id)
        db.add(row)
    row.shop_id = page.shop_id
    for k in SETTINGS:
        setattr(row, k, current[k])
    db.commit()
    return settings_for(db, page.shop_id, page.id)


# ------------------------------------------------------------------------------- reading a comment
_PHONE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.\-]?\d){8,9}(?!\d)")
# "đắt" (expensive), "mưa" (rain) and "lạy" lose their accents to the same letters as the order verbs.
_VERBS = {"chot": {"chốt"}, "lay": {"lấy"}, "mua": {"mua"}, "dat": {"đặt", "đăt"}, "order": {"order"}, "oder": {"oder"}}
_BUYS = r"(?:chot|lay|mua|dat|order|oder)"
_NOT_NOW = re.compile(
    rf"\b(?:khong|ko|k|hong|chua|tung|moi|vua|hom truoc|lan truoc) {_BUYS}\b|\b(?:mua|dat|lay|nhan)\b.*\broi\b|\btang\b")
_NOT_NOW_ACCENTED = re.compile(r"\b(?:đã|đừng) (?:chốt|lấy|mua|đặt|order)\b")  # without accents these are "dạ" and "đúng"
_ASKS = re.compile(
    r"\b(?:gia|bao nhieu|nhieu tien|may tien|bn|sao|the nao|nhu nao|o dau|cho nao|con hang|con size|con mau|con khong|"
    r"con ko|duoc khong|dc khong|dc ko|duoc ko|tu van|phai khong)\b|\b(?:khong|ko|k|hong|hok|chua)(?: (?:shop|ad|a|ah|vay|the|em|ban|chi|anh))*$")
_QTY_UNIT = re.compile(r"(?<![\d.,])(\d{1,3})\s*(?:bich|goi|hop|cai|chiec|bo|combo|sp|thung|ao|quan|doi|cay|chai|hu|tui|kg|set|vay|dam)\b")
_SIZE = re.compile(r"\b(?:size|sz|co)\s*(\d{2}|\d?x{0,3}[sml])\b|\b(\d?x{1,3}[sl]|[sml])\b")
_COLOR = re.compile(r"\b(?:mau\s+)?(den|trang|do|xanh(?: (?:la|duong|den|reu|than|ngoc))?|vang|hong|tim|nau|xam|ghi|be|kem|cam)\b")
_COLOR_WORDS = {  # accents decide: "do" is "đỏ" (red) but also "đó", "cam" is also "cảm"
    "den": "đen", "trang": "trắng", "do": "đỏ", "xanh": "xanh", "vang": "vàng", "hong": "hồng", "tim": "tím",
    "nau": "nâu", "xam": "xám", "ghi": "ghi", "be": "be", "kem": "kem", "cam": "cam"}
_LEAD_IN = re.compile(r"^\s*(?:cho\s+)?(?:em|e|mình|minh|mik|mk|chị|chi|c|anh|a|tôi|toi|shop ơi|shop oi)\s+(?=\d)", re.I)
_NO_MESSAGE = ("đừng inbox", "không inbox", "ko inbox", "khỏi inbox", "đừng ib", "không ib", "đừng nhắn tin", "không nhắn tin")


def _verb(text: str) -> str:
    """The order verb in the comment, without accents, or ''."""
    for word in re.findall(r"\w+", unicodedata.normalize("NFC", text).lower()):
        plain = strip_accents(word)
        if plain in _VERBS and (word == plain or word in _VERBS[plain]):
            return plain
    return "len don" if re.search(r"\blen don\b", normalize(text)) else ""


def _variant(text: str) -> str:
    folded = strip_accents(text).lower()
    parts = []
    m = _SIZE.search(folded)
    if m:
        parts.append(f"size {(m.group(1) or m.group(2)).upper()}")
    raw = unicodedata.normalize("NFC", text).lower()
    for m in _COLOR.finditer(folded):
        first = m.group(1).split()[0]
        said = raw[m.start(1):m.end(1)].split()[0] if len(raw) == len(folded) else first
        # a bare word without accents is a colour only after "màu"
        if said == _COLOR_WORDS[first] and (said != first or first in ("xanh", "kem", "ghi", "cam", "be")) or m.group(0).startswith("mau "):
            parts.append(f"màu {raw[m.start(1):m.end(1)] if len(raw) == len(folded) else m.group(1)}")
            break
    return ", ".join(parts)


def phone_in(k: dict[str, Any], text: str) -> str:
    """The customer's phone number in a comment. The shop's own hotline does not count."""
    phone = norm_phone(extract_contact(text).get("phone"))
    return "" if phone and phone == norm_phone(k.get("hotline")) else phone


def _items(k: dict[str, Any], body: str) -> tuple[list[dict[str, Any]], list[str]]:
    def one(part: str) -> tuple[list[dict[str, Any]], list[str]]:
        return extract_items(k, "lấy " + _LEAD_IN.sub("", part.strip()))  # it only reads a sentence with an order verb

    items, ambiguous = one(body)
    parts = [p for p in re.split(r"[\n;,]|\s\+\s|\s+và\s+|\s+va\s+", body) if p.strip()]
    if len(items) > 1 and len(parts) > 1:  # each product has its own quantity
        each = {i["name"]: i for p in parts for i in one(p)[0]}
        items = [each.get(i["name"], i) for i in items]
    return items, ambiguous


def read(k: dict[str, Any], text: str) -> dict[str, Any] | None:
    """Order draft (plus `ambiguous`: products it could mean) when the comment orders something, else None."""
    if guardrails.detect_handoff(k, text) in ("complaint", "cancel_request"):
        return None
    phone = phone_in(k, text)
    if not phone and guardrails.detect_redirect(k, text):
        return None  # e.g. a chart reading: only the owner's fixed text answers
    body = _PHONE.sub(" ", unicodedata.normalize("NFC", text)) if phone else text
    plain, folded = normalize(body), strip_accents(body).lower()
    verb, qty = _verb(body), _QTY_UNIT.search(folded)
    asks = "?" in body or bool(_ASKS.search(plain))
    wants = not _NOT_NOW.search(plain) and not _NOT_NOW_ACCENTED.search(body.lower()) and (verb in ("chot", "len don") or not asks)
    variant = _variant(body)
    named = bool(match_products(k, body)[0])
    clear = bool(qty or variant or named or re.search(rf"\b{_BUYS} \d{{1,3}}\b", plain))
    counted = _LEAD_IN.search(body) or re.match(r"\s*\d{1,3}\s", body)
    ordered = wants and (verb in ("chot", "len don") or (verb and clear) or (named and (qty or variant or counted))
                         or (qty and len(plain.split()) <= 6 and not extract_amounts(body)))
    if not ordered and not phone:
        return None

    out: dict[str, Any] = {"phone": phone} if phone else {}
    if phone:
        out.update({f: v for f, v in extract_contact(text).items() if f in ("customer_name", "address")})
    if ordered:
        items, ambiguous = _items(k, body)
        if len(items) == 1 and qty:
            items[0]["qty"] = max(1, int(qty.group(1)))
        if items:
            out["items"] = items
        out["ambiguous"] = list(dict.fromkeys(ambiguous))[:4] if not items else []
        notes = [variant] if variant else []
        if qty and not items:
            notes.append(f"số lượng {int(qty.group(1))}")
        if notes:
            text_note = ", ".join(notes)
            out["notes"] = text_note[0].upper() + text_note[1:]
    return out


# ------------------------------------------------------------------------------- texts
def _understood(draft: dict[str, Any]) -> str:
    parts = [f"{i.get('qty') or 1} x {i['name']}" for i in draft.get("items") or []]
    text = ", ".join(parts)
    notes = draft.get("notes") or ""
    return f"{text} ({notes})" if text and notes else text or notes


def _sells_goods(k: dict[str, Any]) -> bool:
    """A Page whose owner has confirmed no profile yet is not known to sell anything."""
    return (k.get("business_type") or "retail") == "retail" and not k.get("unconfirmed")


def private_text(k: dict[str, Any], draft: dict[str, Any], ambiguous: list[str], asked_more: bool) -> str:
    shop, got = k.get("shop_name") or "shop", _understood(draft)
    lines = [f"Dạ {shop} đã nhận bình luận của bạn" + (f": {got}." if got else " ạ.")]
    if draft.get("phone"):
        lines.append(f"Số điện thoại: {draft['phone']}.")
    if not _sells_goods(k):  # nothing to deliver: no product or address to ask for
        lines.append("Bạn cần hỗ trợ gì cứ nhắn lại, nhân viên sẽ liên hệ với bạn ạ."
                     if draft.get("phone") else "Bạn cho xin họ tên và số điện thoại để nhân viên liên hệ nhé!")
        return "\n".join(lines)
    if ambiguous:
        lines.append(f"Bạn chọn giúp loại nào ạ: {'; '.join(ambiguous)}?")
    missing = draft_missing(draft)
    if ambiguous:
        missing = missing[1:]  # the products were just asked for
    if missing:
        lines.append(f"Để lên đơn, bạn cho shop xin {', '.join(missing)} nhé!")
    elif not ambiguous:
        lines.append("Bạn nhắn lại \"đúng\" để shop lên đơn nhé!")
    if asked_more:
        lines.append("Phần bạn hỏi thêm, nhân viên sẽ trả lời ạ.")
    return "\n".join(lines)


def public_text(k: dict[str, Any], row: ShopComment, draft: dict[str, Any], sent: bool) -> str:
    """Names the person and the goods, never the phone. It mentions a private message only when one arrived."""
    if not _sells_goods(k):
        page, who = k.get("shop_name") or "Page", row.from_name or "bạn"
        return (f"Dạ {page} đã nhận thông tin của {who} và gửi tin nhắn riêng rồi ạ." if sent
                else f"Dạ {page} đã nhận thông tin của {who}. Bạn nhắn tin cho Page để được hỗ trợ nhé ạ!")
    name = f" {row.from_name}" if row.from_name else ""
    items = ", ".join(f"{i.get('qty') or 1} x {i['name']}" for i in draft.get("items") or [])
    got = f" {items}" if items else ""
    if sent:
        return f"Dạ shop đã nhận đơn{got} của{name or ' bạn'} và gửi tin nhắn riêng rồi ạ, bạn xem giúp shop nhé!"
    return f"Dạ shop đã ghi nhận{got} của{name or ' bạn'}. Bạn nhắn tin cho Page để shop lên đơn nhé ạ!"


# ------------------------------------------------------------------------------- customers
def _identity(db: Session, shop_id: int, kind: str, channel: str, value: str) -> CrmIdentity | None:
    return db.query(CrmIdentity).filter(CrmIdentity.shop_id == shop_id, CrmIdentity.kind == kind,
                                        CrmIdentity.channel == channel, CrmIdentity.value == value).first()


def save_phone(db: Session, shop_id: int, channel: str, handles: list[str], name: str, phone: str) -> None:
    """Put the phone on the commenter's profile. Two existing profiles are never merged: anyone can type any number."""
    handles = list(dict.fromkeys(h for h in handles if h))
    known = [i for h in handles if (i := _identity(db, shop_id, "handle", channel, h)) is not None]
    owner = _identity(db, shop_id, "phone", "", phone)
    if known:
        customer_id = known[0].customer_id
    elif owner is not None:
        customer_id = owner.customer_id
    else:
        customer = CrmCustomer(shop_id=shop_id, display_name=name)
        db.add(customer)
        db.flush()
        customer_id = customer.id
    have = {i.value for i in known}
    for h in handles:
        if h not in have:
            db.add(CrmIdentity(shop_id=shop_id, customer_id=customer_id, kind="handle", channel=channel, value=h))
    if owner is None:
        db.add(CrmIdentity(shop_id=shop_id, customer_id=customer_id, kind="phone", channel="", value=phone))
    db.commit()


def _refuses(db: Session, shop: Shop, page: ShopPage | None, row: ShopComment, channel: str, phone: str) -> bool:
    """The person asked not to be messaged: in this comment, in a chat with this Page, or through the owner's tag."""
    from .care import audience
    from .crm.followups import _STOP, NO_CONTACT_TAG

    if first_phrase(row.message, (*_STOP, *_NO_MESSAGE)):
        return True
    found = [_identity(db, shop.id, "handle", channel, row.from_id) if row.from_id else None,
             _identity(db, shop.id, "phone", "", phone) if phone else None]
    if any(i and audience.has_tag(audience.tags_of(db.get(CrmCustomer, i.customer_id)), NO_CONTACT_TAG) for i in found):
        return True
    if not row.from_id:
        return False
    chats = {c for (c,) in db.query(CommentOrder.conversation_id).filter(
        CommentOrder.shop_id == shop.id, CommentOrder.from_id == row.from_id, CommentOrder.conversation_id.isnot(None))}
    convs = db.query(ShopConversation).filter(
        ShopConversation.shop_id == shop.id, ShopConversation.page_pk == (page.id if page else None),
        ShopConversation.psid == row.from_id).all()
    convs += [c for i in chats if (c := db.get(ShopConversation, i)) is not None and c.shop_id == shop.id]
    return any(first_phrase(said, _STOP) for c in convs for said in audience._said(db, c)) or any(
        audience.has_tag(audience.tags_of(audience.customer_of(db, c)), NO_CONTACT_TAG) for c in convs)


# ------------------------------------------------------------------------------- the flow
def on_phone(db: Session, shop: Shop, page: ShopPage | None, row: ShopComment, ops: Any, k: dict[str, Any]) -> Any:
    """Save a phone left in public and hide the comment when the Page asks for it. Returns the ops to go on with."""
    phone = phone_in(k, row.message)
    if not phone:
        return ops
    if guardrails.spam_reason(row.message) is None:
        save_phone(db, shop.id, ops.conv_channel, [row.from_id], row.from_name, phone)
    if ops.hide is None or not settings_for(db, shop.id, page.id if page else None)["hide_phone_comments"]:
        return ops
    try:
        ops.hide()
    except Exception as e:  # noqa: BLE001 - the order matters more than the hiding
        logger.warning("could not hide comment %s: %s", row.comment_id, e)
        return ops
    return replace(ops, hide=None)


def _merge(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """Two comments of one person on one post: other products are added, the same product takes the newer quantity."""
    out = merge_draft(old, new)
    items = {i["name"]: i for i in [*(old.get("items") or []), *(new.get("items") or [])]}
    if items:
        out["items"] = list(items.values())
    return out


def capture(db: Session, shop: Shop, page: ShopPage | None, row: ShopComment, k: dict[str, Any],
            now: datetime) -> tuple[CommentOrder, list[str]] | None:
    """Save the order in this comment. None when the comment orders nothing."""
    found = read(k, row.message)
    if found is None:
        return None
    ambiguous = found.pop("ambiguous", [])
    lead = None
    if row.from_id:
        lead = db.query(CommentOrder).filter(
            CommentOrder.shop_id == shop.id, CommentOrder.page_pk == row.page_pk, CommentOrder.post_id == row.post_id,
            CommentOrder.from_id == row.from_id, CommentOrder.status != "converted",
            CommentOrder.created_at >= now - JOIN_WITHIN).order_by(CommentOrder.id.desc()).first()
    if lead is None:
        lead = CommentOrder(shop_id=shop.id, page_pk=row.page_pk, comment_id=row.comment_id, post_id=row.post_id,
                            link=row.link or link_to(row), from_id=row.from_id, from_name=row.from_name, message=row.message,
                            draft_json=json.dumps(found, ensure_ascii=False), is_live=bool(row.is_live), created_at=now)
        db.add(lead)
    else:
        lead.message = f"{lead.message}\n{row.message}"[-2000:]
        lead.draft_json = json.dumps(_merge(json.loads(lead.draft_json or "{}"), found), ensure_ascii=False)
        lead.is_live = lead.is_live or bool(row.is_live)
    db.commit()  # kept whatever happens to the replies below
    return lead, ambiguous


def answer(db: Session, shop: Shop, page: ShopPage | None, row: ShopComment, ops: Any, k: dict[str, Any], now: datetime,
           lead: CommentOrder, ambiguous: list[str]) -> dict[str, Any]:
    """One private reply about the order, then an honest public line if the Page wants one."""
    from .channels import comments

    draft = json.loads(lead.draft_json)
    recent = db.query(ShopComment.id).filter(
        ShopComment.shop_id == shop.id, ShopComment.from_id == row.from_id, ShopComment.id != row.id,
        (ShopComment.reply_text != "") | (ShopComment.dm_text != ""),
        ShopComment.created_at >= now - timedelta(hours=1)).count() if row.from_id else 0
    if recent >= comments.MAX_AUTOMATIONS_PER_USER_PER_HOUR:
        return _hold(db, row, lead, "skipped_spam", "rate_limit")
    reason = guardrails.detect_handoff(k, row.message)
    if reason and not reason.startswith("unknown_"):
        out = _hold(db, row, lead, "needs_human", reason)
    elif _refuses(db, shop, page, row, ops.conv_channel, draft.get("phone", "")):
        out = _hold(db, row, lead, "needs_human", "no_contact")
    elif (stopped := comments._quota_stop(db, shop, row, now)) is not None:
        lead.status, lead.reason, out = "needs_human", "quota_exhausted", stopped
        db.commit()
    else:
        # e.g. a birth date left with a phone: the owner's fixed text answers, the phone is still a lead
        dm = guardrails.detect_redirect(k, row.message) or private_text(k, draft, ambiguous, asked_more=bool(reason))
        out = comments._answer_privately(db, shop, page, row, replace(ops, public_reply=None), dm, now, k, public="")
        settle(db, shop, row, ops, lead, out, k)
        _public(db, shop, page, row, ops, draft, k)
    notify(db, shop, row, lead)
    return {**out, "comment_order_id": lead.id}


def _hold(db: Session, row: ShopComment, lead: CommentOrder, status: str, reason: str) -> dict[str, Any]:
    """Keep the lead without writing to the person."""
    row.status, row.note = status, reason
    if lead.status != "waiting_customer":
        lead.status, lead.reason = ("lead" if status == "skipped_spam" else "needs_human"), reason[:64]
    db.commit()
    return {"status": status, "reason": reason}


def settle(db: Session, shop: Shop, row: ShopComment, ops: Any, lead: CommentOrder, out: dict[str, Any],
           k: dict[str, Any]) -> None:
    """Record what the reply achieved, and hand the draft to the Messenger conversation it opened."""
    from .care import audience

    conv = audience.latest_conversation(db, shop.id, ops.conv_channel, row) if out.get("dm_sent") else None
    if conv is None:
        if lead.status != "waiting_customer":
            lead.status = "lead" if out.get("public_reply") or out.get("reason") == "rate_limit" else "needs_human"
            lead.reason = str(out.get("reason") or ("" if out.get("public_reply") else "private_reply_failed"))[:64]
        db.commit()
        return
    lead.status, lead.reason, lead.conversation_id = "waiting_customer", "", conv.id
    draft = json.loads(lead.draft_json)
    if _sells_goods(k):
        _hand_over(db, conv, draft)
    db.commit()
    if draft.get("phone"):
        save_phone(db, shop.id, ops.conv_channel, [row.from_id, conv.psid], row.from_name, draft["phone"])


def _hand_over(db: Session, conv: ShopConversation, draft: dict[str, Any]) -> None:
    old = db.get(ShopOrder, conv.active_order_id) if conv.active_order_id else None
    if old is not None:  # an earlier order stays as it is: this comment starts a new one
        conv.active_order_id = None
        conv.order_draft_json = json.dumps(
            {f: v for f, v in load_draft(conv).items() if f not in ("items", "notes")}, ensure_ascii=False)
    conv.order_draft_json = json.dumps(merge_draft(load_draft(conv), draft), ensure_ascii=False)


def after_rule(db: Session, shop: Shop, row: ShopComment, ops: Any, lead: CommentOrder, out: dict[str, Any],
               k: dict[str, Any]) -> None:
    settle(db, shop, row, ops, lead, out, k)
    if out.get("reason") != "rate_limit":
        notify(db, shop, row, lead)


def _public(db: Session, shop: Shop, page: ShopPage | None, row: ShopComment, ops: Any, draft: dict[str, Any],
            k: dict[str, Any]) -> None:
    if ops.public_reply is None or not settings_for(db, shop.id, page.id if page else None)["order_public_reply"]:
        return
    text = public_text(k, row, draft, bool(row.dm_sent))
    if db.query(ShopComment.id).filter(ShopComment.shop_id == shop.id, ShopComment.post_id == row.post_id,
                                       ShopComment.reply_text == text).first():
        return  # already said under this post
    try:
        ops.public_reply(text)
        row.reply_text = text
    except Exception as e:  # noqa: BLE001
        logger.warning("public reply failed for %s: %s", row.comment_id, e)
        row.note = ((row.note + "; " if row.note else "") + f"public_reply_failed: {str(e)[:120]}")[:255]
    db.commit()


def notify(db: Session, shop: Shop, row: ShopComment, lead: CommentOrder) -> None:
    from .addons import emit

    draft = json.loads(lead.draft_json)
    emit(db, shop, "comment_order", {
        "comment_order_id": lead.id, "customer_name": lead.from_name, "text": row.message, "items": draft.get("items") or [],
        "notes": draft.get("notes", ""), "phone": draft.get("phone", ""), "status": lead.status, "reason": lead.reason,
        "is_live": lead.is_live, "link": lead.link})


def on_event(db: Session, shop: Shop, event: str, payload: dict[str, Any]) -> None:
    """Follow the Messenger chat a comment opened: it became an order, or a person has to take over."""
    if event not in ("new_order", "handoff") or not payload.get("conversation_id"):
        return
    lead = db.query(CommentOrder).filter(
        CommentOrder.shop_id == shop.id, CommentOrder.conversation_id == payload["conversation_id"],
        CommentOrder.status.in_(("waiting_customer", "needs_human"))).order_by(CommentOrder.id.desc()).first()
    if lead is None:
        return
    if event == "new_order":
        lead.status, lead.reason, lead.order_id = "converted", "", payload.get("order_id")
    else:
        lead.status, lead.reason = "needs_human", str(payload.get("reason") or "")[:64]
    db.commit()


# ------------------------------------------------------------------------------- Facebook payload
def link_to(row: ShopComment) -> str:
    return f"https://www.facebook.com/{row.post_id}?comment_id={row.comment_id.rsplit('_', 1)[-1]}" if row.post_id else ""


def permalink(v: dict[str, Any]) -> str:
    """Link to the comment, from the post's own address when Facebook sends it."""
    url = str((v.get("post") or {}).get("permalink_url") or "") if isinstance(v.get("post"), dict) else ""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme != "https" or not (host == "facebook.com" or host.endswith(".facebook.com")) or len(url) > 400:
        return ""
    return f"{url}{'&' if parts.query else '?'}comment_id={str(v.get('comment_id') or '').rsplit('_', 1)[-1]}"


def is_live(v: dict[str, Any]) -> bool:
    """True only when the payload itself says the post is a live video.

    Meta's documentation of the `feed` field lists no such marker: a live broadcast normally looks like any other video
    post. So False means "not known to be live"."""
    post = v.get("post") if isinstance(v.get("post"), dict) else {}
    marks = [post.get("status_type"), post.get("type"), post.get("live_status"), v.get("live_status")]
    return any(str(m or "").lower() in ("live", "live_video", "live_now", "added_live_video") for m in marks)


# ------------------------------------------------------------------------------- owner view
def as_dict(lead: CommentOrder, page_name: str, hidden: bool) -> dict[str, Any]:
    draft = json.loads(lead.draft_json or "{}")
    return {
        "id": lead.id, "comment_id": lead.comment_id, "post_id": lead.post_id, "link": lead.link, "source": lead.source,
        "page_pk": lead.page_pk, "page_name": page_name, "customer_name": draft.get("customer_name") or lead.from_name,
        "message": lead.message, "items": draft.get("items") or [], "notes": draft.get("notes", ""),
        "phone": draft.get("phone", ""), "status": lead.status, "reason": lead.reason, "order_id": lead.order_id,
        "conversation_id": lead.conversation_id, "is_live": bool(lead.is_live), "hidden": hidden,
        "created_at": lead.created_at.isoformat() if lead.created_at else None}


def listing(db: Session, shop: Shop, status: str = "", page_pk: int | None = None) -> dict[str, Any]:
    pages = db.query(ShopPage).filter(ShopPage.shop_id == shop.id).order_by(ShopPage.id).all()
    names = {p.id: p.name or p.page_id for p in pages}
    q = db.query(CommentOrder).filter(CommentOrder.shop_id == shop.id)
    if page_pk is not None:
        q = q.filter(CommentOrder.page_pk == page_pk)
    counts = {s: q.filter(CommentOrder.status == s).count() for s in STATUSES}
    if status:
        q = q.filter(CommentOrder.status == status)
    rows = q.order_by(CommentOrder.id.desc()).limit(200).all()
    hidden = {c for (c,) in db.query(ShopComment.comment_id).filter(
        ShopComment.shop_id == shop.id, ShopComment.hidden.is_(True), ShopComment.comment_id.in_([r.comment_id for r in rows]))}
    return {"comment_orders": [as_dict(r, names.get(r.page_pk, ""), r.comment_id in hidden) for r in rows], "counts": counts,
            "pages": [{"id": p.id, "name": names[p.id], "settings": settings_for(db, shop.id, p.id)}
                      for p in pages if p.status != "disabled"]}


def erase(db: Session, psid: str, conversation_ids: list[int], shop_id: int | None) -> None:
    """Part of deletion.erase_customer. Does not commit."""
    q = db.query(CommentOrder).filter(
        (CommentOrder.from_id == psid) | CommentOrder.conversation_id.in_(conversation_ids))
    if shop_id is not None:
        q = q.filter(CommentOrder.shop_id == shop_id)
    q.delete(synchronize_session=False)


def _install() -> None:
    from .addons.registry import EXTRA_DISPATCHERS

    if on_event not in EXTRA_DISPATCHERS:
        EXTRA_DISPATCHERS.append(on_event)


_install()
