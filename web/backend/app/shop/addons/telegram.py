"""Telegram instant alerts (optional add-on)."""

from __future__ import annotations

from typing import Any

from .. import config
from ..http import Transport, urllib_transport
from ..textutil import format_vnd, local_time
from .base import Addon

CHANNEL_NAMES = {"messenger": "Messenger", "instagram": "Instagram", "zalo": "Zalo OA"}
OUTBOX: list[dict[str, Any]] = []  # mock-mode delivery log (inspected by tests / dry runs)
_transport: Transport | None = None


def set_transport(t: Transport | None) -> None:
    global _transport
    _transport = t


def format_alert(event: str, p: dict[str, Any]) -> str:
    shop = p.get("shop_name", "Shop")
    if event == "new_order":
        items = ", ".join(f"{i['qty']}x {i['name']}" for i in p.get("items", [])) or "-"
        total = f"\nTổng: {format_vnd(p['total_amount'])}" if p.get("total_amount") else ""
        return (
            f"🛒 [{shop}] ĐƠN MỚI #{p.get('order_id')}\nKhách: {p.get('customer_name') or '-'}\n"
            f"SĐT: {p.get('phone') or '-'}\nĐịa chỉ: {p.get('address') or '(chưa có)'}\nSản phẩm: {items}{total}"
        )
    if event == "comment_order":
        items = ", ".join(f"{i.get('qty') or 1}x {i['name']}" for i in p.get("items", []))
        lines = [f"💬 [{shop}] ĐƠN TỪ BÌNH LUẬN{' (LIVE)' if p.get('is_live') else ''}",
                 f"Khách: {p.get('customer_name') or '-'}", f"Bình luận: {p.get('text', '')[:300]}",
                 f"Sản phẩm: {', '.join(x for x in (items, p.get('notes')) if x) or '(chưa rõ)'}"]
        if p.get("phone"):
            lines.append(f"SĐT: {p['phone']}")
        lines.append("Đã nhắn riêng, đang chờ khách trả lời." if p.get("status") == "waiting_customer"
                     else "Chưa nhắn riêng được cho khách, shop liên hệ giúp nhé.")
        return "\n".join([*lines, *([p["link"]] if p.get("link") else [])])
    if event == "handoff":
        return (
            f"🙋 [{shop}] CẦN NGƯỜI TRẢ LỜI\nKhách: {p.get('customer_name') or p.get('psid')}\n"
            f"Lý do: {p.get('reason')}\nTin nhắn: {p.get('text', '')[:300]}"
        )
    if event == "lead_captured":
        phone = f"\nSĐT: {p['phone']}" if p.get("phone") else ""
        email = f"\nEmail: {p['email']}" if p.get("email") else ""
        return (
            f"📞 [{shop}] KHÁCH ĐỂ LẠI {'SĐT' if phone else 'EMAIL'}\nKhách: {p.get('customer_name') or '-'}{phone}{email}\n"
            f"Kênh: {CHANNEL_NAMES.get(p.get('channel', ''), p.get('channel'))} · Hội thoại #{p.get('conversation_id')}"
        )
    if event == "quota_warning":
        return (
            f"⚠️ [{shop}] Sắp hết hạn mức AI: đã dùng {round(p.get('percent') or 0)}%."
            f" Nâng cấp gói ở Bán hàng › Thanh toán để bot không tạm dừng."
        )
    if event == "quota_exhausted":
        window = p.get("week") if (p.get("week") or {}).get("exhausted") else p.get("session")
        reset = local_time((window or {}).get("reset_at"), p.get("timezone"))
        return (
            f"⛔ [{shop}] Hết hạn mức dùng AI. Bot đã chuyển hội thoại sang hộp thư nhân viên."
            f" Nâng cấp gói hoặc đợi làm mới{(' lúc ' + reset) if reset else ''}."
        )
    return f"[{shop}] {event}"


class TelegramAddon(Addon):
    key = "telegram"
    title = "Cảnh báo Telegram tức thì"
    description = "Đẩy thông báo đơn mới, khách để lại số điện thoại và hội thoại cần người xử lý về Telegram của chủ shop."
    plan_feature = None  # owner alerts are part of the core loop: every plan
    config_fields = (
        {"name": "bot_token", "label": "Bot token", "secret": True},
        {"name": "chat_id", "label": "Chat ID", "secret": False},
    )

    def dispatch(self, cfg: dict[str, Any], event: str, payload: dict[str, Any]) -> dict[str, Any]:
        text = format_alert(event, payload)
        if not config.is_live():
            OUTBOX.append({"chat_id": cfg["chat_id"], "event": event, "text": text})
            return {"mode": "mock", "sent": True}
        t = _transport or urllib_transport
        out = t("POST", f"https://api.telegram.org/bot{cfg['bot_token']}/sendMessage",
                {"chat_id": cfg["chat_id"], "text": text}, {})
        if not out.get("ok", True):
            raise RuntimeError(f"telegram rejected message: {out}")
        return {"mode": "live", "sent": True}
