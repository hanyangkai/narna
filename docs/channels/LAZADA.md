# Lazada Open Platform — Nana channel (Vietnam first)

Code: `web/backend/app/shop/channels/lazada/` on the shared `channels/marketplace/` framework
([PLUGGING-IN.md](PLUGGING-IN.md)). Live calls only with `NANA_SHOP_MODE=live`; the default `mock` mode runs everything offline.

Verified against the official Lazada Open Platform documentation on **2026-12-14** ([Sources](#sources),
[Unverified](#unverified--assumptions)).

## Capabilities

| Capability | Status | Notes |
|---|---|---|
| Seller authorization + token refresh | **Done** | OAuth code flow on `auth.lazada.com`; refresh rotates the refresh token, which Nana persists |
| Order sync → Nana orders (`source='lazada'`) | **Done** | `/orders/get` + `/orders/items/get`; idempotent; push `message_type 0` refreshes one order |
| Product sync → shop knowledge | **Done** | `/products/get?filter=live`; same additive merge as Shopee |
| IM chat read / reply | **Done, behind a flag** (`NANA_LAZADA_IM_ENABLED=1`) | AI only drafts; the owner's explicit *send* posts. Needs the *ERP IM Chat* app category + Service Provider role |
| Push (webhook) verification | **Done** | `Authorization = HMAC-SHA256(app_secret, app_key + raw_body)` (hex) |
| Review replies, video | Not built | Lazada has review APIs; out of scope here (`deferred`) |

## Regions and endpoints (VN)

| Purpose | URL |
|---|---|
| API gateway, **Vietnam** | `https://api.lazada.vn/rest` |
| Other gateways | `api.lazada.sg`, `api.lazada.com.ph`, `api.lazada.com.my`, `api.lazada.co.th`, `api.lazada.co.id` (`/rest`) |
| Seller authorization page | `https://auth.lazada.com/oauth/authorize` (one host for all countries) |
| Token create / refresh | `https://auth.lazada.com/rest/auth/token/create`, `…/auth/token/refresh` |

`NANA_LAZADA_REGION` (default `vn`) picks the gateway when the token response does not name a country; each connected account stores
the `country` Lazada returned and calls that gateway.

## Configuration

| Variable | Purpose |
|---|---|
| `NANA_SHOP_MODE`, `NANA_SHOP_SECRET_KEY`, `NANA_SHOP_API_URL` | as in [SHOPEE.md](SHOPEE.md#configuration) |
| `NANA_LAZADA_APP_KEY`, `NANA_LAZADA_APP_SECRET` | app credentials (also verify push signatures) |
| `NANA_LAZADA_REGION` | default `vn` |
| `NANA_LAZADA_CALLBACK_URL` | OAuth `redirect_uri`; must equal the callback URL registered on the Lazada app **exactly**. Default `{NANA_SHOP_API_URL}/v1/shop/marketplaces/lazada/callback` |
| `NANA_LAZADA_IM_ENABLED` | `1` enables buyer chat (default off) |
| `NANA_LAZADA_API_HOST` | optional gateway override |

Routes mirror Shopee's (`/shops/{id}/marketplaces/lazada/authorize`, `/marketplaces/lazada/callback`, `…/sync/orders|products`,
`/marketplaces/lazada/webhook`) plus, when the flag is on:
`POST …/chat/sync`, `GET …/chat/sessions`, `GET …/chat/sessions/{sid}/messages`, `POST …/chat/sessions/{sid}/draft`,
`POST …/chat/sessions/{sid}/send`.

## Authorization and tokens

1. Link: `https://auth.lazada.com/oauth/authorize?response_type=code&force_auth=true&redirect_uri=…&client_id=<app_key>&state=…`.
   `state` is returned unchanged and Nana uses an encrypted, 15-minute value to bind the callback to a shop.
2. The callback carries `code` (valid ~30 minutes, one use). `POST /auth/token/create` (`app_key`, `timestamp` in ms, `sign_method=sha256`,
   `sign`, `code`) returns `access_token`, `refresh_token`, `expires_in`, `refresh_expires_in`, `country` and `country_user_info`
   (`seller_id`, `short_code`). Nana keeps one account per authorization (the configured region if a cross-border seller authorized several
   countries, because the refresh token is account-wide and rotates).
3. `POST /auth/token/refresh` with the refresh token returns a new pair; durations are read from the response
   (`expires_in`, `refresh_expires_in`) rather than hard-coded. Nana refreshes when < 5 minutes remain and persists the new refresh token at once.
   A refused refresh → `reauth_required`; the seller authorizes again.
4. Lazada pushes `message_type 8` ~48 hours before token expiry (if subscribed) → the UI shows "uỷ quyền sắp hết hạn".

Signing: sort **all** parameters (system + API, excluding `sign`) by name, concatenate `name+value`, prefix the API path
(e.g. `/orders/get`), HMAC-SHA256 with the app secret, **upper-case** hex. For POST, API parameters travel form-encoded in the body and
are still part of the signature. Tests recompute this independently, including the official worked example.

## Orders

`GET /orders/get` (`update_after/update_before` ISO-8601, `limit ≤ 100`, `offset`) → `GET /orders/items/get?order_ids=[…]` (≤ 50 ids).
Lazada order status is item-level; Nana derives one status from `statuses`:
`pending` → `new` · `packed/ready_to_ship/topack/toship` → `confirmed` · `shipped/shipping` → `shipping` ·
all non-cancelled items `delivered` → `completed` · everything cancelled/returned/failed/lost → `canceled` · `unpaid` → not imported yet.
Lazada returns one order-item row per unit, so identical rows (same SKU + name) are folded into one line with a quantity. Total = sum of
item `paid_price` + `shipping_fee` (falls back to `price + shipping_fee − voucher` without items). Masked (`*`) buyer fields are not
stored and the order is flagged.

## Products

`GET /products/get?filter=live&limit=50&options=1`. Only SKUs with `Status=active` count. Price = lowest active SKU price, using
`special_price` only while it is lower and inside `special_from_date…special_to_date` (when those are present). Several SKUs become
`combos` labelled from `saleProp`. Merge rules are identical to Shopee (additive, owner edits win).

## Buyer chat (IM) — behind `NANA_LAZADA_IM_ENABLED`

APIs: `GET /im/session/list`, `GET /im/message/list`, `POST /im/message/send` (text = `template_id 1`, field `txt`). Real-time delivery is
by **push**: `message_type 2` (new message) and `19` (session read-state).

* **Requirements** (documented, none obtained): the app category **ERP IM Chat** ("Allow subscribers to authorize": publish the app to the
  Lazada Service Marketplace, the seller *orders* the service first, authorization lasts as long as the subscription; an in-house seller
  uses *In-house IM Chat* with a ≤ 30-seller whitelist), the **Service Provider** role, and Lazada's review of IM API permission
  (the IM API "is not open to all ISVs").
* **Do not poll.** Lazada's best-practice guide says `/im/session/list` and `/im/message/list` must not be polled because push exists, and
  that API permission is reclaimed if polling is detected. Nana pulls history only on the owner's explicit *Đồng bộ lịch sử chat* (rate-limited
  to once per 15 minutes) and otherwise relies on push. History sync is bounded (10 session pages, 3 message pages per session).
* **Session rules** (from the same guide): a buyer can open a conversation any time; a seller can open one only if the buyer has an order
  within 7 days; if the buyer has not replied within a day the seller can send at most 5 messages.
* **Human in the loop.** Inbound push messages are stored; Nana drafts a reply with the same policy engine as Messenger (handoff topics such
  as complaints / unknown stock / policy gaps leave the draft empty and flag *needs human*; the price guard rejects unknown prices). A draft
  consumes one AI reply from the shop's monthly quota. **Nothing is sent without `POST …/send` carrying explicit text.**
  `process_msg` (messages that failed Lazada's security interception) is a Lazada display requirement and is not yet surfaced (see below).
* No chatbot prohibition was found in the Lazada docs read (unlike Shopee), but none was confirmed either — hence approval-only by default.
  Check the current IM terms before enabling any auto-send.

## Push (webhook) — `POST /v1/shop/marketplaces/lazada/webhook`

Header `Authorization` = lowercase hex `HMAC-SHA256(app_secret, app_key + raw_body)`. Lazada requires HTTP 200 within **500 ms** and retries every
30 minutes up to 12 times; Nana verifies, records the body hash (duplicates ignored), answers `200` and processes in the background.
Handled: `0` trade/reverse order (refreshes that order), `2`/`19` IM (flag), `8` token-expiry alert. Others are acknowledged and ignored.

## Becoming an ISV — what it takes (do NOT register yet)

Nothing has been registered or applied for. Documented path ([Open Platform "Register Roles"](https://open.lazada.com/apps/doc/doc?docId=108001&nodeId=10396),
[Service Marketplace on-boarding](https://open.lazada.com/apps/doc/doc?docId=121773&nodeId=10533)):

1. Open Platform account → register role **Software Developer** (needed to call the API) and then **Service Provider** (needed to sell
   ERP / IM software to sellers on the Service Marketplace). **The Service Provider role is permanent: the docs state the action is
   irreversible and the partner type cannot be changed afterwards** — decide deliberately and with the right legal entity.
2. Apply for the **app category** (business justification + documents; typically ~1 working day). Only after the category is *Active* can
   the app be created (name, callback URL, logo). The category fixes the API groups, token durations, call limits and authorization
   policy. One app per category.
   * `ERP System` — orders/products etc.; subscriber-authorization policy (seller orders the service first).
   * `ERP IM Chat` — required for the IM APIs; same subscriber policy.
   * `Seller In-house APP` — a seller's own integration; seller whitelist (≤ 30 per the authorization docs).
3. Service Marketplace qualification for the category (1–3 working days), app *launch* review (~1 working day), then publish the service
   (English description required). Newly created apps run in a **test** status with lower call limits and shorter tokens until they go online.
4. Seller on-boarding for production: the seller subscribes in the Service Marketplace, then authorizes via your link.

## Sources

Official Lazada Open Platform documentation (open.lazada.com/apps/doc), read 2026-12-14; endpoint/field detail for individual APIs was read
from a public mirror of the official API reference (`xKeNcHii/lazada-sdk`, `docs/api/*.md`, `docs/guides/*.md`) because the docs site is a JavaScript app:

* [GenerateAccessToken](https://open.lazada.com/apps/doc/api?path=%2Fauth%2Ftoken%2Fcreate) (updated 2026-12-14), [RefreshAccessToken](https://open.lazada.com/apps/doc/api?path=%2Fauth%2Ftoken%2Frefresh).
* [Signature algorithm](https://open.lazada.com/apps/doc/doc?docId=108068&nodeId=10450), [Configure seller authorization](https://open.lazada.com/apps/doc/doc?docId=108056&nodeId=10434) (2026-06-22).
* Order API (GetOrders, GetOrderItems, GetMultipleOrderItems, GetOrder), Product API (GetProducts), Seller API (GetSeller), Instant Messaging API
  (GetSessionList, GetMessages, SendMessage) — Endpoints sections list `https://api.lazada.vn/rest` for Vietnam.
* Push Mechanism (LPM) guide: authorization signature, ack/retry, webhook payloads for trade order (0), IM message (2), IM session update (19),
  token-expiration alert (8).
* [Register Roles](https://open.lazada.com/apps/doc/doc?docId=108001&nodeId=10396), [Service Marketplace on-boarding](https://open.lazada.com/apps/doc/doc?docId=121773&nodeId=10533),
  IM best-practice guide ("Lazada IM Open API": push vs polling, session validity).

## Unverified / assumptions

* **Token lifetimes** differ between sources (test app: access 7 days, refresh 14 or 30 days; online app: access 30 days, refresh 180 days). Nana
  trusts the response fields and never hard-codes them.
* **Order total** formula and "one row per unit" folding are inferred from field docs (`paid_price`, `shipping_fee`, no quantity field); confirm
  against a real order before relying on totals.
* Exact **error code names** for an invalid access / refresh token are not in the docs read; the client treats codes containing
  `AccessToken` / `Refresh` / `Illegal` / `Invalid` accordingly. `ApiCallLimit` handling is likewise by name.
* `/order/get` (single order, used by push) was assumed to return the same object shape as one `/orders/get` entry.
* Whether Lazada's IM terms forbid automated replies is not stated in the pages read; the IM permission process for new ISVs
  ("evaluated by Lazada") dates from a 2021 notice and may have changed.
* `process_msg` handling (showing the seller that a message was blocked) is not implemented; it matters before any live IM use.
* Not exercised against a real Lazada seller — no credentials exist (by instruction).
