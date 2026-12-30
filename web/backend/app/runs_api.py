"""Workspace runs, the combined approval board, cancel, and resume.

GET /v1/runs already returns governance telemetry as a list. The work board
lives under /v1/agent/runs so that older clients keep the same response.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .agent_os_api import _approvals_for, _chats, _require
from .auth import get_org_optional
from .database import get_db
from .models import Organization

router = APIRouter()


# Steps inside a company run or a sub-ask. Their parent run already shows the work.
_INTERNAL_CHANNELS = {"company-ceo", "delegate"}
_INTERNAL_PROMPTS = ("You are the AI CEO of ", "You are the head of ")


def _is_internal(row: dict[str, Any]) -> bool:
    return bool(row.get("parentRunId")) or row.get("channel") in _INTERNAL_CHANNELS or str(row.get("goal") or "").startswith(_INTERNAL_PROMPTS)


def _run_title(row: dict[str, Any]) -> str:
    """One short line for a list. The full request stays in goal."""
    lines = [" ".join(line.split()) for line in str(row.get("goal") or "").splitlines()]
    first = next((line for line in lines if line), "")
    return first if len(first) <= 90 else first[:89].rsplit(" ", 1)[0] + "…"


def _public_run(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "runId": row.get("runId"),
        "status": row.get("status"),
        "goal": row.get("goal"),
        "title": _run_title(row),
        "sessionId": row.get("sessionId"),
        "skillId": row.get("skillId"),
        "projectId": row.get("projectId"),
        "companyId": row.get("companyId"),
        "parentRunId": row.get("parentRunId"),
        "childRunIds": row.get("childRunIds") or [],
        "pendingApprovalId": row.get("pendingApprovalId"),
        "answer": row.get("answer"),
        "toolTrace": row.get("toolTrace") or [],
        "check": row.get("check"),
        "createdAt": row.get("createdAt"),
        "updatedAt": row.get("updatedAt"),
    }


def _approval_source(row: dict[str, Any], runs: list[dict[str, Any]]) -> str:
    if row.get("companyId"):
        return "company"
    approval_id = row.get("approvalId")
    for run in runs:
        if run.get("pendingApprovalId") == approval_id and run.get("companyId"):
            return "company"
    return "chat"


def _shop_approvals(db: Session, org_id: int) -> list[dict[str, Any]]:
    from .shop.commerce.governance import list_approvals
    from .shop.models import Shop

    rows: list[dict[str, Any]] = []
    shops = db.query(Shop).filter(Shop.org_id == org_id).all()
    for shop in shops:
        for item in list_approvals(db, shop, "pending"):
            rows.append(
                {
                    "source": "shop",
                    "shopId": shop.id,
                    "approvalId": item.get("id"),
                    "requestedBy": item.get("requested_by"),
                    "action": item.get("kind"),
                    "content": item.get("kind"),
                    "destination": f"{item.get('target_type')}:{item.get('target_id')}",
                    "risk": "medium",
                    "target": f"{item.get('target_type')}:{item.get('target_id')}",
                    "status": item.get("status"),
                }
            )
    return rows


def _prefs_path(workspace: Path) -> Path:
    return workspace / ".uap" / "notification-prefs.json"


@router.get("/v1/agent/runs")
def runs_board(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_jobs import AgentJobStore
    from uap.approval_store import ApprovalStore, approval_detail
    from uap.run_store import RunStore

    resolved, ws, principal = _require(request, org, db, "workspace.read")
    access = _chats(ws, principal)
    runs = [row for row in RunStore(ws).list_runs() if access.can_see_run(row)]
    approvals = _approvals_for(request, access, ApprovalStore(ws).list_approvals(status="pending"))
    jobs = AgentJobStore(ws).list_jobs()
    from uap.agent_workflows import WorkflowStore

    routine_names = {
        str(row.get("workflowId")): str(row.get("name") or "")
        for row in WorkflowStore(ws).list_workflows()
    }
    decide = []
    for row in approvals:
        decide.append(
            {
                "source": _approval_source(row, runs),
                "approvalId": row.get("approvalId"),
                "requestedBy": row.get("requestingAgent"),
                "action": row.get("tool"),
                "content": row.get("intendedOutcome") or row.get("reason"),
                "detail": approval_detail(row),
                "destination": row.get("sessionId"),
                "risk": row.get("riskLevel") or row.get("level"),
                "status": row.get("status"),
            }
        )
    decide.extend(_shop_approvals(db, resolved.id))
    visible = [row for row in runs if not _is_internal(row)]
    visible.sort(key=lambda row: str(row.get("updatedAt") or ""), reverse=True)
    working = [_public_run(row) for row in visible if row.get("status") in {"running", "waiting_approval", "queued", "checking"}]
    upcoming = []
    for row in jobs:
        if not row.get("enabled"):
            continue
        prompt = str(row.get("prompt") or "")
        label = prompt
        if prompt.startswith("workflow:"):
            label = routine_names.get(prompt.split(":", 1)[1]) or prompt
        upcoming.append(
            {
                "jobId": row.get("jobId"),
                "prompt": label,
                "enabled": row.get("enabled"),
                "nextRunAt": row.get("nextRunAt"),
            }
        )
    finished = [
        _public_run(row)
        for row in visible
        if row.get("status") in {"done", "failed", "needs_human", "cancelled"}
    ]
    return {
        "ok": True,
        "groups": {
            "decide": decide,
            "working": working,
            "upcoming": upcoming,
            "finished": finished,
        },
        "runs": [_public_run(row) for row in visible],
    }


@router.get("/v1/agent/runs/notify-prefs")
def runs_notify_prefs(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _resolved, ws, _principal = _require(request, org, db, "workspace.read")
    path = _prefs_path(ws)
    if not path.is_file():
        return {"ok": True, "channel": "", "deliverTo": ""}
    try:
        prefs = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        prefs = {}
    return {
        "ok": True,
        "channel": str(prefs.get("channel") or ""),
        "deliverTo": str(prefs.get("deliverTo") or ""),
    }


@router.patch("/v1/agent/runs/notify-prefs")
def runs_save_notify_prefs(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _resolved, ws, _principal = _require(request, org, db, "workspace.write")
    channel = str(body.get("channel") or "").strip().lower()
    if channel not in {"", "email", "telegram", "whatsapp", "zalo"}:
        raise HTTPException(status_code=400, detail="channel must be email, telegram, whatsapp, or zalo")
    deliver_to = str(body.get("deliverTo") or "").strip()[:200]
    if channel and not deliver_to:
        raise HTTPException(status_code=400, detail="deliverTo is required")
    if channel == "whatsapp":
        from uap.whatsapp_gateway import whatsapp_enabled

        if not whatsapp_enabled():
            raise HTTPException(status_code=409, detail="WhatsApp is not configured on this server")
    if channel == "zalo":
        from .owner_notify import channel_status

        resolved, _ws, _principal = _require(request, org, db, "workspace.write")
        if not channel_status(db, resolved.id)["zaloConnected"]:
            raise HTTPException(status_code=409, detail="Connect a Zalo Official Account in Sales first")
    prefs = {"channel": channel, "deliverTo": deliver_to}
    path = _prefs_path(ws)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(prefs, indent=2) + "\n", encoding="utf-8")
    return {"ok": True, **prefs}


@router.get("/v1/agent/runs/{run_id}")
def run_detail(
    run_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.run_store import RunStore

    _resolved, ws, principal = _require(request, org, db, "workspace.read")
    row = RunStore(ws).get(run_id)
    if not row or not _chats(ws, principal).can_see_run(row):
        raise HTTPException(status_code=404, detail="run not found")
    return {"ok": True, "run": _public_run(row)}


@router.post("/v1/agent/runs/{run_id}/cancel")
def run_cancel(
    run_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.run_store import RunStore

    _resolved, ws, principal = _require(request, org, db, "workspace.write")
    store = RunStore(ws)
    row = store.get(run_id)
    if not row or not _chats(ws, principal).can_see_run(row):
        raise HTTPException(status_code=404, detail="run not found")
    row["status"] = "cancelled"
    store.save(row)
    return {"ok": True, "run": _public_run(row)}


@router.post("/v1/agent/runs/{run_id}/resume")
def run_resume(
    run_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.narna_agent import NarnaAgent
    from uap.run_engine import resume_one_run
    from uap.run_store import RunStore

    from .main import _router_for_org
    from .tenants import tenant_id_for_org

    resolved, ws, principal = _require(request, org, db, "workspace.write")
    store = RunStore(ws)
    row = store.get(run_id)
    if not row or not _chats(ws, principal).can_see_run(row):
        raise HTTPException(status_code=404, detail="run not found")
    if row.get("status") == "needs_human":
        raise HTTPException(status_code=409, detail="run needs a person")
    if row.get("status") == "cancelled":
        raise HTTPException(status_code=409, detail="run is cancelled")
    agent = NarnaAgent(workspace=ws, tenant_id=tenant_id_for_org(resolved.id), router=_router_for_org(resolved))
    resumed = resume_one_run(ws, run_id, agent=agent)
    return {"ok": True, "run": _public_run(resumed or store.get(run_id) or row)}
