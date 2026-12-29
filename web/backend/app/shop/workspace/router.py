"""Workspace API for the application shell. Mounted under /v1/shop."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..access import get_shop_org
from ...database import get_db
from ...models import Organization
from .. import addons as addon_registry
from ..channels import registry as channel_registry
from ..channels.marketplace.models import ShopMpAccount
from ..channels.tiktok_shop.connection import connections_for_shop, connection_dict
from ..models import Shop
from ..shipping import service as shipping_service
from . import service
from .models import ShopAutomation, ShopAutomationRun, ShopMember, ShopProductSku, ShopTask

router = APIRouter(prefix="/v1/shop", tags=["shop-workspace"])


def _shop(db: Session, org: Organization, shop_id: int) -> Shop:
    shop = db.get(Shop, shop_id)
    if shop is None or shop.org_id != org.id:
        raise HTTPException(status_code=404, detail="shop not found")
    return shop


class ShopPatch(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class MemberBody(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    email: str = Field(default="", max_length=255)
    role: str = "staff"
    status: str = "active"
    note: str = Field(default="", max_length=255)


class MemberPatch(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    email: str | None = Field(default=None, max_length=255)
    role: str | None = None
    status: str | None = None
    note: str | None = Field(default=None, max_length=255)


class TaskBody(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    detail: str = Field(default="", max_length=4000)
    due_at: datetime | None = None
    assignee_id: int | None = None
    project_id: int | None = None
    assignee_agent_id: int | None = None


class TaskPatch(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    detail: str | None = Field(default=None, max_length=4000)
    status: str | None = None
    due_at: datetime | None = None
    assignee_id: int | None = None
    project_id: int | None = None
    assignee_agent_id: int | None = None


class AutomationBody(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    trigger: str
    action: str = "create_task"
    enabled: bool = True
    config: dict[str, Any] | None = None


class AutomationPatch(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    enabled: bool | None = None
    config: dict[str, Any] | None = None


def _members_map(db: Session, shop: Shop) -> dict[int, ShopMember]:
    return {m.id: m for m in db.query(ShopMember).filter(ShopMember.shop_id == shop.id)}


@router.patch("/shops/{shop_id}")
def patch_shop(shop_id: int, body: ShopPatch, org: Organization = Depends(get_shop_org),
               db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    shop.name = body.name.strip()
    db.commit()
    from ..router import shop_dict
    return {"shop": shop_dict(shop)}


class SkuBody(BaseModel):
    skus: dict[str, str] = Field(default_factory=dict)


@router.get("/shops/{shop_id}/product-skus")
def get_skus(shop_id: int, org: Organization = Depends(get_shop_org),
             db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    rows = db.query(ShopProductSku).filter(ShopProductSku.shop_id == shop.id).all()
    return {"skus": {row.name: row.sku for row in rows}}


@router.put("/shops/{shop_id}/product-skus")
def put_skus(shop_id: int, body: SkuBody, org: Organization = Depends(get_shop_org),
             db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    db.query(ShopProductSku).filter(ShopProductSku.shop_id == shop.id).delete()
    for name, sku in body.skus.items():
        clean_name = str(name).strip()[:255]
        clean_sku = str(sku).strip()[:64]
        if clean_name and clean_sku:
            db.add(ShopProductSku(shop_id=shop.id, name=clean_name, sku=clean_sku))
    db.commit()
    rows = db.query(ShopProductSku).filter(ShopProductSku.shop_id == shop.id).all()
    return {"skus": {row.name: row.sku for row in rows}}


@router.get("/shops/{shop_id}/activity")
def get_activity(shop_id: int, org: Organization = Depends(get_shop_org),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    service.evaluate_due(db, shop)
    return {"items": service.activity(db, shop)}


@router.get("/shops/{shop_id}/members")
def list_members(shop_id: int, org: Organization = Depends(get_shop_org),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    service.ensure_owner(db, shop, org)
    rows = db.query(ShopMember).filter(ShopMember.shop_id == shop.id).order_by(ShopMember.id).all()
    return {
        "members": [service.member_dict(m) for m in rows],
        "permissions": service.PERMISSIONS,
        "login_note": "Chủ shop đăng nhập bằng tài khoản hiện có. Thành viên đăng nhập bằng email và mật khẩu do chủ shop cấp.",
    }


@router.post("/shops/{shop_id}/members")
def create_member(shop_id: int, body: MemberBody, org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    from ..plans import plan_spec
    from ..models import Shop as ShopModel

    shop = _shop(db, org, shop_id)
    service.ensure_owner(db, shop, org)
    if body.role not in service.ROLES or body.role == "owner":
        raise HTTPException(status_code=422, detail="role must be manager or staff")
    if body.status not in ("active", "invited"):
        raise HTTPException(status_code=422, detail="invalid status")
    # Seats are account-wide (owner counts).
    max_staff = int(plan_spec(shop)["max_staff"])
    shop_ids = [r[0] for r in db.query(ShopModel.id).filter(ShopModel.org_id == shop.org_id).all()]
    active = (
        db.query(ShopMember)
        .filter(ShopMember.shop_id.in_(shop_ids), ShopMember.status.in_(("active", "invited")))
        .count()
    )
    if active >= max_staff:
        raise HTTPException(
            status_code=402,
            detail=f"Gói hiện tại cho phép tối đa {max_staff} chỗ ngồi. Nâng cấp giúp bạn nhé.",
        )
    row = ShopMember(
        shop_id=shop.id, name=body.name.strip(), email=body.email.strip(),
        role=body.role, status=body.status, note=body.note.strip(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"member": service.member_dict(row)}


@router.patch("/shops/{shop_id}/members/{member_id}")
def patch_member(shop_id: int, member_id: int, body: MemberPatch, org: Organization = Depends(get_shop_org),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    row = db.get(ShopMember, member_id)
    if row is None or row.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="member not found")
    if row.role == "owner" and body.role and body.role != "owner":
        raise HTTPException(status_code=422, detail="owner role cannot be changed")
    if body.role is not None:
        if row.role != "owner" and body.role not in ("manager", "staff"):
            raise HTTPException(status_code=422, detail="role must be manager or staff")
        if row.role != "owner":
            row.role = body.role
    if body.status is not None:
        if body.status not in ("active", "invited"):
            raise HTTPException(status_code=422, detail="invalid status")
        row.status = body.status
    if body.name is not None and body.name.strip():
        row.name = body.name.strip()
    if body.email is not None:
        row.email = body.email.strip()
    if body.note is not None:
        row.note = body.note.strip()
    db.commit()
    return {"member": service.member_dict(row)}


@router.delete("/shops/{shop_id}/members/{member_id}")
def delete_member(shop_id: int, member_id: int, org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    row = db.get(ShopMember, member_id)
    if row is None or row.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="member not found")
    if row.role == "owner":
        raise HTTPException(status_code=422, detail="owner cannot be removed")
    db.query(ShopTask).filter(ShopTask.assignee_id == row.id).update({ShopTask.assignee_id: None})
    db.delete(row)
    db.commit()
    return {"deleted": True}


@router.get("/shops/{shop_id}/tasks")
def list_tasks(shop_id: int, status: str | None = None, org: Organization = Depends(get_shop_org),
               db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    q = db.query(ShopTask).filter(ShopTask.shop_id == shop.id)
    if status in ("open", "done"):
        q = q.filter(ShopTask.status == status)
    rows = q.order_by(ShopTask.id.desc()).limit(200).all()
    members = _members_map(db, shop)
    return {"tasks": [service.task_dict(t, members) for t in rows]}


@router.post("/shops/{shop_id}/tasks")
def create_task(shop_id: int, body: TaskBody, org: Organization = Depends(get_shop_org),
                db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    if body.assignee_id is not None:
        member = db.get(ShopMember, body.assignee_id)
        if member is None or member.shop_id != shop.id:
            raise HTTPException(status_code=422, detail="assignee not found")
    if body.project_id is not None:
        from .models import ShopProject
        project = db.get(ShopProject, body.project_id)
        if project is None or project.shop_id != shop.id:
            raise HTTPException(status_code=422, detail="project not found")
    if body.assignee_agent_id is not None:
        from .models import ShopCustomAgent
        agent = db.get(ShopCustomAgent, body.assignee_agent_id)
        if agent is None or agent.shop_id != shop.id:
            raise HTTPException(status_code=422, detail="agent not found")
    row = ShopTask(
        shop_id=shop.id, title=body.title.strip(), detail=body.detail.strip(),
        due_at=body.due_at, assignee_id=body.assignee_id, project_id=body.project_id,
        assignee_agent_id=body.assignee_agent_id, source="manual",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"task": service.task_dict(row, _members_map(db, shop))}


@router.patch("/shops/{shop_id}/tasks/{task_id}")
def patch_task(shop_id: int, task_id: int, body: TaskPatch, org: Organization = Depends(get_shop_org),
               db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    row = db.get(ShopTask, task_id)
    if row is None or row.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="task not found")
    if body.title is not None and body.title.strip():
        row.title = body.title.strip()
    if body.detail is not None:
        row.detail = body.detail.strip()
    if body.status is not None:
        if body.status not in ("open", "done"):
            raise HTTPException(status_code=422, detail="invalid status")
        row.status = body.status
        row.done_at = datetime.now(timezone.utc) if body.status == "done" else None
    if body.due_at is not None:
        row.due_at = body.due_at
    if body.assignee_id is not None:
        if body.assignee_id == 0:
            row.assignee_id = None
        else:
            member = db.get(ShopMember, body.assignee_id)
            if member is None or member.shop_id != shop.id:
                raise HTTPException(status_code=422, detail="assignee not found")
            row.assignee_id = body.assignee_id
    if body.project_id is not None:
        if body.project_id == 0:
            row.project_id = None
        else:
            from .models import ShopProject
            project = db.get(ShopProject, body.project_id)
            if project is None or project.shop_id != shop.id:
                raise HTTPException(status_code=422, detail="project not found")
            row.project_id = body.project_id
    if body.assignee_agent_id is not None:
        if body.assignee_agent_id == 0:
            row.assignee_agent_id = None
        else:
            from .models import ShopCustomAgent
            agent = db.get(ShopCustomAgent, body.assignee_agent_id)
            if agent is None or agent.shop_id != shop.id:
                raise HTTPException(status_code=422, detail="agent not found")
            row.assignee_agent_id = body.assignee_agent_id
    db.commit()
    return {"task": service.task_dict(row, _members_map(db, shop))}


@router.get("/shops/{shop_id}/automations")
def list_automations(shop_id: int, org: Organization = Depends(get_shop_org),
                     db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    service.evaluate_due(db, shop)
    rules = db.query(ShopAutomation).filter(ShopAutomation.shop_id == shop.id).order_by(ShopAutomation.id.desc()).all()
    runs = (
        db.query(ShopAutomationRun)
        .filter(ShopAutomationRun.shop_id == shop.id)
        .order_by(ShopAutomationRun.id.desc())
        .limit(30)
        .all()
    )
    return {
        "triggers": [{"key": k, "label": v} for k, v in service.TRIGGERS.items()],
        "actions": [{"key": k, "label": v} for k, v in service.ACTIONS.items()],
        "conditions": [{"key": k, "label": v} for k, v in service.CONDITIONS.items()],
        "automations": [service.automation_dict(r) for r in rules],
        "runs": [
            {
                "id": run.id,
                "automation_id": run.automation_id,
                "trigger": run.trigger,
                "action": run.action,
                "status": run.status,
                "detail": run.detail,
                "created_at": service._iso(run.created_at),
            }
            for run in runs
        ],
    }


@router.post("/shops/{shop_id}/automations")
def create_automation(shop_id: int, body: AutomationBody, org: Organization = Depends(get_shop_org),
                      db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    if body.trigger not in service.TRIGGERS:
        raise HTTPException(status_code=422, detail="unknown trigger")
    if body.action not in service.ACTIONS:
        raise HTTPException(status_code=422, detail="unknown action")
    row = ShopAutomation(
        shop_id=shop.id, name=body.name.strip(), trigger=body.trigger, action=body.action,
        enabled=body.enabled, config_json=json.dumps(body.config or {}, ensure_ascii=False),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    service.evaluate_due(db, shop)
    return {"automation": service.automation_dict(row)}


@router.patch("/shops/{shop_id}/automations/{automation_id}")
def patch_automation(shop_id: int, automation_id: int, body: AutomationPatch,
                     org: Organization = Depends(get_shop_org),
                     db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    row = db.get(ShopAutomation, automation_id)
    if row is None or row.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="automation not found")
    if body.name is not None and body.name.strip():
        row.name = body.name.strip()
    if body.enabled is not None:
        row.enabled = body.enabled
    if body.config is not None:
        row.config_json = json.dumps(body.config, ensure_ascii=False)
    db.commit()
    return {"automation": service.automation_dict(row)}


@router.get("/shops/{shop_id}/workforce")
def get_workforce(shop_id: int, org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return service.workforce(db, shop)


@router.get("/shops/{shop_id}/analytics/social")
def get_social_analytics(shop_id: int, org: Organization = Depends(get_shop_org),
                         db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return service.social_analytics(db, shop)


@router.get("/shops/{shop_id}/integrations/health")
def get_health(shop_id: int, org: Organization = Depends(get_shop_org),
               db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    channels = []
    for item in channel_registry.manifest(db, shop):
        channels.append({
            "key": item.get("key"),
            "title": item.get("title") or item.get("key"),
            "status": item.get("status") or "not_connected",
            "accounts": len(item.get("accounts") or []),
        })
    marketplaces = []
    for channel in ("shopee", "lazada"):
        accounts = db.query(ShopMpAccount).filter(ShopMpAccount.shop_id == shop.id, ShopMpAccount.channel == channel).all()
        marketplaces.append({
            "key": channel,
            "title": channel.title(),
            "status": "connected" if any(a.status == "connected" for a in accounts) else ("attention" if accounts else "not_connected"),
            "accounts": len(accounts),
        })
    tiktok = connection_dict_safe(db, shop)
    shipping = [
        {"key": c.get("provider"), "title": c.get("title") or c.get("provider"), "status": c.get("status") or "connected"}
        for c in (shipping_service.connection_dict(row) for row in shipping_service.list_connections(db, shop))
    ]
    addons = [
        {"key": a.get("key"), "title": a.get("title") or a.get("name") or a.get("key"), "status": "enabled" if a.get("enabled") else "disabled"}
        for a in addon_registry.list_for_shop(db, shop)
    ]
    return {"channels": channels, "marketplaces": marketplaces, "tiktok": tiktok, "shipping": shipping, "addons": addons}


def connection_dict_safe(db: Session, shop: Shop) -> list[dict[str, Any]]:
    try:
        return [
            {"key": "tiktok", "title": row.get("shop_name") or "TikTok Shop", "status": row.get("status") or "connected"}
            for row in (connection_dict(c) for c in connections_for_shop(db, shop))
        ]
    except Exception:  # noqa: BLE001 — health board stays up if a connector payload changes
        return []
