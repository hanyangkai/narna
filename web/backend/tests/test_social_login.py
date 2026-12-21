"""Google / GitHub account sign-in (mocked IdP)."""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlparse

from app.models import Organization, SocialIdentity


class _FakeResponse:
    def __init__(self, payload, status=200):
        self._payload = payload if isinstance(payload, (bytes, bytearray)) else json.dumps(payload).encode()
        self.status = status

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_auth_config_lists_social_providers(client, monkeypatch):
    monkeypatch.delenv("NARNA_GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("NARNA_GOOGLE_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GITHUB_CLIENT_ID", raising=False)
    monkeypatch.delenv("NARNA_CLIENT_ID", raising=False)
    monkeypatch.delenv("NARNA_CLIENT_SECRET", raising=False)
    cfg = client.get("/v1/auth/config")
    assert cfg.status_code == 200
    body = cfg.json()
    ids = {row["id"]: row for row in body["socialProviders"]}
    assert ids["google"]["available"] is False
    assert ids["github"]["available"] is False

    monkeypatch.setenv("NARNA_GOOGLE_CLIENT_ID", "g-client")
    monkeypatch.setenv("NARNA_GOOGLE_CLIENT_SECRET", "g-secret")
    monkeypatch.setenv("NARNA_CLIENT_ID", "gh-client")
    monkeypatch.setenv("NARNA_CLIENT_SECRET", "gh-secret")
    cfg2 = client.get("/v1/auth/config")
    ids2 = {row["id"]: row for row in cfg2.json()["socialProviders"]}
    assert ids2["google"]["available"] is True
    assert ids2["github"]["available"] is True


def test_google_oauth_start_and_callback_creates_account(client, monkeypatch):
    monkeypatch.setenv("NARNA_GOOGLE_CLIENT_ID", "g-client")
    monkeypatch.setenv("NARNA_GOOGLE_CLIENT_SECRET", "g-secret")
    monkeypatch.setenv("UAP_SITE_URL", "https://narna.org")

    start = client.get("/v1/auth/oauth/google/start?next=/app", follow_redirects=False)
    assert start.status_code == 302
    loc = start.headers["location"]
    assert loc.startswith("https://accounts.google.com/o/oauth2/v2/auth")
    query = parse_qs(urlparse(loc).query)
    state = query["state"][0]
    assert query["client_id"] == ["g-client"]
    assert "openid" in query["scope"][0]

    calls: list[str] = []

    def fake_urlopen(request, timeout=20):  # noqa: ARG001
        url = request.full_url if hasattr(request, "full_url") else request.get_full_url()
        calls.append(url)
        if "oauth2.googleapis.com/token" in url:
            return _FakeResponse({"access_token": "atok"})
        if "openidconnect.googleapis.com" in url:
            return _FakeResponse(
                {
                    "sub": "google-sub-1",
                    "email": "Owner@Example.com",
                    "email_verified": True,
                    "name": "Owner",
                }
            )
        raise AssertionError(url)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    callback = client.get(
        f"/v1/auth/oauth/google/callback?code=auth-code&state={state}",
        follow_redirects=False,
    )
    assert callback.status_code == 302, callback.text
    recover = callback.headers["location"]
    assert recover.startswith("https://narna.org/account/recover?token=")
    token = parse_qs(urlparse(recover).query)["token"][0]

    claimed = client.post("/v1/auth/recovery/claim", json={"token": token})
    assert claimed.status_code == 200, claimed.text
    key = claimed.json()["apiKey"]
    assert key.startswith("uap_live_")

    me = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {key}"})
    assert me.status_code == 200
    assert me.json()["email"] == "owner@example.com"

    # Second login links the same org via SocialIdentity
    start2 = client.get("/v1/auth/oauth/google/start?next=/app", follow_redirects=False)
    state2 = parse_qs(urlparse(start2.headers["location"]).query)["state"][0]
    callback2 = client.get(
        f"/v1/auth/oauth/google/callback?code=auth-code-2&state={state2}",
        follow_redirects=False,
    )
    token2 = parse_qs(urlparse(callback2.headers["location"]).query)["token"][0]
    claimed2 = client.post("/v1/auth/recovery/claim", json={"token": token2})
    me2 = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {claimed2.json()['apiKey']}"})
    assert me2.json()["orgId"] == me.json()["orgId"]

    from app.database import SessionLocal

    db = SessionLocal()
    try:
        org = db.query(Organization).filter(Organization.email == "owner@example.com").one()
        links = db.query(SocialIdentity).filter(SocialIdentity.org_id == org.id).all()
        assert len(links) == 1
        assert links[0].provider == "google"
        assert links[0].subject == "google-sub-1"
    finally:
        db.close()


def test_github_oauth_uses_verified_email(client, monkeypatch):
    monkeypatch.setenv("NARNA_CLIENT_ID", "gh-client")
    monkeypatch.setenv("NARNA_CLIENT_SECRET", "gh-secret")
    monkeypatch.setenv("UAP_SITE_URL", "https://narna.org")

    start = client.get("/v1/auth/oauth/github/start?next=/social-business&product=shop", follow_redirects=False)
    assert start.status_code == 302
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]

    def fake_urlopen(request, timeout=20):  # noqa: ARG001
        url = request.full_url if hasattr(request, "full_url") else request.get_full_url()
        if "github.com/login/oauth/access_token" in url:
            return _FakeResponse({"access_token": "ghtok"})
        if url.endswith("/user/emails") or url.rstrip("/").endswith("/user/emails"):
            return _FakeResponse(
                [
                    {"email": "other@example.com", "primary": False, "verified": True},
                    {"email": "Gh@Example.com", "primary": True, "verified": True},
                ]
            )
        if "api.github.com/user" in url:
            return _FakeResponse({"id": 42, "login": "ghuser", "email": None, "name": "GH"})
        raise AssertionError(url)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    callback = client.get(
        f"/v1/auth/oauth/github/callback?code=x&state={state}",
        follow_redirects=False,
    )
    assert callback.status_code == 302
    assert "next=shop" in callback.headers["location"]
    token = parse_qs(urlparse(callback.headers["location"]).query)["token"][0]
    claimed = client.post("/v1/auth/recovery/claim", json={"token": token})
    assert claimed.status_code == 200
    me = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {claimed.json()['apiKey']}"})
    assert me.json()["email"] == "gh@example.com"


def test_oauth_start_without_secrets_is_503(client, monkeypatch):
    monkeypatch.delenv("NARNA_GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("NARNA_GOOGLE_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    res = client.get("/v1/auth/oauth/google/start", follow_redirects=False)
    assert res.status_code == 503
