"""Shipping orchestration: connections, address resolution, quote, waybill lifecycle, tracking, Messenger drafts.

Everything here is carrier-neutral; carriers plug in through `registry.build_provider`.
"""

from __future__ import annotations

import hashlib
import json
import logging
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from .. import config, security
from ..models import Shop, ShopConversation, ShopOrder, ShopPage
from ..orders import clean_phone
from ..plans import aware
from ..services.facebook.graph import GraphError, get_graph
from ..textutil import format_vnd
from .address import Resolution, resolve_address
from .base import (
    ACTIVE, CANCELED, CANCELLABLE, CREATED, DELIVERED, DELIVERING, DELIVERY_FAILED, FAILED, PICKED, RETURNED,
    STATUS_LABELS, TERMINAL, Credentials, Parcel, Party, ProviderError, ShipmentRequest, ShippingProvider,
    TrackingUpdate, Unit,
)
from .models import ShopShipment, ShopShipmentEvent, ShopShippingConnection
from .registry import PROVIDERS, build_provider

logger = logging.getLogger("nana-shop")

NOTIFY_STATUSES = frozenset({CREATED, PICKED, DELIVERING, DELIVERED, DELIVERY_FAILED, RETURNED})
MASTER_TTL_S = 6 * 3600
WINDOW = timedelta(hours=24)


class ShippingError(Exception):
    def __init__(self, message: str, code: str = "shipping_error", status: int = 400, extra: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.status = status
        self.extra = extra or {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


# --------------------------------------------------------------------------- settings
DEFAULT_SETTINGS: dict[str, Any] = {
    "pickup": {},
    "default_item_weight_g": 300,
    "dimensions": {"length": 20, "width": 15, "height": 10},
    "payer": "buyer",
    "required_note": "CHOXEMHANGKHONGTHU",
    "transport": "road",
    "insure": True,
    "auto_notify": False,
}
_PICKUP_KEYS = ("name", "phone", "address", "province", "ward", "district", "address_id")


def _clamp(v: Any, lo: int, hi: int, default: int) -> int:
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def clean_settings(raw: dict[str, Any] | None, current: dict[str, Any] | None = None) -> dict[str, Any]:
    out = {**DEFAULT_SETTINGS, **(current or {})}
    raw = raw or {}
    if "pickup" in raw:
        pk = raw.get("pickup") or {}
        out["pickup"] = {k: str(pk.get(k) or "").strip()[:255] for k in _PICKUP_KEYS if str(pk.get(k) or "").strip()}
        if out["pickup"].get("phone"):
            out["pickup"]["phone"] = clean_phone(out["pickup"]["phone"])
    if "default_item_weight_g" in raw:
        out["default_item_weight_g"] = _clamp(raw["default_item_weight_g"], 1, 50_000, 300)
    if "dimensions" in raw:
        d = raw.get("dimensions") or {}
        out["dimensions"] = {k: _clamp(d.get(k), 1, 200, DEFAULT_SETTINGS["dimensions"][k])
                             for k in ("length", "width", "height")}
    if "payer" in raw:
        if raw["payer"] not in ("shop", "buyer"):
            raise ShippingError("payer phải là shop hoặc buyer", "bad_settings", 422)
        out["payer"] = raw["payer"]
    if "required_note" in raw:
        if raw["required_note"] not in ("KHONGCHOXEMHANG", "CHOXEMHANGKHONGTHU", "CHOTHUHANG"):
            raise ShippingError("required_note không hợp lệ", "bad_settings", 422)
        out["required_note"] = raw["required_note"]
    if "transport" in raw:
        if raw["transport"] not in ("road", "fly"):
            raise ShippingError("transport phải là road hoặc fly", "bad_settings", 422)
        out["transport"] = raw["transport"]
    for k in ("insure", "auto_notify"):
        if k in raw:
            out[k] = bool(raw[k])
    return out


def load_settings(conn: ShopShippingConnection) -> dict[str, Any]:
    try:
        cur = json.loads(conn.settings_json or "{}")
    except json.JSONDecodeError:
        cur = {}
    return {**DEFAULT_SETTINGS, **(cur if isinstance(cur, dict) else {})}


# --------------------------------------------------------------------------- connections
def api_base_url() -> str:
    return config.env("NANA_SHOP_API_URL", "https://api.narna.org").rstrip("/")


def load_credentials(conn: ShopShippingConnection) -> Credentials:
    try:
        d = json.loads(security.decrypt(conn.credentials_enc) or "{}")
    except json.JSONDecodeError:
        d = {}
    return Credentials(token=str(d.get("token", "")), shop_ref=str(d.get("shop_ref", "")), sandbox=bool(conn.sandbox))


def provider_for(conn: ShopShippingConnection) -> ShippingProvider:
    return build_provider(conn.provider, load_credentials(conn))


def webhook_secret(conn: ShopShippingConnection) -> str:
    return security.decrypt(conn.webhook_secret_enc)


def webhook_url(conn: ShopShippingConnection) -> str:
    return f"{api_base_url()}/v1/shop/shipping/webhooks/{conn.provider}/{conn.id}?hash={webhook_secret(conn)}"


def connection_dict(conn: ShopShippingConnection) -> dict[str, Any]:
    cls = PROVIDERS[conn.provider]
    return {
        "id": conn.id, "provider": conn.provider, "title": cls.title, "status": conn.status,
        "token_masked": security.mask("x" * 8 + conn.token_last4) if conn.token_last4 else "",
        "token_last4": conn.token_last4, "shop_ref": conn.shop_ref, "sandbox": conn.sandbox,
        "settings": load_settings(conn), "last_error": conn.last_error, "last_checked_at": _iso(conn.last_checked_at),
        "webhook_url": webhook_url(conn),
    }


def list_connections(db: Session, shop: Shop) -> list[ShopShippingConnection]:
    return db.query(ShopShippingConnection).filter(ShopShippingConnection.shop_id == shop.id).order_by(
        ShopShippingConnection.id).all()


def get_connection(db: Session, shop: Shop, provider: str) -> ShopShippingConnection:
    conn = db.query(ShopShippingConnection).filter(
        ShopShippingConnection.shop_id == shop.id, ShopShippingConnection.provider == provider).first()
    if conn is None:
        raise ShippingError("Chưa kết nối nhà vận chuyển này", "no_connection", 409)
    return conn


def pick_connection(db: Session, shop: Shop, provider: str | None) -> ShopShippingConnection:
    if provider:
        return get_connection(db, shop, provider)
    conns = [c for c in list_connections(db, shop) if c.status == "connected"]
    if not conns:
        raise ShippingError("Shop chưa kết nối nhà vận chuyển nào (Vận chuyển → Kết nối)", "no_connection", 409)
    if len(conns) > 1:
        raise ShippingError("Shop đã kết nối nhiều nhà vận chuyển, hãy chọn một", "provider_required", 422,
                            {"providers": [c.provider for c in conns]})
    return conns[0]


def connect(db: Session, shop: Shop, provider: str, token: str, shop_ref: str = "", sandbox: bool = False,
            settings: dict[str, Any] | None = None) -> ShopShippingConnection:
    cls = PROVIDERS.get(provider)
    if cls is None:
        raise ShippingError("Nhà vận chuyển không hợp lệ", "unknown_provider", 404)
    if not cls.implemented:
        raise ProviderError(f"{cls.title} chưa được hỗ trợ trong phiên bản này", "provider_not_available", 501)
    conn = db.query(ShopShippingConnection).filter(
        ShopShippingConnection.shop_id == shop.id, ShopShippingConnection.provider == provider).first()
    if conn is not None:
        old = load_credentials(conn)
        token = token.strip() or old.token
        shop_ref = shop_ref.strip() or old.shop_ref
    token, shop_ref = token.strip(), shop_ref.strip()
    if not token:
        raise ShippingError("Thiếu API token", "token_required", 422)
    probe = build_provider(provider, Credentials(token=token, shop_ref=shop_ref, sandbox=sandbox))
    if provider == "ghtk" and not shop_ref:
        raise ShippingError("GHTK cần Mã đối tác (X-Client-Source)", "shop_ref_required", 422)
    info = probe.check_connection()  # raises ProviderError("auth_failed"...) on bad credentials
    if provider == "ghn":
        shops = info.get("shops") or []
        if not shop_ref:
            if len(shops) != 1:
                raise ShippingError("Tài khoản GHN có nhiều shop, hãy nhập ShopId", "shop_ref_required", 422,
                                    {"shops": shops})
            shop_ref = str(shops[0]["id"])
        elif info.get("shop") is None:
            raise ShippingError("ShopId không thuộc tài khoản GHN này", "shop_not_found", 422, {"shops": shops})
    secret_ref = next((f for f in cls.credential_fields if f["name"] == "shop_ref"), {}).get("secret", False)
    if conn is None:
        conn = ShopShippingConnection(shop_id=shop.id, provider=provider)
        db.add(conn)
    conn.credentials_enc = security.encrypt(json.dumps({"token": token, "shop_ref": shop_ref}))
    conn.token_last4 = token[-4:]
    conn.shop_ref = "" if secret_ref else shop_ref
    conn.sandbox = sandbox
    conn.settings_json = json.dumps(clean_settings(settings, load_settings(conn) if conn.id else None),
                                    ensure_ascii=False)
    if not conn.webhook_secret_enc:
        conn.webhook_secret_enc = security.encrypt(secrets.token_urlsafe(24))
    conn.status, conn.last_error, conn.last_checked_at = "connected", "", _now()
    db.commit()
    db.refresh(conn)
    return conn


def update_settings(db: Session, conn: ShopShippingConnection, settings: dict[str, Any]) -> ShopShippingConnection:
    conn.settings_json = json.dumps(clean_settings(settings, load_settings(conn)), ensure_ascii=False)
    db.commit()
    return conn


def test_connection(db: Session, conn: ShopShippingConnection) -> dict[str, Any]:
    try:
        info = provider_for(conn).check_connection()
    except ProviderError as e:
        conn.status, conn.last_error, conn.last_checked_at = "error", str(e), _now()
        db.commit()
        raise
    conn.status, conn.last_error, conn.last_checked_at = "connected", "", _now()
    db.commit()
    return info


def rotate_webhook_secret(db: Session, conn: ShopShippingConnection) -> str:
    conn.webhook_secret_enc = security.encrypt(secrets.token_urlsafe(24))
    db.commit()
    return webhook_url(conn)


def disconnect(db: Session, conn: ShopShippingConnection) -> None:
    db.delete(conn)
    db.commit()


# --------------------------------------------------------------------------- master data (cached)
_MASTER: dict[tuple, tuple[float, Any]] = {}


def clear_master_cache() -> None:
    _MASTER.clear()


def _cached(key: tuple, loader):
    hit = _MASTER.get(key)
    if hit and time.monotonic() - hit[0] < MASTER_TTL_S:
        return hit[1]
    val = loader()
    _MASTER[key] = (time.monotonic(), val)
    return val


def _mkey(conn: ShopShippingConnection, *parts: Any) -> tuple:
    return (config.shop_mode(), conn.provider, conn.id, conn.sandbox, *parts)


def master_provinces(conn: ShopShippingConnection) -> list[Unit]:
    prov = provider_for(conn)
    return _cached(_mkey(conn, "p"), prov.list_provinces)


def master_wards(conn: ShopShippingConnection, province_id: int) -> list[Unit]:
    prov = provider_for(conn)
    return _cached(_mkey(conn, "w", province_id), lambda: prov.list_wards(province_id))


def resolve(conn: ShopShippingConnection, text: str, overrides: dict[str, Any] | None = None) -> Resolution:
    prov = provider_for(conn)
    if prov.supports_master_data:
        return resolve_address(text, master_provinces(conn), lambda pid: master_wards(conn, pid), overrides)
    return resolve_address(text, None, None, overrides)


# --------------------------------------------------------------------------- orders -> requests
def _shipments_of(db: Session, order: ShopOrder) -> list[ShopShipment]:
    return db.query(ShopShipment).filter(ShopShipment.order_id == order.id).order_by(ShopShipment.id).all()


def active_shipment(db: Session, order: ShopOrder) -> ShopShipment | None:
    return next((s for s in reversed(_shipments_of(db, order)) if s.status in ACTIVE), None)


def _validate_order(order: ShopOrder) -> list[dict[str, Any]]:
    problems = []
    if not order.customer_name.strip():
        problems.append("họ tên người nhận")
    phone = clean_phone(order.phone or "")
    if not (phone.startswith("0") and len(phone) in (10, 11)):
        problems.append("số điện thoại hợp lệ")
    if not (order.address or "").strip():
        problems.append("địa chỉ nhận hàng")
    items = json.loads(order.items_json or "[]")
    if not items:
        problems.append("sản phẩm")
    if problems:
        raise ShippingError("Đơn còn thiếu: " + ", ".join(problems), "order_incomplete", 422, {"missing": problems})
    return items


def build_request(order: ShopOrder, conn: ShopShippingConnection, res: Resolution, options: dict[str, Any],
                  attempt: int) -> ShipmentRequest:
    items = _validate_order(order)
    st = load_settings(conn)
    unit_w = int(st["default_item_weight_g"])
    parcel_items = [{"name": i.get("name", ""), "qty": max(int(i.get("qty") or 1), 1),
                     "unit_price": int(i.get("unit_price") or 0), "weight_g": unit_w} for i in items]
    weight = options.get("weight_g") or sum(i["qty"] * unit_w for i in parcel_items)
    d = st["dimensions"]
    cod = options.get("cod_amount")
    cod = int(order.total_amount if cod is None else cod)
    if cod < 0:
        raise ShippingError("Số tiền COD không hợp lệ", "bad_cod", 422)
    insurance = int(order.total_amount) if st.get("insure") else 0
    to = Party(
        name=order.customer_name.strip(), phone=clean_phone(order.phone), street=res.street,
        province=(res.province or {}).get("name", ""), ward=(res.ward or {}).get("name", ""),
        province_id=(res.province or {}).get("id"), ward_id=(res.ward or {}).get("id"),
    )
    return ShipmentRequest(
        client_code=f"NANA-{order.shop_id}-{order.id}-{attempt}", to=to,
        parcel=Parcel(weight_g=int(weight), length_cm=d["length"], width_cm=d["width"], height_cm=d["height"],
                      items=parcel_items),
        cod_amount=cod, insurance_value=insurance, payer=options.get("payer") or st["payer"],
        note=str(options.get("note") if options.get("note") is not None else order.notes or "")[:255],
        required_note=st["required_note"], transport=st["transport"], pickup=st.get("pickup") or {},
    )


def _prepare(db: Session, shop: Shop, order: ShopOrder, provider: str | None, options: dict[str, Any]):
    conn = pick_connection(db, shop, provider)
    res = resolve(conn, order.address or "", options.get("address"))
    if res.status != "resolved":
        raise ShippingError("Chưa chuẩn hóa được địa chỉ nhận hàng, hãy chọn tỉnh/phường rồi thử lại",
                            "address_unresolved", 422, {"resolution": res.as_dict()})
    attempt = len(_shipments_of(db, order)) + 1
    return conn, res, build_request(order, conn, res, options, attempt)


def quote(db: Session, shop: Shop, order: ShopOrder, provider: str | None, options: dict[str, Any]) -> dict[str, Any]:
    if provider:
        conns = [get_connection(db, shop, provider)]
    else:
        conns = [c for c in list_connections(db, shop) if c.status == "connected"]
        if not conns:
            raise ShippingError("Shop chưa kết nối nhà vận chuyển nào", "no_connection", 409)
    quotes: list[dict[str, Any]] = []
    resolution: dict[str, Any] | None = None
    for conn in conns:
        try:
            _, res, req = _prepare(db, shop, order, conn.provider, options)
            resolution = res.as_dict()
            q = provider_for(conn).quote(req)
            quotes.append({**q.as_dict(), "title": PROVIDERS[conn.provider].title, "cod_amount": req.cod_amount,
                           "weight_g": req.parcel.weight_g})
        except (ProviderError, ShippingError) as e:
            quotes.append({"provider": conn.provider, "title": PROVIDERS[conn.provider].title, "error": str(e),
                           "code": e.code})
            if isinstance(e, ShippingError) and e.code == "address_unresolved":
                resolution = e.extra.get("resolution")
    return {"quotes": quotes, "resolution": resolution}


# --------------------------------------------------------------------------- shipment lifecycle
def _event_key(upd: TrackingUpdate) -> str:
    raw = f"{upd.event_type}|{upd.raw_status}|{upd.event_time}|{upd.fee}|{upd.cod_amount}|{upd.reason}"
    return hashlib.sha1(raw.encode()).hexdigest()


def _record_event(db: Session, s: ShopShipment, upd: TrackingUpdate, source: str, key: str | None = None) -> bool:
    key = key or _event_key(upd)
    exists = db.query(ShopShipmentEvent.id).filter(
        ShopShipmentEvent.shipment_id == s.id, ShopShipmentEvent.dedupe_key == key).first()
    if exists:
        return False
    db.add(ShopShipmentEvent(
        shipment_id=s.id, dedupe_key=key, source=source, event_type=upd.event_type, status=upd.status or "",
        raw_status=upd.raw_status, reason=upd.reason, event_time=upd.event_time))
    return True


def _sync_order(order: ShopOrder, status: str) -> None:
    cur = order.status
    if cur in ("completed", "canceled"):
        return
    if status == DELIVERED:
        order.status = "completed"
    elif status == RETURNED:
        order.status = "canceled"
    elif status in (PICKED, "in_transit", DELIVERING, DELIVERY_FAILED, "returning"):
        order.status = "shipping"
    elif status in (CREATED, "picking") and cur == "new":
        order.status = "confirmed"
    elif status == CANCELED and cur == "shipping":
        order.status = "confirmed"


def create_shipment(db: Session, shop: Shop, order: ShopOrder, provider: str | None,
                    options: dict[str, Any]) -> ShopShipment:
    if order.status in ("completed", "canceled"):
        raise ShippingError("Đơn đã hoàn thành hoặc đã hủy", "order_closed", 409)
    if active_shipment(db, order) is not None:
        raise ShippingError("Đơn này đã có vận đơn đang hoạt động", "shipment_exists", 409)
    conn, res, req = _prepare(db, shop, order, provider, options)
    s = ShopShipment(
        shop_id=shop.id, order_id=order.id, connection_id=conn.id, provider=conn.provider, client_code=req.client_code,
        status=CREATED, cod_amount=req.cod_amount, payer=req.payer,
        request_json=json.dumps({"to": req.to.__dict__, "weight_g": req.parcel.weight_g, "cod_amount": req.cod_amount,
                                 "insurance_value": req.insurance_value, "note": req.note}, ensure_ascii=False),
    )
    db.add(s)
    db.flush()
    try:
        created = provider_for(conn).create(req)
    except ProviderError as e:
        s.status, s.error = FAILED, str(e)[:500]
        db.commit()
        raise
    now = _now()
    s.tracking_code, s.fee, s.raw_status = created.tracking_code, created.fee, created.raw_status
    s.expected_delivery, s.status, s.status_time = created.expected_delivery or "", created.status, now
    _record_event(db, s, TrackingUpdate(tracking_code=created.tracking_code, raw_status=created.raw_status,
                                        status=created.status, event_time=now), "api")
    _sync_order(order, created.status)
    _refresh_notify(db, shop, order, s)
    db.commit()
    db.refresh(s)
    return s


def cancel_shipment(db: Session, shop: Shop, order: ShopOrder, s: ShopShipment) -> ShopShipment:
    if s.status not in CANCELLABLE:
        raise ShippingError("Vận đơn đã được lấy hàng hoặc đã kết thúc, không thể hủy", "cannot_cancel", 409)
    conn = db.get(ShopShippingConnection, s.connection_id) if s.connection_id else None
    if conn is None:
        raise ShippingError("Kết nối nhà vận chuyển đã bị gỡ; hủy trực tiếp trên hệ thống của hãng", "no_connection", 409)
    provider_for(conn).cancel(s.tracking_code, s.client_code)
    s.status, s.raw_status, s.status_time = CANCELED, "canceled", _now()
    _record_event(db, s, TrackingUpdate(tracking_code=s.tracking_code, status=CANCELED, raw_status="canceled",
                                        event_time=s.status_time), "api")
    _sync_order(order, CANCELED)
    s.notify_state, s.notify_draft = "", ""
    db.commit()
    db.refresh(s)
    return s


def apply_update(db: Session, shop: Shop, s: ShopShipment, upd: TrackingUpdate, source: str) -> dict[str, Any]:
    """Apply one carrier event idempotently. Returns {"applied": bool, "duplicate": bool, "status": ...}."""
    if not _record_event(db, s, upd, source):
        return {"duplicate": True, "applied": False, "status": s.status}
    applied = False
    if upd.fee:
        s.fee = upd.fee
    if upd.cod_amount is not None and upd.event_type == "cod":
        s.cod_amount = upd.cod_amount
    new = upd.status
    if new and s.status != FAILED:
        stale = bool(upd.event_time and s.status_time and aware(upd.event_time) < aware(s.status_time))
        blocked = s.status in TERMINAL and new != s.status
        if not stale and not blocked and new != s.status:
            s.status, s.raw_status, s.reason = new, upd.raw_status, upd.reason
            s.status_time = aware(upd.event_time) or _now()
            order = db.get(ShopOrder, s.order_id)
            if order is not None:
                _sync_order(order, new)
                _refresh_notify(db, shop, order, s, auto=True)
            applied = True
    db.commit()
    return {"duplicate": False, "applied": applied, "status": s.status}


def refresh_shipment(db: Session, shop: Shop, s: ShopShipment) -> dict[str, Any]:
    if not s.tracking_code or s.status not in ACTIVE:
        return {"duplicate": False, "applied": False, "status": s.status}
    conn = db.get(ShopShippingConnection, s.connection_id) if s.connection_id else None
    if conn is None:
        raise ShippingError("Kết nối nhà vận chuyển đã bị gỡ", "no_connection", 409)
    upd = provider_for(conn).track(s.tracking_code, s.client_code)
    s.last_polled_at = _now()
    return apply_update(db, shop, s, upd, "poll")


def sync_active(db: Session, shop: Shop) -> dict[str, Any]:
    rows = db.query(ShopShipment).filter(ShopShipment.shop_id == shop.id, ShopShipment.status.in_(ACTIVE)).all()
    changed, errors = 0, []
    for s in rows:
        try:
            if refresh_shipment(db, shop, s).get("applied"):
                changed += 1
        except (ProviderError, ShippingError) as e:
            db.rollback()
            errors.append({"shipment_id": s.id, "error": str(e)})
    return {"checked": len(rows), "changed": changed, "errors": errors}


def handle_webhook(db: Session, conn: ShopShippingConnection, payload: dict[str, Any]) -> dict[str, Any]:
    upd = provider_for(conn).parse_webhook(payload)
    if upd is None:
        return {"status": "ignored", "reason": "unrecognized_payload"}
    q = db.query(ShopShipment).filter(ShopShipment.shop_id == conn.shop_id, ShopShipment.provider == conn.provider)
    s = q.filter(ShopShipment.tracking_code == upd.tracking_code).first() if upd.tracking_code else None
    if s is None and upd.client_code:
        s = q.filter(ShopShipment.client_code == upd.client_code).first()
    if s is None:
        return {"status": "ignored", "reason": "unknown_shipment"}
    if not s.tracking_code and upd.tracking_code:
        s.tracking_code = upd.tracking_code
    shop = db.get(Shop, conn.shop_id)
    res = apply_update(db, shop, s, upd, "webhook")
    return {"status": "duplicate" if res["duplicate"] else ("applied" if res["applied"] else "recorded"),
            "shipment_id": s.id, "shipment_status": s.status}


# --------------------------------------------------------------------------- Messenger notification (24h window only)
def build_notify_text(shop: Shop, order: ShopOrder, s: ShopShipment) -> str:
    carrier = PROVIDERS[s.provider].title.split(" (")[0]
    code = f" Mã vận đơn: {s.tracking_code}." if s.tracking_code else ""
    cod = f" Số tiền cần thanh toán khi nhận hàng: {format_vnd(s.cod_amount)}." if s.cod_amount else ""
    head = f"Dạ đơn #{order.id} của bạn tại {shop.name}"
    if s.status == CREATED:
        return f"{head} đã được bàn giao cho {carrier}, đang chờ lấy hàng.{code}{cod} Cảm ơn bạn đã ủng hộ shop ạ!"
    if s.status == PICKED:
        return f"{head} đã được {carrier} lấy hàng và đang trên đường vận chuyển ạ.{code}"
    if s.status == DELIVERING:
        return f"{head} đang được giao đến bạn. Bạn để ý điện thoại giúp shop nhé.{code}{cod}"
    if s.status == DELIVERED:
        return f"{head} đã giao thành công. Cảm ơn bạn đã mua hàng, nếu cần hỗ trợ cứ nhắn shop nhé ạ!"
    if s.status == DELIVERY_FAILED:
        why = f" Lý do: {s.reason}." if s.reason else ""
        return f"{head} chưa giao được.{why} Bạn vui lòng nhắn lại để shop sắp xếp giao lại giúp bạn nhé ạ.{code}"
    if s.status == RETURNED:
        return f"{head} đã được hoàn về shop. Bạn nhắn shop để được hỗ trợ giao lại hoặc hoàn tiền nhé ạ."
    return ""


def notify_window(db: Session, order: ShopOrder, now: datetime | None = None) -> tuple[ShopConversation | None, str]:
    """(conversation, reason). reason == '' means a Messenger message may be sent right now."""
    now = now or _now()
    conv = db.get(ShopConversation, order.conversation_id) if order.conversation_id else None
    if conv is None:
        return None, "no_conversation"
    if conv.channel != "messenger":
        return conv, "not_messenger"
    last = aware(conv.last_customer_at)
    if last is None or now - last > WINDOW:
        return conv, "outside_24h_window"
    page = db.get(ShopPage, conv.page_pk) if conv.page_pk else None
    if page is None or not security.decrypt(page.token_enc):
        return conv, "no_page_token"
    return conv, ""


def _refresh_notify(db: Session, shop: Shop, order: ShopOrder, s: ShopShipment, auto: bool = False) -> None:
    if s.status not in NOTIFY_STATUSES:
        return
    s.notify_draft, s.notify_state = build_notify_text(shop, order, s), "draft"
    if auto and s.notify_draft:
        conn = db.get(ShopShippingConnection, s.connection_id) if s.connection_id else None
        if conn is not None and load_settings(conn).get("auto_notify"):
            _, reason = notify_window(db, order)
            if not reason:
                try:
                    send_notify(db, order, s)
                except (ShippingError, GraphError) as e:
                    logger.warning("auto shipping notify failed for shipment %s: %s", s.id, e)


def send_notify(db: Session, order: ShopOrder, s: ShopShipment, text: str | None = None,
                now: datetime | None = None) -> ShopShipment:
    from ..engine import add_message  # local: engine pulls in the LLM stack

    body = (text if text is not None else s.notify_draft or "").strip()
    if not body:
        raise ShippingError("Không có nội dung để gửi", "empty_message", 422)
    now = now or _now()
    conv, reason = notify_window(db, order, now)
    if reason:
        msg = {"outside_24h_window": "Đã quá 24 giờ kể từ tin nhắn cuối của khách, không thể gửi qua Messenger",
               "no_conversation": "Đơn không gắn với hội thoại Messenger",
               "not_messenger": "Đơn không đến từ Messenger",
               "no_page_token": "Page chưa có token để gửi tin"}.get(reason, reason)
        raise ShippingError(msg, reason, 409)
    page = db.get(ShopPage, conv.page_pk)
    try:
        get_graph().send_message(security.decrypt(page.token_enc), conv.psid, body)
    except GraphError as e:
        raise ShippingError(str(e), "graph_error", 502) from e
    add_message(db, conv, "owner", body, meta={"shipment_id": s.id, "kind": "shipping_update"}, now=now)
    s.notify_state, s.notify_sent_at = "sent", now
    db.commit()
    db.refresh(s)
    return s


# --------------------------------------------------------------------------- serialization
def shipment_dict(db: Session, s: ShopShipment, with_events: bool = True) -> dict[str, Any]:
    order = db.get(ShopOrder, s.order_id)
    can_send, reason = False, ""
    if s.notify_state == "draft" and order is not None:
        reason = notify_window(db, order)[1]
        can_send = not reason
    events = db.query(ShopShipmentEvent).filter(ShopShipmentEvent.shipment_id == s.id).order_by(
        ShopShipmentEvent.id).all() if with_events else []
    return {
        "id": s.id, "order_id": s.order_id, "provider": s.provider, "title": PROVIDERS[s.provider].title,
        "client_code": s.client_code, "tracking_code": s.tracking_code, "status": s.status,
        "status_label": STATUS_LABELS.get(s.status, s.status), "raw_status": s.raw_status, "reason": s.reason,
        "fee": s.fee, "cod_amount": s.cod_amount, "payer": s.payer, "expected_delivery": s.expected_delivery,
        "error": s.error, "active": s.status in ACTIVE, "cancellable": s.status in CANCELLABLE,
        "created_at": _iso(s.created_at), "status_time": _iso(s.status_time), "last_polled_at": _iso(s.last_polled_at),
        "notify": {"state": s.notify_state, "draft": s.notify_draft, "can_send": can_send, "blocked_reason": reason,
                   "sent_at": _iso(s.notify_sent_at)},
        "events": [{"status": e.status, "label": STATUS_LABELS.get(e.status, ""), "raw_status": e.raw_status,
                    "reason": e.reason, "source": e.source, "time": _iso(e.event_time or e.created_at)}
                   for e in events if e.event_type == "status"],
    }

