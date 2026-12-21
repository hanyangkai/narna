"""agentskills.io-compatible SKILL.md export/import (Hermes interop v0)."""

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


def markdown_to_skill(md: str) -> dict[str, str | list[str]]:
    text = md or ""
    name = "imported-skill"
    description = ""
    when_to_use = ""
    tags: list[str] = []
    body = text
    m = re.match(r"(?s)^---\n(.*?)\n---\n(.*)$", text.strip())
    if m:
        front, rest = m.group(1), m.group(2)
        for line in front.splitlines():
            if line.startswith("name:"):
                name = line.split(":", 1)[1].strip()
            if line.startswith("description:"):
                description = line.split(":", 1)[1].strip()
            if line.startswith("whenToUse:") or line.startswith("when_to_use:"):
                when_to_use = line.split(":", 1)[1].strip()
            if line.startswith("tags:"):
                raw = line.split(":", 1)[1].strip().strip("[]")
                tags = [t.strip() for t in raw.split(",") if t.strip()]
        body = rest.strip()
        if body.startswith("#"):
            body = "\n".join(body.splitlines()[1:]).strip()
    return {"name": name, "body": body, "tags": tags, "description": description, "whenToUse": when_to_use or description}
