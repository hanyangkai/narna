"""Meta data-deletion callback + owner-initiated customer erasure."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from typing import Any

from sqlalchemy.orm import Session

from . import config
from .models import ShopComment, ShopConversation, ShopDeletionRequest, ShopMessage, ShopOrder


def parse_signed_request(signed_request: str, app_secret: str) -> dict[str, Any] | None:
    """Verify Meta's `signed_request` (HMAC-SHA256 over the payload). Returns payload or None."""
    try:
        sig_b64, payload_b64 = signed_request.split(".", 1)

        def _b64(s: str) -> bytes:
            return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))

        expected = hmac.new(app_secret.encode(), payload_b64.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _b64(sig_b64)):
            return None
        data = json.loads(_b64(payload_b64))
        return data if isinstance(data, dict) and data.get("algorithm", "").upper() == "HMAC-SHA256" else None
    except Exception:  # noqa: BLE001
        return None


def erase_customer(db: Session, psid: str, shop_id: int | None = None) -> int:
    """Delete conversations (and messages, comments, orders' personal data) tied to a customer id.

    Also purges the CRM profile owning this id, including other channel handles and phones merged
    into it, so no customer data survives in the CRM.
    """
    from .care.jobs import purge_conversation as care_purge
    from .comment_orders import erase as erase_comment_orders
    from .crm.privacy import erase_linked, purge_profiles

    purged = purge_profiles(db, psid, shop_id)
    q = db.query(ShopConversation).filter(ShopConversation.psid == psid)
    if shop_id is not None:
        q = q.filter(ShopConversation.shop_id == shop_id)
    convs = q.all()
    erase_comment_orders(db, psid, [c.id for c in convs], shop_id)
    for c in convs:
        care_purge(db, c.id)
        db.query(ShopMessage).filter(ShopMessage.conversation_id == c.id).delete()
        for o in db.query(ShopOrder).filter(ShopOrder.conversation_id == c.id):
            o.customer_name, o.phone, o.address, o.notes, o.conversation_id = "[đã xóa]", "", "", "", None
        db.delete(c)
    cq = db.query(ShopComment).filter(ShopComment.from_id == psid)
    if shop_id is not None:
        cq = cq.filter(ShopComment.shop_id == shop_id)
    cq.delete()
    db.commit()
    return len(convs) + erase_linked(db, psid, purged, erase_customer)


def request_deletion(db: Session, fb_user_id: str) -> ShopDeletionRequest:
    deleted = erase_customer(db, fb_user_id)
    req = ShopDeletionRequest(confirmation_code=secrets.token_hex(8), fb_user_id=fb_user_id, status="completed",
                              deleted_conversations=deleted)
    db.add(req)
    db.commit()
    return req


def status_url(code: str) -> str:
    return f"{config.public_base_url()}/data-deletion?code={code}"
