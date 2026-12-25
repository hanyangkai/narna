"""The /app model catalog lists only providers that can execute."""

from __future__ import annotations

from fastapi import HTTPException

from app.main import _router_for_org
from app.models import Organization


HOSTED_KEYS = (
    "NANA_GEMINI_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "UAP_GEMINI_API_KEY",
    "NANA_OPENROUTER_API_KEY",
)


def _clear_hosted(monkeypatch):
    for name in HOSTED_KEYS:
        monkeypatch.delenv(name, raising=False)


def test_catalog_requires_api_key(client):
    response = client.get("/v1/agent/models/catalog")
    assert response.status_code == 401


def test_catalog_omits_mock_when_no_live_model(client, monkeypatch):
    _clear_hosted(monkeypatch)
    signup = client.post("/v1/auth/signup", json={"email": "catalog-empty@example.com", "password": "password12"})
    assert signup.status_code == 200
    key = signup.json()["apiKey"]
    response = client.get("/v1/agent/models/catalog", headers={"Authorization": f"Bearer {key}"})
    assert response.status_code == 200
    body = response.json()
    assert body["models"] == []
    assert body["liveAvailable"] is False
    assert body["mockFallback"] is True


def test_catalog_lists_hosted_gemini(client, monkeypatch):
    _clear_hosted(monkeypatch)
    monkeypatch.setenv("NANA_GEMINI_API_KEY", "free-gemini")
    signup = client.post("/v1/auth/signup", json={"email": "catalog-gemini@example.com", "password": "password12"})
    key = signup.json()["apiKey"]
    response = client.get("/v1/agent/models/catalog", headers={"Authorization": f"Bearer {key}"})
    assert response.status_code == 200
    models = response.json()["models"]
    assert models == [{
        "id": "hosted:gemini:gemini-3.5-flash-lite",
        "provider": "gemini",
        "model": "gemini-3.5-flash-lite",
        "label": "Gemini · gemini-3.5-flash-lite",
        "source": "hosted",
        "live": True,
    }]
    assert "free-gemini" not in response.text


def test_hosted_override_selects_requested_provider(monkeypatch):
    _clear_hosted(monkeypatch)
    monkeypatch.setenv("NANA_GEMINI_API_KEY", "free-gemini")
    monkeypatch.setenv("NANA_OPENROUTER_API_KEY", "free-openrouter")
    org = Organization(name="anon_test", plan="free")
    router = _router_for_org(org, override={"provider": "openrouter", "modelReason": "openrouter/free"})
    assert router.provider == "openrouter"
    assert router.models["reason"] == "openrouter/free"
    # The chosen model answers first. The other hosted one is only used when it is busy.
    assert [row.api_key for row in router.routers] == ["free-openrouter", "free-gemini"]


def test_hosted_override_rejects_unavailable_model(monkeypatch):
    _clear_hosted(monkeypatch)
    monkeypatch.setenv("NANA_GEMINI_API_KEY", "free-gemini")
    org = Organization(name="anon_test", plan="free")
    try:
        _router_for_org(org, override={"provider": "openai", "modelReason": "gpt-4o"})
    except HTTPException as exc:
        assert exc.status_code == 400
    else:
        raise AssertionError("unavailable model was accepted")
