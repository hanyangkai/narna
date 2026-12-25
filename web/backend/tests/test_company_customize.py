"""Company customize APIs stay inside one account."""

from __future__ import annotations


def _account(client, label: str) -> dict[str, str]:
    response = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['apiKey']}"}


def test_company_customize_and_cross_account_denial(client):
    owner = _account(client, "company-customize")
    other = _account(client, "company-customize-other")
    listed = client.get("/v1/companies", headers=owner)
    assert listed.status_code == 200, listed.text
    company_id = listed.json()["companies"][0]["companyId"]
    current = client.get(f"/v1/companies/{company_id}/customization", headers=owner)
    assert current.status_code == 200, current.text
    saved = client.patch(
        f"/v1/companies/{company_id}/customization/draft",
        json={"baseVersion": current.json()["baseVersion"], "brand": {"voice": "warm"}, "rules": {"blockedTools": ["memory_search"]}},
        headers=owner,
    )
    assert saved.status_code == 200, saved.text
    published = client.post(f"/v1/companies/{company_id}/customization/publish", headers=owner)
    assert published.status_code == 200, published.text
    assert published.json()["published"]["brand"]["voice"] == "warm"
    template = client.post(f"/v1/companies/{company_id}/save-as-template", headers=owner)
    assert template.status_code == 200, template.text
    blob = template.text
    for banned in ("documents", "connections", "members", "apiKey", "token"):
        assert banned not in blob
    hidden = client.get(f"/v1/companies/{company_id}/customization", headers=other)
    assert hidden.status_code == 404
    notes = current.json().get("approvalPolicyNotes")
    assert isinstance(notes, list)
