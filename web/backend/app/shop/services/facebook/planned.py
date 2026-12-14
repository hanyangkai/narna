"""Roadmap capabilities. Registered so they appear in every shop's manifest as `planned`.

To ship one: write a `FacebookService` subclass in its own module, set `status=AVAILABLE`,
and replace the `PlannedService` registration below. Nothing else in the codebase changes.
"""

from __future__ import annotations

from .registry import PLANNED, PlannedService, ServiceSpec, registry

PLANNED_SPECS = (
    ServiceSpec("insights", "Page Insights", "Báo cáo tiếp cận, tương tác, tăng trưởng Page.",
                PLANNED, ("read_insights", "pages_read_engagement"), (), None, "page"),
    ServiceSpec("lead_ads", "Lead Ads", "Nhận và chăm sóc khách từ biểu mẫu quảng cáo khách hàng tiềm năng.",
                PLANNED, ("leads_retrieval", "pages_manage_ads"), ("leadgen",), "ads", "ad_account"),
    ServiceSpec("capi", "Conversions API (CAPI)", "Gửi sự kiện đơn hàng về Meta để tối ưu quảng cáo.",
                PLANNED, ("ads_management",), (), "ads", "ad_account"),
    ServiceSpec("catalog", "Catalog / Commerce", "Đồng bộ danh mục sản phẩm với Meta Catalog.",
                PLANNED, ("catalog_management", "business_management"), (), None, "page"),
    ServiceSpec("reels", "Reels", "Soạn và đăng Reels lên Page.",
                PLANNED, ("pages_manage_posts",), (), None, "page"),
    ServiceSpec("reviews", "Đánh giá Page (Reviews)", "Theo dõi và phản hồi đánh giá/recommendations.",
                PLANNED, ("pages_read_user_content", "pages_manage_engagement"), ("ratings",), None, "page"),
)

for _spec in PLANNED_SPECS:
    registry.register(PlannedService(_spec))
