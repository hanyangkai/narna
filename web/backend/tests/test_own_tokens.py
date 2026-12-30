"""Apps connect with a token the person made, and the business reports read as Google sends them."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

import pytest

from app.tenants import tenant_workspace
from uap.universal_connect.manifests import CONNECTORS
from uap.universal_connect.oauth import revoke_connection
from uap.universal_connect.runtime import execute_action, test_connection as check_connection
from uap.universal_connect.vault import ConnectVault

FORM = "1FAIpQLSc_abcdefgh"
REPLIES = {
    ("POST", "/api/auth.test"): {"ok": True, "user": "narna", "user_id": "U1"},
    ("POST", "/api/chat.postMessage"): {"ok": True, "ts": "1"},
    ("GET", "/v1/users/me"): {"id": "n1", "name": "NARNA"},
    ("POST", "/graphql"): {"data": {"viewer": {"id": "l1", "email": "lan@example.com"}}},
    ("GET", "/api/1.0/users/me"): {"data": {"gid": "a1", "name": "Lan"}},
    ("GET", "/crm/v3/objects/contacts"): {"results": []},
    ("GET", "/account-info/v3/details"): {"portalId": 77},
    ("GET", "/v27.0/111"): {"id": "111", "display_phone_number": "+84 91", "verified_name": "Công ty A"},
    ("GET", "/v27.0/222/message_templates"): {
        "data": [{"name": "nhac_hen", "language": "vi", "components": [{"type": "BODY", "text": "Chào {{1}}"}]}]
    },
    ("POST", "/v27.0/111/messages"): {"messages": [{"id": "wamid.1"}]},
    ("GET", "/v1beta/accountSummaries"): {
        "accountSummaries": [{"displayName": "Cty", "propertySummaries": [{"property": "properties/9", "displayName": "Web"}]}]
    },
    ("POST", "/v1beta/properties/9:runReport"): {
        "rows": [{"dimensionValues": [{"value": "Organic Search"}], "metricValues": [{"value": v} for v in "12345"]}],
        "totals": [{"metricValues": [{"value": v} for v in "56789"]}], "rowCount": 1, "metadata": {"currencyCode": "VND"},
    },
    ("POST", "/webmasters/v3/sites/sc-domain:narna.org/searchAnalytics/query"): {
        "rows": [{"keys": ["nhân viên ai"], "clicks": 3, "impressions": 100, "ctr": 0.03, "position": 7.26}]
    },
    ("GET", f"/v1/forms/{FORM}"): {
        "info": {"title": "Đăng ký tư vấn"},
        "items": [
            {"title": "Họ tên", "questionItem": {"question": {"questionId": "q1"}}},
            {"title": "Đánh giá", "questionGroupItem": {"questions": [{"questionId": "q2", "rowQuestion": {"title": "Giá"}}]}},
        ],
    },
    ("GET", f"/v1/forms/{FORM}/responses"): {
        "responses": [
            {"lastSubmittedTime": "2026-12-01", "answers": {"q1": {"textAnswers": {"answers": [{"value": "An"}]}}}},
            {"lastSubmittedTime": "2026-12-02", "answers": {"q2": {"textAnswers": {"answers": [{"value": "Tốt"}]}}}},
        ]
    },
    ("GET", "/v1/people:searchContacts"): {
        "results": [{"person": {"names": [{"displayName": "An"}], "phoneNumbers": [{"value": "0912"}]}}]
    },
    ("POST", "/v1/people:createContact"): {"resourceName": "people/c1"},
}


@pytest.fixture()
def provider(monkeypatch):
    calls: list[dict] = []

    class StandIn(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            return

        def _answer(self) -> None:
            path = unquote(urlparse(self.path).path)
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8")
            calls.append({"path": path, "auth": self.headers.get("Authorization"), "body": json.loads(raw) if raw.startswith("{") else None})
            reply = REPLIES.get((self.command, path))
            if self.headers.get("Authorization") in {"Bearer bad", "bad"}:
                reply = None
            data = json.dumps(reply if reply is not None else {"error": "missing"}).encode()
            self.send_response(200 if reply is not None else 401)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = _answer  # noqa: N815

    server = ThreadingHTTPServer(("127.0.0.1", 0), StandIn)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setenv("NARNA_CONNECT_HTTP_ORIGIN", origin)
    monkeypatch.setenv("NARNA_CONNECT_GOOGLE_ORIGIN", origin)
    yield calls
    server.shutdown()


@pytest.mark.parametrize(
    ("app", "token", "sent"),
    [
        ("slack", "xoxb-1", "Bearer xoxb-1"),
        ("notion", "ntn_1", "Bearer ntn_1"),
        ("linear", "lin_api_1", "lin_api_1"),
        ("asana", "1/2:3", "Bearer 1/2:3"),
        ("hubspot", "pat-na1-1", "Bearer pat-na1-1"),
    ],
)
def test_an_app_opens_with_the_persons_own_token(client, owner, provider, app, token, sent):
    row = next(r for r in client.get("/v1/connect/catalog", headers=owner["headers"]).json()["connectors"] if r["id"] == app)
    assert (row["status"], row["ownToken"], row["signIn"]) == ("disconnected", True, False)
    url = f"/v1/connect/{app}/credentials"
    assert client.post(url, headers=owner["headers"], json={"token": "bad"}).status_code == 409
    provider.clear()
    assert client.post(url, headers=owner["headers"], json={"token": token}).json()["ok"] is True
    assert provider[0]["auth"] == sent
    workspace = tenant_workspace(owner["org_id"])
    assert check_connection(workspace, app)["ok"] is True
    # The token belongs to the person, so disconnecting must not switch it off in the app.
    provider.clear()
    assert revoke_connection(workspace, app)["removed"] is True
    assert provider == []


def test_the_sign_in_page_comes_back_when_the_operator_opens_it(client, owner, monkeypatch):
    monkeypatch.setenv("NARNA_SLACK_CLIENT_ID", "id")
    monkeypatch.setenv("NARNA_SLACK_CLIENT_SECRET", "secret")
    rows = {row["id"]: row for row in client.get("/v1/connect/catalog", headers=owner["headers"]).json()["connectors"]}
    assert rows["slack"]["signIn"] is True and rows["notion"]["signIn"] is False
    assert client.post("/v1/connect/gmail/credentials", headers=owner["headers"], json={"token": "x"}).status_code == 400


def test_whatsapp_sends_a_template_or_text(client, owner, provider):
    url = "/v1/connect/whatsapp/credentials"
    assert client.post(url, headers=owner["headers"], json={"token": "t"}).status_code == 400
    keys = {"token": "t", "phoneNumberId": "111", "businessAccountId": "222"}
    assert client.post(url, headers=owner["headers"], json=keys).json()["account"]["accountLabel"] == "Công ty A +84 91"
    workspace = tenant_workspace(owner["org_id"])
    assert execute_action(workspace, "whatsapp.templates", {})["templates"][0]["text"] == "Chào {{1}}"
    message = {"to": "+84 912 345 678", "template": "nhac_hen", "values": ["An"]}
    assert execute_action(workspace, "whatsapp.send", message)["code"] == "approval_required"
    assert execute_action(workspace, "whatsapp.send", message, approved=True)["messageId"] == "wamid.1"
    sent = provider[-1]["body"]
    assert sent["to"] == "84912345678" and sent["template"]["components"][0]["parameters"] == [{"type": "text", "text": "An"}]
    for wrong in ({"to": "0912345678", "text": "a"}, {"to": "84912345678"}, {"to": "84912345678", "text": "a", "template": "b"}):
        assert execute_action(workspace, "whatsapp.send", wrong, approved=True)["code"] == "invalid_argument"


def test_google_business_reports(owner, provider):
    workspace = tenant_workspace(owner["org_id"])
    for app in ("ga4", "search_console", "google_forms", "google_contacts"):
        spec = CONNECTORS[app]
        ConnectVault(workspace).save(
            app, access_token="tok", refresh_token="", expires_at="", scopes=[*spec["readScopes"], *spec["writeScopes"]],
            access="read_write", account_id="1", account_label="Lan",
        )
    run = lambda action, args=None: execute_action(workspace, action, args or {}, approved=True)  # noqa: E731
    assert run("ga4.properties")["properties"] == [{"id": "9", "name": "Web", "account": "Cty"}]
    report = run("ga4.report", {"property_id": "9"})
    assert report["rows"][0]["channel"] == "Organic Search" and report["rows"][0]["sessions"] == "2"
    assert report["total"]["totalRevenue"] == "9" and report["currency"] == "VND"
    assert run("ga4.report", {"property_id": "9", "breakdown": "x"})["code"] == "invalid_argument"
    row = run("search_console.report", {"site": "sc-domain:narna.org"})["rows"][0]
    assert row == {"query": "nhân viên ai", "clicks": 3, "impressions": 100, "ctrPercent": 3.0, "position": 7.3}
    answers = run("forms.responses", {"form": f"https://docs.google.com/forms/d/{FORM}/edit"})
    assert [r["answers"] for r in answers["responses"]] == [{"Đánh giá: Giá": "Tốt"}, {"Họ tên": "An"}]
    assert run("forms.responses", {"form": "https://docs.google.com/forms/d/e/abc/viewform"})["code"] == "invalid_argument"
    assert run("contacts.search", {"query": "An"})["contacts"][0]["phone"] == "0912"
    assert run("contacts.create", {"name": "An", "phone": "0912"})["contactId"] == "people/c1"
    assert run("contacts.create", {"name": "An"})["code"] == "invalid_argument"
