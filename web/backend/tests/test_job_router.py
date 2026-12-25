"""Background tenant jobs use hosted Gemini when the account has no key."""

from __future__ import annotations

from pathlib import Path

from app.job_router import hosted_or_mock, llm_override, router_for_tenant_workspace


def test_hosted_router_prefers_gemini(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("NANA_GEMINI_API_KEY", "free-gemini")
    monkeypatch.delenv("NANA_OPENROUTER_API_KEY", raising=False)
    router = hosted_or_mock()
    assert router.provider == "gemini"
    assert getattr(router, "hosted_free", False) is True
    assert llm_override(router) is None
    tenant = tmp_path / "org_missing"
    # Unknown org falls back to the hosted model instead of mock.
    fallback = router_for_tenant_workspace(tenant)
    assert fallback.provider == "gemini"


def test_health_reports_hosted_gemini_without_the_key(client, monkeypatch):
    monkeypatch.setenv("NANA_GEMINI_API_KEY", "free-gemini")
    response = client.get("/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["hostedModel"]["provider"] == "gemini"
    assert "free-gemini" not in response.text
    assert body["sandbox"]["mode"] == "off"
