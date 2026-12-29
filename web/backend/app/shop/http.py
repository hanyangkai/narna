"""Tiny JSON-over-HTTP transport used by live clients; injectable for tests."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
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
    """Wrap a transport with a hard wall-clock limit.

    Socket timeout alone is not enough. A ThreadPoolExecutor *context manager* would still block
    on ``__exit__`` waiting for the worker — use ``shutdown(wait=False, cancel_futures=True)``.
    """
    limit = max(0.5, float(timeout))

    if base is urllib_transport:
        def _timed(method: str, url: str, payload: dict[str, Any] | None, headers: dict[str, str]) -> dict[str, Any]:
            pool = ThreadPoolExecutor(max_workers=1)
            try:
                fut = pool.submit(urllib_transport, method, url, payload, headers, timeout=limit)
                try:
                    return fut.result(timeout=limit)
                except FuturesTimeout as e:
                    fut.cancel()
                    raise TimeoutError(f"http_wall_clock:{limit}s") from e
            finally:
                # Do not wait for a hung urllib call — that would defeat the wall-clock limit.
                pool.shutdown(wait=False, cancel_futures=True)
        return _timed

    def _guarded(method: str, url: str, payload: dict[str, Any] | None, headers: dict[str, str]) -> dict[str, Any]:
        started = time.monotonic()
        out = base(method, url, payload, headers)
        if time.monotonic() - started > limit:
            raise TimeoutError(f"http_wall_clock:{limit}s")
        return out

    return _guarded


def transport_call(
    transport: Transport,
    method: str,
    url: str,
    payload: dict[str, Any] | None,
    headers: dict[str, str],
    *,
    timeout: float | None = None,
) -> dict[str, Any]:
    """Call a transport optionally under a wall-clock deadline.

    Never mutates the caller's transport reference — safe for shared singleton providers.
    """
    if timeout is None:
        return transport(method, url, payload, headers)
    return transport_with_timeout(transport, float(timeout))(method, url, payload, headers)
