"""Plain records the metrics layer works on, plus tolerant readers for optional order fields.

Other modules (channel adapters, marketplace sync, GHN/GHTK) may add `channel`, payment and
shipping attributes to `ShopOrder`. We read every such field with `getattr` and fall back to the
CRM side table (`CrmOrderExt`), then to a documented inference, so missing data never breaks a report.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..models import Shop, ShopConversation, ShopMessage, ShopOrder
from ..plans import aware
from .models import CrmOrderExt

VN_TZ = timezone(timedelta(hours=7), name="Asia/Ho_Chi_Minh")
TZ_NAME = "Asia/Ho_Chi_Minh"
_ACTIVE_TZ: ContextVar = ContextVar("crm_tz", default=VN_TZ)
_ACTIVE_TZ_NAME: ContextVar[str] = ContextVar("crm_tz_name", default=TZ_NAME)

PAYMENT_STATUSES = ("paid", "unpaid", "cod", "refunded", "partial")
SHIPPING_STATUSES = ("pending", "packed", "in_transit", "delivered", "returned", "failed")

_PAY_STATUS = {
    "paid": "paid", "success": "paid", "succeeded": "paid", "settled": "paid", "captured": "paid",
    "unpaid": "unpaid", "pending": "unpaid", "awaiting": "unpaid", "awaiting_payment": "unpaid", "waiting": "unpaid",
    "cod": "cod", "cash_on_delivery": "cod",
    "refunded": "refunded", "refund": "refunded", "partial": "partial", "partially_paid": "partial",
}
_PAY_METHOD = {
    "vietqr": "vietqr", "qr": "vietqr", "bank": "bank_transfer", "bank_transfer": "bank_transfer",
    "transfer": "bank_transfer", "banking": "bank_transfer", "cod": "cod", "cash": "cash", "momo": "momo",
    "zalopay": "zalopay", "card": "card", "marketplace": "marketplace",
}
_SHIP_STATUS = {
    "pending": "pending", "new": "pending", "created": "pending", "waiting": "pending",
    "ready_to_pick": "packed", "packed": "packed", "picking": "packed", "picked": "packed",
    "in_transit": "in_transit", "shipping": "in_transit", "delivering": "in_transit", "transporting": "in_transit",
    "storing": "in_transit", "shipped": "in_transit",
    "delivered": "delivered", "completed": "delivered", "success": "delivered",
    "returned": "returned", "return": "returned", "returning": "returned",
    "failed": "failed", "delivery_failed": "failed", "lost": "failed", "cancel": "failed",
}
_ORDER_TO_SHIP = {"new": "pending", "confirmed": "pending", "shipping": "in_transit", "completed": "delivered"}


def _key(v: Any) -> str:
    return re.sub(r"[\s\-]+", "_", str(v or "").strip().lower())


def norm_payment_status(v: Any) -> str:
    return _PAY_STATUS.get(_key(v), "")


def norm_payment_method(v: Any) -> str:
    k = _key(v)
    return _PAY_METHOD.get(k, k)


def norm_shipping_status(v: Any) -> str:
    return _SHIP_STATUS.get(_key(v), "")


def norm_phone(raw: str | None) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if digits.startswith("84") and len(digits) == 11:
        digits = "0" + digits[2:]
    return digits if len(digits) in (10, 11) else ""


def use_shop_timezone(shop: Shop) -> None:
    from ..commerce.locale import shop_locale, zone_for

    _ACTIVE_TZ.set(zone_for(shop))
    _ACTIVE_TZ_NAME.set(shop_locale(shop)["timezone"])


def active_tz():
    return _ACTIVE_TZ.get()


def active_tz_name() -> str:
    return _ACTIVE_TZ_NAME.get()


def to_local(dt: datetime) -> datetime:
    return aware(dt).astimezone(active_tz())  # type: ignore[union-attr]


def native(obj: Any, name: str) -> Any:
    """Attribute added by another module, or None when absent/empty."""
    v = getattr(obj, name, None)
    return None if v is None or v == "" else v


@dataclass
class OrderRec:
    id: int
    created_at: datetime
    status: str
    total: int
    channel: str
    items: list[dict[str, Any]] = field(default_factory=list)
    customer_key: str = ""
    customer_id: int | None = None
    conversation_id: int | None = None
    phone: str = ""
    name: str = ""
    payment_status: str = ""
    payment_method: str = ""
    paid_amount: int = 0
    paid_at: datetime | None = None
    shipping_status: str = ""
    shipping_inferred: bool = False
    carrier: str = ""
    tracking_code: str = ""
    shipped_at: datetime | None = None

    @property
    def counts(self) -> bool:
        """Booked revenue: every non-canceled order."""
        return self.status != "canceled"

    @property
    def outstanding(self) -> int:
        """Money still to collect (COD pending or unpaid). Unknown payment state is not guessed."""
        if not self.counts:
            return 0
        if self.payment_status in ("unpaid", "cod"):
            return max(self.total - self.paid_amount, 0)
        if self.payment_status == "partial":
            return max(self.total - self.paid_amount, 0)
        return 0


@dataclass
class ConvRec:
    id: int
    channel: str
    created_at: datetime
    customer_key: str = ""
    status: str = "open"


@dataclass
class MsgRec:
    conv_id: int
    role: str
    created_at: datetime


def build_order_rec(o: ShopOrder, ext: CrmOrderExt | None, conv: ShopConversation | None) -> OrderRec:
    def pick(name: str) -> Any:
        v = native(o, name)
        if v is None and ext is not None:
            v = native(ext, name)
        return v

    channel = _key(pick("channel") or o.source or (conv.channel if conv else "") or "unknown") or "unknown"
    try:
        items = json.loads(o.items_json or "[]")
        items = items if isinstance(items, list) else []
    except json.JSONDecodeError:
        items = []
    method = norm_payment_method(pick("payment_method"))
    status = norm_payment_status(pick("payment_status"))
    if not status and method == "cod":
        status = "cod"
    total = int(o.total_amount or 0)
    paid_amount = pick("paid_amount")
    paid_amount = int(paid_amount) if paid_amount is not None else (total if status == "paid" else 0)
    paid_at = pick("paid_at")
    if status == "paid" and paid_at is None:
        paid_at = o.updated_at or o.created_at
    ship = norm_shipping_status(pick("shipping_status"))
    inferred = False
    if not ship:
        ship, inferred = _ORDER_TO_SHIP.get(o.status, ""), True
    return OrderRec(
        id=o.id, created_at=aware(o.created_at), status=o.status, total=total, channel=channel, items=items,
        conversation_id=o.conversation_id, phone=norm_phone(o.phone), name=o.customer_name or "",
        payment_status=status, payment_method=method, paid_amount=paid_amount,
        paid_at=aware(paid_at) if paid_at else None, shipping_status=ship, shipping_inferred=inferred,
        carrier=str(pick("carrier") or ""), tracking_code=str(pick("tracking_code") or ""),
        shipped_at=aware(pick("shipped_at")) if pick("shipped_at") else None,
    )


def load_order_recs(db: Session, shop_id: int) -> list[OrderRec]:
    orders = db.query(ShopOrder).filter(ShopOrder.shop_id == shop_id, ShopOrder.source != "playground").all()
    ext = {e.order_id: e for e in db.query(CrmOrderExt).filter(CrmOrderExt.shop_id == shop_id)}
    convs = {c.id: c for c in db.query(ShopConversation).filter(ShopConversation.shop_id == shop_id)}
    return [build_order_rec(o, ext.get(o.id), convs.get(o.conversation_id) if o.conversation_id else None)
            for o in orders]


def load_conv_recs(db: Session, shop_id: int) -> list[ConvRec]:
    rows = db.query(ShopConversation).filter(
        ShopConversation.shop_id == shop_id, ShopConversation.channel != "playground").all()
    return [ConvRec(id=c.id, channel=_key(c.channel) or "unknown", created_at=aware(c.created_at), status=c.status)
            for c in rows]


def load_msg_recs(db: Session, shop_id: int, since: datetime, until: datetime) -> list[MsgRec]:
    rows = (db.query(ShopMessage.conversation_id, ShopMessage.role, ShopMessage.created_at)
            .join(ShopConversation, ShopConversation.id == ShopMessage.conversation_id)
            .filter(ShopConversation.shop_id == shop_id, ShopConversation.channel != "playground",
                    ShopMessage.created_at >= since, ShopMessage.created_at < until)
            .order_by(ShopMessage.created_at, ShopMessage.id).all())
    return [MsgRec(r[0], r[1], aware(r[2])) for r in rows]
