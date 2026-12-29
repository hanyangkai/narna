"""Owner commands in plain Vietnamese: "tạo voucher giảm 10% đơn từ 300k, 100 mã, hết hạn 31/12".

Rules read the numbers, never a model: a voucher is money. The model is only asked to rephrase a sentence the rules
do not understand, and its answer is dropped when it holds a number the owner did not write.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from .. import page_profiles
from ..care.text import zone
from ..models import Shop, ShopConversation, ShopOrder, ShopOwnerChat
from ..orders import clean_phone
from ..plans import aware
from ..textutil import extract_amounts, format_vnd, normalize, strip_accents
from . import points, vouchers, winback
from .models import LoyaltyBatch, LoyaltyVoucher

ASK_VALUE = "Voucher này giảm bao nhiêu? Ví dụ: «10%», «50k», «freeship» hoặc «tặng 1 ly trà»."
EXAMPLES = (
    "Anh/chị ra lệnh cho em như sau:\n"
    "• «Tạo voucher giảm 10% tối đa 50k cho đơn từ 300k, 100 mã, hết hạn 31/12»\n"
    "• «Tặng voucher 50k cho khách cũ 60 ngày chưa mua»\n"
    "• «Tặng voucher 30k cho khách 0912345678»\n"
    "• «Xem voucher», «Tắt mã TET2027», «Gia hạn mã TET2027 đến 15/2»\n"
    "• «Áp mã TET2027 cho đơn 12»\n"
    "• «Bật tích điểm, mua 10k được 1 điểm, 1 điểm = 300đ»\n"
    "• «Xem điểm khách 0912345678», «Cộng 50 điểm cho 0912345678»"
)
DRAFT_LIFE = timedelta(hours=24)

_VOUCHER = r"(?:vou\w{0,4}er+s?|coupon|phieu (?:giam gia|giam|qua tang|qua|uu dai|mua hang)|ma (?:giam|uu dai|khuyen mai|freeship|free ship|mien phi))"
_POINT = r"(?:tich diem|diem thuong|the thanh vien|(?<!dia )(?<!thoi )(?<!dac )(?<!uu )(?<!quan )\bdiem\b(?=.*\b(?:khach|cho|cua)\b))"
_MONEY = r"(?:\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?\s?(?:k|nghin|ngan|trieu|tr)\b|\d{4,9})\s?(?:d|vnd|dong)?\b"
_PHONE = re.compile(r"(?<![\d.,/])(?:\+?84|0)(?:[\s.\-]?\d){8,9}(?!\d)")
_CODE = re.compile(r"(?:\b(?:[Mm]ã|MÃ|[Mm]a|[Cc]ode|[Vv]oucher|tên|là)\s*(?:(?:giảm giá|giam gia|ưu đãi|uu dai|khuyến mãi|khuyen mai|riêng|rieng|kín|kin)\s+)?:?\s*[\"'«]?)([A-Z0-9]{4,20})(?![\w%.,]*\d)\b")
_UNIT = {"ngay": 1, "tuan": 7, "thang": 30, "nam": 365}


def _money(raw: str) -> int:
    found = extract_amounts(raw) or extract_amounts(re.sub(r"\D", "", raw) + "d")
    return max(found, default=0)


def _reply(text: str, action: str, **data: Any) -> dict[str, Any]:
    return {"reply": text, "action": action, "data": data}


# ------------------------------------------------------------------------------- reading a sentence
def _take(pattern: str, s: str) -> tuple[re.Match[str] | None, str]:
    m = re.search(pattern, s)
    return m, (s[:m.start()] + " ; " + s[m.end():]) if m else s


def _code_in(text: str) -> str:
    shouting = text.upper() == text
    return next((c for c in _CODE.findall(text) if re.search(r"\d", c) or not shouting), "")


def _expiry(s: str, shop: Shop, now: datetime) -> tuple[datetime | None, bool, str]:
    """(end, said, rest). Dates are the shop's own calendar."""
    m, s = _take(r"(?:khong (?:gioi han|het han|co han)(?: ngay| thoi gian)?|vo thoi han)", s)
    if m:
        return None, True, s
    today = now.astimezone(zone(shop))
    m, s = _take(r"(?<![\d/])(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}|\d{2}))?(?![\d/])", s)
    if m:
        day, month, year = int(m[1]), int(m[2]), int(m[3] or today.year)
        year += 2000 if year < 100 else 0
        try:
            end = today.replace(year=year, month=month, day=day, hour=23, minute=59, second=59, microsecond=0)
            if m[3] is None and end < today:
                end = end.replace(year=year + 1)
        except ValueError:
            raise vouchers.VoucherError(f"Ngày {m[0]} không đúng, anh/chị kiểm tra lại nhé") from None
        return end.astimezone(timezone.utc), True, s
    m, s = _take(r"(\d{1,3})\s*(ngay|tuan|thang)\b", s)
    if m:
        return vouchers.end_of_day(shop, now, int(m[1]) * _UNIT[m[2]]), True, s
    m, s = _take(r"\b(?:trong |het |cuoi |den )*(hom nay|ngay mai|tuan nay|thang nay|cuoi tuan|cuoi thang|het tuan|het thang)\b", s)
    if m:
        if m[1] == "hom nay":
            days = 0
        elif m[1] == "ngay mai":
            days = 1
        elif "tuan" in m[1]:
            days = 6 - today.weekday()
        else:
            first = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
            days = (first.date() - today.date()).days - 1
        return vouchers.end_of_day(shop, now, days), True, s
    return None, False, s


def read_offer(text: str, shop: Shop, now: datetime) -> dict[str, Any]:
    """Every field the owner named. `kind` is missing when the sentence has no value."""
    out: dict[str, Any] = {}
    code = _code_in(text)
    raw = _PHONE.sub(" ", text)
    if code:
        out["code"] = code
        raw = raw.replace(code, " ", 1)
    s = re.sub(r"\s+", " ", strip_accents(raw).lower())
    end, said, s = _expiry(s, shop, now)
    if said:
        out["ends_at"] = end
    m, s = _take(rf"\b(?:toi da|khong qua|cao nhat)\s*({_MONEY})", s)
    if m:
        out["max_discount"] = _money(m[1])
    m, s = _take(rf"\b(?:giam gia|giam|tri gia|tang|vou\w{{0,4}}er+s?)\s*({_MONEY})", s)
    if m:
        out |= {"kind": "amount", "value": _money(m[1])}
    m, s = _take(rf"(?:\b(?:tu|tren|toi thieu|it nhat|hon|mua|don|don hang|hoa don|bill)|>=?)\s*({_MONEY})(?: tro len)?|({_MONEY}) tro len", s)
    if m:
        out["min_order"] = _money(m[1] or m[2])
    m, s = _take(r"\bmoi (?:khach|nguoi)(?: \w+){0,2} (\d{1,4})\s*(?:lan|ma|voucher|luot)?", s)
    if m:
        out["per_customer"] = int(m[1])
    m, s = _take(r"\b(\d{1,3})\s*(?:%|phan tram)", s)
    if m:
        out |= {"kind": "percent", "value": int(m[1])}
    m, s = _take(r"\b(\d{1,6})\s*(?:ma|vou\w{0,4}er+s?|phieu|luot|suat|khach|nguoi|lan)\b", s)
    if m and int(m[1]) > 0:
        out["max_uses"] = int(m[1])
    if re.search(r"free\s?ship|mien phi (?:ship|van chuyen|giao hang|phi ship)", s):
        out.setdefault("kind", "freeship")
    m = re.search(_MONEY, s)
    if m and "kind" not in out:
        out |= {"kind": "amount", "value": _money(m[0])}
    if "kind" not in out:
        g = re.search(r"(?i)\btặng\s+(?:kèm\s+)?(?!vou|mã|phiếu|khách|cho|điểm)(.+?)(?=\s*(?:[,;.\n]|\b(?:cho|đến|hạn|hết|trong|đơn|khi|mã)\b|$))", raw)
        if g:
            out |= {"kind": "gift", "gift": g[1].strip()}
    if re.search(r"\bma (?:rieng|kin|an)\b|bi mat|khong gioi thieu", s):
        out["listed"] = False
    return out


# ------------------------------------------------------------------------------- acting
def handle(db: Session, shop: Shop, text: str, now: datetime, provider: Any = None, *, may_send: bool = True) -> dict[str, Any] | None:
    """The answer to a voucher or points command, or None when the sentence is about something else.

    `may_send` is False for callers acting on the owner's behalf: messages to customers then wait for the owner's tap.
    """
    try:
        return _handle(db, shop, text, now, provider, may_send)
    except vouchers.VoucherError as e:
        db.rollback()
        return _reply(f"{e}.", "voucher_failed")


def _handle(db: Session, shop: Shop, text: str, now: datetime, provider: Any, may_send: bool) -> dict[str, Any] | None:
    said = normalize(text)
    answered = _answer_draft(db, shop, said, now, may_send)
    if answered is not None:
        return answered
    waiting = db.query(LoyaltyBatch).filter(LoyaltyBatch.shop_id == shop.id, LoyaltyBatch.status == "draft").order_by(LoyaltyBatch.id.desc()).first()
    if waiting is not None and aware(waiting.created_at) > now - DRAFT_LIFE and _just_offered(db, shop):
        if re.fullmatch(r"(?:ok |dong y |xac nhan |duoc )*(?:gui|gui di|gui luon|gui ngay|gui nhe|dong y|xac nhan|ok)(?: em| nhe| nha| di)*", said):
            return send_batch(db, shop, waiting, now) if may_send else _reply(
                "Anh/chị mở Bán hàng › Chăm khách › Voucher và bấm Gửi để nhắn khách.", "voucher_confirm", batch_id=waiting.id)
        if re.fullmatch(r"(?:thoi|huy|khong|khong gui|dung|dung gui|huy di)(?: em| nhe| nha| di)*", said):
            winback.cancel(db, waiting)
            return _reply("Đã hủy, chưa có tin nào được gửi.", "voucher_canceled")
    if "\n" not in text and _just_asked_value(db, shop) and "kind" in read_offer(text, shop, now) and not re.search(_VOUCHER, said):
        text = f"{_owner_before(db, shop)}, {text}"
        said = normalize(text)

    known = _known_code(db, shop, text)
    about_voucher = bool(re.search(rf"\b{_VOUCHER}\b", said)) or known is not None or bool(re.search(r"(?i)\bmã\b(?! (?:đơn|vận|hàng|sản))", text) and _code_in(text))
    about_points = bool(re.search(_POINT, said))
    if not (about_voucher or about_points):
        return None
    if about_points and not about_voucher:
        out = _points(db, shop, text, said, now)
    else:
        out = _vouchers(db, shop, text, said, known, now, may_send)
    if out is None and provider is not None:
        clearer = _rephrase(provider, text)
        if clearer:
            return _handle(db, shop, clearer, now, None, may_send) or _reply(EXAMPLES, "voucher_help")
    return out or _reply(EXAMPLES, "voucher_help")


def _known_code(db: Session, shop: Shop, text: str) -> LoyaltyVoucher | None:
    words = {w.upper() for w in re.findall(r"(?<![\w])[A-Za-z0-9]{4,20}(?![\w])", text) if w.isupper() or re.search(r"\d", w)}
    return db.query(LoyaltyVoucher).filter(LoyaltyVoucher.shop_id == shop.id, LoyaltyVoucher.code.in_(words), LoyaltyVoucher.status != "pending").first() if words else None


def _vouchers(db: Session, shop: Shop, text: str, said: str, known: LoyaltyVoucher | None, now: datetime,
              may_send: bool) -> dict[str, Any] | None:
    if known is not None:
        m = re.search(r"\b(?:cho |vao )?don(?: hang)?(?: so| ma)? (\d{1,9})\b", said)
        if m and re.search(r"\b(?:ap|dung|tru|them|gan)\b", said):
            return apply_to_order(db, shop, int(m[1]), known.code, now)
        if re.search(r"\bgia han\b|\bdoi han\b|\bkeo dai\b", said):
            end, stated, _ = _expiry(strip_accents(text.replace(known.code, " ")).lower(), shop, now)
            if not stated:
                return _reply(f"Gia hạn mã {known.code} đến ngày nào ạ? Ví dụ: «Gia hạn mã {known.code} đến 31/12».", "voucher_failed")
            if end is not None and end <= now:
                raise vouchers.VoucherError("Hạn dùng đã qua")
            vouchers.turn_on(db, known)
            known.ends_at = end
            db.commit()
            return _reply(f"Đã gia hạn. {vouchers.line(shop, known)}.", "voucher_updated", voucher_id=known.id)
        if re.search(r"\b(?:tat|dung ap dung|ngung|ngung ap dung|khoa|huy|xoa|dung lai)\b", said):
            known.status = "off"
            db.commit()
            return _reply(f"Đã tắt mã {known.code}. Đơn đã áp mã trước đó vẫn giữ nguyên mức giảm.", "voucher_updated", voucher_id=known.id)
        if re.search(r"\b(?:bat|mo|mo lai|bat lai)\b", said):
            vouchers.turn_on(db, known)
            db.commit()
            why = vouchers.problem(db, known, now)
            return _reply(f"Đã bật lại mã {known.code}." + (f" Lưu ý: {why}." if why else ""), "voucher_updated", voucher_id=known.id)
        if not re.search(r"\b(?:tao|lam|phat hanh|them)\b", said):
            return _reply(_report_line(db, shop, known, now), "voucher_report", voucher_id=known.id)
    phone = _PHONE.search(text)
    back = re.search(r"khach (?:cu|quen|lau)|khach hang (?:cu|quen)|(?:chua|khong) (?:\w+ ){0,3}(?:mua|quay lai|ghe|dat)|lau (?:roi )?(?:khong|chua)|quay lai|keo khach", said)
    if phone and re.search(r"\b(?:tang|gui|tao|cho|lam)\b", said):
        return _one_customer(db, shop, text, clean_phone(phone[0]), now, may_send)
    if back and not re.search(r"\b(?:xem|bao cao|hieu qua|bao nhieu|ket qua)\b", said):
        return _old_customers(db, shop, text, now, may_send)
    if re.search(r"\b(?:tao|lam|phat hanh|them|mo|ra|tang|cho)\b", said) and not re.search(r"\b(?:xem|liet ke|danh sach|bao cao|hieu qua)\b", said):
        return _create(db, shop, text, now, may_send)
    if re.search(r"\b(?:xem|liet ke|danh sach|nao|bao nhieu|bao cao|hieu qua|ket qua|dang co|con)\b", said):
        return _list(db, shop, now)
    return _create(db, shop, text, now, may_send) if "kind" in read_offer(text, shop, now) else None


def _create(db: Session, shop: Shop, text: str, now: datetime, may_send: bool) -> dict[str, Any]:
    o = read_offer(text, shop, now)
    if "kind" not in o:
        return _reply(ASK_VALUE, "voucher_ask")
    o.setdefault("ends_at", vouchers.end_of_day(shop, now, 30))
    return _offer_draft(db, shop, vouchers.draft(db, shop, **o), may_send)


def _offer_draft(db: Session, shop: Shop, v: LoyaltyVoucher, may_send: bool, name: str = "") -> dict[str, Any]:
    """Show every term of the draft and wait for the owner's yes."""
    v.created_at = datetime.now(timezone.utc)
    db.commit()
    said = [f"Voucher nháp cho {name}, chưa dùng được:" if name else "Voucher nháp, chưa dùng được:",
            f"• Mã {v.code}: {vouchers.offer(v)}",
            f"• Đơn tối thiểu: {format_vnd(v.min_order) if v.min_order else 'không có'}",
            f"• Lượt dùng: {_limits(v)}",
            f"• Hạn dùng: {'đến hết ' + vouchers.last_day(shop, v) if v.ends_at else 'không giới hạn ngày'}"]
    risk = vouchers.risk(v.kind, v.value, v.min_order)
    if risk:
        said.append(f"Lưu ý: mã này {risk}.")
    yes = f"xác nhận {v.code}" if risk or not may_send else "xác nhận"
    said.append(f"Nhắn «{yes}» để tạo voucher, «thôi» để hủy.")
    return _reply("\n".join(said), "voucher_confirm", voucher_id=v.id, code=v.code, say=[yes, "thôi"])


def _limits(v: LoyaltyVoucher) -> str:
    if v.customer_id is not None:
        return "một lần, chỉ khách này"
    return (f"{v.max_uses} lượt" if v.max_uses else "không giới hạn lượt") + ", " + (
        f"mỗi khách {v.per_customer} lần" if v.per_customer else "mỗi khách dùng nhiều lần")


def _answer_draft(db: Session, shop: Shop, said: str, now: datetime, in_chat: bool) -> dict[str, Any] | None:
    """The owner's yes or no to a voucher draft, or None when the sentence is something else.

    A bare yes only counts right after the draft was shown in this chat. Naming the code always works; it is required
    for risky vouchers and for callers acting on the owner's behalf.
    """
    m = re.fullmatch(r"(?:(?:ok|dong y|duoc) )*(xac nhan|thoi|huy|khong|dung)(?: (?:ma|voucher))?(?: (?!luon\b|ngay\b|giup\b)([a-z0-9]{4,20}))?(?: (?:em|nhe|nha|di|a|luon|ngay|giup))*", said)
    if m is None:
        return None
    named, last = (m[2] or "").upper(), _last(db, shop, "nana") if in_chat else ""
    waiting = [v for v in db.query(LoyaltyVoucher).filter(LoyaltyVoucher.shop_id == shop.id, LoyaltyVoucher.status == "pending")
               if aware(v.created_at) > datetime.now(timezone.utc) - DRAFT_LIFE]
    shown = next((v for v in waiting if "«xác nhận" in last and v.code in last), None)
    v = next((v for v in waiting if v.code == named), None) if named else shown
    if v is None:
        if named and m[1] == "xac nhan" and (not in_chat or "«xác nhận" in last):
            raise vouchers.VoucherError(f"Không có voucher nháp nào mã {named}, có thể đã xác nhận hoặc đã quá 24 giờ")
        return None
    if m[1] != "xac nhan":
        db.delete(v)
        db.commit()
        return _reply(f"Đã hủy voucher nháp {v.code}.", "voucher_canceled")
    risk = vouchers.risk(v.kind, v.value, v.min_order)
    if risk and not named:
        return _reply(f"Mã {v.code} {risk}. Anh/chị chắc chắn thì nhắn «xác nhận {v.code}», không thì nhắn «thôi».",
                      "voucher_confirm", voucher_id=v.id, code=v.code, say=[f"xác nhận {v.code}", "thôi"])
    vouchers.confirm(db, v, now)
    db.commit()
    return _created(db, shop, v)


def _created(db: Session, shop: Shop, v: LoyaltyVoucher) -> dict[str, Any]:
    from ..care import text as care_text
    from ..crm.models import CrmCustomer

    said = [f"Đã tạo voucher. {vouchers.line(shop, v)}, {_limits(v)}."]
    if v.customer_id is None:
        said += [f"Trang voucher để gửi khách: {vouchers.link(v)}",
                 "Nana sẽ giới thiệu mã này khi khách hỏi và tự trừ vào đơn trong chat." if v.listed
                 else "Mã riêng: Nana không tự giới thiệu, khách có mã mới dùng được."]
    else:
        c = db.get(CrmCustomer, v.customer_id)
        chat = db.get(ShopConversation, v.conversation_id) if v.conversation_id else None
        body = care_text.render("Dạ {ten} ơi, {shop} tặng riêng mình voucher {uu_dai}, mã {ma}, dùng đến {han}. Xem voucher: {link}",
                                {"ten": care_text.customer_name(c.display_name if c else ""), "shop": page_profiles.name_for(db, shop, chat), **vouchers.values(shop, v)})
        said.append(f"{'Nana sẽ báo khi khách nhắn tin cho shop. ' if v.conversation_id else ''}Muốn gửi ngay thì anh/chị chép tin này:\n"
                    f"{body}\n{winback.OPT_OUT}")
    return _reply("\n".join(said), "voucher_created", voucher_id=v.id, code=v.code, link=vouchers.link(v))


def _find_customer(db: Session, shop: Shop, phone: str) -> Any:
    from ..crm.identity import sync_shop
    from ..crm.models import CrmCustomer
    from ..crm.records import norm_phone

    cid = sync_shop(db, shop.id).phones.get(norm_phone(phone))
    c = db.get(CrmCustomer, cid) if cid else None
    if c is None:
        raise vouchers.VoucherError(f"Chưa có khách nào dùng số {phone} trong shop")
    return c


def _chat_of(db: Session, shop: Shop, customer_id: int) -> ShopConversation | None:
    from ..crm.customers import load_ctx

    convs = load_ctx(db, shop.id, sync=True).convs_by_customer.get(customer_id, [])
    return max(convs, key=lambda c: c.last_customer_at or c.created_at, default=None)


def _one_customer(db: Session, shop: Shop, text: str, phone: str, now: datetime, may_send: bool) -> dict[str, Any]:
    o = read_offer(text, shop, now)
    if "kind" not in o:
        return _reply(ASK_VALUE, "voucher_ask")
    c = _find_customer(db, shop, phone)
    conv = _chat_of(db, shop, c.id)
    o.setdefault("ends_at", vouchers.end_of_day(shop, now, 30))
    v = vouchers.draft(db, shop, **{k: o[k] for k in (*winback.OFFER_KEYS, "code") if o.get(k)}, source="gift",
                       customer_id=c.id, conversation_id=conv.id if conv else None)
    return _offer_draft(db, shop, v, may_send, c.display_name or phone)


def _old_customers(db: Session, shop: Shop, text: str, now: datetime, may_send: bool) -> dict[str, Any]:
    days, flat = 60, re.sub(r"\s+", " ", strip_accents(text).lower())
    m = re.search(r"(\d{1,4})\s*(ngay|tuan|thang|nam)\s*(?:\w+\s){0,3}?(?:chua|khong)|"
                  r"(?:chua|khong)\s(?:\w+\s){0,5}?(\d{1,4})\s*(ngay|tuan|thang|nam)", flat)
    offer_text = text
    if m:
        days = int(m[1] or m[3]) * _UNIT[m[2] or m[4]]
        number = m[1] or m[3]
        # The waiting time must not be read as the voucher's expiry.
        offer_text = re.sub(rf"(?i)\b{number}\s*(?:ngày|ngay|tuần|tuan|tháng|thang|năm|nam)\b", " ", text, count=1)
    if not 1 <= days <= 3650:
        raise vouchers.VoucherError("Số ngày chưa mua phải từ 1 đến 3650")
    o = read_offer(offer_text, shop, now)
    if "kind" not in o:
        return _reply(ASK_VALUE, "voucher_ask")
    o.setdefault("ends_at", vouchers.end_of_day(shop, now, winback.VOUCHER_DAYS))
    b, people = winback.draft(db, shop, days, o, now)
    if not people:
        winback.cancel(db, b)
        return _reply(f"Chưa có khách nào đã mua mà {days} ngày rồi chưa mua lại, nên em chưa tạo voucher.", "voucher_none")
    now_ok = sum(1 for p in people if p["why"] is None)
    sample = LoyaltyVoucher(value=0, gift="", max_discount=0, min_order=0)
    for key in winback.OFFER_KEYS:
        if o.get(key):
            setattr(sample, key, o[key])
    said = [f"Có {len(people)} khách đã mua nhưng {days} ngày chưa mua lại. Mỗi khách một mã riêng, dùng một lần: "
            f"{vouchers.offer(sample)}, {vouchers.terms(shop, sample)}."]
    if now_ok:
        said.append(f"• {now_ok} khách nhận tin ngay trong Messenger hoặc Instagram.")
    if now_ok < len(people):
        said.append(f"• {len(people) - now_ok} khách không nhắn tự động được (đa số vì đã quá 24 giờ, Facebook không cho). Em soạn sẵn tin có mã "
                    "để anh/chị gửi qua Zalo hoặc SMS, và Nana tự báo mã khi khách nhắn lại.")
    said.append("Nhắn «gửi» để em làm, «thôi» để hủy." if may_send
                else "Chưa gửi gì cả. Anh/chị mở Bán hàng › Chăm khách › Voucher và bấm Gửi.")
    return _reply("\n".join(said), "voucher_confirm", batch_id=b.id, customers=len(people), now=now_ok, say=["gửi", "thôi"])


def send_batch(db: Session, shop: Shop, b: LoyaltyBatch, now: datetime) -> dict[str, Any]:
    n = winback.send(db, shop, b, now)
    said = [f"Đã tạo {n['total']} voucher riêng."]
    if n["queued"]:
        said.append(f"Đang gửi cho {n['queued']} khách (từ 22 giờ đến 8 giờ sẽ chờ tới sáng).")
    if n["by_hand"]:
        said.append(f"{n['by_hand']} khách còn lại: mở Bán hàng › Chăm khách › Voucher, mục Kéo khách cũ, để chép tin gửi Zalo hoặc SMS.")
    return _reply(" ".join(said), "voucher_sent", batch_id=b.id, **n)


def apply_to_order(db: Session, shop: Shop, order_id: int, code: str, now: datetime) -> dict[str, Any]:
    order, v = db.get(ShopOrder, order_id), vouchers.by_code(db, shop.id, code)
    if order is None or order.shop_id != shop.id:
        raise vouchers.VoucherError(f"Không tìm thấy đơn #{order_id}")
    if v is None or v.status == "pending":
        raise vouchers.VoucherError(f"Không có mã {code.strip().upper()}")
    if order.status not in vouchers.OPEN_ORDER:
        raise vouchers.VoucherError(f"Đơn #{order_id} đã giao hoặc đã hủy nên không đổi giá được nữa")
    vouchers.apply(db, order, v, now)
    db.commit()
    return _reply(f"Đơn #{order.id}: {vouchers.applied_line(order, v)}", "voucher_applied", order_id=order.id, total=order.total_amount)


def _report_line(db: Session, shop: Shop, v: LoyaltyVoucher, now: datetime) -> str:
    s = vouchers.stats(db, [v])[v.id]
    why = vouchers.problem(db, v, now)
    return (f"{vouchers.line(shop, v)}. Đã dùng {s['uses']}{f'/{v.max_uses}' if v.max_uses else ''} lượt, giảm {format_vnd(s['discount'])}, "
            f"thu về {format_vnd(s['revenue'])} từ đơn hoàn thành"
            + (f", {format_vnd(s['pending'])} ở đơn chưa xong" if s["pending"] else "") + "." + (f" {why}." if why else ""))


def _list(db: Session, shop: Shop, now: datetime) -> dict[str, Any]:
    rows = db.query(LoyaltyVoucher).filter(LoyaltyVoucher.shop_id == shop.id, LoyaltyVoucher.source == "owner",
                                           LoyaltyVoucher.status == "active").order_by(LoyaltyVoucher.id.desc()).limit(10).all()
    said = [f"• {_report_line(db, shop, v, now)}" for v in rows]
    for b in db.query(LoyaltyBatch).filter(LoyaltyBatch.shop_id == shop.id, LoyaltyBatch.status == "sent").order_by(LoyaltyBatch.id.desc()).limit(3):
        s = winback.summary(db, shop, b)
        said.append(f"• Kéo khách cũ ({s['offer']}): {s['customers']} khách, {s['came_back']} khách đã quay lại mua, thu về {format_vnd(s['revenue'])} từ đơn hoàn thành"
                    + (f", {format_vnd(s['pending'])} ở đơn chưa xong." if s["pending"] else "."))
    if not said:
        return _reply(f"Shop chưa có voucher nào.\n{EXAMPLES}", "voucher_list", count=0)
    return _reply("Voucher của shop:\n" + "\n".join(said), "voucher_list", count=len(rows))


def _points(db: Session, shop: Shop, text: str, said: str, now: datetime) -> dict[str, Any] | None:
    phone = _PHONE.search(text)
    if phone:
        c = _find_customer(db, shop, clean_phone(phone[0]))
        points.sync(db, shop.id)
        name = c.display_name or clean_phone(phone[0])
        m = re.search(r"\b(cong|them|tang|tru|bot)(?: them)? (\d{1,7}) diem\b", said)
        if m:
            n = int(m[2]) * (-1 if m[1] in ("tru", "bot") else 1)
            conv = _chat_of(db, shop, c.id)
            have = points.adjust(db, shop.id, c.id, n, now, conv.id if conv else None)
            return _reply(f"Đã {'cộng' if n > 0 else 'trừ'} {abs(n)} điểm. {name} đang có {have} điểm.", "points_adjusted", points=have)
        have = points.balance(db, shop.id, c.id)
        return _reply(f"{name} đang có {have} điểm.", "points_balance", points=have)
    if re.search(r"\b(?:tat|dung|ngung|huy|bo)\b", said) and "tich diem" in said:
        points.configure(db, shop, now, enabled=False)
        return _reply("Đã tắt tích điểm. Điểm khách đang có vẫn được giữ, bật lại là dùng tiếp.", "points_off")
    if re.search(r"\b(?:bat|mo|tao|lam|lap|cai|dat|doi|sua|chinh|chay)\b", said) or re.search(r"\d \w* ?(?:duoc|=)|1 diem", said):
        flat = re.sub(r"\s+", " ", strip_accents(text).lower())
        earn = re.search(rf"({_MONEY})\s*(?:\w+\s){{0,2}}?(?:duoc|=|la|thanh|tich)\s*(?:1|mot)\s*diem", flat) or re.search(
            rf"(?:moi|mua|cu)\s*({_MONEY})", flat)
        worth = re.search(rf"(?:1|mot)\s*diem\s*(?:\w+\s){{0,3}}?(?:=|la|bang|duoc|tri gia|giam)?\s*({_MONEY}|\d{{3}}\s?(?:d|dong|vnd)\b)", flat)
        least = re.search(r"(?:doi|dung) (?:diem )?tu (\d{1,6}) diem|(?:toi thieu|it nhat) (\d{1,6}) diem", flat)
        p = points.configure(
            db, shop, now, enabled=True, vnd_per_point=_money(earn[1]) if earn else None,
            point_value=int(re.sub(r"\D", "", worth[1])) if worth and re.fullmatch(r"\d{3}\s?\w*", worth[1]) and not re.search(r"\dk|\d\s?(?:ng|tr)", worth[1])
            else _money(worth[1]) if worth else None,
            min_redeem=int(least[1] or least[2]) if least else None,
            include_past=True if re.search(r"don cu|truoc day|da mua|tu truoc", said) else None)
        return _reply(f"Đã bật tích điểm: {points.describe(p)}. Đơn chuyển sang Hoàn thành là khách được cộng điểm"
                      f"{', tính cả đơn cũ' if p.include_past else ''}. Khách nhắn «xem điểm» hoặc «đổi {p.min_redeem} điểm», Nana tự làm.",
                      "points_on", **points.program_dict(p))
    p = points.program(db, shop.id)
    if not p.enabled:
        return _reply("Shop chưa bật tích điểm. Nhắn «Bật tích điểm, mua 10k được 1 điểm, 1 điểm = 300đ» để bắt đầu.", "points_status")
    points.sync(db, shop.id)
    top = points.members(db, shop.id, 5)
    return _reply(f"Tích điểm đang bật: {points.describe(p)}.\n" + ("\n".join(f"• {m['name']}: {m['points']} điểm" for m in top) or "Chưa có khách nào có điểm."),
                  "points_status", members=top)


# ------------------------------------------------------------------------------- the conversation so far
def _last(db: Session, shop: Shop, role: str, skip: int = 0) -> str:
    row = db.query(ShopOwnerChat.text).filter(ShopOwnerChat.shop_id == shop.id, ShopOwnerChat.role == role).order_by(
        ShopOwnerChat.id.desc()).offset(skip).first()
    return row[0] if row else ""


def _just_offered(db: Session, shop: Shop) -> bool:
    return "Nhắn «gửi» để em làm" in _last(db, shop, "nana")


def _just_asked_value(db: Session, shop: Shop) -> bool:
    return _last(db, shop, "nana") == ASK_VALUE


def _owner_before(db: Session, shop: Shop) -> str:
    return _last(db, shop, "owner", 1)  # the newest one is the sentence being handled


def _rephrase(provider: Any, text: str) -> str:
    try:
        out = provider.complete_json(
            "Viết lại lệnh của chủ shop về voucher hoặc tích điểm thành đúng một câu theo mẫu bên dưới. Giữ nguyên mọi con số, mã và số "
            "điện thoại. Không thêm con số nào. Không hiểu thì trả chuỗi rỗng. Trả JSON {\"command\": str}.\n" + EXAMPLES,
            json.dumps({"lenh": text}, ensure_ascii=False))
    except Exception:  # noqa: BLE001
        return ""
    said = out.get("command") if isinstance(out, dict) else ""
    if not isinstance(said, str) or set(re.findall(r"\d+", said)) - set(re.findall(r"\d+", text)):
        return ""
    return said.strip()[:500]
