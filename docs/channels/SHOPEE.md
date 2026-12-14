# Shopee Open Platform v2 — Nana channel

Code: `web/backend/app/shop/channels/shopee/` (adapter, signing client, offline mock) on top of the shared
`channels/marketplace/` framework ([PLUGGING-IN.md](PLUGGING-IN.md)). Live calls only happen with `NANA_SHOP_MODE=live`;
the default `mock` mode runs the whole flow offline against fixtures that mirror the real response shapes.

> **NO buyer chat.** Shopee stopped accepting new third-party Chat API / Customer Service app applications on
> **2024-11-18**, and the Chat API conditions **prohibit chatbot replies**. Nana therefore does **not** read or answer Shopee
> buyer chat, and says so in the API (`capabilities.chat.status = "not_possible"`) and in the *Kênh bán hàng* tab. Reply to
> Shopee buyers in Shopee Seller Centre. Details and sources in [Buyer chat](#buyer-chat-not-implemented-by-design).

Verified against the official documentation on **2026-12-14** (see [Sources](#sources) for how, and
[Unverified](#unverified--assumptions) for what could not be confirmed).

## Capabilities

| Capability | Status | Notes |
|---|---|---|
| Shop authorization (OAuth-style) + token refresh | **Done** (mock-tested, live path built from docs) | `open.shopee.com/auth` link, `/api/v2/auth/token/get`, `/api/v2/auth/access_token/get`; rotating single-use refresh token persisted before use continues |
| Push (webhook) verification | **Done** | `Authorization = HMAC-SHA256(push_key, callback_url + "|" + raw_body)`; old + new push key accepted during rotation; duplicates ignored |
| Order sync → Nana orders (`source='shopee'`) | **Done** | `get_order_list` (15-day windows) + `get_order_detail`; idempotent upsert; push codes 3/4 refresh one order |
| Product sync → shop knowledge | **Done** | `get_item_list` + `get_item_base_info` + `get_model_list`; additive merge, never clobbers owner edits |
| AI-drafted review replies (owner approves) | **Done** | `get_comment` + `reply_comment`; no auto-post path exists |
| Shopee Video | **API exists — not built** | `v2.video.*` is a *User-type* API in app category "Shopee Video Management"; deferred, see below |
| Buyer chat | **Not possible / not implemented** | closed to third parties, chatbots prohibited |

`orders` are written to `shop_orders` with `source='shopee'` (the existing column that holds the channel; there is no
separate `channel` column today — see [PLUGGING-IN.md](PLUGGING-IN.md#order-channel-column)).

## Configuration

| Variable | Purpose |
|---|---|
| `NANA_SHOP_MODE` | `mock` (default, offline) or `live` |
| `NANA_SHOP_SECRET_KEY` | encrypts stored tokens (required in live) |
| `NANA_SHOP_API_URL` | public API base, default `https://api.narna.org` (builds the redirect and push URLs) |
| `NANA_SHOPEE_PARTNER_ID`, `NANA_SHOPEE_PARTNER_KEY` | Open Platform app credentials (live) |
| `NANA_SHOPEE_PUSH_KEY` | **Live Push partner key** — separate from the API partner key since 2025-02-14 |
| `NANA_SHOPEE_PUSH_KEY_PREVIOUS` | old push key, keep for ≥ 1 day after a key reset |
| `NANA_SHOPEE_PUSH_URL` | callback URL exactly as entered in Console → Push Mechanism (it is part of the signed string). Default `{NANA_SHOP_API_URL}/v1/shop/marketplaces/shopee/webhook` |
| `NANA_SHOPEE_ENV` | `live` (default) or `sandbox` |
| `NANA_SHOPEE_API_HOST` / `NANA_SHOPEE_AUTH_URL` | optional host overrides |

Endpoints (all under `/v1/shop`, API-key authenticated unless noted):

* `GET  /shops/{id}/marketplaces` — capabilities, configuration state, connected accounts
* `POST /shops/{id}/marketplaces/shopee/authorize` → `{authorize_url}`; Shopee redirects to
  `GET /marketplaces/shopee/callback` (public, protected by an encrypted, 15-minute `state`)
* `POST …/accounts/{aid}/sync/orders|products|reviews`, `GET …/reviews`, `POST …/reviews/{rid}/draft|approve|skip`,
  `DELETE …/accounts/{aid}`
* `POST /marketplaces/shopee/webhook` — Shopee Push (public, signature-verified; replies `204` with an empty body)

## Authorization and tokens

1. Nana builds `https://open.shopee.com/auth?auth_type=seller&partner_id=…&redirect_uri=…&response_type=code&state=…`
   (sandbox: `open.sandbox.test-stable.shopee.com`). `redirect_uri` is `{NANA_SHOP_API_URL}/v1/shop/marketplaces/shopee/callback`;
   its **domain must be declared in the Console** as the Live/Test Redirect URL Domain or Shopee rejects the link.
2. The seller logs in, confirms, and picks an authorization length (7/30/90/180/365 days or a date ≤ 365 days). Shopee redirects
   with `code` (+ `shop_id`, or `main_account_id` for a main account) and echoes `state`.
3. `POST /api/v2/auth/token/get` (`partner_id`, `timestamp`, `sign` in the query; `code`, `partner_id`, `shop_id|main_account_id` in the
   body). A main-account authorization yields one Nana account per `shop_id_list` entry.
4. `access_token` lives **4 hours**; `refresh_token` lives **30 days and is single use** — every refresh returns a new pair. Nana
   refreshes when < 5 minutes remain, under a row lock, and commits the new pair immediately. A refused refresh marks the
   account `reauth_required`. A mid-call `error_auth` triggers exactly one forced refresh + retry.
5. The seller's authorization (≤ 365 days) is a **separate clock** from the tokens: `get_shop_info.expire_time` is stored as
   `authorized_until`, and the UI warns 14 days ahead. Push code 12 also raises the warning; push code 2 (authorization cancelled)
   revokes the account and wipes the stored tokens.

Signing (`partner_key`, HMAC-SHA256, lowercase hex): public APIs sign `partner_id + path + timestamp`; shop APIs sign
`partner_id + path + timestamp + access_token + shop_id`. Tests recompute these independently.

## Orders

`GET /api/v2/order/get_order_list` (`time_range_field=update_time`, `time_from/time_to` ≤ 15 days apart, `page_size ≤ 100`,
cursor) → `GET /api/v2/order/get_order_detail` (≤ 50 `order_sn`, optional fields `recipient_address,item_list,total_amount,…`).

| Shopee `order_status` | Nana status |
|---|---|
| `UNPAID` | not imported (re-checked on later syncs; imported once it changes) |
| `PENDING` | `new` |
| `READY_TO_SHIP`, `PROCESSED`, `RETRY_SHIP`, `IN_CANCEL` | `confirmed` |
| `SHIPPED`, `TO_CONFIRM_RECEIVE` | `shipping` |
| `COMPLETED` | `completed` |
| `CANCELLED`, `TO_RETURN` | `canceled` |

The raw Shopee status, COD / payment method, buyer note and (if not VND) currency are kept in `shop_orders.notes`.
`total_amount` is Shopee's own figure. Recipient name/phone/address that Shopee masks (`*`) are **not stored**; the order is flagged
instead (see pentest requirement below). Re-syncs are fingerprinted, so unchanged orders are no-ops and status changes update the
same row. `channels/marketplace/service.add_order_listener` lets shipping/CRM code react to created/updated orders.

## Products → shop knowledge

`get_item_list` (`item_status=NORMAL`) → `get_item_base_info` (≤ 50 ids) → `get_model_list` for items with variants. New products are
added to the knowledge base (price = `current_price`, old price = `original_price` when higher, stock = total available stock, SKU as
alias, note "Có bán trên Shopee"; variants become `combos`, unavailable models are skipped). Existing products (matched by normalized
name) only get missing stock/price filled — owner edits win unless `overwrite_prices=true`. Nothing is ever deleted. The existing
price guard then lets the Messenger bot quote exactly those prices and no others.

## Review replies (owner approves)

`GET /api/v2/product/get_comment` (cursor, `page_size ≤ 100`; Shopee serves at most ~500 recent comments) →
rows in `shop_mp_reviews` (already-replied ones are marked `replied_elsewhere`). **Draft**: the configured LLM (falls back to a
fixed Vietnamese template) with the review text framed as *data*; the draft is rejected and replaced by the template if it contains a
link, an unknown price, or — for ≤ 3★ — a commitment (hoàn tiền / đền bù / voucher …). Reviews of 1–2★ get an apology and an
invitation to contact the shop, never a promise. **Approve**: only an explicit owner call (`…/approve`, optionally with edited text) posts
via `POST /api/v2/product/reply_comment` (`comment_list` of `{comment_id, comment}`); the same guardrails run on the owner's text. Replies
are capped at 500 characters (see Unverified). A drafted review that is never approved is never sent.

## Shopee Video

The API exists: `v2.media.init_video_upload` / `upload_video_part` / `complete_video_upload`, then `v2.video.get_cover_list`,
`edit_video_info`, `post_video`, `get_video_list`, `get_video_detail`, analytics (Developer Guide
[706](https://open.shopee.com/developer-guide/706), last updated 2025-12-19). It is a **User-type** API (needs `user_id` +
access token, authorization via `auth_type=user`) and only callable by an app of category **"Shopee Video Management"** — a
different app and authorization from the order/product app. Deferred: it needs a second Console app, a chunked binary upload pipeline
and an approval UX. Capability reported as `deferred`.

## Buyer chat (not implemented, by design)

* [Announcement 1026](https://open.shopee.com/announcements/1026) (19 Nov 2024): from **18 Nov 2024** Shopee no longer accepts new
  *Customer Service App* applications from individual third parties and third-party partner platforms, nor new *Chat OpenAPI* applications.
* [FAQ 56 "How to apply Chat API document permission"](https://open.shopee.com/faq/56) (updated 2026-11-16): the note repeats the
  closure; the conditions of use state *"Certain automatic chat messages such as proactive order updates, promotional chat
  broadcasts and **chatbot replies are prohibited**"* and ask integrators to use Push for real-time messages.
* Announcements [1430](https://open.shopee.com/announcements/1430) (2026-06-17) and [1481](https://open.shopee.com/announcements/1481)
  (2026-07-21) restate that Customer Service apps for third parties stay closed; Brazil-registered business sellers can only
  be considered via their Account Manager, case by case.

So there is no Shopee chat code path: `ShopeeAdapter` inherits the base class's `NotSupported` for chat, `/chat/*` routes answer
`409 chat_not_supported`, and a test asserts the Shopee client/adapter/mock contain no chat endpoints.

## Becoming an ISV (Third-party Partner Platform) — what it takes (do NOT register yet)

Nothing has been registered or applied for by this change. Requirements, from the Open Platform developer guide / education hub:

1. **Registered business** with valid business documents (account type *Third-party Partner Platform (ISV)*). A *Registered Business
   Seller* account serves **only its own shop** — the fastest route for a single pilot shop is that shop's own
   *Seller In House System* app instead of an ISV app.
2. **A live product** with existing e-commerce integrations identifiable through a **test/trial account**: submit the live product URL
   (HTTPS, TLS ≥ 1.2, "A" security rating) and trial login with all features enabled for Shopee's testing. Regional extras apply
   (CN cross-border: software-development business scope, registered capital > 100,000 RMB, notify the Account Manager; TW: integrations
   with a major regulated e-commerce platform; KR/JP cross-border: notify the Account Manager).
3. **Unmasked buyer data needs a penetration test.** Buyer name, phone, e-mail and address are masked by default
   ([Requesting Access to Sensitive Data](https://open.shopee.com/developer-guide/718), 2026-12-01): ISVs serving **Vietnam** (also TH, MY,
   SG, PH, and CNCB/HKCB ISVs) must upload a valid **black-box penetration-test report** (a vulnerability scan alone is rejected; all
   critical/high findings remediated) in Console → Account Information, enable the **PII Necessity Declaration** on the app and declare
   every server IP that calls OpenAPI. Review takes ~10 working days; approval is valid **2 years** from the report's issue date
   ([announcement 1463](https://open.shopee.com/announcements/1463)). Without it the APIs still work but PII comes back masked — Nana
   handles that (orders import, PII fields blank, flagged).
4. **App category decides API access** ("permissions are defined exclusively by the category chosen at app creation"): an *ERP System*
   app can call every endpoint Nana uses (`get_order_list/detail`, `get_item_list/base_info`, `get_model_list`, `get_comment`,
   `reply_comment`, `get_shop_info`). Review-related APIs are *not* available to every category (e.g. `reply_comment` is limited to ERP
   System, Seller In House System, Product Management).
5. Console set-up: redirect URL domain(s), IP allow-list (`source_ip_undeclared` otherwise), Push Mechanism callback URL + its own
   partner key, then *Go Live*.

## Sources

Official documentation, read on 2026-12-14 (the guide pages are a JavaScript app; API-reference facts were read from the same JSON
service the reference pages use, `open.shopee.com/opservice/api/v1/doc/api/?api_name=<name>&version=2`):

* API reference: `v2.public.get_access_token`, `v2.public.refresh_access_token`, `v2.shop.get_shop_info`, `v2.order.get_order_list`,
  `v2.order.get_order_detail`, `v2.product.get_item_list`, `v2.product.get_item_base_info`, `v2.product.get_model_list`,
  `v2.product.get_comment`, `v2.product.reply_comment`, `v2.video.get_video_list`, `v2.video.post_video`, `v2.media.init_video_upload`.
* [Announcement 902](https://open.shopee.com/announcements/902) — new authorization link, redirect-domain verification.
* [Announcement 1089](https://open.shopee.com/announcements/1089) — independent Push Mechanism partner key (live 2025-02-14).
* [Announcement 1026](https://open.shopee.com/announcements/1026), [FAQ 56](https://open.shopee.com/faq/56), announcements 1430 / 1481 — chat.
* [Developer Guide 718](https://open.shopee.com/developer-guide/718), [announcement 1463](https://open.shopee.com/announcements/1463) — sensitive data / pentest.
* [Developer Guide 706](https://open.shopee.com/developer-guide/706) — Shopee Video.
* Shopee Seller Education Hub "Open API for Independent Service Vendors (ISV)" and the Developer Guide "Developer account registration"
  (read via a faithful mirror, `kgcang.com`, snapshot 2026-09) — account types and ISV requirements.
* Guide pages that could not be fetched directly (Authorization & Authentication id 20, Push Mechanism id 18, API calls id 16) were
  cross-checked against two independent public implementations that quote them
  ([Kavio Labs developer notes, 2026-11-07](https://cs-cart.kaviolabs.com/docs/addons/shopee/developer/) and the `shopee-api-client` README).

## Unverified / assumptions

* Exact **rate limits** are not published (`error_rate_limit`, `error_limit` exist); Nana does not throttle beyond paging.
* **Reply length**: the official `reply_comment` page does not state a limit; 500 characters comes from third-party API mirrors and is
  used as a conservative cap.
* Sandbox API host (`openplatform.sandbox.test-stable.shopee.sg`) is taken from the Developer Guide as quoted by third parties; the API
  reference lists `partner.test-stable.shopeemobile.com`. Both are overridable (`NANA_SHOPEE_API_HOST`).
* Push **codes** (1 authorization, 2 authorization cancelled, 3 order status, 4 tracking number, 12 authorization expiry) and the 3-second
  / retry (300 s, 1800 s, 10800 s) behaviour come from the Push guide as quoted by the two implementations above.
  The Console's *Verify* test push is acknowledged and ignored.
* `v2.push.set_push_config` is login-gated and not used: register the callback URL in the Console.
* Not exercised against a real Shopee shop — no credentials exist (by instruction). The mock mirrors documented shapes, so field-name
  drift in production is the main residual risk; run the live smoke test below once credentials exist.

## Live smoke test (after a human registers the app)

1. Set the env vars above, `NANA_SHOP_MODE=live`, deploy, declare redirect domain + IPs + push URL in the Console.
2. *Kênh bán hàng → Kết nối Shopee* with a sandbox shop; run *Đồng bộ đơn hàng* / *sản phẩm* / *đánh giá*.
3. Trigger a test push from the Console and confirm `204`; change an order status and watch it update.
