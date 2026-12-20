"""Universal Connect HTTP API for the signed-in workspace."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from uap.universal_connect.manifests import CONNECTORS, manifest
from uap.universal_connect.oauth import (
    app_origin,
    begin_google_oauth,
    finish_google_oauth,
    redirect_uri,
    revoke_google,
)
from uap.universal_connect.runtime import activity, connection_catalog, execute_action, list_tools, test_connection

from .auth import get_org_from_api_key
from .database import get_db
from .models import Organization
from .tenants import tenant_workspace

router = APIRouter()


def _workspace(org: Organization):
    return tenant_workspace(org.id)


def _callback_url(request: Request) -> str:
    fallback = str(request.base_url).rstrip("/") + "/v1/connect/oauth/callback"
    return redirect_uri(fallback)


@router.get("/v1/connect/catalog")
def connect_catalog(org: Organization = Depends(get_org_from_api_key)) -> dict[str, Any]:
    return connection_catalog(_workspace(org))


@router.get("/v1/connect/accounts")
def connect_accounts(org: Organization = Depends(get_org_from_api_key)) -> dict[str, Any]:
    payload = connection_catalog(_workspace(org))
    return {"accounts": payload["accounts"]}


@router.get("/v1/connect/tools")
def connect_tools(org: Organization = Depends(get_org_from_api_key)) -> dict[str, Any]:
    return {"tools": list_tools(_workspace(org))}


@router.get("/v1/connect/activity")
def connect_activity(org: Organization = Depends(get_org_from_api_key)) -> dict[str, Any]:
    return {"events": activity(_workspace(org))}


@router.post("/v1/connect/{connector_id}/authorize")
def connect_authorize(
    connector_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization = Depends(get_org_from_api_key),
) -> dict[str, Any]:
    spec = manifest(connector_id)
    if spec is None:
        raise HTTPException(status_code=404, detail="connector not found")
    if not spec.get("implemented"):
        raise HTTPException(status_code=409, detail=f"{spec['name']} is not available to connect yet")
    access = str(body.get("access") or "read")
    try:
        result = begin_google_oauth(
            _workspace(org),
            connector_id,
            access=access,
            redirect=_callback_url(request),
            principal=f"org:{org.id}",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not result.get("ok"):
        raise HTTPException(status_code=409, detail=result)
    return result


@router.get("/v1/connect/oauth/callback")
def connect_oauth_callback(code: str = "", state: str = "", error: str = "") -> Any:
    origin = app_origin()

    def _finish(query: str) -> Any:
        if origin:
            return RedirectResponse(f"{origin}/app/connections?{query}", status_code=302)
        ok = "oauth=ok" in query
        text = "Đã kết nối tài khoản. Quay lại NARNA Connections." if ok else "Kết nối chưa hoàn tất."
        return HTMLResponse(f"<p>{text}</p>", status_code=200 if ok else 400)

    if error or not code or not state:
        return _finish("oauth=error")
    try:
        result = finish_google_oauth(code=code, state=state)
    except Exception:
        return _finish("oauth=error")
    return _finish(f"oauth=ok&connector={result['connectorId']}")


@router.post("/v1/connect/{connector_id}/test")
def connect_test(connector_id: str, org: Organization = Depends(get_org_from_api_key)) -> dict[str, Any]:
    if connector_id not in CONNECTORS:
        raise HTTPException(status_code=409, detail="connector cannot be tested")
    return test_connection(_workspace(org), connector_id)


@router.post("/v1/connect/{connector_id}/disconnect")
def connect_disconnect(connector_id: str, org: Organization = Depends(get_org_from_api_key)) -> dict[str, Any]:
    if connector_id not in CONNECTORS:
        raise HTTPException(status_code=404, detail="connector not found")
    return revoke_google(_workspace(org), connector_id)


@router.post("/v1/connect/actions/{action}")
def connect_action(
    action: str,
    body: dict[str, Any],
    org: Organization = Depends(get_org_from_api_key),
) -> dict[str, Any]:
    # Writes never run from this endpoint. Chat and agents must pass the approval gate first.
    return execute_action(_workspace(org), action, body, approved=False, actor=f"org:{org.id}")
