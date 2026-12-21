"""Guest agent chat is available without an account and stays rate limited."""

from __future__ import annotations


GUEST = {"X-Narna-Guest": "gst_testguestid00001"}


def test_guest_can_ask_without_account(client):
    response = client.post("/v1/guest/ask", json={"message": "Say hello"}, headers=GUEST)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body.get("answer")
    assert body.get("plan") == "guest"
    assert body["guest"]["remaining"] >= 0


def test_guest_ask_does_not_open_workspace_apis(client):
    asked = client.post("/v1/guest/ask", json={"message": "Say hello"}, headers=GUEST)
    assert asked.status_code == 200, asked.text
    denied = client.get("/v1/agent/sessions", headers=GUEST)
    assert denied.status_code == 401
    exported = client.get("/v1/agent/workspace/export", headers=GUEST)
    assert exported.status_code == 401
    signed_ask = client.post("/v1/agent/ask", json={"message": "Say hello"})
    assert signed_ask.status_code == 401


def test_guest_limit_requires_sign_in(client, monkeypatch):
    monkeypatch.setenv("NARNA_GUEST_TURNS_PER_DAY", "1")
    monkeypatch.setenv("NARNA_GUEST_IP_TURNS_PER_DAY", "20")
    headers = {"X-Narna-Guest": "gst_limitguest000001"}
    first = client.post("/v1/guest/ask", json={"message": "First"}, headers=headers)
    assert first.status_code == 200, first.text
    second = client.post("/v1/guest/ask", json={"message": "Second"}, headers=headers)
    assert second.status_code == 429, second.text
    assert second.json()["detail"]["error"] == "guest_limit"


def test_guest_id_is_required(client):
    response = client.post("/v1/guest/ask", json={"message": "Hello"})
    assert response.status_code == 400


def test_guest_models_and_quota_need_no_account(client):
    models = client.get("/v1/guest/models")
    assert models.status_code == 200, models.text
    body = models.json()
    assert body["liveAvailable"] is False
    assert body["models"] == []
    quota = client.get("/v1/guest/quota", headers=GUEST)
    assert quota.status_code == 200, quota.text
    assert quota.json()["remaining"] == quota.json()["limit"]
    missing = client.get("/v1/guest/quota")
    assert missing.status_code == 400
