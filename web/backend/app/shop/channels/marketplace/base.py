"""Small adapter interface for marketplace channels (Shopee, Lazada, later TikTok Shop ...).

A marketplace adapter is *stateless*: every call receives the seller's `TokenSet`. Persistence,
token refresh, order/product upserts and HTTP routes live in `service.py` / `router.py` and are
channel-agnostic, so a new marketplace is one subpackage that subclasses `MarketplaceAdapter`
and calls `register_marketplace(...)`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterator, Mapping


class MarketplaceError(RuntimeError):
    """Domain error with a stable machine code and an HTTP status for the API layer."""

    def __init__(self, message: str, code: str = "marketplace_error", status: int = 400):
        super().__init__(message)
        self.code = code
        self.status = status


class NotSupported(MarketplaceError):
    def __init__(self, message: str, code: str = "not_supported", status: int = 409):
        super().__init__(message, code, status)


class ReauthRequired(MarketplaceError):
    def __init__(self, message: str = "seller must authorize again"):
        super().__init__(message, "reauth_required", 409)


# Capability status vocabulary (also rendered in the UI / manifest endpoint).
AVAILABLE = "available"        # implemented, mock-tested, live path built from documented APIs
FLAGGED = "flagged"            # implemented but off unless a feature flag is set
NOT_POSSIBLE = "not_possible"  # the platform forbids / closed it; deliberately NOT implemented
DEFERRED = "deferred"          # API exists but is intentionally out of scope for now
UNVERIFIED = "unverified"      # could not be confirmed from public docs


@dataclass(frozen=True)
class Capability:
    status: str
    reason: str = ""
    doc_url: str = ""

    @property
    def enabled(self) -> bool:
        return self.status == AVAILABLE

    def as_dict(self) -> dict[str, Any]:
        return {"status": self.status, "enabled": self.enabled, "reason": self.reason, "doc_url": self.doc_url}


@dataclass
class TokenSet:
    access_token: str
    refresh_token: str
    external_shop_id: str
    access_expires_at: datetime | None = None
    refresh_expires_at: datetime | None = None
    authorized_until: datetime | None = None
    region: str = ""
    shop_name: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class NormalizedOrder:
    external_id: str
    status: str                       # Nana status: new|confirmed|shipping|completed|canceled
    raw_status: str
    customer_name: str = ""
    phone: str = ""
    address: str = ""
    items: list[dict[str, Any]] = field(default_factory=list)  # {name, qty, unit_price, sku, external_item_id}
    total_amount: int = 0             # whole currency units (VND for Vietnam)
    currency: str = "VND"
    notes: str = ""
    created_at: datetime | None = None
    updated_at: datetime | None = None
    pii_masked: bool = False
    skip: bool = False                # e.g. UNPAID: known but not importable yet


@dataclass
class NormalizedProduct:
    external_id: str
    name: str
    price: int | None = None
    old_price: int | None = None
    stock: int | None = None
    sku: str = ""
    currency: str = "VND"
    sellable: bool = True
    variants: list[dict[str, Any]] = field(default_factory=list)  # [{"label": str, "price": int}]


@dataclass
class ReviewItem:
    external_id: str
    rating: int
    text: str
    buyer: str = ""
    item_id: str = ""
    order_id: str = ""
    created_at: datetime | None = None
    already_replied: bool = False
    hidden: bool = False


@dataclass
class ChatSessionItem:
    session_id: str
    buyer_id: str = ""
    title: str = ""
    summary: str = ""
    unread: int = 0
    last_message_at: datetime | None = None


@dataclass
class ChatMessageItem:
    message_id: str
    session_id: str
    from_buyer: bool
    text: str
    template_id: int = 1
    sent_at: datetime | None = None
    auto_reply: bool = False


@dataclass
class WebhookEvent:
    kind: str                         # order | authorization | authorization_revoked | authorization_expiring
    #                                  | chat_message | chat_session | ignored
    external_shop_id: str = ""
    external_id: str = ""
    payload: dict[str, Any] = field(default_factory=dict)


class MarketplaceAdapter(ABC):
    channel: str = ""
    display_name: str = ""
    # Shown in the UI / manifest. Subclasses fill every key they care about.
    #   orders products reviews chat video webhooks
    def capabilities(self) -> dict[str, Capability]:
        return {}

    @abstractmethod
    def is_configured(self) -> bool:
        """True when this adapter can run: always in mock mode, credentials present in live mode."""

    def missing_config(self) -> list[str]:
        return []

    # ---- authorization --------------------------------------------------------------
    @abstractmethod
    def authorize_url(self, state: str, redirect_uri: str) -> str: ...

    @abstractmethod
    def exchange_callback(self, params: Mapping[str, str]) -> list[TokenSet]:
        """Turn the OAuth callback query into token sets (a main account may authorize several shops)."""

    @abstractmethod
    def refresh(self, tokens: TokenSet) -> TokenSet: ...

    def describe_shop(self, tokens: TokenSet) -> dict[str, Any]:
        """{name, region, authorized_until(datetime|None)} - best effort, may be empty."""
        return {}

    # ---- data ----------------------------------------------------------------------
    @abstractmethod
    def iter_orders(self, tokens: TokenSet, since: datetime, until: datetime) -> Iterator[NormalizedOrder]: ...

    @abstractmethod
    def get_orders(self, tokens: TokenSet, external_ids: list[str]) -> list[NormalizedOrder]: ...

    @abstractmethod
    def iter_products(self, tokens: TokenSet) -> Iterator[NormalizedProduct]: ...

    # ---- optional capabilities (default: not supported) -------------------------------
    def iter_reviews(self, tokens: TokenSet, since: datetime | None) -> Iterator[ReviewItem]:
        raise NotSupported(f"{self.display_name} review replies are not available", "reviews_not_supported")

    def reply_review(self, tokens: TokenSet, review_id: str, text: str) -> None:
        raise NotSupported(f"{self.display_name} review replies are not available", "reviews_not_supported")

    def iter_chat_sessions(self, tokens: TokenSet) -> Iterator[ChatSessionItem]:
        raise NotSupported(f"{self.display_name} chat is not available", "chat_not_supported")

    def iter_chat_messages(self, tokens: TokenSet, session_id: str) -> Iterator[ChatMessageItem]:
        raise NotSupported(f"{self.display_name} chat is not available", "chat_not_supported")

    def send_chat_message(self, tokens: TokenSet, session_id: str, text: str) -> str:
        raise NotSupported(f"{self.display_name} chat is not available", "chat_not_supported")

    # ---- webhooks / push --------------------------------------------------------------
    @abstractmethod
    def verify_webhook(self, *, url: str, headers: Mapping[str, str], body: bytes) -> bool: ...

    @abstractmethod
    def parse_webhook(self, body: bytes) -> list[WebhookEvent]: ...

    def webhook_ack(self) -> tuple[int, str]:
        """(status, body) returned to the platform once a verified push is accepted."""
        return 200, ""
