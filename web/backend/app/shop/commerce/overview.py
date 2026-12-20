"""Default Social & Commerce overview for a non-technical shop owner."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..models import Shop
from . import analytics, campaigns, catalog, content, inbox, orders_intel, registry, sync
from .agents import recent_runs
from .governance import list_approvals


def build(db: Session, shop: Shop) -> dict[str, Any]:
    connectors = registry.manifest(db, shop)
    connected = [c for c in connectors if c.get("status") == "connected"]
    kpis = analytics.executive(db, shop)
    box = inbox.unified_inbox(db, shop)
    orders = orders_intel.list_orders(db, shop)[:8]
    cal = content.calendar(db, shop, "week")
    recs = []
    if box["unanswered"]:
        recs.append({"priority": "high", "text": f"Có {box['unanswered']} hội thoại đang chờ trả lời."})
    inv = catalog.inventory_view(db, shop)
    if inv["alerts"]:
        recs.append({"priority": "high", "text": f"{len(inv['alerts'])} SKU sắp hết hàng."})
    ready = [c["title"] for c in connectors if c.get("status") == "not_connected" and c.get("implementation") == "live_adapter"][:3]
    if ready:
        recs.append({"priority": "normal", "text": "Bạn có thể kết nối ngay: " + ", ".join(ready) + "."})
    if not recs:
        recs.append({"priority": "normal", "text": "Kết nối thêm kênh bán để xem đủ đơn và tin nhắn."})
    return {
        "connected_channels": [{"key": c["key"], "title": c["title"], "status": c["status"]} for c in connected],
        "sales": kpis["kpis"],
        "sales_missing": kpis["missing_fields"],
        "social_performance": {"unanswered": box["unanswered"], "conversations": len(box["conversations"])},
        "campaigns": campaigns.ads_intelligence(db, shop),
        "recent_orders": orders,
        "unanswered_messages": box["unanswered"],
        "calendar": cal["items"][:8],
        "recommendations": recs,
        "agent_activity": recent_runs(db, shop)[:5],
        "pending_approvals": list_approvals(db, shop, "pending")[:10],
        "health": sync.health_dashboard(db, shop),
    }
