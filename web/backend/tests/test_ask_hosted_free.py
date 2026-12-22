"""Hosted Ask uses the free server model when the user has no BYOK key."""

from __future__ import annotations

from app.main import _router_for_org
from app.models import Organization


def test_router_uses_hosted_gemini_when_user_has_no_key(monkeypatch):
    monkeypatch.setenv("NANA_GEMINI_API_KEY", "free-gemini")
    monkeypatch.delenv("NANA_OPENROUTER_API_KEY", raising=False)
    org = Organization(name="anon_test", plan="free")
    router = _router_for_org(org)
    assert router.provider == "gemini"
    assert getattr(router, "hosted_free", False) is True
    assert router.api_key == "free-gemini"


def test_router_keeps_user_byok(monkeypatch):
    monkeypatch.setenv("NANA_GEMINI_API_KEY", "free-gemini")
    org = Organization(name="anon_test", plan="free")
    router = _router_for_org(org, override={"apiKey": "user-or", "provider": "openrouter"})
    assert router.provider == "openrouter"
    assert router.api_key == "user-or"
    assert getattr(router, "hosted_free", False) is False


def test_router_stays_mock_without_any_key(monkeypatch):
    for name in (
        "NANA_GEMINI_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "UAP_GEMINI_API_KEY",
        "NANA_OPENROUTER_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    org = Organization(name="anon_test", plan="free")
    router = _router_for_org(org)
    assert router.provider == "mock"


def test_router_accepts_google_api_key_alias(monkeypatch):
    for name in (
        "NANA_GEMINI_API_KEY",
        "GEMINI_API_KEY",
        "UAP_GEMINI_API_KEY",
        "NANA_OPENROUTER_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", "google-gemini")
    org = Organization(name="anon_test", plan="free")
    router = _router_for_org(org)
    assert router.provider == "gemini"
    assert getattr(router, "hosted_free", False) is True
    assert router.api_key == "google-gemini"
