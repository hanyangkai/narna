# Nana Shop — CRM & business dashboard API

Built-in CRM and "Tổng quan kinh doanh" dashboard for shop owners. These JSON endpoints are what the web
UI (`/shop?tab=business`, `/shop?tab=customers`) uses, and they are the contract the iOS app should render.

- Code: `web/backend/app/shop/crm/` · UI: `web/frontend/src/pages/shop/{DashboardTab,CustomersTab}.tsx`
- Base URL: `https://<api-host>/v1/shop` · Auth: `Authorization: Bearer uap_live_…` (same API key as the rest of `/v1/shop`)
- Everything is scoped to a shop the key's organisation owns; other shops return `404`.
- Money is an integer number of VND (`currency: "VND"`). Timestamps are ISO-8601 UTC (`2026-12-14T02:26:00+00:00`).
  **Calendar days, weeks and months are Vietnam local time (UTC+7, `Asia/Ho_Chi_Minh`)**, weeks start on Monday.
- Errors: `{"detail": "..."}` with `401` (bad key), `404` (not yours / not found), `409` (e.g. demo data in live mode), `422` (bad input).

## Stability rules (for iOS)

1. The dashboard payload carries `schema_version` (currently `1`). Within a version fields are only **added**, never
   renamed, removed or retyped. Ignore unknown fields.
2. Enumerations (`segments`, event `type`, payment/shipping statuses, channel keys) may grow. Render unknown values
   with a generic fallback (show the raw key).
3. Strings named `title`/`detail`/`display_name` in timeline events are Vietnamese display text for convenience; use
   the machine fields (`type`, `status`, `amount`, `order_id`, …) for logic.
4. Missing optional data is `null` or absent, never an error: payment, shipping and channel fields come from several
   sources (see [Data sources](#data-sources-and-tolerance)).

## Endpoints

All paths below are relative to `/v1/shop/shops/{shop_id}`.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/dashboard` | All dashboard metrics for a date range |
| GET | `/crm/customers` | Customer list with segments, tags, LTV |
| GET | `/crm/customers/{id}` | One profile: identities, notes, reminders, recent orders |
| GET | `/crm/customers/{id}/timeline` | Unified activity timeline (paged, newest first) |
| PATCH | `/crm/customers/{id}` | Edit `display_name` and manual `tags` |
| POST | `/crm/customers/{id}/merge` | Manually merge another profile into this one |
| DELETE | `/crm/customers/{id}` | Privacy erasure of a customer |
| POST | `/crm/customers/{id}/notes` · DELETE `/crm/customers/{id}/notes/{note_id}` | Owner notes |
| POST | `/crm/customers/{id}/reminders` | Create a follow-up reminder |
| PATCH / DELETE | `/crm/reminders/{id}` | Mark done / reschedule / delete |
| GET | `/crm/reminders?status=open\|due\|done` | Follow-ups across all customers |
| PATCH | `/crm/orders/{order_id}` | Record payment / shipping facts for an order |
| GET | `/crm/followups` | Who to message next: one reason per customer, products asked about, suggested text, whether the chat can still be messaged |
| POST | `/crm/followups/send` | Send the owner-approved text once through the customer's chat (`customer_id`, `key`, `text`) |
| POST | `/crm/followups/send-batch` | Send up to 20 approved texts one after another (`items: [{customer_id, key, text}]`); returns `sent` / `skipped` / `failed` per row |
| GET | `/crm/followups/history` | Send log: who approved, manual or automatic, result, platform error |
| GET / PUT | `/crm/followup-settings` | `auto_on`: automatic follow-ups, off by default; owner or manager only |
| POST | `/crm/followups/done` | Drop a suggestion that was handled another way |
| GET | `/crm/export/customers.csv` | CSV export of customers |
| GET | `/crm/export/orders.csv` | CSV export of orders |
| POST / DELETE | `/crm/demo-data` | Mock mode only: load / remove clearly-fake fixture data |

### `GET /dashboard`

Query: `from`, `to` (`YYYY-MM-DD`, Vietnam time, inclusive; default = last 30 days, max 400 days),
`granularity` = `day` (default) \| `week` \| `month`.

```jsonc
{
  "schema_version": 1,
  "shop_id": 1, "generated_at": "2026-12-14T02:40:00+00:00",
  "mode": "mock",                        // "mock" | "live"
  "currency": "VND", "timezone": "Asia/Ho_Chi_Minh",
  "range": { "from": "2026-11-15", "to": "2026-12-14", "days": 30, "granularity": "day",
             "previous": { "from": "2026-10-16", "to": "2026-11-14" } },   // equal-length period used for deltas
  "is_empty": false,                     // true when the shop has no conversations and no orders at all
  "kpis": {
    "revenue": 89100000, "orders": 92, "avg_order_value": 968800, "canceled_orders": 6,
    "conversations": 135, "converted": 62, "conversion_rate": 45.9,
    "new_customers": 38, "returning_customers": 36, "new_revenue": 55100000, "returning_revenue": 34000000,
    "repeat_rate": 48.6, "new_contacts": 111,
    "previous": { /* same keys, for the previous range */ },
    "delta_pct": { "revenue": 5.0, "orders": 4.5, "avg_order_value": 0.4,
                   "conversion_rate": 1.1, "new_customers": null, "returning_customers": 12.0 }  // null = no baseline
  },
  "series": [   // one entry per bucket, zero-filled; `bucket` = first day of the bucket (Mon for weeks, 1st for months)
    { "bucket": "2026-11-15", "revenue": 1200000, "orders": 2,
      "by_channel": { "messenger": { "revenue": 900000, "orders": 1 }, "shopee": { "revenue": 300000, "orders": 1 } } }
  ],
  "by_channel": [
    { "channel": "messenger", "revenue": 42100000, "orders": 47, "avg_order_value": 895400, "revenue_share_pct": 47.2,
      "conversations": 114, "converted": 41, "conversion_rate": 36.0 }
  ],
  "conversion": { "conversations": 135, "converted": 62, "conversion_rate": 45.9 },
  "top_products": [ { "name": "Hộp quà Tết mẫu F", "qty": 41, "revenue": 40600000, "orders": 28 } ],   // top 10 by revenue
  "customers": { "new_customers": 38, "returning_customers": 36, "new_revenue": 55100000,
                 "returning_revenue": 34000000, "repeat_rate": 48.6 },
  "receivables": {          // snapshot as of now, NOT limited to the range
    "unpaid_orders": 9, "unpaid_amount": 7600000, "cod_orders": 13, "cod_amount": 10600000,
    "total_outstanding": 18200000, "unknown_payment_orders": 0, "oldest_unpaid_at": "2026-09-25T17:23:44+00:00" },
  "payments": {             // money received, by payment date, within the range
    "vietqr_received_amount": 35200000, "vietqr_received_count": 31,
    "total_received_amount": 84400000, "total_received_count": 78,
    "by_method": [ { "method": "vietqr", "amount": 35200000, "count": 31 } ] },
  "shipping": { "counts": { "delivered": 76, "in_transit": 14 }, "total": 92, "inferred": 0 },
  "bot": {
    "customer_messages": 228, "bot_replies": 185, "human_replies": 43, "auto_rate": 81.1, "needs_human_now": 3,
    "response_time": { "bot":   { "n": 185, "median_seconds": 3.0,  "avg_seconds": 41.4 },
                       "human": { "n": 40,  "median_seconds": 1320.0, "avg_seconds": 1480.7 } } },   // null when n = 0
  "quota": { "period": "2026-12", "used": 107, "limit": 3000, "remaining": 2893, "percent": 3.6,
             "exhausted": false, "plan": "pro" },
  "quota_history": [ { "period": "2026-11", "ai_replies": 94 } ],   // last 6 months with usage
  "followups": { "open": 9, "due": 3 }
}
```

#### Metric definitions

| Metric | Definition |
| --- | --- |
| Revenue | Sum of `total_amount` of all **non-canceled** orders created in the range ("booked"). Collected money is reported separately in `payments`. |
| Orders / AOV | Count of those orders; AOV = revenue ÷ orders (rounded). `canceled_orders` is reported on its own. |
| By channel | Same revenue/orders split by order channel (`messenger`, `instagram`, `zalo_oa`, `threads`, `tiktok_shop`, `shopee`, `lazada`, …). |
| Conversations | Conversations that were **opened in the range or where the customer wrote in the range** (a customer's conversation persists across orders, so returning buyers count too). Bot playground chats are excluded everywhere. |
| Conversion rate | Conversations (above) that have ≥ 1 non-canceled order created in the range ÷ conversations. Marketplace orders have no conversation and are excluded from the rate (but still counted in revenue). Also given per channel. |
| New vs returning customers | Buyers with ≥ 1 non-canceled order in the range. **Returning** = they had a non-canceled order before the range start; otherwise **new**. `repeat_rate` = returning ÷ buyers. Customers are matched through the CRM profile (merged across channels), falling back to phone. Orders with no identity (erased customers) are skipped here but still counted in revenue. |
| `new_contacts` | CRM profiles first seen (first message or order) in the range, including people who never bought. |
| Top products | Sum over order items (`qty × unit_price`) of non-canceled orders in range, ranked by revenue then quantity. |
| Receivables | Non-canceled orders with payment status `unpaid` / `partial` (amount still due) and `cod` (cash on delivery not yet collected). Orders with **no payment information** are never guessed as unpaid; they are counted in `unknown_payment_orders`. |
| VietQR received | Sum of `paid_amount` of orders whose payment method is `vietqr`, bucketed by `paid_at` (falls back to order date). This is customer money for the shop's orders — it is separate from Nana's own subscription invoices (`/billing/invoices`). |
| Shipping counts | Non-canceled orders in range by shipping status. When an order has no shipping record the status is **inferred** from the order status (`new`/`confirmed` → `pending`, `shipping` → `in_transit`, `completed` → `delivered`); `inferred` says how many were. |
| Bot reply stats | In-range messages by role. `auto_rate` = bot ÷ (bot + owner). Response time = from the first customer message of a burst to the next bot/owner reply (reply must be in range), reported separately for bot and human. |
| Quota | Current month's AI replies vs the plan limit (same numbers as the plan screen), plus recent history. |
| Follow-ups | Open reminders and how many are already due. |

### `GET /crm/followups`

Built from stored chats and orders only; this call sends nothing. Reasons, in the order they
are checked: `waiting` (handed to a person, no answer yet), `draft` (order started, 2 hours to 7 days quiet), `asked`
(asked, no order in 30 days), `unpaid` (1 to 30 days), `aftercare` (delivered, ordered 3 to 14 days ago), `rebuy`
(30 days after the last order, or the customer's own rhythm from three orders on).

Left out: customers tagged `Không nhắn`, customers who asked the shop to stop, those who said they no longer want to
buy (for `draft` and `asked`), and marketplace orders. A handled suggestion returns only when a newer message or order
creates a new `key`. Sending a follow-up does not pause the bot, except for `waiting`.

Rules checked again right before every send, by hand or automatic:

* Standard messages inside the free window only (Messenger / Instagram 24 h, Zalo 48 h after the customer's last
  direct message; a comment does not open it). Message tags and paid Zalo messages are never used here.
* One follow-up per customer per 24 hours, shared with the follow-up steps, bulk messages and vouchers of
  `app/shop/care`. Answers to `waiting` customers are not follow-ups: they are neither held back nor counted. The steps
  of one care sequence keep the owner's own timing among themselves.
* Batches pause 0.5 s between messages; automatic messages of one shop go at least 10 s apart.

Automatic sending (`crm/autofollow.py`, `auto_on`) covers `draft` and `asked` only, for customers who wrote after it was
switched on: one per conversation for good, never while a person handles the chat, never 21:00-08:00 Vietnam time (it
waits for the morning if the window is still open then, otherwise it is dropped and logged). The text is the suggested
one, filled from the shop's own data without a model call. It goes out as the AI, so it uses one AI reply when it is
delivered and stops when the quota is used up. A failed one is not retried; the suggestion stays for the owner.

### `GET /crm/customers`

Query: `segment` (`new` \| `returning` \| `vip` \| `unpaid` \| `inactive` \| `lead`), `tag` (exact manual tag),
`q` (name / phone digits / handle, accent-insensitive), `sort` (`ltv` default \| `orders` \| `recent` \| `name`),
`limit` (1–200, default 50), `offset`, `vip_min` (VND, default 5 000 000), `inactive_days` (default 30).

```json
{
  "total": 4,
  "segment_counts": { "new": 101, "returning": 62, "vip": 4, "unpaid": 22, "inactive": 46, "lead": 217 },
  "limit": 50, "offset": 0,
  "thresholds": { "vip_min": 5000000, "inactive_days": 30, "new_days": 30 },
  "customers": [{
    "id": 348, "display_name": "Phúc (mẫu) 150", "phone": "0900000150",
    "channels": ["lazada", "shopee"], "tags": ["Khách quen"], "segments": ["returning", "vip"],
    "orders": 3, "canceled_orders": 1, "ltv": 6988000, "avg_order_value": 2329333,
    "collected": 6988000, "outstanding": 0,
    "first_seen_at": "2026-09-22T13:57:52+00:00", "last_activity_at": "2026-12-03T15:52:31+00:00",
    "last_order_at": "2026-12-03T15:52:31+00:00",
    "open_reminders": 1, "due_reminders": 0, "next_reminder_at": "2026-12-15T02:00:00+00:00"
  }]
}
```

`segment_counts` ignores the `segment`/`q`/`tag` filters (always whole-shop) so the UI can show chip badges.

**Segments** (a customer can be in several):

| Segment | Rule |
| --- | --- |
| `lead` | No non-canceled order yet |
| `new` | First seen within the last 30 days and ≤ 1 order |
| `returning` | ≥ 2 non-canceled orders |
| `vip` | Lifetime value ≥ `vip_min` |
| `unpaid` | Outstanding unpaid/COD amount > 0 |
| `inactive` | Has bought before and no activity (message or order) for `inactive_days`+ days |

**Lifetime value (`ltv`)** = sum of non-canceled order totals across all of the customer's merged identities.
`collected` = money recorded as received; `outstanding` = amount still to collect.

### `GET /crm/customers/{id}`

Same fields as a list item plus:

```jsonc
{ "customer": { /* list-item fields */
  "identities": [ { "id": 22, "kind": "handle", "channel": "messenger", "value": "demo-messenger-022" },
                  { "id": 338, "kind": "phone", "channel": null, "value": "0900000022" } ],
  "notes": [ { "id": 3, "text": "Thích giao giờ hành chính", "created_at": "…" } ],
  "reminders": [ { "id": 7, "customer_id": 22, "text": "Gọi hỏi thăm", "due_at": "…", "done_at": null,
                   "overdue": false, "created_at": "…" } ],
  "recent_orders": [ { "id": 32, "created_at": "…", "status": "completed", "total": 2300000, "channel": "messenger",
                       "items": [ { "name": "Hộp quà Tết mẫu F", "qty": 2, "unit_price": 990000 } ],
                       "payment_status": "paid", "payment_method": "vietqr", "paid_amount": 2300000,
                       "shipping_status": "delivered", "carrier": "GHN", "tracking_code": "…" } ],  // newest 20
  "merged_from": [ 91 ] } }   // ids of profiles folded into this one
```

### `GET /crm/customers/{id}/timeline`

Query: `limit` (1–200, default 50), `before` (ISO timestamp; pass the previous page's `next_before`).
Newest first; `next_before` is `null` on the last page.

Event `type` and extra fields (all events have `type`, `at`, `title`, `detail`):

| `type` | Extra fields |
| --- | --- |
| `message` | `role` (`customer` \| `bot` \| `owner`), `channel`, `conversation_id` (`detail` truncated to 300 chars) |
| `order` | `order_id`, `amount`, `status` (`new` \| `confirmed` \| `shipping` \| `completed` \| `canceled`), `channel` |
| `payment` | `order_id`, `amount`, `method` |
| `shipment` | `order_id`, `status`, `carrier`, `tracking_code` (only when a real shipping record exists, not for inferred status) |
| `note` | `note_id` |
| `reminder` | `reminder_id`, `due_at`, `done_at` |

### Profiles, merging and edits

- **Identity resolution.** A profile owns identities: one per `(channel, platform id)` handle and one per normalised
  phone (`0912345678`; `+84…` is normalised). The same phone anywhere — a Messenger order and a Zalo order — resolves to
  one profile automatically (older profile wins). Profiles are created/updated lazily when the CRM endpoints are
  read, so no other module needs to call into the CRM.
- `POST /crm/customers/{id}/merge` body `{"source_id": 91}` folds profile 91 into `{id}` (identities, notes, reminders,
  tags). Returns `{"customer": …}`. Irreversible. `422` if both ids are equal, `404` for unknown ids.
- `PATCH /crm/customers/{id}` body `{"display_name"?: string, "tags"?: string[]}`. Tags are trimmed, de-duplicated, ≤ 32
  chars, ≤ 20 per customer. Returns `{"customer": …}`.
- `POST …/notes` body `{"text": "…"}` (≤ 2000 chars) → `{"note": …}`.
- `POST …/reminders` body `{"text": "…", "due_at": "2026-12-15T09:00:00"}`. A `due_at` **without** timezone is read as
  Vietnam time; with an offset/`Z` it is converted. `PATCH /crm/reminders/{id}` body `{"done"?: bool, "due_at"?, "text"?}`.
- `GET /crm/reminders?status=open|due|done` → `{"reminders": [{…, "customer_name": "…"}]}` ordered by due date.

### `PATCH /crm/orders/{order_id}` — payment & shipping facts

Lets the owner (or a later integration) record how an order was paid/shipped. Body, all optional:
`payment_status` (`paid` \| `unpaid` \| `cod` \| `partial` \| `refunded`), `payment_method` (`vietqr` \| `bank_transfer` \|
`cod` \| `cash` \| `momo` \| …), `paid_amount`, `shipping_status` (`pending` \| `packed` \| `in_transit` \| `delivered` \|
`returned` \| `failed`; common carrier words such as `delivering` are mapped), `carrier`, `tracking_code`.
Marking `paid` without an amount records the full order total and stamps `paid_at`. Returns `{"order": <order brief>}`.

### CSV exports

UTF-8 **with BOM** (Excel opens Vietnamese correctly), `Content-Disposition: attachment`. Cells that start with
`= + - @` are prefixed with `'` to defuse spreadsheet formula injection.

- `GET /crm/export/customers.csv?segment=&tag=&vip_min=&inactive_days=` — columns: `id, ten, so_dien_thoai, kenh, the,
  phan_khuc, so_don, tong_chi_tieu_ltv, gia_tri_don_tb, da_thu, con_no, xuat_hien_lan_dau, hoat_dong_gan_nhat,
  don_gan_nhat` (lists joined with `|`).
- `GET /crm/export/orders.csv?from=&to=` (both or neither; filters by Vietnam date) — columns: `id, created_at, ngay_vn,
  kenh, trang_thai, ma_khach, ten_khach, so_dien_thoai, dia_chi, san_pham, tong_tien, thanh_toan, phuong_thuc, da_thu,
  van_chuyen, don_vi_van_chuyen, ma_van_don, ghi_chu`. (The older `GET /orders.csv` is unchanged.)

## Data sources and tolerance

Other work streams are adding channel adapters, marketplace order sync and GHN/GHTK shipping. The CRM reads order data
generically so none of that has to coordinate with it:

| Field | Read order |
| --- | --- |
| Channel | `ShopOrder.channel` if present → CRM side table → `ShopOrder.source` → the conversation's `channel` → `unknown` |
| `payment_status`, `payment_method`, `paid_amount`, `paid_at` | native `ShopOrder` attribute of that name → `shop_crm_order_ext` → inferred (`cod` method ⇒ `cod`; `paid` without amount ⇒ order total) → unknown |
| `shipping_status`, `carrier`, `tracking_code`, `shipped_at` | native attribute → `shop_crm_order_ext` → inferred from order `status` |

Native attributes are looked up with `getattr`, so they can be added to `ShopOrder` at any time (plain columns or
properties); nothing breaks while they are absent. Values are normalised (`"Awaiting Payment"` → `unpaid`,
`"ready_to_pick"` → `packed`, …). To make a marketplace order attach to the right customer, set `ShopOrder.phone` and/or
`conversation_id`; orders with neither are still counted in revenue but have no CRM profile.

## Privacy

- The Meta **data-deletion callback** (`POST /v1/shop/data-deletion`), the owner endpoint `DELETE /customers/{psid}` and
  `DELETE /crm/customers/{id}` all purge the CRM: the whole merged profile (every channel handle and phone merged into
  it), its notes and reminders, the linked conversations/messages/comments, and personal data (name, phone, address,
  notes) on the customer's orders. Order totals stay in aggregate revenue but no longer identify anyone.
- An erased person is not rebuilt: after erasure no identifiers remain to re-derive a profile from.
- Playground (bot test) conversations never create CRM profiles or enter any metric.
- CSV exports contain personal data; they are only served to the shop's own API key.

## Mock mode

With `NANA_SHOP_MODE=mock` (the default) the UI offers **"Nạp dữ liệu mẫu (giả lập)"** on an empty dashboard, which calls
`POST /crm/demo-data` (`?reset=true` rebuilds). It creates ~150 customers (most with orders) and ~190 window-shoppers over the last 88 days
across Messenger, Instagram, Zalo OA, TikTok Shop, Shopee and Lazada, with payments, shipping, bot/human replies,
quota usage, notes and reminders. It is **clearly fake**: names end in `(mẫu)`, phones are `09000xxxxx`, handles start with
`demo-`, order notes start with `[DEMO]`, product names end in `mẫu A…H`. It is deterministic and anchored to "now".
`DELETE /crm/demo-data` removes it. Both return `409` when `NANA_SHOP_MODE=live`. CLI:
`python -m app.shop.crm.mock_data --shop-id 1 [--reset|--clear]` (refuses in live mode).

## Tests

`web/backend/tests/test_shop_crm_metrics.py` (pure metric unit tests) and `test_shop_crm_api.py` (HTTP: identity merge,
segments, notes/reminders, timeline, exports, tenancy, privacy purge, mock fixtures, live-mode refusal).
