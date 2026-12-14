"""Shopee Open Platform v2 settings (read lazily from the environment)."""

from __future__ import annotations

from ... import config as core
from ..marketplace import config as mp_config

# Hosts: https://open.shopee.com developer guide "API calls" (id 16) + "Authorization and Authentication" (id 20).
LIVE_API_HOST = "https://partner.shopeemobile.com"
SANDBOX_API_HOST = "https://openplatform.sandbox.test-stable.shopee.sg"
LIVE_AUTH_URL = "https://open.shopee.com/auth"
SANDBOX_AUTH_URL = "https://open.sandbox.test-stable.shopee.com/auth"


def partner_id() -> int | None:
    raw = core.env("NANA_SHOPEE_PARTNER_ID")
    return int(raw) if raw.isdigit() else None


def partner_key() -> str:
    return core.env("NANA_SHOPEE_PARTNER_KEY")


def push_key() -> str:
    """Live Push partner key. Shopee decoupled it from the Open API partner key on 2025-02-14."""
    return core.env("NANA_SHOPEE_PUSH_KEY")


def push_key_previous() -> str:
    """Old push key, accepted for >= 1 day after the owner resets the key in the Console."""
    return core.env("NANA_SHOPEE_PUSH_KEY_PREVIOUS")


def sandbox() -> bool:
    return core.env("NANA_SHOPEE_ENV", "live").lower() == "sandbox"


def api_host() -> str:
    return (core.env("NANA_SHOPEE_API_HOST") or (SANDBOX_API_HOST if sandbox() else LIVE_API_HOST)).rstrip("/")


def auth_url() -> str:
    return core.env("NANA_SHOPEE_AUTH_URL") or (SANDBOX_AUTH_URL if sandbox() else LIVE_AUTH_URL)


def push_url() -> str:
    """Callback URL exactly as registered in Console > Push Mechanism (it is part of the signed string)."""
    return core.env("NANA_SHOPEE_PUSH_URL") or mp_config.webhook_url("shopee")


def missing_live_config() -> list[str]:
    missing = []
    if partner_id() is None:
        missing.append("NANA_SHOPEE_PARTNER_ID")
    if not partner_key():
        missing.append("NANA_SHOPEE_PARTNER_KEY")
    return missing
