"""Visitors send rows through a shared app. Private lists stay between a visitor and the owner."""

from __future__ import annotations

import io

import pytest
from PIL import Image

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


def _picture(width=2000, height=1000, kind="PNG"):
    out = io.BytesIO()
    Image.new("RGB", (width, height), "red").save(out, kind)
    return out.getvalue()


def _send_photo(client, app_id, name="orders", who=LAN, data=None):
    return client.post(f"/a/{app_id}/photo/{name}", content=data or _picture(), headers={**who, "Content-Type": "image/jpeg"})


def test_the_owner_still_sees_a_cancelled_order(client, app_id, owner):
    row_id = _add(client, app_id, "orders", {"tên": "Lan"}).json()["row"]["id"]
    assert client.delete(f"/a/{app_id}/data/orders/{row_id}", headers=LAN).status_code == 200
    assert client.delete(f"/a/{app_id}/data/orders/{row_id}", headers=LAN).status_code == 404
    assert client.get(f"/a/{app_id}/data/orders", headers=LAN).json()["rows"] == []
    assert client.get(f"/v1/apps/{app_id}/rows", headers=owner["headers"]).json()["rows"][0]["cancelled"] is True
    notes = NotificationStore(tenant_workspace(owner["org_id"])).list_notifications()
    assert any("hủy" in note["text"] for note in notes)


def test_a_picture_is_for_its_sender_and_the_owner(client, app_id, owner, other_owner, db):
    ref = _send_photo(client, app_id).json()["photo"]
    photo_id = ref.removeprefix("photo:")
    row_id = _add(client, app_id, "orders", {"tên": "Lan", "ảnh": ref}).json()["row"]["id"]
    seen = client.get(f"/a/{app_id}/photo/{photo_id}", headers=LAN)
    assert seen.headers["content-type"] == "image/jpeg" and Image.open(io.BytesIO(seen.content)).size == (1280, 640)
    assert client.get(f"/a/{app_id}/photo/{photo_id}", headers=MINH).status_code == 404
    path = f"/v1/apps/{app_id}/photos/{photo_id}"
    assert [client.get(path, headers=who["headers"]).status_code for who in (owner, other_owner)] == [200, 404]
    assert client.get(path).status_code == 401
    client.delete(f"/v1/apps/{app_id}/rows/{row_id}", headers=owner["headers"])
    assert db.query(shared_app_data.SharedAppPhoto).count() == 0


def test_refuses_other_pictures(client, app_id, monkeypatch):
    assert _send_photo(client, app_id, "votes").status_code == 400
    assert _send_photo(client, app_id, data=b"<svg onload=alert(1)>").status_code == 400
    assert _send_photo(client, app_id, data=_picture(5000, 5000)).status_code == 400
    monkeypatch.setattr(shared_app_data, "MAX_PHOTOS", 1)
    assert [_send_photo(client, app_id).status_code for _ in range(2)] == [200, 409]


def test_goes_back_to_an_earlier_version(client, app_id, owner, other_owner):
    store = ArtifactStore(tenant_workspace(owner["org_id"]))
    new = store.save(title="Bản hai", text=PAGE.replace(">x<", ">hai<"), kind="html")["artifactId"]
    client.post("/v1/apps", json={"artifactId": new, "appId": app_id}, headers=owner["headers"])
    path = f"/v1/apps/{app_id}/versions"
    versions = client.get(path, headers=owner["headers"]).json()["versions"]
    assert [row["title"] for row in versions] == ["Đặt bánh"]
    assert client.get(path, headers=other_owner["headers"]).status_code == 404
    back = client.post(f"/v1/apps/{app_id}/restore", json={"version": versions[0]["id"]}, headers=owner["headers"])
    assert back.json()["app"]["title"] == "Đặt bánh" and ">hai<" not in client.get(f"/a/{app_id}/content").text
    assert [row["title"] for row in client.get(path, headers=owner["headers"]).json()["versions"]] == ["Bản hai", "Đặt bánh"]
    assert client.post(f"/v1/apps/{app_id}/restore", json={"version": 999}, headers=owner["headers"]).status_code == 404
