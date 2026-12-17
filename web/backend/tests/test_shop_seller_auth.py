"""Nana Shop seller sign-up / sign-in: Vietnamese emails, no API key shown, link returns to /shop."""

from app import account


def test_shop_signup_sends_vietnamese_welcome_without_key(client, monkeypatch):
    sent = {}
    monkeypatch.setattr(account, "mail_configured", lambda: True)
    monkeypatch.setattr(account, "send_shop_welcome_email", lambda *, to, name: sent.update(to=to, name=name) or True)
    monkeypatch.setattr(account, "send_welcome_email", lambda **kw: (_ for _ in ()).throw(AssertionError("dev email")))

    r = client.post("/v1/auth/signup", json={"email": "Shop@Example.com", "name": "Thời trang Mây", "product": "shop"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["apiKey"].startswith("uap_live_")
    assert sent == {"to": "shop@example.com", "name": "Thời trang Mây"}

    dup = client.post("/v1/auth/signup", json={"email": "shop@example.com", "product": "shop"})
    assert dup.status_code == 409
    assert "đã có tài khoản" in dup.json()["detail"]


def test_shop_recovery_link_returns_to_shop(client, monkeypatch):
    client.post("/v1/auth/signup", json={"email": "seller@example.com", "product": "shop"})
    links = []
    monkeypatch.setattr(account, "mail_configured", lambda: True)
    monkeypatch.setattr(account, "send_shop_recovery_email", lambda *, to, token: links.append(token) or True)
    r = client.post("/v1/auth/recovery", json={"email": "seller@example.com", "product": "shop"})
    assert r.status_code == 200 and r.json()["emailSent"] is True
    claim = client.post("/v1/auth/recovery/claim", json={"token": links[0]})
    assert claim.status_code == 200 and claim.json()["apiKey"].startswith("uap_live_")


def test_shop_recovery_email_link(monkeypatch):
    from app import mail

    captured = {}
    monkeypatch.setattr(mail, "_send", lambda to, subject, text, html=None: captured.update(text=text, subject=subject) or True)
    assert mail.send_shop_recovery_email(to="a@b.vn", token="tok123")
    assert "/account/recover?token=tok123&next=shop" in captured["text"]
    assert "Nana Shop" in captured["subject"]


def test_default_signup_still_dev_flow(client, monkeypatch):
    monkeypatch.setattr(account, "mail_configured", lambda: True)
    called = []
    monkeypatch.setattr(account, "send_welcome_email", lambda **kw: called.append(kw) or True)
    r = client.post("/v1/auth/signup", json={"email": "dev@example.com"})
    assert r.status_code == 200 and called
