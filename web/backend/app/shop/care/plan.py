"""Turns appointments, follow-up steps and bulk messages into outbox jobs."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..crm import leads
from ..crm.models import CrmCustomer, CrmIdentity
from ..models import Shop, ShopConversation
from ..plans import aware
from . import audience, settings
from .jobs import add_job, drop_waiting
from .models import CareAppointment, CareCampaign, CareJob, CareSequence

ENROLL_AGAIN_AFTER = timedelta(days=7)


# ------------------------------------------------------------------------------- appointments
def plan_appointment(db: Session, appt: CareAppointment, now: datetime, *, confirm: bool) -> None:
    drop_waiting(db, appt.shop_id, "appointment", appt.id, "Lịch đã đổi hoặc đã hủy")
    start = aware(appt.start_at)
    if appt.status != "booked" or start <= now:
        return
    conf = settings.load(db, appt.shop_id)["appointments"]
    stamp = int(start.timestamp())
    data = {"start": stamp}
    # The planning time is part of the key: a time moved away and back is a new promise to the customer.
    tail = f"{appt.id}:{stamp}:{int(now.timestamp())}"
    if confirm and conf["confirm"]["on"] and appt.conversation_id:
        add_job(db, appt.shop_id, f"appt:{tail}:ok", "appointment", appt.id, appt.conversation_id, conf["confirm"]["text"], now, data)
    if conf["remind"]["on"]:
        for minutes in conf["remind"]["before_minutes"]:
            at = start - timedelta(minutes=minutes)
            if at > now:
                add_job(db, appt.shop_id, f"appt:{tail}:{minutes}", "appointment", appt.id, appt.conversation_id,
                        conf["remind"]["text"], at, data)


def replan_shop(db: Session, shop_id: int, now: datetime) -> None:
    """Reminder settings changed: rebuild what is waiting."""
    for appt in db.query(CareAppointment).filter(
            CareAppointment.shop_id == shop_id, CareAppointment.status == "booked", CareAppointment.start_at > now):
        plan_appointment(db, appt, now, confirm=False)
    db.commit()


def overlaps(db: Session, shop_id: int, start: datetime, minutes: int, skip_id: int | None = None) -> list[CareAppointment]:
    end = start + timedelta(minutes=minutes)
    rows = db.query(CareAppointment).filter(
        CareAppointment.shop_id == shop_id, CareAppointment.status == "booked",
        CareAppointment.start_at < end, CareAppointment.start_at > start - timedelta(days=1))
    return [a for a in rows if a.id != skip_id and aware(a.start_at) + timedelta(minutes=a.minutes) > start]


# ------------------------------------------------------------------------------- follow-up steps
def steps_of(seq: CareSequence) -> list[dict[str, Any]]:
    try:
        out = json.loads(seq.steps_json or "[]")
    except json.JSONDecodeError:
        return []
    return out if isinstance(out, list) else []


def _enroll(db: Session, seq: CareSequence, conv: ShopConversation, base: datetime, now: datetime) -> bool:
    recent = db.query(CareJob.id).filter(
        CareJob.shop_id == seq.shop_id, CareJob.kind == "sequence", CareJob.ref_id == seq.id,
        CareJob.conversation_id == conv.id, CareJob.created_at > now - ENROLL_AGAIN_AFTER).first()
    if recent:
        return False
    since = int(aware(conv.last_customer_at or base).timestamp()) if seq.trigger == "quiet" else int(base.timestamp())
    for i, step in enumerate(steps_of(seq)):
        add_job(db, seq.shop_id, f"seq:{seq.id}:{conv.id}:{since}:{i}", "sequence", seq.id, conv.id, step["text"],
                base + timedelta(minutes=int(step["after_minutes"])), {"since": since + 1 if seq.trigger == "quiet" else since})
    return True


def enroll_due(db: Session, now: datetime) -> int:
    """Start each enabled sequence for customers who went quiet, or who just got the tag."""
    count = 0
    for seq in db.query(CareSequence).filter(CareSequence.enabled.is_(True)).all():
        steps, since = steps_of(seq), aware(seq.enabled_at)
        if not steps or since is None:
            continue
        first = timedelta(minutes=int(steps[0]["after_minutes"]))
        if seq.trigger == "tag" and audience.has_tag(list(leads.TAGS.values()), seq.tag):
            continue  # leaving a phone number is not a request to be messaged
        if seq.trigger == "tag":
            for conv in _tagged(db, seq, since):
                count += _enroll(db, seq, conv, now, now)
        else:
            rows = db.query(ShopConversation).filter(
                ShopConversation.shop_id == seq.shop_id, ShopConversation.status == "open",
                ShopConversation.channel.in_(audience.PROMO_CHANNELS),
                ShopConversation.last_customer_at >= max(since, now - timedelta(hours=24)),
                ShopConversation.last_customer_at <= now - first)
            for conv in rows.all():
                count += _enroll(db, seq, conv, aware(conv.last_customer_at), now)
    db.commit()
    return count


def _tagged(db: Session, seq: CareSequence, since: datetime) -> list[ShopConversation]:
    out = []
    changed = db.query(CrmCustomer).filter(CrmCustomer.shop_id == seq.shop_id, CrmCustomer.updated_at >= since)
    for c in changed.all():
        if not audience.has_tag(audience.tags_of(c), seq.tag):
            continue
        handles = {(i.channel, i.value) for i in db.query(CrmIdentity).filter(
            CrmIdentity.customer_id == c.id, CrmIdentity.kind == "handle", CrmIdentity.channel.in_(audience.PROMO_CHANNELS))}
        convs = [v for ch, handle in handles for v in db.query(ShopConversation).filter(
            ShopConversation.shop_id == seq.shop_id, ShopConversation.channel == ch, ShopConversation.psid == handle)]
        if convs:
            out.append(max(convs, key=lambda v: (v.last_customer_at is not None, v.last_customer_at or v.created_at, v.id)))
    return out


# ------------------------------------------------------------------------------- bulk messages
def start_due_campaigns(db: Session, now: datetime) -> int:
    count = 0
    for camp in db.query(CareCampaign).filter(CareCampaign.status == "scheduled", CareCampaign.run_at <= now).all():
        shop = db.get(Shop, camp.shop_id)
        morning = audience.quiet_until(shop, now)
        if morning is not None:
            camp.run_at = morning
            db.commit()
            continue
        for conv in audience.pick(db, shop, json.loads(camp.filter_json or "{}"), now)["conversations"]:
            count += add_job(db, shop.id, f"camp:{camp.id}:{conv.id}", "campaign", camp.id, conv.id, camp.text, now)
        camp.status = "sending"
        db.commit()
    for camp in db.query(CareCampaign).filter(CareCampaign.status == "sending").all():
        if not db.query(CareJob.id).filter(CareJob.shop_id == camp.shop_id, CareJob.kind == "campaign",
                                           CareJob.ref_id == camp.id, CareJob.status.in_(("scheduled", "sending"))).first():
            camp.status = "done"
    db.commit()
    return count
