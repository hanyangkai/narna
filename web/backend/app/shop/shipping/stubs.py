"""Planned carriers. They register in the provider catalog (so the UI can show access requirements) but every
operation raises `ProviderNotAvailable`. To ship one: implement a `ShippingProvider` subclass like `ghn.py`,
set `implemented = True`, swap it into `registry.PROVIDERS`, and add fixtures to `mock.py`."""

from __future__ import annotations

from typing import Any

from .base import (
    Created, ProviderNotAvailable, Quote, ShipmentRequest, ShippingProvider, TrackingUpdate,
)


class _PlannedProvider(ShippingProvider):
    implemented = False

    def _na(self) -> ProviderNotAvailable:
        return ProviderNotAvailable(f"{self.title} chưa được hỗ trợ trong phiên bản này")

    def check_connection(self) -> dict[str, Any]:
        raise self._na()

    def quote(self, req: ShipmentRequest) -> Quote:
        raise self._na()

    def create(self, req: ShipmentRequest) -> Created:
        raise self._na()

    def cancel(self, tracking_code: str, client_code: str = "") -> None:
        raise self._na()

    def track(self, tracking_code: str, client_code: str = "") -> TrackingUpdate:
        raise self._na()

    def parse_webhook(self, payload: dict[str, Any]) -> TrackingUpdate | None:
        raise self._na()


class ViettelPostProvider(_PlannedProvider):
    key = "viettelpost"
    title = "Viettel Post"
    docs_url = "https://partner2.viettelpost.vn/document"
    credential_fields = (
        {"name": "token", "label": "Token đối tác", "secret": True, "required": True},
    )
    access_requirements = (
        "Cần tài khoản Partner do Viettel Post cấp (liên hệ kinh doanh Viettel Post để ký/mở tài khoản đối tác). "
        "Có môi trường Development (partnerdev.viettelpost.vn) để tự tạo tài khoản thử; Production là "
        "partner.viettelpost.vn. Xác thực bằng header Token; tạo đơn bằng createOrderNlp (địa chỉ dạng text) "
        "hoặc createOrder (ID địa chỉ chuẩn hóa); webhook cấu hình trong mục Cấu hình tài khoản."
    )


class JTExpressProvider(_PlannedProvider):
    key = "jt"
    title = "J&T Express"
    docs_url = "https://open.jtexpress.vn/apiDoc/"
    credential_fields = (
        {"name": "token", "label": "apiAccount", "secret": True, "required": True},
        {"name": "shop_ref", "label": "privateKey", "secret": True, "required": True},
    )
    access_requirements = (
        "Đăng ký tài khoản nhà phát triển tại open.jtexpress.vn, hoàn tất xác thực nhà phát triển để nhận "
        "apiAccount + privateKey trong console. API tạo đơn dành cho khách hàng đã ký hợp đồng với J&T "
        "(mã khách hàng CustomerCode do bưu cục/J&T cấp). Chữ ký: digest = base64(md5(bizContent + privateKey)), "
        "gửi dạng form UTF-8. Có môi trường thử riêng."
    )
