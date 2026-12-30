"""Universal Connect uses real HTTP against a local Google stand-in. No live Google account."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from app.tenants import tenant_workspace
from uap.universal_connect.runtime import execute_action
from uap.agent_tools import AgentToolbelt


class GoogleStandIn(BaseHTTPRequestHandler):
    sent: list[dict] = []

    def log_message(self, *_args) -> None:
        return

    def _read(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length else b""

    def _json(self, status: int, payload: dict) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _text(self, status: int, payload: str) -> None:
        raw = payload.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self) -> None:  # noqa: N802
        body = self._read().decode("utf-8")
        if self.path == "/token":
            form = parse_qs(body)
            if form.get("grant_type") == ["authorization_code"] and not form.get("code_verifier"):
                self._json(400, {"error": "missing verifier"})
                return
            self._json(
                200,
                {
                    "access_token": "access-live-token",
                    "refresh_token": "refresh-live-token",
                    "expires_in": 3600,
                    "scope": "openid email https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/drive.readonly https://www.googleapis.com/auth/calendar.readonly https://www.googleapis.com/auth/gmail.send https://www.googleapis.com/auth/documents.readonly https://www.googleapis.com/auth/spreadsheets.readonly",
                },
            )
            return
        if self.path == "/revoke":
            self._json(200, {})
            return
        if self.path.endswith("/messages/send"):
            if self.headers.get("Authorization") != "Bearer access-live-token":
                self._json(401, {"error": {"message": "bad token"}})
                return
            GoogleStandIn.sent.append(json.loads(body or "{}"))
            self._json(200, {"id": "msg-sent", "threadId": "thr-sent"})
            return
        if self.path.endswith("/events"):
            self._json(200, {"id": "evt-1", "htmlLink": "https://calendar.google.com/event?eid=evt-1"})
            return
        self._json(404, {"error": "missing"})

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if self.headers.get("Authorization") != "Bearer access-live-token" and parsed.path != "/o/oauth2/v2/auth":
            self._json(401, {"error": {"message": "bad token"}})
            return
        if parsed.path == "/oauth2/v2/userinfo":
            self._json(200, {"id": "google-user-1", "email": "owner@example.com"})
            return
        if parsed.path == "/gmail/v1/users/me/messages":
            self._json(200, {"messages": [{"id": "msg-1"}]})
            return
        if parsed.path == "/gmail/v1/users/me/messages/msg-1":
            self._json(
                200,
                {
                    "id": "msg-1",
                    "threadId": "thr-1",
                    "snippet": "Please review the quote",
                    "payload": {
                        "mimeType": "text/plain",
                        "headers": [
                            {"name": "From", "value": "buyer@example.com"},
                            {"name": "Subject", "value": "Quote"},
                            {"name": "Date", "value": "Sun, 20 Dec 2026 10:00:00 +0000"},
                        ],
                        "body": {"data": "UGxlYXNlIHJldmlldyB0aGUgcXVvdGU"},
                    },
                },
            )
            return
        if parsed.path == "/drive/v3/files":
            query = parse_qs(parsed.query).get("q", [""])[0]
            if "spreadsheet" in query:
                self._json(200, {"files": [{"id": "sheet-1", "name": "Doanh thu"}]})
                return
            if "document" in query:
                self._json(200, {"files": [{"id": "doc-1", "name": "Ke hoach"}]})
                return
            self._json(200, {"files": [{"id": "file-1", "name": "Bao cao", "mimeType": "text/plain", "modifiedTime": "2026-12-20T00:00:00Z"}]})
            return
        if parsed.path == "/v1/documents/doc-1":
            self._json(200, {"title": "Ke hoach", "body": {"content": [{"paragraph": {"elements": [{"textRun": {"content": "Noi dung tai lieu"}}]}}]}})
            return
        if parsed.path.startswith("/v4/spreadsheets/sheet-1/values/"):
            self._json(200, {"values": [["Thang", "Doanh thu"], ["12", "10"]]})
            return
        if parsed.path == "/drive/v3/files/file-1" and "alt=media" in (parsed.query or ""):
            self._text(200, "Doanh thu thang 12")
            return
        if parsed.path == "/drive/v3/files/file-1":
            self._json(200, {"id": "file-1", "name": "Bao cao", "mimeType": "text/plain", "webViewLink": "https://drive.google.com/file-1"})
            return
        if parsed.path == "/calendar/v3/calendars/primary/events":
            self._json(
                200,
                {
                    "items": [
                        {
                            "id": "evt-0",
                            "summary": "Hop sang",
                            "start": {"dateTime": "2026-12-21T02:00:00Z"},
                            "end": {"dateTime": "2026-12-21T03:00:00Z"},
                        }
                    ]
                },
            )
            return
        self._json(404, {"error": {"message": parsed.path}})


def _serve():
    server = ThreadingHTTPServer(("127.0.0.1", 0), GoogleStandIn)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def _configure(monkeypatch, server) -> None:
    host = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setenv("NARNA_GOOGLE_CLIENT_ID", "client-id")
    monkeypatch.setenv("NARNA_GOOGLE_CLIENT_SECRET", "client-secret")
    monkeypatch.setenv("NARNA_CONNECT_GOOGLE_ORIGIN", host)
    monkeypatch.setenv("NARNA_CONNECT_REDIRECT", "http://testserver/v1/connect/oauth/callback")
    monkeypatch.delenv("NARNA_APP_ORIGIN", raising=False)


def test_catalog_requires_key_and_does_not_fake_connection(client, owner, monkeypatch):
    monkeypatch.delenv("NARNA_GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GMAIL_CLIENT_ID", raising=False)
    assert client.get("/v1/connect/catalog").status_code == 401
    catalog = client.get("/v1/connect/catalog", headers=owner["headers"]).json()
    gmail = next(row for row in catalog["connectors"] if row["id"] == "gmail")
    slack = next(row for row in catalog["connectors"] if row["id"] == "slack")
    outlook = next(row for row in catalog["connectors"] if row["id"] == "outlook")
    docs = next(row for row in catalog["connectors"] if row["id"] == "docs")
    assert gmail["status"] == "needs_operator_credentials"
    assert docs["status"] == "needs_operator_credentials"
    # Slack opens with a token the person made, also before NARNA has a Slack app of its own.
    assert slack["status"] == "disconnected"
    assert slack["signIn"] is False
    assert outlook["status"] == "needs_operator_credentials"
    assert slack["implemented"] is True
    assert catalog["accounts"] == []
    blocked = client.post("/v1/connect/gmail/authorize", headers=owner["headers"], json={"access": "read"})
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["ok"] is False
    assert "NARNA_GOOGLE_CLIENT_ID" in blocked.json()["detail"]["missing"]


def test_google_connect_uses_registered_signin_callback(client, owner, monkeypatch):
    server = _serve()
    try:
        _configure(monkeypatch, server)
        monkeypatch.delenv("NARNA_CONNECT_REDIRECT", raising=False)
        monkeypatch.delenv("UAP_OAUTH_REDIRECT", raising=False)
        monkeypatch.delenv("NARNA_AUTH_OAUTH_REDIRECT", raising=False)
        monkeypatch.setenv("UAP_SITE_URL", "https://narna.org")
        started = client.post("/v1/connect/gmail/authorize", headers=owner["headers"], json={"access": "read"})
        assert started.status_code == 200
        query = parse_qs(urlparse(started.json()["authorizeUrl"]).query)
        assert query["redirect_uri"] == ["http://testserver/v1/auth/oauth/google/callback"]
        catalog = client.get("/v1/connect/catalog", headers=owner["headers"]).json()
        assert catalog["googleCallbackUrl"] == "http://testserver/v1/auth/oauth/google/callback"
        assert catalog["callbackUrl"].endswith("/v1/connect/oauth/callback")
        state = query["state"][0]
        done = client.get(
            f"/v1/auth/oauth/google/callback?code=abc&state={state}",
            follow_redirects=False,
        )
        assert done.status_code == 302
        assert done.headers["location"] == "https://narna.org/connections?oauth=ok&connector=gmail"
        catalog = client.get("/v1/connect/catalog", headers=owner["headers"]).json()
        gmail = next(row for row in catalog["connectors"] if row["id"] == "gmail")
        assert gmail["status"] == "connected"
        again = client.get(
            f"/v1/auth/oauth/google/callback?code=abc&state={state}",
            follow_redirects=False,
        )
        assert again.status_code == 302
        assert "oauth=error" in again.headers["location"]
    finally:
        server.shutdown()


def test_google_connect_read_and_tenant_isolation(client, owner, other_owner, monkeypatch):
    server = _serve()
    try:
        _configure(monkeypatch, server)
        started = client.post("/v1/connect/gmail/authorize", headers=owner["headers"], json={"access": "read"})
        assert started.status_code == 200
        url = started.json()["authorizeUrl"]
        query = parse_qs(urlparse(url).query)
        assert query["code_challenge_method"] == ["S256"]
        assert query["access_type"] == ["offline"]
        state = query["state"][0]
        forged = client.get("/v1/connect/oauth/callback?code=abc&state=forged", follow_redirects=False)
        assert forged.status_code == 400
        done = client.get(f"/v1/connect/oauth/callback?code=abc&state={state}", follow_redirects=False)
        assert done.status_code == 200
        again = client.get(f"/v1/connect/oauth/callback?code=abc&state={state}", follow_redirects=False)
        assert again.status_code == 400

        catalog = client.get("/v1/connect/catalog", headers=owner["headers"]).json()
        gmail = next(row for row in catalog["connectors"] if row["id"] == "gmail")
        assert gmail["status"] == "connected"
        assert gmail["account"]["accountLabel"] == "owner@example.com"
        assert "access-live-token" not in json.dumps(catalog)
        assert "refresh-live-token" not in json.dumps(catalog)

        other = client.get("/v1/connect/catalog", headers=other_owner["headers"]).json()
        assert other["accounts"] == []

        workspace = tenant_workspace(owner["org_id"])
        stored = (workspace / ".uap" / "connect" / "accounts.json").read_text(encoding="utf-8")
        assert "access-live-token" not in stored
        assert "refresh-live-token" not in stored

        search = client.post(
            "/v1/connect/actions/gmail.search",
            headers=owner["headers"],
            json={"query": "quote", "limit": 5},
        ).json()
        assert search["ok"] is True
        assert search["messages"][0]["subject"] == "Quote"
        assert search["accountLabel"] == "owner@example.com"

        drive_state = parse_qs(
            urlparse(client.post("/v1/connect/drive/authorize", headers=owner["headers"], json={"access": "read"}).json()["authorizeUrl"]).query
        )["state"][0]
        assert client.get(f"/v1/connect/oauth/callback?code=abc&state={drive_state}", follow_redirects=False).status_code == 200
        drive = client.post("/v1/connect/actions/drive.read", headers=owner["headers"], json={"file_id": "file-1"}).json()
        assert drive["ok"] is True
        assert "Doanh thu" in drive["file"]["text"]

        cal_state = parse_qs(
            urlparse(client.post("/v1/connect/calendar/authorize", headers=owner["headers"], json={"access": "read"}).json()["authorizeUrl"]).query
        )["state"][0]
        assert client.get(f"/v1/connect/oauth/callback?code=abc&state={cal_state}", follow_redirects=False).status_code == 200
        events = client.post("/v1/connect/actions/calendar.list", headers=owner["headers"], json={"limit": 5}).json()
        assert events["ok"] is True
        assert events["events"][0]["summary"] == "Hop sang"

        denied = client.post(
            "/v1/connect/actions/gmail.send",
            headers=owner["headers"],
            json={"to": "buyer@example.com", "subject": "Hi", "body": "Hello"},
        ).json()
        assert denied["ok"] is False
        assert denied["code"] in {"approval_required", "insufficient_scope"}
        assert GoogleStandIn.sent == []

        tested = client.post("/v1/connect/gmail/test", headers=owner["headers"]).json()
        assert tested["ok"] is True
        activity = client.get("/v1/connect/activity", headers=owner["headers"]).json()["events"]
        assert any(row["event"] == "oauth.connected" for row in activity)
        assert any(row["event"] == "action.completed" for row in activity)

        removed = client.post("/v1/connect/gmail/disconnect", headers=owner["headers"]).json()
        assert removed["ok"] is True
        assert removed["providerRevoked"] is True
        after = client.post("/v1/connect/actions/gmail.search", headers=owner["headers"], json={"query": "quote"}).json()
        assert after["code"] == "not_connected"
    finally:
        server.shutdown()


def test_agent_tool_reports_missing_connection(owner):
    workspace = tenant_workspace(owner["org_id"])
    belt = AgentToolbelt(workspace=workspace)
    names = {spec["name"] for spec in belt.specs()}
    assert "gmail_search" in names
    result = belt.call("gmail_search", {"query": "today", "limit": 3})
    assert result["ok"] is False
    assert result["code"] == "not_connected"
    assert result["connectPath"] == "/connections"


def test_write_action_runs_only_when_approved(client, owner, monkeypatch):
    server = _serve()
    GoogleStandIn.sent = []
    try:
        _configure(monkeypatch, server)
        started = client.post("/v1/connect/gmail/authorize", headers=owner["headers"], json={"access": "read_write"})
        state = parse_qs(urlparse(started.json()["authorizeUrl"]).query)["state"][0]
        assert client.get(f"/v1/connect/oauth/callback?code=abc&state={state}", follow_redirects=False).status_code == 200
        workspace = tenant_workspace(owner["org_id"])
        held = execute_action(workspace, "gmail.send", {"to": "buyer@example.com", "subject": "Hi", "body": "Hello"})
        assert held["code"] == "approval_required"
        sent = execute_action(
            workspace,
            "gmail.send",
            {"to": "buyer@example.com", "subject": "Hi", "body": "Hello"},
            approved=True,
        )
        assert sent["ok"] is True
        assert sent["messageId"] == "msg-sent"
        assert GoogleStandIn.sent
    finally:
        server.shutdown()
        GoogleStandIn.sent = []


def test_catalog_lists_external_apps_without_faking_them(client, owner, other_owner, monkeypatch):
    monkeypatch.delenv("NARNA_GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GMAIL_CLIENT_ID", raising=False)
    catalog = client.get("/v1/connect/catalog", headers=owner["headers"]).json()
    by_id = {row["id"]: row for row in catalog["connectors"]}
    for connector_id in (
        "gmail", "drive", "instagram", "messenger", "threads", "zalo", "shopee", "lazada",
        "tiktok_shop", "ghn", "ghtk", "whatsapp", "linkedin", "x", "stripe", "dhl", "fedex",
        "google_contacts", "pipedrive", "discord", "ga4",
    ):
        assert connector_id in by_id
    assert by_id["gmail"]["status"] == "needs_operator_credentials"
    assert by_id["instagram"]["status"] == "managed_in_shop"
    assert by_id["instagram"]["implemented"] is True
    assert by_id["linkedin"]["implemented"] is False
    assert by_id["linkedin"]["status"] == "not_available"
    assert by_id["linkedin"]["actions"] == []
    assert by_id["stripe"]["implemented"] is True
    assert by_id["stripe"]["status"] == "disconnected"
    assert by_id["telegram"]["implemented"] is True
    assert by_id["discord"]["implemented"] is True
    assert "accessToken" not in json.dumps(catalog)
    assert catalog["callbackUrl"].endswith("/v1/connect/oauth/callback")
    blocked = client.post("/v1/connect/linkedin/authorize", headers=owner["headers"], json={"access": "read"})
    assert blocked.status_code == 409
    missing = client.post("/v1/connect/telegram/credentials", headers=owner["headers"], json={})
    assert missing.status_code == 400
    tested = client.post("/v1/connect/instagram/test", headers=owner["headers"])
    assert tested.status_code == 409
    other = client.get("/v1/connect/catalog", headers=other_owner["headers"]).json()
    assert other["accounts"] == []
    tools = client.get("/v1/connect/tools", headers=owner["headers"]).json()["tools"]
    assert all(row["connectorId"] != "linkedin" for row in tools)
    assert any(row["connectorId"] == "gmail" for row in tools)
