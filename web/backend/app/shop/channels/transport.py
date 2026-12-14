"""HTTP helpers for live channel clients. Injectable so tests never touch a network.

`Transport` matches `app.shop.http.Transport` (JSON). `FormTransport` is for endpoints that expect
`application/x-www-form-urlencoded` (Zalo OAuth, Threads OAuth/publish).
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

from ..http import HttpError

FormTransport = Callable[[str, str, "dict[str, Any] | None", "dict[str, str]"], "dict[str, Any]"]


def urllib_form_transport(
    method: str, url: str, fields: dict[str, Any] | None, headers: dict[str, str]
) -> dict[str, Any]:
    data = urllib.parse.urlencode({k: v for k, v in (fields or {}).items() if v is not None}).encode() if fields else None
    hdrs = dict(headers)
    if data is not None:
        hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310 - fixed https hosts
            raw = resp.read().decode()
    except urllib.error.HTTPError as e:
        raise HttpError(e.code, e.read().decode(errors="replace")) from e
    return json.loads(raw) if raw else {}
