"""Remaining application-module operations: projects, documents, inventory, agents, approvals."""

from __future__ import annotations

import secrets
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from ...auth import hash_key
from ...passwords import hash_password, validate_password, verify_password
from ..access import MEMBER_KEY_PREFIX
from ..crm.dashboard import build_dashboard, resolve_range
from ..knowledge import load_knowledge, save_knowledge
from ..models import Shop, ShopOrder, ShopOwnerChat, ShopPost
from ..shipping.models import ShopShipment
from ..skills.catalog import SKILLS
from ..skills.runner import run
from .models import (
    ShopApproval,
    ShopCustomAgent,
    ShopDocument,
    ShopInventoryMove,
    ShopMember,
    ShopNotification,
    ShopProject,
    ShopSkillRun,
    ShopTask,
    ShopWorkspaceSetting,
)
from .service import _iso, record_skill_run

DOC_KINDS = ("sop", "policy", "note", "decision")


def settings_for(db: Session, shop: Shop) -> ShopWorkspaceSetting:
    row = db.query(ShopWorkspaceSetting).filter(ShopWorkspaceSetting.shop_id == shop.id).first()
    if row is not None:
        return row
    row = ShopWorkspaceSetting(shop_id=shop.id, require_post_approval=False)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def record_stock_diff(db: Session, shop_id: int, before: dict[str, Any], after: dict[str, Any], reason: str) -> None:
    def stock_map(data: dict[str, Any]) -> dict[str, int]:
        out: dict[str, int] = {}
        for product in data.get("products") or []:
            name = str(product.get("name") or "").strip()
            stock = product.get("stock")
            if name and isinstance(stock, int):
                out[name] = stock
        return out

    old = stock_map(before)
    new = stock_map(after)
    changed = False
    for name, stock in new.items():
        previous = old.get(name)
        if previous == stock:
            continue
        delta = stock - previous if isinstance(previous, int) else stock
        db.add(ShopInventoryMove(
            shop_id=shop_id, product_name=name[:255], delta=delta, stock_after=stock, reason=reason[:255],
        ))
        changed = True
    if changed:
        db.commit()


def inventory(db: Session, shop: Shop) -> dict[str, Any]:
    knowledge = load_knowledge(db, shop.id)
    products = []
    for product in knowledge.get("products") or []:
        products.append({
            "name": product.get("name") or "",
            "stock": product.get("stock"),
            "price": product.get("price"),
        })
    moves = (
        db.query(ShopInventoryMove)
        .filter(ShopInventoryMove.shop_id == shop.id)
        .order_by(ShopInventoryMove.id.desc())
        .limit(80)
        .all()
    )
    return {
        "products": products,
        "moves": [
            {
                "id": row.id,
                "product_name": row.product_name,
                "delta": row.delta,
                "stock_after": row.stock_after,
                "reason": row.reason,
                "created_at": _iso(row.created_at),
            }
            for row in moves
        ],
    }


def adjust_stock(db: Session, shop: Shop, name: str, delta: int, reason: str) -> dict[str, Any]:
    knowledge = load_knowledge(db, shop.id)
    found = None
    for product in knowledge.get("products") or []:
        if (product.get("name") or "") == name:
            found = product
            break
    if found is None:
        raise KeyError(name)
    current = found.get("stock")
    base = current if isinstance(current, int) else 0
    found["stock"] = base + delta
    save_knowledge(db, shop.id, knowledge)
    return inventory(db, shop)


def fulfillment(db: Session, shop: Shop) -> dict[str, Any]:
    orders = (
        db.query(ShopOrder)
        .filter(ShopOrder.shop_id == shop.id, ShopOrder.source != "playground", ShopOrder.status != "canceled")
        .order_by(ShopOrder.id.desc())
        .limit(200)
        .all()
    )
    shipments = db.query(ShopShipment).filter(ShopShipment.shop_id == shop.id).all()
    by_order: dict[int, ShopShipment] = {}
    for row in shipments:
        by_order.setdefault(row.order_id, row)
    items = []
    for order in orders:
        ship = by_order.get(order.id)
        items.append({
            "order_id": order.id,
            "customer_name": order.customer_name,
            "status": order.status,
            "total_amount": order.total_amount,
            "address": order.address,
            "shipment_status": ship.status if ship else "",
            "tracking_code": ship.tracking_code if ship else "",
            "provider": ship.provider if ship else "",
        })
    return {"items": items}


def finance(db: Session, shop: Shop) -> dict[str, Any]:
    start, end = resolve_range(None, None)
    dash = build_dashboard(db, shop, start, end, "day")
    return {
        "range": dash["range"],
        "revenue": dash["kpis"].get("revenue"),
        "orders": dash["kpis"].get("orders"),
        "receivables": dash["receivables"],
        "payments": dash["payments"],
        "shipping": dash["shipping"],
    }


def memory(db: Session, shop: Shop) -> dict[str, Any]:
    docs = (
        db.query(ShopDocument)
        .filter(ShopDocument.shop_id == shop.id)
        .order_by(ShopDocument.id.desc())
        .limit(40)
        .all()
    )
    chats = (
        db.query(ShopOwnerChat)
        .filter(ShopOwnerChat.shop_id == shop.id)
        .order_by(ShopOwnerChat.id.desc())
        .limit(20)
        .all()
    )
    runs = (
        db.query(ShopSkillRun)
        .filter(ShopSkillRun.shop_id == shop.id)
        .order_by(ShopSkillRun.id.desc())
        .limit(20)
        .all()
    )
    approvals = (
        db.query(ShopApproval)
        .filter(ShopApproval.shop_id == shop.id)
        .order_by(ShopApproval.id.desc())
        .limit(20)
        .all()
    )
    return {
        "documents": [document_dict(row) for row in docs],
        "decisions": [
            {"id": f"chat-{row.id}", "kind": "assistant", "title": row.role, "detail": row.text, "at": _iso(row.created_at)}
            for row in chats
        ] + [
            {"id": f"run-{row.id}", "kind": "skill", "title": row.skill_key or "skill", "detail": row.reply or row.input_text, "at": _iso(row.created_at)}
            for row in runs
        ] + [
            {"id": f"approval-{row.id}", "kind": "approval", "title": row.title, "detail": row.status, "at": _iso(row.decided_at or row.created_at)}
            for row in approvals
        ],
    }


def project_dict(row: ShopProject, open_tasks: int = 0) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "detail": row.detail,
        "status": row.status,
        "due_at": _iso(row.due_at),
        "open_tasks": open_tasks,
        "created_at": _iso(row.created_at),
    }


def document_dict(row: ShopDocument) -> dict[str, Any]:
    return {
        "id": row.id,
        "title": row.title,
        "body": row.body,
        "kind": row.kind,
        "project_id": row.project_id,
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def agent_dict(row: ShopCustomAgent) -> dict[str, Any]:
    skill = SKILLS.get(row.skill_key)
    return {
        "id": row.id,
        "name": row.name,
        "purpose": row.purpose,
        "instructions": row.instructions,
        "skill_key": row.skill_key,
        "skill_name": skill.name if skill else "",
        "enabled": bool(row.enabled),
        "created_at": _iso(row.created_at),
    }


def notification_dict(row: ShopNotification) -> dict[str, Any]:
    return {
        "id": row.id,
        "kind": row.kind,
        "title": row.title,
        "body": row.body,
        "tab": row.tab,
        "read": row.read_at is not None,
        "created_at": _iso(row.created_at),
    }


def approval_dict(row: ShopApproval) -> dict[str, Any]:
    return {
        "id": row.id,
        "subject_type": row.subject_type,
        "subject_id": row.subject_id,
        "title": row.title,
        "status": row.status,
        "note": row.note,
        "created_at": _iso(row.created_at),
        "decided_at": _iso(row.decided_at),
    }


def notify(db: Session, shop: Shop, kind: str, title: str, body: str, tab: str) -> ShopNotification:
    row = ShopNotification(shop_id=shop.id, kind=kind, title=title[:255], body=body[:2000], tab=tab)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def post_needs_approval(db: Session, shop: Shop, post_id: int) -> bool:
    setting = settings_for(db, shop)
    if not setting.require_post_approval:
        return False
    approved = (
        db.query(ShopApproval)
        .filter(
            ShopApproval.shop_id == shop.id,
            ShopApproval.subject_type == "post",
            ShopApproval.subject_id == post_id,
            ShopApproval.status == "approved",
        )
        .first()
    )
    return approved is None


def issue_member_login(db: Session, member: ShopMember) -> str:
    raw = MEMBER_KEY_PREFIX + secrets.token_urlsafe(24)
    member.access_key_hash = hash_key(raw)
    member.access_key_prefix = raw[:12]
    member.status = "active"
    db.commit()
    return raw


def set_member_password(db: Session, member: ShopMember, password: str) -> None:
    member.password_hash = hash_password(validate_password(password))
    db.commit()


def login_member(db: Session, email: str, password: str, shop_id: int | None) -> tuple[ShopMember, str]:
    q = db.query(ShopMember).filter(ShopMember.email == email.strip(), ShopMember.role != "owner")
    if shop_id is not None:
        q = q.filter(ShopMember.shop_id == shop_id)
    matches = [row for row in q.all() if row.password_hash and verify_password(password, row.password_hash)]
    if not matches:
        raise PermissionError("invalid")
    if len(matches) > 1 and shop_id is None:
        raise LookupError("shop_id required")
    member = matches[0]
    if member.status not in ("active", "invited"):
        raise PermissionError("invalid")
    return member, issue_member_login(db, member)


def run_agent_task(db: Session, shop: Shop, task: ShopTask) -> dict[str, Any]:
    if not task.assignee_agent_id:
        raise ValueError("task has no agent")
    agent = db.get(ShopCustomAgent, task.assignee_agent_id)
    if agent is None or agent.shop_id != shop.id or not agent.enabled:
        raise ValueError("agent not found")
    if agent.skill_key not in SKILLS:
        raise ValueError("agent has no runnable skill")
    text = task.detail or task.title
    result = run(db, shop, text=text, skill=agent.skill_key)
    record_skill_run(db, shop, text, result)
    reply = "\n".join(str(x) for x in (result.get("replies") or [])) or str(result.get("reason") or "")
    task.detail = ((task.detail or "") + "\n\n" + f"{agent.name}: {reply}").strip()[:4000]
    db.commit()
    return {"task_id": task.id, "agent": agent_dict(agent), "result": result}
