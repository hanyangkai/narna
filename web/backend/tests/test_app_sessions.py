"""Workspace conversations can be created and appended without an Ask call."""

from __future__ import annotations


def _signup(client, email: str) -> str:
    response = client.post("/v1/auth/signup", json={"email": email, "password": "password12"})
    assert response.status_code == 200
    return response.json()["apiKey"]


def test_session_create_requires_api_key(client):
    response = client.post("/v1/agent/sessions", json={"channel": "app-company"})
    assert response.status_code == 401


def test_session_messages_persist_for_owner(client):
    key = _signup(client, "session-owner@example.com")
    headers = {"Authorization": f"Bearer {key}"}
    created = client.post("/v1/agent/sessions", headers=headers, json={"channel": "app-company", "title": "Company task"})
    assert created.status_code == 200
    session_id = created.json()["session"]["sessionId"]
    appended = client.post(
        f"/v1/agent/sessions/{session_id}/messages",
        headers=headers,
        json={"role": "user", "content": "Summarize this company", "meta": {"mode": "company"}},
    )
    assert appended.status_code == 200
    loaded = client.get(f"/v1/agent/sessions/{session_id}", headers=headers)
    assert loaded.status_code == 200
    messages = loaded.json()["session"]["messages"]
    assert messages[-1]["content"] == "Summarize this company"
    assert messages[-1]["meta"]["mode"] == "company"


def test_other_workspace_cannot_read_session(client):
    owner = _signup(client, "session-a@example.com")
    other = _signup(client, "session-b@example.com")
    created = client.post(
        "/v1/agent/sessions",
        headers={"Authorization": f"Bearer {owner}"},
        json={"channel": "web"},
    )
    session_id = created.json()["session"]["sessionId"]
    blocked = client.get(f"/v1/agent/sessions/{session_id}", headers={"Authorization": f"Bearer {other}"})
    assert blocked.status_code == 404
    blocked_write = client.post(
        f"/v1/agent/sessions/{session_id}/messages",
        headers={"Authorization": f"Bearer {other}"},
        json={"role": "assistant", "content": "no"},
    )
    assert blocked_write.status_code == 404
