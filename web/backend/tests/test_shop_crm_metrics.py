"""Pure unit tests for the CRM/dashboard metrics (no DB, no HTTP)."""

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.shop.crm import metrics as m
from app.shop.crm.customers import Stats, segments_for
from app.shop.crm.export import safe_cell
from app.shop.crm.records import (ConvRec, MsgRec, OrderRec, build_order_rec, norm_payment_status, norm_phone,
                                  norm_shipping_status)
from app.shop.models import ShopOrder

UTC = timezone.utc
D = date(2026, 12, 10)


def at(day: int, hour: int = 12, minute: int = 0, month: int = 12) -> datetime:
    """UTC instant; hour 12 UTC = 19:00 Vietnam, same calendar day."""
    return datetime(2026, month, day, hour, minute, tzinfo=UTC)


def order(oid, day, total=100_000, status="completed", channel="messenger", key="c:1", items=None, **kw) -> OrderRec:
    return OrderRec(id=oid, created_at=kw.pop("created_at", at(day)), status=status, total=total, channel=channel,
                    customer_key=key, items=items or [], **kw)


def test_buckets_cover_range_and_align():
    assert m.bucket_starts(date(2026, 12, 8), date(2026, 12, 10), "day") == [date(2026, 12, 8), date(2026, 12, 9), D]
    wk = m.bucket_starts(date(2026, 12, 9), date(2026, 12, 21), "week")  # 2026-12-09 is a Wednesday
    assert wk == [date(2026, 12, 7), date(2026, 12, 14), date(2026, 12, 21)]
    mo = m.bucket_starts(date(2026, 11, 20), date(2027, 1, 3), "month")
    assert mo == [date(2026, 11, 1), date(2026, 12, 1), date(2027, 1, 1)]


def test_vietnam_day_boundary_is_used_for_bucketing():
    late = order(1, 10, created_at=datetime(2026, 12, 10, 18, 30, tzinfo=UTC))  # 01:30 on the 11th in Vietnam
    series = m.revenue_series([late], date(2026, 12, 10), date(2026, 12, 11))
    assert [(s["bucket"], s["orders"]) for s in series] == [("2026-12-10", 0), ("2026-12-11", 1)]


def test_totals_exclude_canceled_and_compute_aov():
    rows = [order(1, 10, 100_000), order(2, 10, 300_000), order(3, 10, 999_000, status="canceled"), order(4, 1, 50_000)]
    t = m.totals(rows, D, D)
    assert t == {"revenue": 400_000, "orders": 2, "avg_order_value": 200_000, "canceled_orders": 1}
    assert m.totals([], D, D)["avg_order_value"] == 0


def test_revenue_series_is_zero_filled_and_split_by_channel():
    rows = [order(1, 9, 100_000, channel="messenger"), order(2, 9, 50_000, channel="shopee"), order(3, 11, 70_000)]
    s = m.revenue_series(rows, date(2026, 12, 9), date(2026, 12, 11))
    assert [x["revenue"] for x in s] == [150_000, 0, 70_000]
    assert s[0]["by_channel"] == {"messenger": {"revenue": 100_000, "orders": 1}, "shopee": {"revenue": 50_000, "orders": 1}}
    weekly = m.revenue_series(rows, date(2026, 12, 7), date(2026, 12, 13), "week")
    assert len(weekly) == 1 and weekly[0]["orders"] == 3


def test_channel_breakdown_and_conversion_use_active_conversations():
    convs = [ConvRec(1, "messenger", at(9)), ConvRec(2, "messenger", at(9)), ConvRec(3, "zalo_oa", at(9)),
             ConvRec(4, "messenger", at(1))]
    msgs = [MsgRec(4, "customer", at(10))]  # old conversation, customer wrote in range => active
    rows = [order(1, 10, 200_000, conversation_id=1), order(2, 10, 100_000, channel="shopee"),
            order(3, 10, 90_000, conversation_id=4, key="c:9")]
    active = m.active_conversations(convs, msgs, D, D)
    assert active == {4}
    wide = m.active_conversations(convs, msgs, date(2026, 12, 9), D)
    assert wide == {1, 2, 3, 4}
    conv = m.conversion(rows, wide, date(2026, 12, 9), D)
    assert conv == {"conversations": 4, "converted": 2, "conversion_rate": 50.0}
    ch = {c["channel"]: c for c in m.by_channel(rows, convs, wide, date(2026, 12, 9), D)}
    assert ch["messenger"]["conversations"] == 3 and ch["messenger"]["converted"] == 2
    assert ch["messenger"]["conversion_rate"] == pytest.approx(66.7, abs=0.1)
    assert ch["zalo_oa"]["orders"] == 0 and ch["zalo_oa"]["conversations"] == 1
    assert ch["shopee"]["revenue"] == 100_000 and ch["shopee"]["conversations"] == 0
    assert sum(c["revenue_share_pct"] for c in ch.values()) == pytest.approx(100, abs=0.2)


def test_top_products_rank_by_revenue_then_qty():
    rows = [order(1, 10, items=[{"name": "A", "qty": 2, "unit_price": 50_000}, {"name": "B", "qty": 1, "unit_price": 300_000}]),
            order(2, 10, items=[{"name": "A", "qty": 1, "unit_price": 50_000}, {"name": "", "qty": 5}]),
            order(3, 10, status="canceled", items=[{"name": "C", "qty": 9, "unit_price": 1_000_000}])]
    top = m.top_products(rows, D, D)
    assert [t["name"] for t in top] == ["B", "A"]
    assert top[1] == {"name": "A", "qty": 3, "revenue": 150_000, "orders": 2}
    assert len(m.top_products(rows, D, D, limit=1)) == 1


def test_new_vs_returning_depends_on_history_before_the_range():
    rows = [order(1, 1, key="c:1"), order(2, 10, key="c:1", total=200_000), order(3, 10, key="c:2", total=100_000),
            order(4, 11, key="c:2", total=50_000), order(5, 10, key="", total=70_000),
            order(6, 10, key="c:3", total=10, status="canceled")]
    r = m.new_vs_returning(rows, D, date(2026, 12, 11))
    assert r["new_customers"] == 1 and r["returning_customers"] == 1
    assert r["new_revenue"] == 150_000 and r["returning_revenue"] == 200_000 and r["repeat_rate"] == 50.0


def test_receivables_only_count_known_unpaid_and_cod():
    rows = [order(1, 1, 500_000, payment_status="unpaid"), order(2, 2, 300_000, payment_status="cod"),
            order(3, 3, 400_000, payment_status="partial", paid_amount=100_000), order(4, 4, 900_000, payment_status="paid", paid_amount=900_000),
            order(5, 5, 250_000), order(6, 6, 800_000, payment_status="unpaid", status="canceled")]
    r = m.receivables(rows)
    assert (r["unpaid_orders"], r["unpaid_amount"]) == (2, 800_000)
    assert (r["cod_orders"], r["cod_amount"]) == (1, 300_000)
    assert r["total_outstanding"] == 1_100_000 and r["unknown_payment_orders"] == 1


def test_vietqr_received_is_by_paid_date_not_order_date():
    rows = [order(1, 1, 500_000, payment_status="paid", payment_method="vietqr", paid_amount=500_000, paid_at=at(10)),
            order(2, 10, 200_000, payment_status="paid", payment_method="vietqr", paid_amount=200_000, paid_at=at(11)),
            order(3, 10, 150_000, payment_status="paid", payment_method="cod", paid_amount=150_000, paid_at=at(10))]
    p = m.payments_received(rows, D, D)
    assert (p["vietqr_received_amount"], p["vietqr_received_count"]) == (500_000, 1)
    assert p["total_received_amount"] == 650_000
    assert {x["method"] for x in p["by_method"]} == {"vietqr", "cod"}


def test_shipping_counts_include_inferred_flag():
    rows = [order(1, 10, shipping_status="in_transit"), order(2, 10, shipping_status="delivered"),
            order(3, 10, shipping_status="pending", shipping_inferred=True), order(4, 10, status="canceled", shipping_status="pending")]
    s = m.shipping_counts(rows, D, D)
    assert s["counts"] == {"in_transit": 1, "delivered": 1, "pending": 1} and s["total"] == 3 and s["inferred"] == 1


def test_bot_stats_split_auto_vs_human_and_response_times():
    t = at(10, 3)
    msgs = [MsgRec(1, "customer", t), MsgRec(1, "customer", t + timedelta(seconds=1)), MsgRec(1, "bot", t + timedelta(seconds=4)),
            MsgRec(1, "customer", t + timedelta(minutes=10)), MsgRec(1, "owner", t + timedelta(minutes=40)),
            MsgRec(2, "customer", t), MsgRec(2, "bot", t + timedelta(seconds=2)),
            MsgRec(3, "customer", at(1)), MsgRec(3, "bot", at(1, 12, 1))]  # out of range
    b = m.bot_stats(msgs, D, D)
    assert b["customer_messages"] == 4 and b["bot_replies"] == 2 and b["human_replies"] == 1
    assert b["auto_rate"] == pytest.approx(66.7, abs=0.1)
    assert b["response_time"]["bot"] == {"n": 2, "median_seconds": 3.0, "avg_seconds": 3.0}
    assert b["response_time"]["human"] == {"n": 1, "median_seconds": 1800.0, "avg_seconds": 1800.0}
    empty = m.bot_stats([], D, D)
    assert empty["auto_rate"] == 0.0 and empty["response_time"]["bot"]["median_seconds"] is None


def test_delta_and_previous_range():
    assert m.delta_pct(150, 100) == 50.0 and m.delta_pct(5, 0) is None
    assert m.previous_range(date(2026, 12, 8), date(2026, 12, 14)) == (date(2026, 12, 1), date(2026, 12, 7))


def test_segments():
    now = at(14)
    base = dict(first_seen=now - timedelta(days=200), last_activity=now - timedelta(days=2))
    assert segments_for(Stats(**base), now) == ["lead"]
    assert segments_for(Stats(orders=1, ltv=100, first_seen=now - timedelta(days=3), last_activity=now), now) == ["new"]
    seg = segments_for(Stats(orders=3, ltv=6_000_000, outstanding=10, **base), now)
    assert seg == ["returning", "vip", "unpaid"]
    assert segments_for(Stats(orders=2, ltv=10, first_seen=now - timedelta(days=90), last_activity=now - timedelta(days=45)), now) == ["returning", "inactive"]
    assert "inactive" not in segments_for(Stats(first_seen=now - timedelta(days=90), last_activity=now - timedelta(days=45)), now)
    assert "vip" not in segments_for(Stats(orders=1, ltv=6_000_000, **base), now, vip_min=0)


def test_normalizers_accept_synonyms_and_bad_input():
    assert norm_payment_status("Awaiting Payment") == "unpaid" and norm_payment_status("???") == ""
    assert norm_shipping_status("Ready-To-Pick") == "packed" and norm_shipping_status("delivery_failed") == "failed"
    assert norm_phone("+84 912 345 678") == "0912345678" and norm_phone("12") == ""


def test_order_rec_tolerates_missing_and_prefers_native_fields():
    o = ShopOrder(id=1, shop_id=1, status="shipping", source="messenger", total_amount=300_000, items_json="not json",
                  created_at=at(10), phone="0912345678")
    plain = build_order_rec(o, None, None)
    assert plain.channel == "messenger" and plain.items == [] and plain.payment_status == ""
    assert plain.shipping_status == "in_transit" and plain.shipping_inferred
    ext = SimpleNamespace(channel="", payment_status="unpaid", payment_method="vietqr", paid_amount=None, paid_at=None,
                          shipping_status="packed", carrier="GHN", tracking_code="X1", shipped_at=None)
    assert build_order_rec(o, ext, None).payment_status == "unpaid"
    o.channel, o.payment_status, o.shipping_status = "TikTok Shop", "paid", "delivered"  # columns another module might add
    rec = build_order_rec(o, ext, None)
    assert rec.channel == "tiktok_shop" and rec.payment_status == "paid" and rec.paid_amount == 300_000
    assert rec.shipping_status == "delivered" and not rec.shipping_inferred and rec.carrier == "GHN"
    o.payment_method = "COD"
    o.payment_status = None
    assert build_order_rec(o, None, None).payment_status == "cod"


def test_csv_cells_are_defused_against_formula_injection():
    assert safe_cell("=HYPERLINK(\"http://x\")") == "'=HYPERLINK(\"http://x\")"
    assert safe_cell("+84") == "'+84" and safe_cell("Lan") == "Lan" and safe_cell(5) == 5
