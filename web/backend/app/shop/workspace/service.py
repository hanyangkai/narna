"""Application-workspace reads and writes built on existing shop data plus additive tables."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from ...models import Organization
from ..crm.models import CrmReminder
from ..knowledge import load_knowledge
from ..models import (
    Shop,
    ShopComment,
    ShopConversation,
    ShopMessage,
    ShopOrder,
    ShopPage,
    ShopPost,
)
from ..plans import aware
from ..skills.catalog import AGENTS, SKILLS
from .models import ShopAutomation, ShopAutomationRun, ShopMember, ShopSkillRun, ShopTask

ROLES = ("owner", "manager", "staff")
TRIGGERS = {
    "new_order": "Đơn hàng mới",
    "handoff": "Hội thoại cần người",
    "reminder_due": "Nhắc việc đến hạn",
    "low_stock": "Tồn kho thấp",
    "post_failed": "Bài đăng lỗi",
    "schedule": "Theo lịch",
}
ACTIONS = {
    "create_task": "Tạo việc nội bộ",
    "create_notification": "Gửi thông báo",
}
CONDITIONS = {
    "always": "Luôn chạy",
    "min_total": "Đơn từ số tiền",
    "max_stock": "Tồn kho tối đa",
}
PERMISSIONS = {
    "owner": ["Toàn quyền workspace, thành viên, gói và thanh toán"],
    "manager": ["Vận hành, nội dung, thương mại, đội ngũ AI, tự động hóa, phân tích"],
    "staff": ["Hộp thư, đơn hàng, việc nội bộ, khách hàng, tồn kho và giao hàng"],
}


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    value = aware(dt) or dt
    return value.isoformat()


def ensure_owner(db: Session, shop: Shop, org: Organization) -> ShopMember:
    row = (
        db.query(ShopMember)
        .filter(ShopMember.shop_id == shop.id, ShopMember.role == "owner")
        .order_by(ShopMember.id)
        .first()
    )
    if row is not None:
        return row
    row = ShopMember(
        shop_id=shop.id,
        name=org.name or shop.name,
        email=getattr(org, "email", "") or "",
        role="owner",
        status="active",
        note="Chủ tài khoản đang đăng nhập",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def member_dict(row: ShopMember) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "email": row.email,
        "role": row.role,
        "status": row.status,
        "note": row.note,
        "has_password": bool(row.password_hash),
        "access_key_prefix": row.access_key_prefix or "",
        "created_at": _iso(row.created_at),
    }


def task_dict(row: ShopTask, members: dict[int, ShopMember] | None = None) -> dict[str, Any]:
    assignee = None
    if row.assignee_id and members and row.assignee_id in members:
        assignee = members[row.assignee_id].name
    return {
        "id": row.id,
        "title": row.title,
        "detail": row.detail,
        "status": row.status,
        "due_at": _iso(row.due_at),
        "assignee_id": row.assignee_id,
        "assignee_name": assignee or "",
        "project_id": row.project_id,
        "assignee_agent_id": row.assignee_agent_id,
        "source": row.source,
        "created_at": _iso(row.created_at),
        "done_at": _iso(row.done_at),
    }


def automation_dict(row: ShopAutomation) -> dict[str, Any]:
    try:
        config = json.loads(row.config_json or "{}")
    except json.JSONDecodeError:
        config = {}
    return {
        "id": row.id,
        "name": row.name,
        "trigger": row.trigger,
        "trigger_label": TRIGGERS.get(row.trigger, row.trigger),
        "action": row.action,
        "action_label": ACTIONS.get(row.action, row.action),
        "enabled": bool(row.enabled),
        "config": config if isinstance(config, dict) else {},
        "created_at": _iso(row.created_at),
    }


def activity(db: Session, shop: Shop) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for order in (
        db.query(ShopOrder)
        .filter(ShopOrder.shop_id == shop.id, ShopOrder.source != "playground")
        .order_by(ShopOrder.id.desc())
        .limit(12)
    ):
        items.append({
            "id": f"order-{order.id}",
            "kind": "order",
            "title": f"Đơn #{order.id} · {order.customer_name or 'Khách'}",
            "detail": f"{order.status} · {order.total_amount:,}đ".replace(",", "."),
            "at": _iso(order.created_at),
            "tab": "orders",
        })
    for conv in (
        db.query(ShopConversation)
        .filter(
            ShopConversation.shop_id == shop.id,
            ShopConversation.status == "needs_human",
            ShopConversation.channel != "playground",
        )
        .order_by(ShopConversation.id.desc())
        .limit(8)
    ):
        items.append({
            "id": f"conv-{conv.id}",
            "kind": "handoff",
            "title": conv.customer_name or "Khách cần người",
            "detail": conv.handoff_reason or "Chuyển nhân viên",
            "at": _iso(conv.last_message_at),
            "tab": "inbox",
        })
    for post in (
        db.query(ShopPost)
        .filter(ShopPost.shop_id == shop.id, ShopPost.status.in_(("scheduled", "failed", "published")))
        .order_by(ShopPost.id.desc())
        .limit(8)
    ):
        items.append({
            "id": f"post-{post.id}",
            "kind": "post",
            "title": (post.message or "Bài đăng")[:80],
            "detail": post.status,
            "at": _iso(post.published_at or post.scheduled_at or post.created_at),
            "tab": "calendar" if post.status == "scheduled" else "social",
        })
    for rem in (
        db.query(CrmReminder)
        .filter(CrmReminder.shop_id == shop.id, CrmReminder.done_at.is_(None))
        .order_by(CrmReminder.due_at)
        .limit(8)
    ):
        items.append({
            "id": f"reminder-{rem.id}",
            "kind": "reminder",
            "title": rem.text or "Nhắc việc",
            "detail": "CRM",
            "at": _iso(rem.due_at),
            "tab": "ops",
        })
    for task in (
        db.query(ShopTask)
        .filter(ShopTask.shop_id == shop.id, ShopTask.status == "open")
        .order_by(ShopTask.id.desc())
        .limit(8)
    ):
        items.append({
            "id": f"task-{task.id}",
            "kind": "task",
            "title": task.title,
            "detail": "Việc nội bộ",
            "at": _iso(task.due_at or task.created_at),
            "tab": "tasks",
        })
    items.sort(key=lambda row: row["at"] or "", reverse=True)
    return items[:40]


def social_analytics(db: Session, shop: Shop) -> dict[str, Any]:
    since = datetime.now(timezone.utc) - timedelta(days=30)
    posts = db.query(ShopPost).filter(ShopPost.shop_id == shop.id).all()
    comments = db.query(ShopComment).filter(ShopComment.shop_id == shop.id).all()
    convs = (
        db.query(ShopConversation)
        .filter(ShopConversation.shop_id == shop.id, ShopConversation.channel != "playground")
        .all()
    )
    by_channel: dict[str, int] = {}
    for conv in convs:
        by_channel[conv.channel or "messenger"] = by_channel.get(conv.channel or "messenger", 0) + 1
    recent_comments = [c for c in comments if aware(c.created_at) and aware(c.created_at) >= since]
    return {
        "posts": {
            "total": len(posts),
            "draft": sum(1 for p in posts if p.status == "draft"),
            "scheduled": sum(1 for p in posts if p.status == "scheduled"),
            "published": sum(1 for p in posts if p.status == "published"),
            "failed": sum(1 for p in posts if p.status == "failed"),
        },
        "comments": {
            "total": len(comments),
            "replied": sum(1 for c in comments if c.status == "replied"),
            "needs_human": sum(1 for c in comments if c.status == "needs_human"),
            "last_30_days": len(recent_comments),
        },
        "inbox": {
            "conversations": len(convs),
            "needs_human": sum(1 for c in convs if c.status == "needs_human"),
            "by_channel": [{"channel": k, "count": v} for k, v in sorted(by_channel.items())],
        },
        "pages_connected": db.query(ShopPage).filter(ShopPage.shop_id == shop.id, ShopPage.status == "connected").count(),
    }


def workforce(db: Session, shop: Shop) -> dict[str, Any]:
    runs = (
        db.query(ShopSkillRun)
        .filter(ShopSkillRun.shop_id == shop.id)
        .order_by(ShopSkillRun.id.desc())
        .limit(30)
        .all()
    )
    replies = (
        db.query(ShopMessage, ShopConversation)
        .join(ShopConversation, ShopConversation.id == ShopMessage.conversation_id)
        .filter(ShopConversation.shop_id == shop.id, ShopMessage.role == "bot", ShopConversation.channel != "playground")
        .order_by(ShopMessage.id.desc())
        .limit(20)
        .all()
    )
    return {
        "agents": [{"key": key, "name": name, "skills": list(keys)} for key, name, keys in AGENTS],
        "skills": [
            {"key": skill.key, "name": skill.name, "agent": skill.agent, "trigger": skill.trigger}
            for skill in SKILLS.values()
        ],
        "runs": [
            {
                "id": row.id,
                "skill_key": row.skill_key,
                "agent": row.agent,
                "input_text": row.input_text,
                "status": row.status,
                "reply": row.reply,
                "created_at": _iso(row.created_at),
            }
            for row in runs
        ],
        "bot_replies": [
            {
                "id": msg.id,
                "conversation_id": conv.id,
                "customer_name": conv.customer_name,
                "channel": conv.channel,
                "text": msg.text,
                "created_at": _iso(msg.created_at),
            }
            for msg, conv in replies
        ],
    }


def record_skill_run(db: Session, shop: Shop, text: str, result: dict[str, Any]) -> None:
    skill = result.get("skill") if isinstance(result.get("skill"), dict) else {}
    replies = result.get("replies") if isinstance(result.get("replies"), list) else []
    row = ShopSkillRun(
        shop_id=shop.id,
        skill_key=str(skill.get("key") or result.get("skill") or ""),
        agent=str(skill.get("agent") or result.get("agent") or ""),
        input_text=(text or "")[:2000],
        status=str(result.get("status") or result.get("reason") or "ok"),
        reply="\n".join(str(x) for x in replies)[:4000],
    )
    db.add(row)
    db.commit()


def _config(row: ShopAutomation) -> dict[str, Any]:
    try:
        data = json.loads(row.config_json or "{}")
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _already(db: Session, automation_id: int, key: str) -> bool:
    return (
        db.query(ShopAutomationRun)
        .filter(ShopAutomationRun.automation_id == automation_id, ShopAutomationRun.dedupe_key == key)
        .first()
        is not None
    )


def _run_action(db: Session, shop: Shop, rule: ShopAutomation, trigger: str, key: str, title: str, detail: str) -> None:
    if _already(db, rule.id, key):
        return
    if rule.action == "create_notification":
        from .models import ShopNotification

        note = ShopNotification(
            shop_id=shop.id, kind=trigger, title=title[:255], body=detail[:2000], tab="automations",
        )
        db.add(note)
        db.flush()
        detail_ref = f"notification:{note.id}"
    else:
        task = ShopTask(shop_id=shop.id, title=title[:255], detail=detail, status="open", source=f"automation:{rule.id}")
        db.add(task)
        db.flush()
        detail_ref = f"task:{task.id}"
    db.add(ShopAutomationRun(
        shop_id=shop.id,
        automation_id=rule.id,
        trigger=trigger,
        action=rule.action,
        dedupe_key=key,
        status="ok",
        detail=detail_ref,
    ))
    db.commit()


def _condition_ok(rule: ShopAutomation, payload: dict[str, Any]) -> bool:
    config = _config(rule)
    condition = str(config.get("condition") or "always")
    if condition in ("", "always"):
        return True
    try:
        value = int(config.get("condition_value") or 0)
    except (TypeError, ValueError):
        value = 0
    if condition == "min_total":
        try:
            total = int(payload.get("total_amount") or 0)
        except (TypeError, ValueError):
            total = 0
        return total >= value
    if condition == "max_stock":
        stock = payload.get("stock")
        return isinstance(stock, int) and stock <= value
    return True


def apply_event(db: Session, shop: Shop, event: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    trigger = {"new_order": "new_order", "handoff": "handoff"}.get(event)
    if trigger is None:
        return None
    rules = (
        db.query(ShopAutomation)
        .filter(ShopAutomation.shop_id == shop.id, ShopAutomation.enabled.is_(True), ShopAutomation.trigger == trigger)
        .all()
    )
    fired = 0
    for rule in rules:
        if not _condition_ok(rule, payload):
            continue
        if trigger == "new_order":
            order_id = payload.get("order_id")
            key = f"order:{order_id}"
            title = _config(rule).get("task_title") or f"Xử lý đơn #{order_id}"
            detail = str(payload.get("customer_name") or "")
        else:
            conv_id = payload.get("conversation_id") or payload.get("psid") or ""
            key = f"handoff:{conv_id}:{payload.get('reason') or ''}"
            title = _config(rule).get("task_title") or f"Trả lời {payload.get('customer_name') or 'khách'}"
            detail = str(payload.get("reason") or payload.get("text") or "")
        _run_action(db, shop, rule, trigger, key[:128], str(title), detail)
        fired += 1
    return {"addon": "workspace_automation", "ok": True, "fired": fired} if fired else None


def evaluate_due(db: Session, shop: Shop) -> int:
    """Create tasks for time-based and state-based triggers. Safe to call on dashboard reads."""
    now = datetime.now(timezone.utc)
    fired = 0
    rules = db.query(ShopAutomation).filter(ShopAutomation.shop_id == shop.id, ShopAutomation.enabled.is_(True)).all()
    by_trigger: dict[str, list[ShopAutomation]] = {}
    for rule in rules:
        by_trigger.setdefault(rule.trigger, []).append(rule)

    for rem in db.query(CrmReminder).filter(CrmReminder.shop_id == shop.id, CrmReminder.done_at.is_(None)).all():
        due = aware(rem.due_at)
        if due is None or due > now:
            continue
        for rule in by_trigger.get("reminder_due", []):
            _run_action(db, shop, rule, "reminder_due", f"reminder:{rem.id}", rule.name or "Nhắc việc đến hạn", rem.text)
            fired += 1

    knowledge = load_knowledge(db, shop.id)
    for rule in by_trigger.get("low_stock", []):
        threshold = _config(rule).get("stock_threshold", 3)
        try:
            threshold_n = int(threshold)
        except (TypeError, ValueError):
            threshold_n = 3
        for product in knowledge.get("products") or []:
            stock = product.get("stock")
            if not isinstance(stock, int) or stock > threshold_n:
                continue
            name = product.get("name") or "Sản phẩm"
            if not _condition_ok(rule, {"stock": stock}):
                continue
            _run_action(
                db, shop, rule, "low_stock", f"stock:{name}:{stock}",
                _config(rule).get("task_title") or f"Bổ sung {name}",
                f"Tồn {stock}",
            )
            fired += 1

    from zoneinfo import ZoneInfo

    local = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    for rule in by_trigger.get("schedule", []):
        config = _config(rule)
        every = str(config.get("every") or "day")
        try:
            hour = int(config.get("hour") if config.get("hour") is not None else 8)
        except (TypeError, ValueError):
            hour = 8
        if every == "hour":
            key = local.strftime("schedule:%Y-%m-%dT%H")
        else:
            if local.hour < hour:
                continue
            key = local.strftime("schedule:%Y-%m-%d")
        _run_action(
            db, shop, rule, "schedule", key,
            config.get("task_title") or rule.name or "Việc theo lịch",
            f"Lịch {every}",
        )
        fired += 1

    for post in db.query(ShopPost).filter(ShopPost.shop_id == shop.id, ShopPost.status == "failed").all():
        for rule in by_trigger.get("post_failed", []):
            _run_action(
                db, shop, rule, "post_failed", f"post:{post.id}",
                _config(rule).get("task_title") or "Sửa bài đăng lỗi",
                (post.error or post.message or "")[:500],
            )
            fired += 1
    return fired


def dispatch_automation(db: Session, shop: Shop, event: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    return apply_event(db, shop, event, payload)
