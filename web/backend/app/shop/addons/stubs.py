"""Config slots for channels that plug in later (not enable-able yet)."""

from __future__ import annotations

from typing import Any

from .base import Addon


class _Stub(Addon):
    implemented = False

    def dispatch(self, cfg: dict[str, Any], event: str, payload: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError(f"{self.key} add-on is not implemented yet")


class ZaloOAAddon(_Stub):
    key = "zalo_oa"
    title = "Zalo OA"
    description = "Đã chuyển thành kênh Zalo OA — xem mục «Kênh bán hàng» (kết nối OA, trả lời khách, ZNS)."
    config_fields = (
        {"name": "oa_id", "label": "OA ID", "secret": False},
        {"name": "access_token", "label": "Access token", "secret": True},
    )


class WebhookExportAddon(_Stub):
    key = "webhook_export"
    title = "Webhook / Google Sheets"
    description = "Xuất đơn hàng ra webhook hoặc Google Sheets (sắp ra mắt)."
    events = ("new_order",)  # leads stay in NARNA: only orders leave through an export
    config_fields = (
        {"name": "url", "label": "Webhook URL", "secret": False},
        {"name": "secret", "label": "Secret", "secret": True, "required": False},
    )
