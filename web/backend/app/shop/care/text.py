"""Owner-written templates: {biến} is filled in, [a|b|c] picks one wording."""

from __future__ import annotations

import random
import re
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

VARIABLES: dict[str, tuple[str, ...]] = {
    "base": ("ten", "shop"),
    "order": ("ten", "shop", "ma_don", "tong", "san_pham", "ma_van_don"),
    "voucher": ("ten", "shop", "uu_dai", "ma", "han", "link"),
    "appointment": ("ten", "shop", "dich_vu", "gio", "ngay"),
}
_VAR = re.compile(r"\{([^{}]*)\}")
_SPIN = re.compile(r"\[([^\[\]]*\|[^\[\]]*)\]")


def problem(template: str, kind: str = "base") -> str | None:
    """Vietnamese reason when the template has a variable that would reach the customer unfilled."""
    known = VARIABLES[kind]
    for name in _VAR.findall(template or ""):
        if name.strip() not in known:
            return f"Không có biến {{{name}}}. Dùng được: " + ", ".join(f"{{{v}}}" for v in known)
    return None


def render(template: str, values: dict[str, Any]) -> str:
    # Wording first: a customer's name must never be read as a [a|b] choice.
    text = _SPIN.sub(lambda m: random.choice(m.group(1).split("|")).strip(), template or "")
    return _VAR.sub(lambda m: str(values.get(m.group(1).strip()) or ""), text).strip()


def customer_name(name: str | None) -> str:
    return (name or "").strip() or "bạn"


def zone(shop: Any) -> ZoneInfo:
    try:
        return ZoneInfo(getattr(shop, "timezone", None) or "Asia/Ho_Chi_Minh")
    except Exception:  # noqa: BLE001
        return ZoneInfo("Asia/Ho_Chi_Minh")


def clock(shop: Any, at: datetime) -> tuple[str, str]:
    local = at.astimezone(zone(shop))
    return local.strftime("%H:%M"), local.strftime("%d/%m/%Y")
