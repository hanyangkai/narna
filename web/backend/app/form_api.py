"""Fill in a booking or contact form on another site. It is sent only when the person presses send on the values they see."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from uap import form_fill
from uap.ids import new_id

from .agent_os_api import _require
from .auth import get_org_optional
from .database import SessionLocal, get_db
from .models import Organization
from .quota import bump_agent_turns, enforce_plan_limit
from .service_models import FormRequest

router = APIRouter()

MAX_PER_DAY = 20
_STATUS = {"busy": 503, "no_browser": 503, "no_page": 422, "no_form": 422, "changed": 409, "missing": 422, "not_sent": 422}


def _problem(exc: form_fill.FormProblem) -> HTTPException:
    return HTTPException(status_code=_STATUS.get(exc.code, 502), detail={"code": exc.code, "message": exc.detail})


def _public(row: FormRequest) -> dict[str, Any]:
    return {
        "id": row.id, "url": row.url, "pageUrl": row.page_url, "title": row.title, "fields": json.loads(row.fields), "values": json.loads(row.values),
        "button": row.button, "blocked": row.blocked, "status": row.status, "reply": row.reply, "shot": row.shot,
    }


def _find(db: Session, org_id: int, form_id: str) -> FormRequest:
    row = db.get(FormRequest, form_id)
    if row is None or row.org_id != org_id:
        raise HTTPException(status_code=404, detail="form not found")
    return row


@router.get("/v1/forms")
def forms(
    request: Request,
    session: str = "",
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.read")
    query = db.query(FormRequest).filter(FormRequest.org_id == resolved.id)
    if session:
        query = query.filter(FormRequest.session_id == session)
    return {"ok": True, "forms": [_public(row) for row in query.order_by(FormRequest.created_at.desc()).limit(20).all()]}


@router.post("/v1/forms")
def read_form(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Open the page, list the form's fields, and suggest values. Nothing is sent to the site."""
    from .main import _router_for_org

    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    url, details = str(body.get("url") or "").strip(), str(body.get("details") or "").strip()
    session_id = str(body.get("sessionId") or "")[:120]
    if not form_fill.valid_url(url):
        raise HTTPException(status_code=400, detail="url must be a web page")
    if not details or len(details) > 2000:
        raise HTTPException(status_code=400, detail="details are required, at most 2000 characters")
    since = datetime.now(timezone.utc) - timedelta(days=1)
    if db.query(FormRequest).filter(FormRequest.org_id == resolved.id, FormRequest.created_at >= since).count() >= MAX_PER_DAY:
        raise HTTPException(status_code=429, detail="too many forms today")
    enforce_plan_limit(org=resolved, projected_agent_turns=1)
    router_, org_id = _router_for_org(resolved), resolved.id
    db.close()  # the visit takes seconds, and must not hold a database connection
    try:
        found = form_fill.read_form(url)
    except form_fill.FormProblem as exc:
        raise _problem(exc) from exc
    values: dict[str, Any] = {}
    if found["blocked"] not in {"payment", "secret"}:
        today = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%A %Y-%m-%d")
        values = form_fill.suggest_values(found["fields"], details, router_, today)
    with SessionLocal() as own:
        row = FormRequest(
            id=new_id("frm"), org_id=org_id, session_id=session_id, url=url, page_url=found["url"], title=found["title"], button=found["button"],
            blocked=found["blocked"], signature=found["signature"],
            fields=json.dumps(found["fields"], ensure_ascii=False), values=json.dumps(values, ensure_ascii=False),
        )
        own.add(row)
        bump_agent_turns(org=own.get(Organization, org_id), db=own)
        own.commit()
        return {"ok": True, "form": _public(row)}


@router.post("/v1/forms/{form_id}/send")
def send_form(
    form_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Send exactly the values that the person saw when they pressed send, once."""
    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    row = _find(db, resolved.id, form_id)
    if row.blocked:
        raise HTTPException(status_code=409, detail={"code": "blocked", "message": row.blocked})
    given = body.get("values")
    if not isinstance(given, dict):
        raise HTTPException(status_code=400, detail="values are required")
    fields = json.loads(row.fields)
    values = form_fill.clean_values(fields, given)
    # A value the site would not take must be shown to the person, not dropped behind their back.
    wrong = [field["label"] for field in fields if given.get(field["id"]) not in (None, "", False) and field["id"] not in values]
    empty = [field["label"] for field in fields if field["required"] and field["id"] not in values]
    if wrong or empty or not values:
        raise HTTPException(status_code=422, detail={"code": "missing", "message": ", ".join([*wrong, *empty])[:300]})
    taken = db.query(FormRequest).filter(FormRequest.id == row.id, FormRequest.status == "draft").update(
        {"status": "sending", "values": json.dumps(values, ensure_ascii=False)}
    )
    db.commit()
    if not taken:
        raise HTTPException(status_code=409, detail={"code": "already_sent", "message": ""})
    url, signature = row.url, row.signature
    db.close()
    status, reply, shot, problem = "unsure", "", "", None
    try:
        done = form_fill.send_form(url, fields, values, signature)
        status, reply, shot = done["state"], done["reply"], done["shot"]
    except form_fill.FormProblem as exc:
        status, reply, problem = "draft", "", exc  # raised only when nothing was sent
    except Exception:  # noqa: BLE001 - the browser may have failed after the button was pressed
        status = "unsure"
    with SessionLocal() as own:
        row = own.get(FormRequest, form_id)
        row.status, row.reply, row.shot = status, reply, shot
        own.commit()
        if problem:
            raise _problem(problem)
        return {"ok": True, "form": _public(row)}


@router.delete("/v1/forms/{form_id}")
def remove_form(
    form_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Forget a form, for example to read the page again after the site changed it."""
    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    db.delete(_find(db, resolved.id, form_id))
    db.commit()
    return {"ok": True}
