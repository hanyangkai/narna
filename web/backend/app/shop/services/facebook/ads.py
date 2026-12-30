"""Ads Assistant: Marketing API reporting + AI proposals + PAUSED-only draft creation.

Guardrails (defence in depth):
1. `FacebookGraph.create_*` force/validate `status=PAUSED` for every ad object.
2. Daily budget is capped by NANA_ADS_MAX_DAILY_BUDGET.
3. This module exposes no function that activates, resumes or increases spend on anything.
   Going live is an explicit owner action in Meta Ads Manager.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from ... import config, security
from ...knowledge import load_knowledge, public_products
from ...llm import LLMProvider
from ...models import Shop, ShopAdAccount, ShopAdDraft, ShopOrder, ShopPage
from ...plans import plan_allows
from ...textutil import format_vnd
from .graph import FacebookGraph, GraphError, GuardrailViolation
from .registry import AVAILABLE, FacebookService, ServiceSpec, registry

PRESET_DAYS = {"today": 1, "yesterday": 1, "last_7d": 7, "last_14d": 14, "last_30d": 30}
PRESET_LABEL = {"today": "hôm nay", "yesterday": "hôm qua", "last_7d": "7 ngày qua",
                "last_14d": "14 ngày qua", "last_30d": "30 ngày qua"}
LEVELS = ("campaign", "adset", "ad")
MSG_ACTIONS = ("onsite_conversion.messaging_conversation_started_7d", "messaging_conversation_started_7d")


class AdsError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class AdsService(FacebookService):
    spec = ServiceSpec(
        key="ads",
        title="Trợ lý Quảng cáo FB",
        description="Tóm tắt hiệu quả quảng cáo, gợi ý nội dung/đối tượng, tạo bản nháp chiến dịch ở trạng thái TẠM DỪNG.",
        status=AVAILABLE,
        permissions=("ads_read", "ads_management", "business_management"),
        plan_feature="ads",
        requires="ad_account",
    )


registry.register(AdsService())


def require_ads(shop: Shop) -> None:
    if not plan_allows(shop, "ads"):
        raise AdsError("plan_required", "Trợ lý Quảng cáo mở trên gói Pro và Business. Nâng cấp giúp bạn nhé.")


def ad_account_dict(a: ShopAdAccount | None) -> dict[str, Any] | None:
    if a is None:
        return None
    return {"ad_account_id": a.ad_account_id, "name": a.name, "currency": a.currency, "status": a.status,
            "token_set": bool(a.token_enc)}


def get_account(db: Session, shop: Shop) -> ShopAdAccount | None:
    return db.query(ShopAdAccount).filter(ShopAdAccount.shop_id == shop.id).first()


def connect_account(db: Session, shop: Shop, graph: FacebookGraph, ad_account_id: str, token: str) -> ShopAdAccount:
    require_ads(shop)
    ad_account_id = ad_account_id.strip().removeprefix("act_")
    if not ad_account_id.isdigit():
        raise AdsError("invalid_ad_account", "Ad Account ID phải là dãy số (không gồm act_)")
    try:
        info = graph.ads_account_info(token.strip(), ad_account_id)
    except GraphError as e:
        raise AdsError("graph_error", f"Không xác minh được tài khoản quảng cáo: {e}") from e
    acct = get_account(db, shop) or ShopAdAccount(shop_id=shop.id, ad_account_id=ad_account_id)
    acct.ad_account_id = ad_account_id
    acct.name = str(info.get("name") or "")
    acct.currency = str(info.get("currency") or "VND")
    acct.token_enc = security.encrypt(token.strip())
    acct.status = "connected"
    db.add(acct)
    db.commit()
    return acct


def _num(v: Any) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _messages(row: dict[str, Any]) -> int:
    for a in row.get("actions") or []:
        if a.get("action_type") in MSG_ACTIONS:
            return int(_num(a.get("value")))
    return 0


def summarize(db: Session, shop: Shop, graph: FacebookGraph, level: str = "campaign",
              date_preset: str = "last_7d", now: datetime | None = None) -> dict[str, Any]:
    require_ads(shop)
    if level not in LEVELS:
        raise AdsError("bad_level", f"level phải là một trong {LEVELS}")
    if date_preset not in PRESET_DAYS:
        raise AdsError("bad_range", f"date_preset phải là một trong {tuple(PRESET_DAYS)}")
    acct = get_account(db, shop)
    if acct is None:
        raise AdsError("no_ad_account", "Chưa kết nối tài khoản quảng cáo")
    now = now or datetime.now(timezone.utc)
    try:
        raw = graph.ads_insights(security.decrypt(acct.token_enc), acct.ad_account_id, level, date_preset)
    except GraphError as e:
        raise AdsError("graph_error", f"Không lấy được số liệu: {e}") from e

    rows = []
    for r in raw:
        spend, msgs = _num(r.get("spend")), _messages(r)
        rows.append({
            "name": r.get(f"{level}_name") or r.get("campaign_name") or "-",
            "spend": spend, "impressions": int(_num(r.get("impressions"))), "clicks": int(_num(r.get("clicks"))),
            "messages": msgs, "cost_per_message": round(spend / msgs) if msgs else None,
        })
    spend = sum(r["spend"] for r in rows)
    msgs = sum(r["messages"] for r in rows)
    since = now - timedelta(days=PRESET_DAYS[date_preset])
    orders = db.query(ShopOrder).filter(ShopOrder.shop_id == shop.id, ShopOrder.created_at >= since,
                                        ShopOrder.status != "canceled", ShopOrder.source != "playground").count()
    totals = {
        "spend": spend, "impressions": sum(r["impressions"] for r in rows), "clicks": sum(r["clicks"] for r in rows),
        "messages": msgs, "orders": orders,
        "cost_per_message": round(spend / msgs) if msgs else None,
        "cost_per_order": round(spend / orders) if orders else None,
    }
    return {"level": level, "date_preset": date_preset, "currency": acct.currency, "rows": rows,
            "totals": totals, "summary_vi": summary_text(rows, totals, date_preset)}


def summary_text(rows: list[dict[str, Any]], t: dict[str, Any], preset: str) -> str:
    label = PRESET_LABEL.get(preset, preset)
    if not rows:
        return f"Chưa có số liệu quảng cáo trong {label}."
    parts = [f"Trong {label}, bạn đã chi {format_vnd(t['spend'])}, được {t['impressions']:,} lượt hiển thị".replace(",", ".")
             + f" và {t['clicks']:,} lượt nhấp.".replace(",", ".")]
    if t["messages"]:
        parts.append(f"Có {t['messages']} cuộc nhắn tin mới, chi phí trung bình {format_vnd(t['cost_per_message'])}/tin nhắn.")
    else:
        parts.append("Chưa ghi nhận cuộc nhắn tin nào từ quảng cáo.")
    if t["orders"]:
        parts.append(f"Shop có {t['orders']} đơn trong kỳ, tương đương khoảng {format_vnd(t['cost_per_order'])}/đơn.")
    best = [r for r in rows if r["cost_per_message"]]
    if best:
        b = min(best, key=lambda r: r["cost_per_message"])
        parts.append(f"Hiệu quả nhất: «{b['name']}» ({format_vnd(b['cost_per_message'])}/tin nhắn).")
    return " ".join(parts)


def propose(db: Session, shop: Shop, provider: LLMProvider, goal: str = "") -> list[dict[str, Any]]:
    """Ad copy + targeting proposals from the shop catalog. Nothing is sent to Facebook."""
    require_ads(shop)
    k = load_knowledge(db, shop.id)
    name = k.get("shop_name") or shop.name
    retail = k.get("business_type", "retail") == "retail"
    link = k.get("website") or ""
    default_budget = min(100_000, config.ads_max_daily_budget())

    ai = None
    try:
        ai = provider.complete_json(
            "Bạn là chuyên gia quảng cáo Facebook cho shop Việt Nam. Chỉ dùng giá/khuyến mãi có trong dữ liệu. "
            'Trả về JSON {"proposals":[{"name","headline","primary_text","description"}]} (tối đa 3).',
            json.dumps({"shop": name, "goal": goal, "products": public_products(k), "promos": k.get("promos"),
                        "website": link}, ensure_ascii=False))
    except Exception:  # noqa: BLE001 - fall back to templates
        ai = None
    drafts = (ai or {}).get("proposals") if isinstance(ai, dict) else None

    if not drafts:
        drafts = []
        if not retail:
            about = str(k.get("description") or "").strip()
            more = f"Xem thêm tại {link}." if link else "Nhắn tin cho Page để được giải đáp."
            drafts.append({
                "name": f"{name} - Giới thiệu",
                "headline": f"Tìm hiểu {name}",
                "primary_text": f"{about[:300]} {more}".strip(),
                "description": link or name,
            })
        else:
            for p in [x for x in k.get("products", []) if x.get("price")][:3]:
                old = f" (giá cũ {format_vnd(p['old_price'])})" if p.get("old_price") else ""
                drafts.append({
                    "name": f"{name} - {p['name']}",
                    "headline": f"{p['name']} chỉ {format_vnd(p['price'])}",
                    "primary_text": f"{p['name']} đang ưu đãi {format_vnd(p['price'])}{old}. Nhắn tin ngay để được tư vấn!",
                    "description": name,
                })
        if not drafts:
            drafts.append({"name": f"{name} - Giới thiệu", "headline": name,
                           "primary_text": f"{name} xin chào! Nhắn tin để được tư vấn.", "description": name})

    out = []
    for d in drafts[:3]:
        out.append({
            "name": str(d.get("name") or name)[:120],
            "objective": "OUTCOME_ENGAGEMENT" if retail else "OUTCOME_TRAFFIC",
            "daily_budget": default_budget,
            "targeting": {"geo_locations": {"countries": ["VN"]}, "age_min": 18, "age_max": 55,
                          "publisher_platforms": ["facebook", "instagram"]},
            "copy": {"headline": str(d.get("headline") or "")[:40], "primary_text": str(d.get("primary_text") or ""),
                     "description": str(d.get("description") or ""), "link": link},
            "status": "PAUSED",
        })
    return out


def draft_dict(d: ShopAdDraft) -> dict[str, Any]:
    return {
        "id": d.id, "name": d.name, "objective": d.objective, "daily_budget": d.daily_budget, "status": d.status,
        "targeting": json.loads(d.targeting_json or "{}"), "copy": json.loads(d.copy_json or "{}"),
        "fb_campaign_id": d.fb_campaign_id, "fb_adset_id": d.fb_adset_id, "fb_ad_id": d.fb_ad_id,
        "created_at": d.created_at.isoformat() if d.created_at else None,
    }


def create_paused_draft(db: Session, shop: Shop, graph: FacebookGraph, proposal: dict[str, Any]) -> ShopAdDraft:
    require_ads(shop)
    if str(proposal.get("status", "PAUSED")).upper() != "PAUSED":
        raise GuardrailViolation("only PAUSED drafts can be created")
    acct = get_account(db, shop)
    if acct is None:
        raise AdsError("no_ad_account", "Chưa kết nối tài khoản quảng cáo")
    page = db.query(ShopPage).filter(ShopPage.shop_id == shop.id, ShopPage.status == "connected").first()
    if page is None:
        raise AdsError("no_page", "Cần kết nối Page để tạo quảng cáo")
    budget = int(proposal.get("daily_budget") or 0)
    cap = config.ads_max_daily_budget()
    if budget <= 0 or budget > cap:
        raise AdsError("budget_cap", f"Ngân sách ngày phải từ 1 đến {cap:,} {acct.currency}".replace(",", "."))
    name = str(proposal.get("name") or shop.name)[:120]
    objective = str(proposal.get("objective") or "OUTCOME_ENGAGEMENT")
    targeting = proposal.get("targeting") or {"geo_locations": {"countries": ["VN"]}}
    copy = proposal.get("copy") or {}

    draft = ShopAdDraft(shop_id=shop.id, name=name, objective=objective, daily_budget=budget,
                        targeting_json=json.dumps(targeting), copy_json=json.dumps(copy, ensure_ascii=False),
                        status="PAUSED")
    db.add(draft)
    db.flush()

    token = security.decrypt(acct.token_enc)
    link = copy.get("link") or f"https://m.me/{page.page_id}"
    messaging = objective == "OUTCOME_ENGAGEMENT"
    try:
        camp = graph.create_campaign(token, acct.ad_account_id, {
            "name": name, "objective": objective, "status": "PAUSED", "special_ad_categories": []})
        draft.fb_campaign_id = str(camp.get("id") or "")
        adset_params: dict[str, Any] = {
            "name": f"{name} - Nhóm QC", "campaign_id": draft.fb_campaign_id, "daily_budget": budget,
            "billing_event": "IMPRESSIONS", "bid_strategy": "LOWEST_COST_WITHOUT_CAP",
            "targeting": targeting, "status": "PAUSED",
            "optimization_goal": "CONVERSATIONS" if messaging else "LINK_CLICKS",
        }
        if messaging:
            adset_params.update({"destination_type": "MESSENGER", "promoted_object": {"page_id": page.page_id}})
        adset = graph.create_adset(token, acct.ad_account_id, adset_params)
        draft.fb_adset_id = str(adset.get("id") or "")
        ad = graph.create_ad(token, acct.ad_account_id, {
            "name": f"{name} - Mẫu QC", "adset_id": draft.fb_adset_id, "status": "PAUSED",
            "creative": {"object_story_spec": {"page_id": page.page_id, "link_data": {
                "message": copy.get("primary_text", ""), "name": copy.get("headline", ""),
                "description": copy.get("description", ""), "link": link,
                "call_to_action": {"type": "MESSAGE_PAGE" if messaging else "LEARN_MORE"}}}},
        })
        draft.fb_ad_id = str(ad.get("id") or "")
    except GraphError as e:
        db.commit()  # keep partial ids so the owner can clean up in Ads Manager
        raise AdsError("graph_error", f"Tạo quảng cáo thất bại (các đối tượng đã tạo vẫn ở trạng thái TẠM DỪNG): {e}") from e
    db.commit()
    return draft
