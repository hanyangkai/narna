"""Customize APIs stay inside one account and reject a stale draft."""

from __future__ import annotations


def _account(client, label: str) -> dict[str, str]:
    response = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['apiKey']}"}


def _first(client, headers):
    listed = client.get("/v1/employees", headers=headers)
    assert listed.status_code == 200, listed.text
    employee_id = listed.json()["employees"][0]["employeeId"]
    detail = client.get(f"/v1/employees/{employee_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    return detail.json()


def test_basic_draft_publish_and_stale_save(client):
    headers = _account(client, "customize-owner")
    detail = _first(client, headers)
    employee_id = detail["employee"]["employeeId"]
    saved = client.patch(
        f"/v1/employees/{employee_id}/draft",
        json={"baseVersion": detail["baseVersion"], "profile": {"name": "Mai", "tone": "short"}, "rules": {"requireApprovalFrom": 2}},
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    live = client.get(f"/v1/employees/{employee_id}", headers=headers).json()
    assert live["employee"]["profile"]["name"] != "Mai" or live["effective"]["name"] != "Mai"
    assert live["effective"]["name"] == detail["employee"]["profile"]["name"]
    stale = client.patch(
        f"/v1/employees/{employee_id}/draft",
        json={"baseVersion": detail["baseVersion"], "profile": {"name": "Other"}},
        headers=headers,
    )
    assert stale.status_code == 409
    published = client.post(f"/v1/employees/{employee_id}/publish", headers=headers)
    assert published.status_code == 200, published.text
    assert published.json()["effective"]["name"] == "Mai"
    versions = client.get(f"/v1/employees/{employee_id}/versions", headers=headers)
    assert versions.status_code == 200
    restored = client.post(f"/v1/employees/{employee_id}/versions/1/restore", headers=headers)
    assert restored.status_code == 200, restored.text
    assert restored.json()["effective"]["name"] == detail["employee"]["profile"]["name"]


def test_preview_has_no_side_effects_and_other_account_is_denied(client):
    owner = _account(client, "customize-preview")
    other = _account(client, "customize-other")
    detail = _first(client, owner)
    employee_id = detail["employee"]["employeeId"]
    preview = client.post(f"/v1/employees/{employee_id}/preview", json={"message": "Send the customer email"}, headers=owner)
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["published"]["executedTools"] == []
    assert body["draft"]["executedTools"] == []
    assert body["sideEffects"] == []
    hidden = client.patch(
        f"/v1/employees/{employee_id}/draft",
        json={"baseVersion": detail["baseVersion"], "profile": {"name": "Stolen"}},
        headers=other,
    )
    assert hidden.status_code == 404
    archived = client.delete(f"/v1/employees/{employee_id}", headers=owner)
    assert archived.status_code == 200, archived.text
    restored = client.post(f"/v1/employees/{employee_id}/unarchive", headers=owner)
    assert restored.status_code == 200, restored.text
    assert restored.json()["employee"]["status"] == "active"
