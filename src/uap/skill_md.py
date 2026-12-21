"""agentskills.io, Claude, and Codex SKILL.md import/export."""

from __future__ import annotations

import re
from typing import Any


def skill_to_markdown(skill: dict[str, Any]) -> str:
    name = str(skill.get("name") or "untitled")
    body = str(skill.get("body") or "")
    tags = skill.get("tags") or []
    tag_line = ", ".join(str(t) for t in tags)
    description = str(skill.get("description") or "")
    when = str(skill.get("whenToUse") or description)
    return (
        f"---\nname: {name}\ndescription: {description}\nwhenToUse: {when}\ntags: [{tag_line}]\nstandard: agentskills.io\n---\n\n"
        f"# {name}\n\n{body.strip()}\n"
    )


def _fold(lines: list[str]) -> str:
    return " ".join(part.strip() for part in lines if part.strip())


def parse_frontmatter(front: str) -> dict[str, Any]:
    """Read the small SKILL.md header, including folded YAML descriptions."""
    fields: dict[str, Any] = {}
    lines = front.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if not line.strip() or line.strip().startswith("#") or ":" not in line:
            continue
        if line.startswith(" ") or line.startswith("\t"):
            continue
        key, raw = line.split(":", 1)
        key = key.strip()
        value = raw.strip()
        if value in {">", ">-", "|", "|-"}:
            block: list[str] = []
            while index < len(lines) and (lines[index].startswith(" ") or lines[index].startswith("\t") or not lines[index].strip()):
                block.append(lines[index])
                index += 1
            fields[key] = _fold(block)
            continue
        fields[key] = value.strip("\"'")
    return fields


def markdown_to_skill(md: str) -> dict[str, Any]:
    text = md or ""
    name = "imported-skill"
    description = ""
    when_to_use = ""
    tags: list[str] = []
    allowed_tools: list[str] = []
    body = text
    m = re.match(r"(?s)^---\n(.*?)\n---\n(.*)$", text.strip())
    if m:
        fields = parse_frontmatter(m.group(1))
        name = str(fields.get("name") or name).strip() or name
        description = str(fields.get("description") or "").strip()
        when_to_use = str(fields.get("whenToUse") or fields.get("when_to_use") or "").strip()
        raw_tags = fields.get("tags")
        if isinstance(raw_tags, str):
            tags = [item.strip() for item in raw_tags.strip("[]").split(",") if item.strip()]
        raw_tools = fields.get("allowed-tools") or fields.get("allowed_tools") or ""
        if isinstance(raw_tools, str) and raw_tools:
            allowed_tools = [item.strip("`,") for item in raw_tools.replace(",", " ").split() if item.strip("`,")]
        body = m.group(2).strip()
        if body.startswith("#"):
            body = "\n".join(body.splitlines()[1:]).strip()
    return {
        "name": name,
        "body": body,
        "tags": tags,
        "description": description,
        "whenToUse": when_to_use or description,
        "allowedTools": allowed_tools,
    }
