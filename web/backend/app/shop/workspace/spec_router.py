"""HTTP routes for the remaining application modules. Mounted under /v1/shop."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...database import get_db
from ...models import Organization
from ..access import get_shop_org, member_from_request
from ..models import Shop, ShopPost
from ..services.facebook import pages as pages_service
from ..skills.catalog import SKILLS
from . import service, spec_ops
from .models import (
    ShopApproval,
    ShopCustomAgent,
    ShopDocument,
    ShopMember,
    ShopNotification,
    ShopProject,
    ShopTask,
)

router = APIRouter(prefix="/v1/shop", tags=["shop-workspace-spec"])


def _shop(db: Session, org: Organization, shop_id: int) -> Shop:
    shop = db.get(Shop, shop_id)
    if shop is None or shop.org_id != org.id:
        raise HTTPException(status_code=404, detail="shop not found")
    return shop


class MemberLogin(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=64)
    shop_id: int | None = None


class PasswordBody(BaseModel):
    password: str = Field(min_length=8, max_length=64)


class ProjectBody(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    detail: str = Field(default="", max_length=4000)
    due_at: datetime | None = None


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    detail: str | None = Field(default=None, max_length=4000)
    status: str | None = None
    due_at: datetime | None = None


class DocumentBody(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    body: str = Field(default="", max_length=20000)
    kind: str = "note"
    project_id: int | None = None


class DocumentPatch(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    body: str | None = Field(default=None, max_length=20000)
    kind: str | None = None


class StockBody(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    delta: int
    reason: str = Field(default="Điều chỉnh tồn", max_length=255)


class AgentBody(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    purpose: str = Field(default="", max_length=255)
    instructions: str = Field(default="", max_length=4000)
    skill_key: str = Field(min_length=1, max_length=32)
    enabled: bool = True


class AgentPatch(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    purpose: str | None = Field(default=None, max_length=255)
    instructions: str | None = Field(default=None, max_length=4000)
    skill_key: str | None = None
    enabled: bool | None = None


class ApprovalBody(BaseModel):
    post_id: int
    note: str = Field(default="", max_length=2000)


class DecisionBody(BaseModel):
    status: str
    note: str = Field(default="", max_length=2000)


class SettingBody(BaseModel):
    require_post_approval: bool


@router.post("/member-login")
def member_login(body: MemberLogin, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        member, key = spec_ops.login_member(db, body.email, body.password, body.shop_id)
    except LookupError as exc:
        raise HTTPException(status_code=409, detail="shop_id required") from exc
    except (PermissionError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="invalid member login") from exc
    return {
        "apiKey": key,
        "shopId": member.shop_id,
        "member": service.member_dict(member),
    }


@router.get("/shops/{shop_id}/session")
def session(shop_id: int, request: Request, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    member = member_from_request(request, db)
    setting = spec_ops.settings_for(db, shop)
    return {
        "role": member.role if member else "owner",
        "member": service.member_dict(member) if member else None,
        "email": (member.email if member else None) or getattr(org, "email", None),
        "require_post_approval": bool(setting.require_post_approval),
        "permissions": service.PERMISSIONS,
    }


@router.put("/shops/{shop_id}/session/settings")
def put_settings(shop_id: int, body: SettingBody, org: Organization = Depends(get_shop_org),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    row = spec_ops.settings_for(db, shop)
    row.require_post_approval = body.require_post_approval
    db.commit()
    return {"require_post_approval": bool(row.require_post_approval)}


@router.post("/shops/{shop_id}/members/{member_id}/password")
def set_password(shop_id: int, member_id: int, body: PasswordBody, org: Organization = Depends(get_shop_org),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    row = db.get(ShopMember, member_id)
    if row is None or row.shop_id != shop.id or row.role == "owner":
        raise HTTPException(status_code=404, detail="member not found")
    try:
        spec_ops.set_member_password(db, row, body.password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    row.status = "active"
    db.commit()
    return {"member": service.member_dict(row)}


@router.post("/shops/{shop_id}/members/{member_id}/access-key")
def issue_key(shop_id: int, member_id: int, org: Organization = Depends(get_shop_org),
              db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    row = db.get(ShopMember, member_id)
    if row is None or row.shop_id != shop.id or row.role == "owner":
        raise HTTPException(status_code=404, detail="member not found")
    if not row.password_hash:
        raise HTTPException(status_code=422, detail="set a password first")
    key = spec_ops.issue_member_login(db, row)
    return {"apiKey": key, "member": service.member_dict(row)}


@router.get("/shops/{shop_id}/projects")
def list_projects(shop_id: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    rows = db.query(ShopProject).filter(ShopProject.shop_id == shop.id).order_by(ShopProject.id.desc()).all()
    out = []
    for row in rows:
        open_tasks = db.query(ShopTask).filter(ShopTask.shop_id == shop.id, ShopTask.project_id == row.id, ShopTask.status == "open").count()
        out.append(spec_ops.project_dict(row, open_tasks))
    return {"projects": out}


@router.post("/shops/{shop_id}/projects")
def create_project(shop_id: int, body: ProjectBody, org: Organization = Depends(get_shop_org),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    row = ShopProject(shop_id=shop.id, name=body.name.strip(), detail=body.detail.strip(), due_at=body.due_at)
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"project": spec_ops.project_dict(row)}


@router.patch("/shops/{shop_id}/projects/{project_id}")
def patch_project(shop_id: int, project_id: int, body: ProjectPatch, org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    row = db.get(ShopProject, project_id)
    if row is None or row.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="project not found")
    if body.name is not None and body.name.strip():
        row.name = body.name.strip()
    if body.detail is not None:
        row.detail = body.detail.strip()
    if body.status is not None:
        if body.status not in ("open", "done"):
            raise HTTPException(status_code=422, detail="invalid status")
        row.status = body.status
    if body.due_at is not None:
        row.due_at = body.due_at
    db.commit()
    return {"project": spec_ops.project_dict(row)}


@router.get("/shops/{shop_id}/documents")
def list_documents(shop_id: int, kind: str | None = None, org: Organization = Depends(get_shop_org),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    q = db.query(ShopDocument).filter(ShopDocument.shop_id == shop.id)
    if kind in spec_ops.DOC_KINDS:
        q = q.filter(ShopDocument.kind == kind)
    rows = q.order_by(ShopDocument.id.desc()).limit(200).all()
    return {"documents": [spec_ops.document_dict(row) for row in rows]}


@router.post("/shops/{shop_id}/documents")
def create_document(shop_id: int, body: DocumentBody, org: Organization = Depends(get_shop_org),
                    db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    if body.kind not in spec_ops.DOC_KINDS:
        raise HTTPException(status_code=422, detail="invalid kind")
    if body.project_id is not None:
        project = db.get(ShopProject, body.project_id)
        if project is None or project.shop_id != shop.id:
            raise HTTPException(status_code=422, detail="project not found")
    row = ShopDocument(
        shop_id=shop.id, title=body.title.strip(), body=body.body, kind=body.kind, project_id=body.project_id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"document": spec_ops.document_dict(row)}


@router.patch("/shops/{shop_id}/documents/{document_id}")
def patch_document(shop_id: int, document_id: int, body: DocumentPatch, org: Organization = Depends(get_shop_org),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    row = db.get(ShopDocument, document_id)
    if row is None or row.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="document not found")
    if body.title is not None and body.title.strip():
        row.title = body.title.strip()
    if body.body is not None:
        row.body = body.body
    if body.kind is not None:
        if body.kind not in spec_ops.DOC_KINDS:
            raise HTTPException(status_code=422, detail="invalid kind")
        row.kind = body.kind
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"document": spec_ops.document_dict(row)}


@router.get("/shops/{shop_id}/inventory")
def get_inventory(shop_id: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    return spec_ops.inventory(db, _shop(db, org, shop_id))


@router.post("/shops/{shop_id}/inventory/adjust")
def adjust_inventory(shop_id: int, body: StockBody, org: Organization = Depends(get_shop_org),
                     db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    if body.delta == 0:
        raise HTTPException(status_code=422, detail="delta required")
    try:
        return spec_ops.adjust_stock(db, shop, body.name.strip(), body.delta, body.reason.strip() or "Điều chỉnh tồn")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="product not found") from exc


@router.get("/shops/{shop_id}/fulfillment")
def get_fulfillment(shop_id: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    return spec_ops.fulfillment(db, _shop(db, org, shop_id))


@router.get("/shops/{shop_id}/analytics/finance")
def get_finance(shop_id: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    return spec_ops.finance(db, _shop(db, org, shop_id))


@router.get("/shops/{shop_id}/memory")
def get_memory(shop_id: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    return spec_ops.memory(db, _shop(db, org, shop_id))


@router.get("/shops/{shop_id}/agents")
def list_agents(shop_id: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    rows = db.query(ShopCustomAgent).filter(ShopCustomAgent.shop_id == shop.id).order_by(ShopCustomAgent.id.desc()).all()
    return {
        "agents": [spec_ops.agent_dict(row) for row in rows],
        "skills": [{"key": skill.key, "name": skill.name, "agent": skill.agent} for skill in SKILLS.values()],
    }


@router.post("/shops/{shop_id}/agents")
def create_agent(shop_id: int, body: AgentBody, org: Organization = Depends(get_shop_org),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    if body.skill_key not in SKILLS:
        raise HTTPException(status_code=422, detail="unknown skill")
    row = ShopCustomAgent(
        shop_id=shop.id, name=body.name.strip(), purpose=body.purpose.strip(),
        instructions=body.instructions.strip(), skill_key=body.skill_key, enabled=body.enabled,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"agent": spec_ops.agent_dict(row)}


@router.patch("/shops/{shop_id}/agents/{agent_id}")
def patch_agent(shop_id: int, agent_id: int, body: AgentPatch, org: Organization = Depends(get_shop_org),
                db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    row = db.get(ShopCustomAgent, agent_id)
    if row is None or row.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="agent not found")
    if body.name is not None and body.name.strip():
        row.name = body.name.strip()
    if body.purpose is not None:
        row.purpose = body.purpose.strip()
    if body.instructions is not None:
        row.instructions = body.instructions.strip()
    if body.skill_key is not None:
        if body.skill_key not in SKILLS:
            raise HTTPException(status_code=422, detail="unknown skill")
        row.skill_key = body.skill_key
    if body.enabled is not None:
        row.enabled = body.enabled
    db.commit()
    return {"agent": spec_ops.agent_dict(row)}


@router.post("/shops/{shop_id}/tasks/{task_id}/run-agent")
def run_task_agent(shop_id: int, task_id: int, org: Organization = Depends(get_shop_org),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    task = db.get(ShopTask, task_id)
    if task is None or task.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="task not found")
    try:
        return spec_ops.run_agent_task(db, shop, task)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/shops/{shop_id}/notifications")
def list_notifications(shop_id: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    rows = (
        db.query(ShopNotification)
        .filter(ShopNotification.shop_id == shop.id)
        .order_by(ShopNotification.id.desc())
        .limit(40)
        .all()
    )
    return {
        "notifications": [spec_ops.notification_dict(row) for row in rows],
        "unread": sum(1 for row in rows if row.read_at is None),
    }


@router.post("/shops/{shop_id}/notifications/{notification_id}/read")
def read_notification(shop_id: int, notification_id: int, org: Organization = Depends(get_shop_org),
                      db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    row = db.get(ShopNotification, notification_id)
    if row is None or row.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="notification not found")
    row.read_at = datetime.now(timezone.utc)
    db.commit()
    return {"notification": spec_ops.notification_dict(row)}


@router.get("/shops/{shop_id}/approvals")
def list_approvals(shop_id: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    rows = db.query(ShopApproval).filter(ShopApproval.shop_id == shop.id).order_by(ShopApproval.id.desc()).limit(80).all()
    drafts = db.query(ShopPost).filter(ShopPost.shop_id == shop.id, ShopPost.status == "draft").order_by(ShopPost.id.desc()).limit(40).all()
    ids = [row.subject_id for row in rows if row.subject_type == "post"]
    posts = {post.id: post for post in db.query(ShopPost).filter(ShopPost.shop_id == shop.id, ShopPost.id.in_(ids))}

    def with_post(row: ShopApproval) -> dict[str, Any]:
        post = posts.get(row.subject_id) if row.subject_type == "post" else None
        shown = {"id": post.id, "message": post.message, "status": post.status, "error": post.error} if post else None
        return {**spec_ops.approval_dict(row), "post": shown}

    return {
        "approvals": [with_post(row) for row in rows],
        "drafts": [{"id": post.id, "message": post.message, "status": post.status} for post in drafts],
        "require_post_approval": bool(spec_ops.settings_for(db, shop).require_post_approval),
    }


@router.post("/shops/{shop_id}/approvals")
def submit_approval(shop_id: int, body: ApprovalBody, org: Organization = Depends(get_shop_org),
                    db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    post = db.get(ShopPost, body.post_id)
    if post is None or post.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="post not found")
    row = ShopApproval(
        shop_id=shop.id, subject_type="post", subject_id=post.id,
        title=(post.message or "Bài đăng")[:255], status="pending", note=body.note.strip(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    spec_ops.notify(db, shop, "approval", "Bài chờ duyệt", row.title, "approvals")
    return {"approval": spec_ops.approval_dict(row)}


@router.post("/shops/{shop_id}/approvals/{approval_id}/decide")
def decide_approval(shop_id: int, approval_id: int, body: DecisionBody, org: Organization = Depends(get_shop_org),
                    db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    row = db.get(ShopApproval, approval_id)
    if row is None or row.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="approval not found")
    if body.status not in ("approved", "rejected"):
        raise HTTPException(status_code=422, detail="invalid status")
    if body.status == "approved" and row.subject_type == "post":
        post = db.get(ShopPost, row.subject_id)
        if post is not None and post.shop_id == shop.id:
            pages_service.check_blanks(post.message)
    row.status = body.status
    row.note = body.note.strip() or row.note
    row.decided_at = datetime.now(timezone.utc)
    db.commit()
    spec_ops.notify(db, shop, "approval", "Đã xử lý duyệt", f"{row.title}: {row.status}", "approvals")
    return {"approval": spec_ops.approval_dict(row)}
