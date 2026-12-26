"""Providers list their own service, area, and price, and the agent offers them to people who ask.

Off unless NARNA_SERVICE_LISTINGS_ENABLED=1. A site where others offer services may have to register
under the Vietnamese e-commerce law, so the owner of NARNA decides when to open it.
"""

from __future__ import annotations

import os
import re
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from uap.ids import new_id
from uap.service_finder import _words, set_listings
from uap.text_fold import fold

from .agent_os_api import _require
from .auth import get_org_optional
from .database import SessionLocal, get_db
from .models import Organization
from .service_models import ServiceListing

router = APIRouter()

UNITS = {"hour": "giờ", "night": "đêm", "day": "ngày", "month": "tháng", "visit": "lần", "job": "việc", "m2": "m²"}
MAX_PER_ACCOUNT = 10
MAX_PRICE = 2_000_000_000
_EVERYWHERE = ("toan quoc", "ca nuoc", "online", "nationwide")
_CITY = {"tphcm": "ho chi minh", "tp hcm": "ho chi minh", "hcm": "ho chi minh", "sai gon": "ho chi minh", "saigon": "ho chi minh", "hn": "ha noi", "hanoi": "ha noi"}


def listings_enabled() -> bool:
    return (os.environ.get("NARNA_SERVICE_LISTINGS_ENABLED") or "").strip().lower() in {"1", "true", "yes", "on"}


def _require_enabled() -> None:
    if not listings_enabled():
        raise HTTPException(status_code=404, detail="service listings are off")


def _place(text: str) -> str:
    folded = re.sub(r"[.,]", " ", fold(text))
    for short, full in _CITY.items():
        folded = re.sub(rf"\b{short}\b", full, folded)
    return " ".join(folded.split())


def _serves(listing_area: str, asked: str) -> bool:
    served, wanted = _place(listing_area), _place(asked)
    if not wanted or any(word in served for word in _EVERYWHERE):
        return True
    return served in wanted or wanted in served


def _price(row: ServiceListing) -> str:
    if row.price_from is None:
        return ""
    low = f"{row.price_from:,}".replace(",", ".")
    high = f" – {row.price_to:,}đ".replace(",", ".") if row.price_to else "đ"
    return f"{low}{high}/{UNITS.get(row.unit, row.unit)}"


def _public(row: ServiceListing) -> dict[str, Any]:
    return {
        "id": row.id, "name": row.name, "service": row.service, "about": row.about, "area": row.area,
        "price": _price(row), "phone": row.phone, "link": row.link,
    }


def matching_listings(service: str, area: str) -> list[dict[str, Any]]:
    """Listings for the finder, best match first."""
    if not listings_enabled():
        return []
    wanted = _words(service)
    db = SessionLocal()
    try:
        ranked = []
        for row in db.query(ServiceListing).order_by(ServiceListing.created_at.desc()).limit(2000):
            # One shared word is chance ("sửa xe" and "sửa ống nước"), unless the request has only one.
            hits = len(wanted & _words(f"{row.service} {row.about}"))
            if hits >= min(2, len(wanted)) and hits and _serves(row.area, area):
                ranked.append((-hits, len(ranked), row))
        ranked.sort(key=lambda item: item[:2])
        return [
            {
                "name": row.name, "page": row.service, "url": row.link, "prices": [_price(row)] if row.price_from is not None else [],
                "phones": [row.phone] if row.phone else [], "about": row.about[:240], "area": row.area, "from": "narna",
            }
            for _hits, _order, row in ranked[:3]
        ]
    finally:
        db.close()


set_listings(matching_listings)


def _text(body: dict[str, Any], key: str, limit: int, *, required: bool = False) -> str:
    value = " ".join(str(body.get(key) or "").split())
    if required and not value:
        raise HTTPException(status_code=400, detail=f"{key} is required")
    if len(value) > limit:
        raise HTTPException(status_code=400, detail=f"{key} is too long")
    return value


def _money(body: dict[str, Any], key: str) -> int | None:
    value = body.get(key)
    if value in (None, ""):
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 1000 <= value <= MAX_PRICE:
        raise HTTPException(status_code=400, detail=f"{key} must be a whole amount in VND")
    return value


@router.get("/v1/services/mine")
def my_services(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.read")
    rows = db.query(ServiceListing).filter(ServiceListing.org_id == resolved.id).order_by(ServiceListing.created_at.desc()).all()
    return {"ok": True, "enabled": listings_enabled(), "units": list(UNITS), "services": [_public(row) for row in rows]}


@router.post("/v1/services")
def add_service(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_enabled()
    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    if body.get("agreePublic") is not True:
        raise HTTPException(status_code=400, detail="agree to show this to everyone first")
    low, high = _money(body, "priceFrom"), _money(body, "priceTo")
    if high is not None and (low is None or high <= low):
        raise HTTPException(status_code=400, detail="priceTo must be higher than priceFrom")
    unit = str(body.get("unit") or "job")
    if unit not in UNITS:
        raise HTTPException(status_code=400, detail="unknown unit")
    phone = re.sub(r"[ .\-]", "", str(body.get("phone") or ""))
    if phone and not re.fullmatch(r"(?:\+84|0)\d{9}|1[89]00\d{4,6}", phone):
        raise HTTPException(status_code=400, detail="phone is not a Vietnamese number")
    link = _text(body, "link", 300)
    if link and (urlparse(link).scheme != "https" or not urlparse(link).hostname or re.search(r"[\s()<>|]", link)):
        raise HTTPException(status_code=400, detail="link must start with https://")
    if not phone and not link:
        raise HTTPException(status_code=400, detail="give a phone number or a link")
    if db.query(ServiceListing).filter(ServiceListing.org_id == resolved.id).count() >= MAX_PER_ACCOUNT:
        raise HTTPException(status_code=400, detail=f"at most {MAX_PER_ACCOUNT} services for one account")
    row = ServiceListing(
        id=new_id("svc"), org_id=resolved.id, name=_text(body, "name", 80, required=True), service=_text(body, "service", 120, required=True),
        about=_text(body, "about", 500), area=_text(body, "area", 120, required=True), price_from=low, price_to=high, unit=unit, phone=phone, link=link,
    )
    db.add(row)
    db.commit()
    return {"ok": True, "service": _public(row)}


@router.delete("/v1/services/{service_id}")
def remove_service(
    service_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    row = db.get(ServiceListing, service_id)
    if row is None or row.org_id != resolved.id:
        raise HTTPException(status_code=404, detail="service not found")
    db.delete(row)
    db.commit()
    return {"ok": True}
