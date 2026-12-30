"""Unified shop SaaS billing: subscriptions + optional extra usage, VietQR via Casso (SePay optional).

One invoice system for chat, social/Facebook features, vouchers, posts. Webhooks match
transfer description reference + exact locked VND amount. Unmatched transfers go to the
admin review list (including historical Casso rows with no_reference / amount_mismatch).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import config, security
from .models import Shop, ShopConversation, ShopFxRate, ShopInvoice, ShopPaymentEvent
from .plans import (
    EXTRA_USAGE_PACKS,
    PAID_PLANS,
    PLAN_PERIOD_DAYS,
    PLANS,
    VND_ROUND_TO,
    aware,
    extra_usage_pack,
    normalize_plan,
    price_usd_cents,
    public_plan_dict,
    usd_to_vnd,
)
from .usage import account_shops, add_extra_usage, add_prepaid_credit, get_billing, locked_billing

# NARNA123 or legacy NANA + 6 chars. Tolerate bank spacing/case via find_ref().
REF_RE = re.compile(r"(?:NARNA\d{1,12}|NANA[A-Z0-9]{6})", re.I)
INVOICE_TTL = timedelta(hours=48)
UNMATCHED_RESULTS = frozenset({
    "no_reference", "unknown_reference", "amount_mismatch",
})


class BillingError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.status = code, status


# --------------------------------------------------------------------------- bank / FX

def bank_info() -> dict[str, str]:
    return {
        "bank_id": config.env("NANA_VIETQR_BANK_ID"),
        "account_no": config.env("NANA_VIETQR_ACCOUNT_NO"),
        "account_name": config.env("NANA_VIETQR_ACCOUNT_NAME"),
    }


def vietqr_url(amount: int, ref_code: str) -> str:
    b = bank_info()
    if not (b["bank_id"] and b["account_no"]):
        raise BillingError("vietqr_not_configured", "Chưa cấu hình tài khoản nhận tiền", 503)
    url = (
        f"https://img.vietqr.io/image/{b['bank_id']}-{b['account_no']}-compact2.png"
        f"?amount={int(amount)}&addInfo={quote(ref_code)}"
    )
    if b["account_name"]:
        url += f"&accountName={quote(b['account_name'])}"
    return url


def get_fx_rate(db: Session | None = None) -> int | None:
    """Admin-set USD→VND from DB or NANA_USD_VND_RATE. None when unset (no silent default)."""
    if db is not None:
        row = db.query(ShopFxRate).order_by(ShopFxRate.id.desc()).first()
        if row is not None and int(row.usd_vnd or 0) > 0:
            return int(row.usd_vnd)
    return config.usd_vnd_rate_env()


def require_fx_rate(db: Session) -> int:
    rate = get_fx_rate(db)
    if rate is None:
        raise BillingError(
            "fx_unset",
            "Thanh toán đang tạm dừng. Bạn đừng chuyển khoản lúc này.",
            503,
        )
    return rate


def set_fx_rate(db: Session, usd_vnd: int, updated_by: str = "admin") -> ShopFxRate:
    if usd_vnd < 1_000 or usd_vnd > 100_000:
        raise BillingError("bad_fx_rate", "Tỷ giá USD→VND không hợp lệ")
    row = db.query(ShopFxRate).order_by(ShopFxRate.id.desc()).first()
    if row is None:
        row = ShopFxRate(usd_vnd=usd_vnd, updated_by=updated_by)
        db.add(row)
    else:
        row.usd_vnd = usd_vnd
        row.updated_by = updated_by
        row.updated_at = datetime.now(timezone.utc)
    db.commit()
    return row


# --------------------------------------------------------------------------- invoices

def _ref_for_id(invoice_id: int) -> str:
    return f"NARNA{invoice_id}"


def find_ref(*texts: str | None) -> str | None:
    """Pull NARNA… / NANA… from transfer description; tolerate spaces and mixed case."""
    for t in texts:
        if not t:
            continue
        up = str(t).upper()
        m = REF_RE.search(up)
        if m:
            return m.group(0).upper()
        compact = re.sub(r"[^A-Z0-9]", "", up)
        m = REF_RE.search(compact)
        if m:
            return m.group(0).upper()
    return None


def invoice_dict(inv: ShopInvoice) -> dict[str, Any]:
    b = bank_info()
    try:
        qr = vietqr_url(inv.amount, inv.ref_code)
    except BillingError:
        qr = ""
    plan_name = PLANS.get(normalize_plan(inv.plan), {}).get("name") or inv.plan
    if inv.plan == "extra":
        plan_name = "Extra usage"
    return {
        "id": inv.id,
        "ref_code": inv.ref_code,
        "plan": inv.plan,
        "plan_name": plan_name,
        "period": getattr(inv, "period", None) or "month",
        "amount_usd_cents": getattr(inv, "amount_usd_cents", 0) or 0,
        "amount_usd": round((getattr(inv, "amount_usd_cents", 0) or 0) / 100.0, 2),
        "usd_vnd_rate": getattr(inv, "usd_vnd_rate", 0) or 0,
        "amount": inv.amount,
        "amount_vnd": inv.amount,
        "extra_micros": getattr(inv, "extra_micros", 0) or 0,
        "status": inv.status,
        "qr_url": qr,
        "transfer_content": inv.ref_code,
        "bank_id": b["bank_id"],
        "account_no": b["account_no"],
        "account_name": b["account_name"],
        "created_at": inv.created_at.isoformat() if inv.created_at else None,
        "expires_at": inv.expires_at.isoformat() if inv.expires_at else None,
        "paid_at": inv.paid_at.isoformat() if inv.paid_at else None,
    }


def payments_open() -> bool:
    """Checkout is open when Casso (prod) or optional SePay is configured; not gated on NANA_TOPUP_ENABLED."""
    return bool(config.env("NANA_CASSO_SECURE_TOKEN") or config.env("NANA_SEPAY_API_KEY"))


def create_invoice(
    db: Session,
    shop: Shop,
    plan: str = "pro",
    *,
    period: str = "month",
    pack: str | None = None,
    now: datetime | None = None,
    # Client-supplied amounts are ignored (kept only so old callers do not TypeError).
    amount_usd_cents: int | None = None,
    extra_micros: int | None = None,
) -> ShopInvoice:
    """Create a subscription or extra-usage invoice; lock VND from admin-set FX rate.

    Extra-usage price and units always come from EXTRA_USAGE_PACKS — never from the client.
    """
    now = now or datetime.now(timezone.utc)
    plan = (plan or "").strip().lower()
    period = (period or "month").strip().lower()
    # Deliberately ignore any client-sent amount_usd_cents / extra_micros.
    amount_usd_cents = None
    extra_micros = 0

    if plan == "free":
        raise BillingError("free_plan", "Gói Free không cần thanh toán")
    if plan == "topup":
        raise BillingError(
            "plan_retired",
            "NARNA không bán theo tin nhắn nữa. Hãy chọn gói Pro hoặc Business (USD, thanh toán VietQR).",
        )
    if plan == "extra":
        if not config.extra_usage_open():
            raise BillingError("extra_paused", "Mua thêm hạn mức đang tắt.", 503)
        try:
            pack_spec = extra_usage_pack(pack)
        except KeyError as e:
            raise BillingError(
                "unknown_pack",
                f"Gói extra không hợp lệ. Chọn một trong: {', '.join(EXTRA_USAGE_PACKS)}",
            ) from e
        amount_usd_cents = int(pack_spec["price_usd_cents"])
        extra_micros = int(pack_spec["micros"])
        period = "extra"
    elif plan in PAID_PLANS:
        if period not in ("month", "year"):
            raise BillingError("bad_period", "Kỳ thanh toán phải là month hoặc year")
        amount_usd_cents = price_usd_cents(plan, period)
        extra_micros = 0
    else:
        raise BillingError("unknown_plan", f"Không có gói {plan}")

    if not payments_open():
        raise BillingError(
            "payments_paused",
            "Thanh toán đang tạm dừng. Bạn đừng chuyển khoản lúc này.",
            503,
        )

    rate = require_fx_rate(db)
    amount_vnd = usd_to_vnd(int(amount_usd_cents), rate, VND_ROUND_TO)
    if amount_vnd < VND_ROUND_TO:
        raise BillingError("bad_amount", "Số tiền VND khóa không hợp lệ")

    vietqr_url(amount_vnd, "NARNA0")  # fail fast when bank details missing

    pending = (
        db.query(ShopInvoice)
        .filter(
            ShopInvoice.shop_id == shop.id,
            ShopInvoice.plan == plan,
            ShopInvoice.period == period,
            ShopInvoice.amount_usd_cents == int(amount_usd_cents),
            ShopInvoice.status == "pending",
        )
        .order_by(ShopInvoice.id.desc())
        .first()
    )
    if pending is not None and (aware(pending.expires_at) or now) > now:
        if pending.amount == amount_vnd and pending.usd_vnd_rate == rate:
            return pending

    inv = ShopInvoice(
        shop_id=shop.id,
        plan=plan,
        period=period,
        amount_usd_cents=int(amount_usd_cents),
        usd_vnd_rate=rate,
        amount=amount_vnd,
        extra_micros=int(extra_micros or 0),
        ref_code=f"PENDING{int(now.timestamp())}",
        created_at=now,
        expires_at=now + INVOICE_TTL,
    )
    db.add(inv)
    db.flush()
    inv.ref_code = _ref_for_id(inv.id)
    db.commit()
    return inv


def activate_subscription(db: Session, shop: Shop, plan: str, period: str, now: datetime) -> None:
    plan = normalize_plan(plan)
    days = PLAN_PERIOD_DAYS.get(period, 30)
    current_exp = aware(shop.plan_expires_at)
    base = now
    if current_exp and current_exp > now:
        old = normalize_plan(shop.plan)
        if old == plan and not shop.is_trial:
            base = current_exp
        elif old in PAID_PLANS and not shop.is_trial:
            # Days already paid on the other plan carry over at their value, so a switch loses no money.
            base = now + (current_exp - now) * (price_usd_cents(old) / price_usd_cents(plan))
    for s in account_shops(db, shop):
        s.plan = plan
        s.plan_expires_at = base + timedelta(days=days)
        s.is_trial = False
    row = get_billing(db, shop, now)
    row.reminder_3d_sent_at = row.reminder_1d_sent_at = None  # remind again before the new end date
    db.flush()


def resume_bot(db: Session, shop: Shop, now: datetime) -> None:
    shop_ids = []
    for s in account_shops(db, shop):
        shop_ids.append(s.id)
        billing = get_billing(db, s, now)
        billing.warned_80 = False
        billing.exhausted_notified = False
    for conv in db.query(ShopConversation).filter(
        ShopConversation.shop_id.in_(shop_ids),
        ShopConversation.handoff_reason == "quota_exhausted",
    ):
        conv.bot_paused, conv.paused_until, conv.status, conv.handoff_reason = False, None, "open", ""


def _settle(db: Session, inv: ShopInvoice, provider: str, txn_id: str, now: datetime) -> bool:
    """Mark the invoice paid and give the shop what it bought, without committing: both reach the database
    together or not at all. False when another payment settled this invoice first."""
    shop = db.get(Shop, inv.shop_id)
    assert shop is not None
    flipped = db.execute(
        update(ShopInvoice)
        .where(ShopInvoice.id == inv.id, ShopInvoice.status != "paid")
        .values(status="paid", provider=provider, txn_id=txn_id, paid_at=now)
        .execution_options(synchronize_session=False)
    ).rowcount
    db.refresh(inv)
    if not flipped:
        return False
    # One payment at a time per account: two invoices paid together must both extend the plan.
    locked_billing(db, shop, now)
    for s in account_shops(db, shop):
        db.refresh(s)
    if inv.plan == "extra":
        add_extra_usage(db, shop, int(inv.extra_micros or 0))
    elif inv.plan == "topup":
        # Legacy prepaid invoice paid after the cutover → non-expiring prepaid credit.
        from .plans import LEGACY_REPLY_PRICE_VND, TYPICAL_REPLY_MICROS

        replies = int(inv.amount) // LEGACY_REPLY_PRICE_VND
        add_prepaid_credit(db, shop, replies * TYPICAL_REPLY_MICROS)
    else:
        activate_subscription(db, shop, inv.plan, getattr(inv, "period", None) or "month", now)
    resume_bot(db, shop, now)
    db.flush()
    return True


def confirm_invoice(
    db: Session, inv: ShopInvoice, provider: str, txn_id: str, now: datetime | None = None
) -> ShopInvoice:
    if inv.status != "paid":
        _settle(db, inv, provider, txn_id, now or datetime.now(timezone.utc))
        db.commit()
    return inv


# --------------------------------------------------------------------------- webhooks

def _mark_review(ev: ShopPaymentEvent, result: str) -> None:
    ev.result = result
    ev.needs_review = result in UNMATCHED_RESULTS
    if ev.needs_review and not ev.review_note:
        ev.review_note = {
            "no_reference": "Thiếu mã hóa đơn trong nội dung chuyển khoản",
            "unknown_reference": "Mã hóa đơn không tồn tại",
            "amount_mismatch": "Số tiền không khớp hóa đơn",
        }.get(result, result)


def _process(
    db: Session,
    provider: str,
    txn_id: str,
    amount: int,
    texts: list[str | None],
    raw: dict[str, Any],
    now: datetime,
) -> dict[str, Any]:
    """Ledger-first: (provider, txn_id) unique → retries never double-activate.

    The ledger row and the activation share one commit. The bank feed retries only until it is answered, and a
    retry of a recorded transaction is a "duplicate": a row saved before the activation would, if the server
    stopped in between, leave a customer who paid with no plan and nothing in the review list."""
    ref = find_ref(*texts)
    ev = ShopPaymentEvent(
        provider=provider,
        txn_id=txn_id,
        amount=amount,
        ref_code=ref or "",
        raw_json=json.dumps(raw, ensure_ascii=False)[:8000],
        result="processing",
        needs_review=False,
    )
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
            result = "confirmed" if _settle(db, inv, provider, txn_id, now) else "already_paid"
    _mark_review(ev, result)
    if result == "already_paid" and inv is not None and inv.provider != "manual":
        # Real money for an invoice another transfer already paid. After a manual confirm it is the same transfer.
        ev.needs_review = True
        ev.review_note = "Hóa đơn đã được trả trước đó, khách có thể đã chuyển hai lần"
    ev.invoice_id = inv.id if inv else None
    db.commit()
    return {"txn_id": txn_id, "result": result, "ref_code": ref, "needs_review": ev.needs_review}


def handle_casso(
    db: Session, secure_token: str | None, payload: dict[str, Any], now: datetime | None = None
) -> dict[str, Any]:
    """Primary production webhook (NANA_CASSO_SECURE_TOKEN)."""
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
        if amount <= 0:
            continue
        results.append(
            _process(
                db,
                "casso",
                txn,
                amount,
                [t.get("description"), t.get("content"), t.get("remark")],
                t,
                now or datetime.now(timezone.utc),
            )
        )
    return {"error": 0, "message": "ok", "results": results}


def handle_sepay(
    db: Session, authorization: str | None, payload: dict[str, Any], now: datetime | None = None
) -> dict[str, Any]:
    """Optional: only active when NANA_SEPAY_API_KEY is set."""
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
    out = _process(
        db,
        "sepay",
        txn,
        amount,
        [payload.get("code"), payload.get("content"), payload.get("description")],
        payload,
        now or datetime.now(timezone.utc),
    )
    return {"success": True, **out}


# --------------------------------------------------------------------------- admin review

def backfill_unmatched_review_flags(db: Session) -> int:
    """Mark existing unmatched payment events for the admin review list (idempotent, no commit)."""
    rows = (
        db.query(ShopPaymentEvent)
        .filter(ShopPaymentEvent.result.in_(tuple(UNMATCHED_RESULTS)))
        .all()
    )
    n = 0
    for ev in rows:
        if not ev.needs_review:
            _mark_review(ev, ev.result or "no_reference")
            n += 1
    if n:
        db.flush()
    return n


def list_unmatched(db: Session, *, limit: int = 100) -> list[dict[str, Any]]:
    if backfill_unmatched_review_flags(db):
        db.commit()
    rows = (
        db.query(ShopPaymentEvent)
        .filter(ShopPaymentEvent.needs_review.is_(True))
        .order_by(ShopPaymentEvent.id.desc())
        .limit(limit)
        .all()
    )
    return [payment_event_dict(r) for r in rows]


def payment_event_dict(ev: ShopPaymentEvent) -> dict[str, Any]:
    return {
        "id": ev.id,
        "provider": ev.provider,
        "txn_id": ev.txn_id,
        "amount": ev.amount,
        "ref_code": ev.ref_code,
        "result": ev.result,
        "needs_review": bool(ev.needs_review),
        "review_note": ev.review_note or "",
        "reviewed_at": ev.reviewed_at.isoformat() if ev.reviewed_at else None,
        "invoice_id": ev.invoice_id,
        "created_at": ev.created_at.isoformat() if ev.created_at else None,
        "raw": json.loads(ev.raw_json or "{}") if ev.raw_json else {},
    }


def resolve_unmatched(
    db: Session,
    event_id: int,
    *,
    invoice_ref: str | None = None,
    dismiss: bool = False,
    note: str = "",
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    ev = db.get(ShopPaymentEvent, event_id, with_for_update=True)
    if ev is None:
        raise BillingError("not_found", "Không tìm thấy giao dịch", 404)
    if dismiss:
        ev.needs_review = False
        ev.reviewed_at = now
        ev.review_note = note or ev.review_note or "dismissed"
        db.commit()
        return payment_event_dict(ev)
    if not invoice_ref:
        raise BillingError("bad_request", "Cần invoice_ref hoặc dismiss")
    inv = db.query(ShopInvoice).filter(ShopInvoice.ref_code == invoice_ref.upper()).first()
    if inv is None:
        raise BillingError("unknown_reference", "Hóa đơn không tồn tại", 404)
    if ev.amount != inv.amount:
        raise BillingError("amount_mismatch", "Số tiền giao dịch không khớp hóa đơn")
    if ev.result == "confirmed":
        raise BillingError("already_matched", "Giao dịch này đã được ghép với một hóa đơn", 409)
    if not _settle(db, inv, ev.provider, ev.txn_id, now):
        ev.needs_review = False
        ev.reviewed_at = now
        ev.result = "already_paid"
        ev.invoice_id = inv.id
        db.commit()
        return payment_event_dict(ev)
    ev.needs_review = False
    ev.reviewed_at = now
    ev.result = "confirmed"
    ev.invoice_id = inv.id
    ev.ref_code = inv.ref_code
    ev.review_note = note or "matched_by_admin"
    db.commit()
    return payment_event_dict(ev)


def list_invoices_admin(db: Session, *, limit: int = 100, status: str | None = None) -> list[dict[str, Any]]:
    q = db.query(ShopInvoice).order_by(ShopInvoice.id.desc())
    if status:
        q = q.filter(ShopInvoice.status == status)
    return [invoice_dict(i) for i in q.limit(limit).all()]


def plans_catalogue(db: Session | None = None) -> dict[str, Any]:
    rate = get_fx_rate(db)
    plans = []
    for key in ("free", "pro", "business"):
        d = public_plan_dict(key)
        if rate is not None and key != "free":
            d["price_vnd_month"] = usd_to_vnd(price_usd_cents(key, "month"), rate)
            d["price_vnd_year"] = usd_to_vnd(price_usd_cents(key, "year"), rate)
        else:
            d["price_vnd_month"] = 0
            d["price_vnd_year"] = 0
        plans.append(d)
    from .plans import SESSION_HOURS, TRIAL_DAYS, YEARLY_MONTHS_CHARGED

    packs = []
    for key, spec in EXTRA_USAGE_PACKS.items():
        packs.append({
            "key": key,
            "name": spec["name"],
            "price_usd_cents": spec["price_usd_cents"],
            "micros": spec["micros"],
            "price_vnd": usd_to_vnd(spec["price_usd_cents"], rate) if rate else 0,
        })
    return {
        "plans": plans,
        "fx": {
            "usd_vnd": rate,
            "round_to": VND_ROUND_TO,
            "configured": rate is not None,
        },
        "fx_required": rate is None,
        "payments_open": payments_open() and rate is not None,
        "extra_usage_open": config.extra_usage_open(),
        "extra_packs": packs,
        "trial_days": TRIAL_DAYS,
        "session_hours": SESSION_HOURS,
        "yearly_months_charged": YEARLY_MONTHS_CHARGED,
        # Legacy key so older frontends that read topup.open keep working until updated.
        "topup": {"open": False, "retired": True},
    }


def pay_link(shop_id: int, plan: str = "pro", period: str = "month") -> str:
    base = config.workspace_url()
    return f"{base}/shop?tab=billing&plan={plan}&period={period}&shop={shop_id}"


def due_renewal_reminders(db: Session, now: datetime | None = None) -> list[dict[str, Any]]:
    """Shops whose paid/trial period ends in 3 days or 1 day — for cron / admin send."""
    now = now or datetime.now(timezone.utc)
    out: list[dict[str, Any]] = []
    for shop in db.query(Shop).filter(Shop.plan.in_(PAID_PLANS), Shop.plan_expires_at.isnot(None)).all():
        exp = aware(shop.plan_expires_at)
        if exp is None or exp <= now:
            continue
        days = (exp.date() - now.astimezone(timezone.utc).date()).days
        if days not in (1, 3):
            continue
        billing_row = get_billing(db, shop, now)
        field = "reminder_1d_sent_at" if days == 1 else "reminder_3d_sent_at"
        if getattr(billing_row, field):
            continue
        out.append({
            "shop_id": shop.id,
            "org_id": shop.org_id,
            "plan": shop.plan,
            "days_left": days,
            "expires_at": exp.isoformat(),
            "pay_link": pay_link(shop.id, shop.plan, "month"),
            "is_trial": bool(shop.is_trial),
        })
    return out


def mark_reminder_sent(db: Session, shop: Shop, days_left: int, now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    row = get_billing(db, shop, now)
    if days_left <= 1:
        row.reminder_1d_sent_at = now
    else:
        row.reminder_3d_sent_at = now
    db.commit()


def admin_usage_report(db: Session, *, limit: int = 100) -> dict[str, Any]:
    """AI cost (lifetime micros) vs paid invoice revenue per org and per plan."""
    from sqlalchemy import func

    from .models import ShopOrgBilling

    paid = (
        db.query(
            Shop.org_id,
            Shop.plan,
            func.sum(ShopInvoice.amount_usd_cents).label("usd_cents"),
            func.count(ShopInvoice.id).label("invoices"),
        )
        .join(ShopInvoice, ShopInvoice.shop_id == Shop.id)
        .filter(ShopInvoice.status == "paid")
        .group_by(Shop.org_id, Shop.plan)
        .all()
    )
    costs = {
        r.org_id: r.lifetime_cost_micros
        for r in db.query(ShopOrgBilling).all()
    }
    by_org = []
    by_plan: dict[str, dict[str, int]] = {}
    for org_id, plan, usd_cents, invoices in paid:
        cost = int(costs.get(org_id, 0))
        by_org.append({
            "org_id": org_id,
            "plan": plan,
            "revenue_usd_cents": int(usd_cents or 0),
            "invoices": int(invoices or 0),
            "ai_cost_micros": cost,
            "ai_cost_usd": round(cost / 1_000_000, 4),
        })
        bucket = by_plan.setdefault(plan, {"revenue_usd_cents": 0, "ai_cost_micros": 0, "orgs": 0})
        bucket["revenue_usd_cents"] += int(usd_cents or 0)
        bucket["ai_cost_micros"] += cost
        bucket["orgs"] += 1
    return {
        "orgs": by_org[:limit],
        "by_plan": {
            k: {**v, "ai_cost_usd": round(v["ai_cost_micros"] / 1_000_000, 4),
                "revenue_usd": round(v["revenue_usd_cents"] / 100, 2)}
            for k, v in by_plan.items()
        },
    }
