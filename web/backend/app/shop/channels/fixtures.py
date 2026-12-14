"""Webhook payload fixtures in the exact shapes documented by Meta / Zalo.

Used by the test-suite and by the mock-mode `/simulate` endpoint so every channel works end-to-end
without any live account. See docs/CHANNELS-RD.md for the documentation each shape comes from.
"""

from __future__ import annotations

import hashlib
import itertools
import json
from typing import Any

from .. import config

_seq = itertools.count(1)


def _uid(prefix: str) -> str:
    return f"{prefix}{next(_seq)}"


def instagram_message(ig_id: str, igsid: str, text: str, mid: str | None = None, **message: Any) -> dict[str, Any]:
    msg = {"mid": mid or _uid("ig_mid_"), **({"text": text} if text else {}), **message}
    return {"object": "instagram", "entry": [{"id": ig_id, "time": 1, "messaging": [{
        "sender": {"id": igsid}, "recipient": {"id": ig_id}, "timestamp": 1, "message": msg}]}]}


def instagram_comment(ig_id: str, comment_id: str, from_id: str, text: str, media_id: str = "media_1",
                      username: str = "khach_hang", parent_id: str | None = None) -> dict[str, Any]:
    value: dict[str, Any] = {"from": {"id": from_id, "username": username}, "comment_id": comment_id,
                             "text": text, "media": {"id": media_id, "media_product_type": "FEED"}}
    if parent_id:
        value["parent_id"] = parent_id
    return {"object": "instagram", "entry": [{"id": ig_id, "time": 1, "changes": [{"field": "comments", "value": value}]}]}


def zalo_event(oa_id: str, user_id: str, text: str, event_name: str = "user_send_text",
               msg_id: str | None = None, timestamp: str = "1790000000000") -> dict[str, Any]:
    return {"app_id": config.zalo_app_id() or "mock-app", "sender": {"id": user_id}, "user_id_by_app": f"app_{user_id}",
            "recipient": {"id": oa_id}, "event_name": event_name,
            "message": {"text": text, "msg_id": msg_id or _uid("zmid")}, "timestamp": timestamp}


def zalo_follow(oa_id: str, user_id: str, event_name: str = "follow") -> dict[str, Any]:
    return {"app_id": config.zalo_app_id() or "mock-app", "oa_id": oa_id, "follower": {"id": user_id},
            "event_name": event_name, "source": "oa_profile", "timestamp": "1790000000000"}


def zalo_signature(raw: bytes, app_id: str, oa_secret: str, timestamp: str) -> str:
    return "mac=" + hashlib.sha256(app_id.encode() + raw + timestamp.encode() + oa_secret.encode()).hexdigest()


def zalo_signed(payload: dict[str, Any], app_id: str, oa_secret: str) -> tuple[bytes, dict[str, str]]:
    # ensure_ascii=False mirrors real Zalo bodies (raw UTF-8); the signature covers these exact bytes
    raw = json.dumps(payload, ensure_ascii=False).encode()
    return raw, {"Content-Type": "application/json",
                 "X-ZEvent-Signature": zalo_signature(raw, app_id, oa_secret, str(payload["timestamp"]))}


def threads_reply(owner_id: str, reply_id: str, username: str, text: str, root_id: str = "thread_post_1",
                  parent_id: str | None = None) -> dict[str, Any]:
    return {"app_id": "123456", "topic": "moderate", "target_id": root_id, "time": 1790000000,
            "subscription_id": "234567", "has_uid_field": False,
            "values": {"field": "replies", "value": {
                "id": reply_id, "username": username, "text": text, "media_type": "TEXT_POST",
                "permalink": f"https://www.threads.com/@{username}/post/{reply_id}",
                "replied_to": {"id": parent_id or root_id},
                "root_post": {"id": root_id, "owner_id": owner_id, "username": "shop"},
                "shortcode": "Pp", "timestamp": "2026-12-01T10:33:16+0000"}}}
