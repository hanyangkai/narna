"""TikTok Shop Open API request signing and webhook signature verification.

Both algorithms are HMAC-SHA256 keyed with the app secret but are *different*:

* API request signature (outbound, `sign` query param) - "Sign your API request":
  https://partner.tiktokshop.com/docv2/page/sign-your-api-request
* Webhook signature (inbound, `Authorization` header) - "Webhooks overview":
  https://partner.tiktokshop.com/docv2/page/tts-webhooks-overview
"""

from __future__ import annotations

import hashlib
import hmac
from typing import Mapping

# Never part of the signed string (see "Sign your API request", step 2).
_UNSIGNED_QUERY_KEYS = frozenset({"sign", "access_token"})


def signature_base_string(
    path: str,
    query: Mapping[str, str],
    body: bytes | None = None,
    content_type: str = "application/json",
    app_secret: str = "",
) -> str:
    """`secret + path + sorted(key+value...) + body + secret`.

    The body is signed as the exact bytes sent, except for multipart/form-data requests,
    whose body is never part of the signature.
    """
    keys = sorted(k for k in query if k not in _UNSIGNED_QUERY_KEYS)
    joined = "".join(f"{k}{query[k]}" for k in keys)
    base = f"{path}{joined}"
    if body and not content_type.lower().startswith("multipart/form-data"):
        base += body.decode("utf-8")
    return f"{app_secret}{base}{app_secret}"


def sign_request(
    app_secret: str,
    path: str,
    query: Mapping[str, str],
    body: bytes | None = None,
    content_type: str = "application/json",
) -> str:
    wrapped = signature_base_string(path, query, body, content_type, app_secret)
    return hmac.new(app_secret.encode(), wrapped.encode("utf-8"), hashlib.sha256).hexdigest()


def webhook_signature(app_key: str, app_secret: str, raw_body: bytes) -> str:
    """Lowercase hex HMAC-SHA256(key=app_secret, msg=app_key + raw body)."""
    message = app_key.encode("utf-8") + raw_body
    return hmac.new(app_secret.encode(), message, hashlib.sha256).hexdigest()


def verify_webhook_signature(app_key: str, app_secret: str, raw_body: bytes, authorization: str | None) -> bool:
    """Constant-time check of the webhook `Authorization` header (a bare hex digest, no `Bearer`).

    Fails closed when the key, secret or header is missing. There is no timestamp in the signed
    material, so replay protection is the caller's job (dedupe on `tts_notification_id`).
    """
    if not app_key or not app_secret or not authorization:
        return False
    expected = webhook_signature(app_key, app_secret, raw_body)
    return hmac.compare_digest(expected.encode(), authorization.strip().lower().encode())
