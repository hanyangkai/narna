"""Automatic follow-ups: off until the owner turns them on, and only for an unfinished order or a question that did
not end in an order.

They share the care outbox (care.jobs), so a job is claimed once and one worker sends them one by one. Everything is
checked again at the moment of sending, by rebuilding the suggestion: a customer who wrote, bought, asked to be left
alone or was handled by the owner has no such suggestion any more.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import config, page_profiles
from ..care import audience
from ..care.models import CareJob
from ..models import Shop, ShopConversation
from ..plans import aware
from ..usage import consume, quota_status
from . import followup_log, followups
from .models import CrmFollowupSend, CrmFollowupSettings

logger = logging.getLogger("nana-shop")

REASONS = ("draft", "asked")
QUIET_FROM = 21  # to 08:00, Vietnam time whatever the shop's own time zone
QUIET_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
GAP = timedelta(seconds=10)  # between two automatic messages of one shop
LONGEST_WINDOW = timedelta(hours=max(followups.WINDOW_H.values()))


# ------------------------------------------------------------------------------- the switch
def settings(db: Session, shop_id: int) -> dict[str, Any]:
    row = db.get(CrmFollowupSettings, shop_id)
    on = bool(row and row.auto_on)
    return {"auto_on": on, "changed_by": row.changed_by if row else "",
            "changed_at": aware(row.changed_at).isoformat() if row else None}


def set_auto(db: Session, shop_id: int, on: bool, by: str, now: datetime) -> dict[str, Any]:
    row = db.get(CrmFollowupSettings, shop_id)
    if row is None:
        row = CrmFollowupSettings(shop_id=shop_id, auto_on=False, changed_at=now)
        db.add(row)
    if row.auto_on != on:
        row.auto_on, row.changed_by, row.changed_at = on, by[:120], now
    if not on:
        db.query(CareJob).filter(CareJob.shop_id == shop_id, CareJob.kind == "followup", CareJob.status == "scheduled").update(
            {"status": "skipped", "detail": "Shop đã tắt tự động nhắn", "updated_at": now}, synchronize_session=False)
    db.commit()
    return settings(db, shop_id)


def waiting_jobs(db: Session, shop_id: int) -> dict[str, str]:
    """Suggestion key -> when it will be sent automatically."""
    rows = db.query(CareJob).filter(CareJob.shop_id == shop_id, CareJob.kind == "followup", CareJob.status == "scheduled")
    return {json.loads(j.data_json)["key"]: aware(j.run_at).isoformat() for j in rows}


# ------------------------------------------------------------------------------- planning
def _blocked(db: Session, conv: ShopConversation, now: datetime) -> str | None:
    if conv.channel not in audience.SERVICE_CHANNELS:
        return "Kênh này không cho gửi tin tự động"
    if conv.status != "open" or (conv.bot_paused and (conv.paused_until is None or aware(conv.paused_until) > now)):
        return "Nhân viên đang trả lời khách này"
    if followup_log.auto_sent(db, conv.id):
        return "Cuộc trò chuyện này đã có một tin tự động"
    return None


def _morning(now: datetime) -> datetime | None:
    return audience.quiet_until(None, now, evening=QUIET_FROM, tz=QUIET_TZ)


def plan_due(db: Session, now: datetime) -> int:
    count = 0
    for shop_id in [s for (s,) in db.query(CrmFollowupSettings.shop_id).filter(CrmFollowupSettings.auto_on.is_(True))]:
        try:
            count += _plan_shop(db, db.get(Shop, shop_id), now)
        except Exception:  # noqa: BLE001 - one shop must not stop the others
            db.rollback()
            logger.exception("automatic follow-ups failed for shop %s", shop_id)
    return count


def _plan_shop(db: Session, shop: Shop, now: datetime) -> int:
    since = max(aware(db.get(CrmFollowupSettings, shop.id).changed_at), now - LONGEST_WINDOW)
    quiet = db.query(ShopConversation.id).filter(
        ShopConversation.shop_id == shop.id, ShopConversation.status == "open",
        ShopConversation.channel.in_(audience.SERVICE_CHANNELS),
        ShopConversation.last_customer_at >= since, ShopConversation.last_customer_at <= now - followups.QUIET_AFTER)
    if quiet.first() is None:
        return 0
    seen = {k for (k,) in db.query(CareJob.key).filter(CareJob.shop_id == shop.id, CareJob.kind == "followup")}
    last = db.query(func.max(CareJob.run_at)).filter(
        CareJob.shop_id == shop.id, CareJob.kind == "followup", CareJob.status == "scheduled").scalar()
    start = _morning(now) or now
    slot = max(start, aware(last) + GAP) if last else start
    count = 0
    for row in followups.list_followups(db, shop, now=now, limit=10**6)["followups"]:
        key = f"followup:{row['key']}"
        if row["reason"] not in REASONS or not row["send"]["allowed"] or key in seen:
            continue
        conv = db.get(ShopConversation, row["conversation_id"])
        if aware(conv.last_customer_at) < since or _blocked(db, conv, now):
            continue
        job = CareJob(shop_id=shop.id, key=key, kind="followup", ref_id=conv.id, conversation_id=conv.id, run_at=slot,
                      data_json=json.dumps({"key": row["key"], "reason": row["reason"]}))
        db.add(job)
        if slot >= datetime.fromisoformat(row["send"]["until"]):
            _drop(db, job, row["customer_id"], "Hết thời hạn nhắn tin trước khi tới lượt gửi", now)
            continue
        slot += GAP
        count += 1
    db.commit()
    return count


# ------------------------------------------------------------------------------- sending
def _drop(db: Session, job: CareJob, customer_id: int | None, why: str, now: datetime) -> str:
    job.status, job.detail = "skipped", why[:255]
    db.commit()
    if customer_id is not None:
        data = json.loads(job.data_json)
        followup_log.record(db, job.shop_id, customer_id, job.conversation_id, data["key"], data["reason"], mode="auto",
                            approved_by="", text="", now=now, status="skipped", detail=why)
    return "skipped"


def _later(db: Session, job: CareJob, at: datetime, why: str) -> str:
    job.status, job.run_at, job.detail = "scheduled", at, why
    db.commit()
    return "scheduled"


def _deliver(db: Session, shop: Shop, conv: ShopConversation, body: str, reason: str, now: datetime) -> str | None:
    """Send as the AI (with its introduction when the customer has not seen it). Returns the platform's error."""
    from ..channels import registry, service
    from ..engine import _deliver as deliver_as_bot

    errors: list[str] = []

    def send(text: str) -> None:
        try:
            if config.is_live() or not (conv.psid or "").startswith("demo-"):
                registry.adapter_for_conversation_channel(conv.channel).send_text(
                    service.ref_for_conversation(db, shop, conv), conv.psid, text)
        except Exception as e:
            errors.append(str(e) or type(e).__name__)
            raise

    last = conv.last_message_at
    deliver_as_bot(db, conv, page_profiles.load_for_conversation(db, shop, conv), send, body, now, {"followup": reason, "auto": True})
    if errors:
        conv.last_message_at = last  # nothing reached the customer: the suggestion stays in the owner's queue
    return errors[0] if errors else None


def send(db: Session, job: CareJob, shop: Shop, conv: ShopConversation | None, now: datetime) -> str:
    """Send one claimed job, unless anything changed since it was planned. Returns the job's final status."""
    from ..addons import emit

    customer = audience.customer_of(db, conv) if conv is not None else None
    if customer is None:
        return _drop(db, job, None, "Không còn cuộc trò chuyện này", now)
    cid, data = customer.id, json.loads(job.data_json)
    switch = db.get(CrmFollowupSettings, shop.id)
    if switch is None or not switch.auto_on:
        return _drop(db, job, cid, "Shop đã tắt tự động nhắn", now)
    opted_out: set[int] = set()
    rows = followups.list_followups(db, shop, now=now, only_customer=cid, opted_out=opted_out)["followups"]
    row = next((r for r in rows if r["key"] == data["key"] and r["reason"] in REASONS), None)
    if row is None:
        return _drop(db, job, cid, "Khách không muốn nhận tin" if cid in opted_out else
                     "Khách đã nhắn lại, đã mua hoặc shop đã xử lý", now)
    why = row["send"]["why"] or _blocked(db, conv, now)
    if why:
        return _drop(db, job, cid, why, now)
    morning = _morning(now)
    if morning is not None:
        if morning >= datetime.fromisoformat(row["send"]["until"]):
            return _drop(db, job, cid, "Hết thời hạn nhắn tin trước 8 giờ sáng", now)
        return _later(db, job, morning, "Chờ tới 8 giờ sáng")
    last = db.query(func.max(CrmFollowupSend.created_at)).filter(
        CrmFollowupSend.shop_id == shop.id, CrmFollowupSend.mode == "auto", CrmFollowupSend.status != "skipped").scalar()
    if last is not None and now - aware(last) < GAP:
        return _later(db, job, aware(last) + GAP, "Giãn cách giữa các tin")
    if quota_status(db, shop, now)["exhausted"]:
        return _drop(db, job, cid, "Shop đã hết lượt trả lời AI", now)
    log = followup_log.reserve(db, shop.id, cid, conv.id, data["key"], data["reason"], mode="auto",
                               approved_by=switch.changed_by, text=row["suggested_text"], now=now)
    if log is None:
        return _drop(db, job, cid, followups.CAPPED, now)
    if not followups.mark_done(db, shop.id, cid, data["key"]):
        followup_log.finish(db, log, "skipped", "Shop vừa xử lý khách này")
        job.status, job.detail = "skipped", log.detail
        db.commit()
        return "skipped"
    error = _deliver(db, shop, conv, row["suggested_text"], data["reason"], now)
    if error:
        job.status, job.detail = "failed", f"Nền tảng không nhận tin: {error}"[:255]
        followup_log.finish(db, log, "failed", error)
        followups.unmark(db, shop.id, cid, data["key"])  # the owner can still send it by hand
        return "failed"
    job.status, job.detail, job.sent_text, job.updated_at = "sent", "", row["suggested_text"], now
    _, low = consume(db, shop, now)  # an automatic message uses one AI reply, like every other one
    followup_log.finish(db, log, "sent")
    if low:
        emit(db, shop, "quota_warning", quota_status(db, shop, now))
    return "sent"
