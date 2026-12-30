"""Loyalty API: /v1/shop/shops/{id}/loyalty/... and the public voucher page."""

from __future__ import annotations

from datetime import date, datetime, time, timezone
from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...database import get_db
from ...models import Organization
from .. import page_profiles
from ..access import get_shop_org
from ..care.text import zone
from ..crm.models import CrmCustomer
from ..models import Shop, ShopConversation, ShopPage
from ..plans import aware, plan_allows
from . import commands, points, vouchers, winback
from .models import LoyaltyBatch, LoyaltyVoucher

router = APIRouter(prefix="/v1/shop", tags=["shop-loyalty"])


def _shop(db: Session, org: Organization, shop_id: int) -> Shop:
    shop = db.get(Shop, shop_id)
    if shop is None or shop.org_id != org.id:
        raise HTTPException(status_code=404, detail="shop not found")
    return shop


def _require_loyalty(shop: Shop, feature: str = "vouchers") -> None:
    if not plan_allows(shop, feature):
        raise HTTPException(
            status_code=402,
            detail="Voucher và điểm mở trên gói Pro và Business. Nâng cấp giúp bạn nhé.",
        )


def _own(db: Session, shop: Shop, model: Any, row_id: int) -> Any:
    row = db.get(model, row_id)
    if row is None or row.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="not found")
    return row


def _refused(db: Session, e: vouchers.VoucherError) -> HTTPException:
    db.rollback()
    return HTTPException(status_code=422, detail=str(e))


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _ends(shop: Shop, day: date | None) -> datetime | None:
    """A voucher works through the whole last day, shop time."""
    return datetime.combine(day, time(23, 59, 59), zone(shop)).astimezone(timezone.utc) if day else None


# ------------------------------------------------------------------------------- vouchers
class VoucherBody(BaseModel):
    code: str = Field("", max_length=20)
    kind: Literal["percent", "amount", "freeship", "gift"]
    value: int = Field(0, ge=0)
    gift: str = Field("", max_length=120)
    max_discount: int = Field(0, ge=0)
    min_order: int = Field(0, ge=0)
    max_uses: int = Field(0, ge=0)
    per_customer: int = Field(1, ge=0)
    last_day: date | None = None
    listed: bool = True
    confirmed: bool = False  # the owner has seen the warning about a costly voucher


class VoucherPatch(BaseModel):
    status: Literal["active", "off"] | None = None
    listed: bool | None = None


def _voucher(db: Session, shop: Shop, v: LoyaltyVoucher, used: dict[str, int]) -> dict[str, Any]:
    return {"id": v.id, "code": v.code, "offer": vouchers.offer(v), "terms": vouchers.terms(shop, v), "link": vouchers.link(v),
            "max_uses": v.max_uses, "listed": v.listed, "status": v.status, "problem": vouchers.problem(db, v, _now()), **used}


@router.get("/shops/{shop_id}/loyalty/vouchers")
def list_vouchers(shop_id: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    rows = db.query(LoyaltyVoucher).filter(LoyaltyVoucher.shop_id == shop.id, LoyaltyVoucher.source == "owner",
                                           LoyaltyVoucher.status != "pending").order_by(
        LoyaltyVoucher.status, LoyaltyVoucher.id.desc()).limit(200).all()
    used = vouchers.stats(db, rows)
    return {"vouchers": [_voucher(db, shop, v, used[v.id]) for v in rows]}


@router.post("/shops/{shop_id}/loyalty/vouchers")
def add_voucher(shop_id: int, body: VoucherBody, org: Organization = Depends(get_shop_org),
                db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    _require_loyalty(shop, "vouchers")
    risk = vouchers.risk(body.kind, body.value, body.min_order)
    if risk and not body.confirmed:
        raise HTTPException(status_code=422, detail=f"Voucher này {risk}. Cần xác nhận trước khi tạo.")
    try:
        v = vouchers.create(db, shop, **body.model_dump(exclude={"last_day", "confirmed"}), ends_at=_ends(shop, body.last_day))
    except vouchers.VoucherError as e:
        raise _refused(db, e) from None
    db.commit()
    return {"voucher": _voucher(db, shop, v, vouchers.stats(db, [v])[v.id])}


@router.patch("/shops/{shop_id}/loyalty/vouchers/{vid}")
def edit_voucher(shop_id: int, vid: int, body: VoucherPatch, org: Organization = Depends(get_shop_org),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    v = _own(db, shop, LoyaltyVoucher, vid)
    if v.status == "pending":
        raise HTTPException(status_code=422, detail="Voucher này đang chờ xác nhận trong khung lệnh")
    if body.status is not None:
        if body.status == "active":
            try:
                vouchers.turn_on(db, v)
            except vouchers.VoucherError as e:
                raise _refused(db, e) from None
        else:
            v.status = "off"
    if body.listed is not None and v.source == "owner":
        v.listed = body.listed
    db.commit()
    return {"voucher": _voucher(db, shop, v, vouchers.stats(db, [v])[v.id])}


class ApplyBody(BaseModel):
    order_id: int
    code: str = Field(min_length=1, max_length=20)


@router.post("/shops/{shop_id}/loyalty/apply")
def apply_voucher(shop_id: int, body: ApplyBody, org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    """For orders taken at the counter or by phone."""
    shop = _shop(db, org, shop_id)
    try:
        return commands.apply_to_order(db, shop, body.order_id, body.code, _now())
    except vouchers.VoucherError as e:
        raise _refused(db, e) from None


# ------------------------------------------------------------------------------- old customers
@router.get("/shops/{shop_id}/loyalty/winbacks")
def list_winbacks(shop_id: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    rows = db.query(LoyaltyBatch).filter(LoyaltyBatch.shop_id == shop.id, LoyaltyBatch.status == "sent").order_by(LoyaltyBatch.id.desc()).limit(20)
    waiting = db.query(LoyaltyBatch).filter(LoyaltyBatch.shop_id == shop.id, LoyaltyBatch.status == "draft").order_by(LoyaltyBatch.id.desc()).first()
    draft = None
    if waiting is not None:
        people = winback.audience_for(db, shop, waiting.days, _now())
        draft = {**winback.summary(db, shop, waiting), "customers": len(people), "now": sum(1 for p in people if p["why"] is None)}
    return {"winbacks": [winback.summary(db, shop, b) for b in rows], "draft": draft}


@router.get("/shops/{shop_id}/loyalty/winbacks/{bid}")
def get_winback(shop_id: int, bid: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    b = _own(db, shop, LoyaltyBatch, bid)
    return {"winback": winback.summary(db, shop, b), "people": winback.people(db, shop, b)}


@router.post("/shops/{shop_id}/loyalty/winbacks/{bid}/send")
def send_winback(shop_id: int, bid: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    try:
        return commands.send_batch(db, shop, _own(db, shop, LoyaltyBatch, bid), _now())
    except vouchers.VoucherError as e:
        raise _refused(db, e) from None


@router.post("/shops/{shop_id}/loyalty/winbacks/{bid}/cancel")
def cancel_winback(shop_id: int, bid: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    winback.cancel(db, _own(db, shop, LoyaltyBatch, bid))
    return {"ok": True}


@router.post("/shops/{shop_id}/loyalty/told/{vid}")
def mark_told(shop_id: int, vid: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    """The owner sent this customer's text by hand."""
    v = _own(db, _shop(db, org, shop_id), LoyaltyVoucher, vid)
    v.told_at = v.told_at or _now()
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------------------- points
class ProgramBody(BaseModel):
    enabled: bool
    vnd_per_point: int
    point_value: int
    min_redeem: int
    include_past: bool = False


class AdjustBody(BaseModel):
    points: int


@router.get("/shops/{shop_id}/loyalty/points")
def get_points(shop_id: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    points.sync(db, shop.id)
    return {"program": points.program_dict(points.program(db, shop.id)), "members": points.members(db, shop.id)}


@router.put("/shops/{shop_id}/loyalty/points")
def put_points(shop_id: int, body: ProgramBody, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    try:
        p = points.configure(db, shop, _now(), **body.model_dump())
    except vouchers.VoucherError as e:
        raise _refused(db, e) from None
    return {"program": points.program_dict(p), "members": points.members(db, shop.id)}


@router.post("/shops/{shop_id}/loyalty/points/{customer_id}")
def adjust_points(shop_id: int, customer_id: int, body: AdjustBody, org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    c = _own(db, shop, CrmCustomer, customer_id)
    conv = commands._chat_of(db, shop, c.id)
    try:
        return {"points": points.adjust(db, shop.id, c.id, body.points, _now(), conv.id if conv else None)}
    except vouchers.VoucherError as e:
        raise _refused(db, e) from None


# ------------------------------------------------------------------------------- public page
@router.get("/public/vouchers/{token}")
def public_voucher(token: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Anyone with the link. Says nothing about who the voucher was made for."""
    v = db.query(LoyaltyVoucher).filter(LoyaltyVoucher.token == token).first()
    if v is None or v.status == "pending":
        raise HTTPException(status_code=404, detail="voucher not found")
    shop = db.get(Shop, v.shop_id)
    conv = db.get(ShopConversation, v.conversation_id) if v.conversation_id else None
    pages = db.query(ShopPage).filter(ShopPage.shop_id == shop.id, ShopPage.status == "connected").order_by(ShopPage.id).all()
    page = next((p for p in pages if conv is not None and p.id == conv.page_pk), pages[0] if pages else None)
    k = page_profiles.load_for_conversation(db, shop, conv) if conv else page_profiles.load_for_page(db, shop, page)
    name = k.get("shop_name") or shop.name
    return {"shop": name, "code": v.code, "offer": vouchers.offer(v),
            "terms": vouchers.terms(shop, v), "personal": v.source != "owner", "problem": vouchers.problem(db, v, _now()),
            "ends_at": aware(v.ends_at).isoformat() if v.ends_at else None,
            "chat": f"https://m.me/{page.page_id}?text={quote(f'Em muốn dùng mã {v.code}')}" if page else None}
