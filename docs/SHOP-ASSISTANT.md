# Nana Shop Assistant — runbook

Multi-tenant, multi-channel shop assistant (Facebook, Instagram, Zalo OA, Threads) that lives inside the
existing NARNA cloud API (`/v1/shop/...`) and web app (`/shop`, ready for `shop.narna.org`). One unified
inbox, one orders list and one shop knowledge base serve every channel; the monthly AI-reply quota is shared.
It does **not** touch the legacy `/v1/agent/facebook/webhook`. Channel research, official-doc citations and the
list of unverified items: [`docs/CHANNELS-RD.md`](CHANNELS-RD.md).

**Safe by default:** `NANA_SHOP_MODE=mock` (the default) never calls Meta, Telegram or an LLM. Live traffic only
happens with `NANA_SHOP_MODE=live`.

## Layout

```
web/backend/app/shop/
  router.py            all /v1/shop routes (+ install_shop(app))
  engine.py            conversation engine: dedupe, 10-turn memory, quota, handoff, orders
  guardrails.py        deterministic policy: handoff topics, redirects, price guard, spam filter
  knowledge.py         knowledge schema, product matching, system prompt
  orders.py            Vietnamese order extraction + draft merge
  billing.py           prepaid top-ups (100đ per AI message), VietQR invoices, SePay + Casso webhooks (idempotent)
  owner_assistant.py   "Trợ lý Nana" owner chat commands
  deletion.py          Meta data-deletion callback + customer erasure
  services/facebook/   Facebook Services Registry (see below)
  channels/            channel abstraction (see "Channels"): base.py adapter interface, registry.py,
                       facebook.py / instagram.py / zalo.py / threads.py adapters, pipeline.py (inbound),
                       comments.py (shared comment flow), windows.py (reply windows), zns.py, tokens.py,
                       fixtures.py (documented webhook shapes), router.py (/v1/shop/channels/...)
  addons/              add-on registry (Telegram live; Webhook-Sheets config slot; the old Zalo OA slot is retired —
                       Zalo is now a channel)
  llm/                 provider adapter (mock rule-based, Gemini, OpenAI-compatible)
  presets/             Huyền Cơ (primary pilot) + BEBE STORE (secondary demo)
  seed.py              idempotent seeding CLI
  shipping/            GHN / GHTK waybills, address normalization, tracking — see [SHIPPING.md](SHIPPING.md)
  skills/              Nana agent skills (sales + customer care): triggers, steps, tools, Vietnamese templates
web/frontend/src/pages/shop/   Vietnamese-first workspace UI (/shop). Application shell and module nav: [APPLICATION-ARCHITECTURE.md](APPLICATION-ARCHITECTURE.md)
web/frontend/src/pages/DataDeletion.tsx   /data-deletion legal page
web/backend/tests/             pytest suite (mock mode)
```

Marketplace connectors (Shopee, Lazada: orders, products, review replies, Lazada IM) live in `web/backend/app/shop/channels/` — see [docs/channels/](channels/PLUGGING-IN.md).

Social Commerce Intelligence (unified connectors, content studio, inbox, catalog, analytics, agents) wraps those modules: see [SOCIAL-COMMERCE.md](SOCIAL-COMMERCE.md).

## Marketing page (`/facebook-shop`, `/en/facebook-shop`)

Public bilingual landing page for shop owners: `web/frontend/src/pages/facebookShop/` (`content.ts` = copy, `seo.ts` = head tags).
Vietnamese is the default (`/facebook-shop`, `?lang=en` redirects), English lives at `/en/facebook-shop`. `vite build` also emits
static `facebook-shop/index.html` and `en/facebook-shop/index.html` with per-language title/OG/hreflang tags (nginx serves them).

**Content rule:** only list features whose registry status is `available` (plus the Telegram add-on). When a planned service ships
(or plan limits in `plans.py` change), update `content.ts`; never announce a service before it is live.

## Multichannel page (`/business`, `/en/business`)

Positioning page for shops that sell on several platforms: `web/frontend/src/pages/business/` (`content.ts` = copy and the
per-channel status, `seo.ts` = head tags; prerendered by the same Vite plugin as `/facebook-shop`). It reuses the `.fbs` styles.

**Status rule:** a channel is `live` only when real shops can connect it in production today; everything built but still
waiting on platform approval (App Review, partner registration, IM/CS scopes) is `early`. Move a channel to `live` in
`content.ts` when that changes, and never list a capability the channel docs mark as not possible (e.g. Shopee buyer chat).

## Facebook Services Registry

`services/facebook/registry.py` holds one `FacebookService` per Facebook product, each with a `ServiceSpec`
(permissions, webhook fields, plan feature, requirement). It provides the per-shop **capability manifest**
(`GET /v1/shop/shops/{id}/facebook/capabilities`), webhook dispatch by Meta field, and the list of fields a Page
is subscribed to.

| Service | Status | Webhook fields |
|---|---|---|
| `messenger`, `feed` (comment→DM), `pages` (posts), `ads` | available | `messages`, `messaging_postbacks`, `feed` |
| `insights`, `lead_ads`, `capi`, `catalog`, `reels`, `reviews` | **planned** (manifest only, inert) | `leadgen`, `ratings` acknowledged and ignored |

To ship a planned capability: add `services/facebook/<name>.py` with a `FacebookService` subclass, set
`status=AVAILABLE`, register it in `services/facebook/__init__.py` and delete its `PlannedService` entry in
`planned.py`. Router, webhook, manifest and Page subscription pick it up automatically
(`test_new_service_plugs_in_without_touching_core` proves the contract).

## Orders from Facebook comments

`comment_orders.py`. A comment that orders something ("chốt 2 cái", "lấy 1 size M", or a phone number) is saved in
`shop_comment_orders` before anything is sent. A second comment by the same person on the same post within 24 hours joins
the first. The person gets one private reply per comment, within 7 days, which repeats what was understood and asks for
what is missing. The draft goes into the Messenger conversation, so the normal engine makes the order once they answer.

* Status: `lead` (saved, not messaged), `waiting_customer`, `needs_human`, `converted`. Add-on event: `comment_order`.
* `GET /shops/{id}/comments/orders?status=&page_pk=`; `PATCH /shops/{id}/pages/{page_pk}/comment-settings` with
  `hide_phone_comments` (needs `pages_manage_engagement`) and `order_public_reply`. Both are off by default.
* An owner's keyword rule for comments still answers first; the order is saved and reported all the same.
* `is_live` is true only if the webhook payload says so. Meta documents no such marker for `feed`, so false means unknown.
* Facebook Pages only. Instagram and Threads comments keep the shared comment flow.

## Channels (Facebook · Instagram · Zalo OA · Threads)

Every platform is a `ChannelAdapter` (`channels/base.py`): **verify webhook**, **parse inbound** message/comment into a
neutral `InboundEvent`, **send reply**, **reply to comment / private reply**, **publish**, plus declared
**capabilities** and the platform's hard limits. The engine, quota, handoff, order extraction, guardrails and knowledge
base are channel-agnostic: `ShopConversation.channel` and `ShopOrder.source` carry the channel (`messenger`,
`instagram`, `zalo`; API responses add a normalized `platform`/`channel` of `facebook|instagram|zalo|threads`).
Comments of non-Facebook channels are stored with a namespaced id (`ig:…`, `threads:…`), conversation message ids with
`ig:` / `zalo:` — so no existing table was altered (only new tables: `shop_channel_accounts`,
`shop_channel_oauth_states`, `shop_channel_posts`).

| Channel | Connect | Inbound | Reply | Publish |
|---|---|---|---|---|
| Facebook | Page token (existing) | Messenger + feed comments | 24h window, private reply | posts, schedule |
| Instagram | linked Page → «Kết nối Instagram» | DMs + comments | 24h (+7d HUMAN_AGENT for humans), private + public comment reply | image, Reels |
| Zalo OA | OAuth v4 + PKCE | user messages | free 48h, paid up to 7d (flag), ZNS add-on (flag) | – |
| Threads | OAuth (long-lived token) | replies (webhook or polling) | public reply (no DMs exist) | text/image/video |

API (all under `/v1/shop`; per-shop routes need the owner API key):

* `GET /channels` — public capability catalogue (what iOS renders); `GET /shops/{id}/channels` — same + status per channel
* `GET|POST /channels/{facebook|instagram|zalo|threads}/webhook` — verified webhooks (Facebook keeps `/facebook/webhook`)
* `POST /shops/{id}/channels/instagram/connect`; `POST /shops/{id}/channels/{zalo|threads}/oauth/connect-url`;
  `GET /channels/{zalo|threads}/oauth/callback`; `DELETE /shops/{id}/channels/{key}?account_pk=`
  (one account, or all of them without `account_pk`). A shop can connect up to 50 accounts per channel
* `POST /shops/{id}/channels/{key}/publish`, `GET /shops/{id}/channels/posts`, `POST …/posts/{id}/refresh` (Reels/Threads processing)
* `POST /shops/{id}/channels/threads/sync` (poll replies), `GET …/threads/insights`, `PUT …/zalo/zns`
* `GET /shops/{id}/conversations?channel=`, `/orders?channel=`, `/comments?channel=`
* `POST /shops/{id}/channels/{key}/simulate` — **mock mode only**, feeds a documented-shape fixture through the real pipeline
* `POST /admin/channels/refresh-tokens` (`X-Admin-Token`) — rotate expiring Zalo/Threads tokens; call from cron every ~6 h

Adding a channel = one module implementing `ChannelAdapter` + `register()` + a name in `registry._ADAPTER_MODULES`.

### What each channel needs from the owner (live setup)

**Facebook** — unchanged (see the Huyền Cơ steps below).

**Instagram** (Facebook Login, Page-linked)
1. Instagram **Business/Creator** account, linked to the shop's Facebook Page; allow message access in Instagram settings.
2. Same Meta app as Facebook: add *Instagram → API setup with Facebook login* and *Webhooks → Instagram* with callback
   `https://api.narna.org/v1/shop/channels/instagram/webhook`, verify token `NANA_IG_VERIFY_TOKEN` (or the Facebook one);
   subscribe `messages`, `messaging_postbacks`, `comments`.
3. Page token must carry: `instagram_basic`, `instagram_manage_messages`, `instagram_manage_comments`,
   `instagram_content_publish`, `pages_show_list`, `pages_read_engagement`, `pages_manage_metadata`.
4. **App Review + Advanced Access** for those permissions and **Business Verification** (needed for any Instagram account you
   do not own/manage; comment webhooks always need Advanced Access; account must be public).
5. Optional **Human Agent** feature (App Review) → set `NANA_HUMAN_AGENT_ENABLED=1`; lets humans answer 24h–7d.
6. Complete Page Publishing Authorization if the Page requires it (needed to publish).
7. In Nana: connect the Page first, then «Kênh bán hàng → Instagram → Kết nối Instagram».

**Zalo OA**
1. Zalo for Developers: create an app, activate it, register *Official Account API*; OA must be verified for some features.
2. Callback URL (OAuth) `https://api.narna.org/v1/shop/channels/zalo/oauth/callback`; Webhook URL
   `https://api.narna.org/v1/shop/channels/zalo/webhook`; verify the webhook domain in the dashboard; tick message + follow events.
3. Server secrets: `NANA_ZALO_APP_ID`, `NANA_ZALO_APP_SECRET`, **`NANA_ZALO_OA_SECRET_KEY`** (Webhook page).
4. Permissions to grant: send messages/notifications via OA, manage user messages, manage user info, receive message and user events.
5. The OA admin clicks «Kết nối Zalo OA» in Nana and authorizes. Schedule the token job (`/admin/channels/refresh-tokens`).
6. ZNS (optional, paid by Zalo per message): register + get a template approved (Zalo gives `template_id`), set
   `NANA_ZALO_ZNS_ENABLED=1`, a shop that has topped up, test in `development` mode, then `NANA_ZALO_ZNS_MODE=production`.
7. Only the official OA API is used. There is **no** personal-Zalo automation.

**Threads**
1. Meta app with the *Access the Threads API* use case; redirect URI
   `https://api.narna.org/v1/shop/channels/threads/oauth/callback`; Threads App ID/secret.
2. Scopes: `threads_basic`, `threads_content_publish`, `threads_read_replies`, `threads_manage_replies`, `threads_manage_insights`.
3. Until App Review passes, only Threads **testers** can connect. Webhooks (`replies`) need Advanced Access + Business Verification;
   until then use «Đồng bộ bình luận» (polling). Webhook URL `https://api.narna.org/v1/shop/channels/threads/webhook`.
4. Threads has no DMs: nothing appears in the inbox; replies live in the comments list and are answered publicly.

## Business profile per Page

Each connected Page answers from its own profile (`shop_page_profiles`, code in `page_profiles.py`):

1. the Page's profile, once the owner confirmed it;
2. else the shop's profile, unless the shop is a demo (`shops.is_demo`) or its profile is empty;
3. else only the Page's name: Nana asks for details and calls a person.

Connecting a Page writes a draft from its introduction, posts and website. The owner checks it under
**Dạy Nana → Kiến thức Shop** and confirms; a draft is never used before that. Channels without a Page (Zalo,
Threads, TikTok Shop) use the shop's profile. A price or stock change on the shop reaches Pages that sell the same
item, unless the Page has set its own value.

```bash
python -m app.shop.page_profiles status                              # what every Page answers from
python -m app.shop.page_profiles copy-from-shop --page-id <page id>     # its own copy of the shop's profile
python -m app.shop.page_profiles mark-demo --shop-id <id> [--off]
python -m app.shop.page_profiles restore-demo --shop-id <id> --file demo.json
```

A reply to a comment tries the private message first (`POST /{page-id}/messages` with `recipient.comment_id`) and
mentions an inbox only when it was delivered. Failures keep Graph's code and subcode in `shop_comments.note`.

## Keyword replies, buttons and the Messenger menu (`care/`)

* Keyword rules (`shop_care_rules`) match without accents or case and run before any model call. Order: complaint /
  handoff rule / "gặp nhân viên" → keyword rule → redirect rules, FAQ, AI. A handoff always wins over a keyword.
* **Quota:** a keyword reply (message or comment), a tapped button and the Get Started reply are the owner's words, not
  AI replies. They use no AI message and still go out when the quota is used up.
* Buttons (`care/buttons.py`): up to 13 quick replies, or up to 3 template buttons (the only kind that opens a URL),
  titles up to 20 characters. A button leads to another rule, a URL or staff. An unknown payload, or one whose rule was
  deleted or switched off, is read as a normal message with the button's title. Channels other than Messenger get text.
* Amounts in a rule that no product has are flagged in the UI (`unlisted_amounts`); the text is sent as written.
* Greeting, Get Started and menu (`care/messenger_menu.py`, table `shop_messenger_profiles`) are per Page:
  `GET|PUT /shops/{id}/pages/{page_pk}/messenger-profile` only touch NARNA; `POST …/apply` and `POST …/remove` are the only
  calls to Meta's Messenger Profile API. Remove takes off only what NARNA applied. Graph's code and message are stored and shown.

## Safety guarantees (enforced in code, covered by tests)

* Webhook POST requires a valid `X-Hub-Signature-256` (missing → 401, invalid → 403, no app secret configured → 503).
* The bot never quotes a price that is not derivable from the shop's knowledge base (price guard on every reply).
* Missing store info (opening hours, shipping/COD, payment, returns, buy-back, consignment, stock) → `needs_human`,
  bot pauses that conversation and the owner is alerted. Complaints / "gặp nhân viên" do the same.
* Huyền Cơ: chart/Tử Vi/Bát Tự questions are redirected to https://huyenco.net **before** any model call; any free-form model
  answer on a service page is replaced by the redirect. Pricing, refund, custom consultation and account/payment issues → human.
* Ads: every campaign/ad set/ad is created `PAUSED`; non-PAUSED status is rejected at the Graph layer, a daily budget cap
  applies (`NANA_ADS_MAX_DAILY_BUDGET`), and **no endpoint exists that activates ads**.
* Page / ad / Telegram / Instagram / Zalo / Threads tokens are encrypted at rest (`NANA_SHOP_SECRET_KEY`) and never returned by the API.
* Every channel webhook is authenticated: Meta channels with `X-Hub-Signature-256`; Zalo with `X-ZEvent-Signature`
  (`sha256(app_id + raw body + timestamp + OA secret)`). Unknown signature → 401/403, missing server secret → 503.
* The bot never uses Instagram's `HUMAN_AGENT` tag (humans only) and never sends outside a channel's window.
* Zalo: refresh tokens are single use and rotated atomically; OAuth `state` is single use and expires in 10 minutes.
* ZNS is off by default, plan-gated, and defaults to Zalo's `development` mode (admins only) until switched to production.

## Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `NANA_SHOP_MODE` | – | `mock` (default) or `live` |
| `NANA_SHOP_SECRET_KEY` | live | Encrypts stored tokens (`openssl rand -base64 32`) |
| `NANA_FB_APP_ID` | for Facebook Login | Meta app id for Facebook Login (`/dialog/oauth`) |
| `NANA_FB_APP_SECRET` | live | Meta app secret — webhook signatures + data-deletion callback |
| `NANA_FB_VERIFY_TOKEN` | live | Webhook verification token (any random string) |
| `NANA_FB_GRAPH_VERSION` | – | default `v21.0` |
| `NANA_SHOP_ADMIN_TOKEN` | – | Enables manual invoice confirmation (`X-Admin-Token`) |
| `NANA_SHOP_PUBLIC_URL` | – | default `https://narna.org` (data-deletion status URL; do not use `shop.narna.org` — HTTPS fails there) |
| `NANA_SHOP_HANDOFF_PAUSE_HOURS` | – | auto-resume delay after handoff, default `6` (`0` = until owner resumes) |
| `NANA_SHOP_LLM_PROVIDER` / `NANA_SHOP_LLM_MODEL` | – | `gemini` (default, `gemini-3.5-flash-lite`), `openai`/`deepseek` or `openrouter` |
| `NANA_SHOP_LLM_MODEL_HARD` | – | larger model of the same provider for orders, comparisons, long or multi-part questions; the normal model is its backup. Empty = one model for all. With `UAP_ROUTER_PROVIDER`, set `UAP_ROUTER_MODEL_CHEAP` and `UAP_ROUTER_MODEL_REASON` instead |
| `NANA_ANTHROPIC_API_KEY` | – | Claude for hard questions beside any everyday provider: set this and `NANA_SHOP_LLM_MODEL_HARD=claude-haiku-5-5`. The key alone turns nothing on. Try it first with `python -m app.shop.llm.check` |
| `NANA_GEMINI_API_KEY` / `NANA_OPENAI_API_KEY` / `NANA_OPENAI_BASE_URL` | live | LLM credentials (no key → rule-based fallback) |
| `NANA_OPENROUTER_API_KEY` / `NANA_OPENROUTER_MODEL` | live | Optional fallback: used when the primary provider raises (quota, outage) or returns unusable output. Default model `openrouter/free` |
| `NANA_ADS_MAX_DAILY_BUDGET` | – | cap per draft ad set, default `1000000` |
| `NANA_SHOP_API_URL` | live | public API base used for webhook/OAuth URLs shown in the UI, default `https://api.narna.org` |
| `NANA_IG_GRAPH_VERSION` | – | Graph version for Instagram calls, default `v27.0` |
| `NANA_IG_APP_SECRET` / `NANA_IG_VERIFY_TOKEN` | – | only if Instagram uses a different secret/verify token than `NANA_FB_APP_SECRET` / `NANA_FB_VERIFY_TOKEN` |
| `NANA_HUMAN_AGENT_ENABLED` | – | `1` once Meta approved Human Agent: owner replies 24h–7d on Instagram use the `HUMAN_AGENT` tag |
| `NANA_CHANNEL_POSTS_PER_DAY_CAP` | – | local cap of API posts per account per 24h, default `25` (platform limits: IG 100, Threads 250) |
| `NANA_ZALO_APP_ID` / `NANA_ZALO_APP_SECRET` | live (Zalo) | Zalo app id and secret (OAuth token exchange/refresh) |
| `NANA_ZALO_OA_SECRET_KEY` | live (Zalo) | OA Secret Key that signs webhook events |
| `NANA_ZALO_REDIRECT_URI` | – | OAuth callback, default `{NANA_SHOP_API_URL}/v1/shop/channels/zalo/oauth/callback` |
| `NANA_ZALO_PAID_CS_ENABLED` | – | `1` allows owner replies 48h–7d after the customer's last Zalo interaction (Zalo bills them) |
| `NANA_ZALO_ZNS_ENABLED` / `NANA_ZALO_ZNS_MODE` | – | ZNS order notifications (paid): flag, and `development` (default) / `production` |
| `NANA_THREADS_APP_ID` / `NANA_THREADS_APP_SECRET` | live (Threads) | Threads app id/secret (token exchange + webhook signature) |
| `NANA_THREADS_VERIFY_TOKEN` | live (Threads) | Threads webhook verify token |
| `NANA_THREADS_REDIRECT_URI` | – | OAuth callback, default `{NANA_SHOP_API_URL}/v1/shop/channels/threads/oauth/callback` |
| `NANA_VIETQR_BANK_ID` / `NANA_VIETQR_ACCOUNT_NO` / `NANA_VIETQR_ACCOUNT_NAME` | billing | receiving bank account for VietQR |
| `NANA_TOPUP_ENABLED` | billing | `1` lets shops create top-ups. Leave it empty when Casso / SePay is not reporting transfers: the web then says top-ups are paused, and transfers already on the way are still added |
| `NANA_SEPAY_API_KEY` | billing | SePay webhook `Authorization: Apikey …` |
| `NANA_CASSO_SECURE_TOKEN` | billing | Casso webhook `secure-token` |
| `UAP_CLOUD_CORS_ORIGIN` | web | now comma-separated: `https://narna.org,https://shop.narna.org` |

## Webhook URLs

* Meta → Webhooks (Page): `https://api.narna.org/v1/shop/facebook/webhook`, verify token = `NANA_FB_VERIFY_TOKEN`,
  fields `messages`, `messaging_postbacks`, `feed`
* Meta → Data deletion request callback: `https://api.narna.org/v1/shop/data-deletion`
  (instructions URL: `https://narna.org/data-deletion`, privacy URL: `https://narna.org/privacy`)
* Instagram / Zalo / Threads: `https://api.narna.org/v1/shop/channels/{instagram|zalo|threads}/webhook` (details above)
* SePay: `https://api.narna.org/v1/shop/billing/webhooks/sepay` · Casso: `.../billing/webhooks/casso`

## Connecting the Huyền Cơ Page (primary pilot) — after Ed approves go-live

1. **Meta app.** developers.facebook.com → create a *Business* app → add **Messenger** and **Webhooks**. Copy the *App secret*.
2. **Server secrets.** Put `NANA_FB_APP_SECRET`, `NANA_FB_VERIFY_TOKEN`, `NANA_SHOP_SECRET_KEY`, `NANA_SHOP_ADMIN_TOKEN`, an LLM key,
   VietQR/SePay settings in the VPS `.env`; set `NANA_SHOP_MODE=live`; extend `UAP_CLOUD_CORS_ORIGIN`; redeploy.
3. **DNS/TLS.** `shop.narna.org` A → VPS; add a host-nginx server block that serves the frontend container (same as `narna.org`).
4. **Webhook.** Meta app → Webhooks → *Page* → callback URL + verify token above; subscribe `messages`, `messaging_postbacks`, `feed`.
5. **Page token.** Messenger → Settings → *Add or remove Pages* → Huyền Cơ (`1524703890722861`, you need a Page role) → *Generate token*.
   Needed permissions: `pages_messaging`, `pages_manage_metadata`, `pages_show_list`, `pages_read_engagement`,
   `pages_manage_engagement`, `pages_manage_posts`.
6. **Seed + connect.** Log in at `shop.narna.org/shop` with your API key; the onboarding screen preselects **Huyền Cơ**
   (or operator: `python -m app.shop.seed --preset huyenco --org-email <email>`). Open *Page & Nội dung*, the Page ID is prefilled —
   paste the token and press *Kết nối Page* (Nana verifies it with Graph and subscribes the webhook fields).
7. **Smoke test.** Message the Page from a role account (admin/tester) and check *Page & Nội dung → Hộp thư*; try the *Thử bot*
   playground in *Kiến thức Shop*. Then test with a **non-role** account — if it never reaches the webhook, the app still needs
   Advanced Access (App Review) for `pages_messaging`.
8. **Optional alerts.** Create a Telegram bot with @BotFather, then *Tiện ích mở rộng → Telegram* (bot token + chat id → *Gửi thử*).
9. **Billing.** Every shop gets 300 free AI messages a month, then spends a prepaid balance at 100đ each (*Bán hàng › Nạp tin nhắn*, from 50.000đ, no expiry; the first top-up opens every feature). Pro and Pro+ are no longer sold; shops that hold one keep it until it ends. One account can hold up to 20 shops (switcher at the top of *Bán hàng*): products, customers and channels are separate, the free messages and the balance are shared. Pilot shops are seeded on Pro (no expiry).

BEBE STORE (secondary demo, Page `100069381623482`) follows the same steps with `--preset bebe`; the owner still has to fill in
opening hours, shipping/COD, payment, returns, buy-back and consignment rules in *Kiến thức Shop* — until then the bot hands those
questions to a human.

## iPhone app (Nana AI, `org.narna.mobile`)

The existing Nana AI screens (Bots, Inbox, Routines, Voice, Settings, chat) are unchanged. The Shop area is **added**:
a prominent *Nana Shop* card on the Bots home list and on the welcome screen opens it full screen (it also works for owners
who never pair a Desktop).

| Shop screen | File (`apps/mobile-ios/NARNA/NARNA/Views/Shop/`) |
|---|---|
| Sign-in (tạo tài khoản, mật khẩu, thành viên, hoặc API key `uap_live_` / `nana_m_`) and shop onboarding | `ShopRootView.swift` |
| Tabs: Trang chủ, Agent, Công việc, Thêm. Các trang web còn lại nằm trong Thêm, theo đúng vai trò | `ShopMainView.swift` |
| Trang chủ agent, Agent của tôi, Mẫu agent, Công việc, Điều phối, chi tiết agent | `ShopAgentViews.swift` |
| Kỹ năng, luồng việc, duyệt, tồn kho, khách hàng và các trang workspace còn lại | `ShopModuleViews.swift` |
| Trợ lý Nana (owner chat) | `ShopAssistantView.swift` |
| Không gian kinh doanh (quota, orders, handoffs, Page/Ads status, services) | `ShopOverviewView.swift` |
| Hộp thư & bình luận (threads, takeover toggle, manual reply) | `ShopInboxView.swift` |
| Đơn hàng (list + status) | `ShopOrdersView.swift` |
| Page & bài đăng (connect, drafts, publish, schedule) | `ShopContentView.swift` |
| Quảng cáo FB (read-only summary, PAUSED drafts only) | `ShopAdsView.swift` |
| Kiến thức Shop | `ShopKnowledgeView.swift` |
| Tiện ích (Telegram) | `ShopAddonsView.swift` |
| Gói dịch vụ (VietQR + payment polling) | `ShopBillingView.swift` |

Auth reuses the existing cloud credentials: `POST /v1/auth/signup`, `POST /v1/auth/login`, member login `POST /v1/shop/member-login`, or a pasted `uap_live_…` / `nana_m_…` key. The key is stored in the iOS Keychain
and sent as `Authorization: Bearer`. The Shop talks to `https://api.narna.org` (override with the `shop_api_base_url` default);
the older Desktop pairing URL used by the bot features is untouched. No backend change was needed.

`apps/mobile-ios/NARNA/NARNA/ShopCore/` is Foundation-only (models, API client, session, view models) and is compiled both into the
app and into a SwiftPM package (`apps/mobile-ios/NARNA/Package.swift`) so it can be unit-tested without a simulator:

```bash
cd apps/mobile-ios/NARNA && swift test      # 86 tests (Linux or macOS)
```

The JSON fixtures those tests decode are generated from the **real backend** by
`web/backend/tests/test_shop_mobile_contract.py` (regenerate with `UPDATE_SHOP_FIXTURES=1`), so a backend response change fails
CI until the Swift models follow. The `iOS CI` workflow also builds the full app for the iOS Simulator on macOS.

App Store note: the *Gói dịch vụ* screen sells a subscription with VietQR bank transfer. Apple may require In-App Purchase for
digital subscriptions (guideline 3.1.1); `ShopFeatureFlags.vietQRUpgradeEnabled = false` hides the in-app upgrade buttons for a
store build while keeping the web upgrade available.

## Tests

```bash
pip install -e ".[dev,cloud]" -r web/backend/requirements.txt pytest
cd web/backend && python -m pytest tests -q      # mock mode, no network (Facebook + Instagram + Zalo + Threads)
cd web/frontend && npm ci && npm test && npm run build        # nav tests, then tsc -b + vite build
```
