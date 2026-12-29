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


def codes(exc: BaseException) -> tuple[int | None, int | None]:
    """Meta's code and subcode: from a GraphError, or from the HTTP answer behind an Instagram/Threads error."""
    code, subcode = getattr(exc, "code", None), getattr(exc, "subcode", None)
    cause = exc if isinstance(exc, HttpError) else exc.__cause__
    if not isinstance(code, int) and isinstance(cause, HttpError):
        info = parse_graph_error_body(cause.body)
        code, subcode = info.get("code"), info.get("subcode")
    return (code if isinstance(code, int) else None), (subcode if isinstance(subcode, int) else None)


def describe(exc: BaseException) -> str:
    """Meta's code and subcode for a stored note. The message itself belongs in the server log only."""
    return " ".join(f"{name}={value}" for name, value in zip(("code", "subcode"), codes(exc)) if value is not None)


_NAMED_ID = re.compile(r"ID '([\w:]+)'")
_GONE_TEXT = re.compile(r"does not exist, cannot be loaded|Some of the aliases you requested do not exist", re.I)


def says_gone(text: str, code: int | None, subcode: int | None, ids: tuple[str, ...]) -> bool:
    """True when Meta says the comment or post in `ids` was deleted or can no longer be read.

    An error that names another object, such as the Page itself, is a connection problem and not a deleted comment."""
    if not ((code, subcode) == (100, 33) or code == 803 or _GONE_TEXT.search(text or "")):
        return False
    named = _NAMED_ID.search(text or "")
    return named is None or _tail(named.group(1)) in {_tail(i) for i in ids if i}


def is_gone(exc: BaseException, *ids: str) -> bool:
    return says_gone(str(exc), *codes(exc), ids)


def _tail(object_id: str) -> str:
    return re.split(r"[_:]", object_id)[-1]


def is_token_invalid(code: int | None, message: str = "") -> bool:
    if code == 190:
        return True
    low = (message or "").lower()
    return "session has expired" in low or "validating access token" in low or "error validating" in low
