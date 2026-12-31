"""Pages inside NARNA: private to the person who made them, kept from chat answers, and worked in by the person and the assistant."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from uap.agent_artifacts import ArtifactStore
from uap.agent_session import AgentSessionStore
from uap.agent_tasks import TaskStore
from uap.agent_tools import AgentToolbelt
from uap.narna_agent import NarnaAgent
from uap.page_check import script_error

from app import main, spaces
from app.shared_app_models import SharedApp, SharedAppPass, SharedAppRow, SharedAppVersion
from app.tenants import tenant_workspace


def page(body: str = "một", tag: str = "🗄️", title: str = "Văn phòng") -> str:
    return (
        f'<!doctype html><html><head><title>{title}</title><meta name="narna-space" content="{tag}">'
        f'<meta name="narna-data" content="viec:team, dat:private, vote:shared"></head><body>{body}</body></html>'
    )


def answer(html: str) -> str:
    return f"Em làm xong trang.\n```html\n{html}\n```"


@pytest.fixture()
def team(client, owner, other_owner):
    """The account that owns the workspace, and a member of it."""
    boss, staff = owner["headers"], other_owner["headers"]
    invite = client.post("/v1/agent/members/invites", json={"role": "member"}, headers=boss)
    joined = client.post("/v1/agent/members/join", json={"token": invite.json()["invite"]["token"]}, headers=staff)
    assert joined.status_code == 200, joined.text
    return boss, {**staff, "X-Narna-Workspace": str(owner["org_id"])}


@pytest.fixture()
def say(client, owner, monkeypatch):
    """Ask through the real endpoint, with a model that answers what the test gives it."""
    sent: list[dict] = []

    def _say(message, *replies, headers=None, stream=False, **body):
        left = list(replies)

        class Router:
            provider = model = "fake"

            def complete(self, **kwargs):
                sent.append(kwargs)
                reply = left.pop(0)
                text, calls = (reply, None) if isinstance(reply, str) else ("", [reply])
                return SimpleNamespace(content=text, model="fake", provider="fake", tool_calls=calls, usage={}, latency_ms=1, raw={})

        monkeypatch.setattr(main, "_router_for_org", lambda *a, **k: Router())
        path = "/v1/agent/ask" + ("/stream" if stream else "")
        got = client.post(path, json={"message": message, **body}, headers=headers or owner["headers"])
        assert got.status_code == 200, got.text
        out = json.loads(got.text.split("event: result\ndata: ")[1].split("\n\n")[0]) if stream else got.json()
        assert not left, out
        return out

    _say.sent = sent
    return _say


def _space(client, who, org_id, html=None, **more) -> str:
    made = ArtifactStore(tenant_workspace(org_id)).save(title="Văn phòng", text=html or page(), kind="html", **more)
    got = client.post("/v1/spaces", json={"artifactId": made["artifactId"]}, headers=who)
    assert got.status_code == 200, got.text
    return got.json()["space"]["id"]


@pytest.mark.parametrize("stream", [False, True])
def test_a_page_from_the_chat_opens_inside_narna_and_not_for_the_public(client, owner, say, stream):
    out = say("Tạo cho anh một văn phòng", answer(page()), stream=stream)
    assert out["space"]["title"] == "Văn phòng" and out["space"]["icon"] == "🗄️"
    listed = client.get("/v1/spaces", headers=owner["headers"]).json()["spaces"]
    assert [row["id"] for row in listed] == [out["space"]["id"]] and listed[0]["pinned"] and not listed[0]["outside"]
    assert client.get(f"/a/{out['space']['id']}").status_code == 404
    assert client.get("/v1/apps", headers=owner["headers"]).json()["apps"] == []
    # After a reload the answer still names the page.
    chat = client.get(f"/v1/agent/sessions/{out['sessionId']}", headers=owner["headers"]).json()
    assert (chat.get("session") or chat)["messages"][-1]["meta"]["space"] == out["space"]

    opened = client.get(f"/v1/spaces/{out['space']['id']}", headers=owner["headers"]).json()
    assert opened["sessionId"] == out["sessionId"]
    shown = client.get(opened["frame"])
    assert "một" in shown.text and "narna.inside=true" in shown.text
    policy = shown.headers["content-security-policy"]
    assert "sandbox allow-scripts" in policy and "allow-same-origin" not in policy and "connect-src 'none'" in policy
    assert "input:where([type=checkbox]" in shown.text  # "input{width:100%}" in a page must not stretch its checkboxes
    assert client.get(opened["frame"] + "x").status_code == 404
    assert client.get(opened["frame"], headers={"Sec-Fetch-Dest": "document"}).status_code == 404


def test_the_open_page_is_changed_in_place_and_another_one_is_new(client, owner, say, db):
    first = say("Tạo cho anh một văn phòng", answer(page()))
    space, chat = first["space"]["id"], first["sessionId"]
    client.patch(f"/v1/spaces/{space}", json={"title": "Nhà của em", "icon": "🏠"}, headers=owner["headers"])
    out = say("Thêm mục lịch hẹn", answer(page("hai")), sessionId=chat, spaceId=space)
    assert out["space"] == {"id": space, "title": "Nhà của em", "icon": "🏠"}
    row = db.get(SharedApp, space)
    assert "hai" in row.html and row.status == "off" and db.query(SharedAppVersion).count() == 1
    asked = say.sent[-1]["messages"]
    assert "một" in asked[-1]["content"] and "viec (team, 0 rows)" in asked[-1]["content"] and "narna.onchange" in asked[-1]["content"]
    assert sum("<!doctype html" in str(item["content"]) for item in asked) == 1
    assert {"space_read", "space_write"} <= {tool["function"]["name"] for tool in say.sent[-1]["tools"]}

    other = say("Làm thêm trang kho hàng riêng", answer(page("kho", "new 📦", "Kho hàng")), sessionId=chat, spaceId=space)
    assert other["space"]["id"] != space and db.query(SharedApp).count() == 2
    # Without opening it: the same page by name is changed, another name is another page.
    assert say("Đổi kho", answer(page("kho 2", "📦", "Kho hàng")), sessionId=chat)["space"]["id"] == other["space"]["id"]
    assert say("Làm trang sổ quỹ", answer(page("quỹ", "💰", "Sổ quỹ")), sessionId=chat)["space"]["id"] not in (space, other["space"]["id"])


def test_an_app_for_visitors_stays_a_file_until_the_person_opens_it_here(client, owner, say, db):
    out = say("Làm app đặt bánh cho khách", answer("<!doctype html><html><head><title>Bánh</title></head><body>x</body></html>"))
    assert out["files"] and "space" not in out and db.query(SharedApp).count() == 0
    made = client.post("/v1/spaces", json={"artifactId": out["files"][0]["artifactId"]}, headers=owner["headers"]).json()["space"]
    assert made["title"] == "Bánh" and client.get(f"/v1/spaces/{made['id']}", headers=owner["headers"]).json()["sessionId"] == out["sessionId"]


def test_a_page_that_cannot_be_kept_does_not_lose_the_answer(client, owner, say, monkeypatch):
    out = say("Tạo cho anh một văn phòng", answer(page('<input type="password">')))
    assert out["spaceProblem"] == "password" and out["files"] and "space" not in out
    monkeypatch.setattr(spaces, "after_ask", lambda *a: 1 / 0)
    out = say("Tạo cho anh một văn phòng", answer(page()))
    assert out["spaceProblem"] == "other" and out["answer"]


def test_a_page_is_private_like_a_chat_until_it_is_given_to_the_workspace(client, owner, team, db):
    boss, staff = team
    space = _space(client, staff, owner["org_id"])
    seen = (f"/v1/spaces/{space}", f"/v1/spaces/{space}/data/viec", f"/v1/spaces/{space}/live/tasks", f"/v1/apps/{space}/rows", f"/v1/apps/{space}/rows.csv",
            f"/v1/apps/{space}/versions", f"/v1/apps/{space}/links", f"/v1/apps/{space}/ai", f"/v1/access/app/{space}/people", f"/v1/access/app/{space}/comments")
    assert [client.get(path, headers=staff).status_code for path in seen] == [200] * len(seen)
    assert [client.get(path, headers=boss).status_code for path in seen] == [404] * len(seen)
    assert client.get("/v1/spaces", headers=boss).json()["spaces"] == []
    assert client.patch(f"/v1/apps/{space}", json={"on": True}, headers=boss).status_code == 404
    assert client.post(f"/v1/access/app/{space}/people", json={"role": "edit"}, headers=boss).status_code == 404
    assert client.post("/v1/agent/ask", json={"message": "xem", "spaceId": space}, headers=boss).status_code == 404

    client.patch(f"/v1/spaces/{space}", json={"team": True}, headers=staff)
    assert client.get(f"/v1/spaces/{space}", headers=boss).json()["sessionId"] == ""
    chats = [client.post(f"/v1/spaces/{space}/chat", headers=who).json()["sessionId"] for who in (boss, staff, boss)]
    assert chats[0] == chats[2] != chats[1]
    row = client.post(f"/v1/spaces/{space}/data/viec", json={"row": {"Tên": "Gọi khách"}}, headers=boss).json()["row"]
    mine = client.get(f"/v1/spaces/{space}/data/viec", headers=staff).json()["rows"]
    assert mine[0]["id"] == row["id"] and mine[0]["mine"] is False
    assert client.patch(f"/v1/spaces/{space}", json={"team": False}, headers=boss).status_code == 403


def test_someone_else_and_nobody_get_nothing(client, owner, other_owner):
    space = _space(client, owner["headers"], owner["org_id"])
    for who, code in ((other_owner["headers"], 404), ({}, 401)):
        assert client.get(f"/v1/spaces/{space}", headers=who).status_code == code
        assert client.delete(f"/v1/spaces/{space}", headers=who).status_code == code
        assert client.get(f"/v1/spaces/{space}/data/viec", headers=who).status_code == code
        assert client.post("/v1/spaces", json={"copyOf": space}, headers=who).status_code == code


def test_rows_are_added_changed_and_taken_away(client, owner, db):
    who, space = owner["headers"], _space(client, owner["headers"], owner["org_id"])
    path = f"/v1/spaces/{space}/data/viec"
    row = client.post(path, json={"row": {"Tên": "Gọi khách", "Hạn": "2026-12-31"}}, headers=who).json()["row"]
    changed = client.patch(f"{path}/{row['id']}", json={"row": {"Xong": True, "Hạn": None}}, headers=who).json()["row"]
    assert changed["data"] == {"Tên": "Gọi khách", "Xong": True}
    assert client.patch(f"{path}/{row['id']}", json={"row": {"mật khẩu": "x"}}, headers=who).status_code == 400
    assert client.post(f"/v1/spaces/{space}/data/khac", json={"row": {"a": 1}}, headers=who).status_code == 404
    assert client.patch(f"/v1/spaces/{space}/data/vote/{row['id']}", json={"row": {"a": 1}}, headers=who).status_code == 404
    assert client.delete(f"{path}/{row['id']}", headers=who).json()["ok"]
    assert client.get(path, headers=who).json()["rows"] == []
    kept = client.get(f"/v1/apps/{space}/rows", headers=who).json()["rows"]
    assert kept[0]["cancelled"] and kept[0]["data"]["Xong"]


def test_the_public_link_never_serves_the_team_list_and_stops_the_real_figures(client, owner):
    who, space = owner["headers"], _space(client, owner["headers"], owner["org_id"])
    TaskStore(tenant_workspace(owner["org_id"])).create(title="Nhập hàng")
    client.post(f"/v1/spaces/{space}/data/viec", json={"row": {"Tên": "Bí mật"}}, headers=who)
    assert client.get(f"/v1/spaces/{space}/live/tasks", headers=who).json()["value"][0]["title"] == "Nhập hàng"
    for what in spaces.LIVE:
        assert client.get(f"/v1/spaces/{space}/live/{what}", headers=who).status_code == 200, what
    assert client.get(f"/v1/spaces/{space}/live/khac", headers=who).status_code == 404

    client.patch(f"/v1/apps/{space}", json={"on": True}, headers=who)
    visitor = {"X-Narna-Visitor": "a" * 32}
    assert client.get(f"/a/{space}").status_code == 200
    assert client.get(f"/a/{space}/data/viec", headers=visitor).status_code == 403
    assert client.post(f"/a/{space}/data/viec", json={"row": {"a": 1}}, headers=visitor).status_code == 403
    assert client.post(f"/a/{space}/data/dat", json={"row": {"Tên": "Lan"}}, headers=visitor).status_code == 200
    assert client.get(f"/v1/spaces/{space}/data/dat", headers=who).json()["rows"][0]["data"] == {"Tên": "Lan"}
    assert client.get(f"/v1/spaces/{space}/live/tasks", headers=who).status_code == 403
    # An invited editor could change the code, so the figures stay closed for that too.
    client.patch(f"/v1/apps/{space}", json={"on": False}, headers=who)
    assert client.get(f"/v1/spaces/{space}/live/tasks", headers=who).status_code == 200


def test_an_invited_editor_closes_the_real_figures(client, owner, other_owner):
    who, space = owner["headers"], _space(client, owner["headers"], owner["org_id"])
    link = client.post(f"/v1/access/app/{space}/people", json={"role": "edit"}, headers=who).json()["link"]
    assert client.post("/v1/access/accept", json={"token": link.split("#")[1]}, headers=other_owner["headers"]).status_code == 200
    assert client.get(f"/v1/spaces/{space}/live/sales", headers=who).status_code == 403


def test_a_ticket_for_the_frame_is_not_a_pass_for_the_shared_link(client, owner, db):
    who, space = owner["headers"], _space(client, owner["headers"], owner["org_id"])
    token = client.get(f"/v1/spaces/{space}", headers=who).json()["frame"].split("/")[-1]
    client.patch(f"/v1/apps/{space}", json={"on": True, "invitedOnly": True}, headers=who)
    assert client.get(f"/a/{space}/content", headers={"Cookie": f"narna_app_pass={token}"}).status_code == 404
    db.query(SharedAppPass).update({"expires_at": spaces.datetime(2020, 1, 1, tzinfo=spaces.timezone.utc)})
    db.commit()
    assert client.get(f"/a/{space}/inside/{token}").status_code == 404


def test_a_copy_has_no_rows_and_deleting_takes_everything(client, owner, db):
    who, space = owner["headers"], _space(client, owner["headers"], owner["org_id"])
    client.post(f"/v1/spaces/{space}/data/viec", json={"row": {"Tên": "x"}}, headers=who)
    copy = client.post("/v1/spaces", json={"copyOf": space}, headers=who).json()["space"]
    assert copy["title"] == "Văn phòng (2)" and client.get(f"/v1/spaces/{copy['id']}/data/viec", headers=who).json()["rows"] == []
    assert client.delete(f"/v1/spaces/{space}", headers=who).json()["ok"]
    assert db.query(SharedAppRow).count() == 0 and db.query(SharedAppPass).count() == 0
    assert [row["id"] for row in client.get("/v1/spaces", headers=who).json()["spaces"]] == [copy["id"]]


def _tools(org_id: int, who: str | None) -> AgentToolbelt:
    tools = AgentToolbelt(workspace=tenant_workspace(org_id))
    tools.chat_owner = who
    return tools


def test_the_assistant_works_in_the_rows_of_its_own_person_only(client, owner, team):
    _boss, staff = team
    space, org = _space(client, staff, owner["org_id"]), owner["org_id"]
    made_by = client.get("/v1/spaces", headers=staff).json()["spaces"][0]
    assert made_by["mine"]
    from app.database import SessionLocal

    with SessionLocal() as db:
        maker = db.get(SharedApp, space).made_by
    mine = _tools(org, maker)
    assert mine.call("space_list")["spaces"][0]["lists"] == {"viec": 0, "dat": 0, "vote": 0}
    added = mine.call("space_write", {"space": "văn phòng", "list": "viec", "action": "add", "row": '[{"Tên": "Gọi Lan"}, {"Tên": "Gọi Minh"}]'})
    assert len(added["added"]) == 2
    first = added["added"][0]
    assert mine.call("space_write", {"space": space, "list": "viec", "action": "update", "id": first, "row": '{"Xong": true}'})["row"] == {"Tên": "Gọi Lan", "Xong": True}
    assert mine.call("space_write", {"space": space, "list": "viec", "action": "remove", "id": added["added"][1]})["ok"]
    assert [row["row"]["Tên"] for row in mine.call("space_read", {"space": space, "list": "viec"})["rows"]] == ["Gọi Lan"]
    assert not mine.call("space_write", {"space": space, "list": "viec", "action": "add", "row": "không phải json"})["ok"]
    assert not mine.call("space_write", {"space": space, "list": "viec", "action": "add", "row": '{"mật khẩu": "1"}'})["ok"]
    # Nobody else's chat reaches it, also when the model claims to be that person.
    for who in (f"owner:{org}", None):
        assert _tools(org, who).call("space_list", {"principal": maker})["spaces"] == []
        assert not _tools(org, who).call("space_read", {"space": space, "list": "viec", "principal": maker})["ok"]


def test_the_assistant_adds_a_row_when_asked_in_the_page(client, owner, say):
    space = say("Tạo cho anh một văn phòng", answer(page()))["space"]["id"]
    call = {"id": "c1", "tool": "space_write", "args": {"space": space, "list": "viec", "action": "add", "row": '{"Tên": "Gọi Lan"}'}}
    out = say("Thêm việc gọi Lan", call, "Em đã thêm việc gọi Lan.", spaceId=space)
    assert "chưa lưu" not in out["answer"] and "space" not in out
    assert client.get(f"/v1/spaces/{space}/data/viec", headers=owner["headers"]).json()["rows"][0]["data"] == {"Tên": "Gọi Lan"}


def test_the_desktop_app_is_not_offered_pages_that_live_on_the_site(tmp_path):
    seen: list[dict] = []

    class Router:
        provider = model = "fake"

        def complete(self, **kwargs):
            seen.append(kwargs)
            return SimpleNamespace(content="Dạ.", model="fake", provider="fake", tool_calls=None, usage={}, latency_ms=1, raw={})

    NarnaAgent(workspace=tmp_path, router=Router()).ask("Xem sổ khách trong văn phòng của anh")
    assert not any(tool["function"]["name"].startswith("space_") for tool in seen[0].get("tools") or [])


def test_a_note_goes_on_the_newest_answer_only(tmp_path):
    chats = AgentSessionStore(tmp_path)
    chat = chats.get_or_create()["sessionId"]
    chats.append(chat, role="assistant", content="a", meta={"files": []})
    chats.note(chat, "space", {"id": "1"})
    assert chats.get(chat)["messages"][-1]["meta"] == {"files": [], "space": {"id": "1"}}
    chats.append(chat, role="user", content="b")
    chats.note(chat, "space", {"id": "2"})
    assert chats.get(chat)["messages"][-1]["meta"] == {}


def test_the_icon_is_an_emoji_and_nothing_else():
    assert spaces._wanted(page(tag="new 📦")) == (True, "📦") and spaces._wanted(page(tag="&lt;b&gt;")) == (False, spaces.ICON)
    assert spaces._wanted("<html></html>") is None
    assert script_error(answer(page())) == ""


@pytest.mark.parametrize("tag", ["don_may:Tên khách, Số áo, Ngày giao", "don_may:Đơn may, tho:Thợ may", ""])
def test_a_page_whose_tag_names_no_list_still_saves(client, owner, say, tag):
    """Seen live on 2026-12-31: the tag held titles or column names, every add was refused, and the page showed nothing."""
    html = page("<script>narna.data.list('don_may'); narna.data.add(\"don_may\", {}); narna.data.list('tho')</script>").replace("viec:team, dat:private, vote:shared", tag)
    who, space = owner["headers"], say("Làm trang quản lý đơn may", answer(html))["space"]["id"]
    path = f"/v1/spaces/{space}/data/don_may"
    assert client.post(path, json={"row": {"Tên khách": "Lan"}}, headers=who).status_code == 200
    assert client.get(path, headers=who).json()["rows"][0]["data"] == {"Tên khách": "Lan"}
    assert client.get(f"/v1/spaces/{space}/data/tho", headers=who).status_code == 200
    # A list nobody declared is for the team, so the public link never opens it.
    client.patch(f"/v1/apps/{space}", json={"on": True}, headers=who)
    assert client.get(f"/a/{space}/data/don_may", headers={"X-Narna-Visitor": "a" * 32}).status_code == 403


def test_a_row_that_was_not_saved_is_not_called_saved(client, owner, say):
    space = say("Làm trang văn phòng", answer(page()))["space"]["id"]
    call = {"tool": "space_write", "args": {"space": space, "list": "khong_co", "action": "add", "row": '{"Tên": "Lan"}'}, "id": "1"}
    out = say("Thêm khách Lan", call, "Dạ, em đã thêm khách Lan vào trang.", spaceId=space)
    assert "chưa lưu được" in out["answer"] and "đã thêm" not in out["answer"]


def test_a_page_reads_the_cash_book_that_its_reader_may_see(client, team, owner, say):
    boss, staff = team
    space = say("Làm trang tổng quan", answer(page()))["space"]["id"]
    client.post("/v1/cash-book", json={"kind": "in", "amount": 800000, "category": "sales"}, headers=boss)
    cash = client.get(f"/v1/spaces/{space}/live/cash", headers=boss).json()["value"]
    assert "800.000" in cash["moneyIn"] and len(cash["latest"]) == 1
    client.patch(f"/v1/spaces/{space}", json={"team": True}, headers=boss)
    assert client.get(f"/v1/spaces/{space}/live/cash", headers=staff).status_code == 403
