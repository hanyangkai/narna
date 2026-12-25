# NARNA Implementation Status

**Phase:** P0 — full repository audit  
**Date:** 2026-12-20  
**Branch basis:** `cursor/social-commerce-intelligence-c97e`  
**Rule:** status below is taken from code paths, not from UI labels or older docs.

Related documents:

- [Global architecture](./NARNA-GLOBAL-ARCHITECTURE.md)
- [Product roadmap 2027](./NARNA-PRODUCT-ROADMAP-2027.md)
- [Connector SDK](./NARNA-CONNECTOR-SDK.md)
- [Canonical data model](./NARNA-CANONICAL-DATA-MODEL.md)
- [Agent workforce](./NARNA-AGENT-WORKFORCE.md)
- [UX design system](./NARNA-UX-DESIGN-SYSTEM.md)
- [Global readiness](./NARNA-GLOBAL-READINESS.md)
- [Repository audit](./NARNA-REPOSITORY-AUDIT.md)
- [Existing architecture](./NARNA-EXISTING-ARCHITECTURE.md)
- [Target architecture](./NARNA-TARGET-ARCHITECTURE.md)
- [Implementation backlog](./NARNA-IMPLEMENTATION-BACKLOG.md)

Status vocabulary:

| Status | Meaning |
| --- | --- |
| Fully implemented | The behavior exists in code and is covered by an existing adapter, API, or local runtime path. Mock mode still counts only when the live path is present behind `NANA_SHOP_MODE=live` or the equivalent cloud key. |
| Partially implemented | A real path exists, with a material gap. |
| Mock or placeholder | The surface exists, and the default or only path does not perform the claimed external action. Honest pending connectors are placeholders that refuse the action. |
| Broken | Code claims a behavior that the call path does not perform. |
| Missing | No implementation. |
| Duplicated | Two or more stacks do the same job without a shared core. |
| Needs refactoring | Works, and blocks the target architecture if left as-is. |

## 1. What this repository actually is

One monorepo currently runs three stacks that do not share intelligence or governance:

1. **NARNA Decision OS** — `src/uap/`, desktop, cloud Ask at `/v1/agent/*`.
2. **Nana Shop** — `web/backend/app/shop/`, UI `/shop`. Default `NANA_SHOP_MODE=mock` (`web/backend/app/shop/config.py`).
3. **Social Commerce Intelligence** — `web/backend/app/shop/commerce/`, a wrapper over Shop adapters. Documented in `docs/SOCIAL-COMMERCE.md`.

Shop code does not import `NarnaAgent`, `ModelRouter`, ADQA, Decision Memory, or VAP.

## 2. Capability matrix

### Intelligence and runtime

| Capability | Status | Evidence | Notes |
| --- | --- | --- | --- |
| Cloud / desktop Ask | Fully implemented | `src/uap/narna_agent.py`, `POST /v1/agent/ask`, `web/frontend/src/pages/Ask.tsx` | Default cloud router provider is `mock` (`src/uap/model_router.py`). |
| Model router | Partially implemented | `src/uap/model_router.py` | Providers: openrouter, openai, ollama, mock. Shop does not use it. |
| Shop LLM | Duplicated | `web/backend/app/shop/llm/http_providers.py` | Gemini / OpenAI-compatible / OpenRouter. `build_provider()` returns `MockProvider` unless mode is live. |
| Unified LLM gateway | Missing | `src/uap/ai_gateway.py` is a citizen/Guardian check, not a model gateway | Three call paths, no shared quota, trace, or mock policy. |
| Ask memory | Fully implemented | `agent_session.py`, `agent_memory_fts.py`, `decision_memory.py`, `web/backend/app/tenants.py` | File-backed per tenant. Not used by Shop. |
| Research, documents, coding | Partially implemented | `src/uap/agent_tools.py` | Web search/fetch, truncated file text, sandboxed code. |
| Persistent Ask sessions | Fully implemented | `src/uap/agent_session.py` | JSON under `.uap/agent-sessions`. |
| Scheduled agent jobs | Partially implemented | `src/uap/agent_jobs.py`, `web/backend/app/agent_jobs_ticker.py` | In-process thread. No job checkpoint of a running Ask. |
| Agent task checkpoints and retry | Missing | No store under shop or `src/uap` for resumable agent tasks | Commerce sync retry is a separate, in-request loop. |
| Multi-agent | Partially implemented | `NarnaAgent._delegate_subask`, `src/uap/orchestrator.py` | Nested Ask and CLI orchestrator. Not the Shop supervisor. |
| Commerce agents | Partially implemented | `web/backend/app/shop/commerce/agents.py` | Named runners call local helpers and persist `CommerceAgentRun`. No LLM and no NARNA runtime. |
| Command center | Partially implemented | `web/backend/app/shop/commerce/command.py` | Keyword intent map. Not the Ask runtime. |

### Governance

| Capability | Status | Evidence | Notes |
| --- | --- | --- | --- |
| ADQA API | Fully implemented | `src/uap/adqa.py`, `/v1/adqa/check` | Ask path scores a decision result, then stores memory. |
| ADQA on Shop / commerce actions | Missing | No `adqa` import under `web/backend/app/shop` | Shop uses `guardrails.py`. Commerce uses `commerce/governance.py`. |
| Decision Memory | Fully implemented in core | `src/uap/decision_memory.py` | Not written by Shop or commerce. |
| VAP | Partially implemented | `src/uap/vap/pipeline.py` | Used from the SDK agent path. Cloud `main.py` stores proof bundles and does not run the pipeline on Shop actions. |
| Commerce approvals | Partially implemented | `commerce/governance.py` | READ / PREPARE / APPROVAL REQUIRED / RESTRICTED. Refund creates an approval and does not execute. |
| Audit | Duplicated | `src/uap/audit.py` and `CommerceAudit` | Two histories. |
| Think → Verify → Decide → Learn across commerce | Missing | Commerce command result stores a local `verification` flag only | Not the core loop. |

### Identity, tenancy, billing

| Capability | Status | Evidence | Notes |
| --- | --- | --- | --- |
| Organization as API-key tenant | Fully implemented | `web/backend/app/models.py` `Organization` | No member or role table. |
| Shop isolation | Fully implemented | `Shop.org_id`, `commerce/tenants.py` | Agency view lists shops for the org. |
| Staff permissions | Missing | No shop membership model | |
| Cloud billing | Partially implemented | `web/backend/app/billing.py` | USD plans. Default billing mode is mock. |
| Shop billing | Partially implemented | `web/backend/app/shop/billing.py` | VietQR / SePay / Casso, prices in VND. |
| One plan system | Duplicated | `Organization.plan` and `Shop.plan` | Same org row, two catalogs. |
| Schema migrations | Needs refactoring | `web/backend/app/database.py` | `create_all` plus hand ALTER. No Alembic history. |
| Durable queue / workers | Missing | Redis is used by `rate_limit.py` | Webhooks use FastAPI background tasks. |

### Shop and social commerce

| Capability | Status | Evidence | Notes |
| --- | --- | --- | --- |
| Shop conversation engine | Fully implemented | `shop/engine.py` | Mock by default for network and LLM. |
| Product catalog source of truth | Partially implemented | `shop/knowledge.py` JSON | Not a product table. |
| Orders | Fully implemented | `shop/orders.py`, integer amounts, `ShopOrder` | Currency default `VND`. |
| CRM | Fully implemented | `shop/crm/` | Identity merge on phone or same-channel handle. Dashboard timezone `Asia/Ho_Chi_Minh`. |
| Shipping GHN / GHTK | Partially implemented | `shop/shipping/` | Other carriers are stubs. |
| Facebook, Instagram, Zalo OA, Threads | Fully implemented | `shop/channels/` | Threads has no DMs. Zalo is OA messages. |
| Shopee / Lazada orders and products | Fully implemented | `shop/channels/shopee`, `lazada`, `marketplace/` | Shopee buyer chat is `not_possible`. Lazada IM stays flagged unless enabled. |
| TikTok Shop | Fully implemented as a separate package | `shop/channels/tiktok_shop/` | Own tables and a different adapter protocol. |
| TikTok organic | Mock or placeholder | pending connector `tiktok` | |
| Meta Ads drafts | Partially implemented | `shop/services/facebook/ads.py` | Campaigns stay paused. No spend activation. |
| Connector SDK and registry | Partially implemented | `commerce/sdk.py`, `registry.py`, `platforms.py` | Interface and honest 409 exist. Three upstream adapter families remain. |
| Social `sync()` | Broken | `ChannelConnector.sync` in `commerce/platforms.py` | Returns `ok: true` when connected and states data arrives by webhook. It does not pull. |
| Marketplace and TikTok `sync()` | Fully implemented | wrappers call existing sync functions | |
| Pending platforms | Mock or placeholder, honest | `pending_connectors()` | Shopify, WooCommerce, Amazon, YouTube, Google Ads, and others raise unavailable. |
| Catalog listings table | Broken relative to its helper | `catalog.snapshot_marketplace_listing` is defined and never called | Marketplace product sync writes knowledge via `merge_products_into_knowledge`. `reconcile_from_knowledge` copies catalog SKUs only. |
| Content studio | Partially implemented | `commerce/content.py` | Template variants and approval. Not model-generated copy. |
| Unified inbox | Partially implemented | `commerce/inbox.py` | Reads stored conversations. Intent uses Vietnamese keyword lists. |
| Analytics | Partially implemented | `commerce/analytics.py` | Missing cost stays null. Timezone hardcoded to UTC+7. |
| North-star workflow | Missing as one verified path | Ads, content, marketplace sync, orders, analytics, and report exist as separate screens | No end-to-end run on live partner data is recorded in this audit. |

### Experience

| Capability | Status | Evidence | Notes |
| --- | --- | --- | --- |
| Landing, Ask, Console | Fully implemented | `web/frontend/src/App.tsx` | Console and Ask copy are English. |
| Nana Shop UI | Fully implemented | `web/frontend/src/pages/shop/ShopApp.tsx` | Vietnamese tabs. |
| Social & Commerce UI | Fully implemented as a shell | `CommerceWorkspace.tsx` | Tabs `sc-*` inside Shop. |
| Unified NARNA workspace | Missing | No shared Home / Business / Social / Commerce shell | |
| i18n framework | Missing | Hardcoded Vietnamese and English by surface | |
| Frontend tests | Missing | CI runs `npm run build` only | |

## 3. Existing versus target

| Target | Exists now | Gap |
| --- | --- | --- |
| One AI core | Ask runtime and Shop engine are separate | Shop never calls the core agent, router, or ADQA. |
| Universal Integration Engine | Commerce registry wraps Shop adapters | Four connector stacks: agent gateways, social adapters, marketplace adapters, TikTok Shop. |
| Canonical business data | `shop_orders` plus knowledge JSON | No org-scoped canonical record with raw payload, provenance, version, and sync status. |
| Persistent agent workforce | File sessions, job ticker, commerce run rows | No checkpoint, retry, or shared supervisor. |
| Governance on every consequential action | Core ADQA and local Shop approvals | Commerce approvals do not enter ADQA, Decision Memory, or VAP. |
| Global core | UTC in the agent core; Shop logic assumes Vietnam | Currency, timezone, language, and carriers are hardcoded in business modules. |
| Modular monolith with isolated workers | Modular packages inside one FastAPI app | No worker boundary for sync, agents, or media. |

## 4. Known broken or incomplete paths found in P0

- `ChannelConnector.sync` reports success without fetching social data.
- `snapshot_marketplace_listing` is unused, so `shop_ci_listings` is not filled by marketplace or TikTok product sync.
- `README.md` links `docs/PRICING-UNIFIED.md`, which is not in the repository.
- Cloud CI job `test` fails on `main` and on this line of work: `tests/test_saas_dropin.py` expects free-plan ADQA soft cap `5000` and no hard cap, while `web/backend/app/billing.py` sets soft cap `50` and hard cap `100`. The same job also imports `pytest` from `tests/test_well_known_dev_key.py`, and the unittest job does not install pytest. This is outside the social-commerce change.

## 5. Prioritized backlog

Do not start with new agents or a repository rename. Each item must keep existing Shop and Ask behavior working.

| Order | Item | Why this order | Risk |
| --- | --- | --- | --- |
| 1 | Canonical records and raw payload store | Agents and analytics cannot compare channels until orders, products, and listings share one record shape. | Medium. Additive tables first. Existing `shop_orders` stays readable. |
| 2 | Wire marketplace and TikTok product sync into listings, and make social sync honest | The catalog UI must reflect the sync path that already runs. | Low if the helper is called from the existing sync, and catalog prices stay owner-owned. |
| 3 | One connector contract over the three Shop adapter families | New platforms must not add a fourth interface. | Medium. Wrappers first; do not rewrite Shopee or TikTok clients in the same change. |
| 4 | Shared governance adapter for commerce approvals | Publish, price, inventory, ads, and refunds should pass the core check before execution. | Medium. Start by recording the decision; keep the current approval refusal until the core path is tested. |
| 5 | LLM gateway facade used by Ask and Shop | One mock policy, one trace, one quota. | Medium. Facade over existing providers. Do not change default mock behavior. |
| 6 | Locale, currency, and timezone on the organization | Global readiness without breaking Vietnam shops. | Low if Vietnam remains the default for existing shops. |
| 7 | Workspace shell: Home, Ask, Business, Social, Commerce, Agents, Integrations | Business users need one entry. | Medium. New routes can wrap existing pages. |
| 8 | Persistent agent runtime with checkpoint and retry | Workforce execution. | High if it replaces Ask or Shop skills in one step. Add a task store beside them. |
| 9 | North-star workflow on real connections | Product proof: ads insight, content draft, marketplace sync, orders, analytics, report. | High until partner credentials and live mode are available. Mock success does not count. |
| 10 | Pending connectors, one at a time | Shopify and TikTok organic first among the pending list, after the contract in item 3. | Each connector needs official API access. A pending stub must stay unavailable until then. |

## 6. Phase log

### P0 — audit (this document set)

Completed:

- Repository audit of core, Shop, commerce, connectors, data, UI, tests, and CI.
- Capability matrix.
- Existing-versus-target map.
- Prioritized backlog.

Changed files: the eight `docs/NARNA-*.md` files listed at the top.

Tests: none added. This phase changes documentation only.

Known limitations: live partner APIs were not exercised in this audit. Shop tests default to `NANA_SHOP_MODE=mock`.

Remaining blockers: partner credentials for pending platforms; Cloud CI `test` failure already present on `main`; no live proof of the north-star workflow.

## 7. What P0 deliberately did not change

No module was renamed or moved. No connector was marked live. No governance check was removed. No production data path was altered.

### P1–P6 foundation on the existing Shop stack

Completed in code, still behind mock mode unless `NANA_SHOP_MODE=live` and partner credentials exist:

- Canonical order and product rows, plus retained payloads. Marketplace payloads are the normalized snapshot because those adapters do not keep the original platform body. TikTok Shop stores the platform JSON.
- Marketplace and TikTok product sync now writes `shop_ci_listings`.
- Social connector sync reports `pulled: false` and `mode: webhook`.
- Connector descriptions include aliases such as `read_orders` and `publish_content`.
- Shop locale fields: language, currency, timezone. Defaults remain Vietnamese, VND, `Asia/Ho_Chi_Minh`. Analytics uses the shop timezone.
- Commerce approvals record an ADQA score when the core engine imports. Approval is still required before a consequential action.
- Gateway status reports the Shop provider and the Ask router. It does not switch traffic.
- Agent runs write workforce checkpoints. Failed or blocked tasks can be retried.
- North-star review reads ads, drafts content for approval, skips stores that are not connected, and leaves missing profit null.
- Shop home supports command-first review and Vietnamese/English navigation labels.

Tests: `web/backend/tests/test_shop_platform.py` plus the existing shop suite.

Known limitations at the P0 snapshot: Ask and Shop still called separate model providers, and social sync did not pull history. Later sections record the shared live router path and the official history pull. Pending connectors remain unavailable. A live north-star run on partner APIs has not been performed.

### Application shell

The shop workspace navigation now follows the cross-platform spec: Overview, Business, Social and Content, Commerce, AI Workforce, Automations, Analytics, Knowledge and Memory, Integrations, Settings. Existing `tab` links still open the same pages. The assistant opens in a side panel and keeps the current module. Desktop widths use a sidebar, tablet widths collapse labels, and mobile widths use a bottom bar. A visit with no tab opens the chat workspace. AI Company and helper agents stay reachable in that same shell.

### Shared workspace, jobs, and roles

- `narna desktop --business --window` opens the business workspace launcher. The saved web URL uses the same shop login and data. Local agent mode stays at `/`.
- Commerce jobs are stored in `shop_ci_jobs`. A server worker claims queued jobs. Closing the browser does not remove a queued row.
- Owners can add admin, operator, and viewer members. A viewer can read and receives 403 on writes. Disabling a member invalidates that member's keys.
- Settings includes the approval center, audit log, server jobs, and data export. Exports do not include channel tokens.
- Catalog listings and channel orders show the canonical record id when a sync has written one.
- Approval decisions are written to Decision Memory when the core runtime imports.
- Marketplace and TikTok Shop operator sync call the connector registry.
- A saved desktop workspace URL opens on the next `--business` launch. The updater can download a release package and install it into a packaged install root. A source checkout keeps the downloaded package.
- Signing scripts run only when release credentials are present. Live partner connections and signed desktop releases remain blocked without those credentials.

### Commerce scoring, social history, and shared model path

- Commerce approvals and workforce runs score ADQA against the default decision package. The previous `narna-commerce` provider had no package, so the score was recorded as unavailable.
- Connected Facebook, Instagram, and Zalo accounts pull recent official history into the inbox. The pull stores messages and does not send a reply. Threads sync uses the existing reply poll.
- In mock mode, Shop and Ask both stay on their mock policy. When `NANA_SHOP_MODE=live` and `UAP_ROUTER_PROVIDER` is a live provider, Shop calls that same `ModelRouter`.
- Catalog shows a marketplace listing even when that SKU is not yet in shop knowledge. Cost stays empty.
- Social and commerce workspace pages, shop overview, shop orders, and the assistant follow the Vietnamese/English switch.
- Live partner pulls, signed desktop builds, and a live north-star run still need credentials. The tray keeps the local server running after the window closes when pystray and Pillow are present. If that backend is missing, the tray status says unavailable and closing the window quits.

### Locale, catalog, and remaining bilingual pages

- Overview recommendations follow `?lang=en` or the shop language.
- Mock content drafts are labeled `generation: template`. A live Shop model rewrite runs only when shop mode is live and a non-mock provider exists. If the model call fails, the template stays.
- Content drafts requested with `lang=en` use English template copy. The saved shop language stays the default until the owner changes it.
- Catalog rows can come from a canonical product when that SKU is not in shop knowledge. Owner-edited knowledge price and stock stay authoritative for knowledge SKUs. Cost stays empty.
- Workforce runs record cost with a null amount. Mock runs record `model_calls: 0` and `reason: router_mock`. A live model call records `model_calls: 1` and `reason: priced_usage_unavailable` because usage is not priced.
- CRM day boundaries, the owner assistant's today, and the dashboard date range use the shop timezone. Dashboard payloads include the shop currency and timezone. Money formatting keeps the existing VND form and uses `Intl` for other currencies. Plan prices stay VND because shop billing is VietQR.
- Channels, customers, dashboard, content, knowledge, ads, billing, add-ons, shipping, skills, and workforce agent descriptions follow the Vietnamese/English switch. English skill screens show English default templates. Saving without an edit keeps the stored Vietnamese reply text. Customer messages still use the saved templates.
- Sample dashboard figures stay labeled as simulated. Pending connectors stay unavailable.

### Canonical reads, tray, and updater install

- Commerce analytics and the channel order list read canonical order amounts and status when a canonical row exists. `shop_orders` remains the fallback.
- Orders that only exist in `shop_orders` are backfilled into canonical rows with provenance `legacy_shop`. The stored body is the shop snapshot, because the original platform payload was not kept.
- An unlinked canonical order appears in analytics and in the channel order list once, so the linked shop order is not counted twice.
- Owner-edited knowledge price and stock stay authoritative. Missing cost, ads, and fees stay null. Profit is not filled in.
- The desktop tray hides the window and leaves the local server running. Quit from the tray stops it. Server jobs already survive a closed browser.
- `POST /v1/desktop/update/install` and `narna update install` replace files from a downloaded zip. Paths that escape the extract folder are rejected. The result sets `signed` to false.

### Content, inbox, agent evidence, and schema revisions

- Content drafts and the shared inbox write canonical rows. Existing drafts, conversations, and comments are backfilled from the shop tables. Playground conversations stay out.
- Business screens read the canonical fields when a row exists and fall back to the shop tables.
- A commerce agent run records the canonical record ids it could see. The model still only adds a note when the router is live. Cost stays null until usage is priced.
- Startup records schema revision `2026-12-20-canonical-content-inbox` in `schema_revisions`. `create_all` and the existing additive alters stay in place.

The locked cross-platform spec is not fully accepted. A live north-star run and signed desktop builds still need credentials and a release environment. Pending platforms stay unavailable until official API access exists. Profit stays null until cost data exists.

## 8. Hybrid AI Company status from main

Updated: 2026-12-20

This section records the company slice that landed on `main` after the P0 audit. The audit sections above still describe the repository as it was inspected. Later code can move a row without rewriting that audit.

### Audit summary

Reusable: tenant workspaces, NarnaAgent, skills, departments, goals, tasks, workforce, approvals, cost ledger, Shop.

Missing before this slice: company template, company instance, org chart UI, Hire/Build landing.

### Shipped

- AI Company, social platform, and helper agents live in the same `/shop` app
- `/companies` and `/company` redirect into that app
- Desktop has Công ty AI, Agent phụ, and Mạng xã hội, using the local company and agent APIs plus Cloud shop social routes when linked
- iOS shop lists Công ty AI, Agent phụ, and the social pages, including content and inbox
- Command Center with real department, task, approval, and workspace cost data
- Organization chart without exposing internal skill ids
- AI CEO workspace that records an objective, department tasks, and workforce evidence
- Public marketing landing unchanged; company UI is not placed on the website home page
- `GET /v1/company-templates`
- `POST/GET/PATCH /v1/companies`
- objectives + delegate APIs
- Existing Ask, Work, Studio, and Govern stay available. `/shop` is the unified NARNA app.

### Not claimed

- Open marketplace
- Six fully working companies
- Fabricated performance dashboards
- Automatic migration of existing users
- Android companion app still covers pairing, bots, chat, and inbox. It does not host the shop workspace.

## `/app` module actions on `cursor/narna-ai-os-modules-c97e`

**Date:** 2026-12-20

This branch starts from the Social business workspace and the chat loading fix.

Implemented:

- Agents can be created, installed from a template, opened, and deleted.
- Companies can be created from a template or from a name and departments. The company page shows departments and objectives, and can add an objective.
- Workflows can be saved from step lines, run on the server, and show the returned outputs.
- Knowledge can save text, upload a supported file, search, and delete a document.
- Settings shows account, plan, and usage from the server.

Not claimed:

- Visual workflow canvas
- Live connector OAuth without operator credentials
- Production deploy of this branch
- A separate background worker for workflow runs

