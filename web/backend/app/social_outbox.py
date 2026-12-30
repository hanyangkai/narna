"""Apply sales outbox requests for the workspace owner. Tokens stay in the database."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from uap.approval_store import ApprovalStore
from uap.social_outbox import (
    CASH_TOOLS,
    MONEY_TOOLS,
    SPACE_TOOLS,
    approval_covers,
    load_request,
    needs_approval,
    org_id_from_workspace,
    outbox_dir,
    public_result,
    save_request,
)

from .database import SessionLocal
from .shop.models import Shop, ShopPage, ShopPost
from .shop.services.facebook import pages as pages_service
from .shop.services.facebook.graph import get_graph

logger = logging.getLogger("narna.social-outbox")
T = TypeVar("T")


def _approved(workspace: Path, row: dict[str, Any]) -> bool:
    """One approval covers one request: same tool, same arguments, not spent on another request."""
    store, approval_id = ApprovalStore(workspace), str(row.get("approvalId") or "")
    return approval_covers(store.get(approval_id), row) and store.claim(approval_id, str(row.get("requestId") or ""))


def _shop_for(db, workspace: Path, args: dict[str, Any]) -> Shop:
    org_id = org_id_from_workspace(workspace)
    if org_id is None:
        raise PermissionError("workspace account is unknown")
    shops = db.query(Shop).filter(Shop.org_id == org_id).all()
    if not shops:
        raise LookupError("shop not found")
    raw = args.get("shopId")
    if raw in (None, ""):
        if len(shops) != 1:
            raise LookupError("shopId is required")
        return shops[0]
    shop = db.get(Shop, int(raw))
    if shop is None or shop.org_id != org_id:
        raise PermissionError("shop does not belong to this account")
    return shop


def process_request(workspace: Path, request_id: str) -> dict[str, Any]:
    row = load_request(workspace, request_id)
    if not row:
        return {"ok": False, "error": "outbox request not found"}
    if row.get("status") == "done":
        return public_result(dict(row.get("result") or {}))
    tool = str(row.get("tool") or "")
    args = dict(row.get("args") or {})
    db = SessionLocal()
    try:
        if needs_approval(tool) and not _approved(workspace, row):
            result = {"ok": False, "error": "approval required", "published": False}
        elif tool in MONEY_TOOLS | SPACE_TOOLS:
            from . import cash_book, customer_quotes, spaces

            org_id = org_id_from_workspace(workspace)
            if org_id is None:
                raise PermissionError("workspace account is unknown")
            if tool in CASH_TOOLS:
                result = cash_book.run_tool(db, org_id, workspace, tool, args)
            elif tool in SPACE_TOOLS:
                result = spaces.run_tool(db, org_id, tool, args)
            else:
                result = customer_quotes.run_tool(db, org_id, tool, args)
        else:
            shop = _shop_for(db, workspace, args)
            result = _apply(db, workspace, shop, tool, args)
    except PermissionError as exc:
        result = {"ok": False, "error": str(exc), "published": False}
    except Exception as exc:  # noqa: BLE001
        logger.info("social outbox failed: %s", type(exc).__name__)
        result = {"ok": False, "error": "social request failed", "published": False}
    finally:
        db.close()
    result = public_result(result)
    row["status"] = "done" if result.get("ok") else "rejected"
    row["result"] = result
    save_request(workspace, row)
    return result


def _apply(db, workspace: Path, shop: Shop, tool: str, args: dict[str, Any]) -> dict[str, Any]:
    if tool == "social_channels_list":
        pages = db.query(ShopPage).filter(ShopPage.shop_id == shop.id).all()
        return {
            "ok": True,
            "shopId": shop.id,
            "channels": [{"pageId": page.page_id, "name": page.name, "platform": "facebook"} for page in pages],
        }
    if tool == "social_inbox_read":
        from .shop.commerce import inbox

        box = inbox.unified_inbox(db, shop)
        items = []
        for item in box.get("items") or []:
            items.append(
                {
                    "id": item.get("id"),
                    "platform": item.get("platform"),
                    "status": item.get("status"),
                    "preview": str(item.get("preview") or "")[:240],
                }
            )
        return {"ok": True, "shopId": shop.id, "items": items}
    if tool == "social_draft_create":
        text = str(args.get("text") or "").strip()
        page = (
            db.query(ShopPage)
            .filter(ShopPage.shop_id == shop.id, ShopPage.status == "connected")
            .order_by(ShopPage.id.asc())
            .first()
        )
        post = pages_service.create_draft(db, shop, text, None if page is None else page.id)
        return {"ok": True, "draftId": post.id, "status": "draft", "published": False, "shopId": shop.id}
    if tool == "social_schedule":
        draft_id = args.get("draftId")
        post = db.get(ShopPost, int(draft_id)) if draft_id not in (None, "") else None
        if post is None or post.shop_id != shop.id:
            post = (
                db.query(ShopPost)
                .filter(ShopPost.shop_id == shop.id, ShopPost.status == "draft")
                .order_by(ShopPost.id.desc())
                .first()
            )
        if post is None:
            return {"ok": False, "error": "draft not found", "published": False}
        when_raw = str(args.get("when") or "").strip()
        if when_raw:
            from datetime import datetime

            when = datetime.fromisoformat(when_raw.replace("Z", "+00:00"))
            published = pages_service.schedule(db, shop, get_graph(), post, when)
            status = "scheduled"
        else:
            published = pages_service.publish_now(db, shop, get_graph(), post)
            status = "published"
        post_id = str(published.fb_post_id or "").strip()
        if not post_id:
            return {"ok": False, "error": "platform did not return a post id", "published": False}
        _remember_post(workspace, post_id)
        return {
            "ok": True,
            "published": status == "published",
            "status": status,
            "postId": post_id,
            "draftId": published.id,
            "shopId": shop.id,
        }
    if tool == "social_voucher":
        from datetime import datetime, timezone

        from .shop.loyalty import commands as loyalty_commands

        command = str(args.get("command") or "").strip()[:2000]
        out = loyalty_commands.handle(db, shop, command, datetime.now(timezone.utc), may_send=False) if command else None
        if out is None:
            return {"ok": False, "error": "the command is not about vouchers or points"}
        failed = out["action"] in {"voucher_failed", "voucher_help", "voucher_ask"}
        return {"ok": not failed, "reply": out["reply"], "action": out["action"], "shopId": shop.id, **({"error": out["reply"]} if failed else {})}
    if tool == "social_reply":
        platform = str(args.get("platform") or "").strip().lower()
        if platform in {"shopee", "shp"}:
            return {"ok": False, "error": "Shopee buyer chat cannot be automated."}
        from .shop.channels import registry as channel_registry
        from .shop.channels import service as channel_service
        from .shop.engine import owner_reply
        from .shop.models import ShopConversation

        conversation_id = args.get("conversationId")
        text = str(args.get("text") or "").strip()
        conv = db.get(ShopConversation, int(conversation_id)) if conversation_id not in (None, "") else None
        if conv is None or conv.shop_id != shop.id or not text:
            return {"ok": False, "error": "reply target is not available", "published": False}
        if (conv.channel or "").lower() in {"shopee", "shp"}:
            return {"ok": False, "error": "Shopee buyer chat cannot be automated."}
        adapter = channel_registry.adapter_for_conversation_channel(conv.channel)
        ref = channel_service.ref_for_conversation(db, shop, conv)
        if adapter is None or ref is None:
            return {"ok": False, "error": "channel is not connected", "published": False}
        sent_box: dict[str, Any] = {}

        def _send(reply_text: str) -> None:
            sent_box["sent"] = adapter.send_text(ref, conv.psid, reply_text)

        owner_reply(db, shop, conv, text, _send)
        sent = sent_box.get("sent") or {}
        message_id = str(sent.get("message_id") or sent.get("id") or "").strip()
        if not message_id:
            return {"ok": False, "error": "platform did not return a message id", "published": False}
        return {"ok": True, "replied": True, "messageId": message_id, "shopId": shop.id}
    return {"ok": False, "error": f"unknown social tool: {tool}"}


def _remember_post(workspace: Path, post_id: str) -> None:
    from uap.run_store import RunStore

    store = RunStore(workspace)
    for row in store.list_runs():
        if row.get("status") not in {"running", "waiting_approval"}:
            continue
        ids = [str(item) for item in (row.get("postIds") or [])]
        if post_id not in ids:
            ids.append(post_id)
        row["postIds"] = ids
        store.save(row)


def flush_workspace(workspace: Path) -> list[dict[str, Any]]:
    results = []
    for path in sorted(outbox_dir(workspace).glob("out_*.json")):
        row = load_request(workspace, path.stem)
        if row and row.get("status") == "queued":
            results.append(process_request(workspace, path.stem))
    return results


def run_with_outbox(workspace: Path, fn: Callable[[], T]) -> T:
    """Apply queued sales requests while a sandbox job runs. The container never sees tokens."""
    stop = threading.Event()

    def _pump() -> None:
        while not stop.wait(0.05):
            try:
                flush_workspace(workspace)
            except Exception:  # noqa: BLE001
                logger.info("social outbox pump failed")

    worker = threading.Thread(target=_pump, name="social-outbox", daemon=True)
    worker.start()
    try:
        return fn()
    finally:
        stop.set()
        worker.join(timeout=2)
        flush_workspace(workspace)


def install_social_processor() -> None:
    from uap.social_outbox import set_processor

    set_processor(process_request)
