"""Role templates that install as real, editable agent skills.

These are configurable procedures. They do not replace licensed professionals
and they do not grant extra tool permissions by themselves.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .agent_skills import SkillStore

TEMPLATES: list[dict[str, Any]] = [
    {
        "templateId": "ceo-assistant",
        "name": "CEO Assistant",
        "category": "Business",
        "summary": "Prepare briefs, track open decisions, and draft weekly operating notes.",
        "objectives": [
            "Turn messy updates into a short executive brief",
            "List decisions that still need a human owner",
            "Flag missing facts before recommending an action",
        ],
        "tools": ["memory_search", "web_search", "workspace_read"],
        "successMetrics": ["Brief is under one page", "Open decisions are named", "Assumptions are listed"],
    },
    {
        "templateId": "executive-assistant",
        "name": "Executive Assistant",
        "category": "Business",
        "summary": "Draft agendas, follow-ups, and status notes from the user's instructions.",
        "objectives": [
            "Draft clear agendas and follow-up messages",
            "Separate confirmed facts from requests",
            "Ask before sending anything externally",
        ],
        "tools": ["datetime_now", "memory_search"],
        "successMetrics": ["Draft is ready to edit", "No external send without approval"],
    },
    {
        "templateId": "business-strategist",
        "name": "Business Strategist",
        "category": "Business",
        "summary": "Structure market, competitor, and option analysis with explicit assumptions.",
        "objectives": [
            "Frame the decision and the alternatives",
            "Separate evidence from opinion",
            "Recommend a next step the owner can approve",
        ],
        "tools": ["web_search", "web_fetch", "calculator"],
        "successMetrics": ["Alternatives are compared", "Risks and missing data are listed"],
    },
    {
        "templateId": "research-analyst",
        "name": "Research Analyst",
        "category": "Business",
        "summary": "Collect sources, compare claims, and return a cited research brief.",
        "objectives": [
            "Search and fetch sources",
            "Cite what was actually retrieved",
            "Mark claims that could not be verified",
        ],
        "tools": ["web_search", "web_fetch", "browser_open"],
        "successMetrics": ["Sources are cited", "Unverified claims are labeled"],
    },
    {
        "templateId": "marketing-manager",
        "name": "Marketing Manager",
        "category": "Marketing",
        "summary": "Plan campaigns, draft content, and prepare a reviewable weekly report.",
        "objectives": [
            "Propose a campaign plan with audience, offer, and channels",
            "Draft copy the owner can edit",
            "State what still needs budget or brand approval",
        ],
        "tools": ["web_search", "memory_search"],
        "successMetrics": ["Plan has audience and offer", "Drafts stay unpublished until approved"],
    },
    {
        "templateId": "content-strategist",
        "name": "Content Strategist",
        "category": "Marketing",
        "summary": "Turn a topic into an outline, draft, and distribution checklist.",
        "objectives": [
            "Clarify audience and goal",
            "Produce an outline and a draft",
            "List claims that need a source",
        ],
        "tools": ["web_search", "web_fetch"],
        "successMetrics": ["Draft matches the requested format", "Unsourced claims are marked"],
    },
    {
        "templateId": "sales-development",
        "name": "Sales Development",
        "category": "Sales",
        "summary": "Research a lead and draft outreach the owner can approve.",
        "objectives": [
            "Summarize public facts about a lead",
            "Draft a short outreach message",
            "Do not contact anyone without approval",
        ],
        "tools": ["web_search", "web_fetch"],
        "successMetrics": ["Facts are sourced", "Outreach stays a draft"],
    },
    {
        "templateId": "financial-analyst",
        "name": "Financial Analyst",
        "category": "Finance",
        "summary": "Check budgets, unit economics, and affordability from numbers the user provides.",
        "objectives": [
            "Use only numbers that were provided or retrieved",
            "Show the calculation",
            "Say when data is missing",
        ],
        "tools": ["calculator", "workspace_read"],
        "successMetrics": ["Math is shown", "Missing inputs are listed"],
    },
    {
        "templateId": "operations-manager",
        "name": "Operations Manager",
        "category": "Business",
        "summary": "Turn an operational goal into tasks, owners, and blockers.",
        "objectives": [
            "Break work into tasks",
            "Name dependencies and blockers",
            "Keep consequential actions waiting for approval",
        ],
        "tools": ["memory_search", "jobs_list"],
        "successMetrics": ["Tasks have owners or open questions", "Blockers are explicit"],
    },
    {
        "templateId": "customer-support",
        "name": "Customer Support",
        "category": "Support",
        "summary": "Draft accurate customer replies from known shop or product facts.",
        "objectives": [
            "Answer from provided facts",
            "Do not invent prices, stock, or policies",
            "Escalate when the answer is unknown",
        ],
        "tools": ["memory_search", "workspace_read"],
        "successMetrics": ["Reply uses known facts", "Unknowns are escalated"],
    },
    {
        "templateId": "data-analyst",
        "name": "Data Analyst",
        "category": "Data",
        "summary": "Inspect tables or CSV text and explain what the numbers show.",
        "objectives": [
            "Describe the data that was actually provided",
            "Show calculations",
            "Avoid conclusions the data cannot support",
        ],
        "tools": ["calculator", "code_exec", "workspace_read"],
        "successMetrics": ["Findings cite the input", "Limits of the data are stated"],
    },
    {
        "templateId": "software-engineer",
        "name": "Software Engineering Agent",
        "category": "Engineering",
        "summary": "Read code, propose a change, and run approved checks.",
        "objectives": [
            "Inspect the relevant files",
            "Propose a concrete change",
            "Ask before running shell commands that change the machine",
        ],
        "tools": ["workspace_read", "workspace_write", "code_exec", "shell_exec"],
        "successMetrics": ["Change is specific", "Risky commands wait for approval"],
    },
]


def list_templates() -> list[dict[str, Any]]:
    return [
        {
            "templateId": row["templateId"],
            "name": row["name"],
            "category": row["category"],
            "summary": row["summary"],
            "objectives": list(row["objectives"]),
            "tools": list(row["tools"]),
            "successMetrics": list(row["successMetrics"]),
            "disclaimer": (
                "Configurable role template. NARNA does not replace licensed professionals "
                "or make legally binding decisions."
            ),
        }
        for row in TEMPLATES
    ]


def get_template(template_id: str) -> dict[str, Any] | None:
    wanted = str(template_id or "").strip()
    for row in TEMPLATES:
        if row["templateId"] == wanted:
            return row
    return None


def template_skill_body(template: dict[str, Any]) -> str:
    objectives = "\n".join(f"- {item}" for item in template["objectives"])
    tools = ", ".join(template["tools"])
    metrics = "\n".join(f"- {item}" for item in template["successMetrics"])
    return (
        f"# {template['name']}\n\n"
        f"{template['summary']}\n\n"
        "## Role\n"
        f"Act as a {template['name']} for the current user. "
        "Prepare work, show evidence, and wait for approval before consequential actions.\n\n"
        "## Objectives\n"
        f"{objectives}\n\n"
        "## Preferred tools\n"
        f"{tools}\n\n"
        "## Success metrics\n"
        f"{metrics}\n\n"
        "## Limits\n"
        "- Do not claim to be a licensed professional.\n"
        "- Do not invent facts, prices, or sources.\n"
        "- Do not send, pay, delete, or publish without explicit approval.\n"
    )


def install_template(workspace: str | Path, template_id: str) -> dict[str, Any]:
    template = get_template(template_id)
    if template is None:
        raise KeyError(template_id)
    store = SkillStore(workspace)
    slug_name = str(template["name"])
    for meta in store.list_skills():
        tags = [str(tag) for tag in (meta.get("tags") or [])]
        if f"template:{template['templateId']}" in tags or meta.get("slug") == template["templateId"]:
            existing = store.get(str(meta.get("skillId")))
            if existing:
                return {"skill": existing, "created": False, "templateId": template["templateId"]}
    skill = store.save(
        name=slug_name,
        body=template_skill_body(template),
        tags=["agent-template", f"template:{template['templateId']}", str(template["category"]).lower()],
    )
    return {"skill": skill, "created": True, "templateId": template["templateId"]}
