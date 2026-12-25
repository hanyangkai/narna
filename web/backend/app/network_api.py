"""Workspace agent network. Connections stay on the NARNA server with a reviewer."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .agent_os_api import _require
from .auth import get_org_optional
from .database import get_db
from .models import Organization
from .tenants import cloud_data_root

router = APIRouter()


def _network():
    from uap.agent_network import AgentNetwork

    return AgentNetwork(cloud_data_root())


def _workspace_id(org_id: int) -> str:
    return f"org_{int(org_id)}"


@router.get("/v1/agent/network")
def network_list(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.read")
    rows = _network().list_connections(_workspace_id(resolved.id))
    return {
        "ok": True,
        "connections": rows,
        "note": "Each workspace keeps its own files. A reviewed message is stored on the NARNA server.",
    }


@router.post("/v1/agent/network/invites")
def network_invite(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    invite = _network().create_invite(workspace_id=_workspace_id(resolved.id), label=resolved.name)
    return {"ok": True, **invite}


@router.post("/v1/agent/network/accept")
def network_accept(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    try:
        connection = _network().accept(
            token=str(body.get("token") or ""),
            workspace_id=_workspace_id(resolved.id),
            label=resolved.name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "connection": connection}


@router.put("/v1/agent/network/{connection_id}/rule")
def network_rule(
    connection_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    try:
        connection = _network().set_rule(
            connection_id=connection_id,
            workspace_id=_workspace_id(resolved.id),
            rule=str(body.get("rule") or ""),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "connection": connection}


@router.put("/v1/agent/network/{connection_id}/auto-share")
def network_auto_share(
    connection_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    kinds = body.get("kinds")
    if not isinstance(kinds, list):
        raise HTTPException(status_code=400, detail="kinds must be a list")
    try:
        connection = _network().set_auto_share(
            connection_id=connection_id,
            workspace_id=_workspace_id(resolved.id),
            kinds=[str(kind) for kind in kinds],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "connection": connection}


@router.post("/v1/agent/network/{connection_id}/end")
def network_end(
    connection_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    try:
        ended = _network().end(connection_id=connection_id, workspace_id=_workspace_id(resolved.id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    from .loan_api import end_loans_for_connection

    end_loans_for_connection(db, connection_id)
    return {"ok": True, **ended}


@router.get("/v1/agent/network/{connection_id}/messages")
def network_messages(
    connection_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.read")
    try:
        rows = _network().messages(connection_id=connection_id, workspace_id=_workspace_id(resolved.id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True, "messages": rows}


@router.put("/v1/agent/network/availability")
def network_availability(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    saved = _network().set_availability(workspace_id=_workspace_id(resolved.id), text=str(body.get("text") or ""))
    return {"ok": True, **saved}


@router.get("/v1/agent/network/availability")
def network_availability_get(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.read")
    return {"ok": True, "availability": _network().availability(_workspace_id(resolved.id))}


@router.post("/v1/agent/network/{connection_id}/coordinate")
def network_coordinate(
    connection_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    try:
        result = _network().coordinate(
            connection_id=connection_id,
            workspace_id=_workspace_id(resolved.id),
            request=str(body.get("text") or ""),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, **result}


@router.post("/v1/agent/network/{connection_id}/reply")
def network_reply(
    connection_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    try:
        result = _network().reply(
            connection_id=connection_id,
            workspace_id=_workspace_id(resolved.id),
            message_id=str(body.get("messageId") or ""),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, **result}


@router.post("/v1/agent/network/{connection_id}/messages")
def network_propose(
    connection_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    try:
        message = _network().propose(
            connection_id=connection_id,
            workspace_id=_workspace_id(resolved.id),
            text=str(body.get("text") or ""),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "message": message}


@router.post("/v1/agent/network/messages/{message_id}/decide")
def network_decide(
    message_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    try:
        message = _network().decide(
            message_id=message_id,
            workspace_id=_workspace_id(resolved.id),
            approve=bool(body.get("approve")),
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True, "message": message}
