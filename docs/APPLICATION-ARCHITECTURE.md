# NARNA application architecture

**Status:** Application shell and the workspace modules named in the product spec  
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
- Shop UI lives in `web/frontend/src/pages/shop/`. There is no separate component library; `ui.tsx` provides `Card`, `Badge`, `Notice`, `Field`, `useAsync`. Visual tokens, shell, and controls are defined in `shop.css` (Sora, warm canvas, dark module nav).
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

Shop tables are prefixed and additive. Workspace tables added for the application modules: `shop_members`, `shop_tasks`, `shop_automations`, `shop_automation_runs`, `shop_skill_runs`, `shop_product_skus`, `shop_projects`, `shop_documents`, `shop_inventory_moves`, `shop_custom_agents`, `shop_notifications`, `shop_approvals`, `shop_workspace_settings`.

| Area | Models |
|---|---|
| Tenant | `organizations`, `api_keys` — one owner org, `seat_count` unused by the shop UI |
| Shop core | `shops`, `shop_pages`, `shop_knowledge`, `shop_conversations`, `shop_messages`, `shop_orders`, `shop_usage_monthly` |
| Content / ads | `shop_posts`, `shop_comments`, `shop_ad_accounts`, `shop_ad_drafts`, `shop_channel_posts` |
| Channels | `shop_channel_accounts`, `shop_channel_oauth_states`, marketplace `shop_mp_*`, TikTok connection tables |
| CRM | `shop_crm_customers`, `shop_crm_identities`, `shop_crm_notes`, `shop_crm_reminders`, `shop_crm_order_ext` |
| Ops | `shop_shipping_*`, `shop_skill_settings`, `shop_addons`, `shop_invoices`, `shop_owner_chat` |
| Workspace | `shop_members`, `shop_tasks`, `shop_projects`, `shop_documents`, `shop_inventory_moves`, `shop_custom_agents`, `shop_automations`, `shop_notifications`, `shop_approvals`, `shop_product_skus` |

Products are a JSON list inside `shop_knowledge.data_json` (`name`, `price`, `stock`, aliases, combos). Marketplace product sync writes into that knowledge list; it is not a separate catalog.

### 1.5 Chat-centric UX

These surfaces treat chat as the product, not a supporting tool:

- Web `/shop` opened on **Trợ lý Nana**.
- iOS Shop tabs start with **Trang chủ**, then **Agent** and **Công việc**. Không gian kinh doanh, hộp thư, and đơn hàng stay under **Thêm**.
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
| Overview | Present | Dashboard plus `GET /shops/{id}/activity` | Activity is assembled from live orders, handoffs, posts, reminders, and tasks |
| Business | Present | CRM reminders, tasks, projects, documents, members | Projects group tasks and documents |
| Social & Content | Present | Accounts, posts, calendar, inbox, comments, ads, social analytics, approvals | Publishing still uses the existing Page/channel APIs. Optional approval can block publish and schedule |
| Commerce | Present | Stores, orders, products, SKU labels, inventory ledger, customers, shipping, fulfillment | SKU labels and stock moves stay beside knowledge products so the iOS knowledge JSON stays unchanged |
| AI Workforce | Present | Built-in agents plus shop-defined agents bound to an existing skill | A custom agent runs that skill; it does not add a new model runtime |
| Automations | Present | Visual trigger → condition → action rules, hourly or daily schedules | Schedules are evaluated when activity or automations are read |
| Analytics | Present | Business, sales, marketing, and finance from the CRM dashboard | Finance reads booked revenue, collected payments, and receivables |
| Knowledge & Memory | Present | Knowledge, FAQ, policies, documents, decision history | Memory combines documents, owner-assistant turns, skill runs, and approvals |
| Integrations | Present | Health board over channels, marketplaces, TikTok, shipping, addons | Health reads stored connection status; it does not probe external networks |
| Settings | Present | Workspace, members, billing, security, approvals | Members sign in with email and password. Staff and manager keys are limited by role |

## 3. Application navigation

Default landing is **Trang chủ agent** (`?tab=` omitted or `home`). After sign-in the workspace opens on the AI team, not the business overview. `?tab=overview` still opens the business workspace. Chat remains available:

- Header **Trợ lý** opens a dock on top of the current page
- `?tab=assistant` still opens the full assistant page

Primary modules and pages:

| Module | Pages (`tab`) |
|---|---|
| Không gian AI | `home`, `agents`, `templates`, `skills`, `tasks`, `command`, `automations`, `runs`, `agent` |
| Vận hành kinh doanh | `overview`, `ops`, `projects`, `documents`, `team`, social pages, commerce pages |
| Phân tích | `business` (legacy id kept), `sales`, `marketing`, `finance`, `memory`, knowledge pages |
| Nền tảng | `health`, `channels`, `addons`, `workspace`, `members`, `billing`, `approvals`, `security` |

The sidebar keeps every existing page. Không gian AI is the first group. Business pages stay one click away and do not replace the landing screen.

Aliases: `analytics`→`business`, `workforce`→`agents`, `integrations`→`health`, `settings`→`workspace`, `commerce`→`orders`.  
`content` still opens the combined Page & Nội dung screen. `billing` stays a settings page.

## 4. Page and component map

| Page | Reuses | New UI |
|---|---|---|
| Overview | `OverviewTab` | Shell header alerts |
| Business ops | `GET/PATCH` CRM reminders | `BusinessOpsPage` |
| Social content / inbox / comments | `ContentTab` with a `section` prop | Page header actions |
| Ads, orders, customers, shipping, skills, knowledge, channels, addons | Existing tabs | None |
| Products | `GET/PUT /knowledge`, SKU labels | `ProductsEditor` |
| Projects, documents, inventory, fulfillment, finance, memory, approvals, security | New workspace routes | `RemainingPages` |
| Automations | Skills plus workspace rules | Visual trigger, condition, and action steps |
| Analytics | `DashboardTab` and finance endpoint | Sales, marketing, finance pages |
| Settings | Workspace rename, members, billing | Security page for member passwords and post approval |
| Assistant | `AssistantTab` | Dock in the shell |

Shared chrome: `ShopApp` + `nav.ts` + existing `shop.css` tokens.

## 5. Implementation plan

1. **Done:** audit, shell, default dashboard, grouped nav, assistant dock, dedicated module pages, additive workspace APIs, iOS landing on the agent home, tests, docs.
2. **Done in the follow-up:** projects, documents, inventory ledger, fulfillment, shop-defined agents, visual automation steps with conditions and schedules, finance, memory, notifications, post approvals, and member sign-in with role checks.
3. **Do not:** rewrite the backend, change the iOS knowledge JSON, or mark planned Facebook services as available.

## 6. How to verify

```bash
cd web/backend && python -m pytest tests/test_shop_application_shell.py tests/test_shop_workspace.py tests/test_shop_spec_gaps.py tests/test_shop_mobile_contract.py -q
cd web/frontend && npm test && npm run build
```

Manual: sign in at `/shop`, confirm Agent Home opens first, open an agent, assign a task with a due time, open Điều phối and assign one mission to the selected agents, open the business workspace at `/shop?tab=overview`, open the assistant dock, and open an old link such as `/shop?tab=orders` and `/shop?tab=content`.

Agent Home reads existing `/agents`, `/tasks`, `/activity`, `/workforce`, `/skills`, and `/approvals`. Task status stays `open` or `done`. A due time already stored by the task API is shown, and an open task past that time is labeled overdue. Điều phối lets the signed-in owner or manager assign the same mission to selected shop agents; each agent still runs its own skill. Approvals are the existing post-approval queue. Agent detail shows the current role, shop knowledge counts, workspace memory counts, and connection health from existing APIs. It does not invent a marketplace, fabricated metrics, per-agent model settings, or a supervisor that splits one request across several agents. Desktop remains the local bot window. The Android companion is the Nana bot app and has no shop workspace. The iOS shop area opens Trang chủ agent after sign-in, with the same agent, task, and Điều phối data as the seller web app. Thêm lists the remaining seller-web pages that already have `/v1/shop` routes, including approvals the owner can decide, and agent detail shows role permissions, knowledge counts, memory counts, and connection health. Staff only see the pages that role can open. Hộp thư, đơn hàng, and Không gian kinh doanh stay available under Thêm.
