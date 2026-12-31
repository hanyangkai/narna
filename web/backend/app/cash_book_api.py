"""The income and expense book. The owner and admins see all of it; others see what they wrote."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from . import cash_book as book
from .agent_os_api import _audit, _can_decide
from .auth import get_org_optional
from .customer_quote_api import _in
from .customer_quotes import CustomerQuote, QuoteError, days_overdue, today
from .database import get_db
from .models import Organization

router = APIRouter()


def _month(value: str) -> str:
    try:
        return book.month_of(value)
    except QuoteError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/v1/cash-book")
def read_book(request: Request, month: str = "", org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    resolved, _ws, principal = _in(request, org, db, "workspace.read")
    month, decides = _month(month), _can_decide(request)
    rows = book.entries(db, resolved.id, month, "" if decides else principal)
    return {
        "ok": True, "month": month, "canSeeAll": decides, "total": rows.count(), "entries": [book.public(row) for row in rows.limit(book.SHOWN)],
        "summary": book.summary(db, resolved.id, month) if decides else None,
        "before": book.summary(db, resolved.id, book.before(month)) if decides else None,
    }


@router.post("/v1/cash-book")
def add_entry(body: dict[str, Any], request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    resolved, _ws, principal = _in(request, org, db, "workspace.write")
    try:
        return {"ok": True, "entry": book.public(book.add(db, resolved.id, body, principal))}
    except QuoteError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/v1/cash-book/{entry_id}")
def remove_entry(entry_id: int, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    resolved, ws, principal = _in(request, org, db, "workspace.write")
    row = db.get(book.CashEntry, entry_id)
    if row is None or row.org_id != resolved.id or not (_can_decide(request) or row.created_by == principal):
        raise HTTPException(status_code=404, detail="Không tìm thấy khoản này.")
    try:
        book.remove(db, row, principal)
    except QuoteError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    _audit(ws, "cash_entry.removed", {"entryId": row.id, "principal": principal})
    return {"ok": True}


@router.get("/v1/cash-book/export")
def export_book(request: Request, month: str = "", org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> Response:
    resolved, _ws, _principal = _in(request, org, db, "approval.decide")
    month = _month(month)
    return Response(
        book.sheet(db, resolved.id, month), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="thu-chi-{month}.xlsx"', "Cache-Control": "no-store"},
    )


@router.get("/v1/business-today")
def business_today(request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    """The few numbers on the first screen. The money is only for those who may see the totals."""
    resolved, _ws, _principal = _in(request, org, db, "workspace.read")
    money = None
    if _can_decide(request):
        day = today().isoformat()
        month = book.summary(db, resolved.id, day[:7])
        rows = book.entries(db, resolved.id, day[:7]).filter(book.CashEntry.happened_on == day).all()
        money = {
            "in": sum(row.amount for row in rows if row.kind == "in"), "out": sum(row.amount for row in rows if row.kind == "out"),
            "monthLeft": month["left"], "monthCount": month["count"],
        }
    owing = db.query(CustomerQuote).filter(CustomerQuote.org_id == resolved.id, CustomerQuote.status == "sent").all()
    return {
        "ok": True, "money": money, "owed": sum(row.total - row.paid for row in owing),
        "overdue": sum(row.total - row.paid for row in owing if days_overdue(row)),
    }
