"""Universal Connect HTTP API for the signed-in workspace."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from uap.universal_connect.manifests import CONNECTORS, manifest
from uap.universal_connect.credentials import connect_credentials
from uap.universal_connect.grants import load_grants, save_grants
from uap.universal_connect.hooks import accept_hook, ensure_hook, rotate_hook
from uap.universal_connect.mcp_servers import connect_server, disconnect_server, list_servers, test_server
from uap.universal_connect.oauth import (
    app_origin,
    begin_oauth,
    finish_oauth,
    redirect_uri,
    revoke_connection,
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
    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip()
    forwarded_host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
    scheme = forwarded_proto or request.url.scheme
    host = forwarded_host or request.url.netloc
    if host.split(":")[0] == "api.narna.org":
        scheme = "https"
    fallback = f"{scheme}://{host}/v1/connect/oauth/callback" if host else str(request.base_url).rstrip("/") + "/v1/connect/oauth/callback"
    return redirect_uri(fallback)


@router.get("/v1/connect/catalog")
def connect_catalog(
    org: Organization = Depends(get_org_from_api_key),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    payload = connection_catalog(_workspace(org))
    from .shop.models import Shop, ShopPage

    shop_ids = [row.id for row in db.query(Shop).filter(Shop.org_id == org.id).all()]
    pages = []
    if shop_ids:
        pages = db.query(ShopPage).filter(ShopPage.shop_id.in_(shop_ids), ShopPage.status == "connected").all()
    for row in payload["connectors"]:
        if row["id"] != "meta":
            continue
        if pages:
            row["status"] = "connected"
            row["account"] = {
                "connectorId": "meta",
                "accountLabel": pages[0].name or pages[0].page_id,
                "status": "connected",
                "access": "shop",
                "scopes": [],
            }
        else:
            row["status"] = "managed_in_shop"
    payload["mcpServers"] = list_servers(_workspace(org))
    payload["webhook"] = ensure_hook(_workspace(org))
    return payload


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
        result = begin_oauth(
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
            return RedirectResponse(f"{origin}/connections?{query}", status_code=302)
        ok = "oauth=ok" in query
        text = "Đã kết nối tài khoản. Quay lại NARNA Connections." if ok else "Kết nối chưa hoàn tất."
        return HTMLResponse(f"<p>{text}</p>", status_code=200 if ok else 400)

    if error or not code or not state:
        return _finish("oauth=error")
    try:
        result = finish_oauth(code=code, state=state)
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
    return revoke_connection(_workspace(org), connector_id)


@router.post("/v1/connect/{connector_id}/credentials")
def connect_credentials_route(
    connector_id: str,
    body: dict[str, Any],
    org: Organization = Depends(get_org_from_api_key),
) -> dict[str, Any]:
    try:
        result = connect_credentials(_workspace(org), connector_id, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not result.get("ok"):
        raise HTTPException(status_code=409, detail=result.get("error") or "Provider rejected the credential")
    return result


@router.get("/v1/connect/grants")
def connect_grants(org: Organization = Depends(get_org_from_api_key)) -> dict[str, Any]:
    return load_grants(_workspace(org))


@router.put("/v1/connect/grants")
def connect_grants_save(body: dict[str, Any], org: Organization = Depends(get_org_from_api_key)) -> dict[str, Any]:
    agents = body.get("agents") if isinstance(body.get("agents"), dict) else {}
    return save_grants(_workspace(org), agents)


@router.post("/v1/connect/mcp")
def connect_mcp(body: dict[str, Any], org: Organization = Depends(get_org_from_api_key)) -> dict[str, Any]:
    try:
        server = connect_server(
            _workspace(org),
            str(body.get("name") or ""),
            str(body.get("url") or ""),
            str(body.get("token") or ""),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"ok": True, "server": server}


@router.post("/v1/connect/mcp/{server_id}/test")
def connect_mcp_test(server_id: str, org: Organization = Depends(get_org_from_api_key)) -> dict[str, Any]:
    return test_server(_workspace(org), server_id)


@router.post("/v1/connect/mcp/{server_id}/disconnect")
def connect_mcp_disconnect(server_id: str, org: Organization = Depends(get_org_from_api_key)) -> dict[str, Any]:
    return disconnect_server(_workspace(org), server_id)


@router.post("/v1/connect/webhook")
def connect_webhook_rotate(org: Organization = Depends(get_org_from_api_key)) -> dict[str, Any]:
    return rotate_hook(_workspace(org), reveal=True)


@router.post("/v1/connect/hooks/{hook_id}")
def connect_hook_receive(hook_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
    secret = request.headers.get("X-Narna-Hook-Secret") or ""
    try:
        return accept_hook(hook_id, secret, body if isinstance(body, dict) else {})
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail="webhook secret rejected") from exc


@router.post("/v1/connect/actions/{action}")
def connect_action(
    action: str,
    body: dict[str, Any],
    org: Organization = Depends(get_org_from_api_key),
) -> dict[str, Any]:
    # Writes never run from this endpoint. Chat and agents must pass the approval gate first.
    return execute_action(_workspace(org), action, body, approved=False, actor=f"org:{org.id}")
