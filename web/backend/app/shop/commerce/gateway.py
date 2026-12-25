"""Status of the shared model path used by Ask and Shop.

Mock shop replies stay on the shop mock so the reply JSON stays structured.
When NANA_SHOP_MODE=live and UAP_ROUTER_PROVIDER is a live provider, Shop calls
that same ModelRouter.
"""

from __future__ import annotations

import os
from typing import Any

from .. import config
from ..llm.http_providers import get_provider


def status() -> dict[str, Any]:
    shop_provider = get_provider()
    shop_name = getattr(shop_provider, "name", shop_provider.__class__.__name__)
    router_provider = (os.environ.get("UAP_ROUTER_PROVIDER") or "mock").lower()
    shop_mock = not config.is_live() or shop_name == "mock"
    unified = shop_name == "router" or (shop_mock and router_provider == "mock")
    return {
        "shop": {
            "provider": shop_name,
            "mode": config.shop_mode(),
            "mock": shop_mock,
        },
        "ask": {
            "provider": router_provider,
            "mock": router_provider == "mock",
        },
        "unified_calls": unified,
        "note": (
            "Shop and Ask both use the mock policy."
            if unified and shop_mock
            else "Shop calls the shared model router."
            if shop_name == "router"
            else "Shop is using its own live provider because the shared router is still mock."
        ),
    }
