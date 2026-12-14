"""Address parsing + master-data resolution (pure functions, no network)."""

import pytest

from app.shop.shipping.address import (
    canonical_province, match_unit, parse_address, resolve_address, strip_unit_prefix,
)
from app.shop.shipping.base import Unit
from app.shop.shipping.mock import GHN_PROVINCES, GHN_WARDS

PROVINCES = [Unit(i, n, tuple(ext)) for i, (n, ext) in GHN_PROVINCES.items()]


def wards_of(pid: int) -> list[Unit]:
    return [Unit(i, n, (n.lower(),), pid) for i, n in GHN_WARDS[pid]]


@pytest.mark.parametrize("text,street,ward,province,district", [
    ("12 Lê Lợi, phường Bến Thành, quận 1, tphcm", "12 Lê Lợi", "phường Bến Thành", "Hồ Chí Minh", "quận 1"),
    ("12 Lê Lợi phường Bến Thành quận 1 hcm", "12 Lê Lợi", "phường Bến Thành", "Hồ Chí Minh", "quận 1"),
    ("45 Trần Duy Hưng, P. Trung Hòa, Q. Cầu Giấy, Hà Nội", "45 Trần Duy Hưng", "P. Trung Hòa", "Hà Nội", "Q. Cầu Giấy"),
    ("Thôn 3, Xã Hòa Vang, Đà Nẵng", "Thôn 3", "Xã Hòa Vang", "Đà Nẵng", ""),
    ("88 đường 3/2, phường 1, thành phố Vũng Tàu, tỉnh Bà Rịa - Vũng Tàu", "88 đường 3/2", "phường 1", "", "thành phố Vũng Tàu"),
    ("12-14 Lê Lợi, P. 1, Q.3, TP.HCM", "12-14 Lê Lợi", "P. 1", "Hồ Chí Minh", "Q.3"),
    ("10 Lê Lợi, Bến Thành, TP. Hồ Chí Minh, Việt Nam", "10 Lê Lợi, Bến Thành", "", "Hồ Chí Minh", ""),
])
def test_parse_address(text, street, ward, province, district):
    p = parse_address(text)
    assert (p.street, p.ward, p.legacy_district) == (street, ward, district)
    if province:
        assert p.province == province


def test_single_word_province_does_not_swallow_street_names():
    assert parse_address("123 Nguyễn Huệ").province == ""
    assert parse_address("123 Nguyễn Huệ, Huế").province == "Huế"
    assert parse_address("123 Nguyễn Huệ, tỉnh Thừa Thiên Huế").province == "Huế"


def test_legacy_province_maps_to_merged_province():
    assert canonical_province("Bình Dương") == "Hồ Chí Minh"
    assert canonical_province("tỉnh Bà Rịa - Vũng Tàu") == "Hồ Chí Minh"
    assert canonical_province("Quảng Nam") == "Đà Nẵng"
    assert canonical_province("Atlantis") == ""


def test_prefix_stripping_and_matching():
    assert strip_unit_prefix("tp ho chi minh") == "ho chi minh"
    assert strip_unit_prefix("phuong 1") == "1"
    assert strip_unit_prefix("p 10") == "10"
    wards = wards_of(1000001)
    hit, quality = match_unit("P.1", wards)
    assert quality == "exact" and [w.name for w in hit] == ["Phường 1"]
    hit, quality = match_unit("Phuong Ben Thanh", wards)  # accent-free
    assert quality == "exact" and hit[0].name == "Phường Bến Thành"
    hit, quality = match_unit("Phường Ben Thahn", wards)  # typo -> fuzzy, needs confirmation
    assert quality == "fuzzy" and hit[0].name == "Phường Bến Thành"


def test_resolve_with_master_data():
    res = resolve_address("12 Lê Lợi, phường Bến Thành, quận 1, tphcm", PROVINCES, wards_of)
    assert res.status == "resolved" and res.master_data
    assert res.province == {"id": 1000001, "name": "Hồ Chí Minh"}
    assert res.ward == {"id": 1003648, "name": "Phường Bến Thành"}
    assert res.street == "12 Lê Lợi" and res.legacy_district == "quận 1"


def test_resolve_ward_written_without_prefix_and_trailing_old_district():
    res = resolve_address("12 ngõ 5 Ruby City 3, Phúc Lợi, Long Biên, Hà Nội", PROVINCES, wards_of)
    assert res.status == "resolved"
    assert res.ward["name"] == "Phường Phúc Lợi"
    assert res.street == "12 ngõ 5 Ruby City 3" and res.legacy_district == "Long Biên"


def test_resolve_old_province_name_lands_in_merged_province():
    res = resolve_address("5 Y, phường Bến Thành, Bình Dương", PROVINCES, wards_of)
    assert res.status == "resolved" and res.province["name"] == "Hồ Chí Minh"


def test_unresolved_gives_candidates_for_the_owner_to_pick():
    res = resolve_address("1 Y, phường Không Tồn Tại, Hà Nội", PROVINCES, wards_of)
    assert res.status == "unresolved" and res.missing == ["ward"]
    assert {w["name"] for w in res.candidates["wards"]} >= {"Phường Ba Đình", "Phường Láng"}
    res = resolve_address("1 Y, Mars", PROVINCES, wards_of)
    assert res.status == "unresolved" and res.missing == ["province"] and len(res.candidates["provinces"]) == 4


def test_fuzzy_ward_is_ambiguous_until_confirmed():
    res = resolve_address("1 Y, phường Ben Thahn, Hồ Chí Minh", PROVINCES, wards_of)
    assert res.status == "ambiguous" and res.candidates["wards"][0]["name"] == "Phường Bến Thành"
    ok = resolve_address("1 Y, phường Ben Thahn, Hồ Chí Minh", PROVINCES, wards_of, {"ward_id": 1003648})
    assert ok.status == "resolved" and ok.ward["id"] == 1003648


def test_overrides_win_over_parsed_text():
    res = resolve_address("whatever", PROVINCES, wards_of,
                          {"province_id": 1000002, "ward_id": 1001003, "street": "9 Phố Huế"})
    assert res.status == "resolved" and res.province["name"] == "Hà Nội"
    assert res.ward["name"] == "Phường Láng" and res.street == "9 Phố Huế"


def test_text_only_carrier_without_master_data():
    ok = resolve_address("12 A, phường Bến Thành, tphcm", None, None)
    assert ok.status == "resolved" and not ok.master_data
    assert ok.province == {"id": None, "name": "Hồ Chí Minh"} and ok.ward["name"] == "phường Bến Thành"
    bad = resolve_address("12 A, Hà Nội", None, None)
    assert bad.status == "unresolved" and bad.missing == ["ward"]
