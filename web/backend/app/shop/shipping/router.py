"""HTTP API for Vietnamese shipping, mounted under /v1/shop (see `install_shop`). Self-contained: its own
route class turns `ShippingError` / `ProviderError` into the same `{detail, code}` JSON the web app already reads."""

from __future__ import annotations

import json
from typing import Any, Callable
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...auth import get_org_from_api_key
from ...database import get_db
from ...models import Organization
from .. import security
from ..models import Shop, ShopOrder
from ..orders import order_dict
from . import service
from .address import PROVINCES_2025, resolve_address
from .base import ProviderError
from .models import ShopShipment, ShopShippingConnection
from .registry import PROVIDERS, catalog
from .service import ShippingError


class ShippingRoute(APIRoute):
    def get_route_handler(self) -> Callable:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                return await original(request)
            except (ShippingError, ProviderError) as e:
                body = {"detail": str(e), "code": e.code, **getattr(e, "extra", {})}
                return JSONResponse(status_code=e.status, content=body)

        return handler


router = APIRouter(prefix="/v1/shop", tags=["shop-shipping"], route_class=ShippingRoute)


def _shop(db: Session, org: Organization, shop_id: int) -> Shop:
    shop = db.get(Shop, shop_id)
    if shop is None or shop.org_id != org.id:
        raise HTTPException(status_code=404, detail="shop not found")
    return shop


def _order(db: Session, shop: Shop, order_id: int) -> ShopOrder:
    order = db.get(ShopOrder, order_id)
    if order is None or order.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="order not found")
    return order


def _shipment(db: Session, shop: Shop, sid: int) -> ShopShipment:
    s = db.get(ShopShipment, sid)
    if s is None or s.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="shipment not found")
    return s


# --------------------------------------------------------------------------- catalog + connections
@router.get("/shipping/providers")
def shipping_providers() -> dict[str, Any]:
    return {"providers": catalog()}


class ConnectBody(BaseModel):
    token: str = Field(default="", max_length=512)
    shop_ref: str = Field(default="", max_length=64)
    sandbox: bool = False
    settings: dict[str, Any] | None = None


@router.get("/shops/{shop_id}/shipping/connections")
def list_connections(shop_id: int, org: Organization = Depends(get_org_from_api_key),
                     db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return {"connections": [service.connection_dict(c) for c in service.list_connections(db, shop)]}


@router.put("/shops/{shop_id}/shipping/connections/{provider}")
def put_connection(shop_id: int, provider: str, body: ConnectBody, org: Organization = Depends(get_org_from_api_key),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    conn = service.connect(db, shop, provider, body.token, body.shop_ref, body.sandbox, body.settings)
    return {"connection": service.connection_dict(conn)}


class SettingsBody(BaseModel):
    settings: dict[str, Any]


@router.patch("/shops/{shop_id}/shipping/connections/{provider}")
def patch_connection(shop_id: int, provider: str, body: SettingsBody, org: Organization = Depends(get_org_from_api_key),
                     db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    conn = service.update_settings(db, service.get_connection(db, shop, provider), body.settings)
    return {"connection": service.connection_dict(conn)}


@router.delete("/shops/{shop_id}/shipping/connections/{provider}")
def delete_connection(shop_id: int, provider: str, org: Organization = Depends(get_org_from_api_key),
                      db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    service.disconnect(db, service.get_connection(db, shop, provider))
    return {"ok": True}


@router.post("/shops/{shop_id}/shipping/connections/{provider}/test")
def test_connection(shop_id: int, provider: str, org: Organization = Depends(get_org_from_api_key),
                    db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    conn = service.get_connection(db, shop, provider)
    info = service.test_connection(db, conn)
    return {"ok": True, "info": info, "connection": service.connection_dict(conn)}


@router.post("/shops/{shop_id}/shipping/connections/{provider}/webhook/rotate")
def rotate_webhook(shop_id: int, provider: str, org: Organization = Depends(get_org_from_api_key),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    conn = service.get_connection(db, shop, provider)
    return {"webhook_url": service.rotate_webhook_secret(db, conn)}


# --------------------------------------------------------------------------- master data + address
@router.get("/shops/{shop_id}/shipping/master/provinces")
def master_provinces(shop_id: int, provider: str | None = None, org: Organization = Depends(get_org_from_api_key),
                     db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    conn = service.pick_connection(db, shop, provider)
    if not PROVIDERS[conn.provider].supports_master_data:
        return {"supported": False, "provider": conn.provider,
                "provinces": [{"id": None, "name": n} for n in PROVINCES_2025]}
    return {"supported": True, "provider": conn.provider,
            "provinces": [{"id": u.id, "name": u.name} for u in service.master_provinces(conn)]}


@router.get("/shops/{shop_id}/shipping/master/wards")
def master_wards(shop_id: int, province_id: int, provider: str | None = None,
                 org: Organization = Depends(get_org_from_api_key), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    conn = service.pick_connection(db, shop, provider)
    if not PROVIDERS[conn.provider].supports_master_data:
        return {"supported": False, "provider": conn.provider, "wards": []}
    return {"supported": True, "provider": conn.provider,
            "wards": [{"id": u.id, "name": u.name} for u in service.master_wards(conn, province_id)]}


class NormalizeBody(BaseModel):
    address: str = Field(min_length=1, max_length=500)
    provider: str | None = None
    overrides: dict[str, Any] | None = None


@router.post("/shops/{shop_id}/shipping/address/normalize")
def normalize_address(shop_id: int, body: NormalizeBody, org: Organization = Depends(get_org_from_api_key),
                      db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    if body.provider or service.list_connections(db, shop):
        conn = service.pick_connection(db, shop, body.provider)
        res = service.resolve(conn, body.address, body.overrides)
    else:
        res = resolve_address(body.address, None, None, body.overrides)
    return {"resolution": res.as_dict()}


# --------------------------------------------------------------------------- quote / create / lifecycle
class ShipOptions(BaseModel):
    provider: str | None = None
    address: dict[str, Any] | None = None  # owner-confirmed province/ward (names or ids) / street
    cod_amount: int | None = Field(default=None, ge=0)
    weight_g: int | None = Field(default=None, ge=1, le=50_000)
    payer: str | None = Field(default=None, pattern="^(shop|buyer)$")
    note: str | None = Field(default=None, max_length=255)


def _options(b: ShipOptions) -> dict[str, Any]:
    return {"address": b.address, "cod_amount": b.cod_amount, "weight_g": b.weight_g, "payer": b.payer, "note": b.note}


@router.post("/shops/{shop_id}/orders/{order_id}/shipping/quote")
def quote_order(shop_id: int, order_id: int, body: ShipOptions, org: Organization = Depends(get_org_from_api_key),
                db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return service.quote(db, shop, _order(db, shop, order_id), body.provider, _options(body))


@router.post("/shops/{shop_id}/orders/{order_id}/shipments")
def create_shipment(shop_id: int, order_id: int, body: ShipOptions, org: Organization = Depends(get_org_from_api_key),
                    db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    order = _order(db, shop, order_id)
    s = service.create_shipment(db, shop, order, body.provider, _options(body))
    return {"shipment": service.shipment_dict(db, s), "order": order_dict(order)}


@router.get("/shops/{shop_id}/shipments")
def list_shipments(shop_id: int, order_id: int | None = None, org: Organization = Depends(get_org_from_api_key),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    q = db.query(ShopShipment).filter(ShopShipment.shop_id == shop.id)
    if order_id is not None:
        q = q.filter(ShopShipment.order_id == order_id)
    rows = q.order_by(ShopShipment.id.desc()).limit(300).all()
    return {"shipments": [service.shipment_dict(db, s, with_events=order_id is not None) for s in rows]}


@router.get("/shops/{shop_id}/shipments/{sid}")
def get_shipment(shop_id: int, sid: int, org: Organization = Depends(get_org_from_api_key),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return {"shipment": service.shipment_dict(db, _shipment(db, shop, sid))}


@router.post("/shops/{shop_id}/shipments/{sid}/cancel")
def cancel_shipment(shop_id: int, sid: int, org: Organization = Depends(get_org_from_api_key),
                    db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    s = _shipment(db, shop, sid)
    order = _order(db, shop, s.order_id)
    s = service.cancel_shipment(db, shop, order, s)
    return {"shipment": service.shipment_dict(db, s), "order": order_dict(order)}


@router.post("/shops/{shop_id}/shipments/{sid}/refresh")
def refresh_shipment(shop_id: int, sid: int, org: Organization = Depends(get_org_from_api_key),
                     db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    s = _shipment(db, shop, sid)
    result = service.refresh_shipment(db, shop, s)
    db.refresh(s)
    return {"result": result, "shipment": service.shipment_dict(db, s)}


@router.post("/shops/{shop_id}/shipping/sync")
def sync_shipments(shop_id: int, org: Organization = Depends(get_org_from_api_key),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.sync_active(db, _shop(db, org, shop_id))


class NotifyBody(BaseModel):
    text: str | None = Field(default=None, max_length=2000)


@router.post("/shops/{shop_id}/shipments/{sid}/notify")
def notify_buyer(shop_id: int, sid: int, body: NotifyBody, org: Organization = Depends(get_org_from_api_key),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    s = _shipment(db, shop, sid)
    s = service.send_notify(db, _order(db, shop, s.order_id), s, body.text)
    return {"shipment": service.shipment_dict(db, s)}


# --------------------------------------------------------------------------- carrier webhooks (unauthenticated + secret)
async def _payload(request: Request) -> dict[str, Any]:
    raw = await request.body()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return dict(parse_qsl(raw.decode("utf-8", errors="replace")))  # GHTK posts x-www-form-urlencoded


@router.post("/shipping/webhooks/{provider}/{connection_id}")
async def carrier_webhook(provider: str, connection_id: int, request: Request,
                          db: Session = Depends(get_db)) -> dict[str, Any]:
    conn = db.get(ShopShippingConnection, connection_id)
    if conn is None or conn.provider != provider:
        raise HTTPException(status_code=404, detail="unknown connection")
    given = request.query_params.get("hash") or request.headers.get("X-Nana-Token") or ""
    if not security.safe_equals(given, service.webhook_secret(conn)):
        raise HTTPException(status_code=403, detail="invalid webhook secret")
    return service.handle_webhook(db, conn, await _payload(request))
