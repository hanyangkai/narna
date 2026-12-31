"""Cloud APIs for the remaining next-gen workspace surfaces."""

from __future__ import annotations


def _account(client, label: str) -> dict[str, str]:
    response = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['apiKey']}"}

import time


def test_tasks_knowledge_and_tenant_isolation(client):
    a = _account(client, "os-device-a")
    b = _account(client, "os-device-b")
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
    doc_id = doc.json()["document"]["docId"]
    blocked = client.delete(f"/v1/agent/knowledge/documents/{doc_id}", headers=b)
    assert blocked.status_code == 404
    removed = client.delete(f"/v1/agent/knowledge/documents/{doc_id}", headers=a)
    assert removed.status_code == 200, removed.text
    gone = client.get("/v1/agent/knowledge/documents", params={"q": "chiến dịch"}, headers=a)
    assert gone.json()["count"] == 0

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
    headers = _account(client, "os-device-gov")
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
    viewer = _account(client, "os-device-viewer")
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
    headers = _account(client, "os-device-job")
    created = client.post(
        "/v1/agent/ask/jobs",
        json={"message": "Tóm tắt hôm nay"},
        headers=headers,
    )
    assert created.status_code == 200, created.text
    job_id = created.json()["job"]["jobId"]
    status = None
    for _ in range(80):
        got = client.get(f"/v1/agent/ask/jobs/{job_id}", headers=headers)
        assert got.status_code == 200
        status = got.json()["job"]["status"]
        if status in {"done", "error", "cancelled"}:
            break
        time.sleep(0.1)
    assert status == "done", got.text
    from uap.agent_skills import SkillStore

    from app.tenants import tenant_workspace

    org_id = client.get("/v1/auth/me", headers=headers).json()["orgId"]
    assert SkillStore(tenant_workspace(org_id)).get("biz-tin-tuyen")


def test_builder_policy_insights_and_workspace_delete(client):
    headers = _account(client, "os-device-finish")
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
    headers = _account(client, "os-device-close")
    saved = client.put(
        "/v1/agent/organization",
        json={"name": "Narna Co", "industry": "Phần mềm", "timezone": "Asia/Saigon", "budgetUsd": 25},
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    loaded = client.get("/v1/agent/organization", headers=headers)
    assert loaded.json()["organization"]["name"] == "Narna Co"
    assert loaded.json()["organization"]["timezone"] == "Asia/Saigon"

    hidden = client.get("/v1/agent/organization", headers=_account(client, "os-device-close-other"))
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

    policy = client.put("/v1/agent/action-policy", json={"requireApprovalFrom": 2}, headers=headers)
    assert policy.status_code == 200, policy.text


def test_auto_json_export_webhook_and_deadlines(client):
    headers = _account(client, "os-device-debt")
    asked = client.post(
        "/v1/agent/ask",
        json={"message": "xin chào", "mode": "auto", "responseFormat": "json"},
        headers=headers,
    )
    assert asked.status_code == 200, asked.text
    body = asked.json()
    assert body["mode"] == "cheap"
    assert body["structuredValid"] is True
    assert isinstance(body["latencyMs"], int)

    created = client.post(
        "/v1/agent/tasks",
        json={"title": "Gọi lại khách", "dueAt": "2099-01-02T00:00:00Z"},
        headers=headers,
    )
    assert created.status_code == 200, created.text
    command = client.get("/v1/agent/command-center", headers=headers)
    assert command.status_code == 200, command.text
    assert any(row["title"] == "Gọi lại khách" for row in command.json()["openTasks"])
    assert any(row["title"] == "Gọi lại khách" for row in command.json()["upcomingDeadlines"])

    exported = client.get("/v1/agent/workspace/export", headers=headers)
    assert exported.status_code == 200, exported.text
    assert exported.content[:2] == b"PK"
    assert b"oauth-tokens.json" not in exported.content

    workflow = client.post(
        "/v1/agent/workflows",
        json={
            "name": "Deal",
            "nodes": [
                {"type": "trigger", "title": "Sự kiện", "prompt": "event:deal.won", "event": "deal.won"},
                {"type": "task", "title": "Việc", "prompt": "Gọi khách"},
            ],
        },
        headers=headers,
    )
    assert workflow.status_code == 200, workflow.text
    hook = client.post("/v1/agent/webhooks", json={"name": "CRM", "event": "deal.won"}, headers=headers)
    assert hook.status_code == 200, hook.text
    secret = hook.json()["webhook"]["secret"]
    path = hook.json()["webhook"]["path"]
    denied = client.post(path, headers={"X-Narna-Hook-Secret": "wrong"})
    assert denied.status_code == 401
    fired = client.post(path, headers={"X-Narna-Hook-Secret": secret})
    assert fired.status_code == 200, fired.text
    assert fired.json()["count"] >= 1
    listed = client.get("/v1/agent/webhooks", headers=headers)
    assert listed.status_code == 200
    assert "secret" not in listed.json()["webhooks"][0]


def test_owed_pins_archive_security_and_thinking(client):
    headers = _account(client, "os-device-owed")
    asked = client.post("/v1/agent/ask", json={"message": "xin chào", "thinking": True}, headers=headers)
    assert asked.status_code == 200, asked.text
    assert asked.json()["thinkingRequested"] is True
    assert asked.json()["thinkingApplied"] is False

    session_id = asked.json()["sessionId"]
    organized = client.patch(
        f"/v1/agent/sessions/{session_id}",
        json={"folder": "Q1", "archived": True},
        headers=headers,
    )
    assert organized.status_code == 200, organized.text
    hidden = client.get("/v1/agent/sessions", headers=headers)
    assert all(row["sessionId"] != session_id for row in hidden.json()["sessions"])
    shown = client.get("/v1/agent/sessions", params={"archived": True, "folder": "Q1"}, headers=headers)
    assert any(row["sessionId"] == session_id for row in shown.json()["sessions"])

    pins = client.put("/v1/agent/pins", json={"agents": ["skill_a"], "projects": ["proj_a"]}, headers=headers)
    assert pins.status_code == 200, pins.text
    assert pins.json()["pins"]["projects"] == ["proj_a"]

    security = client.get("/v1/agent/security", headers=headers)
    assert security.status_code == 200, security.text
    assert "encryptionAtRest" in security.json()

    evaluation = client.get("/v1/agent/evaluations", headers=headers)
    assert evaluation.status_code == 200, evaluation.text
    assert "verifiedOutcomes" in evaluation.json()
    assert "averageLatencyMs" in evaluation.json()

    audit = client.get("/v1/agent/audit", headers=headers)
    events = [row for row in audit.json()["events"] if row.get("kind") == "ask.completed"]
    assert events
    assert "tools" in (events[-1].get("payload") or {})


def test_org_switch_disable_and_connector_settings(client):
    owner = _account(client, "os-device-switch-owner")
    guest = _account(client, "os-device-switch-guest")
    created = client.post("/v1/agent/tasks", json={"title": "Viec chu nha"}, headers=owner)
    assert created.status_code == 200, created.text
    invite = client.post("/v1/agent/members/invites", json={"role": "member"}, headers=owner)
    assert invite.status_code == 200, invite.text
    joined = client.post("/v1/agent/members/join", json={"token": invite.json()["invite"]["token"]}, headers=guest)
    assert joined.status_code == 200, joined.text
    seen = client.get("/v1/agent/tasks", headers=guest)
    assert any(row["title"] == "Viec chu nha" for row in seen.json()["tasks"])

    orgs = client.get("/v1/agent/organizations", headers=guest)
    assert orgs.status_code == 200, orgs.text
    home = next(row for row in orgs.json()["organizations"] if row["home"])
    switched = client.post("/v1/agent/organizations/active", json={"orgId": home["orgId"]}, headers=guest)
    assert switched.status_code == 200, switched.text
    hidden = client.get("/v1/agent/tasks", headers=guest)
    assert all(row["title"] != "Viec chu nha" for row in hidden.json()["tasks"])
    back = client.post("/v1/agent/organizations/active", json={"orgId": joined.json()["orgId"]}, headers=guest)
    assert back.status_code == 200, back.text
    again = client.get("/v1/agent/tasks", headers=guest)
    assert any(row["title"] == "Viec chu nha" for row in again.json()["tasks"])

    denied = client.post("/v1/agent/organizations/active", json={"orgId": 999999}, headers=guest)
    assert denied.status_code in {403, 404}

    skill = client.post("/v1/agent/skills", json={"name": "Ops", "body": "Lam viec"}, headers=owner)
    assert skill.status_code == 200, skill.text
    skill_id = skill.json()["skill"]["skillId"]
    disabled = client.patch(f"/v1/agent/control/{skill_id}", json={"disabled": True}, headers=owner)
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["agent"]["disabled"] is True
    blocked = client.post("/v1/agent/ask", json={"message": "xin chao", "skillId": skill_id}, headers=owner)
    assert blocked.status_code >= 400

    settings = client.put(
        "/v1/agent/integrations/sheets/settings",
        json={"spreadsheetId": "sheet-abc"},
        headers=owner,
    )
    assert settings.status_code == 200, settings.text
    assert settings.json()["settings"]["spreadsheetId"] == "sheet-abc"
    missing = client.post("/v1/agent/integrations/sheets/sync", headers=owner)
    assert missing.status_code == 409
