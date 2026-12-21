"""Base company skills, Social business wrappers, and connection how-to skills."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .agent_skills import SkillStore

BASE_SKILLS: tuple[dict[str, str], ...] = (
    {
        "skillId": "company-operations",
        "name": "Company operations",
        "whenToUse": "operating cadence priorities decisions weekly plan company coordination",
        "body": (
            "Run the company operating cadence. Restate the objective, name the owner department, "
            "list the next decisions, and separate finished work from blocked work. "
            "Do not publish, message customers, or spend money."
        ),
    },
    {
        "skillId": "company-research",
        "name": "Company research",
        "whenToUse": "market research competitor sources evidence brief",
        "body": (
            "Collect only sources that are present in the workspace or attached files. "
            "Separate verified facts from assumptions and cite each source. "
            "If a source is missing, say what is missing."
        ),
    },
    {
        "skillId": "company-content",
        "name": "Company content",
        "whenToUse": "content draft calendar copy caption post unpublished",
        "body": (
            "Draft content for review. Keep every public post unpublished until a human approves it "
            "and a connected channel returns a provider result."
        ),
    },
    {
        "skillId": "company-sales-care",
        "name": "Sales and customer care",
        "whenToUse": "sales lead customer care inbox reply follow up",
        "body": (
            "Prepare sales notes and customer replies as drafts. "
            "Do not contact a customer until a human approves the message. "
            "Use Social business knowledge when the question is about products, policy, or a shop conversation."
        ),
    },
    {
        "skillId": "company-catalog-orders",
        "name": "Catalog and orders",
        "whenToUse": "catalog product order stock price shipping",
        "body": (
            "Answer catalog and order questions from stored Social business data only. "
            "Do not invent stock, price, or shipment status. "
            "Order changes stay blocked until a human approves them."
        ),
    },
    {
        "skillId": "company-metrics",
        "name": "Company metrics",
        "whenToUse": "metrics report numbers analytics performance weekly",
        "body": (
            "Report only numbers stored in the workspace. "
            "List missing measurements instead of estimating them. "
            "Cost figures are estimates unless a provider reported the actual amount."
        ),
    },
)


def _save(store: SkillStore, skill_id: str, name: str, when: str, body: str, tags: list[str]) -> dict[str, Any]:
    existing = store.get(skill_id)
    if (
        existing
        and existing.get("name") == name[:80]
        and existing.get("body") == body[:20000]
        and existing.get("whenToUse") == when[:240]
        and list(existing.get("tags") or []) == tags
    ):
        return existing
    return store.save(
        skill_id=skill_id,
        name=name[:80],
        body=body[:20000],
        tags=tags,
        description=when[:240],
        when_to_use=when[:240],
    )


def ensure_base_skills(workspace: str | Path) -> list[dict[str, Any]]:
    store = SkillStore(workspace)
    rows = []
    for spec in BASE_SKILLS:
        rows.append(
            _save(
                store,
                spec["skillId"],
                spec["name"],
                spec["whenToUse"],
                spec["body"],
                ["company", "base"],
            )
        )
    return rows


def ensure_connector_skills(workspace: str | Path, statuses: dict[str, str] | None = None) -> list[dict[str, Any]]:
    from .universal_connect.manifests import CONNECTORS

    store = SkillStore(workspace)
    state = statuses or {}
    rows = []
    for connector_id, spec in CONNECTORS.items():
        status = state.get(connector_id) or "disconnected"
        actions = spec.get("actions") or []
        action_lines = "\n".join(
            f"- {item.get('summary')} ({item.get('access')})" for item in actions if isinstance(item, dict)
        )
        when = f"use {spec.get('name')} connection {connector_id} {spec.get('category')}"
        body = (
            f"{spec.get('name')}: {spec.get('description')}\n"
            f"Connection status: {status}.\n"
            "Credentials stay in the vault. This skill never includes a token, and the agent never receives one.\n"
            "Open Connections to connect or repair the account. "
            "A connected label is not proof that a write succeeded. "
            "Reads use the connected account. Writes need approval and a provider result.\n"
            "Available actions:\n"
            f"{action_lines or '- No actions are listed.'}"
        )
        rows.append(
            _save(
                store,
                f"connect-{connector_id.replace('_', '-')}",
                f"Use {spec.get('name')}",
                when,
                body,
                ["connection", connector_id],
            )
        )
    return rows
