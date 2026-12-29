"""Tiny JSON-over-HTTP transport used by live clients; injectable for tests."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Callable

Transport = Callable[[str, str, dict[str, Any] | None, dict[str, str]], dict[str, Any]]


class HttpError(RuntimeError):
    def __init__(self, status: int, body: str):
        super().__init__(f"HTTP {status}: {body[:300]}")
        self.status = status
        self.body = body


def urllib_transport(
    method: str, url: str, payload: dict[str, Any] | None, headers: dict[str, str],
    *, timeout: float = 20,
) -> dict[str, Any]:
    data = json.dumps(payload).encode() if payload is not None else None
    hdrs = {"Content-Type": "application/json", **headers}
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=max(0.5, float(timeout))) as resp:  # noqa: S310 - fixed https hosts
            raw = resp.read().decode()
    except urllib.error.HTTPError as e:
        raise HttpError(e.code, e.read().decode(errors="replace")) from e
    return json.loads(raw) if raw else {}


def transport_with_timeout(base: Transport, timeout: float) -> Transport:
    """Wrap a transport so agent steps enforce an HTTP deadline (urllib only; mocks pass through)."""
    if base is not urllib_transport:
        return base

    def _timed(method: str, url: str, payload: dict[str, Any] | None, headers: dict[str, str]) -> dict[str, Any]:
        return urllib_transport(method, url, payload, headers, timeout=timeout)

    return _timed
