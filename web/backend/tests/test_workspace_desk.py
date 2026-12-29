"""Workspace desk, secret scrubbing, connectors, and the agent network."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from uap.secret_scrub import scrub


def _account(client, label: str) -> dict[str, str]:
    response = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['apiKey']}"}


class DeskStandIn(BaseHTTPRequestHandler):
    sent: list[str] = []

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

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/botdesk-bot-token/getMe":
            self._json(200, {"ok": True, "result": {"id": 7, "username": "desk_bot"}})
            return
        if path == "/botdesk-bot-token/getUpdates":
            self._json(200, {"ok": True, "result": [{"update_id": 1, "message": {"text": "hello", "token": "desk-bot-token"}}]})
            return
        if path == "/v1/balance":
            if self.headers.get("Authorization") != "Basic c2tfdGVzdF9kZXNrOg==":
                self._json(401, {"error": {"message": "bad key"}})
                return
            self._json(200, {"livemode": False, "available": [{"amount": 1200, "currency": "vnd"}], "pending": []})
            return
        if path == "/v1/charges":
            self._json(200, {"data": [{"id": "ch_1", "amount": 5000, "currency": "vnd", "status": "succeeded", "paid": True}]})
            return
        if path == "/users/@me":
            if self.headers.get("Authorization") != "Bot discord-desk-token":
                self._json(401, {"message": "401: Unauthorized"})
                return
            self._json(200, {"id": "42", "username": "desk"})
            return
        if path == "/users/@me/guilds":
            self._json(200, [{"id": "g1", "name": "Shop"}])
            return
        self._json(404, {"error": path})

    def do_POST(self) -> None:  # noqa: N802
        body = self._read().decode("utf-8")
        path = urlparse(self.path).path
        if path == "/botdesk-bot-token/sendMessage":
            DeskStandIn.sent.append(body)
            self._json(200, {"ok": True, "result": {"message_id": 3}})
            return
        self._json(404, {"error": path})


def test_secret_scrub_removes_tokens():
    cleaned = scrub({"text": "use Bearer abcdefghijklmnop and sk_live_1234567890abcd", "accessToken": "desk-bot-token"})
    assert "desk-bot-token" not in json.dumps(cleaned)
    assert "sk_live_" not in cleaned["text"]
    assert cleaned["accessToken"] == "[secret removed]"


def test_memory_goals_browser_and_machine(client):
    headers = _account(client, "desk-owner")
    other = _account(client, "desk-other")
    saved = client.post("/v1/agent/memory", headers=headers, json={"category": "user", "text": "Giao hang buoi sang"})
    assert saved.status_code == 200, saved.text
    assert "ciphertext" not in saved.json()["memory"]
    memory_id = saved.json()["memory"]["memoryId"]
    updated = client.patch(f"/v1/agent/memory/{memory_id}", headers=headers, json={"text": "Giao hang buoi chieu"})
    assert updated.status_code == 200, updated.text
    assert updated.json()["memory"]["text"] == "Giao hang buoi chieu"
    hidden = client.patch(f"/v1/agent/memory/{memory_id}", headers=other, json={"text": "stolen"})
    assert hidden.status_code == 404
    forgotten = client.delete(f"/v1/agent/memory/{memory_id}", headers=headers)
    assert forgotten.status_code == 200
    listed = client.get("/v1/agent/memory", headers=headers)
    assert all(row["memoryId"] != memory_id for row in listed.json()["memories"])

    goal = client.post("/v1/agent/goals", headers=headers, json={"title": "Mo ca toi", "target": "20 don"})
    assert goal.status_code == 200, goal.text
    goal_id = goal.json()["goal"]["goalId"]
    done = client.patch(f"/v1/agent/goals/{goal_id}", headers=headers, json={"status": "done", "progress": "Xong ca"})
    assert done.status_code == 200, done.text
    assert done.json()["goal"]["status"] == "done"
    foreign = client.patch(f"/v1/agent/goals/{goal_id}", headers=other, json={"status": "paused"})
    assert foreign.status_code == 404

    company = client.post("/v1/companies/ensure", headers=headers)
    assert company.status_code == 200, company.text
    listed_goals = client.get("/v1/agent/goals", headers=headers)
    assert listed_goals.status_code == 200, listed_goals.text
    rows = listed_goals.json()["goals"]
    owner_goals = [row for row in rows if row["goalId"] == goal_id]
    assert owner_goals and not owner_goals[0].get("companyId")
    company_goals = [row for row in rows if row.get("companyId")]
    assert company_goals
    assert all(row.get("kpi") for row in company_goals)

    job = client.post("/v1/agent/jobs", headers=headers, json={"prompt": "Call the supplier", "runAt": "2026-12-26T02:00:00Z"})
    assert job.status_code == 200, job.text
    job_id = job.json()["job"]["jobId"]
    board = client.get("/v1/agent/runs", headers=headers)
    assert any(row.get("jobId") == job_id and row.get("nextRunAt") for row in board.json()["groups"]["upcoming"])
    removed = client.delete(f"/v1/agent/jobs/{job_id}", headers=headers)
    assert removed.status_code == 200, removed.text
    missing = client.delete(f"/v1/agent/jobs/{job_id}", headers=headers)
    assert missing.status_code == 404
    board_after = client.get("/v1/agent/runs", headers=headers)
    assert all(row.get("jobId") != job_id for row in board_after.json()["groups"]["upcoming"])

    browser = client.get("/v1/agent/browser", headers=headers)
    assert browser.status_code == 200, browser.text
    assert browser.json()["open"] is False
    machine = client.get("/v1/agent/machine", headers=headers)
    assert machine.status_code == 200, machine.text
    assert machine.json()["filesPersist"] is True
    channels = client.get("/v1/agent/owner-channels", headers=headers)
    assert channels.status_code == 200, channels.text
    assert channels.json()["whatsappConfigured"] is False
    assert "UAP_WHATSAPP_TOKEN" in channels.json()["whatsappMissing"]
    assert "NANA_ZALO_APP_ID" in channels.json()["zaloMissing"]
    blocked = client.patch("/v1/agent/runs/notify-prefs", headers=headers, json={"channel": "whatsapp", "deliverTo": "8490"})
    assert blocked.status_code == 409
    zalo = client.patch("/v1/agent/runs/notify-prefs", headers=headers, json={"channel": "zalo", "deliverTo": "zalo-user"})
    assert zalo.status_code == 409


def test_telegram_stripe_discord_use_live_http(client, monkeypatch):
    headers = _account(client, "desk-connect")
    server = ThreadingHTTPServer(("127.0.0.1", 0), DeskStandIn)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setenv("NARNA_CONNECT_HTTP_ORIGIN", host)
    try:
        telegram = client.post("/v1/connect/telegram/credentials", headers=headers, json={"token": "desk-bot-token"})
        assert telegram.status_code == 200, telegram.text
        assert "desk-bot-token" not in json.dumps(telegram.json())
        updates = client.post("/v1/connect/actions/telegram.updates", headers=headers, json={"limit": 5})
        assert updates.status_code == 200, updates.text
        assert updates.json()["ok"] is True
        assert "desk-bot-token" not in json.dumps(updates.json())
        held = client.post("/v1/connect/actions/telegram.send", headers=headers, json={"chat_id": "9", "text": "Chao"})
        assert held.status_code == 200, held.text
        assert held.json()["code"] == "approval_required"
        assert DeskStandIn.sent == []

        stripe = client.post("/v1/connect/stripe/credentials", headers=headers, json={"secretKey": "sk_test_desk"})
        assert stripe.status_code == 200, stripe.text
        charges = client.post("/v1/connect/actions/stripe.charges", headers=headers, json={"limit": 3})
        assert charges.json()["charges"][0]["id"] == "ch_1"
        assert "sk_test_desk" not in json.dumps(charges.json())

        discord = client.post("/v1/connect/discord/credentials", headers=headers, json={"token": "discord-desk-token"})
        assert discord.status_code == 200, discord.text
        guilds = client.post("/v1/connect/actions/discord.guilds", headers=headers, json={})
        assert guilds.json()["guilds"][0]["name"] == "Shop"
    finally:
        server.shutdown()
        DeskStandIn.sent = []


def test_workspace_network_reviews_private_messages(client):
    owner = _account(client, "network-owner")
    peer = _account(client, "network-peer")
    stranger = _account(client, "network-stranger")
    invite = client.post("/v1/agent/network/invites", headers=owner)
    assert invite.status_code == 200, invite.text
    token = invite.json()["token"]
    accepted = client.post("/v1/agent/network/accept", headers=peer, json={"token": token})
    assert accepted.status_code == 200, accepted.text
    connection_id = accepted.json()["connection"]["connectionId"]
    reused = client.post("/v1/agent/network/accept", headers=stranger, json={"token": token})
    assert reused.status_code == 400

    plan = client.post(
        f"/v1/agent/network/{connection_id}/messages",
        headers=owner,
        json={"text": "Which evening works for the shared plan?"},
    )
    assert plan.status_code == 200, plan.text
    assert plan.json()["message"]["status"] == "held"
    unseen = client.get(f"/v1/agent/network/{connection_id}/messages", headers=peer)
    assert not unseen.json()["messages"]
    client.post(
        f"/v1/agent/network/messages/{plan.json()['message']['messageId']}/decide",
        headers=owner,
        json={"approve": True},
    )
    seen = client.get(f"/v1/agent/network/{connection_id}/messages", headers=peer)
    assert any(row["text"].startswith("Which evening") for row in seen.json()["messages"])

    phone = client.post(
        f"/v1/agent/network/{connection_id}/messages",
        headers=owner,
        json={"text": "My phone number is private"},
    )
    assert phone.json()["message"]["status"] == "held"
    held = client.post(
        f"/v1/agent/network/{connection_id}/messages",
        headers=owner,
        json={"text": "The owner salary is private"},
    )
    assert held.json()["message"]["status"] == "held"
    hidden = client.get(f"/v1/agent/network/{connection_id}/messages", headers=peer)
    assert all("salary" not in row["text"] for row in hidden.json()["messages"])
    approved = client.post(
        f"/v1/agent/network/messages/{held.json()['message']['messageId']}/decide",
        headers=owner,
        json={"approve": True},
    )
    assert approved.json()["message"]["status"] == "delivered"
    delivered = client.get(f"/v1/agent/network/{connection_id}/messages", headers=peer)
    assert any("salary" in row["text"] for row in delivered.json()["messages"])

    blocked = client.get(f"/v1/agent/network/{connection_id}/messages", headers=stranger)
    assert blocked.status_code == 404
