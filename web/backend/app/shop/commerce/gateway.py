"""One status facade over the Ask model router and the Shop LLM provider.

This does not change either call path. It reports which provider each surface would use,
including mock, so the workspace can show the real routing state.
"""

from __future__ import annotations

import os
from typing import Any

from .. import config
from ..llm.http_providers import get_provider


def status() -> dict[str, Any]:
    shop_provider = get_provider()
    router_provider = (os.environ.get("UAP_ROUTER_PROVIDER") or "mock").lower()
    return {
        "shop": {
            "provider": getattr(shop_provider, "name", shop_provider.__class__.__name__),
            "mode": config.shop_mode(),
            "mock": not config.is_live() or getattr(shop_provider, "name", "") == "mock",
        },
        "ask": {
            "provider": router_provider,
            "mock": router_provider == "mock",
        },
        "unified_calls": False,
        "note": "Ask and Shop still call their existing providers. This facade reports both and does not switch traffic.",
    }
