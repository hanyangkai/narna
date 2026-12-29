"""Approval-adjacent workspace gaps: goals, shop review, network, browser, channels, OAuth apps."""

from __future__ import annotations

import json

from uap.browser_session import map_click, set_takeover, takeover_active
from uap.owner_bind import OwnerBindStore
from uap.shop_review import build_shop_review, wants_shop_review
from uap.tenant_sandbox import sandbox_max
from uap.workspace_ops import GoalStore


def _account(client, label: str) -> dict[str, str]:
    response = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['apiKey']}"}


def test_shop_review_does_not_invent_missing_sales(client):
    headers = _account(client, "gap-review")
    assert wants_shop_review("Please review the last 30 days")
    missing = build_shop_review({"available": False})
    assert missing["available"] is False
    assert missing["orders"] is None
    assert "unavailable" in missing["text"]
    created = client.post("/v1/agent/goals", headers=headers, json={"title": "Increase shop orders", "kpi": "orders"})
    assert created.status_code == 200, created.text
    review = client.post("/v1/agent/shop-review", headers=headers)
    assert review.status_code == 200, review.text
    assert review.json()["report"]["available"] is False
    assert "unavailable" in review.json()["report"]["text"]
    assert review.json()["artifact"]["artifactId"]
    goals = client.get("/v1/agent/goals", headers=headers).json()["goals"]
    assert any("shop review" in str(goal.get("progress") or "") for goal in goals)
    asked = client.post("/v1/agent/ask", headers=headers, json={"message": "Review the last 30 days for the shop"})
    assert asked.status_code == 200, asked.text
    assert "unavailable" in asked.json()["answer"]
    assert asked.json()["runStatus"] == "done"


def test_finished_work_updates_matching_goal(tmp_path):
    store = GoalStore(tmp_path)
    store.add(title="Finish the supplier checklist")
    store.add(title="Unrelated hiring plan")
    updated = store.note_progress("Finished the supplier checklist and saved the notes", source="finished work")
    assert len(updated) == 1
    rows = {row["title"]: row for row in store.list_goals()}
    assert "supplier checklist" in rows["Finish the supplier checklist"]["progress"]
    assert rows["Finish the supplier checklist"]["status"] == "open"
    assert not rows["Unrelated hiring plan"].get("progress")


def test_network_agents_coordinate_and_reply(client):
    owner = _account(client, "gap-net-owner")
    peer = _account(client, "gap-net-peer")
    invite = client.post("/v1/agent/network/invites", headers=owner)
    accepted = client.post("/v1/agent/network/accept", headers=peer, json={"token": invite.json()["token"]})
    connection_id = accepted.json()["connection"]["connectionId"]
    for headers in (owner, peer):
        allowed = client.put(
            f"/v1/agent/network/{connection_id}/auto-share", headers=headers, json={"kinds": ["schedule"]}
        )
        assert allowed.json()["connection"]["autoShare"] == ["schedule"]
    saved = client.put("/v1/agent/network/availability", headers=peer, json={"text": "Thursday evening"})
    assert saved.status_code == 200, saved.text
    coordinated = client.post(
        f"/v1/agent/network/{connection_id}/coordinate",
        headers=owner,
        json={"text": "the shared evening plan"},
    )
    assert coordinated.status_code == 200, coordinated.text
    assert coordinated.json()["message"]["status"] == "delivered"
    assert coordinated.json()["draft"] == "the shared evening plan"
    inbound = client.get(f"/v1/agent/network/{connection_id}/messages", headers=peer).json()["messages"]
    message_id = next(row["messageId"] for row in inbound if not row["mine"])
    replied = client.post(
        f"/v1/agent/network/{connection_id}/reply",
        headers=peer,
        json={"messageId": message_id},
    )
    assert replied.status_code == 200, replied.text
    assert "Thursday evening" in replied.json()["draft"]
    assert replied.json()["message"]["status"] == "delivered"
    answered = client.get(f"/v1/agent/network/{connection_id}/messages", headers=peer).json()["messages"]
    assert any(row.get("messageId") == message_id and row.get("repliedBy") for row in answered)
    again = client.post(
        f"/v1/agent/network/{connection_id}/reply",
        headers=peer,
        json={"messageId": message_id},
    )
    assert again.status_code == 400
    private = client.post(
        f"/v1/agent/network/{connection_id}/coordinate",
        headers=owner,
        json={"text": "share the owner salary"},
    )
    assert private.json()["message"]["status"] == "held"
    hidden = client.get(f"/v1/agent/network/{connection_id}/messages", headers=peer).json()["messages"]
    assert all("salary" not in row["text"] for row in hidden)


def test_browser_takeover_requires_an_open_page(client, tmp_path):
    headers = _account(client, "gap-browser")
    blocked = client.post("/v1/agent/browser/act", headers=headers, json={"action": "click", "x": 10, "y": 10})
    assert blocked.status_code == 409
    bad = client.post("/v1/agent/browser/act", headers=headers, json={"action": "navigate", "url": "example.com"})
    assert bad.status_code == 400
    opened = client.post("/v1/agent/browser/act", headers=headers, json={"action": "navigate", "url": "https://example.com"})
    assert opened.status_code in {200, 409}
    if opened.status_code == 200:
        assert opened.json()["open"] is True
        taken = client.post("/v1/agent/browser/takeover", headers=headers, json={"active": True})
        assert taken.status_code == 200, taken.text
        assert taken.json()["takeover"] is True
        handed = client.post("/v1/agent/browser/takeover", headers=headers, json={"active": False})
        assert handed.status_code == 200
        assert handed.json()["takeover"] is False
    watch = client.get("/v1/agent/browser", headers=headers)
    assert watch.status_code == 200
    assert map_click(50, 20, 100, 40, 200, 80) == (100, 40)
    set_takeover(tmp_path, True)
    assert takeover_active(tmp_path) is True


def test_owner_channel_bind_and_whatsapp_stay_honest(client, tmp_path):
    headers = _account(client, "gap-channel")
    status = client.get("/v1/agent/owner-channels", headers=headers)
    assert status.status_code == 200
    whatsapp = client.post("/v1/agent/owner-channels/bind", headers=headers, json={"channel": "whatsapp"})
    assert whatsapp.status_code == 409
    zalo = client.post("/v1/agent/owner-channels/bind", headers=headers, json={"channel": "zalo"})
    assert zalo.status_code == 409
    store = OwnerBindStore(tmp_path)
    issued = store.issue(org_id=7, channel="telegram")
    assert issued["code"].startswith("NARNA-")
    bound = store.confirm(channel="telegram", external_id="9988", text=issued["code"])
    assert bound and bound["orgId"] == 7
    assert store.org_for("telegram", "9988") == 7
    assert store.confirm(channel="telegram", external_id="9988", text=issued["code"]) is None


def test_workspace_oauth_app_unlocks_gmail_without_echoing_secret(client, monkeypatch):
    headers = _account(client, "gap-oauth")
    monkeypatch.delenv("NARNA_GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GMAIL_CLIENT_ID", raising=False)
    monkeypatch.delenv("NARNA_GOOGLE_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("GMAIL_CLIENT_SECRET", raising=False)
    before = client.get("/v1/connect/catalog", headers=headers).json()
    gmail = next(row for row in before["connectors"] if row["id"] == "gmail")
    assert gmail["status"] == "needs_operator_credentials"
    saved = client.post(
        "/v1/connect/oauth-app",
        headers=headers,
        json={"provider": "google", "clientId": "gap-client", "clientSecret": "gap-secret-value"},
    )
    assert saved.status_code == 200, saved.text
    assert "gap-secret-value" not in json.dumps(saved.json())
    after = client.get("/v1/connect/catalog", headers=headers).json()
    gmail_after = next(row for row in after["connectors"] if row["id"] == "gmail")
    assert gmail_after["status"] == "disconnected"
    assert "google" in after["oauthApps"]
    assert "gap-secret-value" not in json.dumps(after)
    assert "gap-client" not in json.dumps(after)


def test_sandbox_max_uses_host_memory_when_unset(monkeypatch):
    monkeypatch.delenv("UAP_SANDBOX_MAX", raising=False)
    value = sandbox_max()
    assert value in {2, 3, 4}
    monkeypatch.setenv("UAP_SANDBOX_MAX", "2")
    assert sandbox_max() == 2
