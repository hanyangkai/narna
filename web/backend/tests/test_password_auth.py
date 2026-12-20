"""Email + password auth: signup, login, set-password; magic-link & access-code unchanged."""

from __future__ import annotations

import hashlib

from app import account
from app.models import ApiKey, Organization
from app.passwords import hash_password, verify_password


def test_scrypt_hash_roundtrip():
    h = hash_password("correct-horse")
    assert h.startswith("scrypt$")
    assert verify_password("correct-horse", h)
    assert not verify_password("wrong-password", h)
    assert not verify_password("correct-horse", None)
    assert not verify_password("correct-horse", "not-a-hash")


def test_signup_with_password_and_login(client):
    r = client.post(
        "/v1/auth/signup",
        json={
            "email": "Owner@Example.com",
            "name": "Shop A",
            "password": "secret123",
            "product": "shop",
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["apiKey"].startswith("uap_live_")
    assert body["email"] == "owner@example.com"
    # Never echo password / hash
    assert "password" not in body
    assert "password_hash" not in body

    me = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {body['apiKey']}"})
    assert me.status_code == 200
    assert me.json()["hasPassword"] is True

    bad = client.post(
        "/v1/auth/login",
        json={"email": "owner@example.com", "password": "wrong-password"},
    )
    assert bad.status_code == 401
    assert bad.json()["detail"] == "invalid email or password"
    assert "password" not in bad.text.lower() or "invalid" in bad.json()["detail"]

    missing = client.post(
        "/v1/auth/login",
        json={"email": "nobody@example.com", "password": "secret123"},
    )
    assert missing.status_code == 401
    assert missing.json()["detail"] == "invalid email or password"

    ok = client.post(
        "/v1/auth/login",
        json={"email": "Owner@Example.com", "password": "secret123"},
    )
    assert ok.status_code == 200, ok.text
    login = ok.json()
    assert login["apiKey"].startswith("uap_live_")
    assert login["apiKey"] != body["apiKey"]  # fresh key
    assert login["email"] == "owner@example.com"
    assert "password" not in login

    me2 = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {login['apiKey']}"})
    assert me2.status_code == 200 and me2.json()["email"] == "owner@example.com"


def test_signup_without_password_still_works(client):
    r = client.post("/v1/auth/signup", json={"email": "nopw@example.com", "product": "shop"})
    assert r.status_code == 200
    key = r.json()["apiKey"]
    me = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {key}"})
    assert me.json()["hasPassword"] is False

    fail = client.post(
        "/v1/auth/login",
        json={"email": "nopw@example.com", "password": "anything1"},
    )
    assert fail.status_code == 401


def test_signup_password_length_validation(client):
    short = client.post(
        "/v1/auth/signup",
        json={"email": "short@example.com", "password": "short"},
    )
    assert short.status_code == 400
    long_pw = "x" * 65
    long = client.post(
        "/v1/auth/signup",
        json={"email": "long@example.com", "password": long_pw},
    )
    assert long.status_code == 400


def test_set_password_for_existing_api_key_user(client, db):
    """Reviewer / access-code path: org already has uap_live_… key, then sets password."""
    key = "uap_live_reviewer_test_key_0000000001"
    org = Organization(name="reviewer", plan="free", email="99xexchange+nanareviewer@mail.grokbot.com")
    db.add(org)
    db.flush()
    db.add(
        ApiKey(
            org_id=org.id,
            key_prefix=key[:16],
            key_hash=hashlib.sha256(key.encode()).hexdigest(),
            label="access-code",
        )
    )
    db.commit()

    headers = {"Authorization": f"Bearer {key}"}
    before = client.get("/v1/auth/me", headers=headers)
    assert before.status_code == 200
    assert before.json()["hasPassword"] is False

    set_r = client.post("/v1/auth/set-password", json={"password": "ReviewerPass49chars!"}, headers=headers)
    assert set_r.status_code == 200, set_r.text
    assert set_r.json()["ok"] is True

    after = client.get("/v1/auth/me", headers=headers)
    assert after.json()["hasPassword"] is True

    login = client.post(
        "/v1/auth/login",
        json={
            "email": "99xexchange+nanareviewer@mail.grokbot.com",
            "password": "ReviewerPass49chars!",
        },
    )
    assert login.status_code == 200
    assert login.json()["apiKey"].startswith("uap_live_")

    # Access code (original key) still authenticates
    still = client.get("/v1/auth/me", headers=headers)
    assert still.status_code == 200

    # Update password again
    upd = client.post("/v1/auth/set-password", json={"password": "NewPass1234"}, headers=headers)
    assert upd.status_code == 200
    assert (
        client.post(
            "/v1/auth/login",
            json={"email": "99xexchange+nanareviewer@mail.grokbot.com", "password": "ReviewerPass49chars!"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/v1/auth/login",
            json={"email": "99xexchange+nanareviewer@mail.grokbot.com", "password": "NewPass1234"},
        ).status_code
        == 200
    )


def test_set_password_requires_auth(client):
    r = client.post("/v1/auth/set-password", json={"password": "secret123"})
    assert r.status_code in (401, 403)


def test_magic_link_still_works_after_password_feature(client, monkeypatch):
    client.post(
        "/v1/auth/signup",
        json={"email": "magic@example.com", "password": "secret123", "product": "shop"},
    )
    links = []
    monkeypatch.setattr(account, "mail_configured", lambda: True)
    monkeypatch.setattr(
        account, "send_shop_recovery_email", lambda *, to, token: links.append(token) or True
    )
    r = client.post("/v1/auth/recovery", json={"email": "magic@example.com", "product": "shop"})
    assert r.status_code == 200 and r.json()["emailSent"] is True
    claim = client.post("/v1/auth/recovery/claim", json={"token": links[0]})
    assert claim.status_code == 200
    key = claim.json()["apiKey"]
    assert key.startswith("uap_live_")
    me = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {key}"})
    assert me.status_code == 200
    # Password login still works after magic-link claim
    assert (
        client.post(
            "/v1/auth/login",
            json={"email": "magic@example.com", "password": "secret123"},
        ).status_code
        == 200
    )


def test_password_hash_migration_column(client, db):
    """Idempotent schema: password_hash column exists and is nullable."""
    from sqlalchemy import inspect

    from app.database import engine

    cols = {c["name"] for c in inspect(engine).get_columns("organizations")}
    assert "password_hash" in cols
    org = db.query(Organization).filter(Organization.email == None).first()  # noqa: E711
    # Fresh org without password
    o = Organization(name="mig", plan="free", email="mig@example.com")
    db.add(o)
    db.commit()
    db.refresh(o)
    assert o.password_hash is None
