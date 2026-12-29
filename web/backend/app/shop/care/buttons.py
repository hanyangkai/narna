"""Buttons under an owner-written reply, and what happens when a customer taps one.

A tap comes back as a payload NARNA wrote itself: another keyword rule, "talk to staff" or Get Started. Limits are
Meta's (Messenger Platform docs, June 2026): 13 quick replies, 3 template buttons, 20-character button titles,
640 characters of text above template buttons.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from ..models import Shop, ShopConversation
from . import rules
from .models import CareRule, MessengerProfile

QUICK, TEMPLATE = "quick", "template"
MAX_BUTTONS = {QUICK: 13, TEMPLATE: 3}
MAX_TITLE = 20
MAX_TEMPLATE_TEXT = 640
MAX_URL = 1000
PICK_ONE = "Bạn chọn giúp shop nhé:"

RULE_PAYLOAD, HUMAN_PAYLOAD, START_PAYLOAD = "NANA_RULE:", "NANA_HUMAN", "GET_STARTED"

ButtonSender = Callable[[str, str, list[dict[str, Any]]], Any]  # (text, style, buttons)


def load(raw: str | None) -> list[dict[str, Any]]:
    try:
        out = json.loads(raw or "[]")
    except json.JSONDecodeError:
        return []
    return [b for b in out if isinstance(b, dict)] if isinstance(out, list) else []


def is_url(value: str) -> bool:
    try:
        parts = urlsplit(value)
        return parts.scheme in ("http", "https") and "." in (parts.hostname or "") and not any(c.isspace() for c in value)
    except ValueError:
        return False


def target(db: Session, shop_id: int, rule_id: Any, page_pk: int | None, *, off_too: bool = False) -> CareRule | None:
    """The message rule a button may answer with on this Page: same shop, right Page, and switched on."""
    r = db.get(CareRule, rule_id) if isinstance(rule_id, int) else None
    if r is None or r.shop_id != shop_id or r.scope != "message" or not (r.enabled or off_too):
        return None
    if r.page_pk is not None:
        return r if r.page_pk == page_pk else None
    return None if rules.demo_only(db, db.get(Shop, shop_id), page_pk) else r


def check(db: Session, shop: Shop, items: list[dict[str, Any]], page_pk: int | None, *, max_items: int,
          max_title: int, what: str = "nút", urls: bool = True, off_too: bool = False) -> tuple[list[dict[str, Any]], str | None]:
    """(clean items, Vietnamese reason to refuse them). `off_too`: a rule that is switched off may be chosen; its button
    stays hidden until the rule is on, so two rules can point at each other."""
    if len(items) > max_items:
        return [], f"Tối đa {max_items} {what}"
    out: list[dict[str, Any]] = []
    for b in items:
        title, kind = str(b.get("title") or "").strip(), b.get("type")
        if not title:
            return [], f"Mỗi {what} cần một tên"
        if len(title) > max_title:
            return [], f"Tên {what} «{title}» dài quá {max_title} ký tự"
        if title.casefold() in {x["title"].casefold() for x in out}:
            return [], f"Có hai {what} cùng tên «{title}»"
        item: dict[str, Any] = {"title": title, "type": kind}
        if kind == "url":
            if not urls:
                return [], "Nút trả lời nhanh không mở được trang web. Chọn kiểu «Nút dưới tin nhắn» để dùng liên kết"
            url = str(b.get("url") or "").strip()
            if not is_url(url) or len(url) > MAX_URL:
                return [], f"Liên kết của «{title}» phải bắt đầu bằng https:// hoặc http://"
            item["url"] = url
        elif kind == "rule":
            if target(db, shop.id, b.get("rule_id"), page_pk, off_too=off_too) is None:
                return [], f"«{title}»: chọn một câu trả lời tin nhắn {'' if off_too else 'đang bật và '}dùng được cho Page này"
            item["rule_id"] = b["rule_id"]
        elif kind != "human":
            return [], f"«{title}»: chọn việc cần làm khi khách bấm"
        out.append(item)
    return out, None


def payload_of(b: dict[str, Any]) -> str:
    return HUMAN_PAYLOAD if b["type"] == "human" else f"{RULE_PAYLOAD}{b['rule_id']}"


def usable(db: Session, shop: Shop, items: list[dict[str, Any]], page_pk: int | None) -> list[dict[str, Any]]:
    """Leaves out buttons whose rule has since been deleted or switched off."""
    return [b for b in items if b.get("type") != "rule" or target(db, shop.id, b.get("rule_id"), page_pk)]


def as_text(text: str, items: list[dict[str, Any]]) -> str:
    """For channels without buttons: links are kept, the rest the customer can simply type."""
    return "\n".join([text, *(f"{b['title']}: {b['url']}" for b in items if b.get("type") == "url")])


def with_buttons(send: Callable[[str], Any], send_buttons: ButtonSender | None, style: str,
                 items: list[dict[str, Any]]) -> Callable[[str], Any]:
    if not items:
        return send
    if send_buttons is None:
        return lambda text: send(as_text(text, items))
    return lambda text: send_buttons(text, style, items)


# ------------------------------------------------------------------------------- taps
@dataclass
class Tap:
    kind: str  # rule | human | started
    rule: CareRule | None = None
    text: str = ""
    style: str = QUICK
    buttons: list[dict[str, Any]] = field(default_factory=list)


def resolve(db: Session, shop: Shop, conv: ShopConversation, payload: str) -> Tap | None:
    """What a tap means. None = not ours, or its rule is gone: the button's title is read as a normal message."""
    if payload == HUMAN_PAYLOAD:
        return Tap("human")
    if payload.startswith(RULE_PAYLOAD):
        number = payload[len(RULE_PAYLOAD):]
        rule = target(db, shop.id, int(number), conv.page_pk) if number.isascii() and number.isdigit() and len(number) < 10 else None
        return Tap("rule", rule) if rule else None
    if payload.upper() == START_PAYLOAD and conv.page_pk is not None:
        row = db.query(MessengerProfile).filter(
            MessengerProfile.page_pk == conv.page_pk, MessengerProfile.shop_id == shop.id).first()
        live = json.loads(row.applied_json or "{}") if row else {}
        if live.get("start_text"):
            return Tap("started", text=live["start_text"], style=live.get("start_style") or QUICK,
                       buttons=live.get("start_buttons") or [])
    return None
