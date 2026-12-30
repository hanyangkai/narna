"""An owner invites other accounts to an app, and takes the access back."""

from __future__ import annotations

from datetime import timedelta

import pytest

from uap.agent_artifacts import ArtifactStore
from uap.agent_session import AgentSessionStore

from app import shared_access, shared_app_data
from app.account_deletion import delete_account
from app.database import SessionLocal
from app.models import Organization
from app.shared_access import SharedAccess
from app.tenants import tenant_workspace

PAGE = '<!doctype html><html><head><meta name="narna-data" content="orders:private"></head><body><button>Đặt bánh</button></body></html>'
LAN = {"X-Narna-Visitor": "a" * 32}


@pytest.fixture()
def app_id(client, owner, monkeypatch):
    monkeypatch.setenv("UAP_SITE_URL", "http://testserver")  # a secure cookie would not come back over http
    monkeypatch.setattr(shared_app_data, "_adds", shared_app_data.build_rate_limiter(limit_per_min=50))
    return _share(client, owner)["id"]


def _share(client, who, page=PAGE, **more):
    made = ArtifactStore(tenant_workspace(who["org_id"])).save(title="Đặt bánh", text=page, kind="html")
    answer = client.post("/v1/apps", json={"artifactId": made["artifactId"], **more}, headers=who["headers"])
    return answer.json().get("app") or answer


def _invite(client, owner, app_id, role):
    made = client.post(f"/v1/access/app/{app_id}/people", json={"role": role, "label": "Hoa"}, headers=owner["headers"]).json()
    return made["link"].split("#")[1], made["person"]["id"]


def _join(client, who, token):
    return client.post("/v1/access/accept", json={"token": token}, headers=who["headers"])


def test_an_invite_works_for_one_account(client, app_id, owner, other_owner):
    token, person = _invite(client, owner, app_id, "view")
    seen = client.post("/v1/access/invite", json={"token": token}).json()["invite"]
    assert (seen["title"], seen["role"], seen["used"]) == ("Đặt bánh", "view", False)
    assert _join(client, owner, token).status_code == 200  # the owner's own try does not use it up
    assert _join(client, other_owner, token).json()["path"] == "/settings"
    assert _join(client, other_owner, token).status_code == 200
    with SessionLocal() as db:
        db.query(SharedAccess).update({"guest_org_id": 99999})
        db.commit()
    assert _join(client, other_owner, token).status_code == 409
    assert client.post("/v1/access/invite", json={"token": "x"}).status_code == 404
    assert client.delete(f"/v1/access/app/{app_id}/people/{person}", headers=other_owner["headers"]).status_code == 404


def test_an_old_invite_stops_working(client, app_id, owner, other_owner):
    token, _person = _invite(client, owner, app_id, "view")
    with SessionLocal() as db:
        row = db.query(SharedAccess).one()
        row.created_at = row.created_at - timedelta(days=15)
        db.commit()
    assert _join(client, other_owner, token).status_code == 404


def test_what_each_role_may_do(client, app_id, owner, other_owner):
    client.post(f"/a/{app_id}/data/orders", json={"row": {"Tên": "Lan"}}, headers=LAN)
    guest, row = other_owner["headers"], client.get(f"/v1/apps/{app_id}/rows", headers=owner["headers"]).json()["rows"][0]["id"]
    assert client.get(f"/v1/apps/{app_id}/rows", headers=guest).status_code == 404
    _join(client, other_owner, _invite(client, owner, app_id, "view")[0])
    assert client.get(f"/v1/apps/{app_id}/rows", headers=guest).json()["total"] == 1
    assert client.get("/v1/apps", headers=guest).json()["apps"][0]["role"] == "view"
    assert client.delete(f"/v1/apps/{app_id}/rows/{row}", headers=guest).status_code == 403
    assert client.post(f"/v1/access/app/{app_id}/comments", json={"text": "x"}, headers=guest).status_code == 403
    assert _share(client, other_owner, PAGE + " ", appId=app_id).status_code == 403
    _join(client, other_owner, _invite(client, owner, app_id, "edit")[0])
    assert _share(client, other_owner, PAGE.replace("Đặt bánh", "Đặt hoa"), appId=app_id)["role"] == "edit"
    assert "Đặt hoa" in client.get(f"/a/{app_id}/content").text
    # Still only the owner's: the switch, the connections, the people.
    assert client.patch(f"/v1/apps/{app_id}", json={"on": False}, headers=guest).status_code == 404
    assert client.get(f"/v1/apps/{app_id}/links", headers=guest).status_code == 404
    assert client.get(f"/v1/access/app/{app_id}/people", headers=guest).status_code == 403


def test_taking_access_back(client, app_id, owner, other_owner):
    token, person = _invite(client, owner, app_id, "edit")
    _join(client, other_owner, token)
    assert client.delete(f"/v1/access/app/{app_id}/people/{person}", headers=owner["headers"]).status_code == 200
    assert client.get(f"/v1/apps/{app_id}/rows", headers=other_owner["headers"]).status_code == 404
    assert _join(client, other_owner, token).status_code == 404


def test_an_app_for_invited_people(client, app_id, owner, other_owner):
    client.patch(f"/v1/apps/{app_id}", json={"invitedOnly": True}, headers=owner["headers"])
    shut = client.get(f"/a/{app_id}")
    assert shut.status_code == 403 and "Đặt bánh" not in shut.text
    for path in ("content", "manifest.webmanifest", "icon.svg"):
        assert client.get(f"/a/{app_id}/{path}").status_code == 404
    assert client.post(f"/a/{app_id}/data/orders", json={"row": {"a": 1}}, headers=LAN).status_code == 404
    assert client.post(f"/a/{app_id}/pass", headers=other_owner["headers"]).status_code == 404
    assert client.post(f"/a/{app_id}/pass").status_code == 401
    token, person = _invite(client, owner, app_id, "view")
    _join(client, other_owner, token)
    given = client.post(f"/a/{app_id}/pass", headers=other_owner["headers"])
    assert f"Path=/a/{app_id}" in given.headers["set-cookie"] and "HttpOnly" in given.headers["set-cookie"]
    assert client.get(f"/a/{app_id}").status_code == 200
    assert client.post(f"/a/{app_id}/data/orders", json={"row": {"a": 1}}, headers=LAN).status_code == 200
    client.delete(f"/v1/access/app/{app_id}/people/{person}", headers=owner["headers"])
    assert client.get(f"/a/{app_id}").status_code == 403  # the pass is worth nothing without the access


def test_comments(client, app_id, owner, other_owner):
    _join(client, other_owner, _invite(client, owner, app_id, "comment")[0])
    path, guest = f"/v1/access/app/{app_id}/comments", other_owner["headers"]
    made = client.post(path, json={"text": "Nút này nhỏ quá", "spot": "Đặt bánh"}, headers=guest).json()["comment"]
    seen = client.get(path, headers=owner["headers"]).json()["comments"]
    assert seen[0]["spot"] == "Đặt bánh" and seen[0]["mine"] is False
    mine = client.post(path, json={"text": "Để chị sửa"}, headers=owner["headers"]).json()["comment"]
    assert client.delete(f"{path}/{mine['id']}", headers=guest).status_code == 403
    assert client.patch(f"{path}/{made['id']}", json={"done": True}, headers=owner["headers"]).json()["comment"]["done"] is True
    assert client.delete(f"{path}/{made['id']}", headers=owner["headers"]).status_code == 200


def test_a_chat_starts_with_the_page_as_it_is(client, app_id, owner, other_owner):
    chat = client.post(f"/v1/apps/{app_id}/chat", json={}, headers=owner["headers"]).json()["sessionId"]
    chats = AgentSessionStore(tenant_workspace(owner["org_id"]))
    assert "<button>Đặt bánh</button>" in chats.history_for_prompt(chat)[0]["content"]
    assert chats.get(chat)["messages"][0]["meta"]["files"][0]["format"] == "html"
    assert client.post(f"/v1/apps/{app_id}/chat", json={}, headers=other_owner["headers"]).status_code == 404


def test_a_deleted_guest_leaves_nothing(client, app_id, owner, other_owner):
    _join(client, other_owner, _invite(client, owner, app_id, "comment")[0])
    client.post(f"/v1/access/app/{app_id}/comments", json={"text": "x"}, headers=other_owner["headers"])
    with SessionLocal() as db:
        delete_account(db, db.get(Organization, other_owner["org_id"]))
        assert shared_access.guests(db, "app", app_id) == []
    assert client.get(f"/v1/access/app/{app_id}/comments", headers=owner["headers"]).json()["comments"] == []
