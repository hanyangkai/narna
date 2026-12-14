"""Stateless, tamper-proof OAuth `state` (encrypted with the shop secret, short TTL)."""

from __future__ import annotations

import json
import secrets
import time

from ... import security

STATE_TTL_SECONDS = 15 * 60


def make_state(shop_id: int, channel: str, now: float | None = None) -> str:
    payload = {"s": shop_id, "c": channel, "n": secrets.token_hex(8), "exp": int((now or time.time()) + STATE_TTL_SECONDS)}
    return security.encrypt(json.dumps(payload, separators=(",", ":")))


def read_state(state: str, channel: str, now: float | None = None) -> int | None:
    """Return the shop id if the state is authentic, unexpired and issued for `channel`."""
    raw = security.decrypt(state)
    if not raw:
        return None
    try:
        p = json.loads(raw)
        if p["c"] != channel or int(p["exp"]) < int(now or time.time()):
            return None
        return int(p["s"])
    except (ValueError, KeyError, TypeError):
        return None
