"""Cloud APIs for the remaining next-gen workspace surfaces."""

from __future__ import annotations


def test_tasks_knowledge_and_tenant_isolation(client):
    a = {"X-Narna-Device": "os-device-a"}
    b = {"X-Narna-Device": "os-device-b"}
    created = client.post("/v1/agent/tasks", json={"title": "Gọi khách"}, headers=a)
    assert created.status_code == 200, created.text
    task_id = created.json()["task"]["taskId"]

    listed = client.get("/v1/agent/tasks", headers=a)
    assert any(row["taskId"] == task_id for row in listed.json()["tasks"])
    hidden = client.get("/v1/agent/tasks", headers=b)
    assert all(row["taskId"] != task_id for row in hidden.json()["tasks"])

    doc = client.post(
        "/v1/agent/knowledge/documents",
        json={"title": "Brief", "text": "chiến dịch tháng ba", "visibility": "private"},
        headers=a,
    )
    assert doc.status_code == 200, doc.text
    visible = client.get("/v1/agent/knowledge/documents", params={"q": "chiến dịch"}, headers=a)
    assert visible.json()["count"] >= 1
    other = client.get("/v1/agent/knowledge/documents", params={"q": "chiến dịch"}, headers=b)
    assert other.json()["count"] == 0

    graph = client.post(
        "/v1/knowledge/entities",
        json={"kind": "org", "name": "Tenant A only"},
        headers=a,
    )
    assert graph.status_code == 200, graph.text
    seen = client.get("/v1/knowledge/entities", params={"q": "Tenant A only"}, headers=a)
    assert any(row.get("name") == "Tenant A only" for row in seen.json()["entities"])
    unseen = client.get("/v1/knowledge/entities", params={"q": "Tenant A only"}, headers=b)
    assert all(row.get("name") != "Tenant A only" for row in unseen.json()["entities"])


def test_approval_marketplace_audit_and_session_branch(client):
    headers = {"X-Narna-Device": "os-device-gov"}
    ask = client.post("/v1/agent/ask", json={"message": "xin chào"}, headers=headers)
    assert ask.status_code == 200, ask.text
    session_id = ask.json()["sessionId"]

    branch = client.post(f"/v1/agent/sessions/{session_id}/branch", json={}, headers=headers)
    assert branch.status_code == 200, branch.text
    assert branch.json()["session"]["branchedFrom"] == session_id

    market = client.get("/v1/agent/marketplace", headers=headers)
    assert market.status_code == 200, market.text
    ready = {row["id"] for row in market.json()["ready"]}
    assert "mcp" in ready
    assert "anthropic" not in ready

    entitlements = client.get("/v1/billing/entitlements")
    assert entitlements.status_code == 200
    assert entitlements.json()["priceSource"] == "entitlement"

    audit = client.get("/v1/agent/audit", headers=headers)
    assert audit.status_code == 200
    assert audit.json()["verify"]["ok"] is True

    policy = client.get("/v1/agent/action-policy", headers=headers)
    assert policy.status_code == 200
    assert policy.json()["toolLevels"]["shell_exec"] == 4

    members = client.get("/v1/agent/members", headers=headers)
    assert members.status_code == 200, members.text
    assert members.json()["actor"]["role"] == "owner"

    invite = client.post("/v1/agent/members/invites", json={"role": "viewer"}, headers=headers)
    assert invite.status_code == 200, invite.text
    token = invite.json()["invite"]["token"]
    viewer = {"X-Narna-Device": "os-device-viewer"}
    joined = client.post("/v1/agent/members/join", json={"token": token}, headers=viewer)
    assert joined.status_code == 200, joined.text
    listed = client.get("/v1/agent/tasks", headers=viewer)
    assert listed.status_code == 200, listed.text
    denied = client.post("/v1/agent/tasks", json={"title": "Không được tạo"}, headers=viewer)
    assert denied.status_code == 403, denied.text
    denied_department = client.post("/v1/agent/departments", json={"name": "Ẩn"}, headers=viewer)
    assert denied_department.status_code == 403, denied_department.text
    readable = client.get("/v1/agent/tasks", headers=viewer)
    assert readable.status_code == 200, readable.text

    costs = client.get("/v1/agent/costs", headers=headers)
    assert costs.status_code == 200, costs.text
    assert costs.json()["count"] >= 1

    audit = client.get("/v1/agent/audit", headers=headers)
    assert audit.json()["verify"]["count"] >= 1


def test_background_ask_job(client):
    headers = {"X-Narna-Device": "os-device-job"}
    created = client.post(
        "/v1/agent/ask/jobs",
        json={"message": "Tóm tắt hôm nay"},
        headers=headers,
    )
    assert created.status_code == 200, created.text
    job_id = created.json()["job"]["jobId"]
    status = None
    for _ in range(40):
        got = client.get(f"/v1/agent/ask/jobs/{job_id}", headers=headers)
        assert got.status_code == 200
        status = got.json()["job"]["status"]
        if status in {"done", "error", "cancelled"}:
            break
    assert status == "done", got.text


def test_builder_policy_insights_and_workspace_delete(client):
    headers = {"X-Narna-Device": "os-device-finish"}
    drafted = client.post(
        "/v1/agent/builder/draft",
        json={"description": "Tao agent nghien cuu doi thu va viet bao cao tuan"},
        headers=headers,
    )
    assert drafted.status_code == 200, drafted.text
    created = client.post(
        "/v1/agent/builder",
        json={"description": "Tao agent nghien cuu doi thu va viet bao cao tuan", "spec": drafted.json()["spec"]},
        headers=headers,
    )
    assert created.status_code == 200, created.text
    skill_id = created.json()["skill"]["skillId"]
    updated = client.patch(
        f"/v1/agent/builder/{skill_id}",
        json={"spec": {"objectives": ["Tim doi thu"], "memory": "organization"}},
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["spec"]["objectives"] == ["Tim doi thu"]

    policy = client.put(
        "/v1/agent/model-policy",
        json={"defaultMode": "cheap", "allowedProviders": ["mock"]},
        headers=headers,
    )
    assert policy.status_code == 200, policy.text

    command = client.get("/v1/agent/command-center", headers=headers)
    assert command.status_code == 200, command.text
    assert isinstance(command.json().get("insights"), list)

    denied = client.post("/v1/agent/workspace/delete", json={"confirm": "no"}, headers=headers)
    assert denied.status_code == 400


def test_organization_linked_report_export_and_sync_gate(client):
    headers = {"X-Narna-Device": "os-device-close"}
    saved = client.put(
        "/v1/agent/organization",
        json={"name": "Narna Co", "industry": "Phần mềm", "timezone": "Asia/Saigon", "budgetUsd": 25},
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    loaded = client.get("/v1/agent/organization", headers=headers)
    assert loaded.json()["organization"]["name"] == "Narna Co"
    assert loaded.json()["organization"]["timezone"] == "Asia/Saigon"

    hidden = client.get("/v1/agent/organization", headers={"X-Narna-Device": "os-device-close-other"})
    assert hidden.json()["organization"]["name"] == ""

    asked = client.post(
        "/v1/agent/ask",
        json={
            "message": "Have the marketing agent prepare our next campaign and ask the finance agent to check whether the proposed budget is affordable.",
            "mode": "cheap",
        },
        headers=headers,
    )
    assert asked.status_code == 200, asked.text
    tasks = client.get("/v1/agent/tasks", headers=headers).json()["tasks"]
    assignees = {row.get("assignee") for row in tasks}
    assert "Marketing Agent" in assignees
    assert "Finance Agent" in assignees

    report = client.post("/v1/agent/tasks/report", headers=headers)
    assert report.status_code == 200, report.text
    assert report.json()["artifact"]["title"] == "Báo cáo việc"

    drafted = client.post(
        "/v1/agent/builder/draft",
        json={"description": "Tao agent kiem tra ngan sach"},
        headers=headers,
    )
    created = client.post(
        "/v1/agent/builder",
        json={"description": "Tao agent kiem tra ngan sach", "spec": drafted.json()["spec"]},
        headers=headers,
    )
    skill_id = created.json()["skill"]["skillId"]
    exported = client.get(f"/v1/agent/builder/{skill_id}/export", headers=headers)
    assert exported.status_code == 200, exported.text
    assert exported.json()["format"] == "narna-agent"

    blocked = client.post("/v1/agent/integrations/github/sync", headers=headers)
    assert blocked.status_code == 409

    viewer_headers = {"X-Narna-Device": "os-device-close"}
    policy = client.put("/v1/agent/action-policy", json={"requireApprovalFrom": 2}, headers=viewer_headers)
    assert policy.status_code == 200, policy.text
