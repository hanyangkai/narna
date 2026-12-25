"""Operating practices distilled for NARNA. Original instructions, not copied vendor skills."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .agent_skills import SkillStore

PRACTICE_SKILLS: tuple[dict[str, str], ...] = (
    {
        "skillId": "practice-plan",
        "name": "Plan the work",
        "whenToUse": "plan the work multi step task objective before acting",
        "body": (
            "Restate the objective in one sentence. List the steps, the evidence each step needs, "
            "and the first action that can run now. Separate work you can finish from work that needs a person. "
            "Do not start a publish, payment, or customer message inside the plan."
        ),
    },
    {
        "skillId": "practice-evidence",
        "name": "Work from evidence",
        "whenToUse": "evidence source citation verified fact missing data",
        "body": (
            "Use workspace files, connected accounts, and tool results. "
            "Mark each important statement as verified or assumed. "
            "If a number, order, or message is not in a stored result, say it is missing. "
            "Do not invent a provider response."
        ),
    },
    {
        "skillId": "practice-approval",
        "name": "Stop before irreversible actions",
        "whenToUse": "approval publish payment customer message irreversible action",
        "body": (
            "Draft the change and stop. Publishing, sending, paying, deleting, and changing an order "
            "wait for approval and a provider result. "
            "Say what will happen after approval. Do not describe a draft as already sent."
        ),
    },
    {
        "skillId": "practice-skill-router",
        "name": "Check installed skills",
        "whenToUse": "installed skill catalog which skill matches this task",
        "body": (
            "Look at the skill catalog before a specialized task. "
            "If a skill matches, call skill_get and follow that skill. "
            "If the matching skill needs a missing connection, say so and continue with the tools that are present. "
            "Do not install a new skill package unless the user asks."
        ),
    },
    {
        "skillId": "practice-artifact",
        "name": "Save finished work",
        "whenToUse": "save finished work artifact document report the user can reopen",
        "body": (
            "When a brief, plan, or report is finished, save it with artifact_save so the user can reopen it. "
            "Give the title and where it was saved. "
            "A saved draft is not a published post and not a sent message."
        ),
    },
    {
        "skillId": "practice-research",
        "name": "Research brief",
        "whenToUse": "research brief competitor market sources open questions",
        "body": (
            "Write a short brief: question, sources used, verified findings, assumptions, and open questions. "
            "Search or read a page only when the task needs an outside source. "
            "Cite the source next to the finding. Leave a gap visible when a source is unavailable."
        ),
    },
    {
        "skillId": "practice-metrics",
        "name": "KPI check",
        "whenToUse": "kpi metric report analytics performance missing measurement",
        "body": (
            "Name the metric, the period, and the stored source. "
            "Report the stored number. If the measurement is absent, list it as missing. "
            "Do not estimate revenue, stock, or ad results. "
            "End with the one decision the numbers support."
        ),
    },
    {
        "skillId": "practice-creative",
        "name": "Creative brief",
        "whenToUse": "creative brief social sizes caption image video unpublished draft",
        "body": (
            "Collect audience, offer, platform, and format. Draft the caption and a shot list. "
            "For social sizes, list the requested formats: feed, story, and landscape when asked. "
            "Cropping, retouching, and video resize need a connected creative tool. "
            "If that tool is missing, deliver the brief and the size list. Keep every post unpublished."
        ),
    },
    {
        "skillId": "practice-sales",
        "name": "Sales follow-up",
        "whenToUse": "sales follow up lead reply objection next step draft",
        "body": (
            "Summarize the lead, the last known message, and the next useful step. "
            "Draft the reply. Do not contact the customer until a person approves the message. "
            "Use Social business product facts when the question is about price, stock, or policy."
        ),
    },
    {
        "skillId": "practice-design",
        "name": "Product review",
        "whenToUse": "product review page layout usability design feedback",
        "body": (
            "Review the page or flow that is actually present. "
            "Note the user goal, what is clear, what blocks the goal, and the smallest fix. "
            "Do not invent screens that were not shown. Keep the review specific enough to act on."
        ),
    },
    {
        "skillId": "practice-connector",
        "name": "Use a connected app",
        "whenToUse": "connected app gmail drive slack shopify connector account",
        "body": (
            "Check whether the account is connected before describing a read or a write. "
            "Reads use the connected account. Writes need approval and a provider result. "
            "If the account is disconnected, say which connection to open. "
            "A connected label is not proof that a write succeeded."
        ),
    },
    {
        "skillId": "practice-imported",
        "name": "Run an imported skill",
        "whenToUse": "imported skill claude codex adobe nvidia package instructions",
        "body": (
            "Imported skills are instructions. Call skill_get for the full text when the catalog preview is short. "
            "Use the mapped NARNA tool when the skill names an outside tool. "
            "If the skill needs Adobe, NVIDIA, Canva, or another missing connection, stop that step and name the connection. "
            "Do not claim the outside product ran."
        ),
    },
)


def ensure_practice_skills(workspace: str | Path) -> list[dict[str, Any]]:
    store = SkillStore(workspace)
    rows = []
    for spec in PRACTICE_SKILLS:
        existing = store.get(spec["skillId"])
        tags = ["practice", "operating"]
        if (
            existing
            and existing.get("name") == spec["name"]
            and existing.get("body") == spec["body"]
            and existing.get("whenToUse") == spec["whenToUse"]
            and list(existing.get("tags") or []) == tags
        ):
            rows.append(existing)
            continue
        rows.append(
            store.save(
                skill_id=spec["skillId"],
                name=spec["name"],
                body=spec["body"],
                tags=tags,
                description=spec["whenToUse"],
                when_to_use=spec["whenToUse"],
            )
        )
    return rows
