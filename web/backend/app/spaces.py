"""Pages that a person works in inside NARNA: an office, a stock list, a customer book, anything they ask for.

A page is written by the assistant in a chat. It is a SharedApp row with is_space=1, so its versions, rows, invites
and public link are the ones that shared apps already have. What is different:
- It opens inside NARNA for the person who made it, and for the workspace once they allow that. Its link starts off.
- It can keep lists for the owner's side only ("team"), and change rows.
- It can read the workspace's real work (tasks, approvals, orders). That stops when anyone outside can open the page.
- The assistant reads and changes its rows from the chat.
"""

from __future__ import annotations

import hashlib
import html
import json
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session

from . import shared_app_page as pages
from .agent_os_api import _audit, _require
from .auth import get_org_optional
from .database import SessionLocal, get_db
from .models import Organization
from .rate_limit import build_rate_limiter
from .shared_access import forget, guests
from .shared_app_api import _COMMON, _PASSWORD, _put, _row, MAX_APPS, MAX_CHARS, MAX_CHAT_CHARS, private_to
from .shared_app_data import SHOWN, _iso, _shown, collections, insert_row, keep_photo, row_text
from .shared_app_models import (
    SharedApp, SharedAppAi, SharedAppLink, SharedAppPass, SharedAppPhoto, SharedAppReport, SharedAppRow, SharedAppSend, SharedAppVersion,
)

router = APIRouter()
logger = logging.getLogger("uap-cloud")

TICKET_HOURS = 12
ICON = "📄"
_TAG = re.compile(r"<meta\b[^>]*\bname\s*=\s*[\"']narna-space[\"'][^>]*>", re.I)
_CONTENT = re.compile(r"\bcontent\s*=\s*(\"[^\"]*\"|'[^']*')", re.I)
_writes = build_rate_limiter(limit_per_min=120)
LIVE = ("tasks", "approvals", "schedules", "goals", "sales", "orders", "quotes", "cash")


def _icon(value: Any) -> str:
    """One emoji. Letters and signs that could be code are dropped."""
    text = "".join(ch for ch in str(value or "") if ord(ch) > 0x2000 or ch in "©®").strip()
    return text[:8] or ICON


def _title(value: Any) -> str:
    return " ".join(str(value or "").split())[:80]


def _wanted(page: str) -> tuple[bool, str] | None:
    """What the page says about itself: (it is a new page, its icon). None when it is not a page for inside NARNA."""
    tag = _TAG.search(page)
    if not tag:
        return None
    content = _CONTENT.search(tag[0])
    words = html.unescape(content[1][1:-1]) if content else ""
    return words.strip().lower().startswith("new"), _icon(words)


# ------------------------------------------------------------------ who may do what


def _visible(app: SharedApp | None, org_id: int, who: str) -> bool:
    return app is not None and app.org_id == org_id and bool(app.is_space) and private_to(app) in ("", who)


def _is_maker(app: SharedApp, who: str) -> bool:
    """The person who made it. A page of the whole workspace also answers to the owning account."""
    return app.made_by in ("", who) or bool(app.team and who == f"owner:{app.org_id}")


def _open(request: Request, org: Organization | None, db: Session, space_id: str, permission: str) -> tuple[SharedApp, Organization, Path, str]:
    account, ws, who = _signed(request, org, db, permission)
    app = db.get(SharedApp, space_id)
    if not _visible(app, account.id, who):
        raise HTTPException(status_code=404, detail="space not found")
    return app, account, ws, who


def _signed(request: Request, org: Organization | None, db: Session, permission: str) -> tuple[Organization, Path, str]:
    if org is None:
        raise HTTPException(status_code=401, detail="sign in first")
    return _require(request, org, db, permission)


def _outsiders(db: Session, app: SharedApp) -> bool:
    """Someone who is not in this workspace can open the page, or change its code."""
    return app.status == "on" or bool(guests(db, "app", app.id))


def _public(db: Session, app: SharedApp, who: str) -> dict[str, Any]:
    return {
        "id": app.id, "title": app.title, "icon": app.icon or ICON, "pinned": bool(app.pinned), "team": bool(app.team), "mine": _is_maker(app, who),
        "updatedAt": _iso(app.updated_at), "outside": _outsiders(db, app), "app": _row(app),
    }


def _room(db: Session, org_id: int) -> None:
    if db.query(SharedApp).filter(SharedApp.org_id == org_id).count() >= MAX_APPS:
        raise HTTPException(status_code=409, detail=f"up to {MAX_APPS} apps for one account")


def _check(page: str) -> None:
    if len(page) >= MAX_CHARS:
        raise HTTPException(status_code=400, detail="the app is too large to share")
    if _PASSWORD.search(page):
        raise HTTPException(status_code=400, detail="an app with a password field cannot be shared")


def _create(db: Session, org_id: int, who: str, *, title: str, page: str, icon: str, artifact_id: str = "", session_id: str = "") -> SharedApp:
    _room(db, org_id)
    app = SharedApp(
        id=secrets.token_urlsafe(12), org_id=org_id, title=title or "Trang mới", html=page, artifact_id=artifact_id, status="off",
        is_space=1, icon=icon, pinned=1, made_by=who, session_id=session_id,
    )
    db.add(app)
    db.flush()
    return app


# ------------------------------------------------------------------ pages


@router.get("/v1/spaces")
def list_spaces(request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    account, _ws, who = _signed(request, org, db, "workspace.read")
    rows = db.query(SharedApp).filter(SharedApp.org_id == account.id, SharedApp.is_space == 1).order_by(SharedApp.created_at, SharedApp.id).all()
    return {"ok": True, "spaces": [_public(db, app, who) for app in rows if _visible(app, account.id, who)]}


@router.post("/v1/spaces")
def make_space(
    body: dict[str, Any], request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)
) -> dict[str, Any]:
    """From a page made in a chat (artifactId), or as a copy of another space (copyOf). A copy starts without rows."""
    from uap.agent_artifacts import ArtifactStore
    from uap.artifact_export import export_artifact

    from .agent_os_api import _chats

    account, ws, who = _signed(request, org, db, "workspace.write")
    if body.get("copyOf"):
        old = db.get(SharedApp, str(body["copyOf"]))
        if not _visible(old, account.id, who):
            raise HTTPException(status_code=404, detail="space not found")
        app = _create(db, account.id, who, title=_title(f"{old.title[:70]} (2)"), page=old.html, icon=old.icon)
    else:
        made = ArtifactStore(ws).get(str(body.get("artifactId") or ""))
        if not made or not _chats(ws, who).can_see_file(made):
            raise HTTPException(status_code=404, detail="artifact not found")
        if made.get("kind") != "html":
            raise HTTPException(status_code=400, detail="only a web page can be opened inside NARNA")
        _check(str(made.get("text") or ""))
        page = export_artifact(made, "html")[0].decode("utf-8")
        chat = str(made.get("sessionId") or "")
        app = _create(
            db, account.id, who, title=_title(made.get("title")), page=page, icon=(_wanted(page) or (False, ICON))[1], artifact_id=made["artifactId"],
            session_id=chat if chat and _chats(ws, who).open(chat, write=True) else "",
        )
    db.commit()
    _audit(ws, "space.created", {"spaceId": app.id, "principal": who})
    return {"ok": True, "space": _public(db, app, who)}


@router.get("/v1/spaces/{space_id}")
def get_space(space_id: str, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    """The page to show, and the chat about it. frame is an address that works for this person for some hours."""
    app, _account, ws, who = _open(request, org, db, space_id, "workspace.read")
    now, token = datetime.now(timezone.utc), secrets.token_urlsafe(32)
    db.query(SharedAppPass).filter(SharedAppPass.expires_at < now).delete(synchronize_session=False)
    db.add(SharedAppPass(token_hash=_ticket(token), app_id=app.id, org_id=app.org_id, guest_org_id=app.org_id, expires_at=now + timedelta(hours=TICKET_HOURS)))
    db.commit()
    return {"ok": True, "space": _public(db, app, who), "frame": f"/a/{app.id}/inside/{token}", "sessionId": _chat(ws, app, who, make=False)}


@router.patch("/v1/spaces/{space_id}")
def change_space(
    space_id: str, body: dict[str, Any], request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)
) -> dict[str, Any]:
    app, _account, ws, who = _open(request, org, db, space_id, "workspace.write")
    if not _is_maker(app, who):
        raise HTTPException(status_code=403, detail="only the person who made it can do this")
    if "title" in body:
        title = _title(body["title"])
        if not title:
            raise HTTPException(status_code=400, detail="a name is needed")
        app.title = title
    if "icon" in body:
        app.icon = _icon(body["icon"])
    if isinstance(body.get("pinned"), bool):
        app.pinned = int(body["pinned"])
    if isinstance(body.get("team"), bool):
        if not body["team"] and app.made_by != who:
            raise HTTPException(status_code=403, detail="only the person who made it can do this")
        app.team = int(body["team"])
    db.commit()
    _audit(ws, "space.changed", {"spaceId": app.id, "fields": sorted(set(body) & {"title", "icon", "pinned", "team"}), "principal": who})
    return {"ok": True, "space": _public(db, app, who)}


@router.delete("/v1/spaces/{space_id}")
def delete_space(space_id: str, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    """The page and everything in it. Orders that it made in the shop stay."""
    app, _account, ws, who = _open(request, org, db, space_id, "workspace.write")
    if not _is_maker(app, who):
        raise HTTPException(status_code=403, detail="only the person who made it can do this")
    if app.status == "blocked":  # the reports about it are still being looked at
        raise HTTPException(status_code=409, detail="this app is paused for a check")
    for table in (SharedAppRow, SharedAppPhoto, SharedAppVersion, SharedAppLink, SharedAppSend, SharedAppPass, SharedAppAi, SharedAppReport):
        db.query(table).filter(table.app_id == app.id).delete(synchronize_session=False)
    forget(db, "app", app.id)
    db.delete(app)
    db.commit()
    _audit(ws, "space.deleted", {"spaceId": space_id, "principal": who})
    return {"ok": True}


def _chat(ws: Path, app: SharedApp, who: str, *, make: bool) -> str:
    """This person's own chat about the page. Chats are private, so each person who uses a team page has one."""
    from uap.agent_session import AgentSessionStore

    from .agent_os_api import _chats

    if app.session_id and _chats(ws, who).open(app.session_id, write=True):
        return app.session_id
    chats, name = AgentSessionStore(ws), "space_" + hashlib.sha256(f"{app.id}:{who}".encode()).hexdigest()[:32]
    if chats.get(name) is None:
        if not make:
            return ""
        chats.get_or_create(name, owner=who)
        chats.rename(name, app.title)
    return name


@router.post("/v1/spaces/{space_id}/chat")
def space_chat(space_id: str, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    app, _account, ws, who = _open(request, org, db, space_id, "workspace.write")
    return {"ok": True, "sessionId": _chat(ws, app, who, make=True)}


def _ticket(token: str) -> str:
    # The prefix keeps it from working as the cookie that opens an app for invited people.
    return hashlib.sha256(f"space:{token}".encode()).hexdigest()


@router.get("/a/{space_id}/inside/{token}", include_in_schema=False)
def space_page(space_id: str, token: str, request: Request, db: Session = Depends(get_db)) -> Response:
    row, app = db.get(SharedAppPass, _ticket(token)), db.get(SharedApp, space_id)
    good = (
        request.headers.get("sec-fetch-dest") != "document" and row is not None and app is not None and row.app_id == app.id and bool(app.is_space)
        and datetime.fromisoformat(_iso(row.expires_at)) > datetime.now(timezone.utc)
    )
    headers = {**_COMMON, "Content-Security-Policy": pages.CONTENT_POLICY}
    return HTMLResponse(pages.content(app.html, inside=True) if good else "", status_code=200 if good else 404, headers=headers)


# ------------------------------------------------------------------ rows of a page


def _kind(app: SharedApp, name: str) -> str:
    lists = collections(app.html)
    kind = lists.get(name)
    if kind is None:
        raise HTTPException(status_code=404, detail=f"this page has no list with that name; its lists: {', '.join(lists) or 'none'}")
    return kind


def _hand(app: SharedApp, who: str) -> str:
    return hashlib.sha256(f"{app.id}:inside:{who}".encode()).hexdigest()


def _slow_down(app: SharedApp, who: str) -> None:
    if not _writes.allow(f"space:{app.id}:{who}")[0]:
        raise HTTPException(status_code=429, detail="too many at once, try again in a minute")


def _live_rows(db: Session, app: SharedApp, name: str) -> Any:
    return db.query(SharedAppRow).filter(SharedAppRow.app_id == app.id, SharedAppRow.collection == name, SharedAppRow.cancelled_at.is_(None))


def _find_row(db: Session, app: SharedApp, name: str, row_id: Any) -> SharedAppRow:
    _kind(app, name)
    row = _live_rows(db, app, name).filter(SharedAppRow.id == row_id).first() if isinstance(row_id, int) else None
    if row is None:
        raise HTTPException(status_code=404, detail="row not found")
    return row


def _merge(row: SharedAppRow, change: Any) -> None:
    """Only the fields that are named change. A field set to null goes away."""
    if not isinstance(change, dict) or not change:
        raise HTTPException(status_code=400, detail="a row is an object with at least one field")
    row.data = row_text({key: value for key, value in {**json.loads(row.data), **change}.items() if value is not None})


def _take_back(db: Session, row: SharedAppRow) -> None:
    """The row leaves the page and stays, marked as cancelled, in the data panel, so a mistake can be seen. An order it made in the shop stays."""
    row.cancelled_at = datetime.now(timezone.utc)
    db.commit()


@router.get("/v1/spaces/{space_id}/data/{name}")
def space_rows(
    space_id: str, name: str, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)
) -> dict[str, Any]:
    app, _account, _ws, who = _open(request, org, db, space_id, "workspace.read")
    name = name.lower()
    _kind(app, name)
    return {"ok": True, "rows": [_shown(row, _hand(app, who)) for row in _live_rows(db, app, name).order_by(SharedAppRow.id.desc()).limit(SHOWN)]}


@router.post("/v1/spaces/{space_id}/data/{name}")
def space_add(
    space_id: str, name: str, body: dict[str, Any], request: Request, tasks: BackgroundTasks,
    org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db),
) -> dict[str, Any]:
    app, _account, _ws, who = _open(request, org, db, space_id, "workspace.write")
    name = name.lower()
    _slow_down(app, who)
    row = insert_row(db, app, _kind(app, name), name, _hand(app, who), row_text(body.get("row")), tasks)
    return {"ok": True, "row": _shown(row, _hand(app, who))}


@router.patch("/v1/spaces/{space_id}/data/{name}/{row_id}")
def space_update(
    space_id: str, name: str, row_id: int, body: dict[str, Any], request: Request,
    org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db),
) -> dict[str, Any]:
    app, _account, _ws, who = _open(request, org, db, space_id, "workspace.write")
    name = name.lower()
    _slow_down(app, who)
    row = _find_row(db, app, name, row_id)
    _merge(row, body.get("row"))
    db.commit()
    return {"ok": True, "row": _shown(row, _hand(app, who))}


@router.delete("/v1/spaces/{space_id}/data/{name}/{row_id}")
def space_remove(
    space_id: str, name: str, row_id: int, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)
) -> dict[str, Any]:
    app, _account, _ws, _who = _open(request, org, db, space_id, "workspace.write")
    name = name.lower()
    _take_back(db, _find_row(db, app, name, row_id))
    return {"ok": True}


@router.post("/v1/spaces/{space_id}/photo/{name}")
def space_photo(
    space_id: str, name: str, request: Request, body: bytes = Body(media_type="image/jpeg"),
    org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db),
) -> dict[str, Any]:
    app, _account, _ws, who = _open(request, org, db, space_id, "workspace.write")
    if _kind(app, name) == "shared":
        raise HTTPException(status_code=400, detail="pictures go to a private or team list only")
    _slow_down(app, who)
    return {"ok": True, "photo": keep_photo(db, app, _hand(app, who), body)}


# ------------------------------------------------------------------ the workspace's own work, to read


@router.get("/v1/spaces/{space_id}/live/{what}")
def space_live(
    space_id: str, what: str, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)
) -> dict[str, Any]:
    """What the person who is looking may see anyway. The page cannot send it out, and gets nothing once outsiders can open it."""
    app, account, ws, who = _open(request, org, db, space_id, "workspace.read")
    if what not in LIVE:
        raise HTTPException(status_code=404, detail=f"read one of: {', '.join(LIVE)}")
    if _outsiders(db, app):
        raise HTTPException(status_code=403, detail="the page is shared outside, so it cannot read the work of the business")
    return {"ok": True, "value": _read(db, request, account, ws, what, who)}


def _read(db: Session, request: Request, account: Organization, ws: Path, what: str, who: str) -> Any:
    if what == "cash":
        from .cash_book import run_tool as book

        found = book(db, account.id, ws, "cash_book_read", {"principal": who})
        if not found["ok"]:
            raise HTTPException(status_code=403, detail=found["error"])
        month = found["thisMonth"]
        return {
            **{key: month[key] for key in ("month", "entries", "moneyIn", "moneyOut", "left")},
            "latest": [{"date": row["date"], "kind": row["kind"], "amount": row["amount"], "group": row["name"], "note": row["note"]} for row in found["latest"]],
        }
    if what == "tasks":
        from uap.agent_tasks import TaskStore

        return [
            {"id": row["taskId"], "title": row["title"], "status": row["status"], "due": row.get("dueAt"), "assignee": row.get("assignee"), "priority": row.get("priority")}
            for row in TaskStore(ws).list_tasks()[:200]
        ]
    if what in ("approvals", "schedules"):
        from .runs_api import runs_board

        groups = runs_board(request, account, db)["groups"]
        if what == "approvals":
            return [{"id": str(row["approvalId"]), "title": str(row.get("detail") or row.get("content") or row.get("action") or "")[:300]} for row in groups["decide"]]
        return [{"id": row["jobId"], "title": str(row.get("prompt") or "")[:300], "next": row.get("nextRunAt")} for row in groups["upcoming"]]
    if what == "goals":
        from uap.workspace_ops import GoalStore

        return [{"id": row["goalId"], "title": row["title"], "target": row.get("target"), "status": row.get("status")} for row in GoalStore(ws).list_goals()]
    if what == "sales":
        from .business_context import company_sales

        found = company_sales(db, account.id)
        return {key: found[key] for key in ("available", "orders", "revenue", "currency", "days")}
    if what == "quotes":
        from .customer_quotes import run_tool as quotes

        return quotes(db, account.id, "customer_quote_list", {})["quotes"]
    from .shop.models import Shop, ShopOrder

    rows = db.query(ShopOrder).join(Shop, Shop.id == ShopOrder.shop_id).filter(Shop.org_id == account.id).order_by(ShopOrder.id.desc()).limit(200)
    return [{"id": row.id, "customer": row.customer_name, "phone": row.phone, "total": row.total_amount, "status": row.status, "at": _iso(row.created_at)} for row in rows]


# ------------------------------------------------------------------ the chat


def for_chat(db: Session, org_id: int, who: str, space_id: str | None) -> dict[str, Any] | None:
    """What the assistant is told about the page that is open next to the chat."""
    if not space_id:
        return None
    app = db.get(SharedApp, space_id)
    if not _visible(app, org_id, who):
        raise HTTPException(status_code=404, detail="space not found")
    return {
        "id": app.id, "title": app.title, "html": app.html if len(app.html) <= MAX_CHAT_CHARS else "",
        "lists": [f"{name} ({kind}, {_live_rows(db, app, name).count()} rows)" for name, kind in collections(app.html).items()],
    }


def keep_page(org_id: int, ws: Path, who: str, out: dict[str, Any], space_id: str | None = None) -> None:
    """The answer is finished and paid for. A page that cannot be kept must not lose it."""
    db = SessionLocal()
    try:
        after_ask(db, org_id, ws, who, out, space_id)
    except Exception:  # noqa: BLE001 - the page is still in the answer as a file
        logger.exception("space page was not kept")
        out["spaceProblem"] = "other"
    finally:
        db.close()


def after_ask(db: Session, org_id: int, ws: Path, who: str, out: dict[str, Any], space_id: str | None = None) -> None:
    """Put the page that an answer made where the person works. The answer then names it, also after a reload."""
    from uap.agent_artifacts import ArtifactStore
    from uap.agent_session import AgentSessionStore

    from .agent_os_api import _chats

    made = [file for file in out.get("files") or [] if file.get("format") == "html"]
    if not made:
        return
    file = made[-1]
    kept = ArtifactStore(ws).get(file["artifactId"])
    if not kept or not _chats(ws, who).can_see_file(kept):
        return
    page = str(kept.get("text") or "")
    wanted, chat = _wanted(page), str(out.get("sessionId") or "")
    opened = db.get(SharedApp, space_id) if space_id else None
    opened = opened if _visible(opened, org_id, who) else None
    if not wanted and opened is None:
        return
    title = _title(file.get("title"))
    fresh, icon = wanted or (False, ICON)
    target = None if fresh else opened
    if target is None and opened is None and not fresh:
        # The same page, changed in the chat that made it, without opening it first.
        same = db.query(SharedApp).filter(SharedApp.org_id == org_id, SharedApp.is_space == 1, SharedApp.session_id == chat).order_by(SharedApp.id)
        target = next((app for app in same if chat and _visible(app, org_id, who) and (app.title.casefold() == title.casefold() or app.artifact_id and app.icon == icon != ICON)), None)
    try:
        _check(page)
        if target is not None:
            _put(db, target, target.title, page, file["artifactId"])
            app = target
        else:
            app = _create(db, org_id, who, title=title, page=page, icon=icon, artifact_id=file["artifactId"], session_id=chat)
    except HTTPException as exc:
        db.rollback()
        out["spaceProblem"] = "large" if "large" in str(exc.detail) else "password" if "password" in str(exc.detail) else "full"
        return
    db.commit()
    out["space"] = {"id": app.id, "title": app.title, "icon": app.icon or ICON}
    AgentSessionStore(ws).note(chat, "space", out["space"])
    _audit(ws, "space.updated" if target is not None else "space.created", {"spaceId": app.id, "principal": who})


def run_tool(db: Session, org_id: int, tool: str, args: dict[str, Any]) -> dict[str, Any]:
    """space_list, space_read and space_write, for the person whose chat it is. A program without a person sees the pages of the whole workspace."""
    who = str(args.get("principal") or "")
    seen = [
        app for app in db.query(SharedApp).filter(SharedApp.org_id == org_id, SharedApp.is_space == 1).order_by(SharedApp.created_at)
        if _visible(app, org_id, who)
    ]
    if tool == "space_list":
        return {"ok": True, "spaces": [
            {"space": app.id, "title": app.title, "openAt": f"/spaces/{app.id}", "lists": {name: _live_rows(db, app, name).count() for name in collections(app.html)}} for app in seen
        ]}
    asked = str(args.get("space") or "").strip()
    named = [app for app in seen if asked == app.id] or [app for app in seen if asked.casefold() == app.title.casefold()]
    if len(named) != 1:
        return {"ok": False, "error": "no single page with that id or name; call space_list"}
    app, name = named[0], str(args.get("list") or "").strip().lower()
    try:
        kind = _kind(app, name)
        if tool == "space_read":
            rows = _live_rows(db, app, name).order_by(SharedAppRow.id.desc())
            return {"ok": True, "total": rows.count(), "rows": [{"id": row.id, "row": json.loads(row.data), "at": _iso(row.created_at)} for row in rows.limit(100)]}
        given = args.get("row")
        given = json.loads(given) if isinstance(given, str) and given.strip() else given
        action = str(args.get("action") or "").strip().lower()
        number = int(args["id"]) if str(args.get("id") or "").isdigit() else None
        later = BackgroundTasks()
        if action == "add":
            new = given if isinstance(given, list) else [given]
            texts = [row_text(item) for item in new[:100]]
            ids = [insert_row(db, app, kind, name, _hand(app, who), text, later).id for text in texts]
            result = {"ok": True, "added": ids, **({"note": f"only the first 100 of {len(new)} were added"} if len(new) > 100 else {})}
        elif action == "update":
            row = _find_row(db, app, name, number)
            _merge(row, given)
            db.commit()
            result = {"ok": True, "id": row.id, "row": json.loads(row.data)}
        elif action == "remove":
            _take_back(db, _find_row(db, app, name, number))
            result = {"ok": True, "removed": number}
        else:
            return {"ok": False, "error": "action must be add, update or remove"}
    except (HTTPException, json.JSONDecodeError) as exc:
        db.rollback()
        return {"ok": False, "error": str(getattr(exc, "detail", "row must be a JSON object"))}
    for task in later.tasks:
        task.func(*task.args, **task.kwargs)
    return result
