"""Quotes to customers, payments by VietQR into the business's own account, and debt reminders."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from uap.vietqr import BANKS, payload

from . import cash_book
from . import customer_quotes as rules
from .agent_os_api import _audit, _require
from .auth import get_org_optional
from .customer_quote_models import CustomerQuote, DebtReminder, ReceivingAccount
from .database import get_db
from .models import Organization

router = APIRouter()


def _in(request: Request, org: Organization | None, db: Session, permission: str):
    if org is None:
        raise HTTPException(status_code=401, detail="authentication required")
    return _require(request, org, db, permission)


def _quote(db: Session, org_id: int, quote_id: str, *, lock: bool = False) -> CustomerQuote:
    row = db.get(CustomerQuote, quote_id, with_for_update=lock)
    if row is None or row.org_id != org_id:
        raise HTTPException(status_code=404, detail="Không tìm thấy báo giá này.")
    return row


def _reminder(db: Session, org_id: int, reminder_id: int) -> DebtReminder:
    row = db.get(DebtReminder, reminder_id)
    if row is None or row.org_id != org_id:
        raise HTTPException(status_code=404, detail="Không tìm thấy lời nhắc này.")
    return row


def _can_mail(ws) -> bool:
    from uap.universal_connect.runtime import may_write
    from uap.universal_connect.vault import ConnectVault

    account = ConnectVault(ws).public_account("gmail")
    return bool(account and may_write(account, "gmail"))


def _mail(ws, to: str, subject: str, text: str, by: str) -> None:
    """Send from the business's own Gmail. The press of the button is the approval."""
    from uap.universal_connect.runtime import execute_action

    if not to:
        raise HTTPException(status_code=400, detail="Khách này chưa có email.")
    sent = execute_action(ws, "gmail.send", {"to": to, "subject": subject, "body": text}, approved=True, actor=by)
    if not sent.get("ok"):
        raise HTTPException(status_code=409, detail="Gmail chưa gửi được. Hãy kiểm tra lại kết nối Gmail, hoặc chép lời nhắn để gửi cách khác.")


@router.get("/v1/receivables")
def receivables(request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    resolved, ws, _principal = _in(request, org, db, "workspace.read")
    from .agent_os_api import _can_decide

    account = rules.account_of(db, resolved.id)
    rows = db.query(CustomerQuote).filter(CustomerQuote.org_id == resolved.id).order_by(CustomerQuote.number.desc()).limit(500).all()
    reminders = db.query(DebtReminder).filter(DebtReminder.org_id == resolved.id, DebtReminder.status.in_(("draft", "approved"))).all()
    owing = [row for row in rows if row.status == "sent"]
    return {
        "ok": True,
        "quotes": [rules.private(db, row) for row in rows],
        "reminders": [rules.reminder_row(db, row) for row in reminders],
        "owed": sum(row.total - row.paid for row in owing),
        "overdue": sum(row.total - row.paid for row in owing if rules.days_overdue(row)),
        "account": {
            "seller": rules.seller_of(db, resolved.id), "phone": account.phone if account else "", "address": account.address if account else "",
            "taxCode": account.tax_code if account else "", "bank": account.bank if account else "", "accountNo": account.account_no if account else "",
            "accountName": account.account_name if account else "",
        },
        "banks": [{"id": key, "name": name} for key, name in BANKS.items()],
        "canApprove": _can_decide(request),
        "canEmail": _can_mail(ws),
    }


@router.put("/v1/receivables/account")
def save_account(body: dict[str, Any], request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Only those who may approve can change where customers send money."""
    resolved, ws, principal = _in(request, org, db, "approval.decide")
    row = rules.account_of(db, resolved.id) or ReceivingAccount(org_id=resolved.id)
    row.seller, row.phone, row.address = (rules._line(body.get(k), n) for k, n in (("seller", 160), ("phone", 32), ("address", 240)))
    row.tax_code, row.account_name = rules._line(body.get("taxCode"), 20), rules._line(body.get("accountName"), 120)
    row.bank, row.account_no = str(body.get("bank") or ""), "".join(str(body.get("accountNo") or "").split())
    if row.bank or row.account_no:
        try:
            payload(row.bank, row.account_no, 1000, "BG0001")
        except ValueError:
            raise HTTPException(status_code=400, detail="Ngân hàng hoặc số tài khoản chưa đúng.") from None
        if not row.account_name:
            raise HTTPException(status_code=400, detail="Cần tên chủ tài khoản để khách đối chiếu.")
    row.updated_by = principal
    db.merge(row)
    db.commit()
    _audit(ws, "receiving_account.changed", {"principal": principal, "bank": row.bank, "last4": row.account_no[-4:]})
    return {"ok": True}


@router.post("/v1/customer-quotes")
def create_quote(body: dict[str, Any], request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    resolved, _ws, principal = _in(request, org, db, "workspace.write")
    try:
        return {"ok": True, "quote": rules.private(db, rules.create(db, resolved.id, body, principal))}
    except rules.QuoteError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/v1/customer-quotes/{quote_id}")
def change_quote(quote_id: str, body: dict[str, Any], request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    resolved, _ws, _principal = _in(request, org, db, "workspace.write")
    row = _quote(db, resolved.id, quote_id)
    try:
        rules.apply(db, row, body)
    except rules.QuoteError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return {"ok": True, "quote": rules.private(db, row)}


@router.post("/v1/customer-quotes/{quote_id}/{step}")
def quote_step(quote_id: str, step: str, request: Request, body: dict[str, Any] | None = None, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    if step not in {"approve", "sent", "email", "paid", "unpaid", "cancel"}:
        raise HTTPException(status_code=404, detail="not found")
    # Approving a price and undoing money belong to the owner or an admin.
    resolved, ws, principal = _in(request, org, db, "approval.decide" if step in {"approve", "unpaid", "cancel"} else "workspace.write")
    # Two presses at once must not record the same money twice.
    row = _quote(db, resolved.id, quote_id, lock=True)
    try:
        if step == "approve":
            rules.approve(db, row, principal)
        elif step == "sent":
            rules.mark_sent(row)
        elif step == "email":
            rules.mark_sent(row)
            _mail(ws, row.email, f"Báo giá {rules.code(row)}", rules.message(db, row), principal)
        elif step == "paid":
            came = rules.record_payment(row, (body or {}).get("amount"))
            cash_book.from_quote(db, resolved.id, row.id, came, f"{rules.code(row)}, {row.customer}", principal)
        elif step == "unpaid":
            rules.undo_payment(row)
            cash_book.undo_quote(db, resolved.id, row.id, principal)
        elif row.paid:
            raise rules.QuoteError("Báo giá đã ghi nhận tiền nên không hủy được.")
        else:
            row.status = "cancelled"
    except (rules.QuoteError, HTTPException) as exc:
        db.rollback()
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    _audit(ws, f"customer_quote.{step}", {"code": rules.code(row), "principal": principal, "paid": row.paid})
    return {"ok": True, "quote": rules.private(db, row)}


@router.post("/v1/debt-reminders")
def make_reminders(request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    resolved, _ws, _principal = _in(request, org, db, "workspace.write")
    return {"ok": True, "made": len(rules.draft_reminders(db, resolved.id))}


@router.post("/v1/debt-reminders/{reminder_id}/{step}")
def reminder_step(reminder_id: int, step: str, request: Request, body: dict[str, Any] | None = None, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    if step not in {"approve", "sent", "email", "dismiss"}:
        raise HTTPException(status_code=404, detail="not found")
    resolved, ws, principal = _in(request, org, db, "approval.decide" if step in {"approve", "dismiss"} else "workspace.write")
    row = _reminder(db, resolved.id, reminder_id)
    try:
        if step == "dismiss":
            if row.status not in {"draft", "approved"}:
                raise rules.QuoteError("Lời nhắc này đã xong.")
            row.status = "dismissed"
        else:
            quote = rules.check_reminder(db, row)
            if step == "approve":
                if row.status != "draft":
                    raise rules.QuoteError("Lời nhắc này đã duyệt rồi.")
                row.text = str((body or {}).get("text") or row.text).strip()[:2000]
                row.status, row.approved_by = "approved", principal
            else:
                if row.status != "approved":
                    raise rules.QuoteError("Cần duyệt lời nhắc trước khi gửi.")
                if step == "email":
                    _mail(ws, quote.email, f"Nhắc thanh toán {rules.code(quote)}", row.text, principal)
                row.status, row.sent_at = "sent", rules.datetime.now(rules.timezone.utc)
    except rules.QuoteError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    _audit(ws, f"debt_reminder.{step}", {"reminderId": row.id, "principal": principal})
    return {"ok": True, "reminder": rules.reminder_row(db, row)}


_SEEN = {"approved", "sent", "paid"}


@router.get("/v1/public/customer-quotes/{quote_id}")
def public_quote(quote_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """What the customer sees. The link is long and random, and works only after the quote was approved."""
    row = db.get(CustomerQuote, quote_id[:40])
    if row is None or row.status not in _SEEN:
        raise HTTPException(status_code=404, detail="Không tìm thấy báo giá này.")
    return rules.public(db, row)


@router.get("/v1/public/customer-quotes/{quote_id}/pdf")
def public_quote_pdf(quote_id: str, db: Session = Depends(get_db)) -> Response:
    row = db.get(CustomerQuote, quote_id[:40])
    if row is None or row.status not in _SEEN:
        raise HTTPException(status_code=404, detail="Không tìm thấy báo giá này.")
    return Response(
        rules.pdf(db, row), media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{rules.code(row)}.pdf"', "Cache-Control": "no-store", "X-Robots-Tag": "noindex"},
    )
