"""Vietnam-market fixtures served by `MockTikTokClient` in NANA_SHOP_MODE=mock.

Shapes follow the 2026 Partner Center response schemas (Get Authorized Shops, Get Order List/Detail,
Search Products, Get Conversations / Messages). Buyer fields are masked on purpose: since 2026-10-12
TikTok masks buyer name / phone / address for app categories that are not on the unmasked list.
"""

from __future__ import annotations

import copy
from typing import Any

MOCK_AUTH_CODE = "mock-auth-code"
MOCK_SHOP_ID = "7495540735365777507"
MOCK_CIPHER = "ROW_mockcipher_vn_0001"
MOCK_CONVERSATION_ID = "7100000000000000001"
MOCK_BUYER_IM_ID = "7200000000000000042"

MOCK_SHOP: dict[str, Any] = {
    "id": MOCK_SHOP_ID,
    "name": "Cửa hàng Mẹ & Bé Demo",
    "region": "VN",
    "seller_type": "LOCAL",
    "cipher": MOCK_CIPHER,
    "code": "VNLCBAABCDEF",
}

MOCK_GRANTED_SCOPES = [
    "seller.authorization.info",
    "seller.order.info",
    "seller.product.basic",
    "seller.customer_service",
]

P_BIM = "1729592969712200001"
P_SUA = "1729592969712200002"
P_KHAN = "1729592969712200003"
P_OLD = "1729592969712200004"


def _sku(sku_id: str, seller_sku: str, price: int, qty: int) -> dict[str, Any]:
    return {
        "id": sku_id,
        "seller_sku": seller_sku,
        "price": {"currency": "VND", "tax_exclusive_price": str(price), "sale_price": str(price)},
        "inventory": [{"warehouse_id": "7068517275539719942", "quantity": qty}],
    }


def products() -> list[dict[str, Any]]:
    return [
        {"id": P_BIM, "title": "Bỉm Quần Bobby Size L 50 miếng", "status": "ACTIVATE",
         "skus": [_sku("2729000000000000001", "BOBBY-L-50", 289_000, 120)]},
        {"id": P_SUA, "title": "Sữa Tắm Gội Cetaphil Baby 230ml", "status": "ACTIVATE",
         "skus": [_sku("2729000000000000002", "CETA-BABY-230", 159_000, 35)]},
        {"id": P_KHAN, "title": "Khăn Ướt Bobby 100 tờ", "status": "ACTIVATE",
         "skus": [_sku("2729000000000000003", "WIPE-100-PLAIN", 45_000, 0),
                  _sku("2729000000000000004", "WIPE-100-SCENT", 49_000, 0)]},
        {"id": P_OLD, "title": "Bình sữa cổ rộng 240ml (ngừng bán)", "status": "SELLER_DEACTIVATED",
         "skus": [_sku("2729000000000000005", "BOTTLE-240", 99_000, 10)]},
    ]


def _line(n: int, product_id: str, sku_id: str, name: str, sku_name: str, price: int, seller_sku: str,
          status: str) -> dict[str, Any]:
    return {
        "id": f"57700000000000{n:04d}", "sku_id": sku_id, "product_id": product_id, "product_name": name,
        "sku_name": sku_name, "sale_price": str(price), "original_price": str(price), "currency": "VND",
        "seller_sku": seller_sku, "display_status": status,
    }


def orders(now: int) -> list[dict[str, Any]]:
    bim = ("1729592969712200001", "2729000000000000001", "Bỉm Quần Bobby Size L 50 miếng", "Size L", 289_000,
           "BOBBY-L-50")
    sua = ("1729592969712200002", "2729000000000000002", "Sữa Tắm Gội Cetaphil Baby 230ml", "230ml", 159_000,
           "CETA-BABY-230")
    khan = ("1729592969712200003", "2729000000000000003", "Khăn Ướt Bobby 100 tờ", "Không mùi", 45_000,
            "WIPE-100-PLAIN")
    return [
        {
            "id": "576461413038785001", "status": "AWAITING_SHIPMENT", "user_id": "7021436810468230001",
            "create_time": now - 7200, "update_time": now - 3600, "payment_method_name": "Thanh toán khi nhận hàng",
            "is_cod": True, "shipping_type": "TIKTOK", "fulfillment_type": "FULFILLMENT_BY_SELLER",
            "buyer_message": "Giao giờ hành chính giúp mình nhé",
            "payment": {"currency": "VND", "sub_total": "737000", "shipping_fee": "0", "total_amount": "737000"},
            "recipient_address": {
                "name": "Nguyễn V*** A", "phone_number": "(+84)90****567",
                "full_address": "*** Lê Văn Sỹ, Phường 14, Quận 3, Hồ Chí Minh", "region_code": "VN",
                "postal_code": "700000",
            },
            "line_items": [_line(1, *bim, "AWAITING_SHIPMENT"), _line(2, *bim, "AWAITING_SHIPMENT"),
                           _line(3, *sua, "AWAITING_SHIPMENT")],
        },
        {
            "id": "576461413038785002", "status": "COMPLETED", "user_id": "7021436810468230002",
            "create_time": now - 86_400 * 3, "update_time": now - 86_400, "is_cod": False,
            "shipping_type": "TIKTOK", "fulfillment_type": "FULFILLMENT_BY_SELLER",
            "payment": {"currency": "VND", "sub_total": "159000", "shipping_fee": "15000", "total_amount": "174000"},
            "recipient_address": {
                "name": "Trần T*** B", "phone_number": "(+84)98****321",
                "full_address": "*** Nguyễn Huệ, Phường Bến Nghé, Quận 1, Hồ Chí Minh", "region_code": "VN",
            },
            "line_items": [_line(4, *sua, "COMPLETED")],
        },
        {
            "id": "576461413038785003", "status": "UNPAID", "user_id": "7021436810468230003",
            "create_time": now - 600, "update_time": now - 600, "is_cod": False, "shipping_type": "TIKTOK",
            "payment": {"currency": "VND", "sub_total": "45000", "shipping_fee": "15000", "total_amount": "60000"},
            "line_items": [_line(5, *khan, "UNPAID")],
        },
    ]


def conversations() -> list[dict[str, Any]]:
    return [{
        "id": MOCK_CONVERSATION_ID, "participant_count": 2, "can_send_message": True, "unread_count": 1,
        "create_time": 1_700_000_000,
        "participants": [
            {"im_user_id": MOCK_BUYER_IM_ID, "user_id": "7021436810468230001", "role": "BUYER",
             "nickname": "Linh Nguyen", "avatar": ""},
            {"im_user_id": "7200000000000000001", "user_id": MOCK_SHOP_ID, "role": "SHOP",
             "nickname": MOCK_SHOP["name"], "avatar": ""},
        ],
        "latest_message": None,
    }]


def initial_messages() -> dict[str, list[dict[str, Any]]]:
    return {MOCK_CONVERSATION_ID: []}


def copy_of(obj: Any) -> Any:
    return copy.deepcopy(obj)
