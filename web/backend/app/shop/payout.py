"""Shop-owned payout bank for customer order VietQR. Never uses NARNA platform top-up accounts."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

from sqlalchemy.orm import Session

from .care import settings as care_settings
from .crm.models import CrmOrderExt
from .crm.records import build_order_rec
from .models import ShopOrder
from .orders import order_dict
from .textutil import format_vnd

# BIN / short Napas bank codes accepted by img.vietqr.io — must already be digits (no stripping).
_BANK_ID = re.compile(r"^\d{6,8}$")
_ACCOUNT = re.compile(r"^\d{6,20}$")
ACTIVE_PAYMENT_STATUSES = frozenset({"new", "confirmed", "shipping"})


def empty_payout() -> dict[str, Any]:
    return {
        "bank_id": "", "account_no": "", "account_name": "",
        "shipping_fee": None, "free_ship_over": None,
    }


class PayoutValidationError(ValueError):
    pass


def normalize_payout(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Normalize without inventing digits. Non-digit bank/account values are kept as-is and fail validation."""
    src = raw or {}
    bank_id = str(src.get("bank_id") or "").strip()
    account_no = str(src.get("account_no") or "").strip()
    account_name = " ".join(str(src.get("account_name") or "").split())[:120]
    try:
        fee = _opt_int(src.get("shipping_fee"))
        free_over = _opt_int(src.get("free_ship_over"))
    except PayoutValidationError:
        fee, free_over = None, None
    return {
        "bank_id": bank_id, "account_no": account_no, "account_name": account_name,
        "shipping_fee": fee, "free_ship_over": free_over,
    }


def _opt_int(v: Any) -> int | None:
    if v is None or v == "":
        return None
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise PayoutValidationError("Phí ship / miễn ship phải là số nguyên") from None
    if n < 0 or n > 100_000_000:
        raise PayoutValidationError("Phí ship / miễn ship không hợp lệ")
    return n


def payout_configured(p: dict[str, Any]) -> bool:
    return bool(_BANK_ID.fullmatch(p.get("bank_id") or "") and _ACCOUNT.fullmatch(p.get("account_no") or ""))


def validate_payout(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Strict: bank_id and account_no must be digits only (no stripping of letters/spaces)."""
    p = normalize_payout(raw)
    if not any((p["bank_id"], p["account_no"], p["account_name"], p["shipping_fee"] is not None, p["free_ship_over"] is not None)):
        return empty_payout()
    if p["bank_id"] and not _BANK_ID.fullmatch(p["bank_id"]):
        raise PayoutValidationError("Mã ngân hàng (BIN) phải gồm 6–8 chữ số, không khoảng trắng hay chữ")
    if p["account_no"] and not _ACCOUNT.fullmatch(p["account_no"]):
        raise PayoutValidationError("Số tài khoản phải gồm 6–20 chữ số, không khoảng trắng hay dấu")
    if (p["bank_id"] or p["account_no"]) and not payout_configured(p):
        raise PayoutValidationError("Cần đủ mã ngân hàng (BIN) và số tài khoản hợp lệ")
    return p


def load_payout(db: Session, shop_id: int) -> dict[str, Any]:
    return normalize_payout(care_settings.load(db, shop_id).get("payout"))


def shop_vietqr_url(payout: dict[str, Any], amount: int, ref_code: str) -> str:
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


def shipping_note(payout: dict[str, Any], order_total: int) -> str:
    """Wording only from owner-set numeric fields — never parse free-text shipping_policy."""
    fee = payout.get("shipping_fee")
    free_over = payout.get("free_ship_over")
    if fee is None:
        return "chưa gồm phí ship"
    if free_over is not None and order_total >= free_over:
        return f"đơn từ {format_vnd(free_over)} được miễn ship"
    if fee == 0:
        return "đã gồm miễn ship"
    return f"phí ship {format_vnd(fee)} (theo cài đặt shop — đã nằm trong tổng đơn nếu shop đã cộng)"


def order_payment_eligibility(
    db: Session, order: ShopOrder, payout: dict[str, Any] | None = None,
) -> tuple[bool, str, int, str]:
    """(ok, reason, amount, shipping_note).

    QR amount equals the order record total (or remaining balance if partially paid).
    Never invents a shipping fee from free text.
    """
    if order.status not in ACTIVE_PAYMENT_STATUSES:
        return False, f"Đơn #{order.id} không còn mở để thanh toán (trạng thái: {order.status})", 0, ""
    items = order_dict(order)["items"]
    if not items:
        return False, "Đơn chưa có sản phẩm", 0, ""
    if any(not i.get("unit_price") for i in items):
        return False, "Còn dòng hàng chưa có giá từ danh mục — nhân viên sẽ báo tổng và cách thanh toán", 0, ""

    ext = db.query(CrmOrderExt).filter(CrmOrderExt.order_id == order.id).first()
    rec = build_order_rec(order, ext, None)
    if rec.payment_status == "paid":
        return False, f"Đơn #{order.id} đã thanh toán rồi", 0, ""
    if rec.payment_status == "refunded":
        return False, f"Đơn #{order.id} đã hoàn tiền", 0, ""

    total = int(order.total_amount or 0)
    if total <= 0:
        return False, "Tổng đơn chưa có số tiền hợp lệ", 0, ""

    if rec.payment_status == "partial":
        remaining = rec.outstanding
        if remaining <= 0:
            return False, f"Đơn #{order.id} không còn số tiền phải thu", 0, ""
        note = shipping_note(payout or {}, total)
        return True, "", remaining, note + f"; còn lại {format_vnd(remaining)} sau khi đã thanh toán một phần"

    # unpaid / cod / unknown → charge the stored order total exactly
    note = shipping_note(payout or {}, total)
    return True, "", total, note
