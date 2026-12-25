"""Secret handling: at-rest encryption of tokens and HMAC helpers."""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging

from cryptography.fernet import Fernet, InvalidToken

from . import config

logger = logging.getLogger("nana-shop")

_PREFIX = "enc:v1:"
_DEV_KEY = "nana-shop-dev-only-key-do-not-use-in-production"


class ShopSecretMissing(RuntimeError):
    """Live mode refuses to encrypt tokens until the operator sets the shop secret."""

    code = "not_configured"


def _fernet() -> Fernet:
    secret = config.env("NANA_SHOP_SECRET_KEY")
    if not secret:
        if config.is_live():
            raise ShopSecretMissing("NANA_SHOP_SECRET_KEY must be set when NANA_SHOP_MODE=live")
        secret = _DEV_KEY
    key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())
    return Fernet(key)


def encrypt(plain: str) -> str:
    if not plain:
        return ""
    return _PREFIX + _fernet().encrypt(plain.encode()).decode()


def decrypt(blob: str | None) -> str:
    if not blob:
        return ""
    if not blob.startswith(_PREFIX):
        return ""
    try:
        return _fernet().decrypt(blob[len(_PREFIX):].encode()).decode()
    except InvalidToken:
        logger.error("could not decrypt stored secret (wrong NANA_SHOP_SECRET_KEY?)")
        return ""


def mask(secret: str) -> str:
    if not secret:
        return ""
    return ("*" * max(len(secret) - 4, 4)) + secret[-4:]


def meta_signature(app_secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()


def verify_meta_signature(app_secret: str, body: bytes, header: str | None) -> bool:
    if not app_secret or not header:
        return False
    return hmac.compare_digest(meta_signature(app_secret, body), header.strip())


def safe_equals(a: str, b: str) -> bool:
    return bool(a) and bool(b) and hmac.compare_digest(a.encode(), b.encode())
