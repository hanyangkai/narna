"""Providers list a service with a price, and only while listings are on does the finder offer it."""

from __future__ import annotations

import pytest

from app import service_api

OFFER = {
    "name": "Cô Lan", "service": "Trông trẻ ban đêm", "area": "Hà Nội", "about": "10 năm kinh nghiệm", "priceFrom": 350000,
    "priceTo": 450000, "unit": "night", "phone": "0912 345 678", "agreePublic": True,
}


@pytest.fixture()
def account(client, monkeypatch):
    monkeypatch.setenv("NARNA_SERVICE_LISTINGS_ENABLED", "1")
    return _account(client, "provider")


def _account(client, label: str) -> dict[str, str]:
    response = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['apiKey']}"}


def test_a_listing_is_found_by_need_and_area(client, account):
    added = client.post("/v1/services", json=OFFER, headers=account)
    assert added.status_code == 200, added.text
    assert added.json()["service"]["price"] == "350.000 – 450.000đ/đêm"

    found = service_api.matching_listings("người trông trẻ ban đêm", "quận Cầu Giấy, Hà Nội")
    assert [row["name"] for row in found] == ["Cô Lan"]
    assert found[0]["from"] == "narna" and found[0]["prices"] == ["350.000 – 450.000đ/đêm"]
    assert service_api.matching_listings("người trông trẻ ban đêm", "TPHCM") == []
    assert service_api.matching_listings("thợ sửa máy lạnh", "Hà Nội") == []


def test_off_by_default(client, account, monkeypatch):
    client.post("/v1/services", json=OFFER, headers=account)
    monkeypatch.delenv("NARNA_SERVICE_LISTINGS_ENABLED")
    assert client.post("/v1/services", json=OFFER, headers=account).status_code == 404
    assert client.get("/v1/services/mine", headers=account).json()["enabled"] is False
    assert service_api.matching_listings("trông trẻ ban đêm", "Hà Nội") == []


@pytest.mark.parametrize(
    "change",
    [
        {"agreePublic": False}, {"name": " "}, {"priceFrom": 5}, {"priceFrom": "350000"}, {"priceTo": 100000}, {"unit": "x"},
        {"phone": "123"}, {"phone": ""}, {"link": "http://a.vn"}, {"link": "javascript:alert(1)"}, {"link": "https://a.vn/) ["},
    ],
)
def test_refuses_a_bad_listing(client, account, change):
    assert client.post("/v1/services", json={**OFFER, **change}, headers=account).status_code == 400


def test_a_price_can_be_left_out(client, account):
    body = {key: value for key, value in OFFER.items() if key not in {"priceFrom", "priceTo"}}
    client.post("/v1/services", json=body, headers=account)
    assert service_api.matching_listings("trông trẻ ban đêm", "HN")[0]["prices"] == []


def test_only_the_owner_removes_it_and_there_is_a_limit(client, account):
    service_id = client.post("/v1/services", json=OFFER, headers=account).json()["service"]["id"]
    other = _account(client, "someone")
    assert client.delete(f"/v1/services/{service_id}", headers=other).status_code == 404
    assert client.get("/v1/services/mine", headers=other).json()["services"] == []
    assert client.delete(f"/v1/services/{service_id}", headers=account).status_code == 200
    codes = [client.post("/v1/services", json=OFFER, headers=account).status_code for _ in range(11)]
    assert codes == [200] * 10 + [400]


def test_deleting_the_account_removes_its_listings(client, account):
    client.post("/v1/services", json=OFFER, headers=account)
    assert client.delete("/v1/auth/account", headers=account).status_code == 200
    assert service_api.matching_listings("trông trẻ ban đêm", "Hà Nội") == []
