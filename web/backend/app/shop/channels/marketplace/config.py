"""Settings shared by every marketplace channel (channel-specific ones live in each subpackage)."""

from __future__ import annotations

from ... import config as core


def api_base_url() -> str:
    """Public base URL of the NARNA API (used to build OAuth redirect / push callback URLs)."""
    return core.env("NANA_SHOP_API_URL", "https://api.narna.org").rstrip("/")


def ui_url() -> str:
    return core.public_base_url()


def callback_url(channel: str) -> str:
    return f"{api_base_url()}/v1/shop/marketplaces/{channel}/callback"


def webhook_url(channel: str) -> str:
    return f"{api_base_url()}/v1/shop/marketplaces/{channel}/webhook"
