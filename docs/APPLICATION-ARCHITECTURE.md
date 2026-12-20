# NARNA application architecture

**Status:** Audit + first application shell (non-destructive)  
**Audience:** product, engineering  
**Scope:** the seller workspace at `/shop` (`shop.narna.org`). The Desktop agent bot, governance consoles, and public marketing site stay on their existing surfaces.

NARNA already contains a working shop operations product. This document records what is actually in the repository, how that maps to an application-first workspace, and what the first shell change does.

## 1. Existing architecture audit

### 1.1 Repository shape

| Surface | Path | Role today |
|---|---|---|
| Seller web app | `web/frontend` (Vite + React 18 + React Router) | Public site, governance consoles, and `/shop` |
| Cloud API | `web/backend` (FastAPI + SQLAlchemy) | Multi-tenant API, including `/v1/shop` |
| Agent runtime | `src/uap`, `src/narna` | Desktop bot, ADQA, tools, gateways |
| Mobile | `apps/mobile-ios`, `apps/mobile-android` | Companion apps; iOS also has a Nana Shop area |
| Desktop UI | `src/uap/desktop_static` | Local bot window |

The seller product is **Nana Shop**, not the Desktop chat bot. Canonical shop runbook: [`SHOP-ASSISTANT.md`](./SHOP-ASSISTANT.md). CRM contract: [`CRM-DASHBOARD.md`](./CRM-DASHBOARD.md).

### 1.2 Frontend architecture

- One SPA. `web/frontend/src/App.tsx` hides the marketing nav on `/shop` and on the `shop.` host.
- Shop UI lives in `web/frontend/src/pages/shop/`. There is no separate component library; `ui.tsx` provides `Card`, `Badge`, `Notice`, `Field`, `useAsync`.
- Auth is an API key in `localStorage` (`uap_api_key`), obtained by signup, password login, magic link, or pasted key.
- Workspace selection is a shop id in `localStorage` (`nana_shop_id`).
- Before this change, `/shop` was a flat tab list driven by `?tab=`, and the default tab was `assistant` (owner chat).
- The shop UI is Vietnamese-first. There were no frontend unit tests; CI only ran `tsc` + `vite build`.

Existing shop screens (all still used):

| Tab | Component | What it does |
|---|---|---|
| `assistant` | `AssistantTab` | Owner chat against `/assistant/chat` |
| `skills` | `SkillsTab` | Sales/care skills, templates, trial run |
| `overview` | `OverviewTab` | Quota, today's orders, handoffs, Facebook capability manifest |
| `business` | `DashboardTab` | CRM dashboard: revenue, conversion, channels |
| `customers` | `CustomersTab` | CRM profiles, segments, notes, reminders |
| `channels` | `ChannelsTab` | Social + marketplace connections |
| `content` | `ContentTab` | Page connect, inbox, comments, posts |
| `orders` | `OrdersTab` | Orders, status, CSV |
| `shipping` | `ShippingTab` | GHN/GHTK connections and waybills |
| `ads` | `AdsTab` | Facebook ads summary and PAUSED drafts |
| `knowledge` | `KnowledgeTab` | Products, policies, FAQ, bot playground |
| `addons` | `AddonsTab` | Registered add-ons (Telegram live) |
| `billing` | `BillingTab` | Plans and VietQR invoices |

### 1.3 APIs

Shop routes mount from `install_shop` under `/v1/shop`. Major groups:

- Shops, overview, knowledge, pages, posts, comments, conversations, orders, ads, addons, assistant, billing
- Channels: Facebook, Instagram, Zalo OA, Threads (`channels/router.py`)
- Marketplaces: Shopee, Lazada (`channels/marketplace/`)
- TikTok Shop (`channels/tiktok_shop/`) — product/order sync exists on that connector
- CRM + dashboard (`crm/router.py`)
- Shipping (`shipping/router.py`)
- Skills (`skills/router.py`)

No new API was added for the shell. Pages that needed data call these existing routes.

### 1.4 Database models

Shop tables are prefixed and additive. There is no workspace-member, project, task, SKU, or visual-workflow table.

| Area | Models |
|---|---|
| Tenant | `organizations`, `api_keys` — one owner org, `seat_count` unused by the shop UI |
| Shop core | `shops`, `shop_pages`, `shop_knowledge`, `shop_conversations`, `shop_messages`, `shop_orders`, `shop_usage_monthly` |
| Content / ads | `shop_posts`, `shop_comments`, `shop_ad_accounts`, `shop_ad_drafts`, `shop_channel_posts` |
| Channels | `shop_channel_accounts`, `shop_channel_oauth_states`, marketplace `shop_mp_*`, TikTok connection tables |
| CRM | `shop_crm_customers`, `shop_crm_identities`, `shop_crm_notes`, `shop_crm_reminders`, `shop_crm_order_ext` |
| Ops | `shop_shipping_*`, `shop_skill_settings`, `shop_addons`, `shop_invoices`, `shop_owner_chat` |

Products are a JSON list inside `shop_knowledge.data_json` (`name`, `price`, `stock`, aliases, combos). Marketplace product sync writes into that knowledge list; it is not a separate catalog.

### 1.5 Chat-centric UX

These surfaces treat chat as the product, not a supporting tool:

- Web `/shop` opened on **Trợ lý Nana**.
- iOS Shop tabs start with **Trợ lý Nana** (`ShopMainView`).
- Product copy and store screenshots (`apps/store-assets/screenshots/04-chat.png`) lead with chat.
- The public README still describes NARNA as a Desktop agent bot with phone chat remote.

The shop already has dashboards, inbox, orders, and CRM. The gap was navigation and default landing, not missing commerce logic.

### 1.6 What must be preserved

- `/v1/shop` contracts, including the iOS fixture suite (`test_shop_mobile_contract.py`)
- Channel adapters, webhook verification, mock/live mode
- ADQA / governance runtime outside the shop
- Existing `?tab=` deep links used by docs and in-app `goto()` calls
- Facebook services registry: planned capabilities stay inert until implemented

## 2. Module map

| Required module | Status | Existing implementation | Gap |
|---|---|---|---|
| Overview | Present | `OverviewTab`, `GET /shops/{id}` | Activity feed is counts, not a full event log |
| Business | Partial | CRM reminders, customers, orders | No projects, internal tasks, team, or ops documents |
| Social & Content | Present | Content, channels, ads, posts schedule | No dedicated calendar view |
| Commerce | Partial | Orders, shipping, CRM customers, knowledge products | No SKU table, inventory ledger, or fulfillment board beyond shipping |
| AI Workforce | Partial | Two built-in agents (sales, care) and skills | No user-created agents or execution monitor in the shop |
| Automations | Partial | Skill triggers on inbound messages | No visual workflow builder, arbitrary schedules, or condition graph |
| Analytics | Partial | CRM dashboard, ads summary, quota | No separate financial ledger |
| Knowledge & Memory | Partial | Shop knowledge + playground | Decision history lives in the governance console, not the shop |
| Integrations | Present | Channels, marketplaces, shipping, addons | Health is per-connection status, not a single health board |
| Settings | Partial | Billing, shop switcher, sign-out | No members, roles, or shop security policy UI |

## 3. Application navigation

Default landing is **Tổng quan** (`?tab=` omitted or `overview`). Chat remains available:

- Header **Trợ lý** opens a dock on top of the current page
- `?tab=assistant` still opens the full assistant page

Primary modules and pages:

| Module | Pages (`tab`) |
|---|---|
| Tổng quan | `overview` |
| Kinh doanh | `ops` |
| Mạng xã hội | `social`, `inbox`, `comments`, `ads` |
| Thương mại | `orders`, `products`, `customers`, `shipping` |
| Đội ngũ AI | `skills` |
| Tự động hóa | `automations` |
| Phân tích | `business` (legacy id kept) |
| Kiến thức | `knowledge` |
| Tích hợp | `channels`, `addons` |
| Cài đặt | `billing` |

Aliases: `analytics`→`business`, `workforce`→`skills`, `integrations`→`channels`, `settings`→`billing`, `commerce`→`orders`.  
`content` still opens the combined Page & Nội dung screen.

## 4. Page and component map

| Page | Reuses | New UI |
|---|---|---|
| Overview | `OverviewTab` | Shell header alerts |
| Business ops | `GET/PATCH` CRM reminders | `BusinessOpsPage` |
| Social content / inbox / comments | `ContentTab` with a `section` prop | Page header actions |
| Ads, orders, customers, shipping, skills, knowledge, channels, addons | Existing tabs | None |
| Products | `GET /knowledge` | `ProductsPage` (read-only list; edit stays in Knowledge) |
| Automations | `GET/PUT` skills | `AutomationsPage` |
| Analytics | `DashboardTab` | None |
| Settings | `BillingTab` + overview | `SettingsPage` workspace facts |
| Assistant | `AssistantTab` | Dock in the shell |

Shared chrome: `ShopApp` + `nav.ts` + existing `shop.css` tokens.

## 5. Implementation plan

1. **Done in this change:** audit, shell, default dashboard, grouped nav, assistant dock, dedicated pages that reuse live APIs, legacy tab compatibility, tests, docs.
2. **Next, still without new platforms claims:** split remaining combined screens only where the existing components already support it; add a post calendar from stored `scheduled_at`; show marketplace connection health on Integrations.
3. **Requires new models, after product confirmation:** projects/tasks/team, SKU + inventory ledger, user-created agents, visual automations, member permissions.
4. **Mobile:** iOS Shop still opens on the assistant tab. Align that after the web shell is accepted. Do not change the mobile JSON contract until then.
5. **Do not:** rewrite the backend, duplicate shop tables, or mark planned Facebook services as available.

## 6. How to verify

```bash
cd web/backend && python -m pytest tests/test_shop_application_shell.py tests/test_shop_crm_api.py tests/test_shop_skills.py -q
cd web/frontend && npm test && npm run build
```

Manual: sign in at `/shop`, confirm the dashboard opens first, open each module, open the assistant dock, and open an old link such as `/shop?tab=orders` and `/shop?tab=content`.
