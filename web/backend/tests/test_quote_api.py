"""Quote requests: messages are written for each provider, and each one is sent only by its own tap."""

from __future__ import annotations

import pytest

from app import quote_api

BODY = {
    "service": "thợ sửa máy lạnh", "area": "quận 7 TPHCM", "details": "Máy 1.5HP không lạnh, sáng thứ Bảy", "sessionId": "ses_1",
    "providers": [
        {"name": "Điện lạnh A", "url": "https://a.example", "price": "Từ 100.000đ", "phone": "0901 234 567", "email": "a@dienlanh.vn"},
        {"name": "Điện lạnh B", "url": "javascript:alert(1)", "price": "", "phone": "1900 636 008", "email": ""},
    ],
}


class Gmail:
    """Stands in for the person's Gmail. No test sends a real message."""

    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.result: dict = {"ok": True, "threadId": "t1"}
        self.inbox: list[dict] = []

    def __call__(self, _ws, action, args, *, approved=False, actor=""):
        if action == "gmail.send":
            assert approved
            self.sent.append(args)
            return self.result
        if action == "gmail.search":
            return {"ok": True, "messages": [{"id": mail["id"], "threadId": mail["threadId"]} for mail in self.inbox]}
        return {"ok": True, "message": next(mail for mail in self.inbox if mail["id"] == args["message_id"])}


@pytest.fixture()
def gmail(monkeypatch):
    fake = Gmail()
    monkeypatch.setattr("uap.universal_connect.runtime.execute_action", fake)
    return fake


def _account(client, label: str) -> dict[str, str]:
    response = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['apiKey']}"}


@pytest.fixture()
def asker(client):
    return _account(client, "asker")


def _start(client, headers) -> dict:
    response = client.post("/v1/quotes", json=BODY, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["quote"]


def test_writing_the_messages_sends_nothing(client, asker, gmail):
    first, second = _start(client, asker)["items"]
    assert first["status"] == second["status"] == "draft"
    assert "thợ sửa máy lạnh ở quận 7 TPHCM. Máy 1.5HP không lạnh, sáng thứ Bảy." in first["message"]
    assert (first["phone"], first["zalo"]) == ("0901234567", True)
    assert (second["phone"], second["zalo"], second["url"]) == ("1900636008", False, "")
    assert gmail.sent == []
    listed = client.get("/v1/quotes?session=ses_1", headers=asker).json()
    assert listed["gmail"] is False and len(listed["quotes"]) == 1
    assert client.get("/v1/quotes?session=other", headers=asker).json()["quotes"] == []


def test_one_tap_sends_one_mail_with_the_text_that_was_seen(client, asker, gmail):
    item = _start(client, asker)["items"][0]
    url = f"/v1/quotes/items/{item['id']}/send"
    assert client.post(url, json={"to": "other@x.vn", "message": "a"}, headers=asker).status_code == 400
    assert client.post(url, json={"to": item["email"], "message": " "}, headers=asker).status_code == 400
    assert gmail.sent == []
    sent = client.post(url, json={"to": item["email"], "message": "Báo giá giúp mình"}, headers=asker)
    assert sent.json()["item"]["status"] == "sent" and sent.json()["item"]["sentBy"] == "gmail"
    assert gmail.sent == [{"to": "a@dienlanh.vn", "subject": "Hỏi giá: thợ sửa máy lạnh ở quận 7 TPHCM", "body": "Báo giá giúp mình"}]
    assert client.post(url, json={"to": item["email"], "message": "lần hai"}, headers=asker).status_code == 409
    assert client.patch(f"/v1/quotes/items/{item['id']}", json={"message": "sửa"}, headers=asker).status_code == 409
    assert len(gmail.sent) == 1


def test_an_unconfirmed_mail_is_not_sent_again(client, asker, gmail):
    item = _start(client, asker)["items"][0]
    body = {"to": item["email"], "message": item["message"]}
    gmail.result = {"ok": False, "code": "execution_failed", "error": "timed out"}
    assert client.post(f"/v1/quotes/items/{item['id']}/send", json=body, headers=asker).status_code == 502
    assert client.post(f"/v1/quotes/items/{item['id']}/send", json=body, headers=asker).status_code == 409
    assert len(gmail.sent) == 1
    back = client.patch(f"/v1/quotes/items/{item['id']}", json={"notSent": True}, headers=asker)
    assert back.json()["item"]["status"] == "draft"


def test_without_gmail_the_message_stays_a_draft(client, asker, gmail):
    item = _start(client, asker)["items"][0]
    gmail.result = {"ok": False, "code": "not_connected"}
    refused = client.post(f"/v1/quotes/items/{item['id']}/send", json={"to": item["email"], "message": "a"}, headers=asker)
    assert refused.status_code == 409 and refused.json()["detail"] == "connect gmail"
    assert client.get("/v1/quotes", headers=asker).json()["quotes"][0]["items"][0]["status"] == "draft"


def test_sent_by_hand_and_a_pasted_answer(client, asker, gmail):
    item = _start(client, asker)["items"][1]
    url = f"/v1/quotes/items/{item['id']}"
    assert client.patch(url, json={"sentBy": "gmail"}, headers=asker).status_code == 400
    assert client.patch(url, json={"sentBy": "call"}, headers=asker).json()["item"]["status"] == "sent"
    saved = client.patch(url, json={"reply": "Vệ sinh 150k, nạp gas 200.000 - 300.000đ, gọi 0901234567"}, headers=asker).json()["item"]
    assert saved["replyPrices"] == [150000, 200000, 300000]
    assert gmail.sent == []


def test_answers_come_from_the_same_conversation_only(client, asker, gmail):
    quote = _start(client, asker)
    item = quote["items"][0]
    client.post(f"/v1/quotes/items/{item['id']}/send", json={"to": item["email"], "message": item["message"]}, headers=asker)
    url = f"/v1/quotes/{quote['id']}/replies"
    gmail.inbox = [{"id": "m1", "threadId": "another", "text": "Khuyến mãi 99.000đ"}]
    assert client.post(url, headers=asker).json()["found"] == 0
    gmail.inbox.append({"id": "m2", "threadId": "t1", "text": "Dạ 250.000đ một máy ạ\n\nVào Th 7, 26 thg 12, 2026 A đã viết:\n> giá cũ 900.000đ"})
    data = client.post(url, headers=asker).json()
    assert data["found"] == 1 and data["quote"]["items"][0]["reply"] == "Dạ 250.000đ một máy ạ"
    assert data["quote"]["items"][0]["replyPrices"] == [250000]


def test_html_mail_keeps_only_the_answer():
    assert quote_api.own_words("Dạ 250k ạ\n<div>Dạ 250k ạ</div><blockquote>900k</blockquote>") == "Dạ 250k ạ"
    assert quote_api.own_words("<div>Dạ 250k ạ</div><blockquote>900k</blockquote>").strip() == "Dạ 250k ạ"


def test_another_account_cannot_see_or_send(client, asker, gmail):
    quote = _start(client, asker)
    item = quote["items"][0]
    other = _account(client, "stranger")
    assert client.get("/v1/quotes", headers=other).json()["quotes"] == []
    assert client.patch(f"/v1/quotes/items/{item['id']}", json={"reply": "x"}, headers=other).status_code == 404
    assert client.post(f"/v1/quotes/items/{item['id']}/send", json={"to": item["email"], "message": "x"}, headers=other).status_code == 404
    assert client.post(f"/v1/quotes/{quote['id']}/replies", headers=other).status_code == 404
    assert gmail.sent == []


@pytest.mark.parametrize("providers", [[], "x", [{"name": "A"}], [{"name": "", "phone": "0901234567"}], [{"name": "A", "phone": "0901234567"}] * 6])
def test_refuses_bad_providers(client, asker, providers):
    assert client.post("/v1/quotes", json={**BODY, "providers": providers}, headers=asker).status_code == 400


def test_a_daily_limit(client, asker, monkeypatch):
    monkeypatch.setattr(quote_api, "MAX_PER_DAY", 1)
    _start(client, asker)
    assert client.post("/v1/quotes", json=BODY, headers=asker).status_code == 429
