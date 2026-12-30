"""HTTP API for the shop assistant, mounted at /v1/shop."""

from __future__ import annotations

import csv
import io
import json
import logging
import os
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .access import get_shop_org
from ..database import get_db
from ..models import Organization
from . import addons as addon_registry
from . import billing, comment_orders, config, deletion, owner_assistant, security
from . import page_profiles
from . import setup as setup_service
from .channels import registry as channel_registry
from .channels import service as channel_service
from .channels.comments import owner_result
from .channels.router import channels_router, install_channel_errors
from .disclosure import without_intro
from .engine import handle_customer_message, owner_reply, set_takeover
from .knowledge import load_knowledge, save_knowledge
from .llm import get_provider
from .models import (
    Shop, ShopAddon, ShopAdDraft, ShopComment, ShopConversation, ShopInvoice, ShopMessage, ShopOrder,
    ShopOwnerChat, ShopPage, ShopPost,
)
from .orders import ORDER_STATUSES, order_dict
from .plans import MAX_SHOPS, PLANS, apply_trial, downgrade_if_expired, effective_plan, plan_allows, plan_spec, public_plan_dict
from .seed import preset_catalog, seed_preset
from .services.facebook import ads as ads_service
from .services.facebook import pages as pages_service
from .services.facebook import registry, webhook_jobs
from .channels.base import ChannelError
from .services.facebook.graph import GraphError, GuardrailViolation, get_graph
from .shipping import router as shipping_router
from .skills import router as skills_router
from .usage import quota_status

logger = logging.getLogger("nana-shop")
router = APIRouter(prefix="/v1/shop", tags=["shop"])

_STATUS = {
    "plan_required": 402, "plan_limit": 402, "page_taken": 409, "no_page": 409, "no_ad_account": 409,
    "already_published": 409, "has_blank": 422, "locked": 409, "budget_cap": 422, "bad_schedule_time": 422, "graph_error": 502,
    "subscribe_failed": 502, "vietqr_not_configured": 503,
    "not_configured": 503, "oauth_failed": 502, "bad_state": 400, "state_expired": 400,
    "no_pages": 409, "unknown_page": 404,
    "source_unreadable": 422, "empty_source": 422, "too_many_drafts": 429, "draft_failed": 503,
}


def install_shop(app: FastAPI) -> None:
    """Mount the router and translate module errors into clean JSON responses."""

    @app.exception_handler(pages_service.PageError)
    @app.exception_handler(ads_service.AdsError)
    async def _coded(_: Request, exc: Exception) -> JSONResponse:  # type: ignore[misc]
        code = getattr(exc, "code", "error")
        return JSONResponse(status_code=_STATUS.get(code, 400), content={"detail": str(exc), "code": code})

    @app.exception_handler(billing.BillingError)
    async def _billing(_: Request, exc: billing.BillingError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content={"detail": str(exc), "code": exc.code})

    @app.exception_handler(GuardrailViolation)
    async def _guard(_: Request, exc: GuardrailViolation) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc), "code": "guardrail"})

    from .security import ShopSecretMissing

    @app.exception_handler(ShopSecretMissing)
    async def _shop_secret(_: Request, exc: ShopSecretMissing) -> JSONResponse:
        logger.error("shop secret missing: %s", exc)
        return JSONResponse(status_code=503, content={"detail": "Chưa kết nối được lúc này. Bạn liên hệ hỗ trợ Nana nhé.", "code": exc.code})

    from .channels.marketplace import install_marketplaces  # Shopee / Lazada: see docs/channels/
    from .crm.router import router as crm_router
    from .commerce.router import install_commerce

    install_marketplaces(app)
    install_channel_errors(app)
    channel_registry.ensure_loaded()
    from .stats import router as stats_router

    app.include_router(router)
    app.include_router(stats_router)
    app.include_router(channels_router)
    app.include_router(shipping_router)
    app.include_router(crm_router)
    from .workspace import dispatch_automation, router as workspace_router
    from .addons.registry import EXTRA_DISPATCHERS

    if dispatch_automation not in EXTRA_DISPATCHERS:
        EXTRA_DISPATCHERS.append(dispatch_automation)
    from .care.router import router as care_router

    app.include_router(care_router)
    from .care.messenger_menu import router as messenger_menu_router

    app.include_router(messenger_menu_router)
    from .loyalty.router import router as loyalty_router

    app.include_router(loyalty_router)
    app.include_router(skills_router)
    app.include_router(workspace_router)
    from .workspace.spec_router import router as spec_router

    app.include_router(spec_router)
    from .video.router import install_video

    install_video(app)
    install_commerce(app)
    from .affiliate.router import install_affiliate

    install_affiliate(app)


# --------------------------------------------------------------------------- helpers
def _shop(db: Session, org: Organization, shop_id: int) -> Shop:
    shop = db.get(Shop, shop_id)
    if shop is None or shop.org_id != org.id:
        raise HTTPException(status_code=404, detail="shop not found")
    return shop


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def shop_dict(shop: Shop) -> dict[str, Any]:
    downgrade_if_expired(shop)
    eff = effective_plan(shop)
    return {"id": shop.id, "name": shop.name, "preset": shop.preset, "is_demo": bool(shop.is_demo), "plan": shop.plan,
            "effective_plan": eff, "is_trial": bool(getattr(shop, "is_trial", False) and eff != "free"),
            "plan_expires_at": _iso(shop.plan_expires_at), "plan_name": PLANS[eff]["name"],
            "language": getattr(shop, "language", None) or "vi",
            "currency": getattr(shop, "currency", None) or "VND",
            "timezone": getattr(shop, "timezone", None) or "Asia/Ho_Chi_Minh"}


def conv_dict(db: Session, c: ShopConversation, with_last: bool = True) -> dict[str, Any]:
    d = {"id": c.id, "psid": c.psid, "customer_name": c.customer_name, "channel": c.channel,
         "platform": channel_registry.platform_of(c.channel), "status": c.status,
         "bot_paused": c.bot_paused, "handoff_reason": c.handoff_reason, "last_message_at": _iso(c.last_message_at),
         "paused_until": _iso(c.paused_until)}
    if with_last:
        m = db.query(ShopMessage).filter(ShopMessage.conversation_id == c.id).order_by(ShopMessage.id.desc()).first()
        d["last_text"] = without_intro(m)[:140] if m else ""
    return d


# --------------------------------------------------------------------------- public
@router.get("/presets")
def list_presets() -> dict[str, Any]:
    return {"presets": preset_catalog()}


@router.get("/plans")
def list_plans(db: Session = Depends(get_db)) -> dict[str, Any]:
    return billing.plans_catalogue(db)


@router.get("/facebook/webhook")
def fb_webhook_verify(request: Request) -> Response:
    q = request.query_params
    expected = config.fb_verify_token()
    if q.get("hub.mode") == "subscribe" and expected and security.safe_equals(q.get("hub.verify_token", ""), expected):
        return PlainTextResponse(q.get("hub.challenge", ""))
    raise HTTPException(status_code=403, detail="invalid verify token")


# Kept for tests and callers that still import the sync dispatcher.
process_webhook_payload = webhook_jobs.process_webhook_payload


@router.post("/facebook/webhook")
async def fb_webhook_receive(
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Verify Meta signature, persist durably, ack <1s, process AI replies in the background."""
    secret = config.fb_app_secret()
    if not secret:
        raise HTTPException(status_code=503, detail="NANA_FB_APP_SECRET not configured")
    body = await request.body()
    sig = request.headers.get("X-Hub-Signature-256")
    if not sig:
        raise HTTPException(status_code=401, detail="missing X-Hub-Signature-256")
    if not security.verify_meta_signature(secret, body, sig):
        raise HTTPException(status_code=403, detail="invalid signature")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as e:
        raise HTTPException(status_code=400, detail="invalid JSON") from e
    if not isinstance(payload, dict) or payload.get("object") != "page":
        return {"status": "ignored", "accepted": False}
    row = webhook_jobs.enqueue(db, body, payload)
    if row is None:
        # Identical body already accepted (Meta retry or test re-post). Ack without reprocessing.
        out: dict[str, Any] = {"status": "ok", "accepted": True, "duplicate": True}
        if os.environ.get("NANA_FB_WEBHOOK_INLINE") == "1":
            out["results"] = [{"status": "duplicate", "reason": "delivery"}]
        return out
    # Tests set NANA_FB_WEBHOOK_INLINE=1 so helpers can still assert on `results`.
    # Production leaves it unset: ack fast, process via BackgroundTasks + durable worker.
    if os.environ.get("NANA_FB_WEBHOOK_INLINE") == "1":
        results = webhook_jobs.process_row(db, row.id)
        return {"status": "ok", "accepted": True, "duplicate": False, "results": results}
    background.add_task(webhook_jobs.run_row, row.id)
    return {"status": "ok", "accepted": True, "duplicate": False}


@router.post("/billing/webhooks/sepay")
async def sepay_webhook(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        payload = await request.json()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="invalid JSON") from e
    return await run_in_threadpool(  # waits for a row lock, so it must not hold up every other request
        billing.handle_sepay, db, request.headers.get("Authorization"), payload if isinstance(payload, dict) else {})


@router.post("/billing/webhooks/casso")
async def casso_webhook(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        payload = await request.json()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="invalid JSON") from e
    token = request.headers.get("secure-token") or request.headers.get("Secure-Token")
    return await run_in_threadpool(billing.handle_casso, db, token, payload if isinstance(payload, dict) else {})


def _require_admin(request: Request) -> None:
    expected = config.admin_token()
    if not expected:
        raise HTTPException(status_code=503, detail="NANA_SHOP_ADMIN_TOKEN not configured")
    if not security.safe_equals(request.headers.get("X-Admin-Token", ""), expected):
        raise HTTPException(status_code=401, detail="invalid admin token")


@router.post("/admin/invoices/{ref_code}/confirm")
def admin_confirm_invoice(ref_code: str, request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    _require_admin(request)
    inv = db.query(ShopInvoice).filter(ShopInvoice.ref_code == ref_code.upper()).first()
    if inv is None:
        raise HTTPException(status_code=404, detail="invoice not found")
    already = inv.status == "paid"
    billing.confirm_invoice(db, inv, "manual", f"manual:{inv.ref_code}")
    return {"ok": True, "already_paid": already, "invoice": billing.invoice_dict(inv)}


@router.get("/admin/invoices")
def admin_list_invoices(request: Request, status: str | None = None, db: Session = Depends(get_db)) -> dict[str, Any]:
    _require_admin(request)
    return {"invoices": billing.list_invoices_admin(db, status=status)}


@router.get("/admin/payments/unmatched")
def admin_unmatched_payments(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Transfers that did not auto-activate (missing ref, wrong amount, unknown ref) — includes historical Casso rows."""
    _require_admin(request)
    return {"payments": billing.list_unmatched(db)}


class ResolveUnmatchedBody(BaseModel):
    invoice_ref: str | None = None
    dismiss: bool = False
    note: str = ""


@router.post("/admin/payments/unmatched/{event_id}/resolve")
def admin_resolve_unmatched(event_id: int, body: ResolveUnmatchedBody, request: Request,
                            db: Session = Depends(get_db)) -> dict[str, Any]:
    _require_admin(request)
    return {"payment": billing.resolve_unmatched(
        db, event_id, invoice_ref=body.invoice_ref, dismiss=body.dismiss, note=body.note)}


class FxRateBody(BaseModel):
    usd_vnd: int


@router.get("/admin/fx-rate")
def admin_get_fx(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    _require_admin(request)
    return {"usd_vnd": billing.get_fx_rate(db)}


@router.put("/admin/fx-rate")
def admin_set_fx(body: FxRateBody, request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    _require_admin(request)
    row = billing.set_fx_rate(db, body.usd_vnd)
    return {"usd_vnd": row.usd_vnd, "updated_at": row.updated_at.isoformat() if row.updated_at else None}


@router.get("/admin/usage-report")
def admin_usage_report(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    _require_admin(request)
    return billing.admin_usage_report(db)


@router.get("/admin/renewal-reminders")
def admin_renewal_reminders(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Due 3-day and 1-day renewal reminders with pay links (for cron / manual send)."""
    _require_admin(request)
    return {"reminders": billing.due_renewal_reminders(db)}


@router.post("/data-deletion")
async def meta_data_deletion(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Meta 'Data Deletion Request Callback URL' (signed_request form post)."""
    secret = config.fb_app_secret()
    if not secret:
        raise HTTPException(status_code=503, detail="NANA_FB_APP_SECRET not configured")
    form = await request.form()
    data = deletion.parse_signed_request(str(form.get("signed_request") or ""), secret)
    if data is None or not data.get("user_id"):
        raise HTTPException(status_code=403, detail="invalid signed_request")
    req = deletion.request_deletion(db, str(data["user_id"]))
    return {"url": deletion.status_url(req.confirmation_code), "confirmation_code": req.confirmation_code}


@router.get("/data-deletion/status")
def data_deletion_status(code: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    from .models import ShopDeletionRequest

    row = db.query(ShopDeletionRequest).filter(ShopDeletionRequest.confirmation_code == code).first()
    if row is None:
        raise HTTPException(status_code=404, detail="unknown confirmation code")
    return {"confirmation_code": code, "status": row.status, "deleted_conversations": row.deleted_conversations,
            "requested_at": _iso(row.created_at)}


# --------------------------------------------------------------------------- shops
class ShopCreate(BaseModel):
    name: str = Field("", max_length=255)
    preset: str | None = None
    reuse_if_any: bool = False


@router.get("/shops")
def list_shops(request: Request, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    from .access import member_from_request

    shops = db.query(Shop).filter(Shop.org_id == org.id).order_by(Shop.id).all()
    member = member_from_request(request, db)
    if member is not None:
        shops = [shop for shop in shops if shop.id == member.shop_id]
    return {"shops": [shop_dict(s) for s in shops]}


@router.post("/shops")
def create_shop(body: ShopCreate, org: Organization = Depends(get_shop_org),
                db: Session = Depends(get_db)) -> dict[str, Any]:
    from .presets import PRESETS

    if body.reuse_if_any:
        existing = db.query(Shop).filter(Shop.org_id == org.id).order_by(Shop.id).first()
        if existing is not None:
            return {"shop": shop_dict(existing), "created": False}
    if body.preset:
        if body.preset not in PRESETS:
            raise HTTPException(status_code=404, detail="unknown preset")
        shop, created = seed_preset(db, org.id, body.preset)
        return {"shop": shop_dict(shop), "created": created}
    siblings = db.query(Shop).filter(Shop.org_id == org.id).order_by(Shop.id).all()
    if len(siblings) >= MAX_SHOPS:
        raise HTTPException(status_code=409, detail=f"Mỗi tài khoản mở được tối đa {MAX_SHOPS} shop")
    name = body.name.strip() or (org.name or "").strip() or "Social business"
    shop = Shop(org_id=org.id, name=name[:255], preset="custom", plan="free")
    if not siblings:
        apply_trial(shop)  # every new org gets a 7-day Pro trial, no card
    else:  # the plan belongs to the account, so another shop starts on the plan already running
        best = max(siblings, key=lambda s: list(PLANS).index(effective_plan(s)))
        if effective_plan(best) != "free":
            shop.plan, shop.plan_expires_at, shop.is_trial = best.plan, best.plan_expires_at, best.is_trial
    db.add(shop)
    db.commit()
    return {"shop": shop_dict(shop), "created": True}


@router.get("/shops/{shop_id}")
def shop_overview(shop_id: int, org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    since = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    pages = db.query(ShopPage).filter(ShopPage.shop_id == shop.id).all()
    return {
        "shop": shop_dict(shop),
        "plan": public_plan_dict(effective_plan(shop)),
        "quota": quota_status(db, shop),
        "today_orders": db.query(ShopOrder).filter(
            ShopOrder.shop_id == shop.id, ShopOrder.created_at >= since, ShopOrder.source != "playground").count(),
        "new_orders": db.query(ShopOrder).filter(
            ShopOrder.shop_id == shop.id, ShopOrder.status == "new", ShopOrder.source != "playground").count(),
        "needs_human": db.query(ShopConversation).filter(
            ShopConversation.shop_id == shop.id, ShopConversation.status == "needs_human",
            ShopConversation.channel != "playground").count(),
        "pages": [pages_service.page_dict(p) for p in pages],
        "ad_account": ads_service.ad_account_dict(ads_service.get_account(db, shop)),
        "mode": config.shop_mode(),
    }


@router.get("/shops/{shop_id}/facebook/capabilities")
def capabilities(shop_id: int, org: Organization = Depends(get_shop_org),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return {"mode": config.shop_mode(), "subscribed_fields": registry.subscribed_fields(),
            "services": registry.manifest(db, shop)}


# --------------------------------------------------------------------------- knowledge
@router.get("/shops/{shop_id}/knowledge")
def get_knowledge(shop_id: int, org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return {"knowledge": load_knowledge(db, shop.id)}


@router.put("/shops/{shop_id}/knowledge")
def put_knowledge(shop_id: int, body: dict[str, Any], org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return {"knowledge": save_knowledge(db, shop.id, body.get("knowledge", body))}


@router.get("/shops/{shop_id}/setup")
def get_setup(shop_id: int, page_pk: int | None = None, org: Organization = Depends(get_shop_org),
              db: Session = Depends(get_db)) -> dict[str, Any]:
    """What Nana still lacks to answer customers of this shop, or of one of its Pages."""
    shop = _shop(db, org, shop_id)
    one = _page(db, shop, page_pk) if page_pk is not None else None
    k = page_profiles.load_for_page(db, shop, one)
    pages = (
        db.query(ShopPage)
        .filter(ShopPage.shop_id == shop.id, ShopPage.status.in_(pages_service.ACTIVE_PAGE_STATUSES))
        .order_by(ShopPage.id)
    )
    rows = [{"id": p.id, "name": p.name, "status": p.status, "profile": page_profiles.profile_dict(db, p)} for p in pages]
    missing = setup_service.missing(k)
    if one is None and rows and all(r["profile"]["source"] == page_profiles.OWN for r in rows):
        missing = []  # no customer is answered from the shop's own form
    return {"missing": missing, "questions": setup_service.open_questions(db, shop, k, page_pk=page_pk), "pages": rows}


class SetupDraft(BaseModel):
    source: str = Field(pattern="^(page|website|text)$")
    page: int | None = None
    url: str = Field(default="", max_length=2000)
    text: str = Field(default="", max_length=40_000)
    knowledge: dict[str, Any] | None = None  # the form as it is now, with edits not saved yet


@router.post("/shops/{shop_id}/setup/draft")
def post_setup_draft(shop_id: int, body: SetupDraft, org: Organization = Depends(get_shop_org),
                     db: Session = Depends(get_db)) -> dict[str, Any]:
    """Fill the blanks of the knowledge form from the shop's own words. Saves nothing."""
    shop = _shop(db, org, shop_id)
    setup_service.check_rate(shop.id)
    facts: dict[str, str] = {}
    if body.source == "page":
        source, facts = setup_service.page_source(get_graph(), pages_service.page_for(db, shop, body.page))
    elif body.source == "website":
        source = setup_service.website_source(body.url)
        facts = {"website": body.url.strip()}
    else:
        source = body.text.strip()
    if not source:
        raise pages_service.PageError("empty_source", "Chưa có nội dung nào để đọc. Dán bảng giá hoặc phần giới thiệu shop vào ô bên dưới.")
    found = {**setup_service.extract(get_provider(), source), **facts}
    k = body.knowledge if body.knowledge is not None else load_knowledge(db, shop.id)
    merged, added = setup_service.merge(k, found)
    return {"knowledge": merged, "added": added, "missing": setup_service.missing(merged)}


# --------------------------------------------------------------------------- pages / posts
class PageConnect(BaseModel):
    page_id: str
    access_token: str


@router.get("/shops/{shop_id}/pages")
def get_pages(shop_id: int, org: Organization = Depends(get_shop_org),
              db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return {"pages": [pages_service.page_dict(p) for p in db.query(ShopPage).filter(ShopPage.shop_id == shop.id)]}


def _page(db: Session, shop: Shop, page_pk: int) -> ShopPage:
    page = db.get(ShopPage, page_pk)
    if page is None or page.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="page not found")
    return page


def _draft_after_connect(db: Session, page: ShopPage, background: BackgroundTasks) -> None:
    """Reading the Page and its website takes seconds, so the owner does not wait for it."""
    if page_profiles.request_draft(db, page):
        background.add_task(page_profiles.build_draft_job, page.id)


def _profile_out(db: Session, page: ShopPage) -> dict[str, Any]:
    return {"profile": page_profiles.profile_dict(db, page), "knowledge": page_profiles.resolve(db, page)[0],
            "draft": page_profiles.draft(db, page)}


@router.get("/shops/{shop_id}/pages/{page_pk}/profile")
def get_page_profile(shop_id: int, page_pk: int, org: Organization = Depends(get_shop_org),
                     db: Session = Depends(get_db)) -> dict[str, Any]:
    """What Nana answers this Page's customers from, and the draft waiting for the owner."""
    return _profile_out(db, _page(db, _shop(db, org, shop_id), page_pk))


@router.put("/shops/{shop_id}/pages/{page_pk}/profile")
def put_page_profile(shop_id: int, page_pk: int, body: dict[str, Any], org: Organization = Depends(get_shop_org),
                     db: Session = Depends(get_db)) -> dict[str, Any]:
    """The owner checked the profile: Nana uses it from the next message on."""
    page = _page(db, _shop(db, org, shop_id), page_pk)
    knowledge = body.get("knowledge")
    if not isinstance(knowledge, dict):
        raise HTTPException(status_code=422, detail="knowledge is required")
    page_profiles.save(db, page, knowledge)
    return _profile_out(db, page)


@router.delete("/shops/{shop_id}/pages/{page_pk}/profile")
def delete_page_profile(shop_id: int, page_pk: int, org: Organization = Depends(get_shop_org),
                        db: Session = Depends(get_db)) -> dict[str, Any]:
    """Answer this Page from the shop's profile again."""
    page = _page(db, _shop(db, org, shop_id), page_pk)
    page_profiles.clear(db, page)
    return _profile_out(db, page)


@router.post("/shops/{shop_id}/pages/{page_pk}/profile/draft")
def post_page_profile_draft(shop_id: int, page_pk: int, org: Organization = Depends(get_shop_org),
                            db: Session = Depends(get_db)) -> dict[str, Any]:
    """Read the Page and its website again. Only the draft changes."""
    page = _page(db, _shop(db, org, shop_id), page_pk)
    if page.status != "connected":
        raise pages_service.PageError("no_page", "Page này cần kết nối lại trước khi đọc được")
    setup_service.check_rate(page.shop_id)
    page_profiles.build_draft(db, page)
    return _profile_out(db, page)


@router.post("/shops/{shop_id}/pages")
def post_page(shop_id: int, body: PageConnect, background: BackgroundTasks, org: Organization = Depends(get_shop_org),
              db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    page = pages_service.connect_page(db, shop, get_graph(), body.page_id, body.access_token)
    _draft_after_connect(db, page, background)
    return {"page": pages_service.page_dict(page)}


class FacebookPagePick(BaseModel):
    page_id: str


def _facebook_oauth_error(exc: Exception) -> HTTPException:
    from .channels.store import ChannelStoreError
    from .services.facebook.oauth import FacebookOAuthError

    if isinstance(exc, (FacebookOAuthError, ChannelStoreError)):
        code = exc.code
        return HTTPException(status_code=_STATUS.get(code, 400), detail=str(exc))
    raise exc


@router.post("/shops/{shop_id}/facebook/oauth/login")
def facebook_oauth_login(shop_id: int, org: Organization = Depends(get_shop_org),
                         db: Session = Depends(get_db)) -> dict[str, Any]:
    from .services.facebook import oauth as facebook_oauth

    shop = _shop(db, org, shop_id)
    try:
        return facebook_oauth.start_login(db, shop)
    except Exception as exc:
        raise _facebook_oauth_error(exc) from exc


def _facebook_oauth_error_redirect(base: str, reason: str) -> RedirectResponse:
    safe = reason if reason in {"denied", "missing_code", "bad_state", "state_expired", "not_configured",
                                "token_exchange_failed", "oauth_failed", "no_pages", "no_page_tokens",
                                "unknown_page"} else "oauth_failed"
    return RedirectResponse(
        f"{base}/social-business?tab=channels&fb_oauth=error&reason={quote(safe)}",
        status_code=302,
    )


@router.get("/facebook/oauth/callback")
def facebook_oauth_callback(code: str = "", state: str = "", error: str = "",
                            db: Session = Depends(get_db)) -> RedirectResponse:
    from .services.facebook import oauth as facebook_oauth

    base = config.workspace_url()
    if error:
        logger.warning("facebook login denied by user or Meta (error=%s)", error[:80])
        return _facebook_oauth_error_redirect(base, "denied")
    if not code:
        return _facebook_oauth_error_redirect(base, "missing_code")
    if not state:
        return _facebook_oauth_error_redirect(base, "bad_state")
    try:
        pick = facebook_oauth.finish_login(db, state, code)
    except Exception as exc:
        # Only the reason code: messages / exceptions must never include tokens or app secrets.
        reason = getattr(exc, "code", None) or "oauth_failed"
        logger.warning("facebook login failed reason=%s type=%s", reason, type(exc).__name__)
        return _facebook_oauth_error_redirect(base, str(reason))
    return RedirectResponse(f"{base}/social-business?tab=channels&fb_pick={quote(pick)}", status_code=302)


@router.get("/shops/{shop_id}/facebook/oauth/pages")
def facebook_oauth_pages(shop_id: int, pick: str, org: Organization = Depends(get_shop_org),
                         db: Session = Depends(get_db)) -> dict[str, Any]:
    from .services.facebook import oauth as facebook_oauth

    shop = _shop(db, org, shop_id)
    try:
        return {"pages": facebook_oauth.list_pending_pages(db, shop, pick)}
    except Exception as exc:
        raise _facebook_oauth_error(exc) from exc


@router.post("/shops/{shop_id}/facebook/oauth/pages")
def facebook_oauth_connect(shop_id: int, body: FacebookPagePick, pick: str, background: BackgroundTasks,
                           org: Organization = Depends(get_shop_org),
                           db: Session = Depends(get_db)) -> dict[str, Any]:
    from .services.facebook import oauth as facebook_oauth

    shop = _shop(db, org, shop_id)
    try:
        page = facebook_oauth.connect_pending_page(db, shop, pick, body.page_id, get_graph())
    except pages_service.PageError:
        raise
    except Exception as exc:
        raise _facebook_oauth_error(exc) from exc
    _draft_after_connect(db, page, background)
    return {"page": pages_service.page_dict(page)}


@router.delete("/shops/{shop_id}/pages/{page_pk}")
def delete_page(shop_id: int, page_pk: int, org: Organization = Depends(get_shop_org),
                db: Session = Depends(get_db)) -> dict[str, Any]:
    page = _page(db, _shop(db, org, shop_id), page_pk)
    page.status, page.token_enc, page.token_last4 = "disabled", "", ""
    db.commit()
    return {"page": pages_service.page_dict(page)}


class PostCreate(BaseModel):
    message: str
    page_pk: int | None = None


class PostEdit(BaseModel):
    message: str = Field(min_length=1, max_length=5000)


class PostSchedule(BaseModel):
    scheduled_at: datetime


def _post(db: Session, shop: Shop, post_id: int) -> ShopPost:
    post = db.get(ShopPost, post_id)
    if post is None or post.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="post not found")
    return post


@router.get("/shops/{shop_id}/posts")
def list_posts(shop_id: int, org: Organization = Depends(get_shop_org),
               db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    pages_service.sync_scheduled(db, shop, get_graph())
    posts = db.query(ShopPost).filter(ShopPost.shop_id == shop.id).order_by(ShopPost.id.desc()).limit(100).all()
    return {"posts": [pages_service.post_dict(p) for p in posts]}


@router.post("/shops/{shop_id}/posts")
def create_post(shop_id: int, body: PostCreate, org: Organization = Depends(get_shop_org),
                db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    if not plan_allows(shop, "posts"):
        raise HTTPException(status_code=402, detail="Đăng bài mở trên gói Pro và Business. Nâng cấp giúp bạn nhé.")
    return {"post": pages_service.post_dict(pages_service.create_draft(db, shop, body.message, body.page_pk))}


@router.patch("/shops/{shop_id}/posts/{post_id}")
def edit_post(shop_id: int, post_id: int, body: PostEdit, org: Organization = Depends(get_shop_org),
              db: Session = Depends(get_db)) -> dict[str, Any]:
    from .workspace.models import ShopApproval

    shop = _shop(db, org, shop_id)
    post = pages_service.edit_draft(db, _post(db, shop, post_id), body.message)
    # The new words were not approved yet.
    (db.query(ShopApproval)
     .filter(ShopApproval.shop_id == shop.id, ShopApproval.subject_type == "post", ShopApproval.subject_id == post.id,
             ShopApproval.status == "approved").update({"status": "pending", "decided_at": None}))
    db.commit()
    return {"post": pages_service.post_dict(post)}


@router.post("/shops/{shop_id}/posts/{post_id}/publish")
def publish_post(shop_id: int, post_id: int, org: Organization = Depends(get_shop_org),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    if not plan_allows(shop, "posts"):
        raise HTTPException(status_code=402, detail="Đăng bài mở trên gói Pro và Business. Nâng cấp giúp bạn nhé.")
    from .workspace.spec_ops import post_needs_approval

    if post_needs_approval(db, shop, post_id):
        raise HTTPException(status_code=409, detail="post needs approval")
    return {"post": pages_service.post_dict(pages_service.publish_now(db, shop, get_graph(), _post(db, shop, post_id)))}


@router.post("/shops/{shop_id}/posts/{post_id}/schedule")
def schedule_post(shop_id: int, post_id: int, body: PostSchedule, org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    if not plan_allows(shop, "posts"):
        raise HTTPException(status_code=402, detail="Đăng bài mở trên gói Pro và Business. Nâng cấp giúp bạn nhé.")
    from .workspace.spec_ops import post_needs_approval

    if post_needs_approval(db, shop, post_id):
        raise HTTPException(status_code=409, detail="post needs approval")
    post = pages_service.schedule(db, shop, get_graph(), _post(db, shop, post_id), body.scheduled_at)
    return {"post": pages_service.post_dict(post)}


@router.get("/shops/{shop_id}/comments")
def list_comments(shop_id: int, channel: str | None = None, org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    q = db.query(ShopComment).filter(ShopComment.shop_id == shop.id)
    rows = q.order_by(ShopComment.id.desc()).limit(300 if channel else 100).all()
    out = [{
        "id": c.id, "comment_id": c.comment_id, "post_id": c.post_id, "from_name": c.from_name, "message": c.message,
        "channel": _comment_platform(c.comment_id),
        **owner_result(c), "reply_text": c.reply_text, "dm_text": c.dm_text, "dm_sent": c.dm_sent,
        "created_at": _iso(c.created_at)} for c in rows]
    if channel:
        out = [c for c in out if c["channel"] == channel][:100]
    return {"comments": out}


@router.get("/shops/{shop_id}/comments/orders")
def list_comment_orders(shop_id: int, status: str = "", page_pk: int | None = None,
                        org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    if status and status not in comment_orders.STATUSES:
        raise HTTPException(status_code=422, detail=f"status must be one of {comment_orders.STATUSES}")
    return comment_orders.listing(db, _shop(db, org, shop_id), status, page_pk)


class CommentSettingsPatch(BaseModel):
    hide_phone_comments: bool | None = None
    order_public_reply: bool | None = None


@router.patch("/shops/{shop_id}/pages/{page_pk}/comment-settings")
def patch_comment_settings(shop_id: int, page_pk: int, body: CommentSettingsPatch, org: Organization = Depends(get_shop_org),
                           db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    page = db.get(ShopPage, page_pk)
    if page is None or page.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="page not found")
    return {"settings": comment_orders.save_settings(db, page, body.model_dump(exclude_none=True))}


def _comment_platform(stored_id: str) -> str:
    """Stored comment ids are namespaced per channel (`ig:`, `threads:`); legacy Facebook ids are bare."""
    for prefix, platform in (("ig:", "instagram"), ("threads:", "threads")):
        if stored_id.startswith(prefix):
            return platform
    return "facebook"


# --------------------------------------------------------------------------- inbox
@router.get("/shops/{shop_id}/conversations")
def list_conversations(shop_id: int, status: str | None = None, channel: str | None = None, view: str | None = None,
                       org: Organization = Depends(get_shop_org),
                       db: Session = Depends(get_db)) -> dict[str, Any]:
    """Unified inbox: every channel except the owner's playground.

    `channel` filter: facebook|instagram|zalo|threads|tiktok_shop (and marketplace sources when present).
    `view`: unanswered (the customer spoke last) | has_phone (the customer gave a phone number).
    """
    from .care.audience import filter_inbox

    shop = _shop(db, org, shop_id)
    q = db.query(ShopConversation).filter(ShopConversation.shop_id == shop.id, ShopConversation.channel != "playground")
    if channel:
        q = q.filter(ShopConversation.channel.in_(channel_registry.stored_channels(channel)))
    if status:
        q = q.filter(ShopConversation.status == status)
    rows = q.order_by(ShopConversation.last_message_at.desc()).limit(500 if view else 100).all()
    rows = filter_inbox(db, rows, view)[:100] if view else rows
    names = channel_service.account_names(db, shop)
    return {"conversations": [{**conv_dict(db, c), "account_name": channel_service.account_name(names, c)} for c in rows]}


# What the owner may read about a reply. Model and provider names stay in the database and the server log.
_TRACE_FIELDS = ("path", "level", "tokensIn", "tokensOut", "cachedTokens", "ms")


def _reply_log(m: ShopMessage) -> dict[str, Any]:
    """How a bot reply was made, so the owner can trace a wrong answer."""
    if m.role != "bot":
        return {}
    try:
        meta = json.loads(m.meta_json or "{}")
    except json.JSONDecodeError:
        return {}
    keys = {"trace": "trace", "handoff": "handoff", "blocked_reply": "blockedReply", "send_error": "sendError"}
    if isinstance(meta.get("trace"), dict):
        meta["trace"] = {f: meta["trace"][f] for f in _TRACE_FIELDS if f in meta["trace"]}
    return {name: meta[key] for key, name in keys.items() if meta.get(key)}


def _conv(db: Session, shop: Shop, cid: int) -> ShopConversation:
    conv = db.get(ShopConversation, cid)
    if conv is None or conv.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="conversation not found")
    return conv


@router.get("/shops/{shop_id}/conversations/{cid}")
def get_conversation(shop_id: int, cid: int, org: Organization = Depends(get_shop_org),
                     db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    conv = _conv(db, shop, cid)
    msgs = db.query(ShopMessage).filter(ShopMessage.conversation_id == conv.id).order_by(ShopMessage.id).all()
    return {"conversation": conv_dict(db, conv, with_last=False),
            "messages": [{"id": m.id, "role": m.role, "text": m.text, "created_at": _iso(m.created_at), **_reply_log(m)}
                         for m in msgs]}


class TakeoverBody(BaseModel):
    human_takeover: bool


@router.patch("/shops/{shop_id}/conversations/{cid}")
def patch_conversation(shop_id: int, cid: int, body: TakeoverBody, org: Organization = Depends(get_shop_org),
                       db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    conv = _conv(db, shop, cid)
    set_takeover(db, conv, body.human_takeover)
    return {"conversation": conv_dict(db, conv)}


class ReplyBody(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def _is_demo_conversation(conv: ShopConversation) -> bool:
    return (conv.psid or "").startswith("demo-")


@router.post("/shops/{shop_id}/conversations/{cid}/draft")
def draft_conversation_reply(shop_id: int, cid: int, org: Organization = Depends(get_shop_org),
                             db: Session = Depends(get_db)) -> dict[str, Any]:
    """AI-assisted owner reply draft (never sent). Same policy engine as marketplace chat drafts."""
    from .channels.marketplace import drafting

    shop = _shop(db, org, shop_id)
    conv = _conv(db, shop, cid)
    msgs = db.query(ShopMessage).filter(ShopMessage.conversation_id == conv.id).order_by(ShopMessage.id).all()
    history = [{"role": m.role, "text": m.text} for m in msgs[-12:]]
    user_text = next((m.text for m in reversed(msgs) if m.role == "customer"), "")
    if not user_text:
        raise HTTPException(status_code=409, detail="Chưa có tin nhắn khách để soạn nháp")
    platform = channel_registry.platform_of(conv.channel) or conv.channel
    prior = history[:-1] if history and history[-1]["role"] == "customer" else history
    out = drafting.draft_chat_reply(page_profiles.load_for_conversation(db, shop, conv), prior, user_text, platform)
    return {"draft": out["text"], "needs_human": out["needs_human"], "reason": out["reason"]}


@router.post("/shops/{shop_id}/conversations/{cid}/reply")
def reply_conversation(shop_id: int, cid: int, body: ReplyBody, org: Organization = Depends(get_shop_org),
                       db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    conv = _conv(db, shop, cid)

    # TikTok Shop has a parallel send path (CUSTOMER_SERVICE sender role).
    if conv.channel == "tiktok_shop":
        from .channels.tiktok_shop.client import get_client as tt_client
        from .channels.tiktok_shop.connection import connection_for_conversation
        from .channels.tiktok_shop.errors import TikTokApiError
        from .channels.tiktok_shop.messaging import owner_send
        from .channels.tiktok_shop.router import CONVERSATION_CLOSED_API_CODE

        conn = connection_for_conversation(db, shop, conv)
        if conn is None and not (not config.is_live() and _is_demo_conversation(conv)):
            raise HTTPException(status_code=409, detail="Chưa kết nối TikTok Shop")
        try:
            if conn is None:
                owner_reply(db, shop, conv, body.text, lambda _t: None)
            else:
                owner_send(db, shop, conn, tt_client(), conv, body.text)
        except PermissionError as e:
            raise HTTPException(status_code=409, detail=getattr(e, "detail", None) or "Đã quá thời hạn trả lời") from None
        except TikTokApiError as e:
            if str(e.api_code) == CONVERSATION_CLOSED_API_CODE:
                raise HTTPException(status_code=409, detail="TikTok không cho phép gửi tin trong hội thoại này nữa "
                                                            "(đã hết thời gian nhắn tin)") from e
            raise HTTPException(status_code=502, detail=str(e)) from e
        return {"conversation": conv_dict(db, conv)}

    adapter = channel_registry.adapter_for_conversation_channel(conv.channel)
    ref = channel_service.ref_for_conversation(db, shop, conv)
    if adapter is None or ref is None:
        # Mock/demo inbox: persist the owner reply so reviewers can exercise view + reply without
        # connecting a live channel (TikTok CS permission not required).
        if not config.is_live() and _is_demo_conversation(conv):
            try:
                owner_reply(db, shop, conv, body.text, lambda _t: None)
            except PermissionError as e:
                raise HTTPException(status_code=409, detail=getattr(e, "detail", None) or "Đã quá thời hạn trả lời") from None
            return {"conversation": conv_dict(db, conv)}
        raise HTTPException(status_code=409, detail="Kênh của hội thoại này chưa được kết nối")
    restriction = adapter.can_free_text(db, conv)
    if restriction:
        raise HTTPException(status_code=409, detail=restriction)
    try:
        owner_reply(db, shop, conv, body.text, lambda t: adapter.send_text(ref, conv.psid, t),
                    send_tagged=lambda t, tag: adapter.send_text(ref, conv.psid, t, tag=tag))
    except PermissionError as e:
        raise HTTPException(status_code=409, detail=getattr(e, "detail", None) or "Đã quá thời hạn trả lời") from None
    except (GraphError, ChannelError) as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    return {"conversation": conv_dict(db, conv)}


class PlaygroundBody(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    page_pk: int | None = None  # answer as this Page
    draft: bool = False  # with the draft the owner has not confirmed yet


def _playground_psid(shop: Shop, page_pk: int | None) -> str:
    return f"playground-{shop.id}" + (f"-{page_pk}" if page_pk is not None else "")


@router.post("/shops/{shop_id}/playground")
def playground(shop_id: int, body: PlaygroundBody, org: Organization = Depends(get_shop_org),
               db: Session = Depends(get_db)) -> dict[str, Any]:
    """Try the bot as a customer. Replies are returned, never sent to Facebook."""
    shop = _shop(db, org, shop_id)
    knowledge = None
    if body.page_pk is not None:
        page = _page(db, shop, body.page_pk)
        knowledge = (page_profiles.draft(db, page) if body.draft else None) or page_profiles.load_for_page(db, shop, page)
    sent: list[str] = []
    res = handle_customer_message(db, shop, page=None, psid=_playground_psid(shop, body.page_pk), text=body.message,
                                  mid=None, send=sent.append, channel="playground", knowledge=knowledge)
    return {"status": res.status, "reason": res.reason, "replies": sent, "order_id": res.order_id}


@router.delete("/shops/{shop_id}/playground")
def reset_playground(shop_id: int, page_pk: int | None = None, org: Organization = Depends(get_shop_org),
                     db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return {"deleted": deletion.erase_customer(db, _playground_psid(shop, page_pk), shop.id)}


@router.delete("/shops/{shop_id}/customers/{psid}")
def erase_customer(shop_id: int, psid: str, org: Organization = Depends(get_shop_org),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return {"deleted_conversations": deletion.erase_customer(db, psid, shop.id)}


# --------------------------------------------------------------------------- orders
@router.get("/shops/{shop_id}/orders")
def list_orders(shop_id: int, status: str | None = None, channel: str | None = None,
                org: Organization = Depends(get_shop_org),
                db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    q = db.query(ShopOrder).filter(ShopOrder.shop_id == shop.id)
    if status:
        q = q.filter(ShopOrder.status == status)
    if channel:
        q = q.filter(ShopOrder.source.in_(channel_registry.stored_channels(channel)))
    return {"orders": [order_dict(o) for o in q.order_by(ShopOrder.id.desc()).limit(200).all()]}


class OrderPatch(BaseModel):
    status: str


@router.patch("/shops/{shop_id}/orders/{order_id}")
def patch_order(shop_id: int, order_id: int, body: OrderPatch, org: Organization = Depends(get_shop_org),
                db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    order = db.get(ShopOrder, order_id)
    if order is None or order.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="order not found")
    if body.status not in ORDER_STATUSES:
        raise HTTPException(status_code=422, detail=f"status must be one of {ORDER_STATUSES}")
    order.status = body.status
    db.commit()
    return {"order": order_dict(order)}


@router.get("/shops/{shop_id}/orders.csv")
def export_orders(shop_id: int, org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> Response:
    shop = _shop(db, org, shop_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "created_at", "status", "customer_name", "phone", "address", "items", "total_amount", "notes", "channel"])
    for o in db.query(ShopOrder).filter(ShopOrder.shop_id == shop.id).order_by(ShopOrder.id):
        items = "; ".join(f"{i['qty']}x {i['name']}" for i in json.loads(o.items_json or "[]"))
        w.writerow([o.id, _iso(o.created_at), o.status, o.customer_name, o.phone, o.address, items, o.total_amount, o.notes,
                    channel_registry.platform_of(o.source)])
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8")


# --------------------------------------------------------------------------- ads
class AdAccountBody(BaseModel):
    ad_account_id: str
    access_token: str


@router.post("/shops/{shop_id}/ads/account")
def connect_ad_account(shop_id: int, body: AdAccountBody, org: Organization = Depends(get_shop_org),
                       db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    acct = ads_service.connect_account(db, shop, get_graph(), body.ad_account_id, body.access_token)
    return {"ad_account": ads_service.ad_account_dict(acct)}


@router.get("/shops/{shop_id}/ads/summary")
def ads_summary(shop_id: int, level: str = "campaign", date_preset: str = "last_7d",
                org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return ads_service.summarize(db, shop, get_graph(), level, date_preset)


class ProposalBody(BaseModel):
    goal: str = ""


@router.post("/shops/{shop_id}/ads/proposals")
def ads_proposals(shop_id: int, body: ProposalBody, org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return {"proposals": ads_service.propose(db, shop, get_provider(), body.goal)}


@router.post("/shops/{shop_id}/ads/drafts")
def ads_create_draft(shop_id: int, body: dict[str, Any], org: Organization = Depends(get_shop_org),
                     db: Session = Depends(get_db)) -> dict[str, Any]:
    """Creates PAUSED campaign + ad set + ad. There is intentionally no activate endpoint."""
    shop = _shop(db, org, shop_id)
    return {"draft": ads_service.draft_dict(ads_service.create_paused_draft(db, shop, get_graph(), body))}


@router.get("/shops/{shop_id}/ads/drafts")
def ads_list_drafts(shop_id: int, org: Organization = Depends(get_shop_org),
                    db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    rows = db.query(ShopAdDraft).filter(ShopAdDraft.shop_id == shop.id).order_by(ShopAdDraft.id.desc()).all()
    return {"drafts": [ads_service.draft_dict(d) for d in rows]}


# --------------------------------------------------------------------------- add-ons
class AddonBody(BaseModel):
    enabled: bool
    config: dict[str, Any] | None = None


@router.get("/shops/{shop_id}/addons")
def get_addons(shop_id: int, org: Organization = Depends(get_shop_org),
               db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return {"addons": addon_registry.list_for_shop(db, shop)}


@router.put("/shops/{shop_id}/addons/{key}")
def put_addon(shop_id: int, key: str, body: AddonBody, org: Organization = Depends(get_shop_org),
              db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    try:
        return {"addon": addon_registry.configure(db, shop, key, body.enabled, body.config)}
    except KeyError:
        raise HTTPException(status_code=404, detail="unknown add-on") from None
    except PermissionError as e:
        code = str(e)
        raise HTTPException(status_code=402 if code == "plan_required" else 409,
                            detail="Tiện ích mở rộng mở trên gói Pro và Business. Nâng cấp giúp bạn nhé." if code == "plan_required"
                            else "Zalo OA đã chuyển sang mục Kênh bán hàng" if key == "zalo_oa"
                            else "Tiện ích này sắp ra mắt") from None
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(e)) from None


@router.post("/shops/{shop_id}/addons/{key}/test")
def test_addon(shop_id: int, key: str, org: Organization = Depends(get_shop_org),
               db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    row = db.query(ShopAddon).filter(ShopAddon.shop_id == shop.id, ShopAddon.addon_key == key).first()
    addon = addon_registry.ADDONS.get(key)
    if addon is None or row is None or not row.enabled:
        raise HTTPException(status_code=409, detail="Tiện ích chưa được bật")
    try:
        res = addon.dispatch(addon_registry.registry.load_config(row), "handoff", {
            "shop_name": shop.name, "customer_name": "Khách thử", "psid": "test", "reason": "Tin nhắn thử từ Nana",
            "text": "Đây là tin nhắn thử."})
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Gửi thử thất bại: {e}") from e
    return {"ok": True, **res}


# --------------------------------------------------------------------------- owner assistant
class ChatBody(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


@router.post("/shops/{shop_id}/assistant/chat")
def assistant_chat(shop_id: int, body: ChatBody, org: Organization = Depends(get_shop_org),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return owner_assistant.handle(db, shop, body.message, get_graph(), get_provider())


@router.get("/shops/{shop_id}/assistant/history")
def assistant_history(shop_id: int, org: Organization = Depends(get_shop_org),
                      db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    rows = db.query(ShopOwnerChat).filter(ShopOwnerChat.shop_id == shop.id).order_by(ShopOwnerChat.id.desc()).limit(50).all()
    return {"messages": [{"role": m.role, "text": m.text, "created_at": _iso(m.created_at)} for m in reversed(rows)]}


# --------------------------------------------------------------------------- billing
class InvoiceBody(BaseModel):
    plan: str = "pro"
    period: str = "month"  # month | year | extra
    pack: str | None = None  # extra-usage pack id; price/units always from server config
    # Client-sent money fields are accepted for back-compat but ignored by create_invoice.
    amount_usd_cents: int | None = None
    extra_micros: int | None = None
    amount: int | None = None


@router.post("/shops/{shop_id}/billing/invoices")
def create_invoice(shop_id: int, body: InvoiceBody, org: Organization = Depends(get_shop_org),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    inv = billing.create_invoice(
        db, shop, body.plan, period=body.period, pack=body.pack,
        amount_usd_cents=body.amount_usd_cents, extra_micros=body.extra_micros,
    )
    return {"invoice": billing.invoice_dict(inv)}


@router.get("/shops/{shop_id}/billing/invoices")
def list_invoices(shop_id: int, org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    """Only an account's owner reaches billing, and the balance is the account's, so every shop's top-ups are listed."""
    _shop(db, org, shop_id)
    rows = db.query(ShopInvoice).join(Shop, Shop.id == ShopInvoice.shop_id).filter(Shop.org_id == org.id).order_by(ShopInvoice.id.desc()).limit(20).all()
    return {"invoices": [billing.invoice_dict(i) for i in rows]}


@router.get("/shops/{shop_id}/billing/invoices/{ref_code}")
def get_invoice(shop_id: int, ref_code: str, org: Organization = Depends(get_shop_org),
                db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    inv = db.query(ShopInvoice).filter(ShopInvoice.shop_id == shop.id, ShopInvoice.ref_code == ref_code.upper()).first()
    if inv is None:
        raise HTTPException(status_code=404, detail="invoice not found")
    db.refresh(shop)
    return {"invoice": billing.invoice_dict(inv), "shop": shop_dict(shop)}
