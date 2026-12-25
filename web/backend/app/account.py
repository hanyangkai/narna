"""Self-serve signup — email → org + API key (no Stripe).

Also supports optional email+password login alongside magic-link / API-key auth.
"""

from __future__ import annotations

import hashlib
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .mail import (
    mail_configured,
    send_recovery_email,
    send_shop_recovery_email,
    send_shop_welcome_email,
    send_welcome_email,
)
from .models import ApiKey, AuthToken, Organization, OrgMember, generate_api_key
from .passwords import hash_password, validate_password, verify_password

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_RECOVERY_TTL_HOURS = 1
_logger = logging.getLogger("uap-cloud.account")

# Uniform message — never distinguish missing account vs wrong password.
_LOGIN_FAIL = "invalid email or password"


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _issue_api_key(db: Session, org: Organization, *, label: str, member_id: int | None = None, role: str = "owner") -> str:
    full, prefix, key_hash = generate_api_key()
    db.add(
        ApiKey(
            org_id=org.id,
            key_prefix=prefix,
            key_hash=key_hash,
            label=label,
            member_id=member_id,
            role=role or "owner",
        )
    )
    return full


def _password_hash_or_400(password: str | None) -> str | None:
    if password is None or password == "":
        return None
    try:
        return hash_password(password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def signup_account(
    *,
    db: Session,
    email: str,
    name: str | None = None,
    password: str | None = None,
    send_email: bool = True,
    product: str = "",
) -> dict:
    """Create free org + first API key. Email must be unique. Password optional."""
    norm = normalize_email(email)
    if not norm or not _EMAIL_RE.match(norm):
        raise HTTPException(status_code=400, detail="valid email required")

    existing = db.query(Organization).filter(Organization.email == norm).first()
    member = db.query(OrgMember).filter(OrgMember.email == norm).first()
    if existing is not None or member is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                "Email này đã có tài khoản. Hãy đăng nhập bằng link gửi qua email."
                if product == "shop"
                else "email already registered — use recovery at /account"
            ),
        )

    pw_hash = _password_hash_or_400(password)

    display = (name or "").strip() or norm.split("@")[0]
    org = Organization(name=display[:255], plan="free", email=norm, password_hash=pw_hash)
    db.add(org)
    db.flush()

    full = _issue_api_key(db, org, label="signup")
    db.commit()
    db.refresh(org)

    emailed = False
    if send_email and mail_configured():
        if product == "shop":
            emailed = send_shop_welcome_email(to=norm, name=org.name)
        else:
            emailed = send_welcome_email(to=norm, api_key=full, name=org.name)

    return {
        "ok": True,
        "orgId": org.id,
        "email": norm,
        "name": org.name,
        "plan": org.plan,
        "apiKey": full,
        "keyPrefix": full[:16],
        "message": "Store this API key securely — it is shown only once.",
        "emailSent": emailed,
    }


def login_with_password(*, db: Session, email: str, password: str) -> dict:
    """Verify email+password and issue a fresh API key (same shape as recovery/claim)."""
    norm = normalize_email(email)
    if not norm or not _EMAIL_RE.match(norm):
        raise HTTPException(status_code=400, detail="valid email required")
    if not isinstance(password, str) or not password:
        raise HTTPException(status_code=401, detail=_LOGIN_FAIL)

    org = db.query(Organization).filter(Organization.email == norm).first()
    stored = getattr(org, "password_hash", None) if org is not None else None
    if org is not None and stored and verify_password(password, stored):
        full = _issue_api_key(db, org, label="password-login", role="owner")
        db.commit()
        return {
            "ok": True,
            "apiKey": full,
            "email": org.email,
            "plan": org.plan,
            "name": org.name,
            "orgId": org.id,
            "role": "owner",
            "message": "Signed in.",
        }

    member = db.query(OrgMember).filter(OrgMember.email == norm, OrgMember.status == "active").first()
    if member is None or not verify_password(password, member.password_hash):
        # Do not log email/password; optional coarse metric only.
        _logger.info("password login failed")
        raise HTTPException(status_code=401, detail=_LOGIN_FAIL)
    org = db.query(Organization).filter(Organization.id == member.org_id).first()
    if org is None:
        raise HTTPException(status_code=401, detail=_LOGIN_FAIL)
    full = _issue_api_key(db, org, label="member-login", member_id=member.id, role=member.role)
    db.commit()
    return {
        "ok": True,
        "apiKey": full,
        "email": member.email,
        "plan": org.plan,
        "name": org.name,
        "orgId": org.id,
        "role": member.role,
        "message": "Signed in.",
    }


def set_account_password(*, db: Session, org: Organization, password: str) -> dict:
    """Set or replace password for an authenticated org (API-key Bearer)."""
    try:
        validate_password(password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    org.password_hash = hash_password(password)
    db.add(org)
    db.commit()
    return {"ok": True, "message": "Password updated."}


def request_recovery(*, db: Session, email: str, product: str = "") -> dict:
    """Send magic link if account exists. Always returns ok (no email enumeration)."""
    norm = normalize_email(email)
    if not norm or not _EMAIL_RE.match(norm):
        raise HTTPException(status_code=400, detail="valid email required")

    org = db.query(Organization).filter(Organization.email == norm).first()
    sent = False
    if org is not None:
        raw = secrets.token_urlsafe(32)
        expires = datetime.now(timezone.utc) + timedelta(hours=_RECOVERY_TTL_HOURS)
        db.add(
            AuthToken(
                org_id=org.id,
                token_hash=_hash_token(raw),
                purpose="recovery",
                expires_at=expires,
            )
        )
        db.commit()
        if mail_configured():
            if product == "shop":
                sent = send_shop_recovery_email(to=norm, token=raw)
            else:
                sent = send_recovery_email(to=norm, token=raw)
        else:
            # Dev without SMTP — log token server-side only in mock
            sent = False

    return {
        "ok": True,
        "message": "If an account exists, we sent a sign-in link to your email.",
        "emailSent": sent,
        "smtpConfigured": mail_configured(),
    }


def claim_recovery(*, db: Session, token: str) -> dict:
    """Exchange one-time token for a fresh API key (email magic-link or social login)."""
    raw = (token or "").strip()
    if len(raw) < 16:
        raise HTTPException(status_code=400, detail="invalid token")

    now = datetime.now(timezone.utc)
    row = (
        db.query(AuthToken)
        .filter(
            AuthToken.token_hash == _hash_token(raw),
            AuthToken.purpose.in_(("recovery", "oauth-login")),
            AuthToken.used_at.is_(None),
        )
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="invalid or expired link")

    expires = row.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires <= now:
        raise HTTPException(status_code=410, detail="link expired — request a new one")

    org = db.query(Organization).filter(Organization.id == row.org_id).first()
    if org is None:
        raise HTTPException(status_code=404, detail="account not found")

    label = "oauth-login" if row.purpose == "oauth-login" else "recovery"
    full = _issue_api_key(db, org, label=label)
    row.used_at = now
    db.commit()

    return {
        "ok": True,
        "apiKey": full,
        "email": org.email,
        "plan": org.plan,
        "message": (
            "Signed in with social account."
            if row.purpose == "oauth-login"
            else "New API key issued. Previous keys still work until you revoke them."
        ),
    }


def account_me(org: Organization) -> dict:
    return {
        "ok": True,
        "orgId": org.id,
        "email": getattr(org, "email", None),
        "name": org.name,
        "plan": org.plan,
        "createdAt": org.created_at.isoformat() if org.created_at else None,
        "planExpiresAt": (
            org.plan_expires_at.isoformat() if getattr(org, "plan_expires_at", None) else None
        ),
        "smtpConfigured": mail_configured(),
        "hasPassword": bool(getattr(org, "password_hash", None)),
    }
