"""CSV exports (UTF-8 with BOM so Excel opens Vietnamese text correctly)."""

from __future__ import annotations

import csv
import io
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from ..models import ShopOrder
from . import metrics as m
from .customers import list_customers, load_ctx
from .records import to_local

_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(v: Any) -> Any:
    """Neutralise spreadsheet formula injection from customer-controlled text."""
    if isinstance(v, str) and v.startswith(_FORMULA):
        return "'" + v
    return v


def _csv(header: list[str], rows: list[list[Any]]) -> str:
    buf = io.StringIO()
    buf.write("\ufeff")
    w = csv.writer(buf)
    w.writerow(header)
    for r in rows:
        w.writerow([safe_cell(c) for c in r])
    return buf.getvalue()


def customers_csv(db: Session, shop_id: int, **filters: Any) -> str:
    data = list_customers(db, shop_id, limit=10**6, **filters)
    rows = [[c["id"], c["display_name"], c["phone"], "|".join(c["channels"]), "|".join(c["tags"]),
             "|".join(c["segments"]), c["orders"], c["ltv"], c["avg_order_value"], c["collected"], c["outstanding"],
             c["first_seen_at"] or "", c["last_activity_at"] or "", c["last_order_at"] or ""]
            for c in data["customers"]]
    return _csv(["id", "ten", "so_dien_thoai", "kenh", "the", "phan_khuc", "so_don", "tong_chi_tieu_ltv",
                 "gia_tri_don_tb", "da_thu", "con_no", "xuat_hien_lan_dau", "hoat_dong_gan_nhat", "don_gan_nhat"], rows)


def orders_csv(db: Session, shop_id: int, start: date | None = None, end: date | None = None) -> str:
    ctx = load_ctx(db, shop_id)
    raw = {o.id: o for o in db.query(ShopOrder).filter(ShopOrder.shop_id == shop_id)}
    rows: list[list[Any]] = []
    for o in sorted(ctx.orders, key=lambda o: o.id):
        if start and end and not m.in_range(o.created_at, start, end):
            continue
        r = raw.get(o.id)
        cust = ctx.customers.get(o.customer_id) if o.customer_id else None
        items = "; ".join(f"{i.get('qty') or 1}x {i.get('name')}" for i in o.items)
        rows.append([o.id, o.created_at.isoformat(), to_local(o.created_at).date().isoformat(), o.channel, o.status,
                     o.customer_id or "", (cust.display_name if cust else "") or o.name, o.phone,
                     r.address if r else "", items, o.total, o.payment_status, o.payment_method, o.paid_amount,
                     o.shipping_status, o.carrier, o.tracking_code, r.notes if r else ""])
    return _csv(["id", "created_at", "ngay_vn", "kenh", "trang_thai", "ma_khach", "ten_khach", "so_dien_thoai",
                 "dia_chi", "san_pham", "tong_tien", "thanh_toan", "phuong_thuc", "da_thu", "van_chuyen",
                 "don_vi_van_chuyen", "ma_van_don", "ghi_chu"], rows)
