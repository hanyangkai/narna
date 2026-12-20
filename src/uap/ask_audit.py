"""Audit payload for a finished Ask turn."""

from __future__ import annotations

from typing import Any


def ask_completed_payload(result: dict[str, Any], *, principal: str) -> dict[str, Any]:
    tools = []
    for item in result.get("toolsUsed") or []:
        if isinstance(item, dict) and item.get("tool"):
            tools.append(str(item.get("tool")))
    sources = []
    for item in result.get("sources") or []:
        if isinstance(item, dict) and item.get("name"):
            sources.append(str(item.get("name")))
    approvals = []
    for item in result.get("pendingApprovals") or []:
        if isinstance(item, dict) and item.get("approvalId"):
            approvals.append(str(item.get("approvalId")))
    models = result.get("modelsUsed") or []
    return {
        "sessionId": result.get("sessionId"),
        "principal": principal,
        "dqs": result.get("dqs"),
        "agent": result.get("skillId") or "narna",
        "models": models,
        "tools": tools,
        "dataAccessed": sources,
        "policies": {"mode": result.get("mode"), "guardian": result.get("guardian")},
        "approvals": approvals,
        "changed": tools,
        "success": not bool(result.get("cancelled")) and bool(str(result.get("answer") or "").strip()),
        "latencyMs": result.get("latencyMs"),
    }
