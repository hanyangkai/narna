"""Share an app made in the chat by link. Anyone with the link opens it, without an account."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import shared_app_page as pages
from .agent_os_api import _audit, _require
from .app_templates import TEMPLATES
from .auth import get_org_optional
from .database import get_db
from .guest_chat import _private_peer
from .mail import _send, site_url
from .models import Organization
from .shared_access import KINDS, Thing, may, role_for, router as access_router, shared_with
from .shared_app_ai import ai_on, router as ai_router
from .shared_app_data import PASS_COOKIE, _iso, collections, let_in, router as data_router
from .shared_app_models import SharedApp, SharedAppPass, SharedAppReport, SharedAppVersion

router = APIRouter()
router.include_router(data_router)
router.include_router(access_router)
router.include_router(ai_router)
logger = logging.getLogger("uap-cloud")

MAX_APPS = 50
# The artifact store cuts a text at this length, so a page that long is not complete.
MAX_CHARS = 100_000
REPORTS_TO_PAUSE = 5
KEPT_VERSIONS = 20
PASS_DAYS = 30
# A chat keeps this much of one message, and a change needs all of the code.
MAX_CHAT_CHARS = 31_000
_PASSWORD = re.compile(r"<input\b[^>]*\btype\s*=\s*[\"']?password", re.I)


def visitor_address(request: Request) -> str:
    """The address that our own proxy saw. It adds it last; earlier ones come from the visitor and can be made up."""
    peer = request.client.host if request.client else ""
    if peer and _private_peer(peer):
        forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[-1].strip()
        if forwarded:
            return forwarded
    return peer or "unknown"


def _row(app: SharedApp, role: str = "owner") -> dict[str, Any]:
    return {
        "id": app.id, "title": app.title, "url": f"{site_url()}/a/{app.id}", "status": app.status, "opens": app.opens,
        "artifactId": app.artifact_id, "updatedAt": app.updated_at.isoformat(),
        "invitedOnly": bool(app.invited_only), "role": role,
    }


def private_to(app: SharedApp) -> str:
    """The one person of the workspace who sees this page, or "" when all of them do."""
    return "" if app.team else app.made_by


def _mine(db: Session, org_id: int, app_id: str, who: str) -> SharedApp:
    app = db.get(SharedApp, app_id)
    if app is None or app.org_id != org_id or private_to(app) not in ("", who):
        raise HTTPException(status_code=404, detail="app not found")
    return app


def _thing(db: Session, app_id: str) -> Thing | None:
    app = db.get(SharedApp, app_id)
    return Thing(app.org_id, app.title, "/settings", private_to(app)) if app else None


KINDS["app"] = _thing


def _allowed(db: Session, org_id: int, app_id: str, need: str, who: str) -> SharedApp:
    app = db.get(SharedApp, app_id)
    role = role_for(db, "app", app.id, app.org_id, org_id) if app else None
    if role is None or (role == "owner" and private_to(app) not in ("", who)):
        raise HTTPException(status_code=404, detail="app not found")
    if not may(role, need):
        raise HTTPException(status_code=403, detail="not allowed")
    return app


def _account(request: Request, org: Organization | None, db: Session, permission: str):
    if org is None:
        raise HTTPException(status_code=401, detail="sign in to share an app")
    return _require(request, org, db, permission)


@router.get("/v1/apps")
def list_apps(request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    resolved, _ws, principal = _account(request, org, db, "workspace.read")
    rows = db.query(SharedApp).filter(SharedApp.org_id == resolved.id).order_by(SharedApp.updated_at.desc()).all()
    # A page inside NARNA has its own place in the menu. It belongs here once it has a public link.
    rows = [app for app in rows if private_to(app) in ("", principal) and not (app.is_space and app.status == "off")]
    given = shared_with(db, "app", resolved.id)
    others = db.query(SharedApp).filter(SharedApp.id.in_(given), SharedApp.status == "on").order_by(SharedApp.updated_at.desc()).all()
    return {"ok": True, "apps": [*(_row(app) for app in rows), *(_row(app, given[app.id]) for app in others)]}


@router.post("/v1/apps")
def share_app(
    body: dict[str, Any], request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)
) -> dict[str, Any]:
    """Share a page made in the chat. With appId, people who have that link get the new version."""
    from uap.agent_artifacts import ArtifactStore
    from uap.artifact_export import export_artifact

    from .agent_os_api import _chats

    resolved, ws, principal = _account(request, org, db, "workspace.write")
    artifact_id = str(body.get("artifactId") or "")
    made = ArtifactStore(ws).get(artifact_id)
    if not made or not _chats(ws, principal).can_see_file(made):
        raise HTTPException(status_code=404, detail="artifact not found")
    if made.get("kind") != "html":
        raise HTTPException(status_code=400, detail="only a web page can be shared as an app")
    if len(str(made.get("text") or "")) >= MAX_CHARS:
        raise HTTPException(status_code=400, detail="the app is too large to share")
    page = export_artifact(made, "html")[0].decode("utf-8")
    if _PASSWORD.search(page):
        raise HTTPException(status_code=400, detail="an app with a password field cannot be shared")
    title = " ".join(str(body.get("title") or made.get("title") or "").split())[:80] or "App"

    if body.get("appId"):
        app = _allowed(db, resolved.id, str(body["appId"]), "edit", principal)
        if app.status == "blocked":
            raise HTTPException(status_code=409, detail="this app is paused for a check")
        if app.status == "off" and app.org_id != resolved.id:
            raise HTTPException(status_code=409, detail="the owner turned this app off")
        _put(db, app, title, page, artifact_id)
    else:
        if db.query(SharedApp).filter(SharedApp.org_id == resolved.id).count() >= MAX_APPS:
            raise HTTPException(status_code=400, detail=f"up to {MAX_APPS} apps for one account")
        app = SharedApp(id=secrets.token_urlsafe(12), org_id=resolved.id, title=title, html=page, artifact_id=artifact_id)
        db.add(app)
    db.commit()
    _audit(ws, "app.shared", {"appId": app.id, "artifactId": artifact_id, "principal": principal})
    return {"ok": True, "app": _row(app, role_for(db, "app", app.id, app.org_id, resolved.id) or "view")}


@router.patch("/v1/apps/{app_id}")
def switch_app(
    app_id: str, body: dict[str, Any], request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)
) -> dict[str, Any]:
    resolved, ws, principal = _account(request, org, db, "workspace.write")
    app = _mine(db, resolved.id, app_id, principal)
    if not any(isinstance(body.get(key), bool) for key in ("on", "invitedOnly")):
        raise HTTPException(status_code=400, detail="on must be true or false")
    if app.status == "blocked":
        raise HTTPException(status_code=409, detail="this app is paused for a check")
    if isinstance(body.get("on"), bool):
        app.status = "on" if body["on"] else "off"
    if isinstance(body.get("invitedOnly"), bool):
        app.invited_only = int(body["invitedOnly"])
    db.commit()
    _audit(ws, "app.switched", {"appId": app.id, "status": app.status, "invitedOnly": bool(app.invited_only), "principal": principal})
    return {"ok": True, "app": _row(app)}


def _put(db: Session, app: SharedApp, title: str, page: str, artifact_id: str) -> None:
    """Show a new page on the link and keep the one it had."""
    if page != app.html:
        db.add(SharedAppVersion(app_id=app.id, org_id=app.org_id, title=app.title, html=app.html, artifact_id=app.artifact_id, created_at=app.updated_at))
        db.flush()
        kept = [row.id for row in db.query(SharedAppVersion.id).filter(SharedAppVersion.app_id == app.id).order_by(SharedAppVersion.id.desc()).limit(KEPT_VERSIONS)]
        db.query(SharedAppVersion).filter(SharedAppVersion.app_id == app.id, SharedAppVersion.id.notin_(kept)).delete(synchronize_session=False)
    # The operator approved the old content, not this one.
    app.title, app.html, app.artifact_id, app.reviewed = title, page, artifact_id, 0
    if not app.is_space:  # changing a page inside NARNA never opens it to the public
        app.status = "on"
    app.updated_at = datetime.now(timezone.utc)


@router.get("/v1/apps/{app_id}/versions")
def app_versions(
    app_id: str, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)
) -> dict[str, Any]:
    resolved, _ws, principal = _account(request, org, db, "workspace.read")
    app = _allowed(db, resolved.id, app_id, "view", principal)
    rows = db.query(SharedAppVersion).filter(SharedAppVersion.app_id == app.id).order_by(SharedAppVersion.id.desc()).all()
    return {"ok": True, "versions": [{"id": row.id, "title": row.title, "at": _iso(row.created_at)} for row in rows]}


@router.post("/v1/apps/{app_id}/restore")
def restore_app(
    app_id: str, body: dict[str, Any], request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)
) -> dict[str, Any]:
    """Go back to an earlier version. The present one is kept too, so this can be undone the same way."""
    resolved, ws, principal = _account(request, org, db, "workspace.write")
    app = _allowed(db, resolved.id, app_id, "edit", principal)
    if app.status == "blocked":
        raise HTTPException(status_code=409, detail="this app is paused for a check")
    if app.status == "off" and app.org_id != resolved.id:
        raise HTTPException(status_code=409, detail="the owner turned this app off")
    old = db.get(SharedAppVersion, body["version"]) if isinstance(body.get("version"), int) else None
    if old is None or old.app_id != app.id:
        raise HTTPException(status_code=404, detail="version not found")
    _put(db, app, old.title, old.html, old.artifact_id)
    db.commit()
    _audit(ws, "app.restored", {"appId": app.id, "version": old.id, "principal": principal})
    return {"ok": True, "app": _row(app, role_for(db, "app", app.id, app.org_id, resolved.id) or "view")}


@router.post("/v1/apps/{app_id}/chat")
def change_in_chat(
    app_id: str, body: dict[str, Any], request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)
) -> dict[str, Any]:
    """Start a chat that holds the page as it is now. What the chat makes reaches the link only when the person updates it."""
    resolved, ws, principal = _account(request, org, db, "workspace.write")
    app = _allowed(db, resolved.id, app_id, "edit", principal)
    if len(app.html) > MAX_CHAT_CHARS:
        raise HTTPException(status_code=400, detail="the app is too large to change in a chat")
    chat = _chat_with(ws, principal, app.title, app.html, f"Sửa app: {app.title}")
    _audit(ws, "app.chat", {"appId": app.id, "principal": principal})
    return {"ok": True, "sessionId": chat}


def _chat_with(ws: Any, principal: str, title: str, page: str, name: str) -> str:
    from uap.agent_artifacts import ArtifactStore
    from uap.agent_session import AgentSessionStore

    chats = AgentSessionStore(ws)
    chat = chats.get_or_create(owner=principal)["sessionId"]
    made = ArtifactStore(ws).save(title=title, text=page, kind="html", session_id=chat, owner=principal)
    file = {"artifactId": made["artifactId"], "title": title, "format": "html", "filename": "app.html"}
    chats.append(chat, role="assistant", content=f"{title}\n\n```html\n{page}\n```", meta={"files": [file]})
    chats.rename(chat, name)
    return chat


@router.get("/v1/app-templates")
def app_templates() -> dict[str, Any]:
    return {"ok": True, "templates": [{"id": key, "title": row["title"], "about": row["about"], "ask": row["ask"]} for key, row in TEMPLATES.items()]}


@router.post("/v1/app-templates/{template_id}")
def use_template(
    template_id: str, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)
) -> dict[str, Any]:
    """A chat with a finished app in it. The person shares it as it is, or tells NARNA what to change first."""
    _resolved, ws, principal = _account(request, org, db, "workspace.write")
    row = TEMPLATES.get(template_id)
    if row is None:
        raise HTTPException(status_code=404, detail="template not found")
    chat = _chat_with(ws, principal, row["title"], row["page"], row["title"])
    _audit(ws, "app.template", {"template": template_id, "principal": principal})
    return {"ok": True, "sessionId": chat}


# ------------------------------------------------------------------ operator


def _operator(request: Request) -> None:
    from .shop.router import _require_admin

    _require_admin(request)


@router.get("/v1/apps/admin/reported")
def reported_apps(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    _operator(request)
    counts = dict(db.query(SharedAppReport.app_id, func.count()).group_by(SharedAppReport.app_id).all())
    rows = []
    for app in db.query(SharedApp).filter(SharedApp.id.in_(counts)).all():
        reports = db.query(SharedAppReport).filter(SharedAppReport.app_id == app.id).order_by(SharedAppReport.id.desc()).limit(20)
        rows.append({**_row(app), "orgId": app.org_id, "reports": counts[app.id], "reasons": [r.reason for r in reports if r.reason]})
    return {"ok": True, "apps": sorted(rows, key=lambda row: -row["reports"])}


@router.post("/v1/apps/admin/{app_id}")
def decide_app(app_id: str, body: dict[str, Any], request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    _operator(request)
    app = db.get(SharedApp, app_id)
    if app is None:
        raise HTTPException(status_code=404, detail="app not found")
    if not isinstance(body.get("block"), bool):
        raise HTTPException(status_code=400, detail="block must be true or false")
    app.status, app.reviewed = ("blocked", 0) if body["block"] else ("on", 1)
    db.commit()
    return {"ok": True, "app": _row(app)}


# ------------------------------------------------------------------ visitors

_COMMON = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex", "Cache-Control": "no-store"}


def _lang(request: Request) -> str:
    return "en" if (request.headers.get("accept-language") or "").lower().startswith("en") else "vi"


def _open(db: Session, app_id: str, request: Request) -> SharedApp | None:
    app = db.get(SharedApp, app_id)
    return app if app is not None and app.status == "on" and let_in(db, app, request) else None


@router.post("/a/{app_id}/pass", include_in_schema=False)
def get_pass(app_id: str, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> Response:
    """The page that asks for sign-in sends the account's key here once. The app itself never sees it."""
    resolved, _ws, principal = _account(request, org, db, "workspace.read")
    app = _allowed(db, resolved.id, app_id, "view", principal)
    now, token = datetime.now(timezone.utc), secrets.token_urlsafe(32)
    db.query(SharedAppPass).filter(SharedAppPass.expires_at < now).delete(synchronize_session=False)
    db.add(SharedAppPass(
        token_hash=hashlib.sha256(token.encode()).hexdigest(), app_id=app.id, org_id=app.org_id, guest_org_id=resolved.id, expires_at=now + timedelta(days=PASS_DAYS)
    ))
    db.commit()
    answer = JSONResponse({"ok": True}, headers=_COMMON)
    answer.set_cookie(
        PASS_COOKIE, token, max_age=PASS_DAYS * 86400, path=f"/a/{app.id}", httponly=True, samesite="lax", secure=site_url().startswith("https")
    )
    return answer


@router.get("/a/{app_id}", include_in_schema=False)
def open_app(app_id: str, request: Request, db: Session = Depends(get_db)) -> Response:
    app, nonce, lang = _open(db, app_id, request), secrets.token_urlsafe(16), _lang(request)
    headers = {**_COMMON, "Content-Security-Policy": pages.page_policy(nonce)}
    if app is None:
        closed = db.get(SharedApp, app_id)
        if closed is not None and closed.status == "on":
            return HTMLResponse(pages.invited_page(lang, nonce, app_id), status_code=403, headers=headers)
        return HTMLResponse(pages.gone_page(lang, nonce), status_code=404, headers=headers)
    body = pages.page(app_id=app.id, title=app.title, site=site_url(), lang=lang, nonce=nonce, keeps_data=any(kind != "team" for kind in collections(app.html).values()) or ai_on(db, app.id), invited=bool(app.invited_only),
        answers=ai_on(db, app.id))
    db.execute(update(SharedApp).where(SharedApp.id == app_id).values(opens=SharedApp.opens + 1, updated_at=SharedApp.updated_at))
    db.commit()
    return HTMLResponse(body, headers=headers)


@router.get("/a/{app_id}/content", include_in_schema=False)
def app_content(app_id: str, request: Request, db: Session = Depends(get_db)) -> Response:
    # Opened by itself, the app would lack the notice and the report button.
    if request.headers.get("sec-fetch-dest") == "document":
        return RedirectResponse(f"/a/{app_id}", status_code=302)
    app = _open(db, app_id, request)
    headers = {**_COMMON, "Content-Security-Policy": pages.CONTENT_POLICY}
    return HTMLResponse(pages.content(app.html) if app else "", status_code=200 if app else 404, headers=headers)


@router.get("/a/{app_id}/manifest.webmanifest", include_in_schema=False)
def app_manifest(app_id: str, request: Request, db: Session = Depends(get_db)) -> Response:
    app = _open(db, app_id, request)
    if app is None:
        raise HTTPException(status_code=404, detail="app not found")
    return JSONResponse(pages.manifest(app.id, app.title, _lang(request)), media_type="application/manifest+json", headers=_COMMON)


@router.get("/a/{app_id}/icon.svg", include_in_schema=False)
def app_icon(app_id: str, request: Request, db: Session = Depends(get_db)) -> Response:
    app = _open(db, app_id, request)
    if app is None:
        raise HTTPException(status_code=404, detail="app not found")
    headers = {**_COMMON, "Content-Security-Policy": "default-src 'none'; sandbox"}
    return Response(pages.icon(app.id, app.title), media_type="image/svg+xml", headers=headers)


def _tell_operator(app_id: str, title: str, reason: str, count: int, paused: bool) -> None:
    to = os.environ.get("NARNA_REPORT_EMAIL", "").strip()
    logger.warning("shared app reported", extra={"app_id": app_id, "reports": count, "paused": paused})
    if not to:
        return
    state = "NARNA paused it until you decide." if paused else "It is still open."
    try:
        _send(to, f"NARNA: app reported ({count})", f"{title}\n{site_url()}/a/{app_id}\n\nReason: {reason or '-'}\n{state}")
    except Exception:  # noqa: BLE001 - the report itself is saved
        logger.exception("report mail failed")


@router.post("/a/{app_id}/report", include_in_schema=False)
def report_app(app_id: str, body: dict[str, Any], request: Request, tasks: BackgroundTasks, db: Session = Depends(get_db)) -> dict[str, Any]:
    app = _open(db, app_id, request)
    if app is None:
        raise HTTPException(status_code=404, detail="app not found")
    reason = " ".join(str(body.get("reason") or "").split())[:300]
    visitor = hashlib.sha256(f"{app_id}:{visitor_address(request)}".encode()).hexdigest()
    db.add(SharedAppReport(app_id=app_id, org_id=app.org_id, visitor=visitor, reason=reason))
    try:
        db.commit()
    except IntegrityError:  # the same visitor again
        db.rollback()
        return {"ok": True}
    count = db.query(SharedAppReport).filter(SharedAppReport.app_id == app_id).count()
    paused = count >= REPORTS_TO_PAUSE and not app.reviewed
    if paused:
        app.status = "blocked"
        db.commit()
    tasks.add_task(_tell_operator, app_id, app.title, reason, count, paused)
    return {"ok": True}
