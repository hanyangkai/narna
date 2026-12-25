"""Workspace and agent grants for connector tools. Missing file means every connector is allowed."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..atomic_file import write_text_atomic
from .manifests import CONNECTORS, action_index


def _path(workspace: Path) -> Path:
    path = workspace / ".uap" / "connect" / "grants.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def load_grants(workspace: str | Path) -> dict[str, Any]:
    path = _path(Path(workspace))
    if not path.exists():
        return {"agents": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"agents": {}}
    agents = data.get("agents") if isinstance(data, dict) else {}
    return {"agents": agents if isinstance(agents, dict) else {}}


def save_grants(workspace: str | Path, agents: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, list[str]] = {}
    for agent_id, connectors in (agents or {}).items():
        if not isinstance(connectors, list):
            continue
        cleaned[str(agent_id)] = [str(item) for item in connectors if str(item) in CONNECTORS or str(item) == "mcp"]
    payload = {"agents": cleaned}
    write_text_atomic(_path(Path(workspace)), json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def agent_allows(workspace: str | Path, agent_id: str | None, tool_name: str) -> bool:
    if not agent_id:
        return True
    action = action_index()
    connector_id = ""
    for row in action.values():
        if row["tool"] == tool_name:
            connector_id = row["connectorId"]
            break
    if tool_name.startswith("mcp_"):
        connector_id = "mcp"
    if not connector_id:
        return True
    grants = load_grants(workspace).get("agents") or {}
    if agent_id not in grants:
        return True
    allowed = grants.get(agent_id) or []
    return connector_id in allowed
