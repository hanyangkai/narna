"""Give other NARNA accounts access to one thing: an app, a document, a sheet, a deck.

The owner makes an invite link for one person. It works once: the account that opens it first gets the access.
A module that owns a kind of thing registers it in KINDS and asks `role_for` before it shows or changes one.
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any, NamedTuple

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import DateTime, Integer, String, Text, update
from sqlalchemy.orm import Mapped, Session, mapped_column

from .auth import get_org_optional
from .database import Base, get_db
from .mail import site_url
from .models import Organization

router = APIRouter()

ROLES = ("view", "comment", "edit", "owner")
MAX_PEOPLE = 50
MAX_COMMENTS = 500
INVITE_DAYS = 14


class Thing(NamedTuple):
    org_id: int
    title: str
    path: str  # where a person who was invited finds it on the site
    # The one person of the owning workspace who may open it. Empty: everyone there.
    private_to: str = ""


# kind -> find it by id. None when it does not exist.
KINDS: dict[str, Callable[[Session, str], Thing | None]] = {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


class SharedAccess(Base):
    __tablename__ = "shared_access"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(16))
    item_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(8))
    # The owner's own name for the person.
    label: Mapped[str] = mapped_column(String(80), default="")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    guest_org_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SharedComment(Base):
    __tablename__ = "shared_comments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(16))
    item_id: Mapped[str] = mapped_column(String(64), index=True)
    author_org_id: Mapped[int] = mapped_column(Integer, index=True)
    author: Mapped[str] = mapped_column(String(80), default="")
    text: Mapped[str] = mapped_column(Text)
    # What the comment is about: the words of the spot, a cell, a paragraph.
    spot: Mapped[str] = mapped_column(Text, default="")
    done: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


def role_for(db: Session, kind: str, item_id: str, owner_org_id: int, org_id: int) -> str | None:
    """owner, edit, comment, view, or None when this account may not see it."""
    if org_id == owner_org_id:
        return "owner"
    roles = [
        row.role for row in db.query(SharedAccess).filter(
            SharedAccess.kind == kind, SharedAccess.item_id == item_id, SharedAccess.org_id == owner_org_id, SharedAccess.guest_org_id == org_id
        )
    ]
    return max(roles, key=ROLES.index) if roles else None


def may(role: str | None, need: str) -> bool:
    return role is not None and ROLES.index(role) >= ROLES.index(need)


def guests(db: Session, kind: str, item_id: str) -> list[int]:
    rows = db.query(SharedAccess.guest_org_id).filter(SharedAccess.kind == kind, SharedAccess.item_id == item_id, SharedAccess.guest_org_id.isnot(None))
    return sorted({row[0] for row in rows})


def shared_with(db: Session, kind: str, org_id: int) -> dict[str, str]:
    """The things of this kind that others gave this account: id -> role."""
    found: dict[str, str] = {}
    for row in db.query(SharedAccess).filter(SharedAccess.kind == kind, SharedAccess.guest_org_id == org_id):
        if row.item_id not in found or ROLES.index(row.role) > ROLES.index(found[row.item_id]):
            found[row.item_id] = row.role
    return found


def forget(db: Session, kind: str, item_id: str) -> None:
    """Call this when the thing itself is deleted."""
    for table in (SharedAccess, SharedComment):
        db.query(table).filter(table.kind == kind, table.item_id == item_id).delete(synchronize_session=False)


def _signed_in(request: Request, org: Organization | None, db: Session, permission: str) -> tuple[Organization, str]:
    from .agent_os_api import _require

    if org is None:
        raise HTTPException(status_code=401, detail="sign in first")
    account, _ws, who = _require(request, org, db, permission)
    return account, who


def _thing(db: Session, kind: str, item_id: str, org_id: int, need: str, who: str) -> tuple[Thing, str]:
    find = KINDS.get(kind)
    thing = find(db, item_id) if find else None
    role = role_for(db, kind, item_id, thing.org_id, org_id) if thing else None
    if thing is None or role is None or (role == "owner" and thing.private_to not in ("", who)):
        raise HTTPException(status_code=404, detail="not found")
    if not may(role, need):
        raise HTTPException(status_code=403, detail="not allowed")
    return thing, role


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _words(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _person(row: SharedAccess, names: dict[int, str]) -> dict[str, Any]:
    return {
        "id": row.id, "role": row.role, "label": row.label, "joined": row.guest_org_id is not None,
        "name": names.get(row.guest_org_id or 0, ""), "expired": row.guest_org_id is None and _old(row),
    }


def _old(row: SharedAccess) -> bool:
    made = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=timezone.utc)
    return made < _now() - timedelta(days=INVITE_DAYS)


# ------------------------------------------------------------------ people


@router.get("/v1/access/{kind}/{item_id}/people")
def people(kind: str, item_id: str, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    account, who = _signed_in(request, org, db, "workspace.read")
    _thing(db, kind, item_id, account.id, "owner", who)
    rows = db.query(SharedAccess).filter(SharedAccess.kind == kind, SharedAccess.item_id == item_id).order_by(SharedAccess.id).all()
    names = dict(db.query(Organization.id, Organization.name).filter(Organization.id.in_([row.guest_org_id for row in rows if row.guest_org_id])).all())
    return {"ok": True, "people": [_person(row, names) for row in rows]}


@router.post("/v1/access/{kind}/{item_id}/people")
def invite(
    kind: str, item_id: str, body: dict[str, Any], request: Request,
    org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db),
) -> dict[str, Any]:
    account, who = _signed_in(request, org, db, "workspace.write")
    _thing(db, kind, item_id, account.id, "owner", who)
    role = body.get("role")
    if role not in ROLES[:3]:
        raise HTTPException(status_code=400, detail="role must be view, comment or edit")
    if db.query(SharedAccess).filter(SharedAccess.kind == kind, SharedAccess.item_id == item_id).count() >= MAX_PEOPLE:
        raise HTTPException(status_code=409, detail=f"up to {MAX_PEOPLE} people")
    token = secrets.token_urlsafe(24)
    row = SharedAccess(org_id=account.id, kind=kind, item_id=item_id, role=role, label=_words(body.get("label"), 80), token_hash=_hash(token))
    db.add(row)
    db.commit()
    # After the # the token stays in the browser and out of server logs.
    return {"ok": True, "person": _person(row, {}), "link": f"{site_url()}/join#{token}"}


@router.delete("/v1/access/{kind}/{item_id}/people/{person_id}")
def remove_person(
    kind: str, item_id: str, person_id: int, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)
) -> dict[str, Any]:
    account, who = _signed_in(request, org, db, "workspace.write")
    _thing(db, kind, item_id, account.id, "owner", who)
    row = db.get(SharedAccess, person_id)
    if row is None or row.kind != kind or row.item_id != item_id:
        raise HTTPException(status_code=404, detail="not found")
    db.delete(row)
    db.commit()
    return {"ok": True}


def _invited(db: Session, body: dict[str, Any]) -> tuple[SharedAccess, Thing]:
    row = db.query(SharedAccess).filter(SharedAccess.token_hash == _hash(str(body.get("token") or ""))).first()
    thing = KINDS[row.kind](db, row.item_id) if row is not None and row.kind in KINDS else None
    if row is None or thing is None or thing.org_id != row.org_id or (row.guest_org_id is None and _old(row)):
        raise HTTPException(status_code=404, detail="this invite no longer works")
    return row, thing


@router.post("/v1/access/invite")
def look_at_invite(body: dict[str, Any], db: Session = Depends(get_db)) -> dict[str, Any]:
    row, thing = _invited(db, body)
    owner = db.get(Organization, row.org_id)
    return {"ok": True, "invite": {"kind": row.kind, "title": thing.title, "role": row.role, "from": owner.name if owner else "", "used": row.guest_org_id is not None}}


@router.post("/v1/access/accept")
def accept(body: dict[str, Any], request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    account, _who = _signed_in(request, org, db, "workspace.write")
    row, thing = _invited(db, body)
    if account.id == row.org_id:
        return {"ok": True, "path": thing.path}  # the owner tried their own link; it stays good for the person
    if row.guest_org_id is None:
        # Two accounts may press at the same moment. Only one gets it.
        db.execute(update(SharedAccess).where(SharedAccess.id == row.id, SharedAccess.guest_org_id.is_(None)).values(guest_org_id=account.id))
        db.commit()
        db.refresh(row)
        if row.guest_org_id == account.id:
            _note(row.org_id, f"{row.label or account.name} đã nhận lời mời vào “{thing.title}”.", row.item_id)
    if row.guest_org_id != account.id:
        raise HTTPException(status_code=409, detail="someone else already used this invite")
    return {"ok": True, "path": thing.path}


# ------------------------------------------------------------------ comments


def _note(org_id: int, text: str, ref: str) -> None:
    from uap.workspace_ops import NotificationStore

    from .tenants import tenant_workspace

    NotificationStore(tenant_workspace(org_id)).add(kind="shared", text=text, ref=ref)


def _comment(row: SharedComment, org_id: int) -> dict[str, Any]:
    made = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=timezone.utc)
    return {"id": row.id, "author": row.author, "text": row.text, "spot": row.spot, "done": bool(row.done), "mine": row.author_org_id == org_id, "at": made.isoformat()}


@router.get("/v1/access/{kind}/{item_id}/comments")
def comments(kind: str, item_id: str, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    account, who = _signed_in(request, org, db, "workspace.read")
    _thing(db, kind, item_id, account.id, "view", who)
    rows = db.query(SharedComment).filter(SharedComment.kind == kind, SharedComment.item_id == item_id).order_by(SharedComment.done, SharedComment.id.desc()).limit(200)
    return {"ok": True, "comments": [_comment(row, account.id) for row in rows]}


@router.post("/v1/access/{kind}/{item_id}/comments")
def add_comment(
    kind: str, item_id: str, body: dict[str, Any], request: Request,
    org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db),
) -> dict[str, Any]:
    account, who = _signed_in(request, org, db, "workspace.write")
    thing, _role = _thing(db, kind, item_id, account.id, "comment", who)
    text = str(body.get("text") or "").strip()[:2000]
    if not text:
        raise HTTPException(status_code=400, detail="write something first")
    if db.query(SharedComment).filter(SharedComment.kind == kind, SharedComment.item_id == item_id).count() >= MAX_COMMENTS:
        raise HTTPException(status_code=409, detail="too many comments")
    row = SharedComment(
        org_id=thing.org_id, kind=kind, item_id=item_id, author_org_id=account.id, author=_words(account.name, 80), text=text, spot=_words(body.get("spot"), 300)
    )
    db.add(row)
    db.commit()
    for reader in {thing.org_id, *guests(db, kind, item_id)} - {account.id}:
        _note(reader, f"{row.author} bình luận trong “{thing.title}”: {text[:120]}", item_id)
    return {"ok": True, "comment": _comment(row, account.id)}


def _found(db: Session, kind: str, item_id: str, comment_id: int) -> SharedComment:
    row = db.get(SharedComment, comment_id)
    if row is None or row.kind != kind or row.item_id != item_id:
        raise HTTPException(status_code=404, detail="not found")
    return row


@router.patch("/v1/access/{kind}/{item_id}/comments/{comment_id}")
def finish_comment(
    kind: str, item_id: str, comment_id: int, body: dict[str, Any], request: Request,
    org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db),
) -> dict[str, Any]:
    account, who = _signed_in(request, org, db, "workspace.write")
    _thing(db, kind, item_id, account.id, "comment", who)
    row = _found(db, kind, item_id, comment_id)
    row.done = int(body.get("done") is True)
    db.commit()
    return {"ok": True, "comment": _comment(row, account.id)}


@router.delete("/v1/access/{kind}/{item_id}/comments/{comment_id}")
def delete_comment(
    kind: str, item_id: str, comment_id: int, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)
) -> dict[str, Any]:
    account, who = _signed_in(request, org, db, "workspace.write")
    _thing_, role = _thing(db, kind, item_id, account.id, "comment", who)
    row = _found(db, kind, item_id, comment_id)
    if role != "owner" and row.author_org_id != account.id:
        raise HTTPException(status_code=403, detail="not allowed")
    db.delete(row)
    db.commit()
    return {"ok": True}
