"""What visitors send through a shared app: orders, bookings, votes, scores.

The app says which lists it keeps, in its own page:
    <meta name="narna-data" content="orders:private, votes:shared">
private: a visitor sees only their own rows, and the owner sees all. shared: everyone with the link sees every row.
A list that the page does not name does not exist, so an app cannot collect anything that its code does not show.
"""

from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from .auth import get_org_optional
from .database import get_db
from .models import Organization
from .rate_limit import build_rate_limiter
from .shared_app_models import SharedApp, SharedAppRow

router = APIRouter()

MAX_ROWS = 5000
MAX_ROW_CHARS = 8000
MAX_LISTS = 10
SHOWN = 500
_META = re.compile(r"<meta\b[^>]*\bname\s*=\s*[\"']narna-data[\"'][^>]*>", re.I)
_CONTENT = re.compile(r"\bcontent\s*=\s*(\"[^\"]*\"|'[^']*')", re.I)
_LIST = re.compile(r"\s*([a-z][a-z0-9_-]{0,39})\s*:\s*(private|shared)\s*", re.I)
_SECRET_NAME = re.compile(r"passw|mật khẩu|mat ?khau|mat_khau|\botp\b|\bcvv\b|\bcvc\b|\bpin\b", re.I)
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
_adds = build_rate_limiter(limit_per_min=20)


def collections(app_html: str) -> dict[str, str]:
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


def _app(db: Session, app_id: str, name: str) -> tuple[SharedApp, str]:
    app = db.get(SharedApp, app_id)
    if app is None or app.status != "on":
        raise HTTPException(status_code=404, detail="app not found")
    kind = collections(app.html).get(name)
    if kind is None:
        raise HTTPException(status_code=404, detail="this app has no list with that name")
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
    app, kind = _app(db, app_id, name)
    visitor = _visitor(request, app_id)
    query = db.query(SharedAppRow).filter(SharedAppRow.app_id == app.id, SharedAppRow.collection == name)
    if kind == "private":
        query = query.filter(SharedAppRow.visitor == visitor)
    return {"ok": True, "rows": [_shown(row, visitor) for row in query.order_by(SharedAppRow.id.desc()).limit(SHOWN).all()]}


@router.post("/a/{app_id}/data/{name}", include_in_schema=False)
def add_row(app_id: str, name: str, body: dict[str, Any], request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    from .shared_app_api import visitor_address

    app, kind = _app(db, app_id, name)
    visitor = _visitor(request, app_id)
    data = body.get("row")
    if not isinstance(data, dict) or not data:
        raise HTTPException(status_code=400, detail="a row is an object with at least one field")
    text = json.dumps(data, ensure_ascii=False)
    if len(text) > MAX_ROW_CHARS:
        raise HTTPException(status_code=400, detail="the row is too large")
    if any(_SECRET_NAME.search(str(key)) for key in data) or _card_number(text):
        raise HTTPException(status_code=400, detail="passwords, one-time codes and card numbers cannot be sent")
    allowed, _wait = _adds.allow(f"app-add:{app_id}:{visitor_address(request)}")
    if not allowed:
        raise HTTPException(status_code=429, detail="too many at once, try again in a minute")
    rows = db.query(SharedAppRow).filter(SharedAppRow.app_id == app.id)
    if rows.count() >= MAX_ROWS:
        raise HTTPException(status_code=409, detail="this app is full")
    last = rows.order_by(SharedAppRow.id.desc()).first()
    row = SharedAppRow(app_id=app.id, org_id=app.org_id, collection=name, visitor=visitor, data=text)
    db.add(row)
    db.commit()
    if kind == "private":
        _tell_owner(app, last)
    return {"ok": True, "row": _shown(row, visitor)}


def _tell_owner(app: SharedApp, last: SharedAppRow | None) -> None:
    """One note for a burst of rows, not one for each."""
    if last is not None and datetime.fromisoformat(_iso(last.created_at)) > datetime.now(timezone.utc) - timedelta(minutes=10):
        return
    from uap.workspace_ops import NotificationStore

    from .tenants import tenant_workspace

    NotificationStore(tenant_workspace(app.org_id)).add(
        kind="app", text=f"App “{app.title}” vừa nhận thông tin mới. Xem ở Cài đặt, mục App đã chia sẻ.", ref=app.id
    )


@router.delete("/a/{app_id}/data/{name}/{row_id}", include_in_schema=False)
def remove_row(app_id: str, name: str, row_id: int, request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    app, _kind = _app(db, app_id, name)
    row = db.get(SharedAppRow, row_id)
    if row is None or row.app_id != app.id or row.collection != name or row.visitor != _visitor(request, app_id):
        raise HTTPException(status_code=404, detail="row not found")
    db.delete(row)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ owner


def _owned(request: Request, org: Organization | None, db: Session, app_id: str, permission: str) -> SharedApp:
    from .shared_app_api import _account, _mine

    resolved, _ws, _principal = _account(request, org, db, permission)
    return _mine(db, resolved.id, app_id)


@router.get("/v1/apps/{app_id}/rows")
def owner_rows(
    app_id: str, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)
) -> dict[str, Any]:
    app = _owned(request, org, db, app_id, "workspace.read")
    query = db.query(SharedAppRow).filter(SharedAppRow.app_id == app.id)
    rows = [
        {"id": row.id, "list": row.collection, "data": json.loads(row.data), "at": _iso(row.created_at)}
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
    db.delete(row)
    db.commit()
    return {"ok": True}


def _cell(value: Any) -> str:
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
    writer.writerow(["Thời gian (UTC)", "Danh sách", *map(_cell, fields)])
    for row, data in parsed:
        writer.writerow([_iso(row.created_at)[:19].replace("T", " "), row.collection, *(_cell(data.get(field)) for field in fields)])
    # The mark at the start makes Excel read the Vietnamese letters correctly.
    return Response(out.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="app.csv"'})
