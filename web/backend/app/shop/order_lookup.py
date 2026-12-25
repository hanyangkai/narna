"""Answer "where is my order?" in customer chat, for the customer's own orders only.

Ownership is the chat itself: an order belongs to this customer when it was made in this conversation
(the platform signs who is writing). A phone number or an order number typed by the customer is never
proof, because anyone can type someone else's. Orders not linked to this chat go to a person.
"""

from __future__ import annotations

import json
import re

from sqlalchemy.orm import Session

from .models import ShopConversation, ShopOrder
from .textutil import format_vnd, normalize

MAX_SHOWN = 3

ORDER_LABELS = {
    "new": "đã ghi nhận, chờ shop xác nhận",
    "confirmed": "đã xác nhận, đang chuẩn bị hàng",
    "shipping": "đang giao",
    "completed": "đã hoàn thành",
    "canceled": "đã hủy",
}

NOT_FOUND = ("Dạ em chưa thấy đơn này trong đoạn chat của mình. Để bảo vệ thông tin khách hàng, em nhờ nhân viên "
             "kiểm tra và báo lại mình ngay ạ.")

_WHERE = r"(?:(?:di |giao |ship |gui )?(?:toi|den) dau|di dau|o dau|the nao|sao)(?: roi)"
_NOT_YET = r"(?:(?:giao|gui|ship|di|toi|den|nhan)(?: duoc)?(?: hang)?(?: di)? chua)"
_ORDER = re.compile(
    r"\b(?:"
    r"(?:kiem tra|check|tra cuu|theo doi|xem)(?: \w+){0,3} (?:don|van don)\b(?! gia)"
    r"|(?:tinh trang|trang thai)(?: \w+){0,2} (?:don|van don)"
    r"|ma van don"
    rf"|(?:don|van don)\b(?: \w+){{0,8}} (?:{_WHERE}|{_NOT_YET}|(?:di |giao |ship |gui )?(?:toi|den) dau)"
    rf"|hang\b(?: \w+){{0,4}} {_WHERE}"
    r"|don(?: hang)?(?: so)?(?: \d+)? (?:cua )?(?:em|minh|toi|chi|anh|me|tui|t)\b(?: \w+){0,6} "
    r"(?:bao gio|khi nao|bao lau)"
    r")\b"
)
_ORDER_ID = re.compile(r"#\s*(\d{1,9})\b|\bdon(?: hang)?(?: so| ma)? (\d{1,9})\b(?! ?(?:k|cai|bich|goi|hop|ao|chiec|bo|combo|sp)\b)")


def asks_order_status(text: str) -> bool:
    return bool(_ORDER.search(normalize(text)))


def asked_order_id(text: str) -> int | None:
    m = _ORDER_ID.search((text or "") if "#" in (text or "") else normalize(text))
    return int(m.group(1) or m.group(2)) if m else None


def own_orders(db: Session, conv: ShopConversation, order_id: int | None = None) -> list[ShopOrder]:
    q = db.query(ShopOrder).filter(ShopOrder.shop_id == conv.shop_id, ShopOrder.conversation_id == conv.id)
    if order_id is not None:
        q = q.filter(ShopOrder.id == order_id)
    return q.order_by(ShopOrder.id.desc()).limit(MAX_SHOWN).all()


def _line(db: Session, order: ShopOrder) -> str:
    # Imported here: the shipping package loads the Messenger service, which loads the engine.
    from .shipping.base import STATUS_LABELS
    from .shipping.models import ShopShipment

    try:
        items = json.loads(order.items_json or "[]")
    except json.JSONDecodeError:
        items = []
    what = ", ".join(f"{i.get('qty') or 1} x {i.get('name')}" for i in items if isinstance(i, dict) and i.get("name"))
    line = f"Đơn #{order.id}" + (f" ({what})" if what else "")
    line += f": {ORDER_LABELS.get(order.status, order.status)}."
    if order.total_amount:
        line += f" {'Tạm tính' if order.status == 'new' else 'Tổng'} {format_vnd(order.total_amount)}."
    ship = (
        db.query(ShopShipment)
        .filter(ShopShipment.shop_id == order.shop_id, ShopShipment.order_id == order.id)
        .order_by(ShopShipment.id.desc())
        .first()
    )
    if ship is not None and ship.tracking_code and order.status not in ("canceled", "completed"):
        line += f" {ship.provider.upper()} mã vận đơn {ship.tracking_code}: {STATUS_LABELS.get(ship.status, ship.status)}."
        if ship.expected_delivery:
            line += f" Dự kiến giao {ship.expected_delivery}."
    return line


def status_reply(db: Session, conv: ShopConversation, text: str) -> str | None:
    """The answer from the shop's records, or None when no order in this chat matches."""
    orders = own_orders(db, conv, asked_order_id(text))
    if not orders:
        return None
    lines = [_line(db, o) for o in orders]
    return f"Dạ {lines[0]}" if len(lines) == 1 else "Dạ các đơn gần đây của mình:\n" + "\n".join(f"• {x}" for x in lines)
