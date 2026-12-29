"""Parse Meta Graph API error payloads without logging secrets or tokens."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from ...http import HttpError

logger = logging.getLogger("nana-shop")

# Strip anything that looks like a long opaque token from strings we may log.
_SECRETISH = re.compile(r"(?i)(access_token|fb_exchange_token|client_secret|code)=([^&\s]+)")


def redact(text: str) -> str:
    return _SECRETISH.sub(r"\1=[redacted]", text or "")


def parse_graph_error_body(body: str) -> dict[str, Any]:
    """Extract Meta `error` object fields from an HTTP error body."""
    try:
        data = json.loads(body or "")
    except json.JSONDecodeError:
        return {}
    if not isinstance(data, dict):
        return {}
    err = data.get("error")
    if not isinstance(err, dict):
        return {}
    code = err.get("code")
    subcode = err.get("error_subcode")
    return {
        "code": int(code) if isinstance(code, int) or (isinstance(code, str) and code.isdigit()) else None,
        "subcode": int(subcode) if isinstance(subcode, int) or (isinstance(subcode, str) and str(subcode).isdigit()) else None,
        "type": str(err.get("type") or ""),
        "message": redact(str(err.get("message") or ""))[:300],
        "fbtrace_id": str(err.get("fbtrace_id") or ""),
    }


def log_graph_failure(where: str, exc: BaseException, *, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Log structured Graph failure details. Never logs tokens, codes, or secrets."""
    info: dict[str, Any] = {"where": where}
    if isinstance(exc, HttpError):
        info.update(parse_graph_error_body(exc.body))
        info["http_status"] = exc.status
    elif hasattr(exc, "graph_code"):
        info["code"] = getattr(exc, "graph_code", None)
        info["subcode"] = getattr(exc, "graph_subcode", None)
        info["http_status"] = getattr(exc, "http_status", None)
        info["message"] = redact(str(getattr(exc, "graph_message", "") or str(exc)))[:300]
    else:
        info["message"] = redact(str(exc))[:300]
    if extra:
        info.update(extra)
    logger.warning(
        "facebook graph failure where=%s code=%s subcode=%s http=%s type=%s msg=%s",
        info.get("where"),
        info.get("code"),
        info.get("subcode"),
        info.get("http_status"),
        info.get("type"),
        info.get("message"),
    )
    return info


def describe(exc: BaseException) -> str:
    """Meta's code and subcode with the message, short enough for a note the owner or support reads."""
    parts = [f"{name}={value}" for name, value in (("code", getattr(exc, "code", None)), ("subcode", getattr(exc, "subcode", None)))
             if isinstance(value, int)]
    return " ".join([*parts, redact(str(exc))[:140]])


def is_token_invalid(code: int | None, message: str = "") -> bool:
    if code == 190:
        return True
    low = (message or "").lower()
    return "session has expired" in low or "validating access token" in low or "error validating" in low
