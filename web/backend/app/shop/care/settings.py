"""Per-shop switches and texts for order updates, appointment reminders and leads. Everything starts off."""

from __future__ import annotations

import copy
import json
from typing import Any

from sqlalchemy.orm import Session

from .models import CareSettings

ORDER_EVENTS = ("confirmed", "shipping", "completed", "canceled")
DEFAULTS: dict[str, Any] = {
    "orders": {
        "confirmed": {"on": False, "text": "Dạ {shop} đã xác nhận đơn #{ma_don} của {ten}: {san_pham}. Tổng {tong}. Shop sẽ gửi hàng sớm ạ!"},
        "shipping": {"on": False, "text": "Dạ đơn #{ma_don} của {ten} đang trên đường giao. Mã vận đơn: {ma_van_don}. {ten} để ý điện thoại giúp {shop} nhé!"},
        "completed": {"on": False, "text": "Dạ đơn #{ma_don} đã giao xong. {ten} dùng có gì chưa ổn cứ nhắn {shop} hỗ trợ ngay ạ. Cảm ơn {ten} nhiều!"},
        "canceled": {"on": False, "text": "Dạ đơn #{ma_don} của {ten} đã được hủy. Cần đặt lại {ten} cứ nhắn {shop} nhé."},
    },
    "appointments": {
        "confirm": {"on": False, "text": "Dạ {shop} đã giữ lịch cho {ten}: {dich_vu} lúc {gio} ngày {ngay}. Cần đổi giờ {ten} nhắn lại giúp shop nhé!"},
        "remind": {"on": False, "text": "Dạ {shop} nhắc {ten} có lịch {dich_vu} lúc {gio} ngày {ngay}. Hẹn gặp {ten} ạ!", "before_minutes": [120]},
    },
    "lead_confirm_reply": False,  # the bot adds one line when a customer leaves a phone or email
    # Tool-calling agent for customer chat. Off by default; enable per shop or via NANA_AGENT_MODE.
    "agent_mode": False,
    # Shop-owned VietQR payout + optional numeric shipping fee (never parse free-text policy).
    "payout": {
        "bank_id": "", "account_no": "", "account_name": "",
        "shipping_fee": None, "free_ship_over": None,
    },
}


def parse(raw: str | None) -> dict[str, Any]:
    out = copy.deepcopy(DEFAULTS)
    try:
        saved = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return out
    out["lead_confirm_reply"] = bool(saved.get("lead_confirm_reply"))
    out["agent_mode"] = bool(saved.get("agent_mode"))
    from ..payout import empty_payout, normalize_payout

    try:
        out["payout"] = normalize_payout(saved.get("payout") if isinstance(saved.get("payout"), dict) else None)
    except Exception:
        out["payout"] = empty_payout()
    for group in ("orders", "appointments"):
        items = out[group]
        for key, item in items.items():
            item.update((saved.get(group) or {}).get(key) or {})
    return out


def load(db: Session, shop_id: int) -> dict[str, Any]:
    row = db.get(CareSettings, shop_id)
    return parse(row.data_json if row else None)


def save(db: Session, shop_id: int, data: dict[str, Any]) -> dict[str, Any]:
    row = db.get(CareSettings, shop_id)
    if row is None:
        row = CareSettings(shop_id=shop_id)
        db.add(row)
    row.data_json = json.dumps(data, ensure_ascii=False)
    db.commit()
    return load(db, shop_id)
