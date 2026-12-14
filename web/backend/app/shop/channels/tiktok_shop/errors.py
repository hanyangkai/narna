"""Error types for the TikTok Shop channel."""

from __future__ import annotations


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
    """TikTok answered with a non-zero `code` in the JSON envelope."""

    code = "tiktok_api_error"

    def __init__(self, api_code: int | str, message: str = "", request_id: str = "") -> None:
        super().__init__(f"TikTok API error {api_code}: {message}")
        self.api_code = api_code
        self.api_message = message
        self.request_id = request_id


class TikTokAuthError(TikTokError):
    """Authorization is missing, expired or revoked; the seller has to (re)authorize."""

    code = "reauth_required"
    http_status = 409


class TikTokTransportError(TikTokError):
    """Network / HTTP failure. Transient: never marks a connection as broken."""

    code = "tiktok_unreachable"


class OffPlatformContent(TikTokError):
    """An outgoing buyer message contained contact details / links that would steer the buyer off TikTok."""

    code = "offplatform_content"
    http_status = 422
