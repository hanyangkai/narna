"""Rules for customer quotes and debt reminders. The API and the chat tools both use these."""

from __future__ import annotations

import json
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from uap.text_fold import fold
from uap.vietqr import BANKS, payload

from .customer_quote_models import CustomerQuote, DebtReminder, ReceivingAccount
from .mail import site_url
from .models import Organization

VN = timezone(timedelta(hours=7))
MAX_ITEMS = 200
MAX_QUOTES = 5000
MAX_MONEY = 10**12
# Do not press the same customer every day.
DAYS_BETWEEN_REMINDERS = 3


class QuoteError(ValueError):
    """A reason the person can act on. The text is shown as it is."""


def today() -> date:
    return datetime.now(VN).date()


def money(value: int) -> str:
    return f"{int(value):,}".replace(",", ".") + "đ"


def _line(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _amount(value: Any, what: str) -> int:
    if isinstance(value, str):
        text = re.sub(r"(?i)\s*(đ|₫|vnđ|vnd)$", "", value.strip())
        value = re.sub(r"[.,\s]", "", text) if re.fullmatch(r"\d{1,3}([.,\s]\d{3})+", text) else text
    try:
        number = round(float(value))
    except (TypeError, ValueError, OverflowError):
        raise QuoteError(f"{what} phải là số tiền.") from None
    if not 0 <= number <= MAX_MONEY:
        raise QuoteError(f"{what} không hợp lệ.")
    return number


def _items(raw: Any) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in (raw if isinstance(raw, list) else [])[: MAX_ITEMS + 1]:
        if not isinstance(item, dict) or not _line(item.get("name"), 200):
            continue
        try:
            quantity = float(str(item.get("quantity") if item.get("quantity") not in (None, "") else 1).replace(",", "."))
        except ValueError:
            raise QuoteError("Số lượng phải là số.") from None
        if not 0 < quantity <= 1_000_000:
            raise QuoteError("Số lượng phải lớn hơn 0.")
        price = item.get("unitPrice")
        rows.append(
            {
                "name": _line(item.get("name"), 200),
                "unit": _line(item.get("unit"), 20),
                "quantity": int(quantity) if quantity == int(quantity) else quantity,
                "unitPrice": None if price in (None, "") else _amount(price, "Đơn giá"),
            }
        )
    if not rows:
        raise QuoteError("Báo giá cần ít nhất một dòng hàng.")
    if len(rows) > MAX_ITEMS:
        raise QuoteError(f"Một báo giá có tối đa {MAX_ITEMS} dòng.")
    return rows


def items_of(row: CustomerQuote) -> list[dict[str, Any]]:
    return json.loads(row.items_json or "[]")


def sums(row: CustomerQuote) -> dict[str, int]:
    goods = sum(round(item["quantity"] * (item["unitPrice"] or 0)) for item in items_of(row))
    before_tax = max(0, goods - int(row.discount or 0))
    vat = round(before_tax * float(row.vat_percent or 0) / 100)
    return {"goods": goods, "vat": vat, "total": before_tax + vat}


def code(row: CustomerQuote) -> str:
    return f"BG{row.number:04d}"


def days_overdue(row: CustomerQuote, on: date | None = None) -> int:
    if row.status != "sent" or not row.due_on or row.paid >= row.total:
        return 0
    return max(0, ((on or today()) - date.fromisoformat(row.due_on)).days)


def link(row: CustomerQuote) -> str:
    return f"{site_url()}/bao-gia/{row.id}"


def account_of(db: Session, org_id: int) -> ReceivingAccount | None:
    return db.get(ReceivingAccount, org_id)


def seller_of(db: Session, org_id: int) -> str:
    account, org = account_of(db, org_id), db.get(Organization, org_id)
    return (account.seller if account else "") or (org.name if org else "") or ""


def qr_for(db: Session, row: CustomerQuote) -> str | None:
    """The code for what is still owed, or None when nothing is owed or no bank account is saved."""
    account, owed = account_of(db, row.org_id), row.total - row.paid
    if not account or owed <= 0 or row.status == "cancelled":
        return None
    try:
        return payload(account.bank, account.account_no, owed, code(row))
    except ValueError:
        return None


def public(db: Session, row: CustomerQuote) -> dict[str, Any]:
    account = account_of(db, row.org_id)
    return {
        "code": code(row), "title": row.title, "customer": row.customer, "items": items_of(row), "discount": row.discount,
        "vatPercent": row.vat_percent, **sums(row), "paid": row.paid, "owed": max(0, row.total - row.paid), "note": row.note,
        "dueOn": row.due_on, "createdOn": row.created_at.astimezone(VN).date().isoformat() if row.created_at.tzinfo else (row.created_at + timedelta(hours=7)).date().isoformat(),
        "status": row.status, "seller": seller_of(db, row.org_id),
        "sellerPhone": account.phone if account else "", "sellerAddress": account.address if account else "", "sellerTaxCode": account.tax_code if account else "",
        "bank": {"name": BANKS.get(account.bank, ""), "accountNo": account.account_no, "accountName": account.account_name} if account and account.bank else None,
        "qr": qr_for(db, row),
    }


def private(db: Session, row: CustomerQuote) -> dict[str, Any]:
    return {**public(db, row), "id": row.id, "phone": row.phone, "email": row.email, "url": link(row), "overdueDays": days_overdue(row),
            "missingPrice": any(item["unitPrice"] is None for item in items_of(row)), "message": message(db, row)}


def message(db: Session, row: CustomerQuote) -> str:
    due = f", hạn {_day(row.due_on)}" if row.due_on else ""
    return f"{seller_of(db, row.org_id)} gửi {row.customer} báo giá {code(row)}, tổng {money(row.total)}{due}. Xem và thanh toán tại: {link(row)}"


def _day(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d/%m/%Y") if iso else ""


def _known_prices(db: Session, org_id: int) -> dict[str, dict[str, Any]]:
    from .shop.knowledge import load_knowledge
    from .shop.models import Shop

    found: dict[str, dict[str, Any]] = {}
    for shop in db.query(Shop).filter(Shop.org_id == org_id).all():
        for product in load_knowledge(db, shop.id).get("products") or []:
            if product.get("price"):
                for name in [product.get("name"), *(product.get("aliases") or [])]:
                    found.setdefault(" ".join(fold(str(name or "")).split()), product)
    return found


def apply(db: Session, row: CustomerQuote, body: dict[str, Any]) -> None:
    """Write the fields a person gave. A quote that customers can see does not change."""
    if row.status in {"sent", "paid", "cancelled"}:
        raise QuoteError("Báo giá đã gửi nên không sửa được. Hãy hủy và lập báo giá mới.")
    if "customer" in body:
        row.customer = _line(body["customer"], 160)
    if not row.customer:
        raise QuoteError("Cần tên khách.")
    for field, name, limit in (("title", "title", 160), ("phone", "phone", 32), ("email", "email", 160)):
        if name in body:
            setattr(row, field, _line(body[name], limit))
    if row.email and not re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+", row.email):
        raise QuoteError("Email của khách chưa đúng.")
    if "note" in body:
        row.note = str(body["note"] or "").strip()[:4000]
    if "items" in body:
        items, known = _items(body["items"]), None
        for item in items:
            if item["unitPrice"] is None:
                known = _known_prices(db, row.org_id) if known is None else known
                product = known.get(" ".join(fold(item["name"]).split()))
                if product:
                    item["unitPrice"], item["unit"] = int(product["price"]), item["unit"] or _line(product.get("unit"), 20)
        row.items_json = json.dumps(items, ensure_ascii=False)
    if "discount" in body:
        row.discount = _amount(body["discount"] or 0, "Giảm giá")
    if "vatPercent" in body:
        try:
            vat = None if body["vatPercent"] in (None, "") else float(str(body["vatPercent"]).replace(",", ".").rstrip("% "))
        except ValueError:
            raise QuoteError("Thuế VAT phải là số phần trăm.") from None
        if vat is not None and not 0 <= vat <= 100:
            raise QuoteError("Thuế VAT phải từ 0 đến 100%.")
        row.vat_percent = vat
    if "dueOn" in body:
        try:
            row.due_on = date.fromisoformat(str(body["dueOn"])).isoformat() if body["dueOn"] else ""
        except ValueError:
            raise QuoteError("Hạn thanh toán phải là một ngày.") from None
    row.total = sums(row)["total"]
    if row.total > MAX_MONEY:
        raise QuoteError("Tổng tiền quá lớn.")
    # What was approved is no longer what the quote says.
    row.status, row.approved_by = "draft", ""


def create(db: Session, org_id: int, body: dict[str, Any], by: str) -> CustomerQuote:
    if db.query(CustomerQuote).filter(CustomerQuote.org_id == org_id).count() >= MAX_QUOTES:
        raise QuoteError(f"Tài khoản đã có {MAX_QUOTES} báo giá.")
    for _attempt in range(5):
        last = db.query(func.max(CustomerQuote.number)).filter(CustomerQuote.org_id == org_id).scalar() or 0
        row = CustomerQuote(
            id=secrets.token_urlsafe(18), org_id=org_id, number=last + 1, title="", customer="", phone="", email="", note="",
            items_json="[]", discount=0, due_on="", status="draft", paid=0, created_by=by, approved_by="",
        )
        apply(db, row, {"items": [], **body})
        db.add(row)
        try:
            db.commit()
            return row
        except IntegrityError:  # two people made one at the same moment
            db.rollback()
    raise QuoteError("Chưa lưu được báo giá, bạn thử lại nhé.")


def approve(db: Session, row: CustomerQuote, by: str) -> None:
    if row.status != "draft":
        raise QuoteError("Báo giá này đã duyệt rồi.")
    if any(item["unitPrice"] is None for item in items_of(row)):
        raise QuoteError("Còn dòng chưa có đơn giá.")
    if row.total <= 0:
        raise QuoteError("Tổng tiền phải lớn hơn 0.")
    row.status, row.approved_by = "approved", by


def mark_sent(row: CustomerQuote) -> None:
    if row.status not in {"approved", "sent"}:
        raise QuoteError("Cần duyệt báo giá trước khi gửi.")
    row.status, row.sent_at = "sent", row.sent_at or datetime.now(timezone.utc)


def record_payment(row: CustomerQuote, amount: Any) -> int:
    """amount is what came in now. The whole rest when it is empty."""
    if row.status not in {"sent", "approved", "paid"}:
        raise QuoteError("Báo giá chưa duyệt hoặc đã hủy nên chưa ghi tiền được.")
    owed = row.total - row.paid
    came = owed if amount in (None, "") else _amount(amount, "Số tiền nhận")
    if not 0 < came <= owed:
        raise QuoteError(f"Số tiền nhận phải từ 1đ đến {money(owed)}." if owed > 0 else "Báo giá này đã thu đủ.")
    row.paid += came
    row.status = "paid" if row.paid >= row.total else "sent"
    row.sent_at = row.sent_at or datetime.now(timezone.utc)
    row.paid_at = datetime.now(timezone.utc)
    return came


def undo_payment(row: CustomerQuote) -> None:
    if not row.paid:
        raise QuoteError("Báo giá này chưa ghi khoản nào.")
    row.paid, row.paid_at, row.status = 0, None, "sent"


def pdf(db: Session, row: CustomerQuote) -> bytes:
    from uap.pdf_maker import pdf as make

    data = public(db, row)

    def cell(value: Any) -> str:
        return str(value or "").replace("|", "/")

    lines = [f"**{data['seller']}**"]
    lines += [part for part in (data["sellerAddress"], f"Điện thoại: {data['sellerPhone']}" if data["sellerPhone"] else "", f"Mã số thuế: {data['sellerTaxCode']}" if data["sellerTaxCode"] else "") if part]
    lines += [f"# Báo giá {data['code']}", f"Ngày lập: {_day(data['createdOn'])}", f"Khách hàng: **{data['customer']}**"]
    lines += [f"Nội dung: {data['title']}"] if data["title"] else []
    lines += [f"Hạn thanh toán: {_day(data['dueOn'])}"] if data["dueOn"] else []
    table = ["| STT | Tên hàng | ĐVT | SL | Đơn giá | Thành tiền |", "|---|---|---|---|---|---|"]
    for number, item in enumerate(data["items"], start=1):
        price = item["unitPrice"] or 0
        table.append(f"| {number} | {cell(item['name'])} | {cell(item['unit'])} | {str(item['quantity']).replace('.', ',')} | {money(price)} | {money(round(item['quantity'] * price))} |")
    if data["discount"]:
        table.append(f"| | Giảm giá | | | | -{money(data['discount'])} |")
    if data["vatPercent"] is not None:
        table.append(f"| | VAT {str(data['vatPercent']).removesuffix('.0').replace('.', ',')}% | | | | {money(data['vat'])} |")
    table.append(f"| | Tổng cộng | | | | {money(data['total'])} |")
    text = "\n\n".join(lines) + "\n\n" + "\n".join(table) + "\n\n" + (data["note"] + "\n\n" if data["note"] else "")
    if data["paid"]:
        text += f"Đã thanh toán: {money(data['paid'])}. Còn lại: **{money(data['owed'])}**\n\n"
    picture = None
    if data["bank"] and data["qr"]:
        import io

        import segno

        text += f"## Thanh toán\n\n{data['bank']['name']}, số tài khoản **{data['bank']['accountNo']}**, chủ tài khoản {data['bank']['accountName']}. Nội dung chuyển khoản: **{data['code']}**\n"
        buffer = io.BytesIO()
        segno.make(data["qr"], error="m").save(buffer, kind="png", scale=8, border=3)
        picture = buffer.getvalue()
    return make(f"Báo giá {data['code']}", text, picture=picture)


# --- Debt reminders ------------------------------------------------------------------------------


def reminder_text(db: Session, row: CustomerQuote, days: int) -> str:
    owed, seller = money(row.total - row.paid), seller_of(db, row.org_id)
    if days <= 7:
        start = f"Chào {row.customer}, {seller} xin nhắc nhẹ: khoản {owed} của báo giá {code(row)} đến hạn ngày {_day(row.due_on)}."
        end = "Nếu mình đã chuyển rồi thì bỏ qua tin này giúp bên em nhé."
    elif days <= 30:
        start = f"Chào {row.customer}, khoản {owed} của báo giá {code(row)} đã quá hạn {days} ngày (hạn {_day(row.due_on)})."
        end = "Mong mình thu xếp thanh toán trong tuần này. Nếu cần chia đợt, mình nhắn lại để hai bên cùng tính."
    else:
        start = f"Kính gửi {row.customer}, khoản {owed} của báo giá {code(row)} đã quá hạn {days} ngày (hạn {_day(row.due_on)}) và {seller} chưa nhận được thanh toán."
        end = "Đề nghị quý khách thanh toán hoặc báo ngày thanh toán cụ thể trong 3 ngày tới."
    return f"{start} {end}\nXem lại và quét mã tại: {link(row)}"


def draft_reminders(db: Session, org_id: int, *, now: datetime | None = None) -> list[DebtReminder]:
    """One draft for each overdue quote that has no open draft and was not reminded in the last days."""
    now = now or datetime.now(timezone.utc)
    made = []
    for row in db.query(CustomerQuote).filter(CustomerQuote.org_id == org_id, CustomerQuote.status == "sent").all():
        days = days_overdue(row, now.astimezone(VN).date())
        if not days:
            continue
        past = db.query(DebtReminder).filter(DebtReminder.quote_id == row.id).order_by(DebtReminder.id.desc()).first()
        if past and past.status in {"draft", "approved"}:
            if past.status == "draft" and past.days != days and past.text == reminder_text(db, row, past.days):
                past.days, past.text = days, reminder_text(db, row, days)
            continue
        if past:
            when = past.sent_at or past.created_at
            when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
            if now - when < timedelta(days=DAYS_BETWEEN_REMINDERS):
                continue
        reminder = DebtReminder(org_id=org_id, quote_id=row.id, text=reminder_text(db, row, days), days=days, status="draft", approved_by="")
        db.add(reminder)
        made.append(reminder)
    db.commit()
    return made


def reminder_row(db: Session, reminder: DebtReminder) -> dict[str, Any]:
    row = db.get(CustomerQuote, reminder.quote_id)
    return {
        "id": reminder.id, "quoteId": reminder.quote_id, "code": code(row), "customer": row.customer, "phone": row.phone, "email": row.email,
        "owed": max(0, row.total - row.paid), "days": reminder.days, "text": reminder.text, "status": reminder.status,
    }


def check_reminder(db: Session, reminder: DebtReminder) -> CustomerQuote:
    row = db.get(CustomerQuote, reminder.quote_id)
    if row is None or row.status != "sent" or row.paid >= row.total:
        raise QuoteError("Khách đã trả đủ hoặc báo giá đã hủy, không cần nhắc nữa.")
    return row


# --- Chat tools ----------------------------------------------------------------------------------


def run_tool(db: Session, org_id: int, tool: str, args: dict[str, Any]) -> dict[str, Any]:
    """The chat only drafts and reads. Approving, sending and recording money stay with a person."""
    where = f"{site_url()}/money"
    try:
        if tool == "customer_quote_draft":
            body = {k: args[k] for k in ("title", "customer", "phone", "email", "note", "discount") if args.get(k) not in (None, "")}
            items = args.get("items")
            items = json.loads(items) if isinstance(items, str) else items
            body["items"] = [
                {**item, "unitPrice": item.get("unitPrice", item.get("unit_price", item.get("price"))), "quantity": item.get("quantity", item.get("qty"))}
                for item in items or [] if isinstance(item, dict)
            ]
            if args.get("vat_percent") not in (None, ""):
                body["vatPercent"] = args["vat_percent"]
            if args.get("due_on"):
                body["dueOn"] = args["due_on"]
            row = create(db, org_id, body, "agent")
            data = private(db, row)
            return {
                "ok": True, "code": data["code"], "customer": data["customer"], "total": money(data["total"]), "items": data["items"], "status": "draft", "openAt": where,
                "missingPrice": [item["name"] for item in data["items"] if item["unitPrice"] is None],
                "hasBankAccount": bool(data["bank"]),
                "note": "This is a draft. The owner opens it at openAt to check, approve and send it. If missingPrice is not empty, ask for those prices. If hasBankAccount is false, say that the payment code needs a bank account, set on the same page.",
            }
        if tool == "customer_quote_list":
            rows = db.query(CustomerQuote).filter(CustomerQuote.org_id == org_id).order_by(CustomerQuote.number.desc()).all()
            if str(args.get("filter") or "").lower() in {"unpaid", "debt", "overdue"}:
                rows = [row for row in rows if row.status == "sent" and (args["filter"] != "overdue" or days_overdue(row))]
            owed = sum(row.total - row.paid for row in rows if row.status == "sent")
            return {
                "ok": True, "openAt": where, "count": len(rows), "totalOwed": money(owed),
                "quotes": [
                    {"code": code(row), "customer": row.customer, "total": money(row.total), "owed": money(max(0, row.total - row.paid)) if row.status == "sent" else "", "status": row.status, "dueOn": row.due_on, "overdueDays": days_overdue(row)}
                    for row in rows[:50]
                ],
            }
        if tool == "debt_reminder_draft":
            draft_reminders(db, org_id)
            waiting = db.query(DebtReminder).filter(DebtReminder.org_id == org_id, DebtReminder.status == "draft").all()
            return {"ok": True, "openAt": where, "drafts": [reminder_row(db, item) for item in waiting[:30]], "note": "Nothing was sent. The owner approves each reminder at openAt."}
    except (QuoteError, json.JSONDecodeError) as exc:
        db.rollback()
        return {"ok": False, "error": str(exc)}
    return {"ok": False, "error": f"unknown tool: {tool}"}
