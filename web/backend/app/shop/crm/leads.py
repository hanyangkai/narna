"""Phone numbers and emails customers leave in chat: found, saved to their profile, tagged, counted once per shop.

Nothing here messages a customer. The optional confirmation line only joins the reply to the customer's own message.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from datetime import datetime, timezone

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import Shop, ShopConversation
from ..orders import _PHONE, clean_phone
from ..textutil import normalize, strip_accents
from .identity import _attach, _loads_list, _new_customer, build_index
from .models import CrmCustomer, CrmIdentity, CrmLead

logger = logging.getLogger("nana-shop")

Contact = tuple[str, str]  # ("phone" | "email", value)

# Marketplaces own their buyers' contact details, so only the shop's own chat channels are read.
CHANNELS = ("messenger", "instagram", "zalo")
TAGS = {"phone": "Đã để lại SĐT", "email": "Đã để lại email"}
_NAMES = {"phone": "số điện thoại", "email": "email"}

_EMAIL = re.compile(r"(?<![\w.+-])[a-z0-9][\w.+-]{0,63}@(?:[a-z0-9-]+\.)+[a-z]{2,24}(?![\w@-])", re.ASCII)
_LINK = re.compile(r"(?:https?://|www\.)\S+")
_MOBILE = re.compile(r"0[35789]\d{8}")
# The word written right before the digits says they are something else: an order, a parcel, a bank account...
_NOT_PHONE = re.compile(
    r"(?:#|\b(?:ma(?: (?:don|hang|van|sp|san|pham|so|kh|khach|gd|giao|dich|vach|voucher|giam|gia|thue))*|don (?:hang )?so|van don|mvd|code|"
    r"bill|order (?:id|no|code)|stk|so tk|tk|(?:so )?tai khoan|imei|serial|cccd|cmnd|mst)"
    r"(?: (?:so|la|cua (?:em|minh|toi|anh|chi)))*)[\s:.#-]*$")
_GLUED_OK = re.compile(r"(?:sdt|dt|so|phone|tel|zalo|zl|lh|hotline|goi|call|la|alo)$")
_CURRENCY = re.compile(r"(?:d|k|\s*(?:dong|vnd))\b")  # "d" after a space is usually a street: "0912345678 Đ. Nguyễn Trãi"
_GROUPED = re.compile(r"84(?:[.,]\d{3})+")  # 84.900.000.000


def find_contacts(text: str) -> list[Contact]:
    """Phones and emails in one message. Prices, order codes, bank accounts and links are left out."""
    folded = strip_accents(unicodedata.normalize("NFC", text or "")).lower()
    found: list[Contact] = [("email", m.group(0)) for m in _EMAIL.finditer(folded) if len(m.group(0)) <= 128]
    folded = _EMAIL.sub(" , ", folded)
    folded = _LINK.sub(lambda m: m.group(0) if "zalo.me/" in m.group(0) else " , ", folded)
    phones: list[Contact] = []
    for m in _PHONE.finditer(folded):
        phone, before = clean_phone(m.group(0)), folded[max(0, m.start() - 40):m.start()]
        glued = before[-1:].isalpha() and not _GLUED_OK.search(before)
        price = _GROUPED.fullmatch(m.group(0)) or _CURRENCY.match(folded, m.end())
        if _MOBILE.fullmatch(phone) and not glued and not price and not _NOT_PHONE.search(before):
            phones.append(("phone", phone))
    return list(dict.fromkeys(phones + found))


def mask(value: str) -> str:
    """For logs: 0912***678, la***@gmail.com."""
    name, at, host = value.partition("@")
    return f"{name[:2]}***@{host}" if at else f"{value[:4]}***{value[-3:]}"


def unsaved(db: Session, shop: Shop, channel: str, handle: str, text: str) -> list[Contact]:
    """Contacts in the message that are not on this customer's profile yet."""
    if channel not in CHANNELS:
        return []
    found = find_contacts(text)
    if not found:
        return []
    from ..knowledge import load_knowledge

    own = {v for _, v in find_contacts(str(load_knowledge(db, shop.id).get("hotline") or ""))}
    known = {(kind, value) for kind, value in db.query(CrmLead.kind, CrmLead.value).join(
        CrmIdentity, CrmIdentity.customer_id == CrmLead.customer_id).filter(
        CrmLead.shop_id == shop.id, CrmLead.value.in_([v for _, v in found]),
        CrmIdentity.kind == "handle", CrmIdentity.channel == channel, CrmIdentity.value == handle)}
    return [c for c in found if c not in known and c[1] not in own]


def confirm_line(db: Session, shop: Shop, contacts: list[Contact]) -> str:
    """One line for the bot's reply, or "" when the shop has not turned it on."""
    from ..care import settings

    if not contacts or not settings.load(db, shop.id)["lead_confirm_reply"]:
        return ""
    kinds = dict.fromkeys(kind for kind, _ in contacts)
    return f"Dạ shop đã nhận được {' và '.join(_NAMES[k] for k in kinds)} của mình rồi ạ."


def save_contacts(db: Session, shop: Shop, contacts: list[Contact], *, channel: str, handle: str, name: str = "",
                  conversation_id: int | None = None, source: str = "message", now: datetime | None = None) -> list[Contact]:
    """Link contacts to the customer's profile in this shop and tag it. Returns those saved for the first time.

    Commits. Never raises: a CRM problem must not cost the customer their answer.
    """
    channel, now = channel.lower(), now or datetime.now(timezone.utc)
    new: list[Contact] = []
    for contact in contacts:
        for attempt in (1, 2):
            try:
                if _save(db, shop.id, contact, channel, handle, name, conversation_id, source, now):
                    new.append(contact)
                break
            except IntegrityError:  # another request saved the same thing first: look again
                db.rollback()
            except Exception as e:  # noqa: BLE001 - the type only, database errors quote the values
                db.rollback()
                logger.warning("could not save lead %s in shop %s: %s", mask(contact[1]), shop.id, type(e).__name__)
                break
        else:
            logger.warning("could not save lead %s in shop %s: conflict", mask(contact[1]), shop.id)
    return new


def _save(db: Session, shop_id: int, contact: Contact, channel: str, handle: str, name: str,
          conversation_id: int | None, source: str, now: datetime) -> bool:
    kind, value = contact
    idx = build_index(db, shop_id)
    cid = idx.handles.get((channel, handle))
    if cid is None:
        cid = _attach(db, shop_id, idx, {}, _new_customer(db, shop_id, name).id, "handle", channel, handle)
    owner = (idx.phones if kind == "phone" else idx.emails).get(value)
    changed = dict(db.query(CrmCustomer.id, CrmCustomer.updated_at).filter(CrmCustomer.id.in_({cid, owner or cid})).all())
    cid = _attach(db, shop_id, idx, {}, cid, kind, "", value)
    customer = db.get(CrmCustomer, cid)
    if name and not customer.display_name:
        customer.display_name = name
    tags = _loads_list(customer.tags_json)
    # Known from another chat: that chat and this one now share a profile, there is nothing to report.
    new = not db.query(CrmLead.id).filter(CrmLead.shop_id == shop_id, CrmLead.kind == kind, CrmLead.value == value).first()
    if new:
        db.add(CrmLead(shop_id=shop_id, customer_id=cid, conversation_id=conversation_id, kind=kind, value=value,
                       channel=channel, source=source, created_at=now))
        if normalize(TAGS[kind]) not in {normalize(str(t)) for t in tags}:
            tags.append(TAGS[kind])
    db.flush()
    # updated_at stays: it starts the owner's "customer got a tag" messages, and a lead must never send one.
    db.execute(update(CrmCustomer).where(CrmCustomer.id == cid).values(
        tags_json=json.dumps(tags, ensure_ascii=False), updated_at=changed[cid]).execution_options(synchronize_session=False))
    db.expire(customer)
    db.commit()
    if new:
        logger.info("lead saved in shop %s: %s %s via %s", shop_id, kind, mask(value), channel)
    return new


def capture(db: Session, shop: Shop, conversation_id: int, contacts: list[Contact], now: datetime, *,
            order_created: bool = False) -> list[Contact]:
    """Save what a chat message contained and tell the owner once per message."""
    from ..addons import emit

    conv = db.get(ShopConversation, conversation_id)
    if conv is None:
        return []
    new = save_contacts(db, shop, contacts, channel=conv.channel, handle=conv.psid, name=conv.customer_name,
                        conversation_id=conv.id, now=now)
    # A new order alert already carries the phone: do not ring twice for one message.
    tell = {kind: value for kind, value in reversed(new) if not (order_created and kind == "phone")}
    if tell:
        emit(db, shop, "lead_captured", {
            "customer_name": conv.customer_name, "phone": tell.get("phone", ""), "email": tell.get("email", ""),
            "channel": conv.channel, "conversation_id": conv.id})
    return new
