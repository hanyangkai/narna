"""Lazada Open Platform settings (read lazily). Vietnam is the default region."""

from __future__ import annotations

from ... import config as core
from ..marketplace import config as mp_config

# Region API gateways (official API docs, "Endpoints"). The OAuth host is shared by every country.
REGION_HOSTS = {
    "vn": "https://api.lazada.vn/rest",
    "sg": "https://api.lazada.sg/rest",
    "ph": "https://api.lazada.com.ph/rest",
    "my": "https://api.lazada.com.my/rest",
    "th": "https://api.lazada.co.th/rest",
    "id": "https://api.lazada.co.id/rest",
}
AUTHORIZE_URL = "https://auth.lazada.com/oauth/authorize"
AUTH_REST = "https://auth.lazada.com/rest"


def app_key() -> str:
    return core.env("NANA_LAZADA_APP_KEY")


def app_secret() -> str:
    return core.env("NANA_LAZADA_APP_SECRET")


def default_region() -> str:
    r = core.env("NANA_LAZADA_REGION", "vn").lower()
    return r if r in REGION_HOSTS else "vn"


def api_host(region: str | None = None) -> str:
    return core.env("NANA_LAZADA_API_HOST").rstrip("/") or REGION_HOSTS.get((region or default_region()).lower(), REGION_HOSTS["vn"])


def im_enabled() -> bool:
    """Feature flag for buyer chat (needs the 'ERP IM Chat' app category + Service Provider role)."""
    return core.env("NANA_LAZADA_IM_ENABLED").lower() in ("1", "true", "yes", "on")


def callback_url() -> str:
    """OAuth redirect_uri: must match the callback URL configured on the Lazada app exactly."""
    return core.env("NANA_LAZADA_CALLBACK_URL") or mp_config.callback_url("lazada")


def missing_live_config() -> list[str]:
    return [n for n, v in (("NANA_LAZADA_APP_KEY", app_key()), ("NANA_LAZADA_APP_SECRET", app_secret())) if not v]
