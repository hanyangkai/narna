"""The income and expense book of a business: what came in, what went out, and what is left.

Entries come from a person, from a sentence in chat, or from a payment recorded on a quote. An entry
is never erased: removing one marks it, so the numbers can always be explained.
"""

from __future__ import annotations

import io
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import BigInteger, DateTime, Integer, String, UniqueConstraint, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from .customer_quotes import QuoteError, _amount, _line, money, today
from .database import Base
from .mail import site_url

MAX_ENTRIES = 50_000
SHOWN = 500

# Money the owner puts in or takes out, and loans, move the balance but are not what the business earned or spent.
CATEGORIES: dict[str, dict[str, str]] = {
    "in": {"sales": "Bán hàng", "other_in": "Thu khác", "owner_in": "Chủ bỏ thêm vốn", "loan_in": "Tiền vay"},
    "out": {
        "goods": "Nhập hàng", "payroll": "Lương", "rent": "Mặt bằng", "utilities": "Điện, nước, internet", "ads": "Quảng cáo",
        "shipping": "Vận chuyển", "fees": "Phí sàn, phí ngân hàng", "tax": "Thuế", "equipment": "Máy móc, dụng cụ", "other_out": "Chi khác",
        "owner_out": "Chủ rút dùng riêng", "loan_out": "Trả nợ vay",
    },
}
NOT_BUSINESS = {"owner_in", "loan_in", "owner_out", "loan_out"}


class CashEntry(Base):
    __tablename__ = "cash_entries"
    __table_args__ = (UniqueConstraint("org_id", "request_id", name="uq_cash_entry_request"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(3))  # in | out
    amount: Mapped[int] = mapped_column(BigInteger)
    category: Mapped[str] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(String(300), default="")
    method: Mapped[str] = mapped_column(String(4), default="")  # cash | bank | empty when nobody said
    happened_on: Mapped[str] = mapped_column(String(10), index=True)  # YYYY-MM-DD in Vietnam
    source: Mapped[str] = mapped_column(String(8), default="person")  # person | chat | quote
    quote_id: Mapped[str] = mapped_column(String(40), default="", index=True)
    # The same press sent twice carries the same id, and is written once.
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    removed_by: Mapped[str] = mapped_column(String(64), default="")
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


def _day(value: Any) -> str:
    try:
        when = date.fromisoformat(str(value)) if value else today()
    except ValueError:
        raise QuoteError("Ngày chưa đúng.") from None
    if when > today():
        raise QuoteError("Sổ chỉ ghi tiền đã thu hoặc đã chi, nên ngày không được ở tương lai.")
    if when.year < 2000:
        raise QuoteError("Ngày chưa đúng.")
    return when.isoformat()


def month_of(value: Any) -> str:
    text = str(value or "") or today().isoformat()[:7]
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", text):
        raise QuoteError("Tháng chưa đúng.")
    return text


def before(month: str) -> str:
    return (date.fromisoformat(f"{month}-01") - timedelta(days=1)).isoformat()[:7]


def _live(db: Session, org_id: int, month: str = ""):
    rows = db.query(CashEntry).filter(CashEntry.org_id == org_id, CashEntry.removed_at.is_(None))
    return rows.filter(CashEntry.happened_on >= f"{month}-01", CashEntry.happened_on <= f"{month}-31") if month else rows


def public(row: CashEntry) -> dict[str, Any]:
    return {
        "id": row.id, "kind": row.kind, "amount": row.amount, "category": row.category, "note": row.note, "method": row.method,
        "date": row.happened_on, "source": row.source, "createdBy": row.created_by,
    }


def add(db: Session, org_id: int, body: dict[str, Any], by: str, *, source: str = "person") -> CashEntry:
    kind = str(body.get("kind") or "")
    if kind not in CATEGORIES:
        raise QuoteError("Cần chọn thu hoặc chi.")
    category = str(body.get("category") or f"other_{kind}")
    if category not in CATEGORIES[kind]:
        raise QuoteError("Nhóm thu chi chưa đúng.")
    amount = _amount(body.get("amount"), "Số tiền")
    if amount <= 0:
        raise QuoteError("Số tiền phải lớn hơn 0.")
    method = str(body.get("method") or "")
    row = CashEntry(
        org_id=org_id, kind=kind, amount=amount, category=category, note=_line(body.get("note"), 300), method=method if method in {"cash", "bank"} else "",
        happened_on=_day(body.get("date")), source=source, quote_id="", request_id=_line(body.get("requestId"), 64) or None, created_by=by, removed_by="",
    )
    if row.request_id and (same := _by_request(db, org_id, row.request_id)):
        return same
    if db.query(CashEntry).filter(CashEntry.org_id == org_id).count() >= MAX_ENTRIES:
        raise QuoteError(f"Sổ đã có {MAX_ENTRIES} khoản.")
    db.add(row)
    try:
        db.commit()
    except IntegrityError:  # the same press arrived twice at the same moment
        db.rollback()
        same = _by_request(db, org_id, _line(body.get("requestId"), 64))
        if same is None:
            raise
        return same
    return row


def _by_request(db: Session, org_id: int, request_id: str) -> CashEntry | None:
    return db.query(CashEntry).filter(CashEntry.org_id == org_id, CashEntry.request_id == request_id).first()


def remove(db: Session, row: CashEntry, by: str) -> None:
    if row.quote_id:
        raise QuoteError("Khoản này đến từ báo giá. Hãy xóa ghi nhận tiền ở báo giá đó.")
    if row.removed_at is None:
        row.removed_by, row.removed_at = by, datetime.now(timezone.utc)


def from_quote(db: Session, org_id: int, quote_id: str, amount: int, note: str, by: str) -> None:
    """Joins the transaction that records the payment, so that the quote and the book never disagree."""
    db.add(CashEntry(
        org_id=org_id, kind="in", amount=amount, category="sales", note=_line(note, 300), method="", happened_on=today().isoformat(),
        source="quote", quote_id=quote_id, request_id=None, created_by=by, removed_by="",
    ))


def undo_quote(db: Session, org_id: int, quote_id: str, by: str) -> None:
    for row in _live(db, org_id).filter(CashEntry.quote_id == quote_id).all():
        row.removed_by, row.removed_at = by, datetime.now(timezone.utc)


def summary(db: Session, org_id: int, month: str) -> dict[str, Any]:
    rows = _live(db, org_id, month).with_entities(CashEntry.kind, CashEntry.category, func.sum(CashEntry.amount), func.count()).group_by(CashEntry.kind, CashEntry.category).all()
    groups = sorted(({"kind": kind, "category": category, "amount": int(total), "count": count} for kind, category, total, count in rows), key=lambda g: -g["amount"])

    def total(kind: str, business: bool = False) -> int:
        return sum(g["amount"] for g in groups if g["kind"] == kind and not (business and g["category"] in NOT_BUSINESS))

    return {
        "month": month, "in": total("in"), "out": total("out"), "left": total("in") - total("out"),
        "businessIn": total("in", True), "businessOut": total("out", True), "groups": groups, "count": sum(g["count"] for g in groups),
    }


def entries(db: Session, org_id: int, month: str, only: str = ""):
    rows = _live(db, org_id, month)
    return (rows.filter(CashEntry.created_by == only) if only else rows).order_by(CashEntry.happened_on.desc(), CashEntry.id.desc())


def sheet(db: Session, org_id: int, month: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    book = Workbook()
    page = book.active
    page.title = f"Thu chi {month}"
    page.append(["Ngày", "Thu", "Chi", "Nhóm", "Nội dung", "Hình thức"])
    rows = entries(db, org_id, month).all()[::-1]
    for row in rows:
        page.append([
            date.fromisoformat(row.happened_on), row.amount if row.kind == "in" else None, row.amount if row.kind == "out" else None,
            CATEGORIES[row.kind][row.category], None, {"cash": "Tiền mặt", "bank": "Chuyển khoản"}.get(row.method),
        ])
        line = page.max_row
        note = page.cell(line, 5, row.note)
        note.data_type = "s"  # a note that starts with = is text, never a formula
        page.cell(line, 1).number_format = "dd/mm/yyyy"
    last = page.max_row
    page.append(["Tổng", f"=SUM(B2:B{last})" if rows else 0, f"=SUM(C2:C{last})" if rows else 0])
    page.append(["Còn lại", f"=B{last + 1}-C{last + 1}"])
    for cells in page.iter_rows(min_row=2, min_col=2, max_col=3):
        for cell in cells:
            cell.number_format = "#,##0"
    for cell in (*page[1], *page[last + 1], *page[last + 2]):
        cell.font = Font(bold=True)
    for column, width in zip("ABCDEF", (13, 16, 16, 24, 48, 15), strict=True):
        page.column_dimensions[column].width = width
    page.freeze_panes = "A2"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def run_tool(db: Session, org_id: int, workspace: Path, tool: str, args: dict[str, Any]) -> dict[str, Any]:
    """The chat writes down what a person said happened. Totals go only to those who run the business."""
    from uap.chat_access import is_person
    from uap.org_members import MemberStore

    where, who = f"{site_url()}/money?tab=book", str(args.get("principal") or "")
    members = MemberStore(workspace)
    decides = is_person(who) and members.can(who, "approval.decide")
    if not is_person(who) or not members.can(who, "workspace.write"):
        return {"ok": False, "error": "Only a signed-in person of this business can use the cash book.", "openAt": where}
    try:
        if tool == "cash_entry_add":
            body = {"kind": args.get("kind"), "amount": args.get("amount"), "category": args.get("category"), "note": args.get("note"), "date": args.get("date"), "method": args.get("method")}
            day = _day(body["date"])
            row = add(db, org_id, body, who, source="chat")
            twins = _live(db, org_id).filter(CashEntry.kind == row.kind, CashEntry.amount == row.amount, CashEntry.happened_on == day, CashEntry.id != row.id)
            twins = twins if decides else twins.filter(CashEntry.created_by == who)
            return {
                "ok": True, "saved": {"kind": row.kind, "amount": money(row.amount), "category": CATEGORIES[row.kind][row.category], "date": row.happened_on, "note": row.note},
                "sameAmountSameDay": twins.count(), "openAt": where,
                "note": "It is in the book now, called sổ thu chi in Vietnamese. Say what was saved in one line, with no total, profit or difference of your own. Ask nothing more. If sameAmountSameDay is above 0, say that it may be written twice and that one can be removed at openAt.",
            }
        if tool == "cash_book_read":
            if not decides:
                return {"ok": False, "error": "Only the owner or an admin can see the totals of the business.", "openAt": where}
            month = month_of(args.get("month"))
            now, past = summary(db, org_id, month), summary(db, org_id, before(month))

            def told(data: dict[str, Any]) -> dict[str, Any]:
                return {
                    "month": data["month"], "entries": data["count"], "moneyIn": money(data["in"]), "moneyOut": money(data["out"]), "left": money(data["left"]),
                    "businessIn": money(data["businessIn"]), "businessOut": money(data["businessOut"]),
                    "groups": [{"kind": g["kind"], "name": CATEGORIES[g["kind"]][g["category"]], "amount": money(g["amount"])} for g in data["groups"]],
                }

            rows = entries(db, org_id, month).limit(60).all()
            return {
                "ok": True, "openAt": where, "thisMonth": told(now), "monthBefore": told(past),
                "latest": [{"date": r.happened_on, "kind": r.kind, "amount": money(r.amount), "name": CATEGORIES[r.kind][r.category], "note": r.note} for r in rows],
                "note": "Money in minus money out is cash, not profit: stock not sold yet and unpaid bills are not in it. The book holds only what was written down. Orders of the shop are not added by themselves. An empty month means nothing was written, not zero income.",
            }
    except QuoteError as exc:
        db.rollback()
        return {"ok": False, "error": str(exc)}
    return {"ok": False, "error": f"unknown tool: {tool}"}
