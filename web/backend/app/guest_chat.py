"""Limited guest agent chat.

Guests can ask the hosted agent without an account. The guest id is not a
workspace credential and cannot open signed-in workspace APIs.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import HTTPException, Request

from .tenants import cloud_data_root

GUEST_ID_RE = re.compile(r"^gst_[A-Za-z0-9_-]{16,80}$")
GUEST_MESSAGE_LIMIT = 4000
_LOCK = threading.Lock()


def guest_turns_per_day() -> int:
    return max(1, int(os.environ.get("NARNA_GUEST_TURNS_PER_DAY", "10")))


def guest_ip_turns_per_day() -> int:
    return max(1, int(os.environ.get("NARNA_GUEST_IP_TURNS_PER_DAY", "40")))


def guest_id_from(request: Request) -> str:
    raw = (request.headers.get("x-narna-guest") or "").strip()
    if not GUEST_ID_RE.fullmatch(raw):
        raise HTTPException(status_code=400, detail="guest id required")
    return raw


def guest_workspace(guest_id: str) -> Path:
    digest = hashlib.sha256(guest_id.encode("utf-8")).hexdigest()[:32]
    path = cloud_data_root() / "guest" / digest
    path.mkdir(parents=True, exist_ok=True)
    return path


def _quota_path() -> Path:
    path = cloud_data_root() / "guest-quota.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _load() -> dict[str, list[float]]:
    path = _quota_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    out: dict[str, list[float]] = {}
    cutoff = time.time() - 86400
    for key, rows in data.items():
        if not isinstance(rows, list):
            continue
        kept = [float(item) for item in rows if isinstance(item, (int, float)) and float(item) >= cutoff]
        if kept:
            out[str(key)] = kept
    return out


def _save(data: dict[str, list[float]]) -> None:
    path = _quota_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    tmp.replace(path)


def guest_quota(guest_id: str, ip: str) -> dict[str, Any]:
    with _LOCK:
        data = _load()
        guest_used = len(data.get(f"guest:{guest_id}", []))
        ip_used = len(data.get(f"ip:{ip}", []))
    guest_limit = guest_turns_per_day()
    ip_limit = guest_ip_turns_per_day()
    remaining = max(0, min(guest_limit - guest_used, ip_limit - ip_used))
    return {
        "ok": True,
        "plan": "guest",
        "limit": guest_limit,
        "used": guest_used,
        "remaining": remaining,
        "windowHours": 24,
    }


def consume_guest_turn(guest_id: str, ip: str) -> dict[str, Any]:
    now = time.time()
    with _LOCK:
        data = _load()
        guest_key = f"guest:{guest_id}"
        ip_key = f"ip:{ip or 'unknown'}"
        guest_rows = data.get(guest_key, [])
        ip_rows = data.get(ip_key, [])
        if len(guest_rows) >= guest_turns_per_day() or len(ip_rows) >= guest_ip_turns_per_day():
            raise HTTPException(
                status_code=429,
                detail={
                    "error": "guest_limit",
                    "message": "Free guest limit reached. Sign in to keep using the agent.",
                    "remaining": 0,
                },
            )
        guest_rows.append(now)
        ip_rows.append(now)
        data[guest_key] = guest_rows
        data[ip_key] = ip_rows
        _save(data)
    return guest_quota(guest_id, ip)


def _private_peer(host: str) -> bool:
    import ipaddress

    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host in {"localhost", "testclient"}
    return bool(address.is_private or address.is_loopback)


def client_ip(request: Request) -> str:
    peer = request.client.host if request.client else ""
    if peer and _private_peer(peer):
        forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        if forwarded:
            return forwarded
    return peer or "unknown"


def guest_router(provider: str | None, model: str | None):
    from uap.hosted_free import hosted_free_router, hosted_router_for
    from uap.model_router import ModelRouter

    if provider or model:
        hosted = hosted_router_for(provider, model)
        if hosted is None:
            raise HTTPException(status_code=400, detail="requested model is not available")
        return hosted
    hosted = hosted_free_router()
    if hosted is not None:
        return hosted
    return ModelRouter(provider="mock")
