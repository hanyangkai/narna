"""Ask workspace APIs: conversations, templates, and tenant-scoped evaluate."""

from __future__ import annotations


def test_conversation_lifecycle(client):
    headers = {"X-Narna-Device": "device-conversations"}
    ask = client.post(
        "/v1/agent/ask",
        json={"message": "Remember this campaign brief", "mode": "cheap"},
        headers=headers,
    )
    assert ask.status_code == 200, ask.text
    session_id = ask.json()["sessionId"]
    assert session_id

    listed = client.get("/v1/agent/sessions", headers=headers)
    assert listed.status_code == 200, listed.text
    ids = [row["sessionId"] for row in listed.json()["sessions"]]
    assert session_id in ids

    searched = client.get("/v1/agent/sessions", params={"q": "campaign"}, headers=headers)
    assert any(row["sessionId"] == session_id for row in searched.json()["sessions"])

    renamed = client.patch(
        f"/v1/agent/sessions/{session_id}",
        json={"title": "Campaign brief"},
        headers=headers,
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["session"]["title"] == "Campaign brief"

    detail = client.get(f"/v1/agent/sessions/{session_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["session"]["messages"]

    deleted = client.delete(f"/v1/agent/sessions/{session_id}", headers=headers)
    assert deleted.status_code == 200
    missing = client.get(f"/v1/agent/sessions/{session_id}", headers=headers)
    assert missing.status_code == 404


def test_conversations_are_tenant_scoped(client):
    a = {"X-Narna-Device": "device-a"}
    b = {"X-Narna-Device": "device-b"}
    ask = client.post("/v1/agent/ask", json={"message": "Tenant A only"}, headers=a)
    assert ask.status_code == 200, ask.text
    session_id = ask.json()["sessionId"]
    other = client.get("/v1/agent/sessions", headers=b)
    assert other.status_code == 200
    assert all(row["sessionId"] != session_id for row in other.json()["sessions"])
    hidden = client.get(f"/v1/agent/sessions/{session_id}", headers=b)
    assert hidden.status_code == 404


def test_template_install_creates_skill(client):
    headers = {"X-Narna-Device": "device-templates"}
    catalog = client.get("/v1/agent/templates")
    assert catalog.status_code == 200
    assert catalog.json()["count"] >= 8
    installed = client.post("/v1/agent/templates/marketing-manager/install", headers=headers)
    assert installed.status_code == 200, installed.text
    assert installed.json()["skill"]["name"] == "Marketing Manager"
    again = client.post("/v1/agent/templates/marketing-manager/install", headers=headers)
    assert again.json()["created"] is False
    skills = client.get("/v1/agent/skills", headers=headers)
    names = [row["name"] for row in skills.json()["skills"]]
    assert "Marketing Manager" in names


def test_policy_and_decision_evaluate_use_request_tenant(client):
    headers = {"X-Narna-Device": "device-evaluate"}
    policy = client.post(
        "/v1/policy/evaluate",
        json={"permission": "tools.echo", "policyRef": "local-default@0.0.0"},
        headers=headers,
    )
    assert policy.status_code == 200, policy.text
    assert policy.json()["ok"] is True
    assert "decision" in policy.json()["decision"]

    decision = client.post(
        "/v1/decision/evaluate",
        json={"action": "agent.ask", "question": "Should we proceed?"},
        headers=headers,
    )
    assert decision.status_code == 200, decision.text
    assert decision.json()["ok"] is True
    assert decision.json()["result"]["decision"]
