"""Turn an external SKILL.md package into instructions NARNA can run."""

from __future__ import annotations

import re
from typing import Any

from .skill_md import markdown_to_skill

BODY_LIMIT = 20000

# Foreign tool names mapped to a NARNA tool or connector the agent already has.
TOOL_MAP: dict[str, str] = {
    "web_search": "web_search",
    "websearch": "web_search",
    "web_fetch": "web_fetch",
    "webfetch": "web_fetch",
    "browser": "browser_navigate",
    "read_file": "workspace_read",
    "write_file": "workspace_write",
    "bash": "shell_exec",
    "shell": "shell_exec",
    "python": "code_exec",
    "image_gen": "image_gen",
    "gmail_search": "gmail.search",
    "gmail_read": "gmail.read",
    "gmail_send": "gmail.send",
    "drive_search": "drive.search",
    "drive_read": "drive.read",
    "calendar_list": "calendar.list",
    "slack_send": "slack.send",
    "notion_search": "notion.search",
    "shopify_products": "shopify.products",
    "shopify_orders": "shopify.orders",
}

CONNECTOR_PREFIXES: tuple[tuple[str, str], ...] = (
    ("gmail", "gmail"),
    ("google_drive", "drive"),
    ("drive_", "drive"),
    ("calendar", "calendar"),
    ("slack", "slack"),
    ("notion", "notion"),
    ("shopify", "shopify"),
    ("outlook", "outlook"),
    ("linear", "linear"),
    ("hubspot", "hubspot"),
)

MISSING_FAMILIES: tuple[tuple[str, str], ...] = (
    ("adobe", "Adobe Creative Cloud"),
    ("asset_", "Adobe Creative Cloud"),
    ("image_crop", "Adobe Creative Cloud"),
    ("image_generative", "Adobe Creative Cloud"),
    ("video_resize", "Adobe Creative Cloud"),
    ("firefly", "Adobe Firefly"),
    ("nvidia", "NVIDIA software"),
    ("cuda", "NVIDIA CUDA"),
    ("omniverse", "NVIDIA Omniverse"),
    ("cuopt", "NVIDIA cuOpt"),
    ("canva", "Canva"),
    ("figma", "Figma"),
    ("stripe", "Stripe"),
)


def _family(tool: str) -> str | None:
    lowered = tool.lower()
    for prefix, label in MISSING_FAMILIES:
        if lowered.startswith(prefix) or prefix in lowered:
            return label
    return None


def map_tool(tool: str) -> tuple[str, str]:
    """Return (status, detail) for one foreign tool name."""
    raw = tool.strip().strip("`")
    key = raw.lower().replace("-", "_")
    if key in TOOL_MAP:
        return "mapped", TOOL_MAP[key]
    for prefix, connector in CONNECTOR_PREFIXES:
        if key.startswith(prefix):
            return "connector", connector
    family = _family(key)
    if family:
        return "missing", family
    return "unknown", raw


def adapt_skill_markdown(markdown: str, *, references: list[tuple[str, str]] | None = None) -> dict[str, Any]:
    parsed = markdown_to_skill(markdown)
    body = str(parsed.get("body") or "").strip()
    if not body:
        raise ValueError("skill body is required")
    tools = [str(item) for item in (parsed.get("allowedTools") or []) if str(item).strip()]
    mapped: list[str] = []
    connectors: list[str] = []
    missing: list[str] = []
    unknown: list[str] = []
    for tool in tools:
        status, detail = map_tool(tool)
        if status == "mapped":
            mapped.append(f"{tool} -> {detail}")
        elif status == "connector":
            connectors.append(detail)
        elif status == "missing":
            missing.append(detail)
        else:
            unknown.append(tool)
    notes = [
        "Imported instructions. Follow them with NARNA tools and connected apps.",
        "A named external tool runs only when that connection is present and returns a result.",
        "If a required tool is missing, say which connection is needed and stop that step.",
        "Do not claim an outside product finished the work.",
    ]
    if mapped:
        notes.append("Mapped tools: " + "; ".join(mapped[:12]))
    if connectors:
        notes.append("Needs a connected account: " + ", ".join(sorted(set(connectors))))
    if missing:
        notes.append("Not connected in NARNA: " + ", ".join(sorted(set(missing))))
    if unknown:
        notes.append("Unrecognized tools, use only if a matching NARNA or MCP tool exists: " + ", ".join(unknown[:12]))
    parts = ["\n".join(notes), body]
    for title, text in references or []:
        cleaned = text.strip()
        if cleaned:
            parts.append(f"## Reference: {title}\n{cleaned}")
    combined = "\n\n".join(parts).strip()
    truncated = len(combined) > BODY_LIMIT
    if truncated:
        combined = combined[: BODY_LIMIT - 80].rstrip() + "\n\n[Instructions truncated at the NARNA skill limit.]"
    tags = [str(tag)[:40] for tag in (parsed.get("tags") or []) if str(tag).strip()]
    if "imported" not in tags:
        tags.append("imported")
    description = " ".join(str(parsed.get("description") or parsed.get("whenToUse") or "").split())
    return {
        "name": str(parsed.get("name") or "imported")[:80],
        "body": combined,
        "tags": tags[:8],
        "description": description[:240],
        "whenToUse": " ".join(str(parsed.get("whenToUse") or description).split())[:240],
        "missing": sorted(set(missing)),
        "truncated": truncated,
    }


def skill_slug(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", name.strip().lower()).strip("-")
    return (slug or "skill")[:48]
