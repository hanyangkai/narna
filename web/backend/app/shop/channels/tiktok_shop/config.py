"""Environment-driven settings for the TikTok Shop channel (read lazily so tests can override).

Only `NANA_SHOP_MODE` is shared with the rest of the shop module; every other variable is
`NANA_TIKTOK_*` so this channel never collides with other channels' settings.

Aliases `TIKTOK_SHOP_APP_KEY` / `TIKTOK_SHOP_APP_SECRET` / `TIKTOK_SHOP_SERVICE_ID` are also
accepted so operators can use either naming convention on `api.narna.org`.
"""

from __future__ import annotations

from ... import config as shop_config

env = shop_config.env
is_live = shop_config.is_live
shop_mode = shop_config.shop_mode
report_missing = shop_config.report_missing
CHANNEL_SOON = shop_config.CHANNEL_SOON

DEFAULT_API_BASE = "https://open-api.tiktokglobalshop.com"
DEFAULT_AUTH_BASE = "https://auth.tiktok-shops.com"
# Non-US sellers (incl. Vietnam). US sellers use https://services.us.tiktokshop.com/open/authorize.
DEFAULT_AUTHORIZE_URL = "https://services.tiktokshop.com/open/authorize"

DEFAULT_WEBHOOK_URL = "https://api.narna.org/v1/shop/tiktok-shop/webhook"

CS_SCOPE = "seller.customer_service"

# Canonical names first; aliases accepted for ops convenience.
_APP_KEY_NAMES = ("NANA_TIKTOK_APP_KEY", "TIKTOK_SHOP_APP_KEY")
_APP_SECRET_NAMES = ("NANA_TIKTOK_APP_SECRET", "TIKTOK_SHOP_APP_SECRET")
_SERVICE_ID_NAMES = ("NANA_TIKTOK_SERVICE_ID", "TIKTOK_SHOP_SERVICE_ID")


def _first_env(*names: str, default: str = "") -> str:
    for name in names:
        value = env(name)
        if value:
            return value
    return default


def app_key() -> str:
    return _first_env(*_APP_KEY_NAMES)


def app_secret() -> str:
    return _first_env(*_APP_SECRET_NAMES)


def service_id() -> str:
    return _first_env(*_SERVICE_ID_NAMES)


def missing_config() -> list[str]:
    """Env var names still required for live seller OAuth (canonical names only)."""
    missing: list[str] = []
    if not app_key():
        missing.append("NANA_TIKTOK_APP_KEY")
    if not app_secret():
        missing.append("NANA_TIKTOK_APP_SECRET")
    if not service_id():
        missing.append("NANA_TIKTOK_SERVICE_ID")
    return missing


def is_configured() -> bool:
    """True when the channel can run: mock always; live needs key + secret + service_id."""
    if not is_live():
        return True
    return not report_missing("tiktok_shop", missing_config())


def api_base() -> str:
    return (env("NANA_TIKTOK_API_BASE", DEFAULT_API_BASE) or DEFAULT_API_BASE).rstrip("/")


def auth_base() -> str:
    return (env("NANA_TIKTOK_AUTH_BASE", DEFAULT_AUTH_BASE) or DEFAULT_AUTH_BASE).rstrip("/")


def authorize_url() -> str:
    return (env("NANA_TIKTOK_AUTHORIZE_URL", DEFAULT_AUTHORIZE_URL) or DEFAULT_AUTHORIZE_URL).rstrip("/")


def cs_send_version() -> str:
    """Send Message exists as 202309 and 202606; 202606 adds `sender_role` (ROBOT for AI replies)."""
    return env("NANA_TIKTOK_CS_SEND_VERSION", "202606") or "202606"


def cs_flag_enabled() -> bool:
    """Operator switch for shops whose token response did not list `granted_scopes`."""
    return env("NANA_TIKTOK_CS_ENABLED").lower() in ("1", "true", "yes", "on")


def order_lookback_days() -> int:
    try:
        return max(1, int(env("NANA_TIKTOK_ORDER_LOOKBACK_DAYS", "7")))
    except ValueError:
        return 7


def webhook_address() -> str:
    """Public HTTPS URL TikTok Shop should POST webhooks to (registered via Update Shop Webhook)."""
    return env("NANA_TIKTOK_WEBHOOK_URL", DEFAULT_WEBHOOK_URL) or DEFAULT_WEBHOOK_URL


def redirect_after_connect() -> str:
    return f"{shop_config.workspace_url()}/social-business"
