"""Error types for the TikTok Shop channel."""

from __future__ import annotations

# Safe OAuth callback redirect reasons (`?tiktok=error&reason=`). Never put secrets here.
OAUTH_REASON_CODES = frozenset({
    "authorization_denied",
    "invalid_state",
    "token_exchange_failed",
    "shops_fetch_failed",
    "tiktok_api_error",
    "tiktok_unreachable",
    "tiktok_not_configured",
    "no_vn_shop",
    "shop_taken",
    "channel_limit",
    "reauth_required",
    "tiktok_error",
})


class TikTokError(RuntimeError):
    """Base class. `code` is a stable machine-readable string for API responses."""

    code = "tiktok_error"
    http_status = 502

    def __init__(self, message: str = "", code: str | None = None) -> None:
        super().__init__(message or self.code)
        if code:
            self.code = code


class TikTokNotConfigured(TikTokError):
    code = "tiktok_not_configured"
    http_status = 503


class TikTokApiError(TikTokError):
    """TikTok answered with a non-zero `code` in the JSON envelope (HTTP 2xx or 4xx/5xx)."""

    code = "tiktok_api_error"

    def __init__(
        self,
        api_code: int | str,
        message: str = "",
        request_id: str = "",
        *,
        http_status: int | None = None,
    ) -> None:
        super().__init__(f"TikTok API error {api_code}: {message}")
        self.api_code = api_code
        self.api_message = message
        self.request_id = request_id
        if http_status is not None:
            self.http_status = int(http_status)


class TikTokAuthError(TikTokError):
    """Authorization is missing, expired or revoked; the seller has to (re)authorize."""

    code = "reauth_required"
    http_status = 409


class TikTokTransportError(TikTokError):
    """True network / non-JSON HTTP failure. Transient: never marks a connection as broken."""

    code = "tiktok_unreachable"


class OffPlatformContent(TikTokError):
    """An outgoing buyer message contained contact details / links that would steer the buyer off TikTok."""

    code = "offplatform_content"
    http_status = 422


def oauth_redirect_reason(exc: BaseException) -> str:
    """Map an exception to a safe, stable OAuth callback `reason` (never secrets)."""
    code = getattr(exc, "code", None)
    if isinstance(code, str) and code in OAUTH_REASON_CODES:
        return code
    return "tiktok_error"
