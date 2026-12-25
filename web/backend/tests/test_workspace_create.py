"""An account owner can create and switch workspaces."""


def _account(client, label: str) -> dict[str, str]:
    response = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['apiKey']}"}


def test_owner_creates_and_opens_another_workspace(client):
    headers = _account(client, "workspace-owner")
    created = client.post("/v1/agent/organizations", json={"name": "Xưởng hai"}, headers=headers)
    assert created.status_code == 200, created.text
    org_id = created.json()["organization"]["orgId"]

    listed = client.get("/v1/agent/organizations", headers=headers)
    assert listed.status_code == 200, listed.text
    names = {row["name"] for row in listed.json()["organizations"]}
    assert "Xưởng hai" in names
    assert listed.json()["activeOrgId"] == org_id

    home = next(row for row in listed.json()["organizations"] if row["home"])
    switched = client.post("/v1/agent/organizations/active", json={"orgId": home["orgId"]}, headers=headers)
    assert switched.status_code == 200, switched.text
    back = client.get("/v1/agent/organizations", headers=headers)
    assert back.json()["activeOrgId"] == home["orgId"]
