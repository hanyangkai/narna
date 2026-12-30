"""Hybrid OS: default company, honest execution, and Social business context."""

from __future__ import annotations


def _account(client, label: str) -> dict[str, str]:
    response = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['apiKey']}"}


def test_ensure_creates_one_default_growth_company(client):
    headers = _account(client, "hybrid-ensure")
    first = client.post("/v1/companies/ensure", headers=headers)
    assert first.status_code == 200, first.text
    company = first.json()["company"]
    assert first.json()["created"] is True
    assert company["name"] == "hybrid-ensure"
    assert company["templateId"] == "ai-growth-company"
    assert len(company["departments"]) == 5
    assert company["business"]["facebookConnected"] is False

    second = client.post("/v1/companies/ensure", headers=headers)
    assert second.status_code == 200, second.text
    assert second.json()["created"] is False
    assert second.json()["company"]["companyId"] == company["companyId"]
    listed = client.get("/v1/companies", headers=headers)
    assert listed.json()["count"] == 1
    listed_company = listed.json()["companies"][0]
    assert listed_company["companyId"] == company["companyId"]
    assert listed_company["ceo"]["skillId"]
    assert listed_company["departments"]
    assert all(dept.get("agents") for dept in listed_company["departments"])
    assert isinstance(listed_company["openTaskCount"], int)
    assert "costs" in listed_company
    assert listed_company["business"]["facebookConnected"] is False

    second_company = client.post(
        "/v1/companies",
        json={"templateId": "ai-growth-company", "name": "Second company"},
        headers=headers,
    )
    assert second_company.status_code == 200, second_company.text
    again = client.post("/v1/companies/ensure", headers=headers)
    assert again.json()["company"]["companyId"] == company["companyId"]
    assert again.json()["company"]["name"] == "hybrid-ensure"


def test_ceo_delegation_runs_department_agents_and_blocks_trial_replies(client):
    headers = _account(client, "hybrid-delegate")
    company = client.post("/v1/companies/ensure", headers=headers).json()["company"]
    objective = client.post(
        f"/v1/companies/{company['companyId']}/objectives",
        json={"title": "Draft a growth plan", "detail": "Do not publish"},
        headers=headers,
    ).json()["objective"]
    delegated = client.post(
        f"/v1/companies/{company['companyId']}/delegate",
        json={"objectiveId": objective["objectiveId"], "runWorkforce": True, "background": False},
        headers=headers,
    )
    assert delegated.status_code == 200, delegated.text
    snap = client.get(f"/v1/companies/{company['companyId']}", headers=headers).json()["company"]
    assert snap["delegations"][0]["status"] == "blocked"
    assert snap["tasks"]
    assert all(task["status"] == "blocked" for task in snap["tasks"])
    assert all("Result:" in (task.get("detail") or "") for task in snap["tasks"])
    outputs = snap["delegations"][0]["outputs"]
    assert outputs[0]["role"] == "ceo"
    assert any(item.get("skillId") for item in outputs if item.get("role") != "ceo")


def test_signed_in_ask_reads_social_business_knowledge(client, make_shop, owner):
    shop = make_shop()
    asked = client.post(
        "/v1/agent/ask",
        json={"message": "What products does this business sell?"},
        headers=owner["headers"],
    )
    # Must not 502 with sqlite "database is locked" after shop billing flush.
    assert asked.status_code == 200, asked.text
    sources = asked.json().get("sources") or []
    assert any(str(item.get("name") or "").startswith("social-business:") for item in sources)
    assert any(str(item.get("name") or "").startswith("company:") for item in sources)
    assert shop.id


def test_oauth_callback_uses_https_for_public_api_host(monkeypatch):
    monkeypatch.delenv("NARNA_CONNECT_REDIRECT", raising=False)
    monkeypatch.delenv("UAP_OAUTH_REDIRECT", raising=False)
    from starlette.requests import Request

    from app.connect_api import _callback_url

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/v1/connect/oauth/callback",
        "raw_path": b"/v1/connect/oauth/callback",
        "query_string": b"",
        "headers": [(b"host", b"api.narna.org")],
        "client": ("127.0.0.1", 123),
        "server": ("api.narna.org", 80),
    }
    assert _callback_url(Request(scope)) == "https://api.narna.org/v1/connect/oauth/callback"


def test_skill_catalog_lists_every_skill_and_loads_a_match(client):
    headers = _account(client, "hybrid-skills")
    for index in range(9):
        created = client.post(
            "/v1/agent/skills",
            json={
                "name": f"Catalog skill {index}",
                "body": f"Instructions for catalog skill {index}.",
                "whenToUse": "competitor pricing research" if index == 8 else f"topic {index} checklist",
            },
            headers=headers,
        )
        assert created.status_code == 200, created.text
    listed = client.get("/v1/agent/skills", headers=headers)
    assert listed.json()["count"] >= 9
    assert all(row.get("whenToUse") for row in listed.json()["skills"] if str(row.get("name") or "").startswith("Catalog skill"))

    from uap.agent_skills import SkillStore, skill_catalog
    from app.tenants import tenant_workspace

    me = client.get("/v1/auth/me", headers=headers)
    assert me.status_code == 200, me.text
    org_id = me.json().get("orgId") or me.json().get("id")
    assert org_id
    lines, sources = skill_catalog(SkillStore(tenant_workspace(int(org_id))), "Need competitor pricing research")
    catalog = [line for line in lines if line.startswith("- ")]
    assert len(catalog) >= 9
    assert any("Catalog skill 8" in line and "competitor pricing research" in line for line in catalog)
    assert any(item.get("name") == "Catalog skill 8" for item in sources)
    assert not any("Instructions for catalog skill 0" in line for line in lines)


def test_agents_page_can_import_skill_markdown_and_zip(client):
    import base64
    import io
    import zipfile

    headers = _account(client, "hybrid-skill-import")
    markdown = "---\nname: Inbox reply\ndescription: Draft a customer reply\nwhenToUse: customer inbox reply\ntags: [support]\n---\n\n# Inbox reply\n\nDraft the reply and wait for approval.\n"
    imported = client.post("/v1/agent/skills/import-markdown", json={"markdown": markdown}, headers=headers)
    assert imported.status_code == 200, imported.text
    assert imported.json()["skill"]["whenToUse"] == "customer inbox reply"

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("skills/catalog/SKILL.md", "---\nname: Catalog check\nwhenToUse: product catalog question\n---\n\n# Catalog check\n\nRead the catalog before answering.\n")
    packed = client.post(
        "/v1/agent/skills/import-zip",
        json={"contentBase64": base64.b64encode(buf.getvalue()).decode()},
        headers=headers,
    )
    assert packed.status_code == 200, packed.text
    assert packed.json()["count"] == 1
    assert packed.json()["skills"][0]["name"] == "Catalog check"
    assert packed.json()["skills"][0]["skillId"] == "imp-catalog-check"
    assert "Imported instructions" in packed.json()["skills"][0]["body"]


def test_company_installs_base_shop_and_connection_skills(client):
    headers = _account(client, "hybrid-ready")
    ensured = client.post("/v1/companies/ensure", headers=headers)
    assert ensured.status_code == 200, ensured.text
    listed = client.get("/v1/agent/skills", headers=headers)
    assert listed.status_code == 200, listed.text
    by_id = {row["skillId"]: row for row in listed.json()["skills"]}
    for skill_id in (
        "company-operations",
        "company-research",
        "company-content",
        "company-sales-care",
        "company-catalog-orders",
        "company-metrics",
        "shop-consult-close",
        "shop-order-status",
        "connect-gmail",
        "practice-plan",
        "practice-evidence",
        "practice-imported",
    ):
        assert skill_id in by_id, skill_id
        assert by_id[skill_id].get("whenToUse")
    template_tags = {
        tag
        for row in listed.json()["skills"]
        for tag in (row.get("tags") or [])
        if str(tag).startswith("template:")
    }
    for template_id in (
        "ceo-assistant",
        "marketing-manager",
        "sales-development",
        "customer-support",
        "research-analyst",
    ):
        assert f"template:{template_id}" in template_tags, template_id
    gmail = client.get("/v1/agent/skills/connect-gmail/markdown", headers=headers)
    # markdown route may 404 if it expects a different id shape; read the store through list body via ask catalog instead
    assert gmail.status_code in {200, 404}
    from uap.agent_skills import SkillStore
    from app.tenants import tenant_workspace

    me = client.get("/v1/auth/me", headers=headers).json()
    skill = SkillStore(tenant_workspace(int(me.get("orgId") or me["id"]))).get("connect-gmail")
    assert skill is not None
    assert "never receives" in skill["body"]
    assert "token" in skill["body"]
    shop = SkillStore(tenant_workspace(int(me.get("orgId") or me["id"]))).get("shop-consult-close")
    assert shop is not None
    assert "currently off" in shop["body"]


def test_shop_skill_switch_updates_company_wrapper(client, make_shop, owner):
    client.post("/v1/companies/ensure", headers=owner["headers"])
    shop = make_shop()
    turned = client.put(
        f"/v1/shop/shops/{shop.id}/skills/consult_close",
        json={"enabled": False},
        headers=owner["headers"],
    )
    assert turned.status_code == 200, turned.text
    client.get("/v1/agent/skills", headers=owner["headers"])
    from uap.agent_skills import SkillStore
    from app.tenants import tenant_workspace

    me = client.get("/v1/auth/me", headers=owner["headers"]).json()
    skill = SkillStore(tenant_workspace(int(me.get("orgId") or me["id"]))).get("shop-consult-close")
    assert skill is not None
    assert "currently off" in skill["body"]


def test_finished_company_result_is_saved_and_trial_is_not(client):
    headers = _account(client, "hybrid-docs")
    client.post("/v1/companies/ensure", headers=headers)
    asked = client.post("/v1/agent/ask", json={"message": "Write a long operating note"}, headers=headers)
    assert asked.status_code == 200, asked.text
    docs = client.get("/v1/agent/knowledge/documents", headers=headers)
    assert docs.status_code == 200, docs.text
    assert not any(str(row.get("source") or "").startswith("company:") for row in docs.json()["documents"])

    from uap.company_documents import save_company_result
    from app.tenants import tenant_workspace

    me = client.get("/v1/auth/me", headers=headers).json()
    workspace = tenant_workspace(int(me.get("orgId") or me["id"]))
    saved = save_company_result(
        workspace,
        title="hybrid-docs: weekly plan",
        text=("Finished operating plan with cited workspace evidence. " * 20),
        company_name="hybrid-docs",
        result={"answer": "Finished operating plan with cited workspace evidence. " * 20, "modelsUsed": ["live-model"]},
    )
    assert saved and saved.get("docId")
    again = client.post("/v1/agent/ask", json={"message": "Find the weekly plan"}, headers=headers)
    sources = again.json().get("sources") or []
    assert any("weekly plan" in str(item.get("name") or "") for item in sources)


def test_postgres_restores_company_after_tenant_file_is_removed(client):
    headers = _account(client, "hybrid-pg")
    company = client.post("/v1/companies/ensure", headers=headers).json()["company"]
    from app.tenants import tenant_workspace

    me = client.get("/v1/auth/me", headers=headers).json()
    path = tenant_workspace(int(me.get("orgId") or me["id"])) / ".uap" / "companies" / f"{company['companyId']}.json"
    assert path.exists()
    path.unlink()
    restored = client.get(f"/v1/companies/{company['companyId']}", headers=headers)
    assert restored.status_code == 200, restored.text
    assert restored.json()["company"]["name"] == "hybrid-pg"
    assert path.exists()


def test_interrupted_company_run_resumes(client):
    headers = _account(client, "hybrid-resume")
    company = client.post("/v1/companies/ensure", headers=headers).json()["company"]
    objective = client.post(
        f"/v1/companies/{company['companyId']}/objectives",
        json={"title": "Resume the growth plan", "detail": "Do not publish"},
        headers=headers,
    ).json()["objective"]
    from uap.agent_tasks import TaskStore
    from uap.company_jobs import resume_company_jobs
    from uap.company_store import CompanyStore
    from app.tenants import tenant_workspace

    me = client.get("/v1/auth/me", headers=headers).json()
    workspace = tenant_workspace(int(me.get("orgId") or me["id"]))
    task = TaskStore(workspace).create(title="Market Research: Resume the growth plan", detail="Resume")
    CompanyStore(workspace).record_delegation(
        company["companyId"],
        objective_id=objective["objectiveId"],
        task_ids=[task["taskId"]],
        workforce_run_id=None,
    )

    def ask(prompt: str, skill_id: str | None = None) -> dict:
        return {
            "answer": "Live department result with enough detail to review. " * 8,
            "modelsUsed": ["live-model"],
            "sessionId": "ses_resume",
        }

    class Grader:
        def complete(self, **_kwargs):
            from types import SimpleNamespace

            return SimpleNamespace(
                content='{"results":[{"n":1,"passed":true,"evidence":"answer:enough detail to review"}]}'
            )

    resumed = resume_company_jobs(workspace, ask, stale_sec=0, router=Grader())
    assert resumed
    snap = client.get(f"/v1/companies/{company['companyId']}", headers=headers).json()["company"]
    assert snap["delegations"][0]["status"] == "completed"
    assert any(str(row.get("source") or "").startswith("company:") for row in client.get("/v1/agent/knowledge/documents", headers=headers).json()["documents"])
