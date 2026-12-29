"""Runs and combined approvals stay inside the signed-in account."""

from __future__ import annotations

from uap.approval_store import ApprovalStore
from uap.run_store import RunStore

from app.tenants import tenant_workspace


def _account(client, label: str) -> tuple[dict[str, str], int]:
    response = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"})
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['apiKey']}"}, int(body["orgId"])


def test_governance_runs_list_stays_a_list(client):
    owner, _org = _account(client, "gov-runs-owner")
    listed = client.get("/v1/runs", headers=owner)
    assert listed.status_code == 200, listed.text
    assert isinstance(listed.json(), list)


def test_runs_hide_another_account(client):
    owner, _org = _account(client, "runs-owner")
    asked = client.post("/v1/agent/ask", json={"message": "xin chào", "mode": "cheap"}, headers=owner)
    assert asked.status_code == 200, asked.text
    run_id = asked.json().get("runId")
    assert run_id

    listed = client.get("/v1/agent/runs", headers=owner)
    assert listed.status_code == 200, listed.text
    assert any(row.get("runId") == run_id for row in listed.json()["runs"])
    assert "decide" in listed.json()["groups"]

    other, _other_org = _account(client, "runs-other")
    hidden = client.get(f"/v1/agent/runs/{run_id}", headers=other)
    assert hidden.status_code == 404
    cancelled = client.post(f"/v1/agent/runs/{run_id}/cancel", headers=other)
    assert cancelled.status_code == 404
    resumed = client.post(f"/v1/agent/runs/{run_id}/resume", headers=other)
    assert resumed.status_code == 404
    foreign = client.get("/v1/agent/runs", headers=other)
    assert all(row.get("runId") != run_id for row in foreign.json()["runs"])
    prefs = client.patch(
        "/v1/agent/runs/notify-prefs",
        json={"channel": "email", "deliverTo": "owner@example.com"},
        headers=owner,
    )
    assert prefs.status_code == 200, prefs.text
    stolen = client.get("/v1/agent/runs/notify-prefs", headers=other)
    assert stolen.status_code == 200
    assert stolen.json().get("deliverTo") != "owner@example.com"


def test_chat_company_and_shop_approvals_share_one_board(client):
    owner, org_id = _account(client, "runs-board-owner")
    workspace = tenant_workspace(org_id)
    chat = ApprovalStore(workspace).create(
        tool="web_fetch",
        args={"url": "https://example.com"},
        level=3,
        reason="chat hold",
        requesting_agent="chat-agent",
        intended_outcome="Fetch a page",
    )
    company = ApprovalStore(workspace).create(
        tool="web_fetch",
        args={"url": "https://example.com/company"},
        level=3,
        reason="company hold",
        requesting_agent="company-head",
        intended_outcome="Fetch a company page",
    )
    run = RunStore(workspace).create(goal="company work")
    run["companyId"] = "co_test"
    run["status"] = "waiting_approval"
    run["pendingApprovalId"] = company["approvalId"]
    RunStore(workspace).save(run)

    shop = client.post("/v1/shop/shops", json={"preset": "bebe"}, headers=owner)
    assert shop.status_code == 200, shop.text
    shop_id = shop.json()["shop"]["id"]
    products = client.get(f"/v1/shop/shops/{shop_id}/commerce/products", headers=owner)
    assert products.status_code == 200, products.text
    sku = products.json()["products"][0]["sku"]
    proposed = client.post(
        f"/v1/shop/shops/{shop_id}/commerce/pricing/propose",
        json={"sku": sku, "price": 199000},
        headers=owner,
    )
    assert proposed.status_code == 200, proposed.text

    board = client.get("/v1/agent/runs", headers=owner)
    assert board.status_code == 200, board.text
    sources = {item.get("source") for item in board.json()["groups"]["decide"]}
    assert {"chat", "company", "shop"} <= sources
    ids = {str(item.get("approvalId")) for item in board.json()["groups"]["decide"]}
    assert chat["approvalId"] in ids
    assert company["approvalId"] in ids

    other, _ = _account(client, "runs-board-other")
    foreign = client.get("/v1/agent/runs", headers=other)
    assert foreign.status_code == 200
    assert foreign.json()["groups"]["decide"] == []


def test_board_shows_owner_work_once_with_a_short_title(client):
    owner, org_id = _account(client, "board-owner")
    workspace = tenant_workspace(org_id)
    runs = RunStore(workspace)
    parent = runs.create(goal="Lên kế hoạch tháng 1\n\nChi tiết: " + "bán áo thun " * 40)
    runs.create(goal="Lên kế hoạch tháng 1", parentRunId=parent["runId"])
    runs.create(goal="You are the AI CEO of Áo Thun. Plan the work.")
    held = ApprovalStore(workspace).create(
        tool="gmail_send",
        args={"to": "khach@example.com", "subject": "Cảm ơn", "body": "Cảm ơn anh đã mua hàng"},
        level=3,
        reason="needs approval",
    )

    groups = client.get("/v1/agent/runs", headers=owner).json()["groups"]
    shown = [row for rows in (groups["working"], groups["finished"]) for row in rows]
    assert [row["title"] for row in shown] == ["Lên kế hoạch tháng 1"]
    detail = next(row["detail"] for row in groups["decide"] if row["approvalId"] == held["approvalId"])
    assert detail == "khach@example.com\nCảm ơn\nCảm ơn anh đã mua hàng"
