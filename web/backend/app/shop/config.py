"""Environment-driven settings for the shop module (read lazily so tests can override)."""

from __future__ import annotations

import os


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def shop_mode() -> str:
    """`mock` (default, never touches Meta/Telegram/LLM networks) or `live`."""
    return "live" if env("NANA_SHOP_MODE").lower() == "live" else "mock"


def is_live() -> bool:
    return shop_mode() == "live"


def fb_app_secret() -> str:
    return env("NANA_FB_APP_SECRET")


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
    return env("NANA_SHOP_PUBLIC_URL", "https://shop.narna.org").rstrip("/")
