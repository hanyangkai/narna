"""Greeting, Get Started and the persistent menu of one Page (Messenger Profile API).

Saving only writes to NARNA. Facebook is called from `apply` and `remove`, which run when the owner presses the
button and never by themselves. Only parts NARNA put on the Page are ever taken off again.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import guardrails, page_profiles, security
from ...database import get_db
from ...models import Organization
from ..access import get_shop_org
from ..models import Shop, ShopPage
from ..plans import aware
from . import buttons, text
from .models import MessengerProfile

router = APIRouter(prefix="/v1/shop", tags=["shop-messenger-profile"])

MAX_GREETING = 160
MAX_MENU = 3  # Meta allows 20; three fit a phone without scrolling
MAX_MENU_TITLE = 30
FIRST_NAME = "{{user_first_name}}"  # Facebook fills this in
EMPTY: dict[str, Any] = {"greeting": "", "start_text": "", "start_style": buttons.QUICK, "start_buttons": [], "menu": []}


class Button(BaseModel):
    title: str = Field("", max_length=200)
    type: Literal["rule", "url", "human"]
    rule_id: int | None = None
    url: str = Field("", max_length=2000)


class ProfileBody(BaseModel):
    greeting: str = Field("", max_length=1000)
    start_text: str = Field("", max_length=1800)
    start_style: Literal["quick", "template"] = "quick"
    start_buttons: list[Button] = Field(default_factory=list, max_length=50)
    menu: list[Button] = Field(default_factory=list, max_length=50)


def _page(db: Session, org: Organization, shop_id: int, page_pk: int) -> tuple[Shop, ShopPage]:
    shop, page = db.get(Shop, shop_id), db.get(ShopPage, page_pk)
    if shop is None or shop.org_id != org.id:
        raise HTTPException(status_code=404, detail="shop not found")
    if page is None or page.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="page not found")
    return shop, page


def _row(db: Session, shop: Shop, page: ShopPage) -> MessengerProfile:
    row = db.query(MessengerProfile).filter(MessengerProfile.page_pk == page.id).first()
    if row is None:
        row = MessengerProfile(shop_id=shop.id, page_pk=page.id, draft_json="{}", applied_json="{}", error_json="{}")
        db.add(row)
    return row


def _load(raw: str | None) -> dict[str, Any]:
    return {**EMPTY, **json.loads(raw or "{}")}


def _greeting(shop: Shop, template: str) -> str:
    return text.render(template, {"ten": FIRST_NAME, "shop": shop.name})


def _clean(db: Session, shop: Shop, page: ShopPage, data: dict[str, Any]) -> dict[str, Any]:
    """Checked settings, or 422 with the reason."""
    def bad(why: str | None) -> None:
        if why:
            raise HTTPException(status_code=422, detail=why)

    greeting, start = data["greeting"].strip(), data["start_text"].strip()
    bad(text.problem(greeting))
    bad(text.problem(start))
    if len(_greeting(shop, greeting)) > MAX_GREETING:
        bad(f"Lời chào tối đa {MAX_GREETING} ký tự")
    style = data["start_style"]
    start_buttons, why = buttons.check(db, shop, data["start_buttons"], page.id, max_items=buttons.MAX_BUTTONS[style],
                                       max_title=buttons.MAX_TITLE, urls=style == buttons.TEMPLATE)
    bad(why)
    if start_buttons and not start:
        bad("Nhập câu trả lời khi khách bấm Bắt đầu, các nút nằm dưới câu đó")
    menu, why = buttons.check(db, shop, data["menu"], page.id, max_items=MAX_MENU, max_title=MAX_MENU_TITLE, what="mục menu")
    bad(why)
    return {"greeting": greeting, "start_text": start, "start_style": style, "start_buttons": start_buttons, "menu": menu}


def _dict(db: Session, shop: Shop, row: MessengerProfile) -> dict[str, Any]:
    draft, applied = _load(row.draft_json), _load(row.applied_json)
    error = json.loads(row.error_json or "{}")
    return {
        "draft": draft, "applied": applied if row.applied_at else None,
        "applied_at": aware(row.applied_at).isoformat() if row.applied_at else None,
        "pending": draft != applied, "error": error or None,
        "unlisted_amounts": guardrails.unlisted_amounts(page_profiles.load_for_page(db, shop, db.get(ShopPage, row.page_pk)), draft["start_text"]),
        "limits": {"greeting": MAX_GREETING, "menu": MAX_MENU, "menu_title": MAX_MENU_TITLE},
    }


def graph_payload(shop: Shop, data: dict[str, Any]) -> dict[str, Any]:
    """The parts to set on the Page. A menu needs Get Started, so it brings one along."""
    out: dict[str, Any] = {}
    if data["greeting"]:
        out["greeting"] = [{"locale": "default", "text": _greeting(shop, data["greeting"])}]
    if data["start_text"] or data["menu"]:
        out["get_started"] = {"payload": buttons.START_PAYLOAD}
    if data["menu"]:
        out["persistent_menu"] = [{"locale": "default", "composer_input_disabled": False, "call_to_actions": [
            {"type": "web_url", "title": b["title"], "url": b["url"]} if b["type"] == "url"
            else {"type": "postback", "title": b["title"], "payload": buttons.payload_of(b)} for b in data["menu"]]}]
    return out


def _push(db: Session, shop: Shop, page: ShopPage, row: MessengerProfile, data: dict[str, Any]) -> None:
    """Set what `data` has, then take off what NARNA had set and `data` no longer has."""
    from ..services.facebook.graph import GraphError, get_graph
    from ..services.facebook.pages import note_graph_error

    if page.status != "connected":
        raise HTTPException(status_code=409, detail="Page chưa kết nối hoặc cần kết nối lại rồi mới áp dụng được")
    graph, token = get_graph(), security.decrypt(page.token_enc)
    before = _load(row.applied_json)
    now_set, had = graph_payload(shop, data), graph_payload(shop, before)
    stale = [f for f in ("persistent_menu", "get_started", "greeting") if f in had and f not in now_set]
    try:
        if now_set:
            graph.set_messenger_profile(token, now_set)
            # Written before the second call: if that one fails, the stale parts are still remembered.
            kept = {key: before[key] for key in ("greeting", "menu") if not data[key]}
            if not data["start_text"]:
                kept.update({key: before[key] for key in ("start_text", "start_style", "start_buttons")})
            row.applied_json = json.dumps({**data, **kept}, ensure_ascii=False)
            row.applied_at = datetime.now(timezone.utc)
        if stale:
            graph.delete_messenger_profile(token, stale)
    except GraphError as e:
        row.error_json = json.dumps({"code": e.code, "subcode": e.subcode, "message": str(e)[:300],
                                     "at": datetime.now(timezone.utc).isoformat()}, ensure_ascii=False)
        db.commit()
        note_graph_error(db, page, e)
        number = "/".join(str(n) for n in (e.code, e.subcode) if n is not None)
        raise HTTPException(status_code=502, detail=f"Facebook từ chối{f' (mã {number})' if number else ''}: {str(e)[:300]}") from e
    row.applied_json, row.error_json = json.dumps(data, ensure_ascii=False), "{}"
    row.applied_at = datetime.now(timezone.utc) if now_set else None
    db.commit()


@router.get("/shops/{shop_id}/pages/{page_pk}/messenger-profile")
def get_profile(shop_id: int, page_pk: int, org: Organization = Depends(get_shop_org),
                db: Session = Depends(get_db)) -> dict[str, Any]:
    shop, page = _page(db, org, shop_id, page_pk)
    return _dict(db, shop, _row(db, shop, page))


@router.put("/shops/{shop_id}/pages/{page_pk}/messenger-profile")
def save_profile(shop_id: int, page_pk: int, body: ProfileBody, org: Organization = Depends(get_shop_org),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    """Saves in NARNA only. The Page does not change."""
    shop, page = _page(db, org, shop_id, page_pk)
    data = _clean(db, shop, page, body.model_dump())
    row = _row(db, shop, page)
    row.draft_json = json.dumps(data, ensure_ascii=False)
    db.commit()
    return _dict(db, shop, row)


@router.post("/shops/{shop_id}/pages/{page_pk}/messenger-profile/apply")
def apply_profile(shop_id: int, page_pk: int, org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    """The owner pressed "Apply to Page": what is saved goes to Facebook."""
    shop, page = _page(db, org, shop_id, page_pk)
    row = _row(db, shop, page)
    data = _clean(db, shop, page, _load(row.draft_json))  # a rule may have been switched off since it was saved
    if data == EMPTY and not row.applied_at:
        raise HTTPException(status_code=422, detail="Chưa có gì để áp dụng. Nhập lời chào, câu Bắt đầu hoặc menu trước")
    _push(db, shop, page, row, data)
    return _dict(db, shop, row)


@router.post("/shops/{shop_id}/pages/{page_pk}/messenger-profile/remove")
def remove_profile(shop_id: int, page_pk: int, org: Organization = Depends(get_shop_org),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    """Takes everything NARNA applied off the Page. The saved settings stay."""
    shop, page = _page(db, org, shop_id, page_pk)
    row = _row(db, shop, page)
    if not row.applied_at:
        raise HTTPException(status_code=409, detail="NARNA chưa áp dụng gì lên Page này")
    _push(db, shop, page, row, dict(EMPTY))
    return _dict(db, shop, row)
