"""Ask several providers for a price. NARNA writes the messages; each one leaves only when the person sends it.

An email goes out through the person's own Gmail after they tap send on that message. Zalo, SMS, and calls have
no way for a program to reach a stranger, so the person sends those from their own phone and marks them as sent.
"""

from __future__ import annotations

import html
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from uap.ids import new_id
from uap.service_finder import amounts, quote_message

from .agent_os_api import _require
from .auth import get_org_optional
from .database import get_db
from .models import Organization
from .service_api import _text
from .service_models import QuoteItem, QuoteRequest

router = APIRouter()

MAX_PROVIDERS = 5
MAX_PER_DAY = 20
_OWN_WAYS = {"zalo", "sms", "call", "email"}
_MOBILE = re.compile(r"0[35789]\d{8}")
_EMAIL = re.compile(r"[\w.+-]{1,64}@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,10}", re.ASCII)


def _gmail_ready(ws: Any) -> bool:
    from uap.universal_connect.runtime import WRITE_ACTIONS, _scope_ok
    from uap.universal_connect.vault import ConnectVault

    connector, scope = WRITE_ACTIONS["gmail.send"]
    account = ConnectVault(ws).public_account(connector)
    return bool(account) and _scope_ok(account, scope)


def _phone(raw: Any) -> str:
    phone = re.sub(r"[ .\-]", "", str(raw or ""))
    phone = f"0{phone[3:]}" if phone.startswith("+84") else phone
    return phone if re.fullmatch(r"0\d{9,10}|1[89]00\d{4,6}", phone) else ""


def _long_text(body: dict[str, Any], key: str, limit: int) -> str:
    value = str(body.get(key) or "").strip()
    if not value:
        raise HTTPException(status_code=400, detail=f"{key} is required")
    if len(value) > limit:
        raise HTTPException(status_code=400, detail=f"{key} is too long")
    return value


def _item(row: QuoteItem) -> dict[str, Any]:
    return {
        "id": row.id, "name": row.name, "url": row.url, "price": row.price, "phone": row.phone, "zalo": bool(_MOBILE.fullmatch(row.phone)),
        "email": row.email, "message": row.message, "status": row.status, "sentBy": row.sent_by, "reply": row.reply,
        "replyPrices": sorted(amounts(row.reply)),
    }


def _quote(db: Session, row: QuoteRequest) -> dict[str, Any]:
    items = db.query(QuoteItem).filter(QuoteItem.quote_id == row.id, QuoteItem.org_id == row.org_id).order_by(QuoteItem.position).all()
    return {"id": row.id, "service": row.service, "area": row.area, "items": [_item(item) for item in items]}


def _find_item(db: Session, org_id: int, item_id: str) -> QuoteItem:
    row = db.get(QuoteItem, item_id)
    if row is None or row.org_id != org_id:
        raise HTTPException(status_code=404, detail="message not found")
    return row


@router.get("/v1/quotes")
def quotes(
    request: Request,
    session: str = "",
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved, ws, _principal = _require(request, org, db, "workspace.read")
    query = db.query(QuoteRequest).filter(QuoteRequest.org_id == resolved.id)
    if session:
        query = query.filter(QuoteRequest.session_id == session)
    rows = query.order_by(QuoteRequest.created_at.desc()).limit(20).all()
    return {"ok": True, "gmail": _gmail_ready(ws), "quotes": [_quote(db, row) for row in rows]}


@router.post("/v1/quotes")
def start_quote(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Write one message for each provider. Nothing is sent."""
    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    service, area = _text(body, "service", 120, required=True), _text(body, "area", 80)
    details = _text(body, "details", 600)
    providers = body.get("providers")
    if not isinstance(providers, list) or not 1 <= len(providers) <= MAX_PROVIDERS or not all(isinstance(row, dict) for row in providers):
        raise HTTPException(status_code=400, detail=f"choose 1 to {MAX_PROVIDERS} providers")
    since = datetime.now(timezone.utc) - timedelta(days=1)
    if db.query(QuoteRequest).filter(QuoteRequest.org_id == resolved.id, QuoteRequest.created_at >= since).count() >= MAX_PER_DAY:
        raise HTTPException(status_code=429, detail="too many quote requests today")
    quote = QuoteRequest(id=new_id("quo"), org_id=resolved.id, session_id=_text(body, "sessionId", 120), service=service, area=area)
    db.add(quote)
    message = quote_message(service, area, details)
    for position, given in enumerate(providers):
        phone, email = _phone(given.get("phone")), str(given.get("email") or "").strip().lower()
        email = email if len(email) <= 200 and _EMAIL.fullmatch(email) else ""
        if not phone and not email:
            raise HTTPException(status_code=400, detail="a provider needs a phone number or an email")
        url = str(given.get("url") or "")
        db.add(QuoteItem(
            id=new_id("qit"), org_id=resolved.id, quote_id=quote.id, position=position, name=_text(given, "name", 120, required=True),
            url=url if urlparse(url).scheme in {"http", "https"} and len(url) <= 600 else "", price=_text(given, "price", 240),
            phone=phone, email=email, message=message,
        ))
    db.commit()
    return {"ok": True, "quote": _quote(db, quote)}


@router.patch("/v1/quotes/items/{item_id}")
def change_item(
    item_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Save the edited message, that the person sent it themselves, or what the provider answered."""
    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    row = _find_item(db, resolved.id, item_id)
    if "message" in body:
        if row.status != "draft":
            raise HTTPException(status_code=409, detail="already sent")
        row.message = _long_text(body, "message", 2000)
    if "sentBy" in body:
        if body["sentBy"] not in _OWN_WAYS:
            raise HTTPException(status_code=400, detail="unknown way of sending")
        if row.status == "sent":
            raise HTTPException(status_code=409, detail="already sent")
        row.status, row.sent_by, row.sent_at = "sent", body["sentBy"], datetime.now(timezone.utc)
    if body.get("notSent") is True and row.status == "sending":
        row.status = "draft"  # the person looked in Gmail and the mail is not there
    if "reply" in body:
        row.reply = _long_text(body, "reply", 4000)
    db.commit()
    return {"ok": True, "item": _item(row)}


@router.post("/v1/quotes/items/{item_id}/send")
def send_item(
    item_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Send this one message from the person's Gmail. The body carries the address and text they saw when they tapped send."""
    from uap.universal_connect.runtime import execute_action

    resolved, ws, principal = _require(request, org, db, "workspace.write")
    row = _find_item(db, resolved.id, item_id)
    message = _long_text(body, "message", 2000)
    if not row.email or body.get("to") != row.email:
        raise HTTPException(status_code=400, detail="the address does not match this provider")
    taken = db.query(QuoteItem).filter(QuoteItem.id == row.id, QuoteItem.status == "draft").update({"status": "sending", "message": message})
    db.commit()
    if not taken:
        raise HTTPException(status_code=409, detail="already sent")
    quote = db.get(QuoteRequest, row.quote_id)
    subject = f"Hỏi giá: {quote.service}{f' ở {quote.area}' if quote.area else ''}"
    result = execute_action(ws, "gmail.send", {"to": row.email, "subject": subject, "body": message}, approved=True, actor=str(principal or "workspace"))
    db.refresh(row)
    if result.get("ok"):
        row.status, row.sent_by, row.sent_at = "sent", "gmail", datetime.now(timezone.utc)
        row.thread_id = str(result.get("threadId") or "")[:80]
        db.commit()
        return {"ok": True, "item": _item(row)}
    if result.get("code") == "execution_failed":
        # A timeout can come after Gmail took the mail. Sending again would then ask the provider twice.
        raise HTTPException(status_code=502, detail="send not confirmed")
    row.status = "draft"
    db.commit()
    missing = result.get("code") in {"not_connected", "insufficient_scope"}
    raise HTTPException(status_code=409 if missing else 502, detail="connect gmail" if missing else "gmail refused the message")


@router.post("/v1/quotes/{quote_id}/replies")
def check_replies(
    quote_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Look in Gmail for answers to the mails sent from this request. Only mail in those same conversations is read."""
    from uap.universal_connect.runtime import execute_action

    resolved, ws, principal = _require(request, org, db, "workspace.write")
    quote = db.get(QuoteRequest, quote_id)
    if quote is None or quote.org_id != resolved.id:
        raise HTTPException(status_code=404, detail="quote not found")
    waiting = db.query(QuoteItem).filter(QuoteItem.quote_id == quote.id, QuoteItem.sent_by == "gmail", QuoteItem.reply == "", QuoteItem.thread_id != "").all()
    found = 0
    for row in waiting:
        hits = execute_action(ws, "gmail.search", {"query": f"from:{row.email} newer_than:60d", "limit": 10}, actor=str(principal or "workspace"))
        if not hits.get("ok"):
            raise HTTPException(status_code=409, detail="connect gmail")
        match = next((mail for mail in hits.get("messages") or [] if mail.get("threadId") == row.thread_id), None)
        if not match:
            continue
        read = execute_action(ws, "gmail.read", {"message_id": match["id"]}, actor=str(principal or "workspace"))
        text = own_words(str((read.get("message") or {}).get("text") or ""))
        if text:
            row.reply = text[:4000]
            found += 1
    db.commit()
    return {"ok": True, "found": found, "quote": _quote(db, quote)}


def own_words(mail: str) -> str:
    """The reply without the quoted message under it, whose prices are not the provider's answer."""
    plain = re.split(r"(?i)<(?:!doctype|html|body|div|table|p)\b", mail, maxsplit=1)[0]
    if not plain.strip():  # the mail has only an HTML part
        mail = re.split(r"(?i)<(?:blockquote\b|div[^>]+gmail_quote)", mail, maxsplit=1)[0]
        plain = html.unescape(re.sub(r"(?s)<[^>]+>", " ", re.sub(r"(?i)<(?:br|/p|/div|/tr)\b[^>]*>", "\n", mail)))
    kept = []
    for line in plain.splitlines():
        if re.match(r"\s*(?:On .{5,200} wrote:|Vào .{5,200} đã viết:|-{2,}\s*(?:Original Message|Thư gốc|Forwarded message))", line):
            break
        if not line.lstrip().startswith(">"):
            kept.append(line)
    return "\n".join(kept).strip()
