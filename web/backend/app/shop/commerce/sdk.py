"""Connector SDK: the single interface every platform must implement.

A connector never reports a successful connection or write unless the official API (or an
already-verified Nana adapter) actually performed it. Pending platforms raise
`ConnectorUnavailable` instead of returning a fake success.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Mapping

from sqlalchemy.orm import Session

from ..models import Shop

# Capability status vocabulary (rendered in the UI and the capability matrix).
AVAILABLE = "available"                      # implemented and wired to a real adapter or official API
FLAGGED = "flagged"                          # implemented, off unless a feature flag is set
PERMISSION = "permission_dependent"          # the platform exposes it only with extra scopes / review
DEFERRED = "deferred"                        # official API exists; not implemented in this release
PENDING = "pending"                          # connector interface + config exist; credentials / partner access missing
NOT_POSSIBLE = "not_possible"                # the platform forbids or has closed the capability
UNSUPPORTED = "unsupported"                  # the platform has no such API

READ = "read"
PREPARE = "prepare"
APPROVAL = "approval_required"
RESTRICTED = "restricted"


class ConnectorError(RuntimeError):
    def __init__(self, message: str, code: str = "connector_error", status: int = 400,
                 retriable: bool = False, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.status = status
        self.retriable = retriable
        self.details = details or {}


class ConnectorUnavailable(ConnectorError):
    def __init__(self, connector: str, operation: str, reason: str, status_label: str = PENDING):
        super().__init__(
            reason, code="unavailable", status=409,
            details={"connector": connector, "operation": operation, "capability_status": status_label},
        )


class ApprovalRequired(ConnectorError):
    def __init__(self, message: str, approval_id: int | None = None):
        super().__init__(message, code="approval_required", status=409,
                         details={"approval_id": approval_id} if approval_id else {})


@dataclass(frozen=True)
class Capability:
    key: str
    status: str
    reason: str = ""
    classification: str = READ
    doc_url: str = ""

    @property
    def enabled(self) -> bool:
        return self.status == AVAILABLE

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key, "status": self.status, "enabled": self.enabled,
            "reason": self.reason, "classification": self.classification, "doc_url": self.doc_url,
        }


@dataclass(frozen=True)
class Credential:
    name: str
    purpose: str
    required_live: bool = True
    secret: bool = False


@dataclass
class ConnectionHealth:
    status: str  # not_connected | connected | needs_reauth | pending | unavailable | error
    accounts: list[dict[str, Any]] = field(default_factory=list)
    last_success_at: str | None = None
    last_error: str = ""
    missing_credentials: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status, "accounts": self.accounts, "last_success_at": self.last_success_at,
            "last_error": self.last_error, "missing_credentials": self.missing_credentials,
            "warnings": self.warnings,
        }


def cap(key: str, status: str, reason: str = "", classification: str = READ, doc_url: str = "") -> Capability:
    return Capability(key, status, reason, classification, doc_url)


class Connector(ABC):
    """Standard connector. Subclasses declare real capabilities; they must not invent them."""

    key: str = ""
    title: str = ""
    category: str = ""  # social | commerce | ads | infrastructure
    version: str = "1.0.0"
    description: str = ""

    @abstractmethod
    def capabilities(self) -> dict[str, Capability]:
        ...

    def credentials(self) -> tuple[Credential, ...]:
        return ()

    def missing_credentials(self) -> list[str]:
        from .. import config
        if not config.is_live():
            return []
        return [c.name for c in self.credentials() if c.required_live and not config.env(c.name)]

    @abstractmethod
    def health(self, db: Session, shop: Shop) -> ConnectionHealth:
        ...

    def describe(self) -> dict[str, Any]:
        caps = {k: v.as_dict() for k, v in self.capabilities().items()}
        aliases = {
            "inbound_messages": "read_messages", "reply_messages": "reply_messages",
            "inbound_comments": "read_comments", "publish_post": "publish_content",
            "insights": "read_analytics", "orders": "read_orders", "products": "read_products",
            "inventory": "manage_inventory", "account": "read_accounts",
        }
        return {
            "key": self.key, "title": self.title, "category": self.category, "version": self.version,
            "description": self.description, "capabilities": caps,
            "capability_aliases": {k: aliases[k] for k in caps if k in aliases},
            "credentials": [
                {"name": c.name, "purpose": c.purpose, "required_live": c.required_live, "secret": c.secret}
                for c in self.credentials()
            ],
        }

    def authenticate(self, db: Session, shop: Shop, payload: Mapping[str, Any]) -> dict[str, Any]:
        raise ConnectorUnavailable(self.key, "authenticate",
                                   f"{self.title} chưa có luồng kết nối trong bản này.", PENDING)

    def discover_accounts(self, db: Session, shop: Shop) -> list[dict[str, Any]]:
        return self.health(db, shop).accounts

    def sync(self, db: Session, shop: Shop, resource: str = "all", **kwargs: Any) -> dict[str, Any]:
        raise ConnectorUnavailable(self.key, "sync",
                                   f"{self.title} chưa đồng bộ được vì kết nối chưa sẵn sàng.", PENDING)

    def read(self, db: Session, shop: Shop, resource: str, **kwargs: Any) -> dict[str, Any]:
        raise ConnectorUnavailable(self.key, f"read:{resource}",
                                   f"{self.title} chưa đọc được {resource}.", PENDING)

    def write(self, db: Session, shop: Shop, operation: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        raise ConnectorUnavailable(self.key, f"write:{operation}",
                                   f"{self.title} chưa ghi được {operation}.", PENDING)

    def handle_webhook(self, headers: Mapping[str, str], body: bytes) -> dict[str, Any]:
        raise ConnectorUnavailable(self.key, "webhook",
                                   f"{self.title} chưa nhận webhook.", PENDING)

    def refresh_tokens(self, db: Session, shop: Shop) -> dict[str, Any]:
        raise ConnectorUnavailable(self.key, "refresh_tokens",
                                   f"{self.title} chưa làm mới token.", PENDING)

    def disconnect(self, db: Session, shop: Shop, account_id: str = "") -> dict[str, Any]:
        raise ConnectorUnavailable(self.key, "disconnect",
                                   f"{self.title} chưa có kết nối để ngắt.", PENDING)

    def validate_permissions(self, db: Session, shop: Shop) -> dict[str, Any]:
        health = self.health(db, shop)
        return {"ok": health.status == "connected", "status": health.status, "warnings": health.warnings}


class PendingConnector(Connector):
    """A platform whose official API is known, but NARNA does not yet hold partner access.

    Every operation returns an explicit pending/unavailable result. Nothing is simulated.
    """

    def __init__(self, key: str, title: str, category: str, description: str,
                 capabilities: dict[str, Capability], credentials: tuple[Credential, ...] = (),
                 connect_hint: str = ""):
        self.key = key
        self.title = title
        self.category = category
        self.description = description
        self._caps = capabilities
        self._creds = credentials
        self.connect_hint = connect_hint
        self.version = "0.1.0-pending"

    def capabilities(self) -> dict[str, Capability]:
        return self._caps

    def credentials(self) -> tuple[Credential, ...]:
        return self._creds

    def health(self, db: Session, shop: Shop) -> ConnectionHealth:
        missing = self.missing_credentials()
        return ConnectionHealth(
            status="pending",
            missing_credentials=missing,
            warnings=["pending_partner_access"] + (["missing_credentials"] if missing else []),
            last_error=self.connect_hint or f"{self.title} đang chờ thông tin xác thực chính thức.",
        )

    def describe(self) -> dict[str, Any]:
        d = super().describe()
        d["connect_hint"] = self.connect_hint
        d["implementation"] = "pending"
        return d
