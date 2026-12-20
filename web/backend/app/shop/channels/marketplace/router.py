"""HTTP API for marketplace channels, mounted under /v1/shop (see `install_marketplaces`)."""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ....auth import get_org_from_api_key
from ....database import get_db
from ....models import Organization
from ... import config as core
from ...models import Shop
from . import chat as chat_service
from . import config, push, reviews, service
from .base import MarketplaceAdapter, MarketplaceError
from .models import ShopMpAccount, ShopMpChatMessage, ShopMpChatSession, ShopMpReview
from .registry import channels, get_adapter

logger = logging.getLogger("nana-shop")

router = APIRouter(prefix="/v1/shop", tags=["shop-marketplaces"])


def install_marketplaces(app: FastAPI) -> None:
    """Register channel adapters, error translation and routes. Called once from `install_shop`."""
    from .. import lazada, shopee  # noqa: F401  (each registers itself)

    @app.exception_handler(MarketplaceError)
    async def _mp_error(_: Request, exc: MarketplaceError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content={"detail": str(exc), "code": exc.code})

    app.include_router(router)


def _shop(db: Session, org: Organization, shop_id: int) -> Shop:
    shop = db.get(Shop, shop_id)
    if shop is None or shop.org_id != org.id:
        raise HTTPException(status_code=404, detail="shop not found")
    return shop


def _ctx(db: Session, org: Organization, shop_id: int, channel: str, account_id: int
         ) -> tuple[Shop, MarketplaceAdapter, ShopMpAccount]:
    shop = _shop(db, org, shop_id)
    adapter = get_adapter(channel)
    return shop, adapter, service.get_account(db, shop, channel, account_id)


# --------------------------------------------------------------------------- catalogue
@router.get("/shops/{shop_id}/marketplaces")
def list_marketplaces(shop_id: int, org: Organization = Depends(get_org_from_api_key),
                      db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    out = []
    for ch in channels():
        ad = get_adapter(ch)
        accs = db.query(ShopMpAccount).filter(ShopMpAccount.shop_id == shop.id, ShopMpAccount.channel == ch).all()
        out.append({
            "channel": ch, "name": ad.display_name, "configured": ad.is_configured(),
            "missing_config": ad.missing_config(),
            "capabilities": {k: v.as_dict() for k, v in ad.capabilities().items()},
            "accounts": [service.account_dict(a) for a in accs],
        })
    return {"mode": core.shop_mode(), "marketplaces": out}


# --------------------------------------------------------------------------- authorization
@router.post("/shops/{shop_id}/marketplaces/{channel}/authorize")
def authorize(shop_id: int, channel: str, org: Organization = Depends(get_org_from_api_key),
              db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    adapter = get_adapter(channel)
    res = service.begin_authorization(shop, adapter, config.callback_url(channel))
    return {"authorize_url": res["authorize_url"], "mode": core.shop_mode()}


@router.get("/marketplaces/{channel}/callback")
def oauth_callback(channel: str, request: Request, db: Session = Depends(get_db)) -> Response:
    """Browser redirect target after the seller authorizes (public: authenticated by the signed `state`)."""
    adapter = get_adapter(channel)
    params = {k: v for k, v in request.query_params.items()}
    base = f"{config.ui_url()}/shop"
    try:
        accounts = service.complete_authorization(db, adapter, params)
    except MarketplaceError as e:
        return RedirectResponse(f"{base}?{urlencode({'tab': 'channels', 'marketplace': channel, 'status': 'error', 'code': e.code})}", status_code=303)
    return RedirectResponse(
        f"{base}?{urlencode({'tab': 'channels', 'marketplace': channel, 'status': 'connected', 'accounts': len(accounts)})}", status_code=303)


@router.delete("/shops/{shop_id}/marketplaces/{channel}/accounts/{account_id}")
def disconnect(shop_id: int, channel: str, account_id: int, org: Organization = Depends(get_org_from_api_key),
               db: Session = Depends(get_db)) -> dict[str, Any]:
    _, _, acc = _ctx(db, org, shop_id, channel, account_id)
    service.disconnect(db, acc)
    return {"account": service.account_dict(acc)}


# --------------------------------------------------------------------------- sync
class OrderSync(BaseModel):
    days: int = Field(15, ge=1, le=90)


class ProductSync(BaseModel):
    overwrite_prices: bool = False


@router.post("/shops/{shop_id}/marketplaces/{channel}/accounts/{account_id}/sync/orders")
def sync_orders(shop_id: int, channel: str, account_id: int, body: OrderSync | None = None,
                org: Organization = Depends(get_org_from_api_key), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop, _, acc = _ctx(db, org, shop_id, channel, account_id)
    from ...commerce import registry
    synced = registry.get(channel).sync(
        db, shop, "orders", days=(body or OrderSync()).days, account_id=acc.id,
    )
    counts = next(item["orders"] for item in synced["results"] if item["account_id"] == acc.id)
    db.refresh(acc)
    return {"orders": counts, "account": service.account_dict(acc)}


@router.post("/shops/{shop_id}/marketplaces/{channel}/accounts/{account_id}/sync/products")
def sync_products(shop_id: int, channel: str, account_id: int, body: ProductSync | None = None,
                  org: Organization = Depends(get_org_from_api_key), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop, _, acc = _ctx(db, org, shop_id, channel, account_id)
    from ...commerce import registry
    synced = registry.get(channel).sync(
        db, shop, "products", overwrite_prices=(body or ProductSync()).overwrite_prices, account_id=acc.id,
    )
    counts = next(item["products"] for item in synced["results"] if item["account_id"] == acc.id)
    db.refresh(acc)
    return {"products": counts, "account": service.account_dict(acc)}


# --------------------------------------------------------------------------- reviews
class ReviewApprove(BaseModel):
    text: str | None = Field(None, max_length=reviews.drafting.MAX_REVIEW_REPLY)


def _review(db: Session, acc: ShopMpAccount, review_id: int) -> ShopMpReview:
    r = db.get(ShopMpReview, review_id)
    if r is None or r.account_id != acc.id:
        raise HTTPException(status_code=404, detail="review not found")
    return r


@router.post("/shops/{shop_id}/marketplaces/{channel}/accounts/{account_id}/sync/reviews")
def sync_reviews(shop_id: int, channel: str, account_id: int, org: Organization = Depends(get_org_from_api_key),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    _, adapter, acc = _ctx(db, org, shop_id, channel, account_id)
    return {"reviews": reviews.sync_reviews(db, acc, adapter), "account": service.account_dict(acc)}


@router.get("/shops/{shop_id}/marketplaces/{channel}/accounts/{account_id}/reviews")
def list_reviews(shop_id: int, channel: str, account_id: int, status: str | None = None,
                 org: Organization = Depends(get_org_from_api_key), db: Session = Depends(get_db)) -> dict[str, Any]:
    _, adapter, acc = _ctx(db, org, shop_id, channel, account_id)
    reviews._require(adapter)
    q = db.query(ShopMpReview).filter(ShopMpReview.account_id == acc.id)
    if status:
        q = q.filter(ShopMpReview.status == status)
    return {"reviews": [reviews.review_dict(r) for r in q.order_by(ShopMpReview.id.desc()).limit(200).all()]}


@router.post("/shops/{shop_id}/marketplaces/{channel}/accounts/{account_id}/reviews/{review_id}/draft")
def draft_review(shop_id: int, channel: str, account_id: int, review_id: int,
                 org: Organization = Depends(get_org_from_api_key), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop, adapter, acc = _ctx(db, org, shop_id, channel, account_id)
    reviews._require(adapter)
    return {"review": reviews.review_dict(reviews.make_draft(db, shop, _review(db, acc, review_id)))}


@router.post("/shops/{shop_id}/marketplaces/{channel}/accounts/{account_id}/reviews/{review_id}/approve")
def approve_review(shop_id: int, channel: str, account_id: int, review_id: int, body: ReviewApprove | None = None,
                   org: Organization = Depends(get_org_from_api_key), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop, adapter, acc = _ctx(db, org, shop_id, channel, account_id)
    r = reviews.approve_and_send(db, shop, acc, adapter, _review(db, acc, review_id), (body or ReviewApprove()).text)
    return {"review": reviews.review_dict(r)}


@router.post("/shops/{shop_id}/marketplaces/{channel}/accounts/{account_id}/reviews/{review_id}/skip")
def skip_review(shop_id: int, channel: str, account_id: int, review_id: int,
                org: Organization = Depends(get_org_from_api_key), db: Session = Depends(get_db)) -> dict[str, Any]:
    _, _, acc = _ctx(db, org, shop_id, channel, account_id)
    return {"review": reviews.review_dict(reviews.skip_review(db, _review(db, acc, review_id)))}


# --------------------------------------------------------------------------- chat (Lazada only, flagged)
class ChatSend(BaseModel):
    text: str = Field(..., min_length=1, max_length=chat_service.drafting.MAX_CHAT_REPLY)


def _session(db: Session, acc: ShopMpAccount, session_pk: int) -> ShopMpChatSession:
    s = db.get(ShopMpChatSession, session_pk)
    if s is None or s.account_id != acc.id:
        raise HTTPException(status_code=404, detail="chat session not found")
    return s


@router.post("/shops/{shop_id}/marketplaces/{channel}/accounts/{account_id}/chat/sync")
def chat_sync(shop_id: int, channel: str, account_id: int, org: Organization = Depends(get_org_from_api_key),
              db: Session = Depends(get_db)) -> dict[str, Any]:
    _, adapter, acc = _ctx(db, org, shop_id, channel, account_id)
    return {"chat": chat_service.sync_history(db, acc, adapter), "account": service.account_dict(acc)}


@router.get("/shops/{shop_id}/marketplaces/{channel}/accounts/{account_id}/chat/sessions")
def chat_sessions(shop_id: int, channel: str, account_id: int, org: Organization = Depends(get_org_from_api_key),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    _, adapter, acc = _ctx(db, org, shop_id, channel, account_id)
    chat_service.require_chat(adapter)
    rows = (db.query(ShopMpChatSession).filter(ShopMpChatSession.account_id == acc.id)
            .order_by(ShopMpChatSession.last_message_at.desc()).limit(200).all())
    return {"sessions": [chat_service.session_dict(s) for s in rows]}


@router.get("/shops/{shop_id}/marketplaces/{channel}/accounts/{account_id}/chat/sessions/{session_pk}/messages")
def chat_messages(shop_id: int, channel: str, account_id: int, session_pk: int,
                  org: Organization = Depends(get_org_from_api_key), db: Session = Depends(get_db)) -> dict[str, Any]:
    _, adapter, acc = _ctx(db, org, shop_id, channel, account_id)
    chat_service.require_chat(adapter)
    s = _session(db, acc, session_pk)
    rows = db.query(ShopMpChatMessage).filter(ShopMpChatMessage.session_pk == s.id).order_by(ShopMpChatMessage.id).all()
    return {"session": chat_service.session_dict(s), "messages": [chat_service.message_dict(m) for m in rows]}


@router.post("/shops/{shop_id}/marketplaces/{channel}/accounts/{account_id}/chat/sessions/{session_pk}/draft")
def chat_draft(shop_id: int, channel: str, account_id: int, session_pk: int,
               org: Organization = Depends(get_org_from_api_key), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop, adapter, acc = _ctx(db, org, shop_id, channel, account_id)
    chat_service.require_chat(adapter)
    s = chat_service.make_draft(db, shop, _session(db, acc, session_pk), adapter.display_name)
    return {"session": chat_service.session_dict(s)}


@router.post("/shops/{shop_id}/marketplaces/{channel}/accounts/{account_id}/chat/sessions/{session_pk}/send")
def chat_send(shop_id: int, channel: str, account_id: int, session_pk: int, body: ChatSend,
              org: Organization = Depends(get_org_from_api_key), db: Session = Depends(get_db)) -> dict[str, Any]:
    _, adapter, acc = _ctx(db, org, shop_id, channel, account_id)
    msg = chat_service.send_reply(db, acc, adapter, _session(db, acc, session_pk), body.text)
    return {"message": chat_service.message_dict(msg)}


# --------------------------------------------------------------------------- push / webhook
@router.post("/marketplaces/{channel}/webhook")
async def webhook(channel: str, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)) -> Response:
    adapter = get_adapter(channel)
    body = await request.body()
    headers = {k.lower(): v for k, v in request.headers.items()}
    url = adapter_callback_url(adapter, request)
    process, key = push.accept_push(db, adapter, url=url, headers=headers, body=body)
    if process:
        background.add_task(push.process_push, channel, body, key)
    status, text = adapter.webhook_ack()
    return Response(content=text, status_code=status)


def adapter_callback_url(adapter: MarketplaceAdapter, request: Request) -> str:
    """The exact URL registered with the platform (Shopee signs it into the push)."""
    override = getattr(adapter, "push_url", None)
    url = override() if callable(override) else ""
    return url or config.webhook_url(adapter.channel)
