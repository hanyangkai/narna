"""Apply sales outbox requests for the workspace owner. Tokens stay in the database."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from uap.approval_store import ApprovalStore
from uap.social_outbox import (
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


def _approved(workspace: Path, tool: str) -> bool:
    rows = ApprovalStore(workspace).list_approvals(limit=100)
    return any(row.get("tool") == tool and row.get("status") in {"approved", "executed"} for row in rows)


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
        if needs_approval(tool) and not _approved(workspace, tool):
            result = {"ok": False, "error": "approval required", "published": False}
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
        published = pages_service.publish_now(db, shop, get_graph(), post)
        post_id = str(published.fb_post_id or "").strip()
        if not post_id:
            return {"ok": False, "error": "platform did not return a post id", "published": False}
        run_path_note = {"postId": post_id}
        _remember_post(workspace, post_id)
        return {
            "ok": True,
            "published": True,
            "status": "published",
            "postId": post_id,
            "draftId": published.id,
            "shopId": shop.id,
            **run_path_note,
        }
    if tool == "social_reply":
        platform = str(args.get("platform") or "").strip().lower()
        if platform in {"shopee", "shp"}:
            return {"ok": False, "error": "Shopee buyer chat cannot be automated."}
        return {"ok": False, "error": "reply target is not available", "published": False}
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


def install_social_processor() -> None:
    from uap.social_outbox import set_processor

    set_processor(process_request)
