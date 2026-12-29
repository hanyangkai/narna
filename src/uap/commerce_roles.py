"""Commerce agent roles and Nana as employee templates."""

from __future__ import annotations

from pathlib import Path
from typing import Any

COMMERCE_ROLES: dict[str, str] = {
    "social_media_manager": "Social Media Manager",
    "content_creator": "Content Creator",
    "creative_director": "Creative Director",
    "social_listening": "Social Listening",
    "community_manager": "Community Manager",
    "customer_support": "Customer Support",
    "ecommerce_manager": "E-commerce Manager",
    "marketplace_optimization": "Marketplace Optimization",
    "performance_marketing": "Performance Marketing",
    "seo_listing": "SEO & Product Listing",
    "competitor_intelligence": "Competitor Intelligence",
    "business_intelligence": "Business Intelligence",
    "chief_growth_officer": "Chief Growth Officer",
    "governance": "Governance",
    "nana": "Nana",
}

SOCIAL_TOOLS = [
    "social_channels_list",
    "social_inbox_read",
    "social_draft_create",
    "social_schedule",
    "social_reply",
    "social_voucher",
]


def ensure_commerce_employee(workspace: str | Path, role_key: str) -> dict[str, Any]:
    from .agent_skills import SkillStore
    from .employees import EmployeeStore, new_employee

    if role_key not in COMMERCE_ROLES:
        raise KeyError(role_key)
    store = EmployeeStore(workspace)
    for row in store.list_employees(include_archived=True):
        source = row.get("source") or {}
        if source.get("type") == "commerce-role" and source.get("id") == role_key and row.get("status") != "archived":
            return row
    title = COMMERCE_ROLES[role_key]
    skill = SkillStore(workspace).save(
        name=title,
        body=f"You are {title}. Use sales-channel tools only through the approved outbox.",
        tags=["commerce-role"],
        description=title,
    )
    tools = list(SOCIAL_TOOLS) if role_key in {
        "social_media_manager",
        "content_creator",
        "community_manager",
        "customer_support",
        "nana",
        "chief_growth_officer",
    } else ["social_channels_list", "social_inbox_read"]
    row = new_employee(
        company_id=None,
        department_id=None,
        skill=skill,
        legacy_skill_id=str(skill.get("skillId") or ""),
        source_type="commerce-role",
        source_id=role_key,
        role=title,
        spec={"name": title, "role": title, "tools": tools, "instructions": skill.get("body") or ""},
    )
    store.save(row)
    return row
