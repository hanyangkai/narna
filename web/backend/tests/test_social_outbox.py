"""Sales tools draft, wait for approval, and publish only with a platform post id."""

from __future__ import annotations

import json
from pathlib import Path

from uap.model_router import ModelRouter
from uap.social_outbox import write_request

from app.social_outbox import process_request
from app.tenants import tenant_workspace


class _ScriptRouter(ModelRouter):
    def __init__(self, steps: list[dict]) -> None:
        super().__init__(provider="mock")
        self.steps = list(steps)

    def complete(self, **kwargs):  # type: ignore[no-untyped-def]
        result = super().complete(**kwargs)
        if not self.steps:
            result.tool_calls = None
            result.content = "Xong."
            return result
        step = self.steps.pop(0)
        if step.get("final"):
            result.tool_calls = None
            result.content = str(step["final"])
            return result
        result.tool_calls = [{"tool": step["tool"], "args": step.get("args") or {}, "id": step.get("id") or step["tool"]}]
        result.content = ""
        return result


def _account(client, label: str) -> tuple[dict[str, str], int]:
    response = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"})
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['apiKey']}"}, int(body["orgId"])


def _shop_with_page(client, headers: dict[str, str]) -> int:
    shop = client.post("/v1/shop/shops", json={"preset": "bebe"}, headers=headers)
    assert shop.status_code == 200, shop.text
    shop_id = shop.json()["shop"]["id"]
    page = client.post(
        f"/v1/shop/shops/{shop_id}/pages",
        json={"page_id": "10001", "access_token": "EAAB-test-page-token-1234"},
        headers=headers,
    )
    assert page.status_code == 200, page.text
    return shop_id


def test_one_chat_drafts_waits_for_approval_then_publishes_mock_post(client, monkeypatch):
    owner, org_id = _account(client, "social-chat-owner")
    shop_id = _shop_with_page(client, owner)
    router = _ScriptRouter(
        [
            {"tool": "social_draft_create", "args": {"shopId": shop_id, "text": "Áo mới về", "platform": "facebook"}, "id": "draft-1"},
            {"tool": "social_schedule", "args": {"shopId": shop_id, "platform": "facebook"}, "id": "sched-1"},
            {"final": "Đã đăng bài."},
        ]
    )
    monkeypatch.setattr("app.main._router_for_org", lambda *args, **kwargs: router)
    monkeypatch.setattr("app.agent_os_api._router_for_org", lambda *args, **kwargs: router, raising=False)

    asked = client.post(
        "/v1/agent/ask",
        json={"message": "Soạn rồi đăng bài áo mới về", "mode": "cheap"},
        headers=owner,
    )
    assert asked.status_code == 200, asked.text
    body = asked.json()
    assert body.get("runStatus") == "waiting_approval"
    tools = body.get("toolsUsed") or []
    assert any(item.get("tool") == "social_draft_create" and (item.get("result") or {}).get("draftId") for item in tools)
    approval_id = body.get("approvalId") or next(
        ((item.get("result") or {}).get("approvalId") for item in tools if (item.get("result") or {}).get("approvalId")),
        None,
    )
    if not approval_id:
        pending = client.get("/v1/agent/approvals?status=pending", headers=owner)
        approval_id = pending.json()["approvals"][0]["approvalId"]

    approved = client.post(f"/v1/agent/approvals/{approval_id}/approve", headers=owner)
    assert approved.status_code == 200, approved.text
    run = approved.json().get("run") or {}
    trace = run.get("toolTrace") or (approved.json().get("ask") or {}).get("toolsUsed") or []
    published = [
        item.get("result") or {}
        for item in trace
        if item.get("tool") == "social_schedule"
    ]
    assert published, approved.text
    assert published[-1].get("published") is True
    assert published[-1].get("postId")

    workspace = tenant_workspace(org_id)
    blob = []
    for path in workspace.rglob("*"):
        if path.is_file():
            blob.append(path.read_text(encoding="utf-8", errors="ignore"))
    joined = "\n".join(blob)
    assert "EAAB-test-page-token-1234" not in joined
    assert "token_enc" not in joined


def test_forged_shop_id_in_outbox_is_rejected(client):
    owner, org_id = _account(client, "social-owner")
    other, _other_org = _account(client, "social-other")
    own_shop = _shop_with_page(client, owner)
    foreign = client.post("/v1/shop/shops", json={"preset": "bebe"}, headers=other)
    assert foreign.status_code == 200, foreign.text
    foreign_id = foreign.json()["shop"]["id"]
    workspace = tenant_workspace(org_id)
    queued = write_request(workspace, "social_draft_create", {"shopId": foreign_id, "text": "Không được đăng"})
    request_id = queued.get("requestId")
    if not request_id:
        files = list((workspace / ".uap" / "outbox").glob("out_*.json"))
        request_id = json.loads(files[-1].read_text(encoding="utf-8"))["requestId"]
    result = process_request(workspace, str(request_id))
    assert result.get("ok") is False
    assert result.get("published") is False
    posts = client.get(f"/v1/shop/shops/{foreign_id}/posts", headers=other)
    assert posts.status_code == 200, posts.text
    assert posts.json().get("posts") == []
    own_posts = client.get(f"/v1/shop/shops/{own_shop}/posts", headers=owner)
    assert own_posts.status_code == 200
    assert all("Không được đăng" not in str(item.get("message") or "") for item in own_posts.json().get("posts") or [])


def test_commerce_agent_run_creates_employee(client):
    owner, org_id = _account(client, "social-role-owner")
    shop = client.post("/v1/shop/shops", json={"preset": "bebe"}, headers=owner)
    shop_id = shop.json()["shop"]["id"]
    ran = client.post(
        f"/v1/shop/shops/{shop_id}/commerce/agents/content_creator/run",
        json={"command": "Soạn nháp"},
        headers=owner,
    )
    assert ran.status_code == 200, ran.text
    assert ran.json().get("employeeId")
    listed = client.get("/v1/employees", headers=owner)
    assert listed.status_code == 200, listed.text
    names = [((row.get("profile") or {}).get("name") or "") for row in listed.json().get("employees") or []]
    assert "Content Creator" in names
    from uap.commerce_roles import ensure_commerce_employee

    nana = ensure_commerce_employee(tenant_workspace(org_id), "nana")
    assert (nana.get("profile") or {}).get("name") == "Nana"
