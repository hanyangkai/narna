"""North-star review: ads, content draft, connected-store sync, orders, analytics, approvals.

A connector that is not connected is recorded as skipped. The run never reports a live sync
that did not happen, and it never activates ad spend.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from ..models import Shop
from . import analytics, campaigns, content, locale, registry, sync
from .governance import list_approvals
from .sdk import ConnectorUnavailable
from .workforce import checkpoint, finish, open_task, task_dict

SYNC_KEYS = ("facebook", "instagram", "zalo", "threads", "shopee", "lazada", "tiktok_shop")


def run(db: Session, shop: Shop, brief: str = "") -> dict[str, Any]:
    task = open_task(db, shop, agent_key="north_star", request=brief or "30-day business review")
    steps: list[dict[str, Any]] = []

    connectors = registry.manifest(db, shop)
    connected = [c["key"] for c in connectors if c.get("status") == "connected"]
    steps.append({"step": "connections", "status": "completed", "connected": connected})
    checkpoint(db, task, "connections", {"connected": connected})

    ads = campaigns.ads_intelligence(db, shop)
    steps.append({"step": "ads", "status": "completed", "spend_activated": False, "ads": ads})
    checkpoint(db, task, "ads", {"spend_activated": False})

    draft = content.generate_campaign(db, shop, brief or "Noi dung cho chien dich dang chay", ["facebook", "instagram"])
    submitted = content.submit_for_approval(db, shop, draft["id"])
    steps.append({"step": "content", "status": "waiting_approval", "content_id": draft["id"],
                  "approval_id": submitted.get("approval_id"), "published": False})
    checkpoint(db, task, "content", {"content_id": draft["id"], "published": False})

    sync_results = []
    for key in SYNC_KEYS:
        health = next((c for c in connectors if c["key"] == key), None)
        if not health or health.get("status") != "connected":
            sync_results.append({"connector": key, "status": "skipped", "reason": "not_connected"})
            continue
        try:
            result = sync.sync_connector(db, shop, key, "all")
            sync_results.append({"connector": key, "status": "synced", "result": result.get("result")})
        except ConnectorUnavailable as exc:
            sync_results.append({"connector": key, "status": "unavailable", "reason": str(exc)})
    steps.append({"step": "store_sync", "status": "completed", "results": sync_results})
    checkpoint(db, task, "store_sync", sync_results)

    loc = locale.shop_locale(shop)
    end = analytics.local_today(shop)
    report = analytics.executive(db, shop, start=end - timedelta(days=29), end=end)
    steps.append({"step": "analytics", "status": "completed", "kpis": report["kpis"],
                  "missing_fields": report["missing_fields"], "invented": report["invented"]})
    checkpoint(db, task, "analytics", {"revenue": report["kpis"]["revenue"], "invented": False})

    approvals = list_approvals(db, shop, "pending")
    summary = {
        "connected": connected,
        "revenue": report["kpis"]["revenue"],
        "orders": report["kpis"]["orders"],
        "gross_profit": report["kpis"]["gross_profit"],
        "missing_fields": report["missing_fields"],
        "currency": loc["currency"],
        "timezone": loc["timezone"],
        "pending_approvals": len(approvals),
        "ad_spend_activated": False,
        "content_published": False,
        "live_sync_claimed": any(r["status"] == "synced" for r in sync_results),
    }
    steps.append({"step": "report", "status": "completed", "summary": summary})
    finish(db, task, "waiting_approval" if approvals else "succeeded", {"steps": steps, "summary": summary})
    db.commit()
    return {"task": task_dict(task), "steps": steps, "summary": summary, "report": report,
            "approvals": approvals[:10]}
