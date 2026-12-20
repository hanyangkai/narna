"""Optional encryption for workspace records when UAP_WORKSPACE_KEY is set."""

from __future__ import annotations

import base64
import hashlib
import os
from typing import Any


def _fernet():
    raw = (os.environ.get("UAP_WORKSPACE_KEY") or "").strip()
    if not raw:
        return None
    from cryptography.fernet import Fernet

    digest = hashlib.sha256(raw.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def seal_text(text: str) -> dict[str, Any]:
    body = str(text or "")
    box = _fernet()
    if box is None:
        return {"text": body, "encrypted": False}
    token = box.encrypt(body.encode("utf-8")).decode("ascii")
    return {"text": "", "ciphertext": token, "encrypted": True}


def open_text(row: dict[str, Any]) -> str:
    if not row.get("encrypted"):
        return str(row.get("text") or "")
    box = _fernet()
    token = str(row.get("ciphertext") or "")
    if box is None or not token:
        raise ValueError("workspace key is required to read encrypted records")
    return box.decrypt(token.encode("ascii")).decode("utf-8")


def encryption_enabled() -> bool:
    return _fernet() is not None
