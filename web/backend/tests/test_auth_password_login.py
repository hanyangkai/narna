"""Email + password login for shop dashboard."""

from __future__ import annotations


def test_set_password_and_login_issues_api_key(client, owner, db):
    from app.models import Organization

    org = db.get(Organization, owner["org_id"])
    org.email = "owner-pass@example.com"
    db.add(org)
    db.commit()

    bad = client.post("/v1/auth/login", json={"email": "owner-pass@example.com", "password": "short"})
    assert bad.status_code == 401

    set_r = client.post(
        "/v1/auth/password",
        json={"password": "ReviewerDemoPass!234"},
        headers=owner["headers"],
    )
    assert set_r.status_code == 200 and set_r.json()["hasPassword"] is True

    login = client.post(
        "/v1/auth/login",
        json={"email": "owner-pass@example.com", "password": "ReviewerDemoPass!234"},
    )
    assert login.status_code == 200
    body = login.json()
    assert body["apiKey"].startswith("uap_live_")
    me = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {body['apiKey']}"})
    assert me.status_code == 200 and me.json()["email"] == "owner-pass@example.com"
    assert me.json()["hasPassword"] is True
