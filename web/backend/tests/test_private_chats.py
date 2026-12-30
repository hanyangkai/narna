"""Two people in one workspace: each sees only their own chats and what the other shares."""

from __future__ import annotations

import pytest

from uap.agent_memory_fts import AgentMemoryFTS
from uap.agent_session import AgentSessionStore
from uap.chat_access import ChatAccess, owner_for


def _signup(client, email: str) -> dict[str, str]:
    response = client.post("/v1/auth/signup", json={"email": email, "password": "password12"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['apiKey']}"}


@pytest.fixture
def team(client):
    """The account that owns the workspace, and a member who joined with an invite."""
    boss, staff = _signup(client, "boss-private@example.com"), _signup(client, "staff-private@example.com")
    invite = client.post("/v1/agent/members/invites", json={"role": "member"}, headers=boss)
    joined = client.post("/v1/agent/members/join", json={"token": invite.json()["invite"]["token"]}, headers=staff)
    assert joined.status_code == 200, joined.text
    return boss, staff


def _ask(client, headers, text: str, session_id: str | None = None) -> str:
    out = client.post("/v1/agent/ask", json={"message": text, "sessionId": session_id}, headers=headers)
    assert out.status_code == 200, out.text
    return out.json()["sessionId"]


def _ids(client, headers) -> set[str]:
    return {row["sessionId"] for row in client.get("/v1/agent/sessions", headers=headers).json()["sessions"]}


def test_each_person_sees_only_their_own_chats(client, team):
    boss, staff = team
    mine = _ask(client, boss, "Lương tháng này của Hoa là 12 triệu")
    theirs = _ask(client, staff, "Em muốn xin nghỉ việc")
    assert mine in _ids(client, boss) and theirs not in _ids(client, boss)
    assert theirs in _ids(client, staff) and mine not in _ids(client, staff)
    for reader, chat in ((staff, mine), (boss, theirs)):
        path = f"/v1/agent/sessions/{chat}"
        assert client.get(path, headers=reader).status_code == 404
        assert client.patch(path, json={"title": "x"}, headers=reader).status_code == 404
        assert client.patch(path, json={"shared": True}, headers=reader).status_code == 404
        assert client.delete(path, headers=reader).status_code == 404
        assert client.post(f"{path}/branch", json={}, headers=reader).status_code == 404
        assert client.post(f"{path}/regenerate", json={}, headers=reader).status_code == 404
        assert client.post(f"{path}/append", json={"role": "user", "content": "x"}, headers=reader).status_code == 404
        for ask in ("/v1/agent/ask", "/v1/agent/ask/stream", "/v1/agent/ask/jobs"):
            assert client.post(ask, json={"message": "x", "sessionId": chat}, headers=reader).status_code == 404


def test_nothing_else_shows_the_text_of_someone_elses_chat(client, team):
    boss, staff = team
    _ask(client, boss, "Bimatcuasep: lương của Hoa là 12 triệu")
    for path in (
        "/v1/agent/runs",
        "/v1/agent/control",
        "/v1/agent/evaluations",
        "/v1/agent/approvals",
        "/v1/agent/artifacts",
        "/v1/decision/traces",
        "/v1/dmemory/query",
    ):
        seen = client.get(path, headers=staff)
        assert seen.status_code == 200, (path, seen.text)
        assert "Bimatcuasep" not in seen.text, path
    assert "Bimatcuasep" in client.get("/v1/agent/runs", headers=boss).text
    assert "Bimatcuasep" in client.get("/v1/decision/traces", headers=boss).text


def test_a_shared_chat_can_be_read_and_copied_but_not_written(client, team):
    boss, staff = team
    chat = _ask(client, boss, "Kế hoạch Tết của tiệm")
    assert client.patch(f"/v1/agent/sessions/{chat}", json={"shared": True}, headers=boss).status_code == 200
    row = client.get(f"/v1/agent/sessions/{chat}", headers=staff).json()["session"]
    assert row["mine"] is False and row["messages"]
    assert client.post("/v1/agent/ask", json={"message": "x", "sessionId": chat}, headers=staff).status_code == 404
    copy = client.post(f"/v1/agent/sessions/{chat}/branch", json={}, headers=staff).json()["session"]["sessionId"]
    assert _ask(client, staff, "Thêm việc gói quà", copy) == copy
    assert copy not in _ids(client, boss)
    client.patch(f"/v1/agent/sessions/{chat}", json={"shared": False}, headers=boss)
    assert client.get(f"/v1/agent/sessions/{chat}", headers=staff).status_code == 404


def test_a_file_follows_its_chat(client, team):
    boss, staff = team
    chat = _ask(client, boss, "Làm bảng lương")
    made = client.post(
        "/v1/agent/artifacts", json={"title": "Bảng lương", "text": "Hoa 12", "sessionId": chat}, headers=boss
    ).json()["artifact"]["artifactId"]
    team_file = client.post("/v1/agent/artifacts", json={"title": "Nội quy", "text": "8h"}, headers=boss).json()["artifact"]["artifactId"]
    for path in (f"/v1/agent/artifacts/{made}", f"/v1/agent/artifacts/{made}/export?format=md"):
        assert client.get(path, headers=staff).status_code == 404
    listed = client.get("/v1/agent/artifacts", headers=staff).text
    assert team_file in listed and made not in listed
    client.delete(f"/v1/agent/sessions/{chat}", headers=boss)
    assert client.get(f"/v1/agent/artifacts/{made}", headers=staff).status_code == 404
    assert client.get(f"/v1/agent/artifacts/{made}", headers=boss).status_code == 200


def test_old_chats_belong_to_the_owning_account(tmp_path):
    ws = tmp_path / "org_7"
    store = AgentSessionStore(ws)
    old = store.get_or_create(None, channel="web")
    assert ChatAccess(ws, "owner:7", "org_7").can_read_id(old["sessionId"])
    assert ChatAccess(ws, None, "org_7").can_read_id(old["sessionId"])
    assert not ChatAccess(ws, "member:3", "org_7").can_read_id(old["sessionId"])
    assert not ChatAccess(ws, "owner:8", "org_7").can_read_id(old["sessionId"])
    assert ChatAccess(ws, "desktop", None).can_read_id("gone")
    assert owner_for("member:3", "web") == "member:3"
    assert owner_for("member:3", "workflow") is None and owner_for("telegram", "web") is None


def test_the_agent_does_not_recall_someone_elses_chat(tmp_path):
    ws = tmp_path / "org_7"
    store, fts = AgentSessionStore(ws), AgentMemoryFTS(ws)
    for who in ("owner:7", "member:3"):
        chat = store.get_or_create(None, channel="web", owner=who)["sessionId"]
        fts.index_turn(session_id=chat, role="user", content=f"mật khẩu kho của {who}")
    for who, other in (("owner:7", "member:3"), ("member:3", "owner:7")):
        access = ChatAccess(ws, who, "org_7")
        found = str(fts.search("mật khẩu kho", allow=access.can_read_id, lessons=False))
        assert who in found and other not in found


def test_a_member_can_open_the_chat_that_edits_a_shared_app(client, team):
    boss, staff = team
    page = "<!doctype html><html><body>Menu</body></html>"
    made = client.post("/v1/agent/artifacts", json={"title": "Menu", "text": page, "kind": "html"}, headers=staff).json()["artifact"]
    app = client.post("/v1/apps", json={"artifactId": made["artifactId"]}, headers=staff).json()["app"]
    chat = client.post(f"/v1/apps/{app['id']}/chat", json={}, headers=staff)
    assert chat.status_code == 200, chat.text
    path = f"/v1/agent/sessions/{chat.json()['sessionId']}"
    assert client.get(path, headers=staff).status_code == 200
    assert client.get(path, headers=boss).status_code == 404


def test_a_file_from_a_private_chat_does_not_open_as_a_document_or_slides_for_others(client, team):
    boss, staff = team
    page = "<!doctype html><html><body>x</body></html>"
    made = client.post("/v1/agent/artifacts", json={"title": "Menu", "text": page, "kind": "html"}, headers=staff).json()["artifact"]
    app = client.post("/v1/apps", json={"artifactId": made["artifactId"]}, headers=staff).json()["app"]
    chat = client.post(f"/v1/apps/{app['id']}/chat", json={}, headers=staff).json()["sessionId"]
    file = client.post("/v1/agent/artifacts", json={"title": "Lương", "text": "Bí mật", "kind": "markdown", "sessionId": chat}, headers=staff)
    assert file.status_code == 200, file.text
    body = {"artifactId": file.json()["artifact"]["artifactId"]}
    assert client.post("/v1/docs", json=body, headers=boss).status_code == 404
    assert client.post("/v1/docs", json=body, headers=staff).status_code == 200
    board = {**body, "kind": "slides"}
    assert client.post("/v1/boards", json=board, headers=boss).status_code == 404
    assert client.post("/v1/boards", json=board, headers=staff).status_code == 200


def test_a_member_can_open_the_chat_of_a_finished_app(client, team):
    boss, staff = team
    template = client.get("/v1/app-templates").json()["templates"][0]["id"]
    chat = client.post(f"/v1/app-templates/{template}", headers=staff).json()["sessionId"]
    assert client.get(f"/v1/agent/sessions/{chat}", headers=staff).status_code == 200
    assert client.get(f"/v1/agent/sessions/{chat}", headers=boss).status_code == 404
