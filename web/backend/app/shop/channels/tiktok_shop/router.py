"""HTTP API for the TikTok Shop channel, mounted at /v1/shop/tiktok-shop.

Public (called by TikTok):   GET /oauth/callback, POST /webhook
Operator (X-Admin-Token):    POST /admin/sync
Owner (API key, per shop):   /shops/{shop_id}/...
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...access import get_shop_org
from ....database import get_db
from ....models import Organization
from ... import security
from ... import config as shop_config
from ...engine import set_takeover
from ...models import Shop, ShopConversation, ShopMessage
from . import config
from .client import TikTokClient, get_client
from .connection import (
    active_connection, begin_authorization, complete_authorization, connection_dict, connection_for_conversation,
    connections_for_shop, consume_state, disconnect, refresh_expiring, subscribe_webhooks,
)
from .errors import TikTokApiError, TikTokAuthError, TikTokError, oauth_redirect_reason
from .messaging import owner_send
from .models import CHANNEL, CONNECTED, TikTokConnection, TikTokWebhookEvent
from .order_sync import sync_orders
from .product_sync import sync_products
from .signing import verify_webhook_signature
from .webhooks import parse_event, record_event, run_event

logger = logging.getLogger("nana-shop.tiktok")

router = APIRouter(prefix="/v1/shop/tiktok-shop", tags=["shop-tiktok"])

CONVERSATION_CLOSED_API_CODE = "45109001"  # "Unable to send messages due to conversation rules" (window expired)

CAPABILITIES: list[dict[str, Any]] = [
    {"key": "authorization", "title": "Seller authorization + token refresh", "status": "implemented",
     "scopes": [], "verification": "docs-verified, not run live"},
    {"key": "webhook_verification", "title": "Webhook signature verification", "status": "implemented",
     "scopes": [], "verification": "docs-verified against the published test vector"},
    {"key": "order_sync", "title": "Order sync (poll + ORDER_STATUS_CHANGE webhook)", "status": "implemented",
     "scopes": ["seller.order.info"], "verification": "docs-verified, not run live"},
    {"key": "product_sync", "title": "Product sync into shop knowledge", "status": "implemented",
     "scopes": ["seller.product.basic"], "verification": "docs-verified, not run live"},
    {"key": "customer_service", "title": "Buyer chat: AI reply + human takeover", "status": "implemented",
     "scopes": [config.CS_SCOPE], "requires_approval": True,
     "verification": "docs-verified, not run live; scope needs separate TikTok approval"},
    {"key": "content_posting", "title": "Shoppable video / content posting", "status": "optional_not_implemented",
     "scopes": ["creator.video.write"],
     "note": "The API exists but needs a *creator* token (user_type=1), not the seller token this channel uses."},
]


def install_tiktok_shop(app: FastAPI) -> None:
    @app.exception_handler(TikTokError)
    async def _tiktok_error(_: Request, exc: TikTokError) -> JSONResponse:
        return JSONResponse(status_code=exc.http_status, content={"detail": str(exc), "code": exc.code})

    app.include_router(router)


# --------------------------------------------------------------------------- helpers
def _shop(db: Session, org: Organization, shop_id: int) -> Shop:
    shop = db.get(Shop, shop_id)
    if shop is None or shop.org_id != org.id:
        raise HTTPException(status_code=404, detail="shop not found")
    return shop


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _require_active(db: Session, shop: Shop, connection_id: int | None = None) -> TikTokConnection:
    conn = active_connection(db, shop, connection_id)
    if conn is None:
        raise TikTokAuthError("no active TikTok Shop connection", code="not_connected")
    return conn


def _conv_dict(db: Session, c: ShopConversation) -> dict[str, Any]:
    last = db.query(ShopMessage).filter(ShopMessage.conversation_id == c.id).order_by(ShopMessage.id.desc()).first()
    return {"id": c.id, "tiktok_conversation_id": c.psid, "customer_name": c.customer_name, "channel": c.channel,
            "status": c.status, "bot_paused": c.bot_paused, "handoff_reason": c.handoff_reason,
            "last_message_at": _iso(c.last_message_at), "paused_until": _iso(c.paused_until),
            "last_text": last.text[:140] if last else ""}


def _conversation(db: Session, shop: Shop, cid: int) -> ShopConversation:
    conv = db.get(ShopConversation, cid)
    if conv is None or conv.shop_id != shop.id or conv.channel != CHANNEL:
        raise HTTPException(status_code=404, detail="conversation not found")
    return conv


# --------------------------------------------------------------------------- public
@router.get("/capabilities")
def capabilities() -> dict[str, Any]:
    missing = config.missing_config() if config.is_live() else []
    return {
        "channel": CHANNEL, "mode": config.shop_mode(), "market": "VN", "capabilities": CAPABILITIES,
        "configured": config.is_configured(),
        "missing_config": missing,
        "env_vars": {
            "app_key": ["NANA_TIKTOK_APP_KEY", "TIKTOK_SHOP_APP_KEY"],
            "app_secret": ["NANA_TIKTOK_APP_SECRET", "TIKTOK_SHOP_APP_SECRET"],
            "service_id": ["NANA_TIKTOK_SERVICE_ID", "TIKTOK_SHOP_SERVICE_ID"],
        },
    }


def _oauth_return(shop_id: int | None = None, *, ok: bool, reason: str = "", linked: int = 0,
                  skipped: int = 0) -> RedirectResponse:
    from urllib.parse import urlencode

    params: dict[str, str] = {"tab": "channels", "tiktok": "connected" if ok else "error"}
    if shop_id is not None:
        params["shop_id"] = str(shop_id)
    if reason:
        params["reason"] = reason
    if linked > 1:
        params["linked"] = str(linked)
    if skipped:
        params["skipped"] = str(skipped)
    return RedirectResponse(f"{config.redirect_after_connect()}?{urlencode(params)}", status_code=302)


@router.get("/oauth/callback")
def oauth_callback(code: str = "", state: str = "", error: str = "", db: Session = Depends(get_db)) -> RedirectResponse:
    """Seller authorization redirect target (set as the app's Redirect URL in Partner Center)."""
    shop_id: int | None = None
    try:
        if error or not code:
            raise TikTokAuthError(error or "missing authorization code", code="authorization_denied")
        shop = consume_state(db, state)
        shop_id = shop.id
        client = get_client()
        linked, skipped = complete_authorization(db, shop, client, code)
        for conn in linked:
            try:
                subscribe_webhooks(db, conn, client)
            except TikTokError as e:  # connected is connected; the owner can retry the subscription
                logger.warning("webhook subscription failed for shop %s: %s", shop.id, e)
                conn.last_error = f"webhook subscription failed: {e}"[:255]
                db.commit()
        return _oauth_return(shop.id, ok=True, linked=len(linked), skipped=skipped)
    except TikTokApiError as e:
        # Should be rare here (complete_authorization remaps); keep diagnostics if it bubbles up.
        logger.warning(
            "tiktok oauth api_error shop_id=%s api_code=%s message=%s request_id=%s",
            shop_id, e.api_code, (e.api_message or "")[:200], e.request_id or "",
        )
        return _oauth_return(shop_id, ok=False, reason=oauth_redirect_reason(e))
    except TikTokError as e:
        logger.warning(
            "tiktok oauth failed shop_id=%s reason=%s type=%s detail=%s",
            shop_id, e.code, type(e).__name__, str(e)[:200],
        )
        return _oauth_return(shop_id, ok=False, reason=oauth_redirect_reason(e))


@router.post("/webhook")
async def webhook(request: Request, background: BackgroundTasks, db: Session = Depends(get_db)) -> dict[str, Any]:
    """TikTok Shop push endpoint. Verify -> record (idempotent) -> ack fast -> process in the background."""
    key, secret = config.app_key(), config.app_secret()
    if not key or not secret:
        raise HTTPException(status_code=503, detail="NANA_TIKTOK_APP_KEY / NANA_TIKTOK_APP_SECRET not configured")
    body = await request.body()
    auth = request.headers.get("Authorization")
    if not auth:
        raise HTTPException(status_code=401, detail="missing signature")
    if not verify_webhook_signature(key, secret, body, auth):
        raise HTTPException(status_code=401, detail="invalid signature")
    try:
        ev = parse_event(body)
    except ValueError:
        return {"status": "ignored", "reason": "malformed"}
    row = record_event(db, ev)
    if row is None:
        return {"status": "duplicate", "notification_id": ev.notification_id}
    background.add_task(run_event, ev, row.id)
    return {"status": "accepted", "event_type": ev.event_type, "notification_id": ev.notification_id}


# --------------------------------------------------------------------------- operator
def sync_all(db: Session, client: TikTokClient, now: datetime | None = None) -> list[dict[str, Any]]:
    """Cron body: refresh tokens that expire soon, then reconcile orders + products for every connection."""
    now = now or datetime.now(timezone.utc)
    refresh_expiring(db, client, now)
    out: list[dict[str, Any]] = []
    for conn in db.query(TikTokConnection).filter(TikTokConnection.status == CONNECTED).all():
        shop = db.get(Shop, conn.shop_id)
        entry: dict[str, Any] = {"connection_id": conn.id}
        try:
            entry["orders"] = sync_orders(db, shop, conn, client, now)
            entry["products"] = sync_products(db, shop, conn, client, now)
        except TikTokError as e:
            db.rollback()
            entry["error"] = e.code
            logger.warning("sync failed for tiktok connection %s: %s", conn.id, e)
        out.append(entry)
    return out


@router.post("/admin/sync")
def admin_sync(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    expected = shop_config.admin_token()
    if not expected:
        raise HTTPException(status_code=503, detail="NANA_SHOP_ADMIN_TOKEN not configured")
    if not security.safe_equals(request.headers.get("X-Admin-Token", ""), expected):
        raise HTTPException(status_code=403, detail="invalid admin token")
    return {"results": sync_all(db, get_client())}


# --------------------------------------------------------------------------- owner
def _webhook_status(db: Session, conn: TikTokConnection) -> dict[str, Any]:
    rows = (db.query(TikTokWebhookEvent)
            .filter(TikTokWebhookEvent.external_shop_id == conn.tiktok_shop_id)
            .order_by(TikTokWebhookEvent.id.desc()).limit(5).all())
    last = rows[0] if rows else None
    return {
        "address": config.webhook_address(),
        "recent_count": len(rows),
        "last_event_type": last.event_type if last else None,
        "last_event_status": last.status if last else None,
        "last_event_at": _iso(last.created_at) if last else None,
        "last_error": conn.last_error or None,
    }


@router.get("/shops/{shop_id}/status")
def status(shop_id: int, org: Organization = Depends(get_shop_org),
           db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    conns = connections_for_shop(db, shop)
    return {
        "mode": config.shop_mode(),
        "configured": config.is_configured(),
        "missing_config": config.missing_config() if config.is_live() else [],
        "connections": [
            {**connection_dict(c), "webhook": _webhook_status(db, c)} for c in conns
        ],
    }


@router.post("/shops/{shop_id}/authorize")
def authorize(shop_id: int, org: Organization = Depends(get_shop_org),
              db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return begin_authorization(db, shop)


@router.delete("/shops/{shop_id}/connection")
def delete_connection(shop_id: int, connection_id: int | None = None, org: Organization = Depends(get_shop_org),
                      db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    conn = _require_active(db, shop, connection_id)
    disconnect(db, conn)
    return {"connection": connection_dict(conn)}


@router.post("/shops/{shop_id}/webhooks/subscribe")
def subscribe(shop_id: int, connection_id: int | None = None, org: Organization = Depends(get_shop_org),
              db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    conn = _require_active(db, shop, connection_id)
    return {"subscribed": subscribe_webhooks(db, conn, get_client()), "address": config.webhook_address()}


@router.post("/shops/{shop_id}/sync/orders")
def sync_orders_now(shop_id: int, connection_id: int | None = None, org: Organization = Depends(get_shop_org),
                    db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    from ...commerce import registry
    return registry.get("tiktok_shop").sync(db, shop, "orders", connection_id=connection_id)["orders"]


@router.post("/shops/{shop_id}/sync/products")
def sync_products_now(shop_id: int, connection_id: int | None = None, org: Organization = Depends(get_shop_org),
                      db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    from ...commerce import registry
    return registry.get("tiktok_shop").sync(db, shop, "products", connection_id=connection_id)["products"]


@router.get("/shops/{shop_id}/conversations")
def list_conversations(shop_id: int, status: str | None = None, org: Organization = Depends(get_shop_org),
                       db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    q = db.query(ShopConversation).filter(ShopConversation.shop_id == shop.id, ShopConversation.channel == CHANNEL)
    if status:
        q = q.filter(ShopConversation.status == status)
    rows = q.order_by(ShopConversation.last_message_at.desc()).limit(100).all()
    return {"conversations": [_conv_dict(db, c) for c in rows]}


@router.get("/shops/{shop_id}/conversations/{cid}")
def get_conversation(shop_id: int, cid: int, org: Organization = Depends(get_shop_org),
                     db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    conv = _conversation(db, shop, cid)
    msgs = db.query(ShopMessage).filter(ShopMessage.conversation_id == conv.id).order_by(ShopMessage.id).all()
    return {"conversation": _conv_dict(db, conv),
            "messages": [{"id": m.id, "role": m.role, "text": m.text, "created_at": _iso(m.created_at)}
                         for m in msgs]}


class TakeoverBody(BaseModel):
    human_takeover: bool


@router.patch("/shops/{shop_id}/conversations/{cid}")
def patch_conversation(shop_id: int, cid: int, body: TakeoverBody, org: Organization = Depends(get_shop_org),
                       db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    conv = _conversation(db, shop, cid)
    set_takeover(db, conv, body.human_takeover)
    return {"conversation": _conv_dict(db, conv)}


class ReplyBody(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@router.post("/shops/{shop_id}/conversations/{cid}/reply")
def reply(shop_id: int, cid: int, body: ReplyBody, org: Organization = Depends(get_shop_org),
          db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    conv = _conversation(db, shop, cid)
    conn = connection_for_conversation(db, shop, conv)
    if conn is None:
        raise TikTokAuthError("no active TikTok Shop connection", code="not_connected")
    try:
        owner_send(db, shop, conn, get_client(), conv, body.text)
    except TikTokApiError as e:
        if str(e.api_code) == CONVERSATION_CLOSED_API_CODE:
            raise HTTPException(status_code=409, detail="TikTok không cho phép gửi tin trong hội thoại này nữa "
                                                        "(đã hết thời gian nhắn tin)") from e
        raise
    return {"conversation": _conv_dict(db, conv)}
