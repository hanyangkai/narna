"""What visitors send through a shared app: orders, bookings, votes, scores.

The app says which lists it keeps, in its own page:
    <meta name="narna-data" content="orders:private, votes:shared">
private: a visitor sees only their own rows, and the owner sees all. shared: everyone with the link sees every row.
team: only the owner's side, in a page opened inside NARNA. The public link does not serve it.
A list that the page does not name does not exist, so an app cannot collect anything that its code does not show.
"""

from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import func
from sqlalchemy.orm import Session, object_session

from .auth import get_org_optional
from .database import get_db
from .models import Organization
from .rate_limit import build_rate_limiter
from . import shared_app_links as links
from .shared_access import guests, role_for
from .shared_app_models import SharedApp, SharedAppPass, SharedAppPhoto, SharedAppRow

PASS_COOKIE = "narna_app_pass"

router = APIRouter()
router.include_router(links.router)

MAX_ROWS = 5000
MAX_ROW_CHARS = 8000
MAX_LISTS = 10
SHOWN = 500
_META = re.compile(r"<meta\b[^>]*\bname\s*=\s*[\"']narna-data[\"'][^>]*>", re.I)
_CONTENT = re.compile(r"\bcontent\s*=\s*(\"[^\"]*\"|'[^']*')", re.I)
_LIST = re.compile(r"\s*([a-z][a-z0-9_-]{0,39})\s*:\s*(private|shared|team)\s*", re.I)
_SPACE = re.compile(r"<meta\b[^>]*\bname\s*=\s*[\"']narna-space[\"']", re.I)
_USED = re.compile(r"\bnarna\.data\.(?:list|add|update|remove|photo)\(\s*([\"'`])([^\W\d_][\w -]{0,39})\1")
_SECRET_NAME = re.compile(r"passw|mật khẩu|mat ?khau|mat_khau|\botp\b|\bcvv\b|\bcvc\b|\bpin\b", re.I)
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
_adds = build_rate_limiter(limit_per_min=20)
# For one account, over all its apps: about 60 MB.
MAX_PHOTOS = 300
MAX_PHOTO_BYTES = 900_000
_PHOTO = re.compile(r"photo:([A-Za-z0-9_-]{16,32})")


def collections(app_html: str) -> dict[str, str]:
    """The lists a page keeps, and who sees each. A page inside NARNA also keeps the lists that its code uses, for the team only:
    models often write a title or the column names in the tag where team belongs, and then nothing the person typed was saved."""
    found = _declared(app_html)
    if _SPACE.search(app_html):
        for _quote, name in _USED.findall(app_html):
            if len(found) < MAX_LISTS:
                found.setdefault(name.lower(), "team")
    return found


def _declared(app_html: str) -> dict[str, str]:
    tag = _META.search(app_html)
    content = _CONTENT.search(tag[0]) if tag else None
    if not content:
        return {}
    found = [_LIST.fullmatch(part) for part in html.unescape(content[1][1:-1]).split(",")]
    return {m[1].lower(): m[2].lower() for m in [m for m in found if m][:MAX_LISTS]}


def _card_number(text: str) -> bool:
    for found in _CARD.findall(text):
        digits = [int(ch) for ch in found if ch.isdigit()][::-1]
        if digits[-1] in (3, 4, 5, 6) and sum(d if i % 2 == 0 else sum(divmod(d * 2, 10)) for i, d in enumerate(digits)) % 10 == 0:
            return True
    return False


def let_in(db: Session, app: SharedApp, request: Request) -> bool:
    """Anyone opens a public app. One for invited people needs the pass that their browser got after sign-in."""
    if not app.invited_only:
        return True
    row = db.get(SharedAppPass, hashlib.sha256((request.cookies.get(PASS_COOKIE) or "").encode()).hexdigest())
    if row is None or row.app_id != app.id or datetime.fromisoformat(_iso(row.expires_at)) < datetime.now(timezone.utc):
        return False
    return role_for(db, "app", app.id, app.org_id, row.guest_org_id) is not None


def _app(db: Session, app_id: str, name: str, request: Request) -> tuple[SharedApp, str]:
    app = db.get(SharedApp, app_id)
    if app is None or app.status != "on" or not let_in(db, app, request):
        raise HTTPException(status_code=404, detail="app not found")
    kind = collections(app.html).get(name)
    if kind is None:
        raise HTTPException(status_code=404, detail="this app has no list with that name")
    if kind == "team":
        raise HTTPException(status_code=403, detail="this list opens only inside NARNA")
    return app, kind


def _visitor(request: Request, app_id: str) -> str:
    key = request.headers.get("x-narna-visitor") or ""
    if not re.fullmatch(r"[0-9a-f]{32}", key):
        raise HTTPException(status_code=400, detail="visitor key is missing")
    return hashlib.sha256(f"{app_id}:{key}".encode()).hexdigest()


def _shown(row: SharedAppRow, visitor: str) -> dict[str, Any]:
    return {"id": row.id, "data": json.loads(row.data), "at": _iso(row.created_at), "mine": row.visitor == visitor}


def _iso(moment: datetime) -> str:
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).isoformat()


@router.get("/a/{app_id}/data/{name}", include_in_schema=False)
def list_rows(app_id: str, name: str, request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    app, kind = _app(db, app_id, name, request)
    visitor = _visitor(request, app_id)
    query = db.query(SharedAppRow).filter(SharedAppRow.app_id == app.id, SharedAppRow.collection == name, SharedAppRow.cancelled_at.is_(None))
    if kind == "private":
        query = query.filter(SharedAppRow.visitor == visitor)
    return {"ok": True, "rows": [_shown(row, visitor) for row in query.order_by(SharedAppRow.id.desc()).limit(SHOWN).all()]}


@router.post("/a/{app_id}/data/{name}", include_in_schema=False)
def add_row(
    app_id: str, name: str, body: dict[str, Any], request: Request, tasks: BackgroundTasks, db: Session = Depends(get_db)
) -> dict[str, Any]:
    from .shared_app_api import visitor_address

    app, kind = _app(db, app_id, name, request)
    visitor = _visitor(request, app_id)
    text = row_text(body.get("row"))
    allowed, _wait = _adds.allow(f"app-add:{app_id}:{visitor_address(request)}")
    if not allowed:
        raise HTTPException(status_code=429, detail="too many at once, try again in a minute")
    last = db.query(SharedAppRow).filter(SharedAppRow.app_id == app.id).order_by(SharedAppRow.id.desc()).first()
    row = insert_row(db, app, kind, name, visitor, text, tasks)
    if kind == "private":
        _tell_owner(app, last.created_at if last else None, "vừa nhận thông tin mới")
    return {"ok": True, "row": _shown(row, visitor)}


def row_text(data: Any) -> str:
    if not isinstance(data, dict) or not data:
        raise HTTPException(status_code=400, detail="a row is an object with at least one field")
    text = json.dumps(data, ensure_ascii=False)
    if len(text) > MAX_ROW_CHARS:
        raise HTTPException(status_code=400, detail="the row is too large")
    if any(_SECRET_NAME.search(str(key)) for key in data) or _card_number(text):
        raise HTTPException(status_code=400, detail="passwords, one-time codes and card numbers cannot be sent")
    return text


def insert_row(db: Session, app: SharedApp, kind: str, name: str, visitor: str, text: str, tasks: BackgroundTasks) -> SharedAppRow:
    """Save one row, with its pictures, its order in the shop, and its line for the sheet."""
    if db.query(SharedAppRow).filter(SharedAppRow.app_id == app.id).count() >= MAX_ROWS:
        raise HTTPException(status_code=409, detail="this app is full")
    row = SharedAppRow(app_id=app.id, org_id=app.org_id, collection=name, visitor=visitor, data=text)
    db.add(row)
    db.flush()
    named = _PHOTO.findall(text)
    if named:
        db.query(SharedAppPhoto).filter(
            SharedAppPhoto.app_id == app.id, SharedAppPhoto.visitor == visitor, SharedAppPhoto.row_id.is_(None), SharedAppPhoto.id.in_(named)
        ).update({"row_id": row.id}, synchronize_session=False)
    if kind == "private":
        row.order_id = links.make_order(db, app, row)
    waiting = links.queue(db, app, row, "new")
    db.commit()
    if row.order_id:
        tasks.add_task(links.tell_shop, row.order_id)
    if waiting:
        tasks.add_task(links.deliver, app.id)
    return row


def _tell_owner(app: SharedApp, last: datetime | None, what: str) -> None:
    """One note for a burst of rows, not one for each."""
    if last is not None and datetime.fromisoformat(_iso(last)) > datetime.now(timezone.utc) - timedelta(minutes=10):
        return
    from uap.workspace_ops import NotificationStore

    from .tenants import tenant_workspace

    for org_id in (app.org_id, *guests(object_session(app), "app", app.id)):
        NotificationStore(tenant_workspace(org_id)).add(
            kind="app", text=f"App “{app.title}” {what}. Xem ở Cài đặt, mục App đã chia sẻ.", ref=app.id
        )


@router.delete("/a/{app_id}/data/{name}/{row_id}", include_in_schema=False)
def remove_row(
    app_id: str, name: str, row_id: int, request: Request, tasks: BackgroundTasks, db: Session = Depends(get_db)
) -> dict[str, Any]:
    app, kind = _app(db, app_id, name, request)
    row = db.get(SharedAppRow, row_id)
    if row is None or row.cancelled_at or row.app_id != app.id or row.collection != name or row.visitor != _visitor(request, app_id):
        raise HTTPException(status_code=404, detail="row not found")
    if kind == "shared":
        db.delete(row)
        db.commit()
        return {"ok": True}
    last = db.query(func.max(SharedAppRow.cancelled_at)).filter(SharedAppRow.app_id == app.id).scalar()
    row.cancelled_at = datetime.now(timezone.utc)
    links.cancel_order(db, row)
    waiting = links.queue(db, app, row, "cancel")
    db.commit()
    if waiting:
        tasks.add_task(links.deliver, app.id)
    _tell_owner(app, last, "có người vừa hủy thông tin đã gửi")
    return {"ok": True}


def _small_jpeg(data: bytes) -> bytes:
    """The picture drawn again. What else the file held, such as the place it was taken, is gone."""
    from PIL import Image

    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as image:
            if image.width * image.height > 12_000_000:
                raise HTTPException(status_code=400, detail="the picture is too large")
            image = image.convert("RGB")
            image.thumbnail((1280, 1280))
            out = io.BytesIO()
            image.save(out, "JPEG", quality=78)
            return out.getvalue()
    except (OSError, ValueError, SyntaxError) as exc:
        raise HTTPException(status_code=400, detail="this picture cannot be read") from exc


@router.post("/a/{app_id}/photo/{name}", include_in_schema=False)
def add_photo(
    app_id: str, name: str, request: Request, body: bytes = Body(media_type="image/jpeg"), db: Session = Depends(get_db)
) -> dict[str, Any]:
    from .shared_app_api import visitor_address

    app, kind = _app(db, app_id, name, request)
    visitor = _visitor(request, app_id)
    if kind != "private":
        # Everyone would see a stranger's picture on our domain before anyone looked at it.
        raise HTTPException(status_code=400, detail="pictures go to a private list only")
    allowed, _wait = _adds.allow(f"app-add:{app_id}:{visitor_address(request)}")
    if not allowed:
        raise HTTPException(status_code=429, detail="too many at once, try again in a minute")
    return {"ok": True, "photo": keep_photo(db, app, visitor, body)}


def keep_photo(db: Session, app: SharedApp, visitor: str, body: bytes) -> str:
    if len(body) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=400, detail="the picture is too large")
    db.query(SharedAppPhoto).filter(
        SharedAppPhoto.org_id == app.org_id, SharedAppPhoto.row_id.is_(None),
        SharedAppPhoto.created_at < datetime.now(timezone.utc) - timedelta(hours=1),
    ).delete(synchronize_session=False)
    if db.query(SharedAppPhoto).filter(SharedAppPhoto.org_id == app.org_id).count() >= MAX_PHOTOS:
        db.commit()
        raise HTTPException(status_code=409, detail="this app cannot take more pictures")
    photo = SharedAppPhoto(id=secrets.token_urlsafe(16), app_id=app.id, org_id=app.org_id, visitor=visitor, image=_small_jpeg(body))
    db.add(photo)
    db.commit()
    return f"photo:{photo.id}"


def _picture(photo: SharedAppPhoto | None, app_id: str) -> Response:
    if photo is None or photo.app_id != app_id:
        raise HTTPException(status_code=404, detail="picture not found")
    headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store", "Content-Security-Policy": "default-src 'none'; sandbox"}
    return Response(photo.image, media_type="image/jpeg", headers=headers)


@router.get("/a/{app_id}/photo/{photo_id}", include_in_schema=False)
def visitor_photo(app_id: str, photo_id: str, request: Request, db: Session = Depends(get_db)) -> Response:
    app = db.get(SharedApp, app_id)
    photo = db.get(SharedAppPhoto, photo_id)
    if app is None or app.status != "on" or not let_in(db, app, request) or photo is None or photo.visitor != _visitor(request, app_id):
        raise HTTPException(status_code=404, detail="picture not found")
    return _picture(photo, app_id)


# ------------------------------------------------------------------ owner


def _owned(request: Request, org: Organization | None, db: Session, app_id: str, permission: str) -> SharedApp:
    """The owner, and the people they invited: reading needs view, deleting needs edit."""
    from .shared_app_api import _account, _allowed

    resolved, _ws, principal = _account(request, org, db, permission)
    return _allowed(db, resolved.id, app_id, "edit" if permission == "workspace.write" else "view", principal)


@router.get("/v1/apps/{app_id}/rows")
def owner_rows(
    app_id: str, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)
) -> dict[str, Any]:
    app = _owned(request, org, db, app_id, "workspace.read")
    query = db.query(SharedAppRow).filter(SharedAppRow.app_id == app.id)
    rows = [
        {"id": row.id, "list": row.collection, "data": json.loads(row.data), "at": _iso(row.created_at), "cancelled": row.cancelled_at is not None}
        for row in query.order_by(SharedAppRow.id.desc()).limit(200).all()
    ]
    return {"ok": True, "rows": rows, "total": query.count()}


@router.delete("/v1/apps/{app_id}/rows/{row_id}")
def owner_removes(
    app_id: str, row_id: int, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)
) -> dict[str, Any]:
    app = _owned(request, org, db, app_id, "workspace.write")
    row = db.get(SharedAppRow, row_id)
    if row is None or row.app_id != app.id:
        raise HTTPException(status_code=404, detail="row not found")
    db.query(SharedAppPhoto).filter(SharedAppPhoto.app_id == app.id, SharedAppPhoto.row_id == row.id).delete(synchronize_session=False)
    db.delete(row)
    db.commit()
    return {"ok": True}


@router.get("/v1/apps/{app_id}/photos/{photo_id}")
def owner_photo(
    app_id: str, photo_id: str, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)
) -> Response:
    app = _owned(request, org, db, app_id, "workspace.read")
    return _picture(db.get(SharedAppPhoto, photo_id), app.id)


def _cell(value: Any) -> str:
    if isinstance(value, str) and _PHOTO.fullmatch(value):
        return "(ảnh, xem trong NARNA)"
    text = value if isinstance(value, str) else "" if value is None else json.dumps(value, ensure_ascii=False)
    # Visitors write these cells. A spreadsheet would run one that starts like a formula.
    return f"'{text}" if text[:1] in ("=", "+", "-", "@", "\t", "\r") and not re.fullmatch(r"[+-]?[\d .,]+", text) else text


@router.get("/v1/apps/{app_id}/rows.csv")
def owner_csv(
    app_id: str, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)
) -> Response:
    app = _owned(request, org, db, app_id, "workspace.read")
    rows = db.query(SharedAppRow).filter(SharedAppRow.app_id == app.id).order_by(SharedAppRow.id).all()
    parsed = [(row, json.loads(row.data)) for row in rows]
    fields = list(dict.fromkeys(key for _row, data in parsed for key in data))
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Thời gian (UTC)", "Danh sách", "Đã hủy", *map(_cell, fields)])
    for row, data in parsed:
        writer.writerow([_iso(row.created_at)[:19].replace("T", " "), row.collection, "x" if row.cancelled_at else "", *(_cell(data.get(field)) for field in fields)])
    # The mark at the start makes Excel read the Vietnamese letters correctly.
    return Response(out.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="app.csv"'})
