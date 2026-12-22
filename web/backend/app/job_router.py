"""Pick the model for a tenant job: the account key, otherwise hosted Gemini."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from uap.model_router import ModelRouter


def hosted_or_mock() -> Any:
    from uap.hosted_free import hosted_free_router

    hosted = hosted_free_router()
    if hosted is not None:
        return hosted
    return ModelRouter(provider="mock")


def router_for_tenant_workspace(workspace: Path) -> Any:
    name = workspace.name
    if workspace.parent.name == "guest":
        return hosted_or_mock()
    if not name.startswith("org_"):
        return hosted_or_mock()
    try:
        org_id = int(name.split("_", 1)[1])
    except ValueError:
        return hosted_or_mock()
    from .database import SessionLocal
    from .main import _router_for_org
    from .models import Organization

    db = SessionLocal()
    try:
        org = db.get(Organization, org_id)
        if org is None:
            return hosted_or_mock()
        return _router_for_org(org)
    finally:
        db.close()


def llm_override(router: Any) -> dict[str, str] | None:
    """BYOK credentials for one sandbox job. Hosted Gemini stays in the broker env."""
    if getattr(router, "hosted_free", False):
        return None
    key = str(getattr(router, "api_key", "") or "").strip()
    provider = str(getattr(router, "provider", "") or "").strip().lower()
    if not key or provider in {"", "mock"}:
        return None
    models = getattr(router, "models", None) or {}
    model = str(models.get("reason") or models.get("cheap") or "").strip()
    out = {"provider": provider, "apiKey": key}
    if model:
        out["model"] = model
    base = str(getattr(router, "base_url", "") or "").strip()
    if base:
        out["baseUrl"] = base
    return out
