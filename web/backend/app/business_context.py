"""Read Social business knowledge into the signed-in Ask context."""

from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy.orm import Session

from .shop.knowledge import load_knowledge
from .shop.models import Shop

logger = logging.getLogger(__name__)


def business_context_files(db: Session, org_id: int) -> list[dict[str, str]]:
    shops = db.query(Shop).filter(Shop.org_id == org_id).order_by(Shop.id.asc()).all()
    files: list[dict[str, str]] = []
    for shop in shops[:3]:
        knowledge = load_knowledge(db, shop.id)
        summary = _summarize(shop.name, knowledge)
        if not summary:
            continue
        files.append({"name": f"social-business:{shop.name or shop.id}", "text": summary})
    return files


def merge_ask_files(existing: list[dict[str, Any]] | None, extra: list[dict[str, str]]) -> list[dict[str, Any]]:
    """The person's own files come first and are marked, so that they are read before the facts about the business."""
    merged = [{"name": item.get("name"), "text": item.get("text"), "docId": item.get("docId"), "attached": True} for item in existing or []]
    merged.extend(extra)
    return merged


def company_context_files(org_id: int, *, account_name: str = "", principal: str | None = None) -> list[dict[str, str]]:
    from uap.company_store import CompanyStore

    from .tenants import tenant_workspace

    store = CompanyStore(tenant_workspace(org_id))
    company = store.ensure_default(name=account_name, principal=principal)
    lines = [
        f"Default company: {company.get('name') or 'AI Company'}",
        f"Template: {company.get('templateId') or 'custom'}",
        f"About: {company.get('about') or ''}".strip(),
        "Departments:",
    ]
    for dept in company.get("departments") or []:
        lines.append(f"- {dept.get('name')}")
    lines.append("Signed-in chat runs in this company. External posts, customer messages, and spend still need approval.")
    return [{"name": f"company:{company.get('name') or company.get('companyId')}", "text": "\n".join(lines)[:4000]}]


def ask_files_for_org(
    db: Session,
    org_id: int,
    existing: list[dict[str, Any]] | None = None,
    *,
    account_name: str = "",
    principal: str | None = None,
) -> list[dict[str, Any]]:
    extra: list[dict[str, str]] = []
    try:
        from .company_ready import prepare_workspace

        prepare_workspace(db, org_id, account_name=account_name, principal=principal)
    except Exception:
        pass
    try:
        extra.extend(business_context_files(db, org_id))
    except Exception:
        pass
    try:
        extra.extend(company_context_files(org_id, account_name=account_name, principal=principal))
    except Exception:
        pass
    try:
        extra.append({"name": "shop-30-day.json", "text": json.dumps(company_sales(db, org_id), ensure_ascii=False)})
    except Exception:
        pass
    extra.extend(_cash_book_files(db, org_id, principal))
    try:
        from .shop_routines import refresh_shop_work
        from .tenants import tenant_workspace

        refresh_shop_work(db, org_id, tenant_workspace(org_id))
    except Exception:
        pass
    # quota_status / get_billing may flush a new ShopOrgBilling row. Release that
    # SQLite write lock before patient_reply (and other workers) open another session.
    try:
        db.commit()
    except Exception:
        db.rollback()
    return merge_ask_files(existing, extra)


def _cash_book_files(db: Session, org_id: int, principal: str | None) -> list[dict[str, str]]:
    """The month in the cash book, for those who may see it. Without it the chat took 0 shop orders for 0 income."""
    from .cash_book import run_tool
    from .tenants import tenant_workspace

    try:
        found = run_tool(db, org_id, tenant_workspace(org_id), "cash_book_read", {"principal": principal})
    except Exception:
        logger.exception("cash book was not read for the chat")
        return []
    if not found["ok"] or not found["thisMonth"]["entries"]:
        return []
    month = {key: found["thisMonth"][key] for key in ("month", "entries", "moneyIn", "moneyOut", "left")}
    note = "The cash book (sổ thu chi) of this month as it is now. Use it for money in, money out and what is left. cash_book_read gives the entries and other months."
    return [{"name": "cash-book-this-month.json", "text": json.dumps({**month, "note": note}, ensure_ascii=False)}]


def company_sales(db: Session, org_id: int) -> dict[str, Any]:
    """Sum stored shop orders for the last 30 days. Missing shops stay unavailable."""
    from datetime import date, timedelta

    from .shop.crm.dashboard import build_dashboard
    from .shop.models import Shop

    shops = db.query(Shop).filter(Shop.org_id == org_id).order_by(Shop.id.asc()).all()
    if not shops:
        return {
            "available": False,
            "note": "No shop is connected, so orders and revenue are unknown. Say that. Do not report 0.",
            "shopCount": 0,
            "orders": 0,
            "revenue": None,
            "currency": "",
            "days": 30,
        }
    end = date.today()
    start = end - timedelta(days=29)
    orders = 0
    revenue = 0
    currency = ""
    for shop in shops:
        dashboard = build_dashboard(db, shop, start, end)
        kpis = dashboard.get("kpis") or {}
        orders += int(kpis.get("orders") or 0)
        revenue += int(kpis.get("revenue") or 0)
        currency = currency or str(dashboard.get("currency") or "")
    return {
        "available": True,
        "note": "Orders stored in the shop only. Money in the cash book is not in it, so 0 here never means no income.",
        "shopCount": len(shops),
        "orders": orders,
        "revenue": revenue,
        "currency": currency,
        "days": 30,
        "from": start.isoformat(),
        "to": end.isoformat(),
    }


def business_status(db: Session, org_id: int) -> dict[str, Any]:
    from .shop.models import Shop, ShopPage

    shops = db.query(Shop).filter(Shop.org_id == org_id).order_by(Shop.id.asc()).all()
    pages: list[dict[str, Any]] = []
    for shop in shops:
        for page in db.query(ShopPage).filter(ShopPage.shop_id == shop.id).all():
            pages.append(
                {
                    "shopId": shop.id,
                    "pageId": page.page_id,
                    "name": page.name,
                    "status": page.status,
                }
            )
    connected = [page for page in pages if page.get("status") == "connected"]
    return {
        "workspaceReady": bool(shops),
        "facebookConnected": bool(connected),
        "pages": connected,
        "note": (
            "Facebook is live only after a page is connected and the provider accepts the operation. "
            "A connected page alone is not a published post."
        ),
    }


def _summarize(shop_name: str, knowledge: dict[str, Any]) -> str:
    lines = [f"Social business: {shop_name or 'connected business'}"]
    for key in ("description", "shipping_policy", "payment_policy", "return_policy", "tone"):
        value = str(knowledge.get(key) or "").strip()
        if value:
            lines.append(f"{key}: {value[:400]}")
    products = knowledge.get("products") or []
    if isinstance(products, list) and products:
        lines.append("products:")
        for item in products[:12]:
            if isinstance(item, dict):
                name = str(item.get("name") or item.get("title") or "").strip()
                price = item.get("price")
                if name:
                    lines.append(f"- {name}" + (f" · {price}" if price not in (None, "") else ""))
            elif str(item).strip():
                lines.append(f"- {str(item).strip()[:160]}")
    faq = knowledge.get("faq") or []
    if isinstance(faq, list) and faq:
        lines.append("faq:")
        for item in faq[:8]:
            lines.append(f"- {json.dumps(item, ensure_ascii=False)[:240]}" if isinstance(item, dict) else f"- {str(item)[:240]}")
    text = "\n".join(lines).strip()
    return text[:6000] if len(lines) > 1 else ""
