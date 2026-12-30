"""Shop workspace auth: owner API keys and member access keys.

Owner keys keep working exactly as before. Member keys only open the shop they
belong to, and role checks run before the existing handlers.
"""

from __future__ import annotations

import re
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import Depends, HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from ..auth import hash_key, is_key_denied, resolve_api_key, security
from ..database import get_db
from ..models import Organization
from .models import Shop

MEMBER_KEY_PREFIX = "nana_m_"

Role = Literal["owner", "manager", "staff"]

_actor: ContextVar[dict[str, Any] | None] = ContextVar("shop_actor", default=None)

_SHOP_PATH = re.compile(r"^/v1/shop/shops/(\d+)(?:/(.*))?$")

# Staff may read these shop resources and write only the operational ones listed below.
_STAFF_READ = {
    "",
    "session",
    "activity",
    "notifications",
    "conversations",
    "comments",
    "orders",
    "orders.csv",
    "customers",
    "tasks",
    "fulfillment",
    "inventory",
    "facebook",
    "shipments",
    "knowledge",
    "products",
    "members",
    "projects",
    "agents",
}
_STAFF_WRITE_PREFIXES = (
    "conversations/",
    "orders/",
    "tasks/",
    "notifications/",
    "comments/",
    "crm/followups/",
    "care/appointments",
    "loyalty/apply",
)


@dataclass(frozen=True)
class ShopAuth:
    """Identity resolved by authenticate_shop — the single source of truth for role checks."""

    org: Organization
    role: Role
    member: Any | None = None
    shop_id: int | None = None

    @property
    def is_owner(self) -> bool:
        return self.role == "owner"


def current_actor() -> dict[str, Any] | None:
    return _actor.get()


def current_member():
    actor = _actor.get()
    if not actor:
        return None
    return actor.get("member")


def member_from_request(request: Request, db: Session):
    """Legacy helper for non-auth paths. Prefer ShopAuth.role from get_shop_auth for authorization."""
    header = request.headers.get("authorization") or ""
    key = header.split(" ", 1)[1].strip() if header.lower().startswith("bearer ") else header.strip()
    return member_by_access_key(db, key)


def member_by_access_key(db: Session, key: str):
    if not key.startswith(MEMBER_KEY_PREFIX):
        return None
    from .workspace.models import ShopMember

    digest = hash_key(key)
    return (
        db.query(ShopMember)
        .filter(ShopMember.access_key_hash == digest, ShopMember.status == "active")
        .first()
    )


def _resource(rest: str) -> str:
    return (rest or "").split("/", 1)[0]


def allowed(role: str, method: str, path: str) -> bool:
    if role == "owner":
        return True
    if path.rstrip("/") == "/v1/shop/shops":
        return method == "GET"
    if path.startswith("/v1/shop/member-login"):
        return True
    match = _SHOP_PATH.match(path)
    if match is None:
        # Catalogue and other shop reads stay available; writes outside a shop do not.
        return method == "GET"
    rest = match.group(2) or ""
    resource = _resource(rest)
    if role == "manager":
        # Managers run day-to-day ops but cannot touch billing or rotate owner secrets.
        # Payout bank changes are owner-only (enforced in care/settings PUT via ShopAuth.role).
        if resource == "billing":
            return False
        if rest.endswith("/password") or rest.endswith("/access-key"):
            return False
        return True
    # staff
    if method == "GET":
        return (
            resource in _STAFF_READ
            or resource in ("crm", "care", "loyalty")
            or rest.startswith("conversations/")
            or rest.startswith("customers/")
            or rest.startswith("shipments/")
        )
    if resource == "notifications" and method == "POST":
        return True
    return any(rest.startswith(prefix) for prefix in _STAFF_WRITE_PREFIXES)


def _credential_key(credentials: HTTPAuthorizationCredentials | None) -> str:
    """Normalize the key exactly as authenticate_shop does — never re-parse Authorization separately."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(status_code=401, detail="missing API key")
    key = credentials.credentials.strip()
    # HTTPBearer usually strips the scheme; tolerate a duplicated "Bearer " in the token slot.
    if key.lower().startswith("bearer "):
        key = key.split(" ", 1)[1].strip()
    return key


def authenticate_shop(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None,
    db: Session,
) -> ShopAuth:
    """Resolve org + role from one credential parse. Callers must not re-parse the header."""
    _actor.set(None)
    key = _credential_key(credentials)
    if is_key_denied(key):
        raise HTTPException(status_code=401, detail="API key revoked")

    org = resolve_api_key(key, db)
    if org is not None:
        auth = ShopAuth(org=org, role="owner", member=None, shop_id=None)
        _actor.set({"org": org, "member": None, "role": "owner"})
        return auth

    member = member_by_access_key(db, key)
    if member is None:
        raise HTTPException(status_code=401, detail="invalid API key")
    shop = db.get(Shop, member.shop_id)
    if shop is None:
        raise HTTPException(status_code=401, detail="invalid API key")
    match = _SHOP_PATH.match(request.url.path)
    if match is not None and int(match.group(1)) != shop.id:
        raise HTTPException(status_code=404, detail="shop not found")
    if not allowed(member.role, request.method, request.url.path):
        raise HTTPException(status_code=403, detail="không đủ quyền")
    org = db.get(Organization, shop.org_id)
    if org is None:
        raise HTTPException(status_code=401, detail="invalid API key")
    role: Role = member.role if member.role in ("manager", "staff", "owner") else "staff"
    auth = ShopAuth(org=org, role=role, member=member, shop_id=shop.id)
    _actor.set({"org": org, "member": member, "role": role, "shop_id": shop.id})
    return auth


def get_shop_auth(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Security(security),
    db: Session = Depends(get_db),
) -> ShopAuth:
    """Dependency that returns the authenticated identity (org + role). Prefer this for role checks."""
    return authenticate_shop(request, credentials, db)


def get_shop_org(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Security(security),
    db: Session = Depends(get_db),
) -> Organization:
    """Backward-compatible dependency: same auth as get_shop_auth, returns org only."""
    return authenticate_shop(request, credentials, db).org
