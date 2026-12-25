"""Campaign planning and advertising intelligence.

Platform-reported ads metrics are labelled as such. ROAS is omitted when order revenue
cannot be attributed. Launching ads always requires approval and still does not activate
spend from this module (Facebook drafts stay PAUSED).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..models import Shop, ShopAdAccount, ShopOrder
from .governance import request_approval
from .models import CommerceCampaign
from .util import dumps, iso, loads


def plan_campaign(db: Session, shop: Shop, data: dict[str, Any]) -> dict[str, Any]:
    platforms = data.get("platforms") or ["facebook"]
    objective = data.get("objective") or "Tăng đơn hàng"
    product = data.get("product") or data.get("product_name") or ""
    audience = data.get("audience") or "Khách đã tương tác với shop"
    budget = int(data.get("budget") or 0)
    days = int(data.get("duration_days") or 14)
    kpis = data.get("kpis") or {"orders": None, "messages": None}
    plan = {
        "objective": objective,
        "audience": audience,
        "offer": product or "sản phẩm chủ lực",
        "channels": platforms,
        "budget_vnd": budget,
        "duration_days": days,
        "steps": [
            "Soạn nội dung riêng cho từng kênh (không đăng cùng một caption).",
            "Chuẩn bị listing sàn nếu có kết nối.",
            "Tạo nháp quảng cáo PAUSED nếu Meta Ads đã kết nối.",
            "Chủ shop duyệt trước khi đăng hoặc chi tiêu.",
        ],
        "approval_required_before_launch": True,
        "kpis": kpis,
    }
    row = CommerceCampaign(
        shop_id=shop.id, name=data.get("name") or f"Chiến dịch {product or shop.name}",
        objective=objective, product_name=product, audience=audience, budget=budget,
        duration_days=days, platforms_json=dumps(platforms), kpis_json=dumps(kpis),
        plan_json=dumps(plan), status="draft",
    )
    db.add(row)
    db.commit()
    return campaign_dict(row)


def campaign_dict(row: CommerceCampaign) -> dict[str, Any]:
    return {
        "id": row.id, "name": row.name, "objective": row.objective, "product_name": row.product_name,
        "audience": row.audience, "budget": row.budget, "duration_days": row.duration_days,
        "platforms": loads(row.platforms_json, []), "kpis": loads(row.kpis_json, {}),
        "plan": loads(row.plan_json, {}), "status": row.status, "created_at": iso(row.created_at),
    }


def list_campaigns(db: Session, shop: Shop) -> list[dict[str, Any]]:
    rows = db.query(CommerceCampaign).filter(CommerceCampaign.shop_id == shop.id).order_by(CommerceCampaign.id.desc()).all()
    return [campaign_dict(r) for r in rows]


def submit_campaign(db: Session, shop: Shop, campaign_id: int) -> dict[str, Any]:
    row = db.get(CommerceCampaign, campaign_id)
    if row is None or row.shop_id != shop.id:
        raise LookupError("campaign")
    row.status = "approval_required"
    approval = request_approval(db, shop, "launch_ads", "campaign", row.id, {"campaign_id": row.id})
    db.commit()
    return {"campaign": campaign_dict(row), "approval_id": approval.id, "launched": False,
            "note": "Nana không tự bật quảng cáo. Sau khi duyệt, chủ shop kích hoạt trên trình quản lý ads."}


def ads_intelligence(db: Session, shop: Shop) -> dict[str, Any]:
    account = db.query(ShopAdAccount).filter(ShopAdAccount.shop_id == shop.id).first()
    orders = db.query(ShopOrder).filter(ShopOrder.shop_id == shop.id, ShopOrder.source != "playground").all()
    revenue = sum(o.total_amount for o in orders if o.status != "canceled")
    metrics = {
        "spend": None, "impressions": None, "reach": None, "clicks": None, "ctr": None,
        "cpc": None, "cpm": None, "conversions": None, "cpa": None, "roas": None,
        "frequency": None,
    }
    missing = ["spend", "impressions", "clicks"]
    source = "none"
    note = "Chưa kết nối tài khoản quảng cáo — không bịa số liệu ads."
    if account:
        source = "meta_ads_account_connected"
        note = ("Tài khoản Meta Ads đã kết nối. Số liệu chi tiết lấy từ API ads hiện có khi chủ shop mở báo cáo; "
                "lớp này không bịa spend/ROAS khi chưa kéo được insight.")
        missing = ["live_insights_not_loaded"]
    attributed = False
    roas = None
    roas_note = "Không tính ROAS khi thiếu chi phí ads hoặc không khớp được doanh thu với chiến dịch."
    return {
        "account": None if account is None else {"id": account.ad_account_id, "name": account.name, "status": account.status},
        "platform_reported": metrics,
        "verified_business": {"order_revenue": revenue, "orders": len([o for o in orders if o.status != "canceled"])},
        "roas": roas, "roas_reliable": attributed, "roas_note": roas_note,
        "source": source, "missing_fields": missing, "note": note,
        "recommendations": [
            {"kind": "prepare", "text": "Soạn nội dung mới nếu bài hiện tại đã chạy lâu — chỉ là đề xuất, chưa đổi ads."},
        ],
        "cross_platform": {
            "tiktok_ads": {"status": "pending", "reason": "Chưa kết nối TikTok Ads."},
            "google_ads": {"status": "pending", "reason": "Chưa kết nối Google Ads."},
        },
    }
