"""Vietnamese address parsing + matching against carrier master data.

Customers type one free-text line ("12 Lê Lợi, phường Bến Thành, quận 1, tphcm"). Carriers want a canonical
province and ward (the 2-level model since the 1 July 2025 merger: 34 provinces, no district tier). This module:

1. `parse_address` splits the line into street / ward / province (+ a legacy district hint that is dropped);
2. `resolve_address` matches province and ward against master data (`Unit` lists) and reports
   `resolved | ambiguous | unresolved` with candidates so the owner can confirm before a waybill is created.

Pure functions, no I/O: master data is passed in, so it is trivially testable and carrier-independent.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable

from ..textutil import normalize
from .base import Unit

# 34 provinces after the 2025 merger (Nghị quyết 202/2025/QH15). Master data from the carrier is authoritative;
# this list only lets carriers without a master-data API (GHTK) get a canonical province name.
PROVINCES_2025: tuple[str, ...] = (
    "Hà Nội", "Huế", "Lai Châu", "Điện Biên", "Sơn La", "Lạng Sơn", "Quảng Ninh", "Thanh Hóa", "Nghệ An",
    "Hà Tĩnh", "Cao Bằng", "Tuyên Quang", "Lào Cai", "Thái Nguyên", "Phú Thọ", "Bắc Ninh", "Hưng Yên",
    "Hải Phòng", "Ninh Bình", "Quảng Trị", "Đà Nẵng", "Quảng Ngãi", "Gia Lai", "Khánh Hòa", "Lâm Đồng",
    "Đắk Lắk", "Hồ Chí Minh", "Đồng Nai", "Tây Ninh", "Cần Thơ", "Vĩnh Long", "Đồng Tháp", "Cà Mau", "An Giang",
)
_EXTRA_ALIASES: dict[str, tuple[str, ...]] = {
    "Hồ Chí Minh": ("hcm", "tphcm", "sai gon", "saigon", "tp hcm", "ho chi minh city"),
    "Hà Nội": ("hn", "ha noi city"),
    "Huế": ("thua thien hue",),
}
# pre-merger province -> merged province (hint only; the carrier ward list decides)
LEGACY_PROVINCES: dict[str, str] = {
    "ba ria vung tau": "Hồ Chí Minh", "binh duong": "Hồ Chí Minh", "ha giang": "Tuyên Quang", "yen bai": "Lào Cai",
    "bac kan": "Thái Nguyên", "vinh phuc": "Phú Thọ", "hoa binh": "Phú Thọ", "bac giang": "Bắc Ninh",
    "thai binh": "Hưng Yên", "hai duong": "Hải Phòng", "ha nam": "Ninh Bình", "nam dinh": "Ninh Bình",
    "quang binh": "Quảng Trị", "quang nam": "Đà Nẵng", "kon tum": "Quảng Ngãi", "binh dinh": "Gia Lai",
    "phu yen": "Đắk Lắk", "ninh thuan": "Khánh Hòa", "binh thuan": "Lâm Đồng", "dak nong": "Lâm Đồng",
    "binh phuoc": "Đồng Nai", "long an": "Tây Ninh", "tien giang": "Đồng Tháp", "ben tre": "Vĩnh Long",
    "tra vinh": "Vĩnh Long", "soc trang": "Cần Thơ", "hau giang": "Cần Thơ", "bac lieu": "Cà Mau",
    "kien giang": "An Giang",
}

_PREFIX = re.compile(
    r"^(?:(?:thanh pho|tp|tinh|phuong|xa|dac khu|thi tran|thi xa|quan|huyen|tx|q|h|p|x)\.?\s+(?=\S)|[qhpx](?=\d))"
)
# Single-letter abbreviations only count when followed by '.' or a digit ("P.1", "Q3"): plain "Phúc Lợi" must not
# be read as "P" + "húc Lợi".
_WARD_PREFIX = re.compile(r"^(?:(?:phuong|xa|dac khu|thi tran)\s+|[px]\.\s*|[px](?=\d))(?=\S)")
_DISTRICT_PREFIX = re.compile(r"^(?:(?:quan|huyen|thi xa)\s+|(?:tx|[qh])\.\s*|[qh](?=\d))(?=\S)")
_PROVINCE_PREFIX = re.compile(r"^(?:(?:thanh pho|tinh)\s+|tp(?:\.\s*|\s+))(?=\S)")
_INLINE_WARD = re.compile(
    r"(?<![a-z0-9])(?:phuong|xa|dac khu|thi tran|p\.|x\.)\s*([a-z0-9]+(?: [a-z0-9]+){0,3}?)"
    r"(?=\s+(?:quan|huyen|thi xa|thanh pho|tp|tinh|q\.|h\.)(?![a-z])|\s*$)"
)
_INLINE_DISTRICT = re.compile(
    r"(?<![a-z0-9])(?:quan|huyen|thi xa|q\.|h\.)\s*(?:\d+|[a-z]+(?: [a-z]+)?)(?=\s*$|\s+(?:thanh pho|tp|tinh)\b)"
)


def strip_unit_prefix(norm: str) -> str:
    """'tp ho chi minh' -> 'ho chi minh', 'phuong 1' -> '1' (applies to already-normalized text)."""
    prev = None
    while prev != norm:
        prev, norm = norm, _PREFIX.sub("", norm, count=1)
    return norm.strip()


def _fold(s: str) -> str:
    """Accent-free lowercase that keeps `.` and `,` (so string positions line up with the NFC original)."""
    s = unicodedata.normalize("NFC", s).replace("đ", "d").replace("Đ", "D")
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").lower()
    return re.sub(r"[-\u2013\u2014]", " ", s)


@dataclass
class ParsedAddress:
    raw: str
    street: str = ""
    ward: str = ""
    province: str = ""
    legacy_district: str = ""


def _province_keys() -> list[tuple[str, str]]:
    """(normalized alias, canonical province) sorted longest alias first."""
    keys: list[tuple[str, str]] = []
    for p in PROVINCES_2025:
        keys.append((normalize(p), p))
        keys.extend((normalize(a), p) for a in _EXTRA_ALIASES.get(p, ()))
    keys.extend((k, v) for k, v in LEGACY_PROVINCES.items())
    return sorted(keys, key=lambda kv: -len(kv[0]))


_PROVINCE_KEYS = _province_keys()


def canonical_province(text: str) -> str:
    """Canonical (post-merger) province name for free text, or '' when unknown."""
    n = strip_unit_prefix(normalize(text))
    for key, canon in _PROVINCE_KEYS:
        if n == key:
            return canon
    return ""


def _split_province_tail(f: str) -> tuple[int, str] | None:
    """Locate a province at the very end of folded text. Returns (start index, canonical) or None.

    Single-word names ('hue') collide with street names ('Nguyễn Huệ'), so they need a comma boundary or an
    explicit 'tp./tỉnh' prefix; multi-word names and abbreviations ('ho chi minh', 'hcm') may follow a space.
    """
    body = re.sub(r"[\s,.]+$", "", f)
    body = re.sub(r"[\s,]+(?:viet nam|vietnam)$", "", body)
    for key, canon in _PROVINCE_KEYS:
        m = re.search(rf"(?:^|(?P<sep>[,;])\s*|\s)(?P<pre>(?:thanh pho|tp|tinh)\.?\s*)?{re.escape(key)}$", body)
        if not m:
            continue
        explicit = bool(m.group("pre")) or m.group("sep") is not None or m.start() == 0
        if " " in key or key in ("hcm", "tphcm", "hn") or explicit:
            start = m.start("pre") if m.group("pre") else m.end() - len(key)
            return start, canon
    return None


def parse_address(text: str) -> ParsedAddress:
    t = unicodedata.normalize("NFC", text or "")
    t = re.sub(r"\s+[-\u2013\u2014]\s+", " ", t)  # "Bà Rịa - Vũng Tàu" -> "Bà Rịa Vũng Tàu"
    t = re.sub(r"\s+", " ", t).strip(" ,;.")
    out = ParsedAddress(raw=t)
    if not t:
        return out
    f = _fold(t)
    tail = _split_province_tail(f)
    rest_end = len(t)
    if tail:
        rest_end = tail[0]
        out.province = tail[1]
    rest, rest_f = t[:rest_end].rstrip(" ,;."), f[:rest_end].rstrip(" ,;.")

    if "," in rest:
        segs = [(s.strip(), _fold(s).strip()) for s in rest.split(",") if s.strip()]
        street: list[str] = []
        for s, sf in segs:
            if not out.ward and _WARD_PREFIX.match(sf) and not out.legacy_district:
                out.ward = s
            elif (_DISTRICT_PREFIX.match(sf) or _PROVINCE_PREFIX.match(sf)) and (out.ward or street):
                out.legacy_district = s
            elif _WARD_PREFIX.match(sf) and out.ward:
                out.legacy_district = out.legacy_district or s
            else:
                street.append(s)
        out.street = ", ".join(street)
        return out

    m = _INLINE_WARD.search(rest_f)
    if m:
        out.ward = rest[m.start():m.end()].strip()
        out.street = rest[:m.start()].strip(" ,;.")
        after = rest_f[m.end():]
        d = _INLINE_DISTRICT.search(after)
        if d:
            out.legacy_district = rest[m.end():][d.start():d.end()].strip()
        return out
    d = _INLINE_DISTRICT.search(rest_f)
    if d:
        out.legacy_district = rest[d.start():d.end()].strip()
        rest = rest[:d.start()].strip(" ,;.")
    out.street = rest
    return out


# --------------------------------------------------------------------------- matching
def _keys(u: Unit) -> set[str]:
    ks = {strip_unit_prefix(normalize(u.name))}
    ks.update(strip_unit_prefix(normalize(a)) for a in u.aliases)
    return {k for k in ks if k}


def match_unit(query: str, units: list[Unit], limit: int = 5) -> tuple[list[Unit], str]:
    """(matches, quality). quality: 'exact' | 'fuzzy' | 'none'. Exact = normalized equality (prefix-insensitive)."""
    q = strip_unit_prefix(normalize(query))
    if not q or not units:
        return [], "none"
    exact = [u for u in units if q in _keys(u)]
    if exact:
        return exact[:limit], "exact"
    index: dict[str, Unit] = {}
    for u in units:
        for k in _keys(u):
            index.setdefault(k, u)
    close = difflib.get_close_matches(q, list(index), n=limit, cutoff=0.8)
    seen: list[Unit] = []
    for k in close:
        if index[k] not in seen:
            seen.append(index[k])
    return seen, ("fuzzy" if seen else "none")


def _u(u: Unit) -> dict[str, Any]:
    return {"id": u.id, "name": u.name}


@dataclass
class Resolution:
    status: str  # resolved | ambiguous | unresolved
    province: dict[str, Any] | None = None
    ward: dict[str, Any] | None = None
    street: str = ""
    legacy_district: str = ""
    missing: list[str] = field(default_factory=list)
    candidates: dict[str, list[dict[str, Any]]] = field(default_factory=lambda: {"provinces": [], "wards": []})
    master_data: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status, "province": self.province, "ward": self.ward, "street": self.street,
            "legacy_district": self.legacy_district, "missing": self.missing, "candidates": self.candidates,
            "master_data": self.master_data,
        }


def resolve_address(
    text: str,
    provinces: list[Unit] | None,
    wards_of: Callable[[int], list[Unit]] | None,
    overrides: dict[str, Any] | None = None,
) -> Resolution:
    """Resolve `text` (plus explicit owner `overrides`: province/ward names or ids, street) to canonical units.

    With master data (`provinces` and `wards_of` given) names and ids come from the carrier. Without it
    (GHTK) the province is canonicalised against the static 2025 list and the ward is passed through as text.
    """
    ov = overrides or {}
    parsed = parse_address(text)
    street = str(ov.get("street") or parsed.street).strip()
    res = Resolution(status="unresolved", street=street, legacy_district=parsed.legacy_district,
                     master_data=bool(provinces))
    prov_q = str(ov.get("province") or parsed.province)
    ward_q = str(ov.get("ward") or parsed.ward)

    if not provinces:  # text-only carrier
        canon = canonical_province(prov_q) if prov_q else ""
        ward_name = ward_q.strip()
        if canon:
            res.province = {"id": None, "name": canon}
        else:
            res.missing.append("province")
        if ward_name:
            res.ward = {"id": None, "name": ward_name}
        else:
            res.missing.append("ward")
            # Without master data we cannot tell ward from old district: offer the trailing segments to pick from.
            parts = [x.strip() for x in street.split(",") if x.strip()]
            res.candidates["wards"] = [{"id": None, "name": x} for x in parts[1:]]
        res.status = "resolved" if not res.missing else "unresolved"
        return res

    prov: Unit | None = None
    if ov.get("province_id") is not None:
        prov = next((p for p in provinces if p.id == ov["province_id"]), None)
    if prov is None and prov_q:
        hint = canonical_province(prov_q)  # old province names map to the merged one
        matches, _ = match_unit(hint or prov_q, provinces)
        if len(matches) == 1:
            prov = matches[0]
        elif matches:
            res.candidates["provinces"] = [_u(p) for p in matches]
            res.status = "ambiguous"
            res.missing.append("province")
            return res
    if prov is None:
        res.missing.append("province")
        res.candidates["provinces"] = [_u(p) for p in provinces]
        return res
    res.province = _u(prov)

    wards = wards_of(prov.id) if (wards_of and prov.id is not None) else []
    ward: Unit | None = None
    if ov.get("ward_id") is not None:
        ward = next((w for w in wards if w.id == ov["ward_id"]), None)
    if ward is None and not ward_q and wards:  # "…, Bến Thành, Hồ Chí Minh": ward written without a prefix
        parts = [s.strip() for s in street.split(",") if s.strip()]
        for i in range(len(parts) - 1, 0, -1):
            hit, quality = match_unit(parts[i], wards)
            if quality == "exact" and len(hit) == 1:
                ward = hit[0]
                res.street = ", ".join(parts[:i])
                res.legacy_district = res.legacy_district or ", ".join(parts[i + 1:])  # trailing old district
                break
    if ward is None and ward_q:
        matches, quality = match_unit(ward_q, wards)
        if len(matches) == 1 and quality == "exact":
            ward = matches[0]
        elif matches:
            res.candidates["wards"] = [_u(w) for w in matches]
            res.status = "ambiguous"
            res.missing.append("ward")
            return res
    if ward is None:
        res.missing.append("ward")
        res.candidates["wards"] = [_u(w) for w in wards[:200]]
        return res
    res.ward = _u(ward)
    res.status = "resolved"
    return res
