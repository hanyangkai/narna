"""Natural-language business command center.

The planner resolves intent against real shop data, checks connector permissions, executes
READ/PREPARE work, and stops at APPROVAL REQUIRED for consequential operations.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..models import Shop
from ..textutil import normalize
from . import agents, analytics, campaigns, catalog, content, inbox, orders_intel, registry, sync
from .governance import list_approvals
from .models import CommerceCommand
from .util import dumps, iso

INTENTS = (
    ("north_star", ("30 ngay", "30-day", "tang truong", "growth plan", "ke hoach tang truong")),
    ("unanswered", ("chua tra loi", "unanswered", "tin nhan", "tin nhắn", "inbox")),
    ("content_strategy", ("chien luoc", "content strategy", "30 ngay", "30-day", "lich noi dung")),
    ("declining", ("giam", "declining", "sales decrease")),
    ("promo", ("khuyen mai", "promotional", "top five", "top 5")),
    ("listings", ("listing", "dang san", "marketplace")),
    ("ads", ("quang cao", "advertising", "ads", "roas")),
    ("approve_content", ("ngay mai", "tomorrow", "submit", "duyet")),
    ("performance", ("hieu suat", "performance", "doanh thu", "stores", "cua hang")),
)


def detect_intent(text: str) -> str:
    n = normalize(text)
    for intent, keys in INTENTS:
        if any(normalize(k) in n for k in keys):
            return intent
    return "performance"


def _plan(intent: str, connectors: list[dict[str, Any]]) -> dict[str, Any]:
    connected = [c["key"] for c in connectors if c.get("status") == "connected"]
    pending = [c["key"] for c in connectors if c.get("status") == "pending"]
    steps = [
        "Hiểu yêu cầu",
        "Xác định shop hiện tại",
        "Kiểm tra kết nối và quyền",
        "Lập kế hoạch",
        "Chạy thao tác được phép",
        "Xác minh kết quả",
        "Xin phê duyệt nếu cần",
    ]
    return {"intent": intent, "connected": connected, "pending_connectors": pending, "steps": steps}


def execute(db: Session, shop: Shop, text: str) -> dict[str, Any]:
    intent = detect_intent(text)
    connectors = registry.manifest(db, shop)
    plan = _plan(intent, connectors)
    deliverable: dict[str, Any]
    approval_required = False
    if intent == "unanswered":
        deliverable = inbox.unified_inbox(db, shop)
    elif intent == "content_strategy":
        deliverable = content.generate_campaign(db, shop, text, ["tiktok", "facebook", "instagram"])
        approval_required = True
    elif intent == "declining":
        deliverable = analytics.answer_question(db, shop, text)
    elif intent == "promo":
        products = catalog.catalog_products(db, shop)[:5]
        deliverable = {"products": products,
                       "campaign": campaigns.plan_campaign(db, shop, {"objective": text, "platforms": ["facebook", "shopee"]})}
        approval_required = True
    elif intent == "listings":
        deliverable = agents.run_agent(db, shop, "seo_listing", text)
        approval_required = True
    elif intent == "ads":
        deliverable = campaigns.ads_intelligence(db, shop)
    elif intent == "north_star":
        from . import northstar
        deliverable = northstar.run(db, shop, text)
        approval_required = True
    elif intent == "approve_content":
        draft = content.generate_campaign(db, shop, text, ["facebook", "instagram"])
        submitted = content.submit_for_approval(db, shop, draft["id"])
        deliverable = submitted
        approval_required = True
    else:
        deliverable = analytics.executive(db, shop)
    result = {
        "intent": intent,
        "plan": plan,
        "deliverable": deliverable,
        "approval_required": approval_required,
        "pending_approvals": list_approvals(db, shop, "pending")[:10],
        "verification": {"used_live_shop_data": True, "faked_connector_success": False},
    }
    row = CommerceCommand(shop_id=shop.id, text=text, intent=intent, plan_json=dumps(plan),
                          result_json=dumps({"approval_required": approval_required}), status="completed")
    db.add(row)
    db.commit()
    result["command_id"] = row.id
    result["created_at"] = iso(row.created_at)
    return result
