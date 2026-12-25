"""AI Company templates deploy isolated instances with real departments and tasks."""

from __future__ import annotations


def _account(client, label: str) -> dict[str, str]:
    response = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['apiKey']}"}


def test_company_templates_list_and_growth_is_deployable(client):
    listed = client.get("/v1/company-templates")
    assert listed.status_code == 200, listed.text
    rows = listed.json()["templates"]
    growth = next(row for row in rows if row["templateId"] == "ai-growth-company")
    assert growth["deployable"] is True
    assert len(growth["departments"]) == 5
    marketing = next(row for row in rows if row["templateId"] == "ai-marketing-company")
    assert marketing["deployable"] is False


def test_deploy_growth_company_creates_org_chart_and_isolates_tenants(client):
    a = _account(client, "company-device-a")
    b = _account(client, "company-device-b")
    deployed = client.post(
        "/v1/companies",
        json={"templateId": "ai-growth-company", "name": "Acme Growth", "about": "Coffee brand"},
        headers=a,
    )
    assert deployed.status_code == 200, deployed.text
    company = deployed.json()["company"]
    company_id = company["companyId"]
    assert company["name"] == "Acme Growth"
    assert company["ceo"]["skillId"]
    assert len(company["departments"]) == 5
    assert all(dept.get("agentIds") for dept in company["departments"])

    hidden = client.get(f"/v1/companies/{company_id}", headers=b)
    assert hidden.status_code == 404

    blocked = client.post("/v1/companies", json={"templateId": "ai-sales-company"}, headers=a)
    assert blocked.status_code == 400


def test_ceo_delegate_creates_department_tasks(client):
    headers = _account(client, "company-device-ceo")
    company = client.post(
        "/v1/companies",
        json={"templateId": "ai-growth-company", "name": "Northwind"},
        headers=headers,
    ).json()["company"]
    objective = client.post(
        f"/v1/companies/{company['companyId']}/objectives",
        json={"title": "90-day growth plan", "detail": "Research and draft, do not publish"},
        headers=headers,
    )
    assert objective.status_code == 200, objective.text
    delegated = client.post(
        f"/v1/companies/{company['companyId']}/delegate",
        json={"objectiveId": objective.json()["objective"]["objectiveId"], "runWorkforce": False},
        headers=headers,
    )
    assert delegated.status_code == 200, delegated.text
    snap = delegated.json()["company"]
    assert len(snap["tasks"]) == 5
    assert snap["delegations"][0]["objectiveId"] == objective.json()["objective"]["objectiveId"]
    assert all("90-day growth plan" in task["title"] for task in snap["tasks"])
    research = next(row for row in snap["kpis"] if row["kpiId"] == "research-briefs")
    assert research["measuredDone"] == 0
    assert research["measuredCited"] == 0
    assert research["measuredTotal"] == 1
    task = next(row for row in snap["tasks"] if row["title"].startswith("Market Research:"))
    updated = client.patch(
        f"/v1/agent/tasks/{task['taskId']}",
        headers=headers,
        json={"status": "done", "detail": "Cited brief https://example.com/market"},
    )
    assert updated.status_code == 200, updated.text
    measured = client.get(f"/v1/companies/{company['companyId']}", headers=headers)
    assert measured.status_code == 200, measured.text
    body = measured.json()["company"]
    research_after = next(row for row in body["kpis"] if row["kpiId"] == "research-briefs")
    assert research_after["measuredDone"] == 1
    assert research_after["measuredCited"] == 1
    assert research_after["measuredValue"] == 1
    drafts = next(row for row in body["kpis"] if row["kpiId"] == "approved-drafts")
    assert drafts["measuredDone"] == 0
    assert body["sales"]["available"] in {True, False}
    if not body["sales"]["available"]:
        assert body["sales"]["revenue"] is None


def test_custom_company_builder(client):
    headers = _account(client, "company-device-custom")
    created = client.post(
        "/v1/companies",
        json={"name": "Studio Ops", "industry": "services", "departments": ["Ops", "Support"]},
        headers=headers,
    )
    assert created.status_code == 200, created.text
    company = created.json()["company"]
    assert company["custom"] is True
    assert [dept["name"] for dept in company["departments"]] == ["Ops", "Support"]


def test_company_department_assignment_and_delete_stay_inside_the_tenant(client):
    owner = _account(client, "company-org-owner")
    other = _account(client, "company-org-other")
    company = client.post("/v1/companies/ensure", headers=owner).json()["company"]
    company_id = company["companyId"]
    created = client.post(
        f"/v1/companies/{company_id}/departments",
        json={"name": "Customer Support"},
        headers=owner,
    )
    assert created.status_code == 200, created.text
    department_id = created.json()["department"]["departmentId"]
    skill_id = company["departments"][0]["agentIds"][0]
    assigned = client.patch(
        f"/v1/companies/{company_id}/departments/{department_id}",
        json={"agentIds": [skill_id], "headSkillId": skill_id, "name": "Support"},
        headers=owner,
    )
    assert assigned.status_code == 200, assigned.text
    support = next(row for row in assigned.json()["company"]["departments"] if row["departmentId"] == department_id)
    assert support["name"] == "Support"
    assert skill_id in support["agentIds"]
    assert support["headSkillId"] == skill_id

    hidden = client.patch(
        f"/v1/companies/{company_id}/departments/{department_id}",
        json={"name": "Stolen"},
        headers=other,
    )
    assert hidden.status_code == 404

    removed = client.delete(f"/v1/companies/{company_id}/departments/{department_id}", headers=owner)
    assert removed.status_code == 200, removed.text
    assert all(row["departmentId"] != department_id for row in removed.json()["company"]["departments"])

    blocked = client.delete(f"/v1/companies/{company_id}", headers=owner)
    assert blocked.status_code == 400

    extra = client.post("/v1/companies", json={"name": "Second desk", "departments": ["Ops"]}, headers=owner).json()["company"]
    deleted = client.delete(f"/v1/companies/{extra['companyId']}", headers=owner)
    assert deleted.status_code == 200, deleted.text
    missing = client.get(f"/v1/companies/{extra['companyId']}", headers=owner)
    assert missing.status_code == 404
    foreign = client.delete(f"/v1/companies/{company_id}", headers=other)
    assert foreign.status_code == 404
