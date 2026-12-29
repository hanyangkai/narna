"""Care API: /v1/shop/shops/{id}/care/..."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from ...database import get_db
from ...models import Organization
from .. import guardrails, page_profiles
from ..access import get_shop_org
from ..crm import leads
from ..models import Shop, ShopConversation, ShopPage
from ..orders import clean_phone
from ..plans import aware
from . import audience, buttons, jobs, plan, settings, text
from .models import CareAppointment, CareCampaign, CareJob, CareQuickReply, CareRule, CareSequence
from .messenger_menu import Button
from .rules import keywords, matches

router = APIRouter(prefix="/v1/shop", tags=["shop-care"])
MAX_ROWS = 100  # per kind and shop
LAST_STEP_MIN = 23 * 60  # after that the 24-hour window is closed


def _shop(db: Session, org: Organization, shop_id: int) -> Shop:
    shop = db.get(Shop, shop_id)
    if shop is None or shop.org_id != org.id:
        raise HTTPException(status_code=404, detail="shop not found")
    return shop


def _own(db: Session, shop: Shop, model: Any, row_id: int) -> Any:
    row = db.get(model, row_id)
    if row is None or row.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="not found")
    return row


def _bad(detail: str) -> HTTPException:
    return HTTPException(status_code=422, detail=detail)


def _check(template: str, kind: str = "base") -> str:
    why = text.problem(template, kind)
    if why:
        raise _bad(why)
    return template.strip()


def _room(db: Session, shop: Shop, model: Any) -> None:
    if db.query(model.id).filter(model.shop_id == shop.id).count() >= MAX_ROWS:
        raise _bad(f"Tối đa {MAX_ROWS} mục, xóa bớt mục cũ rồi thêm nhé")


def _utc(shop: Shop, at: datetime) -> datetime:
    """A time without a zone is the shop's local time."""
    return (at.replace(tzinfo=text.zone(shop)) if at.tzinfo is None else at).astimezone(timezone.utc)


def _iso(at: datetime | None) -> str | None:
    return aware(at).isoformat() if at else None


# ------------------------------------------------------------------------------- keyword rules
class RuleBody(BaseModel):
    name: str = Field("", max_length=120)
    scope: Literal["comment", "message"] = "comment"
    page_pk: int | None = None
    post_id: str = Field("", max_length=128)
    match: Literal["any", "phone", "keywords"] = "keywords"
    mode: Literal["exact", "phrase", "words"] = "phrase"
    keywords: list[str] = Field(default_factory=list, max_length=50)
    public_text: str = Field("", max_length=1000)
    dm_text: str = Field("", max_length=1800)
    hide: bool = False
    once: bool = True
    tag: str = Field("", max_length=32)
    handoff: bool = False
    button_style: Literal["quick", "template"] = "quick"
    buttons: list[Button] = Field(default_factory=list, max_length=50)
    enabled: bool = False


def _rule(r: CareRule, k: dict[str, Any]) -> dict[str, Any]:
    return {"id": r.id, "name": r.name, "scope": r.scope, "page_pk": r.page_pk, "post_id": r.post_id, "match": r.match,
            "mode": r.mode, "keywords": keywords(r), "public_text": r.public_text, "dm_text": r.dm_text, "hide": r.hide,
            "once": r.once, "tag": r.tag, "handoff": r.handoff, "enabled": r.enabled, "hits": r.hits or 0,
            "button_style": r.button_style or buttons.QUICK, "buttons": buttons.load(r.buttons_json),
            "unlisted_amounts": guardrails.unlisted_amounts(k, r.public_text, r.dm_text)}


def _fill_rule(db: Session, shop: Shop, r: CareRule, body: RuleBody) -> None:
    words = list(dict.fromkeys(w.strip()[:80] for w in body.keywords if w.strip()))
    if body.match == "keywords" and not words:
        raise _bad("Nhập ít nhất một từ khóa")
    if body.scope == "message" and body.match != "keywords":
        raise _bad("Tin nhắn chỉ trả lời theo từ khóa, các câu khác Nana tự trả lời")
    if body.scope == "message" and not body.dm_text.strip():
        raise _bad("Nhập nội dung tin nhắn trả lời")
    if body.scope == "comment" and not (body.public_text.strip() or body.dm_text.strip()):
        raise _bad("Nhập câu trả lời công khai hoặc tin nhắn riêng")
    if body.page_pk is not None:
        page = db.get(ShopPage, body.page_pk)
        if page is None or page.shop_id != shop.id:
            raise _bad("Không tìm thấy Page này trong shop")
    style = body.button_style
    wanted = [b.model_dump() for b in body.buttons] if body.scope == "message" else []
    if not body.enabled:  # a rule can always be switched off, also when a button of it points at a deleted rule
        wanted = [b for b in wanted if b["type"] != "rule" or db.get(CareRule, b["rule_id"] or 0)]
    items, why = buttons.check(db, shop, wanted, body.page_pk, max_items=buttons.MAX_BUTTONS[style],
                               max_title=buttons.MAX_TITLE, urls=style == buttons.TEMPLATE, off_too=True)
    if why:
        raise _bad(why)
    r.button_style, r.buttons_json = style, json.dumps(items, ensure_ascii=False)
    r.public_text, r.dm_text = _check(body.public_text), _check(body.dm_text)
    r.keywords_json = json.dumps(words, ensure_ascii=False)
    r.name = body.name.strip() or (", ".join(words[:3]) if words else {"any": "Mọi bình luận", "phone": "Bình luận có số điện thoại"}[body.match])[:120]
    comment = body.scope == "comment"
    r.scope, r.match, r.mode, r.page_pk, r.tag = body.scope, body.match, body.mode, body.page_pk, body.tag.strip()
    r.post_id = body.post_id.strip() if comment else ""
    r.hide, r.once, r.handoff, r.enabled = body.hide and comment, body.once, body.handoff and not comment, body.enabled


def _facts(db: Session, shop: Shop, r: CareRule) -> dict[str, Any]:
    """What the rule's amounts are checked against: its Page's profile, or the shop's when it answers on every Page."""
    return page_profiles.load_for_page(db, shop, db.get(ShopPage, r.page_pk) if r.page_pk else None)


@router.get("/shops/{shop_id}/care/rules")
def list_rules(shop_id: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    pages = db.query(ShopPage).filter(ShopPage.shop_id == shop.id).order_by(ShopPage.id)
    return {"rules": [_rule(r, _facts(db, shop, r)) for r in db.query(CareRule).filter(CareRule.shop_id == shop.id).order_by(CareRule.id)],
            "pages": [{"id": p.id, "name": p.name or p.page_id} for p in pages]}


@router.post("/shops/{shop_id}/care/rules")
def add_rule(shop_id: int, body: RuleBody, org: Organization = Depends(get_shop_org),
             db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    _room(db, shop, CareRule)
    r = CareRule(shop_id=shop.id)
    _fill_rule(db, shop, r, body)
    db.add(r)
    db.commit()
    return {"rule": _rule(r, _facts(db, shop, r))}


@router.put("/shops/{shop_id}/care/rules/{rid}")
def edit_rule(shop_id: int, rid: int, body: RuleBody, org: Organization = Depends(get_shop_org),
              db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    r = _own(db, shop, CareRule, rid)
    _fill_rule(db, shop, r, body)
    db.commit()
    return {"rule": _rule(r, _facts(db, shop, r))}


@router.delete("/shops/{shop_id}/care/rules/{rid}")
def drop_rule(shop_id: int, rid: int, org: Organization = Depends(get_shop_org),
              db: Session = Depends(get_db)) -> dict[str, Any]:
    db.delete(_own(db, _shop(db, org, shop_id), CareRule, rid))
    db.commit()
    return {"deleted": True}


class RuleTry(BaseModel):
    rule: RuleBody
    message: str = Field(min_length=1, max_length=2000)
    name: str = Field("Lan", max_length=80)


@router.post("/shops/{shop_id}/care/rules/try")
def try_rule(shop_id: int, body: RuleTry, org: Organization = Depends(get_shop_org),
             db: Session = Depends(get_db)) -> dict[str, Any]:
    """What this rule would answer. Sends nothing, saves nothing."""
    shop = _shop(db, org, shop_id)
    r = CareRule(shop_id=shop.id)
    _fill_rule(db, shop, r, body.rule)
    if not matches(r, body.message):
        return {"matched": False, "public_text": "", "dm_text": "", "buttons": [], "unlisted_amounts": []}
    values = {"ten": text.customer_name(body.name), "shop": _facts(db, shop, r).get("shop_name") or shop.name}
    return {"matched": True, "public_text": text.render(r.public_text, values), "dm_text": text.render(r.dm_text, values),
            "buttons": [b["title"] for b in buttons.load(r.buttons_json)],
            "unlisted_amounts": guardrails.unlisted_amounts(_facts(db, shop, r), r.public_text, r.dm_text)}


# ------------------------------------------------------------------------------- saved replies
class QuickBody(BaseModel):
    shortcut: str = Field(min_length=1, max_length=32)
    text: str = Field(min_length=1, max_length=1800)


def _quick(q: CareQuickReply) -> dict[str, Any]:
    return {"id": q.id, "shortcut": q.shortcut, "text": q.text}


def _fill_quick(db: Session, shop: Shop, q: CareQuickReply, body: QuickBody) -> None:
    shortcut = body.shortcut.strip().lstrip("/").replace(" ", "")
    if not shortcut:
        raise _bad("Nhập chữ gọi tắt, ví dụ: gia")
    twin = db.query(CareQuickReply).filter(CareQuickReply.shop_id == shop.id, CareQuickReply.shortcut == shortcut).first()
    if twin is not None and twin.id != q.id:
        raise _bad(f"Đã có câu trả lời /{shortcut}")
    q.shortcut, q.text = shortcut, _check(body.text)


@router.get("/shops/{shop_id}/care/quick-replies")
def list_quick(shop_id: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    rows = db.query(CareQuickReply).filter(CareQuickReply.shop_id == shop.id).order_by(CareQuickReply.shortcut)
    return {"quick_replies": [_quick(q) for q in rows]}


@router.post("/shops/{shop_id}/care/quick-replies")
def add_quick(shop_id: int, body: QuickBody, org: Organization = Depends(get_shop_org),
              db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    _room(db, shop, CareQuickReply)
    q = CareQuickReply(shop_id=shop.id)
    _fill_quick(db, shop, q, body)
    db.add(q)
    db.commit()
    return {"quick_reply": _quick(q)}


@router.put("/shops/{shop_id}/care/quick-replies/{qid}")
def edit_quick(shop_id: int, qid: int, body: QuickBody, org: Organization = Depends(get_shop_org),
               db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    q = _own(db, shop, CareQuickReply, qid)
    _fill_quick(db, shop, q, body)
    db.commit()
    return {"quick_reply": _quick(q)}


@router.delete("/shops/{shop_id}/care/quick-replies/{qid}")
def drop_quick(shop_id: int, qid: int, org: Organization = Depends(get_shop_org),
               db: Session = Depends(get_db)) -> dict[str, Any]:
    db.delete(_own(db, _shop(db, org, shop_id), CareQuickReply, qid))
    db.commit()
    return {"deleted": True}


# ------------------------------------------------------------------------------- order updates and reminders
class Message(BaseModel):
    on: bool = False
    text: str = Field(min_length=1, max_length=1800)


class Reminder(Message):
    before_minutes: list[int] = Field(min_length=1, max_length=3)


class OrdersConf(BaseModel):
    confirmed: Message
    shipping: Message
    completed: Message
    canceled: Message


class AppointmentsConf(BaseModel):
    confirm: Message
    remind: Reminder


class PayoutBody(BaseModel):
    bank_id: str = Field("", max_length=16)
    account_no: str = Field("", max_length=32)
    account_name: str = Field("", max_length=120)
    shipping_fee: int | None = Field(None, ge=0, le=100_000_000)
    free_ship_over: int | None = Field(None, ge=0, le=100_000_000)


class SettingsBody(BaseModel):
    orders: OrdersConf | None = None
    appointments: AppointmentsConf | None = None
    lead_confirm_reply: bool | None = None
    agent_mode: bool | None = None
    payout: PayoutBody | None = None


@router.get("/shops/{shop_id}/care/settings")
def get_settings(shop_id: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"settings": settings.load(db, _shop(db, org, shop_id).id),
            "variables": {k: [f"{{{v}}}" for v in names] for k, names in text.VARIABLES.items()}}


@router.put("/shops/{shop_id}/care/settings")
def put_settings(shop_id: int, body: SettingsBody, request: Request, org: Organization = Depends(get_shop_org),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    from ..access import member_from_request
    from ..payout import PayoutValidationError, validate_payout

    shop = _shop(db, org, shop_id)
    data = settings.load(db, shop.id)
    if body.orders is not None:
        data["orders"] = body.orders.model_dump()
    if body.appointments is not None:
        data["appointments"] = body.appointments.model_dump()
        before = data["appointments"]["remind"]["before_minutes"]
        if any(m < 10 or m > 7 * 24 * 60 for m in before):
            raise _bad("Nhắc trước từ 10 phút đến 7 ngày")
        data["appointments"]["remind"]["before_minutes"] = sorted(set(before), reverse=True)
    if body.lead_confirm_reply is not None:
        data["lead_confirm_reply"] = body.lead_confirm_reply
    if body.agent_mode is not None:
        data["agent_mode"] = body.agent_mode
    if body.payout is not None:
        # Owner API keys have no ShopMember row; any member key (manager/staff) is refused.
        if member_from_request(request, db) is not None:
            raise HTTPException(status_code=403, detail="Chỉ chủ shop mới đổi tài khoản nhận VietQR / phí ship")
        try:
            data["payout"] = validate_payout(body.payout.model_dump())
        except PayoutValidationError as e:
            raise _bad(str(e)) from e
    for item in data["orders"].values():
        _check(item["text"], "order")
    for item in data["appointments"].values():
        _check(item["text"], "appointment")
    saved = settings.save(db, shop.id, data)
    if body.appointments is not None:
        plan.replan_shop(db, shop.id, datetime.now(timezone.utc))
    return {"settings": saved}


# ------------------------------------------------------------------------------- appointments
class AppointmentBody(BaseModel):
    conversation_id: int | None = None
    customer_name: str = Field("", max_length=255)
    phone: str = Field("", max_length=32)
    service: str = Field("", max_length=255)
    start_at: datetime
    minutes: int = Field(60, ge=5, le=24 * 60)
    note: str = Field("", max_length=2000)


class AppointmentPatch(BaseModel):
    customer_name: str | None = Field(None, max_length=255)
    phone: str | None = Field(None, max_length=32)
    service: str | None = Field(None, max_length=255)
    start_at: datetime | None = None
    minutes: int | None = Field(None, ge=5, le=24 * 60)
    note: str | None = Field(None, max_length=2000)
    status: Literal["booked", "done", "canceled", "no_show"] | None = None


def _appointments(db: Session, rows: list[CareAppointment]) -> list[dict[str, Any]]:
    told: dict[int, dict[str, Any]] = {}
    if rows:
        found = db.query(CareJob).filter(CareJob.shop_id == rows[0].shop_id, CareJob.kind == "appointment",
                                         CareJob.ref_id.in_([a.id for a in rows]))
        for j in found.order_by(CareJob.run_at, CareJob.id):
            if j.detail != "Lịch đã đổi hoặc đã hủy":
                told[j.ref_id] = {"status": j.status, "at": _iso(j.run_at), "detail": j.detail}
    return [{"id": a.id, "conversation_id": a.conversation_id, "customer_name": a.customer_name, "phone": a.phone,
             "service": a.service, "start_at": _iso(a.start_at), "minutes": a.minutes, "note": a.note, "status": a.status,
             "reminder": told.get(a.id)} for a in rows]


@router.get("/shops/{shop_id}/care/appointments")
def list_appointments(shop_id: int, start: datetime | None = Query(None, alias="from"),
                      end: datetime | None = Query(None, alias="to"), org: Organization = Depends(get_shop_org),
                      db: Session = Depends(get_db)) -> dict[str, Any]:
    """Default: from the start of today, shop time, for 60 days."""
    shop = _shop(db, org, shop_id)
    today = datetime.now(text.zone(shop)).replace(hour=0, minute=0, second=0, microsecond=0)
    lo = _utc(shop, start) if start else today.astimezone(timezone.utc)
    hi = _utc(shop, end) if end else lo + timedelta(days=60)
    rows = db.query(CareAppointment).filter(CareAppointment.shop_id == shop.id, CareAppointment.start_at >= lo,
                                            CareAppointment.start_at < hi).order_by(CareAppointment.start_at).limit(500).all()
    return {"appointments": _appointments(db, rows)}


def _saved(db: Session, shop: Shop, appt: CareAppointment) -> dict[str, Any]:
    twins = plan.overlaps(db, shop.id, aware(appt.start_at), appt.minutes, appt.id) if appt.status == "booked" else []
    return {"appointment": _appointments(db, [appt])[0],
            "overlaps": [{"id": a.id, "customer_name": a.customer_name, "start_at": _iso(a.start_at)} for a in twins]}


@router.post("/shops/{shop_id}/care/appointments")
def add_appointment(shop_id: int, body: AppointmentBody, org: Organization = Depends(get_shop_org),
                    db: Session = Depends(get_db)) -> dict[str, Any]:
    shop, now = _shop(db, org, shop_id), datetime.now(timezone.utc)
    start = _utc(shop, body.start_at)
    if start <= now:
        raise _bad("Giờ hẹn phải ở tương lai")
    name = body.customer_name.strip()
    if body.conversation_id is not None:
        conv = db.get(ShopConversation, body.conversation_id)
        if conv is None or conv.shop_id != shop.id:
            raise _bad("Không tìm thấy hội thoại này")
        name = name or conv.customer_name
    if not name:
        raise _bad("Nhập tên khách")
    appt = CareAppointment(shop_id=shop.id, conversation_id=body.conversation_id, customer_name=name,
                           phone=clean_phone(body.phone), service=body.service.strip(), start_at=start,
                           minutes=body.minutes, note=body.note.strip())
    db.add(appt)
    db.flush()
    plan.plan_appointment(db, appt, now, confirm=True)
    db.commit()
    return _saved(db, shop, appt)


@router.patch("/shops/{shop_id}/care/appointments/{aid}")
def edit_appointment(shop_id: int, aid: int, body: AppointmentPatch, org: Organization = Depends(get_shop_org),
                     db: Session = Depends(get_db)) -> dict[str, Any]:
    shop, now = _shop(db, org, shop_id), datetime.now(timezone.utc)
    appt = _own(db, shop, CareAppointment, aid)
    moved = False
    if body.start_at is not None and _utc(shop, body.start_at) != aware(appt.start_at):
        appt.start_at, moved = _utc(shop, body.start_at), True
        if appt.start_at <= now:
            raise _bad("Giờ hẹn phải ở tương lai")
    if body.customer_name is not None:
        appt.customer_name = body.customer_name.strip() or appt.customer_name
    if body.phone is not None:
        appt.phone = clean_phone(body.phone)
    for key in ("service", "note", "minutes"):
        value = getattr(body, key)
        if value is not None:
            setattr(appt, key, value.strip() if isinstance(value, str) else value)
    changed = body.status is not None and body.status != appt.status
    if changed:
        appt.status = body.status
    if moved or changed:
        plan.plan_appointment(db, appt, now, confirm=moved)
    db.commit()
    return _saved(db, shop, appt)


# ------------------------------------------------------------------------------- follow-up steps
class Step(BaseModel):
    after_minutes: int = Field(ge=30, le=LAST_STEP_MIN)
    text: str = Field(min_length=1, max_length=1800)


class SequenceBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    trigger: Literal["quiet", "tag"] = "quiet"
    tag: str = Field("", max_length=32)
    steps: list[Step] = Field(min_length=1, max_length=3)
    enabled: bool = False


def _sequence(db: Session, s: CareSequence) -> dict[str, Any]:
    counts = dict(db.query(CareJob.status, func.count(CareJob.id)).filter(
        CareJob.shop_id == s.shop_id, CareJob.kind == "sequence", CareJob.ref_id == s.id).group_by(CareJob.status).all())
    return {"id": s.id, "name": s.name, "trigger": s.trigger, "tag": s.tag, "steps": plan.steps_of(s), "enabled": s.enabled,
            "counts": counts}


def _fill_sequence(s: CareSequence, body: SequenceBody, now: datetime) -> None:
    if body.trigger == "tag" and not body.tag.strip():
        raise _bad("Nhập thẻ bắt đầu chuỗi")
    if body.trigger == "tag" and audience.has_tag(list(leads.TAGS.values()), body.tag):
        raise _bad("NARNA tự gắn thẻ này khi khách để lại liên hệ, nên không dùng để tự động nhắn khách")
    steps = sorted(({"after_minutes": x.after_minutes, "text": _check(x.text)} for x in body.steps), key=lambda x: x["after_minutes"])
    if len({x["after_minutes"] for x in steps}) < len(steps):
        raise _bad("Hai tin trong chuỗi không thể gửi cùng lúc")
    s.name, s.trigger, s.tag, s.steps_json = body.name.strip(), body.trigger, body.tag.strip(), json.dumps(steps, ensure_ascii=False)
    if body.enabled and not s.enabled:
        s.enabled_at = now  # only customers from now on
    s.enabled = body.enabled


@router.get("/shops/{shop_id}/care/sequences")
def list_sequences(shop_id: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return {"sequences": [_sequence(db, s) for s in db.query(CareSequence).filter(CareSequence.shop_id == shop.id).order_by(CareSequence.id)]}


@router.post("/shops/{shop_id}/care/sequences")
def add_sequence(shop_id: int, body: SequenceBody, org: Organization = Depends(get_shop_org),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    _room(db, shop, CareSequence)
    s = CareSequence(shop_id=shop.id, enabled=False)
    _fill_sequence(s, body, datetime.now(timezone.utc))
    db.add(s)
    db.commit()
    return {"sequence": _sequence(db, s)}


@router.put("/shops/{shop_id}/care/sequences/{sid}")
def edit_sequence(shop_id: int, sid: int, body: SequenceBody, org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    s = _own(db, shop, CareSequence, sid)
    before = (s.steps_json, s.trigger, s.tag)
    _fill_sequence(s, body, datetime.now(timezone.utc))
    if not s.enabled or before != (s.steps_json, s.trigger, s.tag):
        jobs.drop_waiting(db, shop.id, "sequence", s.id, "Chuỗi đã sửa hoặc đã tắt")
    db.commit()
    return {"sequence": _sequence(db, s)}


@router.delete("/shops/{shop_id}/care/sequences/{sid}")
def drop_sequence(shop_id: int, sid: int, org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    s = _own(db, shop, CareSequence, sid)
    jobs.drop_waiting(db, shop.id, "sequence", s.id, "Chuỗi đã xóa")
    db.delete(s)
    db.commit()
    return {"deleted": True}


# ------------------------------------------------------------------------------- bulk messages
class Filters(BaseModel):
    tag: str = Field("", max_length=32)
    channel: Literal["", "messenger", "instagram"] = ""
    bought: Literal["", "yes", "no"] = ""


class CampaignBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    text: str = Field(min_length=1, max_length=1800)
    filters: Filters = Field(default_factory=Filters)
    run_at: datetime | None = None  # None = now


def _campaign(db: Session, c: CareCampaign) -> dict[str, Any]:
    counts = dict(db.query(CareJob.status, func.count(CareJob.id)).filter(
        CareJob.shop_id == c.shop_id, CareJob.kind == "campaign", CareJob.ref_id == c.id).group_by(CareJob.status).all())
    return {"id": c.id, "name": c.name, "text": c.text, "filters": json.loads(c.filter_json or "{}"), "run_at": _iso(c.run_at),
            "status": c.status, "counts": counts}


@router.get("/shops/{shop_id}/care/campaigns")
def list_campaigns(shop_id: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    rows = db.query(CareCampaign).filter(CareCampaign.shop_id == shop.id).order_by(CareCampaign.id.desc()).limit(50)
    return {"campaigns": [_campaign(db, c) for c in rows]}


@router.post("/shops/{shop_id}/care/campaigns/preview")
def preview_campaign(shop_id: int, body: Filters, org: Organization = Depends(get_shop_org),
                     db: Session = Depends(get_db)) -> dict[str, Any]:
    """How many customers can be reached right now, and why the others cannot. Sends nothing."""
    out = audience.pick(db, _shop(db, org, shop_id), body.model_dump())
    left = sorted(out["left_out"].items(), key=lambda x: -x[1])
    return {"reach": len(out["conversations"]), "names": [c.customer_name or "Khách" for c in out["conversations"][:5]],
            "left_out": [{"why": why, "count": n} for why, n in left]}


@router.post("/shops/{shop_id}/care/campaigns")
def add_campaign(shop_id: int, body: CampaignBody, org: Organization = Depends(get_shop_org),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    shop, now = _shop(db, org, shop_id), datetime.now(timezone.utc)
    run_at = _utc(shop, body.run_at) if body.run_at else now
    if run_at < now - timedelta(minutes=5):
        raise _bad("Giờ gửi đã qua")
    if db.query(CareCampaign.id).filter(CareCampaign.shop_id == shop.id, CareCampaign.status.in_(("scheduled", "sending"))).count() >= 10:
        raise _bad("Đang có 10 đợt gửi chưa xong, chờ gửi xong rồi tạo thêm nhé")
    c = CareCampaign(shop_id=shop.id, name=body.name.strip(), text=_check(body.text),
                     filter_json=json.dumps(body.filters.model_dump(), ensure_ascii=False), run_at=run_at)
    db.add(c)
    db.commit()
    return {"campaign": _campaign(db, c)}


@router.post("/shops/{shop_id}/care/campaigns/{cid}/cancel")
def cancel_campaign(shop_id: int, cid: int, org: Organization = Depends(get_shop_org),
                    db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    c = _own(db, shop, CareCampaign, cid)
    if c.status not in ("scheduled", "sending"):
        raise HTTPException(status_code=409, detail="Đợt này đã gửi xong hoặc đã hủy")
    c.status = "canceled"
    jobs.drop_waiting(db, shop.id, "campaign", c.id, "Đợt gửi đã hủy")
    db.commit()
    return {"campaign": _campaign(db, c)}


# ------------------------------------------------------------------------------- history
@router.get("/shops/{shop_id}/care/history")
def history(shop_id: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    """What was sent or left out, newest first, with the reason."""
    shop = _shop(db, org, shop_id)
    rows = db.query(CareJob).filter(CareJob.shop_id == shop.id, CareJob.kind != "followup").order_by(CareJob.updated_at.desc(), CareJob.id.desc()).limit(100).all()
    names = dict(db.query(ShopConversation.id, ShopConversation.customer_name).filter(
        ShopConversation.id.in_([j.conversation_id for j in rows if j.conversation_id])))
    return {"history": [{"id": j.id, "kind": j.kind, "ref_id": j.ref_id, "conversation_id": j.conversation_id,
                         "customer_name": names.get(j.conversation_id) or "", "status": j.status, "detail": j.detail,
                         "text": j.sent_text or j.text, "at": _iso(j.run_at if j.status == "scheduled" else j.updated_at)}
                        for j in rows]}
