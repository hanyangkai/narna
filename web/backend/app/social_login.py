"""Account sign-in with Google or GitHub (OpenID / OAuth).

Same credential shape as password and magic-link login: one-time claim token → API key.
Connector OAuth (Gmail, Drive, …) stays separate under Universal Connect.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .account import normalize_email
from .models import AuthToken, OAuthLoginState, Organization, SocialIdentity

_logger = logging.getLogger("uap-cloud.social-login")

_STATE_TTL = timedelta(minutes=15)
_CLAIM_TTL = timedelta(minutes=10)
_EMAIL_RE = __import__("re").compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

PROVIDERS = ("google", "github")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _env(*names: str) -> str:
    for name in names:
        value = (os.environ.get(name) or "").strip()
        if value:
            return value
    return ""


def provider_credentials(provider: str) -> tuple[str, str, list[str]]:
    if provider == "google":
        pairs = [
            ("NARNA_AUTH_GOOGLE_CLIENT_ID", "NARNA_AUTH_GOOGLE_CLIENT_SECRET"),
            ("NARNA_GOOGLE_CLIENT_ID", "NARNA_GOOGLE_CLIENT_SECRET"),
            ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"),
        ]
        missing = ["NARNA_GOOGLE_CLIENT_ID", "NARNA_GOOGLE_CLIENT_SECRET"]
    elif provider == "github":
        # Actions secrets cannot be named GITHUB_* — use NARNA_CLIENT_ID / NARNA_CLIENT_SECRET.
        pairs = [
            ("NARNA_CLIENT_ID", "NARNA_CLIENT_SECRET"),
            ("NARNA_AUTH_GITHUB_CLIENT_ID", "NARNA_AUTH_GITHUB_CLIENT_SECRET"),
            ("NARNA_GITHUB_CLIENT_ID", "NARNA_GITHUB_CLIENT_SECRET"),
            ("GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET"),
        ]
        missing = ["NARNA_CLIENT_ID", "NARNA_CLIENT_SECRET"]
    else:
        raise HTTPException(status_code=404, detail="unsupported provider")
    for id_name, secret_name in pairs:
        client_id = _env(id_name)
        secret = _env(secret_name)
        if client_id and secret:
            return client_id, secret, []
    return "", "", missing


def provider_available(provider: str) -> bool:
    try:
        _client_id, _secret, missing = provider_credentials(provider)
    except HTTPException:
        return False
    return not missing


def available_providers() -> list[dict[str, Any]]:
    rows = []
    for provider in PROVIDERS:
        rows.append(
            {
                "id": provider,
                "name": "Google" if provider == "google" else "GitHub",
                "available": provider_available(provider),
            }
        )
    return rows


def _safe_next(next_path: str | None) -> str:
    raw = (next_path or "/app").strip() or "/app"
    if not raw.startswith("/") or raw.startswith("//") or "://" in raw:
        return "/app"
    if any(ch in raw for ch in ("\n", "\r", "\\")):
        return "/app"
    return raw[:400]


def auth_redirect_uri(fallback: str, provider: str = "") -> str:
    explicit = _env("NARNA_AUTH_OAUTH_REDIRECT", "UAP_AUTH_OAUTH_REDIRECT")
    if not explicit:
        return fallback
    if "{provider}" in explicit:
        return explicit.replace("{provider}", provider or "google")
    return explicit


def begin_social_login(
    *,
    db: Session,
    provider: str,
    redirect_uri: str,
    next_path: str = "/app",
    product: str = "",
) -> dict[str, Any]:
    provider = str(provider or "").strip().lower()
    if provider not in PROVIDERS:
        raise HTTPException(status_code=404, detail="unsupported provider")
    client_id, _secret, missing = provider_credentials(provider)
    if missing:
        raise HTTPException(
            status_code=503,
            detail={"error": "provider_not_configured", "missing": missing},
        )

    verifier = secrets.token_urlsafe(64)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .decode("ascii")
        .rstrip("=")
    )
    state = secrets.token_urlsafe(32)
    expires = _utcnow() + _STATE_TTL
    db.add(
        OAuthLoginState(
            state_hash=_hash(state),
            provider=provider,
            code_verifier=verifier,
            next_path=_safe_next(next_path),
            product=(product or "").strip()[:32],
            redirect_uri=redirect_uri[:500],
            expires_at=expires,
        )
    )
    db.commit()

    if provider == "google":
        authorize = "https://accounts.google.com/o/oauth2/v2/auth"
        query = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "access_type": "online",
            "prompt": "select_account",
        }
    else:
        authorize = "https://github.com/login/oauth/authorize"
        query = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": "read:user user:email",
            "state": state,
        }
    return {
        "ok": True,
        "provider": provider,
        "authorizeUrl": f"{authorize}?{urllib.parse.urlencode(query)}",
    }


def _http_json(
    method: str,
    url: str,
    *,
    data: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    form: bool = False,
) -> dict[str, Any]:
    body: bytes | None = None
    req_headers = {"Accept": "application/json", "User-Agent": "narna-auth"}
    if headers:
        req_headers.update(headers)
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            req_headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            req_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=body, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        _logger.info("oauth http error provider call status=%s", exc.code)
        raise HTTPException(status_code=502, detail=f"oauth provider error: {detail}") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="oauth provider unreachable") from exc
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=502, detail="oauth provider returned invalid json") from exc
    return parsed if isinstance(parsed, dict) else {}


def _exchange_google(code: str, *, redirect_uri: str, code_verifier: str) -> dict[str, Any]:
    client_id, secret, _missing = provider_credentials("google")
    token = _http_json(
        "POST",
        "https://oauth2.googleapis.com/token",
        data={
            "code": code,
            "client_id": client_id,
            "client_secret": secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
            "code_verifier": code_verifier,
        },
        form=True,
    )
    access = str(token.get("access_token") or "")
    if not access:
        raise HTTPException(status_code=502, detail="google token missing")
    profile = _http_json(
        "GET",
        "https://openidconnect.googleapis.com/v1/userinfo",
        headers={"Authorization": f"Bearer {access}"},
    )
    subject = str(profile.get("sub") or "").strip()
    email = normalize_email(str(profile.get("email") or ""))
    name = str(profile.get("name") or profile.get("given_name") or "").strip()
    verified = bool(profile.get("email_verified", True))
    if not subject or not email or not _EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="google account missing verified email")
    if not verified:
        raise HTTPException(status_code=400, detail="google email is not verified")
    return {"provider": "google", "subject": subject, "email": email, "name": name}


def _exchange_github(code: str, *, redirect_uri: str) -> dict[str, Any]:
    client_id, secret, _missing = provider_credentials("github")
    token = _http_json(
        "POST",
        "https://github.com/login/oauth/access_token",
        data={
            "client_id": client_id,
            "client_secret": secret,
            "code": code,
            "redirect_uri": redirect_uri,
        },
        form=True,
    )
    access = str(token.get("access_token") or "")
    if not access:
        raise HTTPException(status_code=502, detail="github token missing")
    profile = _http_json(
        "GET",
        "https://api.github.com/user",
        headers={"Authorization": f"Bearer {access}"},
    )
    subject = str(profile.get("id") or "").strip()
    name = str(profile.get("name") or profile.get("login") or "").strip()
    email = normalize_email(str(profile.get("email") or ""))
    if not email:
        request = urllib.request.Request(
            "https://api.github.com/user/emails",
            headers={
                "Accept": "application/json",
                "User-Agent": "narna-auth",
                "Authorization": f"Bearer {access}",
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                rows = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            raise HTTPException(status_code=502, detail="github emails unreachable") from exc
        if isinstance(rows, list):
            primary = next((row for row in rows if row.get("primary") and row.get("verified")), None)
            verified = next((row for row in rows if row.get("verified")), None)
            pick = primary or verified
            if pick:
                email = normalize_email(str(pick.get("email") or ""))
    if not subject or not email or not _EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="github account missing verified email")
    return {"provider": "github", "subject": subject, "email": email, "name": name}


def _find_or_create_org(db: Session, *, profile: dict[str, Any], product: str) -> Organization:
    provider = str(profile["provider"])
    subject = str(profile["subject"])
    email = str(profile["email"])
    name = str(profile.get("name") or "").strip() or email.split("@")[0]

    linked = (
        db.query(SocialIdentity)
        .filter(SocialIdentity.provider == provider, SocialIdentity.subject == subject)
        .first()
    )
    if linked is not None:
        org = db.query(Organization).filter(Organization.id == linked.org_id).first()
        if org is None:
            raise HTTPException(status_code=500, detail="linked account missing")
        if linked.email != email:
            linked.email = email
            db.add(linked)
        return org

    org = db.query(Organization).filter(Organization.email == email).first()
    if org is None:
        if os.environ.get("UAP_SIGNUP_DISABLED", "").lower() in {"1", "true", "yes"}:
            raise HTTPException(status_code=503, detail="signup temporarily disabled")
        org = Organization(name=name[:255], plan="free", email=email, password_hash=None)
        db.add(org)
        db.flush()

    db.add(
        SocialIdentity(
            org_id=org.id,
            provider=provider,
            subject=subject,
            email=email,
        )
    )
    db.flush()
    return org


def finish_social_login(
    *,
    db: Session,
    provider: str,
    code: str,
    state: str,
    site_url: str,
) -> dict[str, Any]:
    provider = str(provider or "").strip().lower()
    if provider not in PROVIDERS:
        raise HTTPException(status_code=404, detail="unsupported provider")
    raw_state = (state or "").strip()
    raw_code = (code or "").strip()
    if len(raw_state) < 16 or not raw_code:
        raise HTTPException(status_code=400, detail="missing oauth code or state")

    row = (
        db.query(OAuthLoginState)
        .filter(
            OAuthLoginState.state_hash == _hash(raw_state),
            OAuthLoginState.provider == provider,
            OAuthLoginState.used_at.is_(None),
        )
        .first()
    )
    if row is None:
        raise HTTPException(status_code=400, detail="invalid or expired oauth state")
    expires = row.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires <= _utcnow():
        raise HTTPException(status_code=410, detail="oauth state expired")

    row.used_at = _utcnow()
    db.add(row)
    db.flush()

    if provider == "google":
        profile = _exchange_google(raw_code, redirect_uri=row.redirect_uri, code_verifier=row.code_verifier)
    else:
        profile = _exchange_github(raw_code, redirect_uri=row.redirect_uri)

    org = _find_or_create_org(db, profile=profile, product=row.product)
    claim = secrets.token_urlsafe(32)
    db.add(
        AuthToken(
            org_id=org.id,
            token_hash=_hash(claim),
            purpose="oauth-login",
            expires_at=_utcnow() + _CLAIM_TTL,
        )
    )
    db.commit()

    next_path = _safe_next(row.next_path)
    if row.product == "shop" and next_path == "/app":
        next_path = "/social-business"
    # Must match frontend route + magic-link emails: /account/recover (not /recover).
    recover = f"{site_url.rstrip('/')}/account/recover?token={urllib.parse.quote(claim)}"
    if next_path.startswith("/social-business") or row.product == "shop":
        recover += "&next=shop"
    elif next_path and next_path != "/":
        recover += f"&next={urllib.parse.quote(next_path)}"
    return {"ok": True, "redirectUrl": recover, "email": org.email, "orgId": org.id}

