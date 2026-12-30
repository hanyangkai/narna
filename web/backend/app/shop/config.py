"""Environment-driven settings for the shop module (read lazily so tests can override)."""

from __future__ import annotations

import logging
import os

logger = logging.getLogger("nana-shop")


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def shop_mode() -> str:
    """`mock` (default, never touches Meta/Telegram/LLM networks) or `live`."""
    return "live" if env("NANA_SHOP_MODE").lower() == "live" else "mock"


def is_live() -> bool:
    return shop_mode() == "live"


def fb_app_id() -> str:
    return env("NANA_FB_APP_ID")


def fb_app_secret() -> str:
    return env("NANA_FB_APP_SECRET")


def fb_oauth_redirect_uri() -> str:
    return env("NANA_FB_REDIRECT_URI") or f"{api_base_url()}/v1/shop/facebook/oauth/callback"


def fb_verify_token() -> str:
    return env("NANA_FB_VERIFY_TOKEN")


def graph_version() -> str:
    return env("NANA_FB_GRAPH_VERSION", "v21.0") or "v21.0"


def admin_token() -> str:
    return env("NANA_SHOP_ADMIN_TOKEN")


def handoff_pause_hours() -> float:
    try:
        return float(env("NANA_SHOP_HANDOFF_PAUSE_HOURS", "6"))
    except ValueError:
        return 6.0


def ads_max_daily_budget() -> int:
    try:
        return int(env("NANA_ADS_MAX_DAILY_BUDGET", "1000000"))
    except ValueError:
        return 1_000_000


def public_base_url() -> str:
    # Default to the main site: shop.narna.org fails HTTPS and must not be linked from Meta App Review.
    return env("NANA_SHOP_PUBLIC_URL", "https://narna.org").rstrip("/")


def workspace_url() -> str:
    """Site that serves /social-business, where the owner is signed in (not the shop subdomain)."""
    return env("UAP_SITE_URL", "https://narna.org").rstrip("/")


# --------------------------------------------------------------------------- multi-channel
def api_base_url() -> str:
    """Public base of this API; OAuth redirect URIs and webhook URLs are derived from it."""
    return env("NANA_SHOP_API_URL", "https://api.narna.org").rstrip("/")


def ig_graph_version() -> str:
    return env("NANA_IG_GRAPH_VERSION", "v27.0") or "v27.0"


def ig_app_secret() -> str:
    return env("NANA_IG_APP_SECRET") or fb_app_secret()


def ig_verify_token() -> str:
    return env("NANA_IG_VERIFY_TOKEN") or fb_verify_token()


def human_agent_enabled() -> bool:
    """True once Meta approved the Human Agent feature for the app (App Review + Business Verification)."""
    return env("NANA_HUMAN_AGENT_ENABLED").lower() in ("1", "true", "yes")


def zalo_app_id() -> str:
    return env("NANA_ZALO_APP_ID")


def zalo_app_secret() -> str:
    return env("NANA_ZALO_APP_SECRET")


def zalo_oa_secret() -> str:
    """OA Secret Key from Zalo for Developers > Webhook; signs every webhook event."""
    return env("NANA_ZALO_OA_SECRET_KEY")


def zalo_redirect_uri() -> str:
    return env("NANA_ZALO_REDIRECT_URI") or f"{api_base_url()}/v1/shop/channels/zalo/oauth/callback"


def zalo_zns_enabled() -> bool:
    return env("NANA_ZALO_ZNS_ENABLED").lower() in ("1", "true", "yes")


def zalo_paid_cs_enabled() -> bool:
    """Allow owner replies 48h-7d after the customer's last interaction (Zalo bills these)."""
    return env("NANA_ZALO_PAID_CS_ENABLED").lower() in ("1", "true", "yes")


def threads_app_id() -> str:
    return env("NANA_THREADS_APP_ID")


def threads_app_secret() -> str:
    return env("NANA_THREADS_APP_SECRET")


def threads_verify_token() -> str:
    return env("NANA_THREADS_VERIFY_TOKEN")


def threads_redirect_uri() -> str:
    return env("NANA_THREADS_REDIRECT_URI") or f"{api_base_url()}/v1/shop/channels/threads/oauth/callback"


def channel_posts_per_day_cap() -> int:
    try:
        return int(env("NANA_CHANNEL_POSTS_PER_DAY_CAP", "25"))
    except ValueError:
        return 25


def zalo_zns_mode() -> str:
    """`development` (default: Zalo only delivers to the app/OA admins) or `production`."""
    return "production" if env("NANA_ZALO_ZNS_MODE").lower() == "production" else "development"


def topup_open() -> bool:
    """Deprecated pay-per-message flag. Kept so old deploys do not crash; always treat as retired."""
    return False


def extra_usage_open() -> bool:
    """Optional one-off extra usage purchase (adds micros until weekly reset). Default off."""
    return env("NANA_EXTRA_USAGE_ENABLED").lower() in ("1", "true", "yes", "on")


def usd_vnd_rate_env() -> int | None:
    """Admin-set FX from env only. None when unset — never silently default to 25_000."""
    raw = (env("NANA_USD_VND_RATE") or "").strip()
    if not raw:
        return None
    try:
        rate = int(raw)
    except ValueError:
        return None
    return rate if rate > 0 else None


def agent_mode_env() -> str:
    """Per-shop tool-calling agent. Empty = off unless care settings.agent_mode; see agent.flags."""
    return env("NANA_AGENT_MODE")


# --------------------------------------------------------------------------- channels waiting for the operator
CHANNEL_SOON = "Kênh này sắp ra mắt."  # what a shop reads; which settings are missing is for the server log only
_reported: dict[str, set[str]] = {}


def report_missing(channel: str, names: list[str]) -> bool:
    """Log which settings a channel still needs, each one once per process. True when something is missing."""
    new = [n for n in names if n not in _reported.setdefault(channel, set())]
    if new:
        _reported[channel].update(new)
        logger.warning("channel %s is not configured on this server, missing: %s", channel, ", ".join(new))
    return bool(names)
