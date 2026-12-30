"""CRM + business dashboard HTTP API (mounted under /v1/shop by `install_shop`)."""

from __future__ import annotations

import base64
import binascii
import json
import logging
import time
from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..access import get_shop_org, member_from_request
from ...database import get_db
from ...models import Organization
from .. import config, deletion
from ..models import Shop, ShopConversation, ShopOrder
from ..plans import aware
from . import customers as cust
from . import autofollow, export, followup_log, followups, mock_data, privacy
from .dashboard import build_dashboard, resolve_range
from .identity import merge_customers, sync_shop
from .models import CrmCustomer, CrmNote, CrmOrderExt, CrmReminder
from .records import (PAYMENT_STATUSES, SHIPPING_STATUSES, active_tz, norm_payment_method, norm_payment_status,
                      norm_shipping_status, use_shop_timezone)

router = APIRouter(prefix="/v1/shop", tags=["shop-crm"])
logger = logging.getLogger("nana-shop")

MAX_BATCH = 20
BATCH_PAUSE_S = 0.5  # between two messages of one batch

FromQ = Query(None, alias="from", description="YYYY-MM-DD (Vietnam time), inclusive")
ToQ = Query(None, alias="to", description="YYYY-MM-DD (Vietnam time), inclusive")


def _shop(db: Session, org: Organization, shop_id: int) -> Shop:
    shop = db.get(Shop, shop_id)
    if shop is None or shop.org_id != org.id:
        raise HTTPException(status_code=404, detail="shop not found")
    use_shop_timezone(shop)
    return shop


def _customer(db: Session, shop: Shop, cid: int) -> CrmCustomer:
    c = db.get(CrmCustomer, cid)
    if c is None or c.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="customer not found")
    return c


def _local_aware(dt: datetime) -> datetime:
    """Naive client datetimes are Vietnam local time. Stored as UTC (SQLite keeps no tz)."""
    return (dt.replace(tzinfo=active_tz()) if dt.tzinfo is None else dt).astimezone(timezone.utc)


def _range(start: date | None, end: date | None) -> tuple[date, date]:
    try:
        return resolve_range(start, end)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


# --------------------------------------------------------------------------- import from Excel or CSV
@router.post("/shops/{shop_id}/import/{step}")
def import_sheet(shop_id: int, step: str, body: dict[str, Any], org: Organization = Depends(get_shop_org),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    """step `preview` saves nothing. The file comes again with step `run`, so the server never keeps it."""
    from .. import sheet_import

    shop = _shop(db, org, shop_id)
    if step not in {"preview", "run"}:
        raise HTTPException(status_code=404, detail="not found")
    try:
        content = str(body.get("content") or "")
        if len(content) > sheet_import.MAX_BYTES * 1.4:
            raise sheet_import.ImportProblem("File lớn hơn 5 MB. Hãy tách thành nhiều file.")
        data = base64.b64decode(content, validate=True)
        do = sheet_import.run if step == "run" else sheet_import.preview
        return do(db, shop.id, str(body.get("kind") or ""), str(body.get("filename") or ""), data, body.get("mapping"))
    except sheet_import.ImportProblem as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except binascii.Error as exc:
        raise HTTPException(status_code=400, detail="Chưa nhận đủ file, bạn chọn lại file nhé.") from exc


# --------------------------------------------------------------------------- dashboard
@router.get("/shops/{shop_id}/dashboard")
def dashboard(shop_id: int, start: date | None = FromQ, end: date | None = ToQ,
              granularity: str = Query("day", pattern="^(day|week|month)$"),
              org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    s, e = _range(start, end)
    return build_dashboard(db, shop, s, e, granularity)


# --------------------------------------------------------------------------- customers
@router.get("/shops/{shop_id}/crm/customers")
def list_customers(shop_id: int, segment: str = Query("", pattern="^(|new|returning|vip|unpaid|inactive|lead)$"),
                   tag: str = "", q: str = "", sort: str = Query("ltv", pattern="^(ltv|orders|recent|name)$"),
                   limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                   vip_min: int = Query(cust.DEFAULT_VIP_MIN, ge=0), inactive_days: int = Query(cust.DEFAULT_INACTIVE_DAYS, ge=1, le=3650),
                   org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return cust.list_customers(db, shop.id, segment=segment, tag=tag, q=q, sort=sort, limit=limit, offset=offset,
                               vip_min=vip_min, inactive_days=inactive_days)


@router.get("/shops/{shop_id}/crm/customers/{cid}")
def get_customer(shop_id: int, cid: int, vip_min: int = Query(cust.DEFAULT_VIP_MIN, ge=0),
                 inactive_days: int = Query(cust.DEFAULT_INACTIVE_DAYS, ge=1, le=3650),
                 org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    d = cust.customer_detail(db, shop.id, cid, vip_min=vip_min, inactive_days=inactive_days)
    if d is None:
        raise HTTPException(status_code=404, detail="customer not found")
    d["asked"] = followups.customer_asked(db, cust.load_ctx(db, shop.id, sync=True), shop, cid, datetime.now(timezone.utc))
    return {"customer": d}


@router.get("/shops/{shop_id}/crm/customers/{cid}/timeline")
def customer_timeline(shop_id: int, cid: int, limit: int = Query(50, ge=1, le=200), before: datetime | None = None,
                      lang: str | None = None,
                      org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    out = cust.timeline(
        db, shop.id, cid, limit=limit, before=_local_aware(before) if before else None,
        lang=lang or "vi", currency=getattr(shop, "currency", None) or "VND",
    )
    if out is None:
        raise HTTPException(status_code=404, detail="customer not found")
    return out


class CustomerPatch(BaseModel):
    display_name: str | None = Field(None, max_length=255)
    tags: list[str] | None = None


@router.patch("/shops/{shop_id}/crm/customers/{cid}")
def patch_customer(shop_id: int, cid: int, body: CustomerPatch, org: Organization = Depends(get_shop_org),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    c = _customer(db, shop, cid)
    if body.display_name is not None:
        c.display_name = body.display_name.strip()
    if body.tags is not None:
        tags: list[str] = []
        for t in body.tags:
            t = t.strip()[:cust.MAX_TAG_LEN]
            if t and t not in tags:
                tags.append(t)
        c.tags_json = json.dumps(tags[:cust.MAX_TAGS], ensure_ascii=False)
    db.commit()
    return {"customer": cust.customer_detail(db, shop.id, cid)}


class MergeBody(BaseModel):
    source_id: int


@router.post("/shops/{shop_id}/crm/customers/{cid}/merge")
def merge_customer(shop_id: int, cid: int, body: MergeBody, org: Organization = Depends(get_shop_org),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    """Fold profile `source_id` into `cid` (identities, notes, reminders, tags). Irreversible."""
    shop = _shop(db, org, shop_id)
    _customer(db, shop, cid)
    _customer(db, shop, body.source_id)
    try:
        merge_customers(db, shop.id, cid, body.source_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="cannot merge a customer into itself") from None
    db.commit()
    return {"customer": cust.customer_detail(db, shop.id, cid)}


@router.delete("/shops/{shop_id}/crm/customers/{cid}")
def erase_customer(shop_id: int, cid: int, org: Organization = Depends(get_shop_org),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    """Privacy erasure: removes the profile, notes, reminders, linked conversations and order PII."""
    shop = _shop(db, org, shop_id)
    _customer(db, shop, cid)
    return {"deleted_conversations": privacy.erase_profile(db, cid, deletion.erase_customer)}


class NoteBody(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@router.post("/shops/{shop_id}/crm/customers/{cid}/notes")
def add_note(shop_id: int, cid: int, body: NoteBody, org: Organization = Depends(get_shop_org),
             db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    _customer(db, shop, cid)
    n = CrmNote(shop_id=shop.id, customer_id=cid, text=body.text.strip())
    db.add(n)
    db.commit()
    return {"note": cust.note_dict(n)}


@router.delete("/shops/{shop_id}/crm/customers/{cid}/notes/{nid}")
def delete_note(shop_id: int, cid: int, nid: int, org: Organization = Depends(get_shop_org),
                db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    n = db.get(CrmNote, nid)
    if n is None or n.shop_id != shop.id or n.customer_id != cid:
        raise HTTPException(status_code=404, detail="note not found")
    db.delete(n)
    db.commit()
    return {"ok": True}


class ReminderBody(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    due_at: datetime


class ReminderPatch(BaseModel):
    text: str | None = Field(None, min_length=1, max_length=500)
    due_at: datetime | None = None
    done: bool | None = None


@router.post("/shops/{shop_id}/crm/customers/{cid}/reminders")
def add_reminder(shop_id: int, cid: int, body: ReminderBody, org: Organization = Depends(get_shop_org),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    _customer(db, shop, cid)
    r = CrmReminder(shop_id=shop.id, customer_id=cid, text=body.text.strip(), due_at=_local_aware(body.due_at))
    db.add(r)
    db.commit()
    return {"reminder": cust.reminder_dict(r)}


def _reminder(db: Session, shop: Shop, rid: int) -> CrmReminder:
    r = db.get(CrmReminder, rid)
    if r is None or r.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="reminder not found")
    return r


@router.patch("/shops/{shop_id}/crm/reminders/{rid}")
def patch_reminder(shop_id: int, rid: int, body: ReminderPatch, org: Organization = Depends(get_shop_org),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    r = _reminder(db, shop, rid)
    if body.text is not None:
        r.text = body.text.strip()
    if body.due_at is not None:
        r.due_at = _local_aware(body.due_at)
    if body.done is not None:
        r.done_at = datetime.now(timezone.utc) if body.done else None
    db.commit()
    return {"reminder": cust.reminder_dict(r)}


@router.delete("/shops/{shop_id}/crm/reminders/{rid}")
def delete_reminder(shop_id: int, rid: int, org: Organization = Depends(get_shop_org),
                    db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    db.delete(_reminder(db, shop, rid))
    db.commit()
    return {"ok": True}


@router.get("/shops/{shop_id}/crm/reminders")
def list_reminders(shop_id: int, status: str = Query("open", pattern="^(open|due|done)$"),
                   limit: int = Query(100, ge=1, le=500), org: Organization = Depends(get_shop_org),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    """Follow-ups across all customers: `due` = open and already due."""
    shop = _shop(db, org, shop_id)
    sync_shop(db, shop.id)
    now = datetime.now(timezone.utc)
    rows = db.query(CrmReminder).filter(CrmReminder.shop_id == shop.id).order_by(CrmReminder.due_at).all()
    if status == "done":
        rows = [r for r in rows if r.done_at is not None]
    else:
        rows = [r for r in rows if r.done_at is None and (status == "open" or aware(r.due_at) <= now)]
    names = {c.id: c.display_name for c in db.query(CrmCustomer).filter(CrmCustomer.shop_id == shop.id)}
    return {"reminders": [{**cust.reminder_dict(r, now), "customer_name": names.get(r.customer_id, "")}
                          for r in rows[:limit]]}


# --------------------------------------------------------------------------- who to message next
@router.get("/shops/{shop_id}/crm/followups")
def get_followups(shop_id: int, limit: int = Query(50, ge=1, le=200), org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    """Customers worth a message now, with the reason and a suggested text. Sends nothing."""
    from ..plans import plan_allows

    shop = _shop(db, org, shop_id)
    if not plan_allows(shop, "followups"):
        raise HTTPException(status_code=402, detail="Hàng chờ follow-up mở trên gói Pro và Business. Nâng cấp giúp bạn nhé.")
    out = followups.list_followups(db, shop, limit=limit)
    planned = autofollow.waiting_jobs(db, shop.id)
    for row in out["followups"]:
        row["auto_at"] = planned.get(row["key"])
    return out


class FollowupBody(BaseModel):
    customer_id: int
    key: str = Field(min_length=1, max_length=64)


class FollowupSend(FollowupBody):
    text: str = Field(min_length=1, max_length=2000)


class FollowupBatch(BaseModel):
    items: list[FollowupSend] = Field(min_length=1, max_length=MAX_BATCH)


def _followup(db: Session, shop: Shop, body: FollowupBody) -> dict[str, Any]:
    _customer(db, shop, body.customer_id)
    opted_out: set[int] = set()
    rows = followups.list_followups(db, shop, only_customer=body.customer_id, opted_out=opted_out)["followups"]
    row = next((r for r in rows if r["key"] == body.key), None)
    if row is None:
        raise HTTPException(status_code=409, detail="Khách không muốn nhận tin" if body.customer_id in opted_out else
                            "Khách này vừa được xử lý hoặc vừa nhắn lại. Tải lại danh sách nhé.")
    return row


def _approver(request: Request, db: Session) -> str:
    member = member_from_request(request, db)
    return (member.name or f"Nhân viên #{member.id}") if member is not None else "Chủ shop"


def _send_followup(db: Session, org: Organization, shop: Shop, body: FollowupSend, by: str) -> None:
    """Check everything again, then send once. Raises HTTPException: 502 when the platform refused, otherwise not sent."""
    from ..router import ReplyBody, reply_conversation

    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="Chưa có nội dung tin nhắn")
    row = _followup(db, shop, body)
    if not row["send"]["allowed"]:
        raise HTTPException(status_code=409, detail=row["send"]["why"])
    conv = db.get(ShopConversation, row["conversation_id"])
    paused, until = conv.bot_paused, conv.paused_until
    log = followup_log.reserve(db, shop.id, body.customer_id, conv.id, body.key, row["reason"], mode="manual",
                               approved_by=by, text=text, now=datetime.now(timezone.utc))
    if log is None:
        raise HTTPException(status_code=409, detail=followups.CAPPED)
    if not followups.mark_done(db, shop.id, body.customer_id, body.key):
        followup_log.finish(db, log, "skipped", "Tin này đã được gửi rồi")
        raise HTTPException(status_code=409, detail="Tin này đã được gửi rồi")
    try:
        reply_conversation(shop.id, conv.id, ReplyBody(text=text), org, db)
    except Exception as e:
        db.rollback()
        followups.unmark(db, shop.id, body.customer_id, body.key)
        refused = isinstance(e, HTTPException) and e.status_code == 409
        followup_log.finish(db, log, "skipped" if refused else "failed", str(getattr(e, "detail", "") or e or type(e).__name__))
        raise
    followup_log.finish(db, log, "sent")
    if row["reason"] != "waiting":
        # An owner reply pauses the bot. A follow-up invites an answer, so the bot stays as it was.
        conv.bot_paused, conv.paused_until = paused, until
        db.commit()


@router.post("/shops/{shop_id}/crm/followups/send")
def send_followup(shop_id: int, body: FollowupSend, request: Request, org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    """Send the text the owner approved, once, through the customer's own chat."""
    _send_followup(db, org, _shop(db, org, shop_id), body, _approver(request, db))
    return {"ok": True}


@router.post("/shops/{shop_id}/crm/followups/send-batch")
def send_followups(shop_id: int, body: FollowupBatch, request: Request, org: Organization = Depends(get_shop_org),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    """Send the texts the owner selected and approved, one after another. A row that cannot go is reported, not fatal."""
    shop, by = _shop(db, org, shop_id), _approver(request, db)
    results: list[dict[str, Any]] = []
    tried = False
    for item in body.items:
        if tried:
            time.sleep(BATCH_PAUSE_S)
        db.expire_all()  # the customer may have written, or been tagged, while the earlier ones were sent
        tried, status, detail = True, "sent", ""
        try:
            _send_followup(db, org, shop, item, by)
        except HTTPException as e:
            status, detail = "failed" if e.status_code >= 500 else "skipped", str(e.detail)
            tried = status == "failed"
        except Exception as e:  # noqa: BLE001 - one customer must not stop the others
            logger.exception("follow-up to customer %s failed", item.customer_id)
            db.rollback()
            status, detail = "failed", str(e)[:255] or type(e).__name__
        results.append({"customer_id": item.customer_id, "key": item.key, "status": status, "detail": detail})
    return {"results": results, **{s: sum(1 for r in results if r["status"] == s) for s in ("sent", "skipped", "failed")}}


@router.get("/shops/{shop_id}/crm/followups/history")
def followup_history(shop_id: int, limit: int = Query(30, ge=1, le=200), org: Organization = Depends(get_shop_org),
                     db: Session = Depends(get_db)) -> dict[str, Any]:
    """What was sent from the queue, by whom, and what the platform answered."""
    shop = _shop(db, org, shop_id)
    return {"history": followup_log.history(db, shop.id, datetime.now(timezone.utc), limit)}


# Not under /crm/followups/: staff may send there, but only the owner or a manager may switch automatic sending on.
@router.get("/shops/{shop_id}/crm/followup-settings")
def get_followup_settings(shop_id: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    return autofollow.settings(db, _shop(db, org, shop_id).id)


class FollowupSettingsBody(BaseModel):
    auto_on: bool


@router.put("/shops/{shop_id}/crm/followup-settings")
def put_followup_settings(shop_id: int, body: FollowupSettingsBody, request: Request, org: Organization = Depends(get_shop_org),
                          db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return autofollow.set_auto(db, shop.id, body.auto_on, _approver(request, db), datetime.now(timezone.utc))


@router.post("/shops/{shop_id}/crm/followups/done")
def finish_followup(shop_id: int, body: FollowupBody, org: Organization = Depends(get_shop_org),
                    db: Session = Depends(get_db)) -> dict[str, Any]:
    """The owner contacted this customer another way, or does not want to: drop the suggestion."""
    shop = _shop(db, org, shop_id)
    _customer(db, shop, body.customer_id)
    followups.mark_done(db, shop.id, body.customer_id, body.key)
    return {"ok": True}


# --------------------------------------------------------------------------- order payment / shipping facts
class OrderFactsPatch(BaseModel):
    payment_status: str | None = None
    payment_method: str | None = None
    paid_amount: int | None = Field(None, ge=0)
    shipping_status: str | None = None
    carrier: str | None = Field(None, max_length=16)
    tracking_code: str | None = Field(None, max_length=64)


@router.patch("/shops/{shop_id}/crm/orders/{order_id}")
def patch_order_facts(shop_id: int, order_id: int, body: OrderFactsPatch, org: Organization = Depends(get_shop_org),
                      db: Session = Depends(get_db)) -> dict[str, Any]:
    """Record how an order was paid / shipped (owner marks 'đã nhận tiền', 'đang giao'…)."""
    shop = _shop(db, org, shop_id)
    order = db.get(ShopOrder, order_id)
    if order is None or order.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="order not found")
    ext = db.query(CrmOrderExt).filter(CrmOrderExt.order_id == order.id).first()
    if ext is None:
        ext = CrmOrderExt(shop_id=shop.id, order_id=order.id)
        db.add(ext)
    if body.payment_status is not None:
        ps = norm_payment_status(body.payment_status)
        if not ps:
            raise HTTPException(status_code=422, detail=f"payment_status must be one of {PAYMENT_STATUSES}")
        ext.payment_status = ps
        if ps == "paid":
            ext.paid_at = ext.paid_at or datetime.now(timezone.utc)
            if body.paid_amount is None and not ext.paid_amount:
                ext.paid_amount = order.total_amount
        elif ps in ("unpaid", "cod"):
            ext.paid_at, ext.paid_amount = None, None
    if body.payment_method is not None:
        ext.payment_method = norm_payment_method(body.payment_method)
    if body.paid_amount is not None:
        ext.paid_amount = body.paid_amount
    if body.shipping_status is not None:
        ss = norm_shipping_status(body.shipping_status)
        if not ss:
            raise HTTPException(status_code=422, detail=f"shipping_status must be one of {SHIPPING_STATUSES}")
        ext.shipping_status = ss
        if ss != "pending" and ext.shipped_at is None:
            ext.shipped_at = datetime.now(timezone.utc)
    if body.carrier is not None:
        ext.carrier = body.carrier.strip()
    if body.tracking_code is not None:
        ext.tracking_code = body.tracking_code.strip()
    db.commit()
    from .records import load_order_recs

    rec = next(o for o in load_order_recs(db, shop.id) if o.id == order.id)
    return {"order": cust.order_brief(rec)}


# --------------------------------------------------------------------------- exports
def _csv_response(text: str, filename: str) -> Response:
    return Response(text, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/shops/{shop_id}/crm/export/customers.csv")
def export_customers(shop_id: int, segment: str = Query("", pattern="^(|new|returning|vip|unpaid|inactive|lead)$"),
                     tag: str = "", vip_min: int = Query(cust.DEFAULT_VIP_MIN, ge=0),
                     inactive_days: int = Query(cust.DEFAULT_INACTIVE_DAYS, ge=1, le=3650),
                     org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> Response:
    shop = _shop(db, org, shop_id)
    text = export.customers_csv(db, shop.id, segment=segment, tag=tag, vip_min=vip_min, inactive_days=inactive_days)
    return _csv_response(text, f"khach-hang-{shop.id}.csv")


@router.get("/shops/{shop_id}/crm/export/orders.csv")
def export_orders(shop_id: int, start: date | None = FromQ, end: date | None = ToQ,
                  org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> Response:
    shop = _shop(db, org, shop_id)
    if (start is None) != (end is None):
        raise HTTPException(status_code=422, detail="provide both `from` and `to`, or neither")
    if start and end and start > end:
        raise HTTPException(status_code=422, detail="`from` must not be after `to`")
    return _csv_response(export.orders_csv(db, shop.id, start, end), f"don-hang-{shop.id}.csv")


# --------------------------------------------------------------------------- mock fixtures
def _require_mock() -> None:
    if config.is_live():
        raise HTTPException(status_code=409, detail="Dữ liệu mẫu chỉ có ở chế độ thử nghiệm")


@router.post("/shops/{shop_id}/crm/demo-data")
def seed_demo(shop_id: int, reset: bool = False, org: Organization = Depends(get_shop_org),
              db: Session = Depends(get_db)) -> dict[str, Any]:
    """Mock mode only: load clearly-fake customers, orders and chats so the dashboard has something to show."""
    shop = _shop(db, org, shop_id)
    _require_mock()
    return mock_data.seed_demo(db, shop, reset=reset)


@router.post("/shops/{shop_id}/crm/support-inbox-demo")
def seed_support_inbox(shop_id: int, org: Organization = Depends(get_shop_org),
                       db: Session = Depends(get_db)) -> dict[str, Any]:
    """Mock mode only: idempotent curated buyer threads (stock/sizing/shipping) for the Customer Support inbox."""
    shop = _shop(db, org, shop_id)
    _require_mock()
    return mock_data.seed_support_inbox(db, shop)


@router.delete("/shops/{shop_id}/crm/demo-data")
def clear_demo(shop_id: int, org: Organization = Depends(get_shop_org),
               db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    _require_mock()
    return mock_data.clear_demo(db, shop.id)
