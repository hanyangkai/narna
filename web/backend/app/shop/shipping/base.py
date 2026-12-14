"""Provider-neutral shipping types and the `ShippingProvider` interface.

Every carrier adapter (GHN, GHTK, later Viettel Post / J&T) maps onto these types, so the service layer,
router, webhook handling and web UI never branch on the carrier.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from ..http import Transport

# Normalized shipment status shared by every carrier.
CREATED = "created"  # waybill exists, waiting for pickup
PICKING = "picking"  # courier is on the way to pick up
PICKED = "picked"  # picked up from the shop
IN_TRANSIT = "in_transit"  # in carrier network (sorting / transporting / storing)
DELIVERING = "delivering"  # out for delivery
DELIVERED = "delivered"
DELIVERY_FAILED = "delivery_failed"
PICKUP_FAILED = "pickup_failed"
RETURNING = "returning"
RETURNED = "returned"
CANCELED = "canceled"
EXCEPTION = "exception"  # lost / damaged / needs manual handling
FAILED = "failed"  # NaNa-side: the carrier rejected waybill creation

STATUS_LABELS: dict[str, str] = {
    CREATED: "Chờ lấy hàng",
    PICKING: "Đang lấy hàng",
    PICKED: "Đã lấy hàng",
    IN_TRANSIT: "Đang vận chuyển",
    DELIVERING: "Đang giao hàng",
    DELIVERED: "Đã giao",
    DELIVERY_FAILED: "Giao thất bại",
    PICKUP_FAILED: "Lấy hàng thất bại",
    RETURNING: "Đang hoàn hàng",
    RETURNED: "Đã hoàn hàng",
    CANCELED: "Đã hủy vận đơn",
    EXCEPTION: "Sự cố vận chuyển",
    FAILED: "Tạo vận đơn lỗi",
}
TERMINAL = frozenset({DELIVERED, RETURNED, CANCELED, FAILED})
ACTIVE = frozenset(STATUS_LABELS) - TERMINAL
# statuses in which the carrier still accepts a cancel call
CANCELLABLE = frozenset({CREATED, PICKING})


class ProviderError(RuntimeError):
    """The carrier rejected or could not process a request."""

    def __init__(self, message: str, code: str = "provider_error", status: int = 502):
        super().__init__(message)
        self.code = code
        self.status = status


class ProviderNotAvailable(ProviderError):
    def __init__(self, message: str):
        super().__init__(message, code="provider_not_available", status=501)


class NotSupported(ProviderError):
    def __init__(self, message: str):
        super().__init__(message, code="not_supported", status=501)


@dataclass
class Credentials:
    token: str
    shop_ref: str = ""  # GHN: ShopId · GHTK: partner code (X-Client-Source)
    sandbox: bool = False


@dataclass
class Unit:
    """Province or ward from provider master data."""

    id: int | None
    name: str
    aliases: tuple[str, ...] = ()
    parent_id: int | None = None


@dataclass
class Party:
    name: str
    phone: str
    street: str  # house number + street (no ward / province)
    province: str
    ward: str
    district: str = ""
    province_id: int | None = None
    ward_id: int | None = None

    def full_address(self) -> str:
        return ", ".join(p for p in (self.street, self.ward, self.district, self.province) if p)


@dataclass
class Parcel:
    weight_g: int
    length_cm: int = 20
    width_cm: int = 15
    height_cm: int = 10
    items: list[dict[str, Any]] = field(default_factory=list)  # {name, qty, unit_price, weight_g}


@dataclass
class ShipmentRequest:
    client_code: str
    to: Party
    parcel: Parcel
    cod_amount: int = 0
    insurance_value: int = 0
    payer: str = "buyer"  # who pays the shipping fee: "shop" | "buyer"
    note: str = ""
    required_note: str = "CHOXEMHANGKHONGTHU"  # GHN only
    transport: str = "road"  # GHTK only: road | fly
    pickup: dict[str, Any] = field(default_factory=dict)


@dataclass
class Quote:
    provider: str
    total_fee: int
    service_fee: int = 0
    insurance_fee: int = 0
    cod_fee: int = 0
    deliverable: bool = True
    expected_delivery: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider, "total_fee": self.total_fee, "service_fee": self.service_fee,
            "insurance_fee": self.insurance_fee, "cod_fee": self.cod_fee, "deliverable": self.deliverable,
            "expected_delivery": self.expected_delivery,
        }


@dataclass
class Created:
    tracking_code: str
    status: str = CREATED
    raw_status: str = ""
    fee: int = 0
    expected_delivery: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class TrackingUpdate:
    """One status/fee/cod change reported by a carrier (webhook or poll)."""

    tracking_code: str
    client_code: str = ""
    event_type: str = "status"  # status | fee | cod | other
    status: str | None = None  # normalized; None = informational only
    raw_status: str = ""
    reason: str = ""
    event_time: datetime | None = None
    fee: int | None = None
    cod_amount: int | None = None
    raw: dict[str, Any] = field(default_factory=dict)


class ShippingProvider(ABC):
    key: str = ""
    title: str = ""
    implemented: bool = True
    supports_master_data: bool = False
    credential_fields: tuple[dict[str, Any], ...] = ()
    access_requirements: str = ""
    docs_url: str = ""

    def __init__(self, creds: Credentials, transport: Transport):
        self.creds = creds
        self.transport = transport

    @classmethod
    def describe(cls) -> dict[str, Any]:
        return {
            "key": cls.key, "title": cls.title, "implemented": cls.implemented,
            "supports_master_data": cls.supports_master_data,
            "credential_fields": [dict(f) for f in cls.credential_fields],
            "access_requirements": cls.access_requirements, "docs_url": cls.docs_url,
        }

    # ---- connection ----------------------------------------------------------
    @abstractmethod
    def check_connection(self) -> dict[str, Any]:
        """Read-only call proving the credentials work. Returns provider info (shop name, pickup points...)."""

    # ---- master data (optional) ---------------------------------------------------
    def list_provinces(self) -> list[Unit]:
        raise NotSupported(f"{self.title} không có API danh mục tỉnh/phường")

    def list_wards(self, province_id: int) -> list[Unit]:
        raise NotSupported(f"{self.title} không có API danh mục tỉnh/phường")

    def list_pickup_points(self) -> list[dict[str, Any]]:
        raise NotSupported(f"{self.title} không có API danh sách kho lấy hàng")

    # ---- shipping ------------------------------------------------------------------
    @abstractmethod
    def quote(self, req: ShipmentRequest) -> Quote: ...

    @abstractmethod
    def create(self, req: ShipmentRequest) -> Created: ...

    @abstractmethod
    def cancel(self, tracking_code: str, client_code: str = "") -> None: ...

    @abstractmethod
    def track(self, tracking_code: str, client_code: str = "") -> TrackingUpdate: ...

    @abstractmethod
    def parse_webhook(self, payload: dict[str, Any]) -> TrackingUpdate | None:
        """Map a carrier callback body to a `TrackingUpdate`; None when it carries nothing we handle."""


def clip(s: str, n: int) -> str:
    return (s or "")[:n]
