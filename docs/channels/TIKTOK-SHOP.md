# TikTok Shop channel (Vietnam) — Nana Shop Assistant

Self-contained channel module: `web/backend/app/shop/channels/tiktok_shop/`.
Docs below were checked against the official **TikTok Shop Partner Center** on **2026-12-14**.
Nothing here has been run against live TikTok: all live code is exercised only through a fake, recording transport
(see [Verification status](#verification-status)). **No partner registration, app creation or API-scope application has
been made by this work.**

Safe by default: `NANA_SHOP_MODE=mock` (the default) serves Vietnam fixtures and never opens a socket.
`NANA_SHOP_MODE=live` is required for any call to TikTok.

**Owner UI:** `narna.org/shop` → tab **Kênh bán hàng** shows a first-class **TikTok Shop** card:
one-click OAuth (no manual code), connected badge (shop name / ID / last sync), **Đồng bộ ngay**,
and webhook status. OAuth callback returns to `/shop?tab=channels&tiktok=connected`.

## What it does

| Capability | Status | Scope needed | Where |
|---|---|---|---|
| Seller authorization (shop connect) + token refresh | implemented | – | `connection.py` |
| Webhook signature verification, idempotent dispatch | implemented | – | `signing.py`, `webhooks.py`, `router.py` |
| Order sync → Nana orders (`shop_orders.source='tiktok_shop'`) | implemented | `seller.order.info` | `order_sync.py`, `mapping.py` |
| Product sync → shop knowledge (`knowledge.products`) | implemented | `seller.product.basic` | `product_sync.py` |
| Buyer chat: read + AI reply + human takeover | implemented, **gated on TikTok approval** | `seller.customer_service` | `messaging.py` |
| Shoppable video / content posting | **optional, not implemented** | `creator.video.write` (creator token) | – |

### Flow

```
Owner (Nana UI/API) ──POST /shops/{id}/authorize──▶ authorize_url (services.tiktokshop.com/open/authorize?service_id&state)
Seller approves ──302──▶ GET /v1/shop/tiktok-shop/oauth/callback?code&state
    consume single-use state → GET auth.tiktok-shops.com/api/v2/token/get (grant_type=authorized_code)
    → GET /authorization/202309/shops → pick region == "VN" → store shop_cipher + Fernet-encrypted tokens
    → PUT /event/202309/webhooks for ORDER_STATUS_CHANGE, NEW_MESSAGE (only if CS scope), SELLER_DEAUTHORIZATION,
      UPCOMING_AUTHORIZATION_EXPIRATION
TikTok ──POST /v1/shop/tiktok-shop/webhook (Authorization = HMAC)──▶ verify → dedupe → 200 → background processing
    ORDER_STATUS_CHANGE → get_orders([id]) → upsert shop_orders
    NEW_MESSAGE (BUYER)  → shared engine (guardrails, quota, price guard) → POST …/messages (sender_role=ROBOT)
    NEW_MESSAGE (CUSTOMER_SERVICE/SHOP, not ours) → human takeover: bot paused for that chat
    SELLER_DEAUTHORIZATION → connection=deauthorized, tokens wiped
    UPCOMING_AUTHORIZATION_EXPIRATION → expiry stored for a re-authorize reminder
Cron ──POST /v1/shop/tiktok-shop/admin/sync (X-Admin-Token)──▶ refresh tokens < 2 days from expiry, reconcile orders + products
```

Webhooks are not the only source of truth (TikTok says so explicitly), hence the reconcile endpoint: call it hourly.

## Verified API facts (and sources)

All paths are on `https://open-api.tiktokglobalshop.com` unless noted.

**Authorization** — [Generate a test access token](https://partner.tiktokshop.com/docv2/page/generate-test-access-token),
[Reauthorize shops](https://partner.tiktokshop.com/docv2/page/reauthorize-shops),
[Get Authorized Shops](https://partner.tiktokshop.com/docv2/page/get-authorized-shops)

* Non-US sellers (incl. Vietnam) authorize at `https://services.tiktokshop.com/open/authorize?service_id={service_id}&state={state}`.
  The redirect URL is configured per app in Partner Center; `state` is "strongly recommended" and is validated + single-use here.
* Code exchange: `GET https://auth.tiktok-shops.com/api/v2/token/get` with `app_key, app_secret, auth_code, grant_type=authorized_code`
  (**not** the OAuth-standard `authorization_code`). The auth code is valid 30 minutes.
* Refresh: `GET https://auth.tiktok-shops.com/api/v2/token/refresh` with `grant_type=refresh_token`. Access token default life is 7 days;
  when the refresh token expires or the seller revokes access, the seller must re-authorize.
* Response carries `access_token_expire_in` / `refresh_token_expire_in` (Unix seconds), `seller_name`, `seller_base_region`, `granted_scopes`.
  Nana uses `granted_scopes` to detect whether the CS scope is active.
* Shops: `GET /authorization/202309/shops` → `shops[].{id, cipher, region, code, seller_type}`; `cipher` is sent as `shop_cipher`.

**Request signing** — [Sign your API request](https://partner.tiktokshop.com/docv2/page/sign-your-api-request),
[Common parameters](https://partner.tiktokshop.com/docv2/page/common-parameters)

* `HMAC-SHA256(app_secret, app_secret + path + sorted(key+value of query excluding sign & access_token) + raw body + app_secret)`; body is
  omitted for `multipart/form-data`. Query always has `app_key`, `timestamp` (10-digit seconds, accepted window −5 min / +30 s), `sign`.
* API versions ≥ `202309` take the access token in the `x-tts-access-token` header (not signed).

**Webhooks** — [Overview](https://partner.tiktokshop.com/docv2/page/tts-webhooks-overview),
[Configuration guide](https://partner.tiktokshop.com/docv2/page/configuration-guide),
[Order status change](https://partner.tiktokshop.com/docv2/page/1-order-status-change),
[New message](https://partner.tiktokshop.com/docv2/page/14-new-message),
[Seller deauthorization](https://partner.tiktokshop.com/docv2/page/6-seller-deauthorization),
[Upcoming authorization expiration](https://partner.tiktokshop.com/docv2/page/7-upcoming-authorization-expiration)

* Signature is the **`Authorization` header** (bare lowercase hex, no `Bearer`): `HMAC-SHA256(key=app_secret, msg=app_key + raw_body)`.
  Our implementation reproduces the published vector (`abcdef` / `123` → `5dec0f11…ac05`, `test_webhook_signature_matches_published_test_vector`).
  There is no timestamp in the signed material, so replay protection = dedupe on `tts_notification_id`.
* Respond `200` within **3 seconds**; `401` for bad signatures. Processing therefore runs in a background task.
* Envelope: `{type, tts_notification_id, shop_id, timestamp, data}`. Documented numeric `type`s: `1` order status, `6` deauthorization,
  `7` upcoming expiration, `14` new message. TikTok warns not to branch on the numeric type alone, so the parser also accepts an
  `event_type` string and falls back to the shape of `data`.
* `ORDER_STATUS_CHANGE.data = {order_id, order_status, is_on_hold_order, update_time}`; statuses `UNPAID, ON_HOLD, AWAITING_SHIPMENT,
  AWAITING_COLLECTION, CANCEL, IN_TRANSIT, DELIVERED, COMPLETED`.
* `NEW_MESSAGE.data = {conversation_id, message_id, index, type, content(JSON string), create_time, is_visible, sender{im_user_id, role}}`;
  `sender.role ∈ BUYER, SHOP, CUSTOMER_SERVICE, SYSTEM, ROBOT`.

**Orders** — [Get Order List](https://partner.tiktokshop.com/docv2/page/650aa8094a0bb702c06df242?external_id=650aa8094a0bb702c06df242),
[Get Order Detail](https://partner.tiktokshop.com/docv2/page/get-order-detail-202309)

* `POST /order/202309/orders/search` (`page_size` 1–100, `page_token`, body filters `update_time_ge/lt`), then
  `GET /order/202309/orders?ids=…` (1–50 ids; the call fails entirely if any id is invalid).
* Recipient address is **not available for `UNPAID`/`ON_HOLD`** orders; sync never blanks details it already has.
* Order list/detail need `seller.order.info` (or the FS order & fulfillment scope).

**Products** — [Search Products](https://partner.tiktokshop.com/docv2/page/search-products-202309),
[Get Product](https://partner.tiktokshop.com/docv2/page/get-product-202309)

* `POST /product/202312/products/search` (`status` filter, `page_size` 1–100); returns `id, title, status, skus[].{id, seller_sku, price{currency, sale_price}, inventory[].quantity}`.
  Only `ACTIVATE` products are mapped; prices are VND strings.

**Customer service** — [Customer Service API review requirements](https://partner.tiktokshop.com/docv2/page/customer-service-api-review-requirements),
[Customer Service app features](https://partner.tiktokshop.com/docv2/page/app-features),
[Get Conversations](https://partner.tiktokshop.com/docv2/page/get-conversations-202309),
[Get Conversation Messages](https://partner.tiktokshop.com/docv2/page/get-conversation-messages-202309),
[Send Message 202606](https://partner.tiktokshop.com/docv2/page/send-message-202606) (a `202309` version also exists)

* Scope `seller.customer_service`. `GET /customer_service/202309/conversations` (page 1–20) and `…/{id}/messages` (page 1–10).
* `POST /customer_service/202606/conversations/{id}/messages` with `{type:"TEXT", content:"{\"content\":\"…\"}", sender_role}`;
  text ≤ 2,000 chars. **`sender_role=ROBOT` marks AI-bot replies** (`CUSTOMER_SERVICE` = human, `SYSTEM` = auto-replies); Nana sends bot replies as
  `ROBOT` and inbox replies as `CUSTOMER_SERVICE`. Sending is refused once the conversation's window has expired (error `45109001`).
  The agent may send only if there was a chat in the last 30 days, an order in the last 60 days, or a return/refund history (`can_send_message`).

**Content posting (optional, not implemented)** — [Post shoppable video 202505](https://partner.tiktokshop.com/docv2/page/post-shoppable-video-202505),
[Upload video file](https://partner.tiktokshop.com/docv2/page/68f067f52720d80497108dd3)

* The API exists (`POST /affiliate_creator/202505/videos/video_files`, then `POST /affiliate_creator/202505/videos`) but needs scope
  `creator.video.write` and a **creator** token (`user_type=1`), a different authorization flow from the seller token this channel uses.
  Product-listing videos (`POST /product/202309/files/upload`, `seller.product.basic`) are a catalogue feature, not feed posting.
  Left out on purpose; the capability manifest reports it as `optional_not_implemented`.

## Live requirements (what a human must do before `NANA_SHOP_MODE=live`)

Nothing below has been started. All of it is done by the Nana operator in Partner Center.

1. **ISV partner registration.** Register as an *App developer / system integrator (ISV)*: registration region = Vietnam, target market = VN,
   upload the *Giấy chứng nhận đăng ký doanh nghiệp* (enterprise registration certificate; check the document belongs to the applicant, not a
   branch) and the registered business scope, plus company introduction.
   ([ISV registration guide](https://partner.tiktokshop.com/docv2/page/isv-registration-review-business-and-identity-information))
2. **Create the app and pick its category.** Category decides scopes, review expectations and **buyer-data masking**, and cannot be changed
   afterwards. Public app (listed) vs custom app (private authorization link; app review still applies to Connector-category apps and apps
   reaching 25+ seller authorizations).
   ([App review requirements](https://partner.tiktokshop.com/docv2/page/app-review-requirements))
3. **Request the Customer Service scope separately.** In Partner Center → App & Service → Manage API → *Customer Service
   (`seller.customer_service`)*. If it is missing for the VN market / your category, TikTok says a new app in a category that offers it is
   required (no exceptions via support). Review needs ([CS API review requirements](https://partner.tiktokshop.com/docv2/page/customer-service-api-review-requirements)):
   * a **working customer-service product**: view conversations, send/receive messages, view history (recordings/screenshots; other platforms
     and test environments are accepted, static prototypes are not; the TikTok API need not be integrated yet);
   * **seller demand** evidence — cooperation records, expressions of interest, or a **pilot plan naming the sellers** (no minimum count) — *or*
     scale (≥1,000 authorized sellers or ≥1 M API calls/day);
   * a playable MP4/MOV demo ≥ 10 s, clear functional screenshots, test account + reviewer instructions
     ([general review rules](https://partner.tiktokshop.com/docv2/page/app-review-requirements)).
   The Nana inbox in this channel (`/conversations`, takeover, reply) is the working product to demo; the pilot plan names the first VN shops.
4. **Buyer data masking (2026-10-12).** Order List/Detail return buyer name, phone, e-mail and address *masked* unless the app category is on
   TikTok's unmasked list (Connector, ERP, multi-channel, OMS/WMS, shipping, CRM, loyalty, …). A pure customer-support category receives masked values.
   Nana's order sync stores masked values as-is and flags the order; nothing breaks, but shipping integrations (GHN/GHTK) cannot rely on
   TikTok-provided recipient data (orders on TikTok logistics are redacted regardless).
   ([2026 October API updates](https://partner.tiktokshop.com/docv2/page/pcr7j9rd))
5. **Partner Center settings:** Redirect URL = `https://api.narna.org/v1/shop/tiktok-shop/oauth/callback`; webhook callback =
   `https://api.narna.org/v1/shop/tiktok-shop/webhook` (HTTPS, valid certificate, 3 s response); note the app's `service_id`.
6. **Server env** (secrets stay out of git; see `docs/SECRETS.md`):

| Variable | Required | Purpose |
|---|---|---|
| `NANA_SHOP_MODE` | – | `mock` (default) or `live` |
| `NANA_SHOP_SECRET_KEY` | live | Encrypts stored TikTok tokens (shared with the rest of the shop module) |
| `NANA_TIKTOK_APP_KEY` / `NANA_TIKTOK_APP_SECRET` | webhook + live | App credentials. Webhooks fail closed (`503`) without them. Aliases: `TIKTOK_SHOP_APP_KEY` / `TIKTOK_SHOP_APP_SECRET` |
| `NANA_TIKTOK_SERVICE_ID` | live | Builds the seller authorization URL. Alias: `TIKTOK_SHOP_SERVICE_ID` |
| `NANA_TIKTOK_CS_ENABLED` | – | `true` only if TikTok's token response omits `granted_scopes` and the CS scope is approved |
| `NANA_TIKTOK_CS_SEND_VERSION` | – | Send Message API version, default `202606` |
| `NANA_TIKTOK_ORDER_LOOKBACK_DAYS` | – | First-sync window, default `7` |
| `NANA_TIKTOK_WEBHOOK_URL` | – | Address registered via Update Shop Webhook (default `https://api.narna.org/v1/shop/tiktok-shop/webhook`) |
| `NANA_TIKTOK_API_BASE` / `_AUTH_BASE` / `_AUTHORIZE_URL` | – | Host overrides (sandbox / testing) |
| `NANA_SHOP_ADMIN_TOKEN` | cron | Guards `POST /v1/shop/tiktok-shop/admin/sync` |

7. **Cron:** `curl -X POST -H "X-Admin-Token: $NANA_SHOP_ADMIN_TOKEN" https://api.narna.org/v1/shop/tiktok-shop/admin/sync` hourly.

## API (all under `/v1/shop/tiktok-shop`)

| Route | Auth | Purpose |
|---|---|---|
| `GET /capabilities` | none | Capability manifest (implemented vs optional, scopes, verification state) |
| `POST /shops/{id}/authorize` | API key | Returns `authorize_url` + `state` (mock: points to the local callback with the fixture code) |
| `GET /oauth/callback` | state | Seller redirect target; 302 to `…/social-business?tab=channels&tiktok=connected` or `?tiktok=error&reason=…` (`token_exchange_failed`, `shops_fetch_failed`, `tiktok_unreachable`, `no_vn_shop`, …). HTTP 4xx/5xx from TikTok with a JSON envelope are parsed as API errors (never swallowed as unreachable). |
| `GET /shops/{id}/status` · `DELETE /shops/{id}/connection` | API key | Connection state (`connected, reauth_required, deauthorized, disconnected`) |
| `POST /shops/{id}/webhooks/subscribe` | API key | (Re)register webhook topics |
| `POST /shops/{id}/sync/orders` · `/sync/products` | API key | Manual sync |
| `GET/PATCH/POST /shops/{id}/conversations[/{cid}[/reply]]` | API key | TikTok inbox, takeover toggle, human reply |
| `POST /webhook` | HMAC | TikTok push endpoint |
| `POST /admin/sync` | `X-Admin-Token` | Cron: refresh + reconcile everything |

Mock-mode demo (no credentials besides local webhook key/secret):

```bash
export NANA_TIKTOK_APP_KEY=demo NANA_TIKTOK_APP_SECRET=demo-secret   # only needed to receive webhooks; local demo values
T=localhost:8000/v1/shop/tiktok-shop/shops/1; AUTH="Authorization: Bearer $API_KEY"
URL=$(curl -s -XPOST -H "$AUTH" $T/authorize | jq -r .authorize_url)   # mock: a local callback URL with the fixture code
curl -si "localhost:8000$URL" | head -1                                # 302 → …/shop?tiktok=connected&shop_id=1
curl -s -XPOST -H "$AUTH" $T/sync/orders                               # {"found":3,"created":3,…}
curl -s -XPOST -H "$AUTH" $T/sync/products                             # {"added":3,…}
```

`web/backend/tests/test_shop_tiktok_flow.py` drives the same flow (plus signed webhooks, chat, takeover, refresh and lifecycle events) in-process.

## Behaviour worth knowing

* **Orders** land in `shop_orders` with `source='tiktok_shop'` (status map: `UNPAID/ON_HOLD→new`, `AWAITING_*→confirmed`,
  `IN_TRANSIT/DELIVERED→shipping`, `COMPLETED→completed`, `CANCEL(LLED)→canceled`). Units are aggregated per SKU; amounts are VND integers.
  New *open* orders emit the existing `new_order` add-on event with `channel='tiktok_shop'`. Re-syncs are idempotent via `tiktok_order_links`.
* **Products** are written into `knowledge.products` (price = lowest SKU price, extra SKU prices as `combos`, stock = sum of inventory). Only
  entries created by the sync (`tiktok_product_links`) are updated/removed; a hand-written product with the same name is never overwritten
  (`skipped_manual`). Deactivated listings are removed so the bot cannot quote stale prices.
* **Chat safety** (on top of the shared guardrails/price guard/quota):
  * our own replies come back as `NEW_MESSAGE`; senders `ROBOT`/`SYSTEM` and any message whose id we stored are ignored (no reply loops);
  * a `CUSTOMER_SERVICE`/`SHOP` message we did not send (a human answering in Seller Center) pauses the bot for that chat;
  * order-intent messages get a fixed "order on TikTok Shop → *Mua ngay*" reply: chat-based order capture (name/phone/address) is disabled for this channel;
  * an AI reply containing a link, phone number, e-mail or another app's handle (Zalo, Facebook, …) is **not sent**; the chat is handed to a human.
    This is a deliberate precaution against steering buyers off-platform, not a rule cited from TikTok docs;
  * images/videos from buyers → human; cards and system notices are ignored.
* **Tokens** are Fernet-encrypted at rest (`NANA_SHOP_SECRET_KEY`), never returned by the API, and wiped on deauthorization/disconnect.
  A refresh *rejected* by TikTok marks the connection `reauth_required`; a network failure does not.
* One Nana shop can hold several TikTok shops (up to 50); one TikTok shop belongs to one Nana shop. Each chat stores the TikTok shop it came to (`shop_conversations.account_id`).

## Plugging into the channel-adapter abstraction

`adapter.py` defines `ChannelAdapter` (a `typing.Protocol`) and `TikTokShopAdapter`. When the shared abstraction lands, map it 1:1:

| Abstraction need | TikTok implementation |
|---|---|
| verify webhook | `TikTokShopAdapter.verify_webhook(headers, raw_body)` (static) |
| parse inbound message | `TikTokShopAdapter.parse_inbound_message(raw_body)` → `InboundMessage(channel, shop_ref, conversation_ref, message_id, sender, text, kind)` |
| send reply | `adapter.send_reply(conversation_ref, text, as_human=False)` → `SendResult` |
| sync orders / products | `adapter.sync_orders(since)` / `adapter.sync_products()` → `SyncResult` |
| channel id | `"tiktok_shop"` (`ShopConversation.channel`, `ShopOrder.source`) |
| conversation key | `ShopConversation.psid` = TikTok `conversation_id`, `page_pk=NULL` |

Follow-ups to do **after** both branches are merged (deliberately not done here to avoid touching files the refactor owns):

1. Register `TikTokShopAdapter` in the abstraction's registry and delete the explicit mount (`install_tiktok_shop(app)` in `app/main.py`);
   keep `tiktok_shop/router.py` for the channel-specific routes (OAuth callback, cron) or fold them into a generic `/channels/{channel}/…` router.
2. `router.list_conversations` filters `channel == "messenger"`; the abstraction should list all channels so the TikTok inbox appears in the
   shared inbox UI (today it has its own `/conversations` routes).
3. `engine.owner_reply` only applies the 24 h window to `messenger`; TikTok's window is enforced by TikTok (`45109001` → 409) and is passed through.
4. Give the engine a per-channel `supports_chat_orders` flag and drop the order-intent pre-guard in `messaging.py` (`_redirect_order_intent`).
5. Replace the knowledge write in `product_sync.py` with the abstraction's catalogue/knowledge sink if it introduces one.
6. Put plan gating (`plans.py` feature flag) around the channel once pricing for marketplaces is decided; there is none yet.

Tables added (prefixed `tiktok_`, created by `init_db()` via the package import): `tiktok_connections`, `tiktok_auth_states`,
`tiktok_order_links`, `tiktok_product_links`, `tiktok_webhook_events`. No existing table or column is altered.

## Verification status

**Verified against docs and unit-tested** (fake transport; request path, method, query, body bytes and signature are asserted):
authorization URL + code exchange + refresh, request signing (incl. the published example string), webhook signature (published test vector),
Get Authorized Shops / Order List / Order Detail / Search Products / Send Message / Update Shop Webhook request shapes, order and product mapping,
token-refresh + re-authorization state machine, webhook idempotency, deauthorization, and the whole mock-mode flow through HTTP.

**Unverified — needs a pilot shop before production:**

* Every call against real TikTok servers (none was made).
* Whether a bot reply sent with `sender_role=ROBOT` is echoed with role `ROBOT` (assumed; the id-stamping fallback covers `SHOP`), and whether a human
  reply from Seller Center arrives as `CUSTOMER_SERVICE` or `SHOP`.
* Line-item quantity: the official order guide shows one line item per unit, while a third-party SDK shows a `quantity` field. The mapper groups by SKU and
  honours `quantity` when present.
* The error codes `105001/105002` as "access token expired" (a refresh+retry heuristic only; the refresh call itself is authoritative).
* `NEW_MESSAGE` webhook payload does not carry the buyer nickname; chats are labelled `Khách TikTok …<last4>` until Get Conversations is used for names.
* Search Products returns SKU `seller_sku` but no SKU display names, so multi-SKU combos are labelled by `seller_sku`; `Get Product` would add attributes/description.
* Webhook documentation is inconsistent on the envelope key (`type` number in the overview vs `event_type` string in the re-authorization guide); both are accepted.
* Availability of the Customer Service scope / category for VN, and the exact masking rules for the chosen category.
* The off-platform content filter is a precaution, not a documented TikTok rule.
* NEW_CONVERSATION, cancellation/return webhooks, package updates, conversation polling as a reconcile for missed chat webhooks, mark-as-read: not implemented.
