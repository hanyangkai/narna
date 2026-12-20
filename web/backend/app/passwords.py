"""Password hashing via stdlib hashlib.scrypt (no extra deps).

Stored format: ``scrypt$N$r$p$salt_hex$dk_hex``
Verify uses ``hmac.compare_digest`` (constant-time).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

# Interactive login params — ~100ms on typical cloud CPUs; raise N if needed.
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_DKLEN = 32
_SALT_BYTES = 16

PASSWORD_MIN_LEN = 8
PASSWORD_MAX_LEN = 64


def validate_password(password: str) -> str:
    """Return stripped password or raise ValueError with a safe client message."""
    if password is None:
        raise ValueError("password required")
    # Do not strip interior spaces; only reject empty after ends trim of accidental whitespace.
    raw = password
    if not isinstance(raw, str):
        raise ValueError("password required")
    if len(raw) < PASSWORD_MIN_LEN or len(raw) > PASSWORD_MAX_LEN:
        raise ValueError(
            f"password must be {PASSWORD_MIN_LEN}–{PASSWORD_MAX_LEN} characters"
        )
    return raw


def hash_password(password: str) -> str:
    """Hash a validated password. Never log the return value."""
    pw = validate_password(password)
    salt = secrets.token_bytes(_SALT_BYTES)
    dk = hashlib.scrypt(
        pw.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_DKLEN,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    """Constant-time verify. Returns False for missing/malformed hashes."""
    if not stored or not isinstance(password, str):
        return False
    parts = stored.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n = int(parts[1])
        r = int(parts[2])
        p = int(parts[3])
        salt = bytes.fromhex(parts[4])
        expected = bytes.fromhex(parts[5])
    except (ValueError, TypeError):
        return False
    try:
        dk = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected) or _DKLEN,
        )
    except (ValueError, TypeError, MemoryError, OverflowError):
        return False
    return hmac.compare_digest(dk, expected)
