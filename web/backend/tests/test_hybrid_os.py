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
