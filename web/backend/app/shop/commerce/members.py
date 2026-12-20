"""Organization members and roles for the shop workspace."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ...account import normalize_email
from ...models import Organization, OrgMember
from ...passwords import hash_password, validate_password

ROLES = {"admin", "operator", "viewer"}
WRITE_ROLES = {"owner", "admin", "operator"}
ADMIN_ROLES = {"owner", "admin"}


def member_dict(row: OrgMember) -> dict[str, Any]:
    return {"id": row.id, "email": row.email, "role": row.role, "status": row.status}


def list_members(db: Session, org: Organization) -> list[dict[str, Any]]:
    rows = db.query(OrgMember).filter(OrgMember.org_id == org.id).order_by(OrgMember.id.asc()).all()
    return [member_dict(row) for row in rows]


def add_member(db: Session, org: Organization, *, email: str, password: str, role: str) -> OrgMember:
    norm = normalize_email(email)
    if not norm or "@" not in norm:
        raise HTTPException(status_code=400, detail="valid email required")
    if role not in ROLES:
        raise HTTPException(status_code=400, detail="role must be admin, operator, or viewer")
    if org.email and normalize_email(org.email) == norm:
        raise HTTPException(status_code=409, detail="owner email already belongs to this organization")
    if db.query(Organization).filter(Organization.email == norm).first() is not None:
        raise HTTPException(status_code=409, detail="email already belongs to an organization")
    if db.query(OrgMember).filter(OrgMember.email == norm).first() is not None:
        raise HTTPException(status_code=409, detail="email already belongs to a member")
    try:
        validate_password(password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    row = OrgMember(org_id=org.id, email=norm, password_hash=hash_password(password), role=role, status="active")
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def deactivate_member(db: Session, org: Organization, member_id: int) -> OrgMember:
    row = db.get(OrgMember, member_id)
    if row is None or row.org_id != org.id:
        raise HTTPException(status_code=404, detail="member not found")
    row.status = "disabled"
    db.commit()
    db.refresh(row)
    return row
