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
from uap.universal_connect.mcp_servers import accept_tools, connect_server, disconnect_server, list_servers, set_auto_run, test_server
from uap.universal_connect.oauth import (
    app_origin,
    begin_oauth,
    drop_connect_state,
    finish_oauth,
    pending_connect_state,
    redirect_uri,
    revoke_connection,
)
from uap.universal_connect.runtime import activity, connection_catalog, execute_action, list_tools, test_connection

from .auth import get_org_from_api_key, get_org_optional
from .database import get_db
from .models import Organization
from .tenants import tenant_workspace

router = APIRouter()


def _workspace(org: Organization):
    return tenant_workspace(org.id)


def _public_origin(request: Request) -> tuple[str, str]:
    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip()
    forwarded_host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
    scheme = forwarded_proto or request.url.scheme
    host = forwarded_host or request.url.netloc
    if host.split(":")[0] == "api.narna.org":
        scheme = "https"
    return scheme, host


def _callback_url(request: Request) -> str:
    scheme, host = _public_origin(request)
    fallback = f"{scheme}://{host}/v1/connect/oauth/callback" if host else str(request.base_url).rstrip("/") + "/v1/connect/oauth/callback"
    return redirect_uri(fallback)


def google_connect_redirect(request: Request) -> str:
    """Google connect reuses the sign-in callback already registered on the OAuth client.

    A dedicated connect callback is used only when an operator pins NARNA_CONNECT_REDIRECT.
    """
    explicit = redirect_uri("")
    if explicit:
        return explicit
    from .social_login import auth_redirect_uri

    scheme, host = _public_origin(request)
    fallback = (
        f"{scheme}://{host}/v1/auth/oauth/google/callback"
        if host
        else str(request.base_url).rstrip("/") + "/v1/auth/oauth/google/callback"
    )
    return auth_redirect_uri(fallback, "google")


def finish_google_connect_callback(*, code: str, state: str, error: str, site: str):
    """Complete a Google connector grant that returned on the sign-in callback."""
    if not pending_connect_state(state):
        return None
    if error or not code or not state:
        drop_connect_state(state)
        return RedirectResponse(f"{site}/connections?oauth=error", status_code=302)
    try:
        result = finish_oauth(code=code, state=state)
    except Exception:
        return RedirectResponse(f"{site}/connections?oauth=error", status_code=302)
    connector = str(result.get("connectorId") or "")
    return RedirectResponse(f"{site}/connections?oauth=ok&connector={connector}", status_code=302)


def _shop_account(connector_id: str, labels: list[str], status: str = "connected") -> dict[str, Any]:
    shown = labels[0] if len(labels) == 1 else f"{labels[0]} and {len(labels) - 1} more"
    return {
        "connectorId": connector_id,
        "accountLabel": shown,
        "accountLabels": labels,
        "status": status,
        "access": "shop",
        "scopes": [],
    }


def _apply_shop_row(row: dict[str, Any], labels: list[str], *, needs_reauth: bool = False) -> None:
    if not labels:
        row["status"] = "managed_in_shop"
        row.pop("account", None)
        return
    status = "error" if needs_reauth else "connected"
    row["status"] = status
    row["account"] = _shop_account(row["id"], labels, status)
    if needs_reauth:
        row["account"]["lastError"] = "Reauthorization is required in Social business."


def _overlay_shop_accounts(payload: dict[str, Any], org: Organization, db: Session) -> None:
    """Report shop-owned connections. Tokens stay in the shop tables and are never returned."""
    from .shop.channels.marketplace.models import ShopMpAccount
    from .shop.channels.tiktok_shop.models import CONNECTED, REAUTH_REQUIRED, TikTokConnection
    from .shop.models import Shop, ShopChannelAccount, ShopPage
    from .shop.shipping.models import ShopShippingConnection

    shop_ids = [row.id for row in db.query(Shop).filter(Shop.org_id == org.id).all()]
    pages: list[Any] = []
    channels: list[Any] = []
    markets: list[Any] = []
    tiktok: list[Any] = []
    carriers: list[Any] = []
    if shop_ids:
        pages = db.query(ShopPage).filter(ShopPage.shop_id.in_(shop_ids), ShopPage.status == "connected").all()
        channels = db.query(ShopChannelAccount).filter(ShopChannelAccount.shop_id.in_(shop_ids)).all()
        markets = db.query(ShopMpAccount).filter(ShopMpAccount.shop_id.in_(shop_ids)).all()
        tiktok = db.query(TikTokConnection).filter(TikTokConnection.shop_id.in_(shop_ids)).all()
        carriers = db.query(ShopShippingConnection).filter(ShopShippingConnection.shop_id.in_(shop_ids)).all()

    page_labels = [page.name or page.page_id for page in pages]
    by_id = {row["id"]: row for row in payload["connectors"]}

    def channel_labels(name: str) -> tuple[list[str], bool]:
        rows = [item for item in channels if item.channel == name and item.status in {"connected", "needs_reauth"}]
        labels = [item.name or item.external_id for item in rows if item.status == "connected"]
        reauth = [item for item in rows if item.status == "needs_reauth"]
        if labels:
            return labels, False
        if reauth:
            return [item.name or item.external_id for item in reauth], True
        return [], False

    if "meta" in by_id:
        _apply_shop_row(by_id["meta"], page_labels)
    if "messenger" in by_id:
        _apply_shop_row(by_id["messenger"], page_labels)
    for connector_id, channel in (("instagram", "instagram"), ("threads", "threads"), ("zalo", "zalo")):
        if connector_id in by_id:
            labels, reauth = channel_labels(channel)
            _apply_shop_row(by_id[connector_id], labels, needs_reauth=reauth)
    for connector_id in ("shopee", "lazada"):
        if connector_id not in by_id:
            continue
        live = [item for item in markets if item.channel == connector_id and item.status == "connected"]
        stale = [item for item in markets if item.channel == connector_id and item.status == "reauth_required"]
        if live:
            _apply_shop_row(by_id[connector_id], [item.name or item.external_shop_id for item in live])
        elif stale:
            _apply_shop_row(by_id[connector_id], [item.name or item.external_shop_id for item in stale], needs_reauth=True)
        else:
            _apply_shop_row(by_id[connector_id], [])
    if "tiktok_shop" in by_id:
        live = [item for item in tiktok if item.status == CONNECTED]
        stale = [item for item in tiktok if item.status == REAUTH_REQUIRED]
        if live:
            _apply_shop_row(by_id["tiktok_shop"], [item.shop_name or item.tiktok_shop_id for item in live])
        elif stale:
            _apply_shop_row(by_id["tiktok_shop"], [item.shop_name or item.tiktok_shop_id for item in stale], needs_reauth=True)
        else:
            _apply_shop_row(by_id["tiktok_shop"], [])
    for connector_id in ("ghn", "ghtk"):
        if connector_id not in by_id:
            continue
        live = [item for item in carriers if item.provider == connector_id and item.status == "connected"]
        broken = [item for item in carriers if item.provider == connector_id and item.status == "error"]
        if live:
            _apply_shop_row(by_id[connector_id], [item.shop_ref or connector_id.upper() for item in live])
        elif broken:
            _apply_shop_row(by_id[connector_id], [item.shop_ref or connector_id.upper() for item in broken], needs_reauth=True)
        else:
            _apply_shop_row(by_id[connector_id], [])


@router.get("/v1/connect/catalog")
def connect_catalog(
    request: Request,
    org: Organization = Depends(get_org_from_api_key),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    payload = connection_catalog(_workspace(org))
    _overlay_shop_accounts(payload, org, db)
    payload["mcpServers"] = list_servers(_workspace(org))
    payload["webhook"] = ensure_hook(_workspace(org))
    payload["callbackUrl"] = _callback_url(request)
    payload["googleCallbackUrl"] = google_connect_redirect(request)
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


@router.post("/v1/connect/oauth-app")
def connect_oauth_app(
    body: dict[str, Any],
    org: Organization = Depends(get_org_from_api_key),
) -> dict[str, Any]:
    from uap.universal_connect.oauth_apps import save_oauth_app

    try:
        saved = save_oauth_app(
            _workspace(org),
            provider=str(body.get("provider") or ""),
            client_id=str(body.get("clientId") or ""),
            client_secret=str(body.get("clientSecret") or ""),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, **saved}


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
    redirect = google_connect_redirect(request) if spec.get("provider") == "google" else _callback_url(request)
    try:
        result = begin_oauth(
            _workspace(org),
            connector_id,
            access=access,
            redirect=redirect,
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
    spec = CONNECTORS.get(connector_id)
    if spec is None or not spec.get("implemented") or spec.get("authType") == "shop":
        raise HTTPException(status_code=409, detail="connector cannot be tested")
    return test_connection(_workspace(org), connector_id)


@router.post("/v1/connect/{connector_id}/disconnect")
def connect_disconnect(connector_id: str, org: Organization = Depends(get_org_from_api_key)) -> dict[str, Any]:
    spec = CONNECTORS.get(connector_id)
    if spec is None:
        raise HTTPException(status_code=404, detail="connector not found")
    if not spec.get("implemented") or spec.get("authType") == "shop":
        raise HTTPException(status_code=409, detail="Disconnect this account in Social business, or it is not connected here.")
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


@router.post("/v1/connect/mcp/{server_id}/accept")
def connect_mcp_accept(
    server_id: str, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)
) -> dict[str, Any]:
    """Use changed tools again, after the owner read what they now say."""
    from .agent_os_api import _require

    _org, workspace, _principal = _require(request, org, db, "policy.write")
    try:
        return {"ok": True, "server": accept_tools(workspace, server_id)}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="MCP server is not connected") from exc


@router.post("/v1/connect/mcp/{server_id}/auto-run")
def connect_mcp_auto_run(
    server_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Choose whether one reading tool runs without asking."""
    from .agent_os_api import _require

    _org, workspace, _principal = _require(request, org, db, "policy.write")
    try:
        return {"ok": True, "server": set_auto_run(workspace, server_id, str(body.get("tool") or ""), body.get("on") is True)}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="MCP tool is not connected") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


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
