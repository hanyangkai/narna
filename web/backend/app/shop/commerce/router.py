"""HTTP API for Social Commerce Intelligence, mounted under /v1/shop."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.requests import Request

from ...auth import get_org_from_api_key
from ...database import get_db
from ...models import Organization
from ..models import Shop
from . import (
    agents, analytics, campaigns, canonical, catalog, command, content, gateway, governance, inbox,
    locale, northstar, orders_intel, overview, registry, sync, tenants, workforce,
)
from .sdk import ConnectorError, ConnectorUnavailable

router = APIRouter(prefix="/v1/shop", tags=["shop-commerce"])


def install_commerce(app: FastAPI) -> None:
    from . import models as _models  # noqa: F401

    @app.exception_handler(ConnectorError)
    async def _conn_err(_: Request, exc: ConnectorError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content={"detail": str(exc), "code": exc.code, **exc.details})

    registry.ensure_loaded()
    app.include_router(router)


def _shop(db: Session, org: Organization, shop_id: int) -> Shop:
    shop = db.get(Shop, shop_id)
    if shop is None or shop.org_id != org.id:
        raise HTTPException(status_code=404, detail="shop not found")
    return shop


class BrandIn(BaseModel):
    name: str | None = None
    tone: str | None = None
    audience: str | None = None
    positioning: str | None = None
    language: str | None = None
    guidelines: str | None = None
    restrictions: str | None = None


class ContentIn(BaseModel):
    brief: str = ""
    platforms: list[str] = Field(default_factory=lambda: ["facebook", "instagram"])
    product_name: str = ""


class ScheduleIn(BaseModel):
    scheduled_at: datetime


class CampaignIn(BaseModel):
    name: str = ""
    objective: str = "Tăng đơn hàng"
    product: str = ""
    audience: str = ""
    budget: int = 0
    duration_days: int = 14
    platforms: list[str] = Field(default_factory=lambda: ["facebook"])
    kpis: dict[str, Any] = Field(default_factory=dict)


class CommandIn(BaseModel):
    text: str


class AgentIn(BaseModel):
    command: str = ""


class ApprovalDecision(BaseModel):
    approve: bool
    note: str = ""


class PriceIn(BaseModel):
    sku: str
    price: int


class StockIn(BaseModel):
    sku: str
    stock: int
    reason: str = ""


class QuestionIn(BaseModel):
    question: str


class LocaleIn(BaseModel):
    language: str | None = None
    currency: str | None = None
    timezone: str | None = None


class NorthStarIn(BaseModel):
    brief: str = ""


@router.get("/commerce/connectors")
def public_catalog() -> dict[str, Any]:
    registry.ensure_loaded()
    return {"connectors": registry.catalog(), "matrix": registry.capability_matrix()}


@router.get("/commerce/gateway")
def gateway_status() -> dict[str, Any]:
    return gateway.status()


@router.get("/shops/{shop_id}/commerce/locale")
def get_locale(shop_id: int, org: Organization = Depends(get_org_from_api_key),
               db: Session = Depends(get_db)) -> dict[str, Any]:
    return locale.shop_locale(_shop(db, org, shop_id))


@router.put("/shops/{shop_id}/commerce/locale")
def put_locale(shop_id: int, body: LocaleIn, org: Organization = Depends(get_org_from_api_key),
               db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    try:
        saved = locale.save_locale(db, shop, body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"invalid {exc}")
    db.commit()
    return saved


@router.get("/shops/{shop_id}/commerce/canonical")
def get_canonical(shop_id: int, entity_type: str | None = None, org: Organization = Depends(get_org_from_api_key),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"records": canonical.list_records(db, _shop(db, org, shop_id), entity_type)}


@router.post("/shops/{shop_id}/commerce/north-star")
def run_north_star(shop_id: int, body: NorthStarIn, org: Organization = Depends(get_org_from_api_key),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    return northstar.run(db, _shop(db, org, shop_id), body.brief)


@router.get("/shops/{shop_id}/commerce/workforce")
def get_workforce(shop_id: int, org: Organization = Depends(get_org_from_api_key),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"tasks": workforce.list_tasks(db, _shop(db, org, shop_id))}


@router.post("/shops/{shop_id}/commerce/workforce/{task_id}/retry")
def retry_workforce(shop_id: int, task_id: int, org: Organization = Depends(get_org_from_api_key),
                    db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return workforce.retry_task(db, _shop(db, org, shop_id), task_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="task not found")
    except ValueError:
        raise HTTPException(status_code=409, detail="task is not retryable")


@router.get("/shops/{shop_id}/commerce/overview")
def commerce_overview(shop_id: int, org: Organization = Depends(get_org_from_api_key),
                      db: Session = Depends(get_db)) -> dict[str, Any]:
    return overview.build(db, _shop(db, org, shop_id))


@router.get("/shops/{shop_id}/commerce/connectors")
def shop_connectors(shop_id: int, org: Organization = Depends(get_org_from_api_key),
                    db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return {"connectors": registry.manifest(db, shop), "matrix": registry.capability_matrix()}


@router.get("/shops/{shop_id}/commerce/health")
def shop_health(shop_id: int, org: Organization = Depends(get_org_from_api_key),
                db: Session = Depends(get_db)) -> dict[str, Any]:
    return sync.health_dashboard(db, _shop(db, org, shop_id))


@router.post("/shops/{shop_id}/commerce/connectors/{key}/sync")
def shop_sync(shop_id: int, key: str, resource: str = "all",
              org: Organization = Depends(get_org_from_api_key), db: Session = Depends(get_db)) -> dict[str, Any]:
    return sync.sync_connector(db, _shop(db, org, shop_id), key, resource)


@router.post("/shops/{shop_id}/commerce/connectors/{key}/operate")
def shop_operate(shop_id: int, key: str, operation: str = "read",
                 org: Organization = Depends(get_org_from_api_key), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    connector = registry.get(key)
    if operation == "read":
        return connector.read(db, shop, "account")
    if operation == "write":
        return connector.write(db, shop, "mutate", {})
    raise HTTPException(status_code=400, detail="unknown operation")


@router.get("/shops/{shop_id}/commerce/brand")
def get_brand(shop_id: int, org: Organization = Depends(get_org_from_api_key),
              db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return content.brand_dict(content.ensure_brand(db, shop))


@router.put("/shops/{shop_id}/commerce/brand")
def put_brand(shop_id: int, body: BrandIn, org: Organization = Depends(get_org_from_api_key),
              db: Session = Depends(get_db)) -> dict[str, Any]:
    return content.save_brand(db, _shop(db, org, shop_id), body.model_dump())


@router.post("/shops/{shop_id}/commerce/content")
def create_content(shop_id: int, body: ContentIn, org: Organization = Depends(get_org_from_api_key),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    return content.generate_campaign(db, _shop(db, org, shop_id), body.brief, body.platforms, body.product_name)


@router.get("/shops/{shop_id}/commerce/content")
def get_content(shop_id: int, org: Organization = Depends(get_org_from_api_key),
                db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"items": content.list_content(db, _shop(db, org, shop_id))}


@router.post("/shops/{shop_id}/commerce/content/{content_id}/submit")
def submit_content(shop_id: int, content_id: int, org: Organization = Depends(get_org_from_api_key),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return content.submit_for_approval(db, _shop(db, org, shop_id), content_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="content not found")


@router.post("/shops/{shop_id}/commerce/content/{content_id}/schedule")
def schedule(shop_id: int, content_id: int, body: ScheduleIn, org: Organization = Depends(get_org_from_api_key),
             db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return content.schedule_content(db, _shop(db, org, shop_id), content_id, body.scheduled_at)
    except LookupError:
        raise HTTPException(status_code=404, detail="content not found")


@router.get("/shops/{shop_id}/commerce/calendar")
def get_calendar(shop_id: int, view: str = "week", org: Organization = Depends(get_org_from_api_key),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    return content.calendar(db, _shop(db, org, shop_id), view)


@router.get("/shops/{shop_id}/commerce/inbox")
def get_inbox(shop_id: int, org: Organization = Depends(get_org_from_api_key),
              db: Session = Depends(get_db)) -> dict[str, Any]:
    return inbox.unified_inbox(db, _shop(db, org, shop_id))


@router.get("/shops/{shop_id}/commerce/listening")
def get_listening(shop_id: int, org: Organization = Depends(get_org_from_api_key),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    return inbox.listening(db, _shop(db, org, shop_id))


@router.get("/shops/{shop_id}/commerce/customers")
def get_customers(shop_id: int, org: Organization = Depends(get_org_from_api_key),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    return inbox.customer_profiles(db, _shop(db, org, shop_id))


@router.get("/shops/{shop_id}/commerce/products")
def get_products(shop_id: int, org: Organization = Depends(get_org_from_api_key),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    catalog.reconcile_from_knowledge(db, shop)
    db.commit()
    return {"products": catalog.catalog_products(db, shop)}


@router.get("/shops/{shop_id}/commerce/inventory")
def get_inventory(shop_id: int, org: Organization = Depends(get_org_from_api_key),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    return catalog.inventory_view(db, _shop(db, org, shop_id))


@router.get("/shops/{shop_id}/commerce/pricing")
def get_pricing(shop_id: int, org: Organization = Depends(get_org_from_api_key),
                db: Session = Depends(get_db)) -> dict[str, Any]:
    return catalog.pricing_view(db, _shop(db, org, shop_id))


@router.post("/shops/{shop_id}/commerce/pricing/propose")
def propose_price(shop_id: int, body: PriceIn, org: Organization = Depends(get_org_from_api_key),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return catalog.propose_price_change(db, _shop(db, org, shop_id), body.sku, body.price)
    except LookupError:
        raise HTTPException(status_code=404, detail="sku not found")


@router.post("/shops/{shop_id}/commerce/inventory/propose")
def propose_stock(shop_id: int, body: StockIn, org: Organization = Depends(get_org_from_api_key),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return catalog.propose_stock_change(db, _shop(db, org, shop_id), body.sku, body.stock, body.reason)
    except LookupError:
        raise HTTPException(status_code=404, detail="sku not found")


@router.get("/shops/{shop_id}/commerce/orders")
def get_orders(shop_id: int, platform: str | None = None, org: Organization = Depends(get_org_from_api_key),
               db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return {"orders": orders_intel.list_orders(db, shop, platform), "exceptions": orders_intel.exceptions(db, shop)}


@router.post("/shops/{shop_id}/commerce/orders/{order_id}/{action}")
def order_action(shop_id: int, order_id: int, action: str, org: Organization = Depends(get_org_from_api_key),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return orders_intel.request_consequential(db, _shop(db, org, shop_id), order_id, action)
    except LookupError:
        raise HTTPException(status_code=404, detail="order not found")
    except ValueError:
        raise HTTPException(status_code=400, detail="unsupported action")


@router.post("/shops/{shop_id}/commerce/campaigns")
def create_campaign(shop_id: int, body: CampaignIn, org: Organization = Depends(get_org_from_api_key),
                    db: Session = Depends(get_db)) -> dict[str, Any]:
    return campaigns.plan_campaign(db, _shop(db, org, shop_id), body.model_dump())


@router.get("/shops/{shop_id}/commerce/campaigns")
def get_campaigns(shop_id: int, org: Organization = Depends(get_org_from_api_key),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return {"campaigns": campaigns.list_campaigns(db, shop), "ads": campaigns.ads_intelligence(db, shop)}


@router.post("/shops/{shop_id}/commerce/campaigns/{campaign_id}/submit")
def submit_campaign(shop_id: int, campaign_id: int, org: Organization = Depends(get_org_from_api_key),
                    db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return campaigns.submit_campaign(db, _shop(db, org, shop_id), campaign_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="campaign not found")


@router.get("/shops/{shop_id}/commerce/analytics")
def get_analytics(shop_id: int, start: date | None = Query(None, alias="from"),
                  end: date | None = Query(None, alias="to"), platform: str | None = None,
                  product: str | None = None, org: Organization = Depends(get_org_from_api_key),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    return analytics.executive(db, _shop(db, org, shop_id), start, end, platform, product)


@router.post("/shops/{shop_id}/commerce/analytics/ask")
def ask_analytics(shop_id: int, body: QuestionIn, org: Organization = Depends(get_org_from_api_key),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    return analytics.answer_question(db, _shop(db, org, shop_id), body.question)


@router.get("/shops/{shop_id}/commerce/agents")
def get_agents(shop_id: int, org: Organization = Depends(get_org_from_api_key),
               db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return {"agents": agents.list_agents(), "runs": agents.recent_runs(db, shop)}


@router.post("/shops/{shop_id}/commerce/agents/{agent_key}/run")
def run_agent(shop_id: int, agent_key: str, body: AgentIn, org: Organization = Depends(get_org_from_api_key),
              db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return agents.run_agent(db, _shop(db, org, shop_id), agent_key, body.command)
    except LookupError:
        raise HTTPException(status_code=404, detail="agent not found")


@router.post("/shops/{shop_id}/commerce/command")
def run_command(shop_id: int, body: CommandIn, org: Organization = Depends(get_org_from_api_key),
                db: Session = Depends(get_db)) -> dict[str, Any]:
    return command.execute(db, _shop(db, org, shop_id), body.text)


@router.get("/shops/{shop_id}/commerce/approvals")
def get_approvals(shop_id: int, status: str | None = None, org: Organization = Depends(get_org_from_api_key),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return {"approvals": governance.list_approvals(db, shop, status), "audit": governance.list_audit(db, shop)}


@router.post("/shops/{shop_id}/commerce/approvals/{approval_id}")
def decide_approval(shop_id: int, approval_id: int, body: ApprovalDecision,
                    org: Organization = Depends(get_org_from_api_key), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    try:
        row = governance.decide(db, shop, approval_id, body.approve, body.note)
    except LookupError:
        raise HTTPException(status_code=404, detail="approval not found")
    except ValueError:
        raise HTTPException(status_code=409, detail="already decided")
    applied = None
    if body.approve and row.kind == "modify_inventory":
        payload = governance.loads(row.payload_json, {}) if hasattr(governance, "loads") else {}
        from .util import loads
        payload = loads(row.payload_json, {})
        applied = catalog.apply_approved_stock(db, shop, payload.get("sku") or "", int(payload.get("to") or 0),
                                               payload.get("reason") or "approved")
    else:
        db.commit()
    return {"approval": governance.approval_dict(row), "applied": applied, "executed_external": False}


@router.get("/commerce/workspaces")
def list_workspaces(org: Organization = Depends(get_org_from_api_key), db: Session = Depends(get_db)) -> dict[str, Any]:
    return tenants.workspaces(db, org)
