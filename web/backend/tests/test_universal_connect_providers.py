"""Additional providers verify a real HTTP call before a connection is stored."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from app.tenants import tenant_workspace
from uap.universal_connect.grants import agent_allows, save_grants


class ProviderStandIn(BaseHTTPRequestHandler):
    def log_message(self, *_args) -> None:
        return

    def _read(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length else b""

    def _json(self, status: int, payload: dict | list) -> None:
        raw = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self) -> None:  # noqa: N802
        self._read()
        if self.path == "/slack/token":
            self._json(200, {"ok": True, "access_token": "slack-token", "scope": "channels:read,channels:history,users:read"})
            return
        if self.path == "/api/auth.test":
            if self.headers.get("Authorization") != "Bearer slack-token":
                self._json(200, {"ok": False, "error": "invalid_auth"})
                return
            self._json(200, {"ok": True, "user": "owner", "user_id": "U1", "team": "NARNA"})
            return
        self._json(404, {"error": "missing"})

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/api/conversations.list":
            self._json(200, {"ok": True, "channels": [{"id": "C1", "name": "sales"}]})
            return
        if path == "/admin/api/2024-10/shop.json":
            if self.headers.get("X-Shopify-Access-Token") != "shopify-token":
                self._json(401, {"errors": "bad token"})
                return
            self._json(200, {"shop": {"id": 9, "name": "Huyen Co"}})
            return
        if path == "/admin/api/2024-10/products.json":
            self._json(200, {"products": [{"id": 1, "title": "Tra"}]})
            return
        if path == "/1/members/me":
            self._json(200, {"id": "trello-user", "fullName": "Owner"})
            return
        if path == "/1/members/me/boards":
            self._json(200, [{"id": "b1", "name": "Launch"}])
            return
        self._json(404, {"error": path})


def _serve():
    server = ThreadingHTTPServer(("127.0.0.1", 0), ProviderStandIn)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_slack_oauth_and_shopify_token(client, owner, other_owner, monkeypatch):
    server = _serve()
    try:
        host = f"http://127.0.0.1:{server.server_address[1]}"
        monkeypatch.setenv("NARNA_CONNECT_HTTP_ORIGIN", host)
        monkeypatch.setenv("NARNA_SLACK_CLIENT_ID", "slack-id")
        monkeypatch.setenv("NARNA_SLACK_CLIENT_SECRET", "slack-secret")
        monkeypatch.setenv("NARNA_CONNECT_REDIRECT", "http://testserver/v1/connect/oauth/callback")
        started = client.post("/v1/connect/slack/authorize", headers=owner["headers"], json={"access": "read"})
        assert started.status_code == 200
        state = parse_qs(urlparse(started.json()["authorizeUrl"]).query)["state"][0]
        done = client.get(f"/v1/connect/oauth/callback?code=abc&state={state}", follow_redirects=False)
        assert done.status_code == 200
        channels = client.post("/v1/connect/actions/slack.channels", headers=owner["headers"], json={"limit": 5}).json()
        assert channels["ok"] is True
        assert channels["channels"][0]["name"] == "sales"
        other = client.get("/v1/connect/catalog", headers=other_owner["headers"]).json()
        slack = next(row for row in other["connectors"] if row["id"] == "slack")
        assert slack["status"] != "connected"

        rejected = client.post(
            "/v1/connect/shopify/credentials",
            headers=owner["headers"],
            json={"shop": "demo.myshopify.com", "token": "wrong"},
        )
        assert rejected.status_code == 409
        catalog = client.get("/v1/connect/catalog", headers=owner["headers"]).json()
        shopify = next(row for row in catalog["connectors"] if row["id"] == "shopify")
        assert shopify["status"] != "connected"

        accepted = client.post(
            "/v1/connect/shopify/credentials",
            headers=owner["headers"],
            json={"shop": "demo.myshopify.com", "token": "shopify-token"},
        )
        assert accepted.status_code == 200
        assert accepted.json()["account"]["accountLabel"] == "Huyen Co"
        products = client.post("/v1/connect/actions/shopify.products", headers=owner["headers"], json={"limit": 5}).json()
        assert products["ok"] is True
        assert products["products"][0]["title"] == "Tra"
        stored = (tenant_workspace(owner["org_id"]) / ".uap" / "connect" / "accounts.json").read_text()
        assert "shopify-token" not in stored
        assert "slack-token" not in stored
    finally:
        server.shutdown()


def test_agent_grant_blocks_connector(owner):
    workspace = tenant_workspace(owner["org_id"])
    save_grants(workspace, {"agent-sales": ["slack"]})
    assert agent_allows(workspace, "agent-sales", "slack_channels") is True
    assert agent_allows(workspace, "agent-sales", "gmail_search") is False
    assert agent_allows(workspace, None, "gmail_search") is True


def test_docs_search_and_write_levels(client, owner, monkeypatch):
    from tests.test_universal_connect import _configure, _serve
    from uap.action_policy import ActionPolicy

    server = _serve()
    try:
        _configure(monkeypatch, server)
        started = client.post("/v1/connect/docs/authorize", headers=owner["headers"], json={"access": "read"})
        state = parse_qs(urlparse(started.json()["authorizeUrl"]).query)["state"][0]
        assert client.get(f"/v1/connect/oauth/callback?code=abc&state={state}", follow_redirects=False).status_code == 200
        found = client.post("/v1/connect/actions/docs.search", headers=owner["headers"], json={"query": "Ke", "limit": 5}).json()
        assert found["ok"] is True
        assert found["files"][0]["name"] == "Ke hoach"
        text = client.post("/v1/connect/actions/docs.read", headers=owner["headers"], json={"document_id": "doc-1"}).json()
        assert text["ok"] is True
        assert "Noi dung" in text["document"]["text"]
        policy = ActionPolicy(tenant_workspace(owner["org_id"]))
        assert policy.level_for("slack_send") == 3
        assert policy.level_for("outlook_send") == 3
        assert policy.level_for("hubspot_update") == 3
        assert policy.level_for("slack_channels") == 2
    finally:
        server.shutdown()


def test_mcp_and_webhook_require_a_live_check(client, owner, other_owner):
    class McpStandIn(ProviderStandIn):
        def do_POST(self) -> None:  # noqa: N802
            body = json.loads(self._read() or b"{}")
            method = body.get("method")
            if method == "initialize":
                self._json(200, {"jsonrpc": "2.0", "id": body.get("id"), "result": {"protocolVersion": "2024-11-05", "serverInfo": {"name": "Stand-in"}}})
                return
            if method == "notifications/initialized":
                self._json(200, {})
                return
            if method == "tools/list":
                self._json(200, {"jsonrpc": "2.0", "id": body.get("id"), "result": {"tools": [{"name": "lookup", "description": "Look up", "annotations": {"readOnlyHint": True}}]}})
                return
            if method == "tools/call":
                self._json(200, {"jsonrpc": "2.0", "id": body.get("id"), "result": {"content": [{"type": "text", "text": "found"}]}})
                return
            self._json(404, {"error": "missing"})

    server = ThreadingHTTPServer(("127.0.0.1", 0), McpStandIn)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        host = f"http://127.0.0.1:{server.server_address[1]}"
        import os
        os.environ["NARNA_CONNECT_HTTP_ORIGIN"] = host
        rejected = client.post("/v1/connect/mcp", headers=owner["headers"], json={"name": "Bad", "url": "https://127.0.0.1/mcp"})
        assert rejected.status_code == 400
        added = client.post("/v1/connect/mcp", headers=owner["headers"], json={"name": "Lookup", "url": f"{host}/mcp", "token": "mcp-secret"})
        assert added.status_code == 200
        assert added.json()["server"]["tools"][0]["name"] == "lookup"
        assert "mcp-secret" not in json.dumps(added.json())
        stored = (tenant_workspace(owner["org_id"]) / ".uap" / "connect" / "mcp-servers.json").read_text()
        assert "mcp-secret" not in stored
        other = client.get("/v1/connect/catalog", headers=other_owner["headers"]).json()
        assert other["mcpServers"] == []
        from uap.agent_tools import AgentToolbelt
        belt = AgentToolbelt(workspace=tenant_workspace(owner["org_id"]))
        names = [spec["name"] for spec in belt.specs() if spec["name"].startswith("mcp_")]
        assert names
        called = belt.call(names[0], {"q": "sku"})
        assert called["ok"] is True

        hook = client.post("/v1/connect/webhook", headers=owner["headers"]).json()
        denied = client.post(hook["path"], json={"type": "mail"}, headers={"X-Narna-Hook-Secret": "wrong"})
        assert denied.status_code == 401
        accepted = client.post(hook["path"], json={"type": "mail"}, headers={"X-Narna-Hook-Secret": hook["secret"]})
        assert accepted.status_code == 200
        activity = client.get("/v1/connect/activity", headers=owner["headers"]).json()["events"]
        assert any(row["event"] == "webhook.received" for row in activity)
        assert hook["secret"] not in json.dumps(activity)
    finally:
        os.environ.pop("NARNA_CONNECT_HTTP_ORIGIN", None)
        server.shutdown()


def test_private_store_url_is_rejected(client, owner):
    response = client.post(
        "/v1/connect/woocommerce/credentials",
        headers=owner["headers"],
        json={"storeUrl": "https://127.0.0.1", "consumerKey": "ck", "consumerSecret": "cs"},
    )
    assert response.status_code == 400
    catalog = client.get("/v1/connect/catalog", headers=owner["headers"]).json()
    woo = next(row for row in catalog["connectors"] if row["id"] == "woocommerce")
    assert woo["status"] != "connected"
