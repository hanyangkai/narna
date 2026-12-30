"""Specialized social-commerce agents. Each run persists tasks and uses real shop data."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Callable

from sqlalchemy.orm import Session

from ..models import Shop
from . import analytics, campaigns, catalog, content, inbox, orders_intel, registry, sync
from .models import CommerceAgentRun
from .util import dumps, iso, loads

logger = logging.getLogger("nana-shop")

AGENTS: dict[str, dict[str, str]] = {
    "social_media_manager": {"title": "Social Media Manager", "does": "Lịch nội dung và kênh đã kết nối"},
    "content_creator": {"title": "Content Creator", "does": "Soạn nội dung riêng từng nền tảng"},
    "creative_director": {"title": "Creative Director", "does": "Brief hình ảnh / video"},
    "social_listening": {"title": "Social Listening", "does": "Phân loại bình luận và tin nhắn đã có quyền"},
    "community_manager": {"title": "Community Manager", "does": "Hàng đợi tương tác"},
    "customer_support": {"title": "Customer Support", "does": "Tin chờ trả lời và nháp hỗ trợ"},
    "ecommerce_manager": {"title": "E-commerce Manager", "does": "Đơn, catalog, ngoại lệ"},
    "marketplace_optimization": {"title": "Marketplace Optimization", "does": "Listing và trạng thái sàn"},
    "performance_marketing": {"title": "Performance Marketing", "does": "Đọc ads, đề xuất, không tự chi tiêu"},
    "seo_listing": {"title": "SEO & Product Listing", "does": "Tiêu đề / mô tả listing nháp"},
    "competitor_intelligence": {"title": "Competitor Intelligence", "does": "Chỉ dùng dữ liệu được ủy quyền"},
    "business_intelligence": {"title": "Business Intelligence", "does": "Số liệu thật, không bịa"},
    "chief_growth_officer": {"title": "Chief Growth Officer", "does": "Điều phối các agent khác"},
    "governance": {"title": "Governance", "does": "Phân loại thao tác và phê duyệt"},
}

AGENT_DOES_EN = {
    "social_media_manager": "Content calendar and connected channels",
    "content_creator": "Draft copy for each platform",
    "creative_director": "Image and video brief",
    "social_listening": "Classify comments and messages the shop is allowed to read",
    "community_manager": "Interaction queue",
    "customer_support": "Waiting messages and support drafts",
    "ecommerce_manager": "Orders, catalog, and exceptions",
    "marketplace_optimization": "Listings and marketplace status",
    "performance_marketing": "Read ads and suggest actions without spending",
    "seo_listing": "Draft listing titles and descriptions",
    "competitor_intelligence": "Uses only authorized data",
    "business_intelligence": "Real figures only",
    "chief_growth_officer": "Coordinates the other agents",
    "governance": "Classifies actions and approvals",
}


def _task(name: str, status: str, detail: Any) -> dict[str, Any]:
    return {"name": name, "status": status, "detail": detail}


def _run_social(db: Session, shop: Shop, command: str) -> list[dict[str, Any]]:
    cal = content.calendar(db, shop, "week")
    return [_task("calendar", "completed", {"items": len(cal["items"])})]


def _run_content(db: Session, shop: Shop, command: str) -> list[dict[str, Any]]:
    draft = content.generate_campaign(db, shop, command or "Nội dung tuần này", ["facebook", "instagram", "tiktok"])
    return [_task("generate_variants", "completed", {"content_id": draft["id"], "platforms": draft["platforms"]})]


def _run_creative(db: Session, shop: Shop, command: str) -> list[dict[str, Any]]:
    draft = content.generate_campaign(db, shop, command or "Brief hình ảnh", ["facebook", "instagram"])
    return [_task("creative_brief", "completed", {"assets": draft.get("assets")})]


def _run_listen(db: Session, shop: Shop, command: str) -> list[dict[str, Any]]:
    return [_task("listening", "completed", inbox.listening(db, shop))]


def _run_support(db: Session, shop: Shop, command: str) -> list[dict[str, Any]]:
    box = inbox.unified_inbox(db, shop)
    return [_task("unanswered", "completed", {"unanswered": box["unanswered"]})]


def _run_ecom(db: Session, shop: Shop, command: str) -> list[dict[str, Any]]:
    return [
        _task("orders", "completed", {"count": len(orders_intel.list_orders(db, shop))}),
        _task("exceptions", "completed", orders_intel.exceptions(db, shop)),
        _task("catalog", "completed", {"skus": len(catalog.catalog_products(db, shop))}),
    ]


def _run_market(db: Session, shop: Shop, command: str) -> list[dict[str, Any]]:
    health = [c for c in registry.manifest(db, shop) if c["category"] == "commerce"]
    return [_task("marketplace_health", "completed", health)]


def _run_ads(db: Session, shop: Shop, command: str) -> list[dict[str, Any]]:
    return [_task("ads_intelligence", "completed", campaigns.ads_intelligence(db, shop))]


def _run_seo(db: Session, shop: Shop, command: str) -> list[dict[str, Any]]:
    products = catalog.catalog_products(db, shop)
    drafts = [{"sku": p["sku"], "title": (p["name"] or "")[:120], "status": "draft"} for p in products[:10]]
    return [_task("listing_drafts", "completed", drafts)]


def _run_competitor(db: Session, shop: Shop, command: str) -> list[dict[str, Any]]:
    from .locale import shop_locale

    en = shop_locale(shop)["language"] == "en"
    return [_task("competitor", "blocked", {
        "status": "unavailable",
        "reason": (
            "No authorized competitor source is connected. Unauthorized collection is not performed."
            if en else "Chưa có nguồn đối thủ được ủy quyền. Không thu thập dữ liệu trái phép."
        ),
    })]


def _run_bi(db: Session, shop: Shop, command: str) -> list[dict[str, Any]]:
    return [_task("analytics", "completed", analytics.executive(db, shop))]


def _run_gov(db: Session, shop: Shop, command: str) -> list[dict[str, Any]]:
    from .governance import list_approvals
    return [_task("pending_approvals", "completed", list_approvals(db, shop, "pending"))]


def _run_cgo(db: Session, shop: Shop, command: str) -> list[dict[str, Any]]:
    sequence = [
        ("research", _run_competitor),
        ("product", _run_ecom),
        ("marketing", lambda d, s, c: [_task("campaign_plan", "completed",
                                             campaigns.plan_campaign(d, s, {"objective": c, "platforms": ["facebook", "instagram", "tiktok", "shopee"]}))]),
        ("content", _run_content),
        ("creative", _run_creative),
        ("commerce", _run_market),
        ("performance", _run_ads),
        ("governance", _run_gov),
        ("reporting", _run_bi),
    ]
    tasks = []
    for name, fn in sequence:
        part = fn(db, shop, command)
        for t in part:
            t["phase"] = name
        tasks.extend(part)
    return tasks


RUNNERS: dict[str, Callable[[Session, Shop, str], list[dict[str, Any]]]] = {
    "social_media_manager": _run_social,
    "content_creator": _run_content,
    "creative_director": _run_creative,
    "social_listening": _run_listen,
    "community_manager": _run_listen,
    "customer_support": _run_support,
    "ecommerce_manager": _run_ecom,
    "marketplace_optimization": _run_market,
    "performance_marketing": _run_ads,
    "seo_listing": _run_seo,
    "competitor_intelligence": _run_competitor,
    "business_intelligence": _run_bi,
    "chief_growth_officer": _run_cgo,
    "governance": _run_gov,
}


def list_agents(lang: str | None = None) -> list[dict[str, str]]:
    en = (lang or "vi").lower() == "en"
    return [
        {"key": k, "title": v["title"], "does": AGENT_DOES_EN.get(k, v["does"]) if en else v["does"]}
        for k, v in AGENTS.items()
    ]


def _score_run(shop_id: int, agent_key: str, command: str) -> dict[str, Any]:
    from .governance_bridge import score_action

    return score_action(f"agent.{agent_key}", shop_id=shop_id, evidence=[command or agent_key])


def _model_note(agent_key: str, command: str, task_count: int) -> dict[str, Any]:
    import os

    router = (os.environ.get("UAP_ROUTER_PROVIDER") or "mock").lower()
    if router in ("", "mock"):
        return {"used": False, "reason": "router_mock"}
    try:
        from ..llm.router_provider import RouterProvider

        note = RouterProvider().complete_json(
            "Return JSON {\"note\": string}. Do not invent sales, spend, or connection status.",
            f"Agent {agent_key} finished {task_count} local tasks for: {command}",
        )
    except Exception as exc:  # noqa: BLE001 - the error can name the model or provider, so the shop gets a code
        logger.warning("commerce agent %s: model note failed: %s", agent_key, exc)
        return {"used": False, "reason": "model_unavailable"}
    return {"used": True, "note": (note or {}).get("note") or ""}


def run_agent(db: Session, shop: Shop, agent_key: str, command: str, task: Any = None) -> dict[str, Any]:
    if agent_key not in RUNNERS:
        raise LookupError("agent")
    try:
        from uap.commerce_roles import ensure_commerce_employee
        from ...tenants import tenant_workspace

        employee = ensure_commerce_employee(tenant_workspace(shop.org_id), agent_key)
    except Exception:
        employee = None
    from .workforce import checkpoint, finish, open_task
    work = task or open_task(db, shop, agent_key=agent_key, request=command)
    row = CommerceAgentRun(shop_id=shop.id, agent_key=agent_key, command=command, status="running")
    db.add(row)
    db.flush()
    try:
        tasks = RUNNERS[agent_key](db, shop, command)
        for item in tasks:
            checkpoint(db, work, str(item.get("name") or "step"), {"status": item.get("status")})
        blocked = any(t["status"] == "blocked" for t in tasks)
        row.status = "blocked" if blocked and all(t["status"] == "blocked" for t in tasks) else "completed"
        row.tasks_json = dumps(tasks)
        governance = _score_run(shop.id, agent_key, command)
        model = _model_note(agent_key, command, len(tasks))
        cost = {
            "amount": None,
            "currency": getattr(shop, "currency", None) or "VND",
            "model_calls": 1 if model.get("used") else 0,
            "reason": "priced_usage_unavailable" if model.get("used") else (model.get("reason") or "router_mock"),
        }
        from .canonical import list_records
        evidence = [
            {"id": item["id"], "entity_type": item["entity_type"], "platform": item["platform"], "external_id": item["external_id"]}
            for item in list_records(db, shop, limit=20)
        ]
        row.result_json = dumps({
            "tasks": len(tasks), "blocked": blocked, "workforce_task_id": work.id,
            "adqa": governance, "model": model, "cost": cost, "evidence": evidence,
        })
        finish(db, work, row.status, {"run_id": row.id, "tasks": len(tasks), "adqa": governance, "cost": cost})
    except Exception as exc:  # noqa: BLE001
        row.status = "failed"
        row.result_json = dumps({"error": str(exc)})
        tasks = []
        finish(db, work, "failed", {}, str(exc))
    row.finished_at = datetime.now(timezone.utc)
    db.commit()
    out = run_dict(row)
    out["workforce_task_id"] = work.id
    if employee:
        out["employeeId"] = employee.get("employeeId")
    return out


def run_dict(row: CommerceAgentRun) -> dict[str, Any]:
    return {
        "id": row.id, "agent_key": row.agent_key, "command": row.command, "status": row.status,
        "tasks": loads(row.tasks_json, []), "result": loads(row.result_json, {}),
        "created_at": iso(row.created_at), "finished_at": iso(row.finished_at),
    }


def recent_runs(db: Session, shop: Shop) -> list[dict[str, Any]]:
    rows = (db.query(CommerceAgentRun).filter(CommerceAgentRun.shop_id == shop.id)
            .order_by(CommerceAgentRun.id.desc()).limit(30).all())
    return [run_dict(r) for r in rows]
