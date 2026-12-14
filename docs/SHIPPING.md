# NaNa Shipping (GHN, GHTK) — runbook

A confirmed NaNa order (extracted from a Messenger chat, see [SHOP-ASSISTANT.md](SHOP-ASSISTANT.md)) can become a carrier
waybill: the shop connects **its own** carrier account, NaNa normalizes the address, quotes the fee, creates/cancels the
waybill (with COD) and tracks status by webhook or polling. Web UI: `/shop` → **Vận chuyển** (settings) and the
**Vận chuyển** column of **Đơn hàng** (*Tạo vận đơn*).

**Safe by default.** `NANA_SHOP_MODE=mock` (default) never calls GHN/GHTK: the real adapter code runs against in-memory
fixtures (`shipping/mock.py`, response shapes copied from the carrier docs). Live HTTP happens only with `NANA_SHOP_MODE=live`.

## Layout (self-contained; 2 lines in `shop/router.py`, tiny edits in `OrdersTab.tsx` / `ShopApp.tsx`)

```
web/backend/app/shop/shipping/
  base.py       neutral types, normalized statuses, ShippingProvider interface
  ghn.py        GHN adapter            ghtk.py   GHTK adapter
  stubs.py      Viettel Post / J&T (catalog + access requirements, every call raises "not available")
  registry.py   provider catalog + transport (mock unless live)
  mock.py       stateful fixture carriers (used in dev/CI)
  address.py    parse + normalize addresses against master data
  models.py     NEW tables only: shop_shipping_connections, shop_shipments, shop_shipment_events
  service.py    connect / quote / create / cancel / webhook / poll / Messenger drafts
  router.py     /v1/shop/... endpoints (own route class → {detail, code} JSON)
web/frontend/src/pages/shop/shipping/   ShippingTab (settings), OrderShipping (create/detail dialogs), shippingApi
```

`shop_orders` is **not** modified (no migration, no conflict with other agents' order changes). Status shown on an order
comes from `GET /shops/{id}/shipments`; the order's own `status` is kept in sync (see below).

## Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `NANA_SHOP_MODE` | – | `mock` (default) or `live` |
| `NANA_SHOP_SECRET_KEY` | live | Encrypts carrier tokens + webhook secrets (same key/`security.encrypt` as Page tokens) |
| `NANA_SHOP_API_URL` | – | Public API origin used to print webhook URLs, default `https://api.narna.org` |
| `NANA_GHN_BASE_URL` / `NANA_GHTK_BASE_URL` | – | Override carrier base URL (e.g. a proxy). Default: GHN production/staging by the connection's *sandbox* flag, GHTK `https://services.giaohangtietkiem.vn` |

## Carrier access (shop side)

| Carrier | Status | What the shop needs |
|---|---|---|
| **GHN** | implemented | GHN Express account. Self-service **Token API** at developer.ghn.vn → *Manage token* (OTP to the owner's phone) + **ShopId**. Staging (developer.ghn.dev) has separate token/account → tick *Môi trường thử nghiệm*. Optional IP allow-list on GHN's side: add the NaNa server IP. |
| **GHTK** | implemented | GHTK account with API connection enabled: **API Token** + **Mã đối tác / PARTNER_CODE** (sent as `X-Client-Source`). Pickup point entered in NaNa settings (or a GHTK `pick_address_id`). |
| **Viettel Post** | stub | Partner account issued by Viettel Post (contact their sales/business team). A Development environment (`partnerdev.viettelpost.vn`) lets you create a test account yourself; production is `partner.viettelpost.vn`. Auth: `Token` header. Create order: `createOrderNlp` (text address, VTP does NLP mapping) or `createOrder` (VTP address IDs). Webhook URL is set in the partner console. |
| **J&T Express** | stub | Register at open.jtexpress.vn, complete developer verification to get `apiAccount` + `privateKey`; order-creation API additionally needs a J&T customer contract / `customerCode` from the J&T post office. Signature `digest = base64(md5(bizContent + privateKey))`, form-encoded UTF-8. Separate test environment. |

Adding a carrier = one `ShippingProvider` subclass (see `ghn.py`), register it in `registry.PROVIDERS`, add fixtures to
`mock.py`. No router/service/UI change is needed: the catalog (`GET /v1/shop/shipping/providers`) drives the UI.

## Flow

1. **Connect** (`PUT .../shipping/connections/{provider}`): NaNa makes a read-only call to prove the credentials
   (GHN `GET /v2/shop/all`, GHTK `GET /services/shipment/list_pick_add`), then stores `{token, shop_ref}` **encrypted**
   (`enc:v1:` Fernet blob). Tokens are never returned: only `token_last4`. A per-connection random **webhook secret** is generated.
2. **Normalize address** (`POST .../shipping/address/normalize`, also run implicitly): free text → `street / ward / province`.
   * Uses the **2-level model** (34 provinces, no district) in force since 1 Jul 2025; an old district (“quận 1”) in the
     text is reported and dropped, an old province (“Bình Dương”) is mapped to its merged province as a hint.
   * GHN has master data (`v3/master-data/province/all`, `v3/master-data/ward/all-by-province-id`, cached 6 h in-process):
     province and ward are matched accent- and prefix-insensitively to GHN ids. Exact unique match → `resolved`; typo →
     `ambiguous` + candidates; unknown → `unresolved` + the full ward list. The owner confirms/edits in the dialog.
   * GHTK publishes **no** province/ward API: province is canonicalized against the static 34-province list, the ward is
     passed as text; if no ward is recognizable the dialog offers the address segments as suggestions.
   * No waybill is created while the address is not `resolved` (HTTP 422 `address_unresolved` + `resolution`).
3. **Quote** (`POST .../orders/{id}/shipping/quote`): asks every connected carrier (or the chosen one) and returns
   `total_fee`, COD, errors per carrier.
4. **Create waybill** (`POST .../orders/{id}/shipments`): COD defaults to the order total (override or `0` for prepaid).
   Client code `NANA-{shop}-{order}-{attempt}` (unique per attempt: GHTK forbids re-using an order id, GHN dedupes on it).
   Defaults from settings: weight (per-unit grams × qty), dimensions, who pays shipping, GHN `required_note`, GHTK transport,
   declared value (GHN capped at 5,000,000đ insurance; COD capped at 50,000,000đ; max 50 kg). Order `new` → `confirmed`.
5. **Track**:
   * **Webhook** `POST /v1/shop/shipping/webhooks/{provider}/{connection_id}?hash=<secret>` (secret also accepted as header
     `X-Nana-Token`). Wrong/missing secret → `403`, unknown connection → `404`; verified with constant-time compare.
     Idempotent (per-shipment event ledger; GHN says the same event can arrive twice), ordered (events older than the current
     status time are recorded but not applied) and monotonic (terminal states `delivered/returned/canceled` are not reopened).
     Always answers `200` for valid-secret calls, including “unknown shipment”, so carriers do not retry forever.
   * **Polling**: `POST .../shipments/{id}/refresh` and `POST .../shipping/sync` (all active shipments of the shop; per-shipment
     errors are isolated). Wired to the *Làm mới trạng thái* / *Đồng bộ trạng thái* buttons. **No background scheduler is
     included** — run the sync endpoint from cron if you want automatic polling as a safety net behind webhooks.
6. **Cancel** (`POST .../shipments/{id}/cancel`): only while `created` / `picking`; the carrier has the final say
   (GHN: `ready_to_pick`, `picking`, `money_collect_picking`; GHTK: status 1, 2, 12). Order goes back to `confirmed`; a new
   waybill can then be created.

### Status mapping

| NaNa shipment status | GHN `status` | GHTK `status_id` | Order status becomes |
|---|---|---|---|
| `created` Chờ lấy hàng | `ready_to_pick` | 1, 2 | `new` → `confirmed` |
| `picking` Đang lấy hàng | `picking`, `money_collect_picking` | 12 | `new` → `confirmed` |
| `picked` Đã lấy hàng | `picked` | 3 | `shipping` |
| `in_transit` Đang vận chuyển | `storing`, `sorting`, `transporting` | – | `shipping` |
| `delivering` Đang giao | `delivering`, `money_collect_delivering` | 4, 10 | `shipping` |
| `delivered` Đã giao | `delivered` | 5, 6 | `completed` |
| `delivery_failed` | `delivery_fail` | 9 | `shipping` |
| `pickup_failed` | – | 7 | – |
| `returning` | `waiting_to_return`, `return*`, `returning`, `return_fail` | 20 | `shipping` |
| `returned` | `returned` | 11, 21 | `canceled` |
| `canceled` | `cancel` | -1 | `shipping` → `confirmed` |
| `exception` | `exception`, `lost`, `damage`, `scrap` | 13 | unchanged |

GHTK shipper-reported codes `123, 127, 128, 45, 49, 410` are informational per GHTK's docs and never change the status
(they are still logged as events). GHTK `8` (hoãn lấy hàng) is likewise informational. Unknown codes are logged and ignored.
Orders already `completed`/`canceled` are never touched by tracking.

### Messenger notification draft (24-hour window only)

On `created, picked, delivering, delivered, delivery_failed, returned` NaNa composes a Vietnamese draft (carrier, tracking
code, COD) on the shipment. The owner reviews/edits and presses *Gửi cho khách*. A message is sent **only** if the order's
conversation is Messenger, the Page has a token, and the buyer's last message is < 24 h old (same rule as
`engine.owner_reply`); otherwise `409 outside_24h_window` and the draft stays a draft. Sending a shipping update does
**not** pause the bot (unlike an owner takeover reply). Optional per-connection setting `auto_notify` sends automatically on
carrier updates, still only inside the window.

## Webhook setup (per shop)

* **GHN**: developer.ghn.vn → account menu → *Webhook configuration* → *Order* tab → paste the URL from NaNa
  (*Vận chuyển → URL webhook*). Changes take ~15 min on GHN's side. GHN allows **one webhook URL per GHN account**, so one GHN
  account maps to one NaNa shop for push updates (polling still works for the others). GHN has no signature; the secret is the
  `hash` query parameter (or configure a custom header `X-Nana-Token`).
* **GHTK**: give GHTK/your integration contact the same style of URL; GHTK documents the callback as `…?hash=XXX` and posts
  `application/x-www-form-urlencoded` (JSON is accepted too). GHTK retries once on non-200.
* Rotate: *Đổi mã bí mật webhook* (old URL stops working immediately).

## HTTP API (all under `/v1/shop`, API-key auth, tenant-scoped; the webhook is secret-authenticated)

| Method & path | Purpose |
|---|---|
| `GET /shipping/providers` | catalog: implemented flag, credential fields, access requirements, docs link |
| `GET/PUT/PATCH/DELETE /shops/{id}/shipping/connections[/{provider}]` | list / connect / settings / disconnect |
| `POST …/connections/{provider}/test`, `…/webhook/rotate` | verify credentials / new webhook secret |
| `GET …/shipping/master/provinces`, `…/master/wards?province_id=` | carrier master data (GHN) / static list (GHTK) |
| `POST …/shipping/address/normalize` | `{address, provider?, overrides?}` → resolution |
| `POST …/orders/{oid}/shipping/quote`, `POST …/orders/{oid}/shipments` | quote / create (`{provider?, address?, cod_amount?, weight_g?, payer?, note?}`) |
| `GET …/shipments[?order_id=]`, `GET …/shipments/{sid}` | list / detail with event timeline |
| `POST …/shipments/{sid}/cancel`, `…/refresh`, `…/notify`; `POST …/shipping/sync` | cancel / poll / send Messenger draft / poll all |
| `POST /shipping/webhooks/{provider}/{connection_id}?hash=` | carrier callbacks |

Error JSON is `{detail, code, …}`; notable codes: `no_connection`, `provider_required`, `order_incomplete`,
`address_unresolved` (+`resolution`), `shipment_exists`, `cannot_cancel`, `cod_too_high`, `pickup_required`, `auth_failed`,
`network_error`, `outside_24h_window`, `provider_not_available` (501).

## Sources (public docs, read 2026-12-14)

**GHN** — https://developer.ghn.vn (machine-readable full text: https://developer.ghn.vn/llms-full.txt)
* Overview & environments (`online-gateway.ghn.vn` / `dev-online-gateway.ghn.vn`): `/en/docs/getting-started/overview`
* Token / ShopId: `/en/docs/token/get-token` · Shops: `/en/docs/shop/get-shop` (`GET /v2/shop/all`)
* Create order `POST /v2/shipping-order/create` (incl. `is_new_to_address`, `cod_amount`, `client_order_code`, `required_note`):
  `/en/docs/order/create` · Fee `POST /v2/shipping-order/fee` (`to_ward_id_v2`, `to_address_v2`): `/en/docs/order/calculate-fee`
* Cancel `POST /v2/switch-status/cancel`: `/en/docs/order/cancel` · Detail `GET /v2/shipping-order/detail`: `/en/docs/order/info`
* Master data (new 2-level): `/en/docs/master-data/get-province-new`, `/en/docs/master-data/get-ward-new`
* Status codes `/en/docs/master-data/order-status` · Webhook `/en/docs/webhook/callback-order-status`
  (PascalCase payload, `Type` = `switch_status|update_fee|update_cod|…`, retries, custom headers, no signature)

**GHTK** — https://docs.giaohangtietkiem.vn/docs/submit-order/…
`submit-order-express` (create `POST /services/shipment/order`), `calculate-shipping-fee` (`GET /services/shipment/fee`),
`api-cancel-order` (`/services/shipment/cancel/{label}`), `tracking-status` (`GET /services/shipment/v2/{label}`),
`webhook` (payload + status table), `api-get-pick-addresses` (`GET /services/shipment/list_pick_add`).
Auth headers `Token` + `X-Client-Source`.

**Planned carriers** — Viettel Post https://partner2.viettelpost.vn/document (environments, `createOrderNlp`, FAQ);
J&T https://open.jtexpress.vn/apiDoc/ (registration, signature).

## Not verified / known limits (read before going live)

* **No live call was made** (no credentials by design). Request/response handling follows the docs above and is covered by
  tests against recorded fixtures, but behavior against the real GHN/GHTK servers is unverified. First live test: GHN
  staging (`developer.ghn.dev`) with *Môi trường thử nghiệm* ticked.
* GHTK doc examples still show district-level addresses; whether GHTK accepts post-merger 2-level addresses for every
  ward in production (the fee/create docs mark district optional, ward required) needs a live check.
* GHTK `total_fee` in a quote is `fee.fee` (shipping); `insurance_fee` is reported separately — who bears it per account
  type is not stated in the docs.
* GHTK cancel: the doc's endpoint section says `POST`, its code sample says `GET`; NaNa uses `POST`.
* GHN webhook URL with a query string / custom header are assumed to be accepted by GHN's webhook form (custom headers are
  documented; query strings are not explicitly).
* Legacy→merged province hints (`address.LEGACY_PROVINCES`, Nghị quyết 202/2025/QH15) are static and were not checked against an
  official table; GHN master data remains the authority for wards.
* After a transport error (timeout) during *create*, NaNa marks the attempt failed and the next try uses a new client code;
  GHN dedupes on `client_order_code` only for identical codes, so check the carrier dashboard for a possible duplicate.
* Label printing, return/redelivery requests, COD-reconciliation reports, GHN service-type selection beyond the 20 kg rule and
  multi-parcel orders are not implemented. Shipping is not plan-gated (no change to `plans.py`).

## Tests

```bash
cd web/backend && python -m pytest tests -q   # includes test_shop_shipping_{address,providers,api}.py, mock mode, urlopen blocked
cd web/frontend && npm ci && npm run build
```
