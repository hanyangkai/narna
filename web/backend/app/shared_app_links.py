"""Take what visitors send through a shared app to where the business works: orders in Bán hàng, a Google Sheet.

The owner turns each one on for an app. That choice is the approval for the lines written later.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from sqlalchemy import update
from sqlalchemy.orm import Session

from uap.text_fold import fold

from .auth import get_org_optional
from .database import SessionLocal, get_db
from .models import Organization
from .shared_app_models import SharedApp, SharedAppLink, SharedAppRow, SharedAppSend

router = APIRouter()
logger = logging.getLogger("uap-cloud")

MAX_TRIES = 40
_VIETNAM = timezone(timedelta(hours=7))
_FIXED = ["Mã", "Thời gian", "Danh sách", "Trạng thái"]
_PHOTO = re.compile(r"photo:[A-Za-z0-9_-]{16,32}")

# ------------------------------------------------------------------ orders

_FIELDS = (
    ("phone", r"sdt|so dt|so dien thoai|dien thoai|phone|tel|mobile|zalo"),
    ("address", r"dia chi.*|noi giao|giao den|address"),
    ("total", r"tong|tong tien|tong cong|thanh tien|so tien|total|amount"),
    ("qty", r"so luong|sl|qty|quantity"),
    ("name", r"ten|ho ten|ho va ten|ten khach.*|khach hang|ten cua .*|name|full name|customer.*"),
    ("item", r"san pham|mon|mon an|hang|loai|loai \w+|banh|dich vu|goi|goi \w+|product|item|items|service|services"),
)
_PRICE = re.compile(r"(\d{1,3}(?:[.,]\d{3})+|\d+)\s*(k|đ|d|vnd|vnđ)?\b", re.I)


def _text(value: Any) -> str:
    if isinstance(value, str):
        return "(ảnh, xem trong NARNA)" if _PHOTO.fullmatch(value) else value
    if isinstance(value, list) and all(isinstance(part, (str, int, float)) for part in value):
        return ", ".join(map(str, value))
    return "" if value is None else json.dumps(value, ensure_ascii=False)


def _money(value: Any) -> int:
    """250.000đ, 250k and 250000 are the same price. A bare small number, such as a size, is not a price."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        amount = int(value)
        return amount if 1000 <= amount <= 2_000_000_000 else 0
    for number, unit in _PRICE.findall(str(value or "")):
        amount = int(re.sub(r"[.,]", "", number)) * (1000 if unit.lower() == "k" else 1)
        if 1000 <= amount <= 2_000_000_000:
            return amount
    return 0


def order_fields(data: dict[str, Any]) -> dict[str, Any] | None:
    """What a row says as an order. None when it has no phone number to call back."""
    from .shop.orders import clean_phone

    found: dict[str, tuple[str, Any]] = {}
    for key, value in data.items():
        name = " ".join(re.sub(r"[_\-:]+", " ", fold(str(key))).split())
        kind = next((kind for kind, words in _FIELDS if kind not in found and re.fullmatch(words, name)), None)
        if kind and value not in (None, "", []):
            found[kind] = (key, value)
    phone = clean_phone(_text(found["phone"][1])) if "phone" in found else ""
    if len(phone) not in (10, 11):
        return None
    try:
        qty = min(999, max(1, int(str(found["qty"][1])))) if "qty" in found else 1
    except ValueError:
        qty = 1
    item = _text(found["item"][1]) if "item" in found else ""
    total = _money(found["total"][1]) if "total" in found else _money(item) * qty
    used = {key for kind, (key, _value) in found.items() if kind != "total" or total}
    return {
        "customer_name": _text(found["name"][1])[:255] if "name" in found else "",
        "phone": phone,
        "address": _text(found["address"][1])[:1000] if "address" in found else "",
        "item": item[:300],
        "qty": qty,
        "total": total,
        "notes": "\n".join(f"{key}: {_text(value)}" for key, value in data.items() if key not in used)[:2000],
    }


def _shop(db: Session, org_id: int, shop_id: int | None):
    from .shop.models import Shop

    shop = db.get(Shop, shop_id) if shop_id else None
    return shop if shop is not None and shop.org_id == org_id else None


def make_order(db: Session, app: SharedApp, row: SharedAppRow) -> int | None:
    from .shop.models import ShopOrder

    link = db.get(SharedAppLink, app.id)
    shop = _shop(db, app.org_id, link.shop_id) if link else None
    fields = order_fields(json.loads(row.data)) if shop else None
    if shop is None or fields is None:
        return None
    item = {"name": fields["item"] or app.title, "qty": fields["qty"], "unit_price": fields["total"] // fields["qty"]}
    order = ShopOrder(
        shop_id=shop.id, source="app", customer_name=fields["customer_name"], phone=fields["phone"], address=fields["address"],
        items_json=json.dumps([item], ensure_ascii=False), total_amount=fields["total"], notes=f"Từ app “{app.title}”\n{fields['notes']}".strip(),
    )
    db.add(order)
    db.flush()
    return order.id


def cancel_order(db: Session, row: SharedAppRow) -> None:
    from .shop.models import ShopOrder

    order = db.get(ShopOrder, row.order_id) if row.order_id else None
    # One that is on its way or done is for a person to decide.
    if order is not None and order.status in ("new", "confirmed"):
        order.status = "canceled"
        order.notes = f"{order.notes}\nKhách tự hủy trong app.".strip()


def tell_shop(order_id: int) -> None:
    """The same notice as for an order from chat. Runs after the visitor has their answer."""
    from .shop.addons import emit
    from .shop.models import Shop, ShopOrder
    from .shop.orders import order_dict

    db = SessionLocal()
    try:
        order = db.get(ShopOrder, order_id)
        shop = db.get(Shop, order.shop_id) if order else None
        if shop is not None:
            emit(db, shop, "new_order", {"order_id": order.id, **order_dict(order)})
    except Exception:  # noqa: BLE001 - the order itself is saved
        logger.exception("app order notice failed")
    finally:
        db.close()


# ------------------------------------------------------------------ sheet


def queue(db: Session, app: SharedApp, row: SharedAppRow, kind: str) -> bool:
    from .shared_app_data import collections

    lists = collections(app.html)
    if "private" in lists.values() and lists.get(row.collection) != "private":
        return False  # votes and reviews do not go between the orders
    link = db.get(SharedAppLink, app.id)
    if link is None or not link.sheet_id:
        return False
    db.add(SharedAppSend(app_id=app.id, org_id=app.org_id, row_id=row.id, kind=kind))
    return True


def _write(db: Session, link: SharedAppLink, row: SharedAppRow, kind: str) -> str:
    """Add one line. The answer is empty, or the reason that it did not work."""
    from uap.universal_connect.runtime import execute_action

    from .tenants import tenant_workspace

    ws = tenant_workspace(link.org_id)
    data = json.loads(row.data)
    fields = json.loads(link.sheet_fields or "[]")
    new = [str(key) for key in data if str(key) not in fields][: max(0, 60 - len(fields))]
    if new or not fields:
        head = execute_action(ws, "sheets.update", {"spreadsheet_id": link.sheet_id, "range": "A1", "rows": [[*_FIXED, *fields, *new]]}, approved=True, actor="shared_app")
        if not head.get("ok"):
            return str(head.get("code") or "failed")
        fields += new
        link.sheet_fields = json.dumps(fields, ensure_ascii=False)
    at = (row.cancelled_at if kind == "cancel" and row.cancelled_at else row.created_at)
    at = (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone(_VIETNAM)
    cells = [data[key] if isinstance(data.get(key), (int, float)) else _text(data.get(key)) for key in fields]
    line = [row.id, at.strftime("%Y-%m-%d %H:%M"), row.collection, "Khách hủy" if kind == "cancel" else "Mới", *cells]
    done = execute_action(ws, "sheets.append", {"spreadsheet_id": link.sheet_id, "range": "A1", "rows": [line]}, approved=True, actor="shared_app")
    return "" if done.get("ok") else str(done.get("code") or "failed")


def deliver(app_id: str | None = None, limit: int = 100) -> int:
    """Send the waiting lines, oldest first. Two workers may run this together: each line is claimed first."""
    db = SessionLocal()
    sent, stuck = 0, set()
    try:
        now = datetime.now(timezone.utc)
        due = db.query(SharedAppSend.id).filter(SharedAppSend.next_at <= now, SharedAppSend.tries < MAX_TRIES)
        if app_id:
            due = due.filter(SharedAppSend.app_id == app_id)
        for (send_id,) in due.order_by(SharedAppSend.id).limit(limit).all():
            send = db.get(SharedAppSend, send_id)
            if send is None or send.app_id in stuck:
                continue
            wait = timedelta(minutes=min(2 ** (send.tries + 1), 360))
            claimed = db.execute(
                update(SharedAppSend).where(SharedAppSend.id == send_id, SharedAppSend.tries == send.tries, SharedAppSend.next_at <= now)
                .values(tries=send.tries + 1, next_at=now + wait).execution_options(synchronize_session=False)
            ).rowcount
            db.commit()
            if not claimed:
                stuck.add(send.app_id)  # another worker has this app
                continue
            link, row = db.get(SharedAppLink, send.app_id), db.get(SharedAppRow, send.row_id)
            if link is None or not link.sheet_id or row is None:
                db.delete(send)
                db.commit()
                continue
            problem = _write(db, link, row, send.kind)
            link.sheet_error = problem if problem in ("not_connected", "insufficient_scope", "") else "failed"
            if problem:
                stuck.add(send.app_id)
            else:
                db.delete(send)
                sent += 1
            db.commit()
    except Exception:  # noqa: BLE001 - the lines stay and are sent later
        db.rollback()
        logger.exception("sheet delivery failed")
    finally:
        db.close()
    return sent


# ------------------------------------------------------------------ owner


def _state(db: Session, app: SharedApp) -> dict[str, Any]:
    from uap.universal_connect.runtime import missing_write_access
    from uap.universal_connect.vault import ConnectVault

    from .shop.models import Shop
    from .tenants import tenant_workspace

    ws = tenant_workspace(app.org_id)
    link = db.get(SharedAppLink, app.id)
    account = ConnectVault(ws).public_account("sheets")
    return {
        "shops": [{"id": shop.id, "name": shop.name} for shop in db.query(Shop).filter(Shop.org_id == app.org_id, Shop.is_demo.is_(False)).order_by(Shop.id)],
        "shopId": link.shop_id if link and _shop(db, app.org_id, link.shop_id) else None,
        "sheets": "connect" if not account else "reconnect" if missing_write_access(ws, "sheets_append") else "ready",
        "sheetUrl": link.sheet_url if link and link.sheet_id else "",
        "sheetError": link.sheet_error if link and link.sheet_id else "",
        "waiting": db.query(SharedAppSend).filter(SharedAppSend.app_id == app.id).count(),
    }


def _owned(request: Request, org: Organization | None, db: Session, app_id: str, permission: str):
    from .shared_app_api import _account, _mine

    resolved, ws, principal = _account(request, org, db, permission)
    return _mine(db, resolved.id, app_id, principal), ws, principal


@router.get("/v1/apps/{app_id}/links")
def app_links(app_id: str, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    app, _ws, _principal = _owned(request, org, db, app_id, "workspace.read")
    return {"ok": True, "links": _state(db, app)}


@router.put("/v1/apps/{app_id}/links")
def set_app_links(
    app_id: str, body: dict[str, Any], request: Request, tasks: BackgroundTasks,
    org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.universal_connect.runtime import execute_action

    from .agent_os_api import _audit

    app, ws, principal = _owned(request, org, db, app_id, "workspace.write")
    link = db.get(SharedAppLink, app.id)
    if link is None:
        link = SharedAppLink(app_id=app.id, org_id=app.org_id)
        db.add(link)
    if "shopId" in body:
        shop_id = body["shopId"]
        if shop_id is not None and _shop(db, app.org_id, shop_id if isinstance(shop_id, int) else None) is None:
            raise HTTPException(status_code=404, detail="shop not found")
        link.shop_id = shop_id
    if body.get("sheet") is False:
        link.sheet_id = link.sheet_url = link.sheet_error = ""
        link.sheet_fields = "[]"
        db.query(SharedAppSend).filter(SharedAppSend.app_id == app.id).delete(synchronize_session=False)
    elif body.get("sheet") is True and not link.sheet_id:
        made = execute_action(ws, "sheets.create", {"title": f"{app.title} (NARNA)"}, approved=True, actor=principal)
        if not made.get("ok"):
            code = str(made.get("code") or "")
            raise HTTPException(status_code=409, detail=f"sheet: {code if code in ('not_connected', 'insufficient_scope') else 'failed'}")
        link.sheet_id, link.sheet_url, link.sheet_fields, link.sheet_error = str(made["spreadsheetId"])[:128], str(made["url"])[:300], "[]", ""
        db.flush()
        # What came in before is in the sheet too, so that it is complete.
        for row in db.query(SharedAppRow).filter(SharedAppRow.app_id == app.id, SharedAppRow.cancelled_at.is_(None)).order_by(SharedAppRow.id):
            queue(db, app, row, "new")
        tasks.add_task(deliver, app.id, 1000)
    db.commit()
    _audit(ws, "app.links", {"appId": app.id, "shopId": link.shop_id, "sheet": bool(link.sheet_id), "principal": principal})
    return {"ok": True, "links": _state(db, app)}


@router.post("/v1/apps/{app_id}/links/retry")
def retry_app_links(app_id: str, request: Request, org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> dict[str, Any]:
    app, _ws, _principal = _owned(request, org, db, app_id, "workspace.write")
    db.query(SharedAppSend).filter(SharedAppSend.app_id == app.id).update({"tries": 0, "next_at": datetime.now(timezone.utc)}, synchronize_session=False)
    db.commit()
    deliver(app.id)
    db.expire_all()
    return {"ok": True, "links": _state(db, app)}
