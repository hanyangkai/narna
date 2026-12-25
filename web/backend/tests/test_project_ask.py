"""Project ask stays inside the signed-in account."""

from __future__ import annotations


def _account(client, label: str) -> dict[str, str]:
    response = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['apiKey']}"}


def test_project_ask_rejects_another_account(client):
    owner = _account(client, "project-ask-owner")
    created = client.post(
        "/v1/agent/projects",
        json={"name": "Alpha", "goal": "Ship the alpha brief", "instructions": "Use alpha notes"},
        headers=owner,
    )
    assert created.status_code == 200, created.text
    project = created.json()["project"]
    assert project["goal"] == "Ship the alpha brief"
    assert project["instructions"] == "Use alpha notes"

    asked = client.post(
        "/v1/agent/ask",
        json={"message": "What is the goal?", "projectId": project["projectId"], "mode": "cheap"},
        headers=owner,
    )
    assert asked.status_code == 200, asked.text

    other = _account(client, "project-ask-other")
    denied = client.post(
        "/v1/agent/ask",
        json={"message": "What is the goal?", "projectId": project["projectId"], "mode": "cheap"},
        headers=other,
    )
    assert denied.status_code == 404
    assert "Ship the alpha brief" not in denied.text

    patched = client.patch(
        f"/v1/agent/projects/{project['projectId']}",
        json={"goal": "stolen"},
        headers=other,
    )
    assert patched.status_code == 404
