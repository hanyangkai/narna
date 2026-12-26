"""Forms on other sites: read first, sent only by the person's tap, and once. No test opens a real page."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from uap import form_fill

FIELDS = [
    {"id": "0", "label": "Họ tên", "type": "text", "options": [], "required": True, "max": 0, "consent": False},
    {"id": "1", "label": "Dịch vụ", "type": "select", "options": ["Cắt tóc"], "required": False, "max": 0, "consent": False},
]


class Site:
    def __init__(self) -> None:
        self.found = {"title": "Salon", "url": "https://salon.vn/dat-lich", "fields": FIELDS, "button": "Đặt lịch", "blocked": "", "signature": "s1"}
        self.sent: list[tuple] = []
        self.error: Exception | None = None

    def read(self, url):
        return self.found

    def send(self, url, fields, values, signature):
        if self.error:
            raise self.error
        self.sent.append((url, values, signature))
        return {"state": "sent", "reply": "Đã nhận", "shot": "abc"}


@pytest.fixture()
def site(monkeypatch):
    fake = Site()
    monkeypatch.setattr(form_fill, "read_form", fake.read)
    monkeypatch.setattr(form_fill, "send_form", fake.send)
    monkeypatch.setattr("app.main._router_for_org", lambda _org: SimpleNamespace(complete=lambda **_k: SimpleNamespace(content='{"0": "Lan", "1": "Nhuộm"}')))
    return fake


def _account(client, label: str) -> dict[str, str]:
    response = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['apiKey']}"}


@pytest.fixture()
def person(client):
    return _account(client, "form-person")


def _read(client, headers) -> dict:
    response = client.post("/v1/forms", json={"url": "https://salon.vn/dat-lich", "details": "Lan, cắt tóc", "sessionId": "ses_f"}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["form"]


def test_form_is_sent_once_with_what_the_person_saw(client, person, site):
    form = _read(client, person)
    assert (form["values"], form["status"], site.sent) == ({"0": "Lan"}, "draft", [])
    sent = client.post(f"/v1/forms/{form['id']}/send", json={"values": {"0": "Lan Anh", "1": "Cắt tóc"}}, headers=person).json()["form"]
    assert (sent["status"], sent["reply"], sent["values"]) == ("sent", "Đã nhận", {"0": "Lan Anh", "1": "Cắt tóc"})
    again = client.post(f"/v1/forms/{form['id']}/send", json={"values": {"0": "Lan"}}, headers=person)
    assert again.status_code == 409 and again.json()["detail"]["code"] == "already_sent"
    assert site.sent == [("https://salon.vn/dat-lich", {"0": "Lan Anh", "1": "Cắt tóc"}, "s1")]
    assert [row["id"] for row in client.get("/v1/forms?session=ses_f", headers=person).json()["forms"]] == [form["id"]]


def test_a_value_the_form_does_not_offer_is_shown_not_dropped(client, person, site):
    form = _read(client, person)
    for values in ({"0": "Lan", "1": "Nhuộm"}, {"1": "Cắt tóc"}, {}):
        response = client.post(f"/v1/forms/{form['id']}/send", json={"values": values}, headers=person)
        assert response.status_code == 422 and response.json()["detail"]["code"] == "missing"
    assert site.sent == []


def test_known_failure_can_be_tried_again_and_an_unknown_one_cannot(client, person, site):
    form = _read(client, person)
    path = f"/v1/forms/{form['id']}/send"
    site.error = form_fill.FormProblem("not_sent", "Hết chỗ")
    failed = client.post(path, json={"values": {"0": "Lan"}}, headers=person)
    assert failed.status_code == 422 and failed.json()["detail"] == {"code": "not_sent", "message": "Hết chỗ"}
    site.error = RuntimeError("browser closed")
    assert client.post(path, json={"values": {"0": "Lan"}}, headers=person).json()["form"]["status"] == "unsure"
    site.error = None
    assert client.post(path, json={"values": {"0": "Lan"}}, headers=person).status_code == 409
    assert site.sent == []


def test_forms_with_payment_are_not_filled_or_sent(client, person, site):
    site.found = {**site.found, "blocked": "payment"}
    form = _read(client, person)
    assert form["values"] == {}
    assert client.post(f"/v1/forms/{form['id']}/send", json={"values": {"0": "Lan"}}, headers=person).status_code == 409
    assert site.sent == []


def test_forms_are_private_and_checked(client, person, site):
    form, other = _read(client, person), _account(client, "form-other")
    assert client.post(f"/v1/forms/{form['id']}/send", json={"values": {"0": "x"}}, headers=other).status_code == 404
    assert client.delete(f"/v1/forms/{form['id']}", headers=other).status_code == 404
    assert client.get("/v1/forms", headers=other).json()["forms"] == []
    assert client.post("/v1/forms", json={"url": "file:///etc/passwd", "details": "x"}, headers=person).status_code == 400
    assert client.delete(f"/v1/forms/{form['id']}", headers=person).status_code == 200
    assert client.get("/v1/forms", headers=person).json()["forms"] == []
