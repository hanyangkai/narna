"""HTTP API for channels (mounted under /v1/shop by `install_shop`).

Public:   GET /channels                      capability catalogue (what iOS/web render)
          GET|POST /channels/{key}/webhook   verified webhooks for every channel
          GET /channels/{zalo|threads}/oauth/callback
Per shop: GET /shops/{id}/channels           catalogue + connection status per channel
          POST /shops/{id}/channels/instagram/connect
          POST /shops/{id}/channels/{zalo|threads}/oauth/connect-url
          DELETE /shops/{id}/channels/{key}
          PUT /shops/{id}/channels/zalo/zns
          POST|GET /shops/{id}/channels/{key}/publish , /channels/posts ...
"""

from __future__ import annotations

import json
import logging
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..access import get_shop_org
from ...database import get_db
from ...models import Organization
from .. import config, security
from ..models import Shop, ShopChannelPost
from . import instagram, registry, service, threads, tokens, zalo, zns
from .base import ChannelError, PublishRequest, WebhookAuthError
from .store import ChannelStoreError, disconnect, post_dict

logger = logging.getLogger("nana-shop")
channels_router = APIRouter(prefix="/v1/shop", tags=["shop-channels"])

_STATUS = {
    "no_page": 409, "no_instagram": 409, "account_taken": 409, "channel_limit": 409, "no_account": 409,
    "bad_state": 400, "state_expired": 400, "not_configured": 503, "oauth_failed": 502, "plan_required": 402,
    "zns_disabled": 409, "invalid_template": 422, "invalid_param_map": 422, "invalid_account": 422,
    "bad_request": 422, "unsupported": 409, "needs_reauth": 409, "rate_limited": 429, "processing": 202,
}


def install_channel_errors(app: FastAPI) -> None:
    @app.exception_handler(ChannelStoreError)
    @app.exception_handler(ChannelError)
    async def _channel_error(_: Request, exc: Exception) -> JSONResponse:  # type: ignore[misc]
        code = getattr(exc, "code", "channel_error")
        return JSONResponse(status_code=_STATUS.get(code, 502 if isinstance(exc, ChannelError) else 400),
                            content={"detail": str(exc), "code": code})


def _shop(db: Session, org: Organization, shop_id: int) -> Shop:
    shop = db.get(Shop, shop_id)
    if shop is None or shop.org_id != org.id:
        raise HTTPException(status_code=404, detail="shop not found")
    return shop


def _adapter(key: str):
    registry.ensure_loaded()
    if key not in registry.ADAPTERS:
        raise HTTPException(status_code=404, detail="unknown channel")
    return registry.ADAPTERS[key]


# --------------------------------------------------------------------------- public
@channels_router.get("/channels")
def channel_catalog() -> dict[str, Any]:
    """Static capability catalogue: channel keys, capabilities, unsupported-by-platform notes, permissions."""
    return {"channels": registry.catalog(), "mode": config.shop_mode()}


@channels_router.get("/channels/{channel}/webhook")
def webhook_verify(channel: str, request: Request) -> Response:
    challenge = _adapter(channel).verify_subscription(dict(request.query_params))
    if challenge is None:
        raise HTTPException(status_code=403, detail="invalid verify token")
    return PlainTextResponse(challenge)


@channels_router.post("/channels/{channel}/webhook")
async def webhook_receive(channel: str, request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    adapter = _adapter(channel)
    body = await request.body()
    try:
        adapter.check_webhook(request.headers, body)
    except WebhookAuthError as e:
        if e.status == 200:  # acknowledge (platform URL check) without processing anything
            return {"status": "ignored", "reason": e.detail}
        raise HTTPException(status_code=e.status, detail=e.detail) from e
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as e:
        raise HTTPException(status_code=400, detail="invalid JSON") from e
    results = await run_in_threadpool(adapter.process_webhook, db, payload)
    return {"status": "ok", "results": results}


def _oauth_redirect(channel: str, ok: bool, message: str = "") -> RedirectResponse:
    q = {"tab": "channels", "channel": channel, "oauth": "ok" if ok else "error"}
    if message:
        q["message"] = message[:200]
    return RedirectResponse(f"{config.workspace_url()}/social-business?{urlencode(q)}", status_code=302)


@channels_router.get("/channels/zalo/oauth/callback")
def zalo_oauth_callback(request: Request, db: Session = Depends(get_db)) -> RedirectResponse:
    q = request.query_params
    if q.get("error") or not q.get("code"):
        return _oauth_redirect("zalo", False, q.get("error_description") or q.get("error") or "Zalo từ chối cấp quyền")
    try:
        zalo.complete_oauth(db, q.get("state", ""), q.get("code", ""), q.get("oa_id", ""))
    except (ChannelStoreError, ChannelError) as e:
        return _oauth_redirect("zalo", False, str(e))
    return _oauth_redirect("zalo", True)


@channels_router.get("/channels/threads/oauth/callback")
def threads_oauth_callback(request: Request, db: Session = Depends(get_db)) -> RedirectResponse:
    q = request.query_params
    if q.get("error") or not q.get("code"):
        return _oauth_redirect("threads", False, q.get("error_description") or q.get("error") or "Threads từ chối cấp quyền")
    try:
        threads.complete_oauth(db, q.get("state", ""), q.get("code", ""))
    except (ChannelStoreError, ChannelError) as e:
        return _oauth_redirect("threads", False, str(e))
    return _oauth_redirect("threads", True)


@channels_router.post("/admin/channels/refresh-tokens")
def admin_refresh_tokens(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    expected = config.admin_token()
    if not expected:
        raise HTTPException(status_code=503, detail="NANA_SHOP_ADMIN_TOKEN not configured")
    if not security.safe_equals(request.headers.get("X-Admin-Token", ""), expected):
        raise HTTPException(status_code=401, detail="invalid admin token")
    return {"results": tokens.refresh_expiring(db)}


# --------------------------------------------------------------------------- per shop
@channels_router.get("/shops/{shop_id}/channels")
def shop_channels(shop_id: int, org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return {"mode": config.shop_mode(), "channels": registry.manifest(db, shop)}


class InstagramConnect(BaseModel):
    page_pk: int | None = None
    ig_user_id: str = ""


@channels_router.post("/shops/{shop_id}/channels/instagram/connect")
def instagram_connect(shop_id: int, body: InstagramConnect, org: Organization = Depends(get_shop_org),
                      db: Session = Depends(get_db)) -> dict[str, Any]:
    from .store import account_dict

    shop = _shop(db, org, shop_id)
    row = instagram.connect_instagram(db, shop, body.page_pk, body.ig_user_id)
    return {"account": account_dict(row)}


@channels_router.post("/shops/{shop_id}/channels/{channel}/oauth/connect-url")
def oauth_start(shop_id: int, channel: str, org: Organization = Depends(get_shop_org),
                db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    if channel == "zalo":
        return zalo.start_oauth(db, shop)
    if channel == "threads":
        return threads.start_oauth(db, shop)
    raise HTTPException(status_code=404, detail="channel has no OAuth connect flow")


@channels_router.delete("/shops/{shop_id}/channels/{channel}")
def channel_disconnect(shop_id: int, channel: str, account_pk: int | None = None,
                       org: Organization = Depends(get_shop_org),
                       db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    if channel == "facebook":
        raise HTTPException(status_code=400, detail="Facebook Page được ngắt kết nối ở mục «Page & Nội dung»")
    _adapter(channel)
    n = disconnect(db, shop, channel, account_pk)
    if account_pk is not None and not n:
        raise HTTPException(status_code=404, detail="account not found")
    return {"disconnected": n}


class ZnsBody(BaseModel):
    enabled: bool
    account_id: str | None = None
    template_id: str = ""
    param_map: dict[str, str] | None = None


@channels_router.put("/shops/{shop_id}/channels/zalo/zns")
def zalo_zns(shop_id: int, body: ZnsBody, org: Organization = Depends(get_shop_org),
             db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return {"zns": zns.configure_zns(db, shop, body.enabled, body.template_id, body.param_map, body.account_id)}


class PublishBody(BaseModel):
    kind: str = "post"
    text: str = Field("", max_length=5000)
    image_url: str = ""
    video_url: str = ""
    share_to_feed: bool = True
    account_id: str | None = None


@channels_router.post("/shops/{shop_id}/channels/{channel}/publish")
def channel_publish(shop_id: int, channel: str, body: PublishBody, org: Organization = Depends(get_shop_org),
                    db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    _adapter(channel)
    req = PublishRequest(kind=body.kind, text=body.text.strip(), image_url=body.image_url.strip(),
                         video_url=body.video_url.strip(), share_to_feed=body.share_to_feed)
    return {"post": post_dict(service.publish(db, shop, channel, req, body.account_id))}


@channels_router.get("/shops/{shop_id}/channels/posts")
def channel_posts(shop_id: int, channel: str | None = None, org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    q = db.query(ShopChannelPost).filter(ShopChannelPost.shop_id == shop.id)
    if channel:
        q = q.filter(ShopChannelPost.channel == channel)
    return {"posts": [post_dict(p) for p in q.order_by(ShopChannelPost.id.desc()).limit(100).all()]}


@channels_router.post("/shops/{shop_id}/channels/posts/{post_id}/refresh")
def channel_post_refresh(shop_id: int, post_id: int, org: Organization = Depends(get_shop_org),
                         db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    post = db.get(ShopChannelPost, post_id)
    if post is None or post.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="post not found")
    return {"post": post_dict(service.refresh_post(db, shop, post))}


@channels_router.post("/shops/{shop_id}/channels/threads/sync")
def threads_sync(shop_id: int, org: Organization = Depends(get_shop_org),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    """Polling fallback while the `replies` webhook is not approved: pull replies under the latest posts."""
    shop = _shop(db, org, shop_id)
    return {"results": threads.sync_replies(db, shop)}


@channels_router.get("/shops/{shop_id}/channels/threads/insights")
def threads_insights(shop_id: int, account_id: str | None = None, org: Organization = Depends(get_shop_org),
                     db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    adapter = threads.get_adapter()
    ref = service.pick_account(db, shop, adapter, account_id)
    return {"insights": adapter.insights(ref), "account": ref.name}


class SimulateBody(BaseModel):
    kind: str = "message"  # message | comment
    text: str = Field(min_length=1, max_length=2000)
    sender: str = ""
    account_id: str | None = None


@channels_router.post("/shops/{shop_id}/channels/{channel}/simulate")
def channel_simulate(shop_id: int, channel: str, body: SimulateBody, org: Organization = Depends(get_shop_org),
                     db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    _adapter(channel)
    return {"results": service.simulate(db, shop, channel, body.kind, body.text, body.sender, body.account_id)}
