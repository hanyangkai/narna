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
