"""Official AI Company templates.

A template is a deployable organization: departments, role templates, KPIs,
connectors, and approval notes. Customizing an instance never mutates the
published template. Only templates marked deployable can be provisioned.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from .agent_templates import get_template

_DISCLAIMER = (
    "NARNA deploys an AI operating system that performs work under your permissions. "
    "It is not a legal entity, does not replace licensed professionals, and does not "
    "send, spend, or publish without the approvals you configure."
)

TEMPLATES: list[dict[str, Any]] = [
    {
        "templateId": "online-shop-sales",
        "version": "1.0.0",
        "name": "Công ty bán hàng online",
        "industry": "Bán hàng online",
        "purpose": "Tìm món đáng đẩy, viết bài, lên quảng cáo, chốt đơn và mời khách cũ quay lại.",
        "summary": "Số liệu · Chiến dịch · Nội dung · Quảng cáo · Chốt đơn · Khách cũ",
        "deployable": True,
        "ceoRoleTemplateId": "online-sales-lead",
        "departments": [
            {
                "key": "analytics",
                "name": "Số liệu bán hàng",
                "headRoleTemplateId": "shop-sales-analyst",
                "roleTemplateIds": ["shop-sales-analyst"],
                "responsibilities": [
                    "Đọc số bán 30 ngày và chọn món nên đẩy",
                    "Nêu số còn thiếu",
                ],
            },
            {
                "key": "marketing",
                "name": "Chiến dịch",
                "headRoleTemplateId": "shop-campaign-planner",
                "roleTemplateIds": ["shop-campaign-planner"],
                "responsibilities": [
                    "Lên một chiến dịch với sản phẩm chính, ưu đãi và lịch",
                    "Tính lãi sau ưu đãi",
                ],
            },
            {
                "key": "content",
                "name": "Nội dung",
                "headRoleTemplateId": "shop-content-writer",
                "roleTemplateIds": ["shop-content-writer"],
                "checks": ["Tính năng và trải nghiệm trong bài đều có trong dữ liệu chủ đưa, chỗ thiếu để [chủ điền]"],
                "drafts": "shop",
                "responsibilities": [
                    "Viết bài đăng và kịch bản video ngắn",
                    "Chỉ là bản nháp cho đến khi chủ duyệt",
                ],
            },
            {
                "key": "ads",
                "name": "Quảng cáo",
                "headRoleTemplateId": "shop-ads-planner",
                "roleTemplateIds": ["shop-ads-planner"],
                "responsibilities": [
                    "Tính mức chi tối đa cho một đơn và một thử nghiệm nhỏ",
                    "Không tự chi tiền",
                ],
            },
            {
                "key": "sales",
                "name": "Chốt đơn",
                "headRoleTemplateId": "shop-closing",
                "roleTemplateIds": ["shop-closing"],
                "checks": ["Không nêu ưu điểm, ưu đãi hay chính sách nào ngoài dữ liệu chủ đưa"],
                "responsibilities": [
                    "Viết câu trả lời cho khách đang hỏi và khách im lặng",
                    "Không tự gửi tin",
                ],
            },
            {
                "key": "retention",
                "name": "Khách cũ",
                "headRoleTemplateId": "shop-repeat-buyers",
                "roleTemplateIds": ["shop-repeat-buyers"],
                "checks": ["Không nêu ưu điểm, ưu đãi hay chính sách nào ngoài dữ liệu chủ đưa"],
                "responsibilities": [
                    "Viết tin mời khách đã mua quay lại",
                    "Không tự gửi tin",
                ],
            },
        ],
        "kpis": [
            {"kpiId": "weekly-report", "name": "Báo cáo số bán", "target": "Chỉ dùng số đã lưu"},
            {"kpiId": "approved-drafts", "name": "Bài viết đã xong", "target": "Chủ duyệt trước khi đăng"},
        ],
        "requiredConnectors": [],
        "optionalConnectors": ["shop", "social"],
        "approvalPolicies": [
            "Đăng bài phải được chủ duyệt",
            "Nhắn tin cho khách phải được chủ duyệt",
            "Mọi khoản chi phải được chủ duyệt",
        ],
        "workflows": ["Mục tiêu → kế hoạch → các phòng cần thiết → bản nháp chờ duyệt"],
        "disclaimer": _DISCLAIMER,
    },
    {
        "templateId": "affiliate-sales",
        "version": "1.0.0",
        "name": "Công ty tiếp thị liên kết",
        "industry": "Tiếp thị liên kết",
        "purpose": "Xem hoa hồng, chọn sản phẩm, viết nội dung và xếp lịch đăng.",
        "summary": "Hoa hồng · Chọn sản phẩm · Nội dung · Lịch đăng",
        "deployable": True,
        "ceoRoleTemplateId": "affiliate-lead",
        "departments": [
            {
                "key": "analytics",
                "name": "Hoa hồng",
                "headRoleTemplateId": "affiliate-analyst",
                "roleTemplateIds": ["affiliate-analyst"],
                "responsibilities": [
                    "Đọc hoa hồng theo bài, kênh và sàn",
                    "Tách tiền đã duyệt và đang chờ",
                ],
            },
            {
                "key": "research",
                "name": "Chọn sản phẩm",
                "headRoleTemplateId": "affiliate-product-picker",
                "roleTemplateIds": ["affiliate-product-picker"],
                "responsibilities": [
                    "Xếp hạng sản phẩm đáng làm nội dung",
                    "Ghi việc cần kiểm tra trên sàn",
                ],
            },
            {
                "key": "content",
                "name": "Nội dung",
                "headRoleTemplateId": "affiliate-content-writer",
                "roleTemplateIds": ["affiliate-content-writer"],
                "checks": ["Tính năng và trải nghiệm trong bài đều có trong dữ liệu chủ đưa, chỗ thiếu để [chủ điền]"],
                "drafts": "affiliate",
                "responsibilities": [
                    "Viết bài và kịch bản video có ghi rõ link tiếp thị",
                    "Chỉ là bản nháp cho đến khi chủ duyệt",
                ],
            },
            {
                "key": "schedule",
                "name": "Lịch đăng",
                "headRoleTemplateId": "affiliate-scheduler",
                "roleTemplateIds": ["affiliate-scheduler"],
                "schedules": True,
                "responsibilities": [
                    "Xếp lịch đăng 7 ngày vừa sức một người",
                ],
            },
        ],
        "kpis": [
            {"kpiId": "weekly-report", "name": "Báo cáo hoa hồng", "target": "Chỉ dùng số đã lưu"},
            {"kpiId": "approved-drafts", "name": "Bài viết đã xong", "target": "Chủ duyệt trước khi đăng"},
        ],
        "requiredConnectors": [],
        "optionalConnectors": ["shop", "social", "web"],
        "approvalPolicies": [
            "Đăng bài phải được chủ duyệt",
            "Nhắn tin cho khách phải được chủ duyệt",
            "Mọi khoản chi phải được chủ duyệt",
        ],
        "workflows": ["Mục tiêu → kế hoạch → các phòng cần thiết → bản nháp chờ duyệt"],
        "disclaimer": _DISCLAIMER,
    },
    {
        "templateId": "ai-growth-company",
        "version": "1.0.0",
        "name": "AI Growth Company",
        "industry": "growth",
        "purpose": "Research the market, plan marketing, draft content, find customers, and report growth.",
        "summary": "Research · Marketing · Content · Sales · Analytics",
        "deployable": True,
        "ceoRoleTemplateId": "ceo-assistant",
        "departments": [
            {
                "key": "research",
                "name": "Market Research",
                "headRoleTemplateId": "research-analyst",
                "roleTemplateIds": ["research-analyst", "competitor-intelligence"],
                "responsibilities": [
                    "Collect sources and competitor notes",
                    "Separate verified facts from assumptions",
                ],
            },
            {
                "key": "marketing",
                "name": "Marketing",
                "headRoleTemplateId": "marketing-manager",
                "roleTemplateIds": ["cmo-agent", "marketing-manager", "brand-strategist"],
                "responsibilities": [
                    "Propose campaign plans with audience and offer",
                    "Keep drafts unpublished until a human approves",
                ],
            },
            {
                "key": "content",
                "name": "Content",
                "headRoleTemplateId": "content-strategist",
                "roleTemplateIds": ["content-strategist", "seo-specialist", "social-media-manager"],
                "responsibilities": [
                    "Draft content calendars and copy",
                    "Ask before any public post",
                ],
            },
            {
                "key": "sales",
                "name": "Sales",
                "headRoleTemplateId": "sales-development",
                "roleTemplateIds": ["sales-development", "lead-research", "crm-assistant"],
                "responsibilities": [
                    "Research leads from provided sources",
                    "Do not contact customers without approval",
                ],
            },
            {
                "key": "analytics",
                "name": "Analytics",
                "headRoleTemplateId": "data-analyst",
                "roleTemplateIds": ["data-analyst", "business-performance", "sales-analyst"],
                "responsibilities": [
                    "Report only numbers present in workspace data",
                    "List missing measurements instead of inventing them",
                ],
            },
        ],
        "kpis": [
            {"kpiId": "research-briefs", "name": "Research briefs delivered", "target": "1 cited brief per objective"},
            {"kpiId": "approved-drafts", "name": "Approved content drafts", "target": "Drafts reviewed before publish"},
            {"kpiId": "qualified-leads", "name": "Qualified lead notes", "target": "Leads sourced, not contacted"},
            {"kpiId": "weekly-report", "name": "Weekly growth report", "target": "Report uses workspace evidence only"},
        ],
        "requiredConnectors": ["web"],
        "optionalConnectors": ["social", "crm", "shop"],
        "approvalPolicies": [
            "Public posts require human approval",
            "Customer messages require human approval",
            "Ad spend and payments require human approval",
        ],
        "workflows": [
            "Objective → AI CEO plan → department tasks → workforce run → weekly report",
        ],
        "disclaimer": _DISCLAIMER,
    },
    {
        "templateId": "ai-marketing-company",
        "version": "0.1.0",
        "name": "AI Marketing Company",
        "industry": "marketing",
        "purpose": "Content, SEO, social, and campaign planning.",
        "summary": "Content · SEO · Social · Campaigns",
        "deployable": False,
        "blockedReason": "Inspect only. Deploy AI Growth Company first; this catalog card is not a separate runtime yet.",
        "ceoRoleTemplateId": "cmo-agent",
        "departments": [
            {
                "key": "content",
                "name": "Content",
                "headRoleTemplateId": "content-strategist",
                "roleTemplateIds": ["content-strategist", "seo-specialist", "social-media-manager"],
                "responsibilities": ["Draft content", "Wait for publish approval"],
            }
        ],
        "kpis": [],
        "requiredConnectors": ["web"],
        "optionalConnectors": ["social"],
        "approvalPolicies": ["Public posts require human approval"],
        "workflows": [],
        "disclaimer": _DISCLAIMER,
    },
    {
        "templateId": "ai-sales-company",
        "version": "0.1.0",
        "name": "AI Sales Company",
        "industry": "sales",
        "purpose": "Lead research and sales operations support.",
        "summary": "Leads · CRM · Sales operations",
        "deployable": False,
        "blockedReason": "Inspect only until the Growth Company runtime is validated for sales-only deployments.",
        "ceoRoleTemplateId": "sales-development",
        "departments": [
            {
                "key": "sales",
                "name": "Sales",
                "headRoleTemplateId": "sales-development",
                "roleTemplateIds": ["lead-research", "crm-assistant", "sales-analyst"],
                "responsibilities": ["Research leads", "Do not contact customers without approval"],
            }
        ],
        "kpis": [],
        "requiredConnectors": ["web"],
        "optionalConnectors": ["crm"],
        "approvalPolicies": ["Customer outreach requires human approval"],
        "workflows": [],
        "disclaimer": _DISCLAIMER,
    },
]


def _public(row: dict[str, Any]) -> dict[str, Any]:
    out = deepcopy(row)
    roles = []
    if out.get("ceoRoleTemplateId"):
        ceo = get_template(str(out["ceoRoleTemplateId"]))
        if ceo:
            roles.append({"templateId": ceo["templateId"], "name": ceo["name"], "kind": "ceo"})
    for dept in out.get("departments") or []:
        for role_id in dept.get("roleTemplateIds") or []:
            role = get_template(str(role_id))
            if role:
                roles.append(
                    {
                        "templateId": role["templateId"],
                        "name": role["name"],
                        "department": dept.get("name"),
                        "kind": "specialist",
                    }
                )
    out["roles"] = roles
    return out


def list_company_templates() -> list[dict[str, Any]]:
    return [_public(row) for row in TEMPLATES]


def get_company_template(template_id: str) -> dict[str, Any] | None:
    wanted = str(template_id or "").strip()
    for row in TEMPLATES:
        if row["templateId"] == wanted:
            return _public(row)
    return None
