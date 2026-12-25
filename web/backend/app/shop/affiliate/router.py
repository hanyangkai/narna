"""HTTP API: /v1/shop/shops/{shop_id}/affiliate/*"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...auth import get_org_from_api_key
from ...database import get_db
from ...models import Organization
from ..commerce.access import role_for_request
from ..commerce.members import ADMIN_ROLES
from ..models import Shop
from . import service

router = APIRouter(prefix="/v1/shop/shops/{shop_id}/affiliate", tags=["shop-affiliate"])


def install_affiliate(app: FastAPI) -> None:
    @app.exception_handler(service.AffiliateError)
    async def _error(_: Request, exc: service.AffiliateError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content={"detail": str(exc), "code": exc.code})

    app.include_router(router)


def _shop(shop_id: int, org: Organization = Depends(get_org_from_api_key), db: Session = Depends(get_db)) -> Shop:
    shop = db.get(Shop, shop_id)
    if shop is None or shop.org_id != org.id:
        raise HTTPException(status_code=404, detail="shop not found")
    return shop


def _admin(request: Request, db: Session = Depends(get_db)) -> None:
    if role_for_request(request, db) not in ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="this action needs an owner or admin")


class KeyIn(BaseModel):
    api_key: str = Field(max_length=400)


class ItemIn(BaseModel):
    url: str
    name: str = ""
    price: int | None = Field(None, ge=0, le=2_000_000_000)
    commission_rate: float | None = Field(None, ge=0, le=100)
    notes: str = Field("", max_length=2000)
    own_link: bool = False


class PostIn(BaseModel):
    body: str | None = None
    tracking_url: str | None = None


class ApproveIn(BaseModel):
    post_ids: list[int] = Field(min_length=1, max_length=10)
    scheduled_at: datetime | None = None


class ReportIn(BaseModel):
    csv: str = Field(max_length=8_000_000)


@router.get("/today")
def today(shop: Shop = Depends(_shop), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.today(db, shop)


@router.get("/connections")
def connections(shop: Shop = Depends(_shop), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.connections(db, shop)


@router.put("/connections/accesstrade", dependencies=[Depends(_admin)])
def connect(body: KeyIn, shop: Shop = Depends(_shop), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.connect_accesstrade(db, shop, body.api_key)


@router.delete("/connections/accesstrade", dependencies=[Depends(_admin)])
def disconnect(shop: Shop = Depends(_shop), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.disconnect_accesstrade(db, shop)


@router.get("/items")
def items(shop: Shop = Depends(_shop), db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"items": service.list_items(db, shop)}


@router.post("/items")
def create(body: ItemIn, shop: Shop = Depends(_shop), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.create_item(db, shop, body.model_dump())


@router.get("/items/{item_id}")
def read(item_id: int, shop: Shop = Depends(_shop), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.read_item(db, shop, item_id)


@router.delete("/items/{item_id}")
def delete(item_id: int, shop: Shop = Depends(_shop), db: Session = Depends(get_db)) -> dict[str, Any]:
    service.delete_item(db, shop, item_id)
    return {"ok": True}


@router.post("/items/{item_id}/links")
def links(item_id: int, shop: Shop = Depends(_shop), db: Session = Depends(get_db)) -> dict[str, Any]:
    item = service.get_item(db, shop, item_id)
    service.make_links(db, shop, item, service._posts(db, item))
    return service.read_item(db, shop, item_id)


@router.post("/items/{item_id}/approve", dependencies=[Depends(_admin)])
def approve(item_id: int, body: ApproveIn, shop: Shop = Depends(_shop), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.approve(db, shop, item_id, body.post_ids, body.scheduled_at)


@router.patch("/posts/{post_id}")
def edit(post_id: int, body: PostIn, shop: Shop = Depends(_shop), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.edit_post(db, shop, post_id, body.body, body.tracking_url)


@router.post("/posts/{post_id}/posted")
def posted(post_id: int, shop: Shop = Depends(_shop), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.mark_posted(db, shop, post_id)


@router.get("/commission")
def commission(month: str | None = None, marketplace: Literal["shopee", "tiktok_shop", "lazada", "other"] | None = None,
               shop: Shop = Depends(_shop), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.commission(db, shop, month, marketplace)


@router.post("/commission/sync")
def sync(shop: Shop = Depends(_shop), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.sync(db, shop)


@router.post("/commission/shopee-report")
def shopee_report(body: ReportIn, shop: Shop = Depends(_shop), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.import_shopee(db, shop, body.csv)
