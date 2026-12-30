"""Visitors send rows through a shared app. Private lists stay between a visitor and the owner."""

from __future__ import annotations

import pytest

from uap.agent_artifacts import ArtifactStore
from uap.workspace_ops import NotificationStore

from app import shared_app_data
from app.tenants import tenant_workspace

PAGE = (
    '<!doctype html><html><head><meta name="narna-data" content="orders:private, votes:shared"></head><body>x</body></html>'
)
LAN, MINH = {"X-Narna-Visitor": "a" * 32}, {"X-Narna-Visitor": "b" * 32}


@pytest.fixture(autouse=True)
def fresh_limit(monkeypatch):
    monkeypatch.setattr(shared_app_data, "_adds", shared_app_data.build_rate_limiter(limit_per_min=20))


@pytest.fixture()
def app_id(client, owner):
    made = ArtifactStore(tenant_workspace(owner["org_id"])).save(title="Đặt bánh", text=PAGE, kind="html")
    return client.post("/v1/apps", json={"artifactId": made["artifactId"]}, headers=owner["headers"]).json()["app"]["id"]


def _add(client, app_id, name, row, who=LAN):
    return client.post(f"/a/{app_id}/data/{name}", json={"row": row}, headers=who)


def test_reads_the_lists_that_the_page_names():
    assert shared_app_data.collections(PAGE) == {"orders": "private", "votes": "shared"}
    assert shared_app_data.collections("<html></html>") == {}
    assert shared_app_data.collections('<meta content="a:public, B:shared" name="narna-data">') == {"b": "shared"}


def test_a_private_list_shows_each_visitor_only_their_rows(client, app_id, owner):
    _add(client, app_id, "orders", {"tên": "Lan", "sđt": "0912345678"})
    _add(client, app_id, "orders", {"tên": "Minh"}, MINH)
    mine = client.get(f"/a/{app_id}/data/orders", headers=LAN).json()["rows"]
    assert [row["data"]["tên"] for row in mine] == ["Lan"]
    all_rows = client.get(f"/v1/apps/{app_id}/rows", headers=owner["headers"]).json()
    assert all_rows["total"] == 2 and all_rows["rows"][0]["data"]["tên"] == "Minh"
    notes = NotificationStore(tenant_workspace(owner["org_id"])).list_notifications()
    assert len([note for note in notes if note["kind"] == "app"]) == 1
    assert "Người tạo app xem được" in client.get(f"/a/{app_id}").text


def test_everyone_sees_a_shared_list_and_removes_only_their_own(client, app_id):
    row_id = _add(client, app_id, "votes", {"món": "phở"}).json()["row"]["id"]
    seen = client.get(f"/a/{app_id}/data/votes", headers=MINH).json()["rows"]
    assert seen[0]["data"] == {"món": "phở"} and seen[0]["mine"] is False
    assert client.delete(f"/a/{app_id}/data/votes/{row_id}", headers=MINH).status_code == 404
    assert client.delete(f"/a/{app_id}/data/votes/{row_id}", headers=LAN).status_code == 200


@pytest.mark.parametrize("row", [{}, [], "x", {"a": "x" * 9000}, {"Mật khẩu": "1"}, {"otp": "123456"}, {"ghi chú": "4111 1111 1111 1111"}])
def test_refuses_a_bad_row(client, app_id, row):
    assert _add(client, app_id, "orders", row).status_code == 400


def test_limits(client, app_id, monkeypatch):
    assert _add(client, app_id, "secret", {"a": 1}).status_code == 404
    assert _add(client, app_id, "orders", {"a": 1}, {}).status_code == 400
    monkeypatch.setattr(shared_app_data, "MAX_ROWS", 2)
    assert [_add(client, app_id, "votes", {"a": 1}).status_code for _ in range(3)] == [200, 200, 409]
    monkeypatch.setattr(shared_app_data, "MAX_ROWS", 5000)
    codes = [_add(client, app_id, "votes", {"a": 1}).status_code for _ in range(25)]
    assert codes[-1] == 429


def test_only_the_owner_reads_and_exports(client, app_id, owner, other_owner):
    _add(client, app_id, "orders", {"tên": "=cmd()", "sđt": "+84912345678"})
    for path in ("rows", "rows.csv"):
        assert client.get(f"/v1/apps/{app_id}/{path}", headers=other_owner["headers"]).status_code == 404
        assert client.get(f"/v1/apps/{app_id}/{path}").status_code == 401
    text = client.get(f"/v1/apps/{app_id}/rows.csv", headers=owner["headers"]).content.decode("utf-8-sig")
    assert "'=cmd()" in text and ",+84912345678" in text


def test_a_closed_link_takes_nothing_and_the_account_takes_its_rows_away(client, app_id, owner, db):
    _add(client, app_id, "orders", {"a": 1})
    client.patch(f"/v1/apps/{app_id}", json={"on": False}, headers=owner["headers"])
    assert _add(client, app_id, "orders", {"a": 1}).status_code == 404
    assert client.get(f"/v1/apps/{app_id}/rows", headers=owner["headers"]).json()["total"] == 1
    client.delete("/v1/auth/account", headers=owner["headers"])
    assert db.query(shared_app_data.SharedAppRow).count() == 0
