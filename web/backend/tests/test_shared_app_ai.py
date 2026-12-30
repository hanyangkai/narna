"""Visitors ask an app, NARNA answers from the owner's facts. Finished apps start a chat."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from uap.agent_artifacts import ArtifactStore

from app import main, shared_app_ai, shared_app_data
from app.app_templates import TEMPLATES
from app.shared_app_api import MAX_CHAT_CHARS
from app.tenants import tenant_workspace

PAGE = "<!doctype html><html><head><style>.secret{}</style></head><body><h1>Tiệm bánh</h1><script>const hidden=1;narna.ask('x')</script></body></html>"
LAN = {"X-Narna-Visitor": "a" * 32}


@pytest.fixture()
def model(monkeypatch):
    seen: list[dict] = []

    class Router:
        fail = False

        def complete(self, **kwargs):
            if self.fail:
                raise RuntimeError("provider key abc is wrong")
            seen.append(kwargs)
            return SimpleNamespace(content="Tiệm mở 8:00.")

    router = Router()
    monkeypatch.setattr(main, "_router_for_org", lambda org, **_: router)
    monkeypatch.setattr(shared_app_ai, "_asks", shared_app_ai.build_rate_limiter(limit_per_min=30))
    return SimpleNamespace(seen=seen, router=router)


@pytest.fixture()
def app_id(client, owner):
    made = ArtifactStore(tenant_workspace(owner["org_id"])).save(title="Tiệm bánh", text=PAGE, kind="html")
    return client.post("/v1/apps", json={"artifactId": made["artifactId"]}, headers=owner["headers"]).json()["app"]["id"]


def _set(client, owner, app_id, **body):
    return client.put(f"/v1/apps/{app_id}/ai", json={"on": True, "facts": "Mở cửa 8:00 đến 20:00.", "perDay": 50, **body}, headers=owner["headers"])


def _ask(client, app_id, question="Mấy giờ mở?"):
    return client.post(f"/a/{app_id}/ask", json={"question": question}, headers=LAN)


def test_answers_only_after_the_owner_turns_it_on(client, app_id, owner, other_owner, model):
    assert _ask(client, app_id).status_code == 403 and model.seen == []
    assert _set(client, other_owner, app_id).status_code == 404
    assert _set(client, owner, app_id).json()["ai"]["asks"] is True
    assert _ask(client, app_id).json()["answer"] == "Tiệm mở 8:00."
    system, user = model.seen[0]["messages"]
    assert "Mở cửa 8:00" in system["content"] and "Tiệm bánh" in system["content"] and "hidden" not in system["content"]
    assert user == {"role": "user", "content": "Mấy giờ mở?"} and "tools" not in model.seen[0]
    rows = client.get(f"/v1/apps/{app_id}/rows", headers=owner["headers"]).json()["rows"]
    assert rows[0]["data"] == {"Câu hỏi": "Mấy giờ mở?", "AI trả lời": "Tiệm mở 8:00."}
    assert client.get(f"/a/{app_id}/data/hoi-ai", headers=LAN).status_code == 404
    assert "do AI viết" in client.get(f"/a/{app_id}").text


def test_the_daily_limit_holds_and_starts_again_the_next_day(client, app_id, owner, model, monkeypatch):
    _set(client, owner, app_id, perDay=2)
    assert [_ask(client, app_id).status_code for _ in range(3)] == [200, 200, 409]
    monkeypatch.setattr(shared_app_ai, "_today", lambda: "2099-01-01")
    assert _ask(client, app_id).status_code == 200


def test_a_visitor_never_sees_why_the_model_failed(client, app_id, owner, model):
    _set(client, owner, app_id)
    model.router.fail = True
    answer = _ask(client, app_id)
    assert answer.status_code == 503 and "key" not in answer.text


@pytest.mark.parametrize("question", ["", " ", "x" * 501, "thẻ 4111 1111 1111 1111"])
def test_refuses_a_bad_question(client, app_id, owner, model, question):
    _set(client, owner, app_id)
    assert _ask(client, app_id, question).status_code == 400 and model.seen == []


@pytest.mark.parametrize("name", list(TEMPLATES))
def test_a_template_starts_a_chat_and_can_be_shared(client, owner, name):
    page = TEMPLATES[name]["page"]
    assert len(page) < MAX_CHAT_CHARS and "private" in shared_app_data.collections(page).values()
    made = client.post(f"/v1/app-templates/{name}", headers=owner["headers"]).json()
    chat = client.get(f"/v1/agent/sessions/{made['sessionId']}", headers=owner["headers"]).json()
    file = (chat.get("session") or chat)["messages"][0]["meta"]["files"][0]
    assert client.post("/v1/apps", json={"artifactId": file["artifactId"]}, headers=owner["headers"]).status_code == 200


def test_a_template_needs_an_account(client):
    assert len(client.get("/v1/app-templates").json()["templates"]) == len(TEMPLATES)
    assert client.post("/v1/app-templates/order").status_code == 401
