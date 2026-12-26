"""Top-ups, VietQR invoices and SePay / Casso payment webhooks (idempotent)."""

from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import config, security
from .models import Shop, ShopConversation, ShopInvoice, ShopPaymentEvent
from .plans import (
    MAX_TOPUP_VND, MIN_TOPUP_VND, PLAN_PERIOD_DAYS, PLANS, REPLY_PRICE_VND, aware, normalize_plan,
)
from .usage import account_shops, get_usage, wallet_id

REF_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
REF_RE = re.compile(r"NANA[A-Z0-9]{6}")
TOPUP_PAUSED = "Đang tạm dừng nhận nạp tin nhắn. Bạn đừng chuyển tiền lúc này; tin tặng mỗi tháng vẫn dùng bình thường."
INVOICE_TTL = timedelta(hours=48)


class BillingError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.status = code, status


def bank_info() -> dict[str, str]:
    return {
        "bank_id": config.env("NANA_VIETQR_BANK_ID"),
        "account_no": config.env("NANA_VIETQR_ACCOUNT_NO"),
        "account_name": config.env("NANA_VIETQR_ACCOUNT_NAME"),
    }


def vietqr_url(amount: int, ref_code: str) -> str:
    b = bank_info()
    if not (b["bank_id"] and b["account_no"]):
        raise BillingError("vietqr_not_configured", "Chưa cấu hình tài khoản nhận tiền (NANA_VIETQR_*)", 503)
    url = f"https://img.vietqr.io/image/{b['bank_id']}-{b['account_no']}-compact2.png?amount={int(amount)}&addInfo={quote(ref_code)}"
    if b["account_name"]:
        url += f"&accountName={quote(b['account_name'])}"
    return url


def _new_ref(db: Session) -> str:
    for _ in range(20):
        ref = "NANA" + "".join(secrets.choice(REF_ALPHABET) for _ in range(6))
        if db.query(ShopInvoice.id).filter(ShopInvoice.ref_code == ref).first() is None:
            return ref
    raise BillingError("ref_exhausted", "Không tạo được mã thanh toán", 500)


def invoice_dict(inv: ShopInvoice) -> dict[str, Any]:
    b = bank_info()
    try:
        qr = vietqr_url(inv.amount, inv.ref_code)
    except BillingError:
        qr = ""
    return {
        "ref_code": inv.ref_code, "plan": inv.plan, "plan_name": PLANS[inv.plan]["name"], "amount": inv.amount,
        "replies": inv.amount // REPLY_PRICE_VND if inv.plan == "topup" else PLANS[inv.plan]["monthly_replies"],
        "status": inv.status, "qr_url": qr, "transfer_content": inv.ref_code,
        "bank_id": b["bank_id"], "account_no": b["account_no"], "account_name": b["account_name"],
        "created_at": inv.created_at.isoformat() if inv.created_at else None,
        "expires_at": inv.expires_at.isoformat() if inv.expires_at else None,
        "paid_at": inv.paid_at.isoformat() if inv.paid_at else None,
    }


def create_invoice(db: Session, shop: Shop, plan: str = "topup", amount: int | None = None,
                   now: datetime | None = None) -> ShopInvoice:
    """An invoice for a prepaid top-up. The old monthly plans are no longer sold."""
    if plan == "free":
        raise BillingError("free_plan", "300 tin miễn phí mỗi tháng không cần thanh toán")
    if plan != "topup":
        raise BillingError("plan_retired", "NARNA không bán gói tháng nữa. Hãy nạp tin nhắn: 100đ mỗi tin, từ 50.000đ.")
    if not config.topup_open():
        raise BillingError("topup_paused", TOPUP_PAUSED, 503)
    amount = MIN_TOPUP_VND if amount is None else amount
    if not MIN_TOPUP_VND <= amount <= MAX_TOPUP_VND or amount % REPLY_PRICE_VND:
        raise BillingError("bad_amount", "Số tiền nạp từ 50.000đ đến 50.000.000đ và chia hết cho 100đ")
    now = now or datetime.now(timezone.utc)
    vietqr_url(amount, "x")  # fail fast when bank details are missing
    pending = db.query(ShopInvoice).filter(
        ShopInvoice.shop_id == shop.id, ShopInvoice.plan == plan, ShopInvoice.amount == amount,
        ShopInvoice.status == "pending"
    ).order_by(ShopInvoice.id.desc()).first()
    if pending is not None and (aware(pending.expires_at) or now) > now:
        return pending
    inv = ShopInvoice(shop_id=shop.id, plan=plan, amount=amount, ref_code=_new_ref(db),
                      created_at=now, expires_at=now + INVOICE_TTL)
    db.add(inv)
    db.commit()
    return inv


def find_ref(*texts: str | None) -> str | None:
    for t in texts:
        if not t:
            continue
        up = str(t).upper()
        m = REF_RE.search(up)
        if m:
            return m.group(0)
        m = REF_RE.search(re.sub(r"[^A-Z0-9]", "", up))
        if m:
            return m.group(0)
    return None


def activate_plan(db: Session, shop: Shop, plan: str, now: datetime) -> None:
    """An old monthly plan, for an invoice made before top-ups replaced them."""
    current_exp = aware(shop.plan_expires_at)
    base = current_exp if (shop.plan == plan and current_exp and current_exp > now) else now
    shop.plan = plan
    shop.plan_expires_at = base + timedelta(days=PLAN_PERIOD_DAYS)


def add_replies(db: Session, shop: Shop, replies: int) -> None:
    """The whole account gets them: the balance on its first shop, the opened features on every shop."""
    db.execute(update(Shop).where(Shop.id == wallet_id(db, shop)).values(
        reply_credits=Shop.reply_credits + replies).execution_options(synchronize_session=False))
    db.execute(update(Shop).where(Shop.org_id == shop.org_id).values(
        replies_bought=Shop.replies_bought + replies).execution_options(synchronize_session=False))
    db.expire_all()


def resume_bot(db: Session, shop: Shop, now: datetime) -> None:
    """After a payment: warn again next time, and wake the chats that stopped when messages ran out."""
    shop_ids = []
    for s in account_shops(db, shop):
        shop_ids.append(s.id)
        usage = get_usage(db, s, now)
        usage.warned_80 = False
        usage.exhausted_notified = False
    for conv in db.query(ShopConversation).filter(
        ShopConversation.shop_id.in_(shop_ids), ShopConversation.handoff_reason == "quota_exhausted"
    ):
        conv.bot_paused, conv.paused_until, conv.status, conv.handoff_reason = False, None, "open", ""


def confirm_invoice(db: Session, inv: ShopInvoice, provider: str, txn_id: str, now: datetime | None = None) -> ShopInvoice:
    now = now or datetime.now(timezone.utc)
    if inv.status == "paid":
        return inv
    shop = db.get(Shop, inv.shop_id)
    assert shop is not None
    # Whoever flips the status adds the messages, so two confirmations at once never add them twice.
    flipped = db.execute(update(ShopInvoice).where(ShopInvoice.id == inv.id, ShopInvoice.status != "paid")
                         .values(status="paid", provider=provider, txn_id=txn_id, paid_at=now)
                         .execution_options(synchronize_session=False)).rowcount
    db.refresh(inv)
    if not flipped:
        db.commit()
        return inv
    if inv.plan == "topup":
        add_replies(db, shop, inv.amount // REPLY_PRICE_VND)
    else:
        activate_plan(db, shop, normalize_plan(inv.plan), now)
    resume_bot(db, shop, now)
    db.commit()
    return inv


def _process(db: Session, provider: str, txn_id: str, amount: int, texts: list[str | None],
             raw: dict[str, Any], now: datetime) -> dict[str, Any]:
    """Ledger-first processing: the (provider, txn_id) unique row makes retries harmless."""
    ref = find_ref(*texts)
    ev = ShopPaymentEvent(provider=provider, txn_id=txn_id, amount=amount, ref_code=ref or "",
                          raw_json=json.dumps(raw, ensure_ascii=False)[:8000], result="processing")
    db.add(ev)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        prev = db.query(ShopPaymentEvent).filter_by(provider=provider, txn_id=txn_id).first()
        return {"txn_id": txn_id, "result": "duplicate", "previous": prev.result if prev else ""}

    result = "no_reference"
    inv = None
    if ref:
        inv = db.query(ShopInvoice).filter(ShopInvoice.ref_code == ref).first()
        if inv is None:
            result = "unknown_reference"
        elif inv.status == "paid":
            result = "already_paid"
        elif amount != inv.amount:
            result = "amount_mismatch"
        else:
            result = "confirmed"
    ev.result = result
    ev.invoice_id = inv.id if inv else None
    db.commit()
    if result == "confirmed":
        assert inv is not None
        confirm_invoice(db, inv, provider, txn_id, now)
    return {"txn_id": txn_id, "result": result, "ref_code": ref}


def handle_sepay(db: Session, authorization: str | None, payload: dict[str, Any],
                 now: datetime | None = None) -> dict[str, Any]:
    key = config.env("NANA_SEPAY_API_KEY")
    if not key:
        raise BillingError("sepay_not_configured", "SePay chưa được cấu hình", 503)
    token = (authorization or "").strip()
    if token.lower().startswith("apikey "):
        token = token[7:].strip()
    if not security.safe_equals(token, key):
        raise BillingError("unauthorized", "Sai API key", 401)
    if str(payload.get("transferType", "in")).lower() != "in":
        return {"success": True, "result": "ignored_outgoing"}
    txn = str(payload.get("id") or payload.get("referenceCode") or "")
    if not txn:
        raise BillingError("bad_payload", "Thiếu id giao dịch")
    amount = int(float(payload.get("transferAmount") or 0))
    out = _process(db, "sepay", txn, amount, [payload.get("code"), payload.get("content"), payload.get("description")],
                   payload, now or datetime.now(timezone.utc))
    return {"success": True, **out}


def handle_casso(db: Session, secure_token: str | None, payload: dict[str, Any],
                 now: datetime | None = None) -> dict[str, Any]:
    key = config.env("NANA_CASSO_SECURE_TOKEN")
    if not key:
        raise BillingError("casso_not_configured", "Casso chưa được cấu hình", 503)
    if not security.safe_equals((secure_token or "").strip(), key):
        raise BillingError("unauthorized", "Sai secure-token", 401)
    data = payload.get("data")
    txns = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
    results = []
    for t in txns:
        txn = str(t.get("id") or t.get("tid") or t.get("reference") or "")
        if not txn:
            continue
        amount = int(float(t.get("amount") or 0))
        if amount <= 0:  # Casso also reports outgoing transfers as negative amounts
            continue
        results.append(_process(db, "casso", txn, amount, [t.get("description"), t.get("content")], t,
                                now or datetime.now(timezone.utc)))
    return {"error": 0, "message": "ok", "results": results}
