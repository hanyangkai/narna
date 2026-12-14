# Nana Shop Assistant (Facebook) — runbook

Multi-tenant Facebook shop assistant that lives inside the existing NARNA cloud API (`/v1/shop/...`)
and web app (`/shop`, ready for `shop.narna.org`). It does **not** touch the legacy
`/v1/agent/facebook/webhook`.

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
  billing.py           plans, VietQR invoices, SePay + Casso webhooks (idempotent)
  owner_assistant.py   "Trợ lý Nana" owner chat commands
  deletion.py          Meta data-deletion callback + customer erasure
  services/facebook/   Facebook Services Registry (see below)
  addons/              add-on registry (Telegram live; Zalo OA / Webhook-Sheets config slots)
  llm/                 provider adapter (mock rule-based, Gemini, OpenAI-compatible)
  presets/             Huyền Cơ (primary pilot) + BEBE STORE (secondary demo)
  seed.py              idempotent seeding CLI
web/frontend/src/pages/shop/   Vietnamese-first workspace UI (/shop)
web/frontend/src/pages/DataDeletion.tsx   /data-deletion legal page
web/backend/tests/             pytest suite (mock mode)
```

## Marketing page (`/facebook-shop`, `/en/facebook-shop`)

Public bilingual landing page for shop owners: `web/frontend/src/pages/facebookShop/` (`content.ts` = copy, `seo.ts` = head tags).
Vietnamese is the default (`/facebook-shop`, `?lang=en` redirects), English lives at `/en/facebook-shop`. `vite build` also emits
static `facebook-shop/index.html` and `en/facebook-shop/index.html` with per-language title/OG/hreflang tags (nginx serves them).

**Content rule:** only list features whose registry status is `available` (plus the Telegram add-on). When a planned service ships
(or plan limits in `plans.py` change), update `content.ts`; never announce a service before it is live.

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

## Safety guarantees (enforced in code, covered by tests)

* Webhook POST requires a valid `X-Hub-Signature-256` (missing → 401, invalid → 403, no app secret configured → 503).
* The bot never quotes a price that is not derivable from the shop's knowledge base (price guard on every reply).
* Missing store info (opening hours, shipping/COD, payment, returns, buy-back, consignment, stock) → `needs_human`,
  bot pauses that conversation and the owner is alerted. Complaints / "gặp nhân viên" do the same.
* Huyền Cơ: chart/Tử Vi/Bát Tự questions are redirected to https://huyenco.net **before** any model call; any free-form model
  answer on a service page is replaced by the redirect. Pricing, refund, custom consultation and account/payment issues → human.
* Ads: every campaign/ad set/ad is created `PAUSED`; non-PAUSED status is rejected at the Graph layer, a daily budget cap
  applies (`NANA_ADS_MAX_DAILY_BUDGET`), and **no endpoint exists that activates ads**.
* Page / ad / Telegram tokens are encrypted at rest (`NANA_SHOP_SECRET_KEY`) and never returned by the API.

## Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `NANA_SHOP_MODE` | – | `mock` (default) or `live` |
| `NANA_SHOP_SECRET_KEY` | live | Encrypts stored tokens (`openssl rand -base64 32`) |
| `NANA_FB_APP_SECRET` | live | Meta app secret — webhook signatures + data-deletion callback |
| `NANA_FB_VERIFY_TOKEN` | live | Webhook verification token (any random string) |
| `NANA_FB_GRAPH_VERSION` | – | default `v21.0` |
| `NANA_SHOP_ADMIN_TOKEN` | – | Enables manual invoice confirmation (`X-Admin-Token`) |
| `NANA_SHOP_PUBLIC_URL` | – | default `https://shop.narna.org` (data-deletion status URL) |
| `NANA_SHOP_HANDOFF_PAUSE_HOURS` | – | auto-resume delay after handoff, default `6` (`0` = until owner resumes) |
| `NANA_SHOP_LLM_PROVIDER` / `NANA_SHOP_LLM_MODEL` | – | `gemini` (default, `gemini-2.5-flash-lite`) or `openai`/`deepseek` |
| `NANA_GEMINI_API_KEY` / `NANA_OPENAI_API_KEY` / `NANA_OPENAI_BASE_URL` | live | LLM credentials (no key → rule-based fallback) |
| `NANA_ADS_MAX_DAILY_BUDGET` | – | cap per draft ad set, default `1000000` |
| `NANA_VIETQR_BANK_ID` / `NANA_VIETQR_ACCOUNT_NO` / `NANA_VIETQR_ACCOUNT_NAME` | billing | receiving bank account for VietQR |
| `NANA_SEPAY_API_KEY` | billing | SePay webhook `Authorization: Apikey …` |
| `NANA_CASSO_SECURE_TOKEN` | billing | Casso webhook `secure-token` |
| `UAP_CLOUD_CORS_ORIGIN` | web | now comma-separated: `https://narna.org,https://shop.narna.org` |

## Webhook URLs

* Meta → Webhooks (Page): `https://api.narna.org/v1/shop/facebook/webhook`, verify token = `NANA_FB_VERIFY_TOKEN`,
  fields `messages`, `messaging_postbacks`, `feed`
* Meta → Data deletion request callback: `https://api.narna.org/v1/shop/data-deletion`
  (instructions URL: `https://narna.org/data-deletion`, privacy URL: `https://narna.org/privacy`)
* SePay: `https://api.narna.org/v1/shop/billing/webhooks/sepay` · Casso: `.../billing/webhooks/casso`

## Connecting the Huyền Cơ Page (primary pilot) — after Ed approves go-live

1. **Meta app.** developers.facebook.com → create a *Business* app → add **Messenger** and **Webhooks**. Copy the *App secret*.
2. **Server secrets.** Put `NANA_FB_APP_SECRET`, `NANA_FB_VERIFY_TOKEN`, `NANA_SHOP_SECRET_KEY`, `NANA_SHOP_ADMIN_TOKEN`, an LLM key,
   VietQR/SePay settings in the VPS `.env`; set `NANA_SHOP_MODE=live`; extend `UAP_CLOUD_CORS_ORIGIN`; redeploy.
3. **DNS/TLS.** `shop.narna.org` A → VPS; add a host-nginx server block that serves the frontend container (same as `narna.org`).
4. **Webhook.** Meta app → Webhooks → *Page* → callback URL + verify token above; subscribe `messages`, `messaging_postbacks`, `feed`.
5. **Page token.** Messenger → Settings → *Add or remove Pages* → Huyền Cơ (`61597278750535`, you need a Page role) → *Generate token*.
   Needed permissions: `pages_messaging`, `pages_manage_metadata`, `pages_show_list`, `pages_read_engagement`,
   `pages_manage_engagement`, `pages_manage_posts`.
6. **Seed + connect.** Log in at `shop.narna.org/shop` with your API key; the onboarding screen preselects **Huyền Cơ**
   (or operator: `python -m app.shop.seed --preset huyenco --org-email <email>`). Open *Page & Nội dung*, the Page ID is prefilled —
   paste the token and press *Kết nối Page* (Nana verifies it with Graph and subscribes the webhook fields).
7. **Smoke test.** Message the Page from a role account (admin/tester) and check *Page & Nội dung → Hộp thư*; try the *Thử bot*
   playground in *Kiến thức Shop*. Then test with a **non-role** account — if it never reaches the webhook, the app still needs
   Advanced Access (App Review) for `pages_messaging`.
8. **Optional alerts.** Create a Telegram bot with @BotFather, then *Tiện ích mở rộng → Telegram* (bot token + chat id → *Gửi thử*).
9. **Billing.** Plans are in *Gói dịch vụ*; pilot shops are seeded on Pro (no expiry).

BEBE STORE (secondary demo, Page `100069381623482`) follows the same steps with `--preset bebe`; the owner still has to fill in
opening hours, shipping/COD, payment, returns, buy-back and consignment rules in *Kiến thức Shop* — until then the bot hands those
questions to a human.

## iPhone app (Nana AI, `org.narna.mobile`)

The existing Nana AI screens (Bots, Inbox, Routines, Voice, Settings, chat) are unchanged. The Shop area is **added**:
a prominent *Nana Shop* card on the Bots home list and on the welcome screen opens it full screen (it also works for owners
who never pair a Desktop).

| Shop screen | File (`apps/mobile-ios/NARNA/NARNA/Views/Shop/`) |
|---|---|
| Sign-in (create account / paste API key) and shop onboarding (Huyền Cơ preselected) | `ShopRootView.swift` |
| Tabs: Trợ lý, Tổng quan, Inbox, Đơn hàng, Thêm | `ShopMainView.swift` |
| Trợ lý Nana (owner chat) | `ShopAssistantView.swift` |
| Tổng quan (quota, orders, handoffs, Page/Ads status, services) | `ShopOverviewView.swift` |
| Inbox & bình luận (threads, takeover toggle, manual reply) | `ShopInboxView.swift` |
| Đơn hàng (list + status) | `ShopOrdersView.swift` |
| Page & bài đăng (connect, drafts, publish, schedule) | `ShopContentView.swift` |
| Quảng cáo FB (read-only summary, PAUSED drafts only) | `ShopAdsView.swift` |
| Kiến thức Shop | `ShopKnowledgeView.swift` |
| Tiện ích (Telegram) | `ShopAddonsView.swift` |
| Gói dịch vụ (VietQR + payment polling) | `ShopBillingView.swift` |

Auth reuses the existing cloud API key (`POST /v1/auth/signup`, or paste a `uap_live_…` key); it is stored in the iOS Keychain
and sent as `Authorization: Bearer`. The Shop talks to `https://api.narna.org` (override with the `shop_api_base_url` default);
the older Desktop pairing URL used by the bot features is untouched. No backend change was needed.

`apps/mobile-ios/NARNA/NARNA/ShopCore/` is Foundation-only (models, API client, session, view models) and is compiled both into the
app and into a SwiftPM package (`apps/mobile-ios/NARNA/Package.swift`) so it can be unit-tested without a simulator:

```bash
cd apps/mobile-ios/NARNA && swift test      # 66 tests (Linux or macOS)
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
cd web/backend && python -m pytest tests -q      # mock mode, no network
cd web/frontend && npm ci && npm run build        # tsc -b + vite build
```
