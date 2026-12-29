"""Shop-owned payout bank for customer order VietQR. Never uses NARNA platform top-up accounts."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

from sqlalchemy.orm import Session

from .care import settings as care_settings
from .models import ShopOrder
from .orders import compute_total, order_dict
from .textutil import extract_amounts, format_vnd

# BIN / short Napas bank codes accepted by img.vietqr.io
_BANK_ID = re.compile(r"^\d{6,8}$")
_ACCOUNT = re.compile(r"^\d{6,20}$")
ACTIVE_PAYMENT_STATUSES = frozenset({"new", "confirmed", "shipping"})


def empty_payout() -> dict[str, str]:
    return {"bank_id": "", "account_no": "", "account_name": ""}


def normalize_payout(raw: dict[str, Any] | None) -> dict[str, str]:
    src = raw or {}
    bank_id = re.sub(r"\D", "", str(src.get("bank_id") or ""))
    account_no = re.sub(r"\D", "", str(src.get("account_no") or ""))
    account_name = " ".join(str(src.get("account_name") or "").split())[:120]
    return {"bank_id": bank_id, "account_no": account_no, "account_name": account_name}


def payout_configured(p: dict[str, str]) -> bool:
    return bool(_BANK_ID.match(p.get("bank_id") or "") and _ACCOUNT.match(p.get("account_no") or ""))


def load_payout(db: Session, shop_id: int) -> dict[str, str]:
    return normalize_payout(care_settings.load(db, shop_id).get("payout"))


def shop_vietqr_url(payout: dict[str, str], amount: int, ref_code: str) -> str:
    """Build a VietQR image URL for the shop's own account. Raises ValueError if incomplete."""
    p = normalize_payout(payout)
    if not payout_configured(p):
        raise ValueError("shop_payout_not_configured")
    if amount <= 0:
        raise ValueError("invalid_amount")
    ref = (ref_code or "").strip()[:25] or "DH"
    url = (
        f"https://img.vietqr.io/image/{p['bank_id']}-{p['account_no']}-compact2.png"
        f"?amount={int(amount)}&addInfo={quote(ref)}"
    )
    if p.get("account_name"):
        url += f"&accountName={quote(p['account_name'])}"
    return url


def shipping_fee_state(knowledge: dict[str, Any]) -> tuple[bool, int | None, str]:
    """(known, fee_or_none, note). Fee amounts come only from shipping_policy text."""
    policy = (knowledge.get("shipping_policy") or "").strip()
    if not policy:
        return False, None, "chưa gồm phí ship (shop chưa có chính sách vận chuyển)"
    amounts = extract_amounts(policy)
    if len(amounts) == 1:
        fee = next(iter(amounts))
        return True, fee, f"đã gồm phí ship {format_vnd(fee)} theo chính sách"
    if not amounts:
        # Policy exists but no numeric fee — treat as known text, amount excludes ship
        return True, None, f"chưa gồm phí ship — chính sách: {policy}"
    # Ambiguous multiple numbers: exclude from QR amount, disclose
    return True, None, f"chưa gồm phí ship — chính sách: {policy}"


def order_payment_eligibility(
    order: ShopOrder, knowledge: dict[str, Any],
) -> tuple[bool, str, int, str]:
    """(ok, reason, amount, shipping_note). Amount is always computed server-side from line prices."""
    if order.status not in ACTIVE_PAYMENT_STATUSES:
        return False, f"Đơn #{order.id} không còn mở để thanh toán (trạng thái: {order.status})", 0, ""
    items = order_dict(order)["items"]
    if not items:
        return False, "Đơn chưa có sản phẩm", 0, ""
    if any(not i.get("unit_price") for i in items):
        return False, "Còn dòng hàng chưa có giá từ danh mục — nhân viên sẽ báo tổng và cách thanh toán", 0, ""
    subtotal = compute_total(items)
    discount = int(order.discount_amount or 0)
    ship_known, ship_fee, ship_note = shipping_fee_state(knowledge)
    if not ship_known:
        # No shipping policy at all — still allow product-only QR with explicit exclusion wording
        amount = max(subtotal - discount, 0)
        note = "chưa gồm phí ship"
        if amount <= 0:
            return False, "Tổng đơn chưa có số tiền hợp lệ", 0, note
        return True, "", amount, note
    amount = max(subtotal - discount, 0)
    if ship_fee is not None:
        amount += ship_fee
    if amount <= 0:
        return False, "Tổng đơn chưa có số tiền hợp lệ", 0, ship_note
    return True, "", amount, ship_note
