# NARNA Global Architecture

**Status:** P0 target map. Implementation has not been restructured.  
**Date:** 2026-12-20  
**Product:** NARNA — AI Business + Social Commerce Platform. One core, multiple business modules.

This document maps the code that exists to the target architecture. Compatible pieces stay. New work extends them.

## 1. Decision already in force

NARNA is one platform:

- one intelligence core
- one business data model
- one agent workforce
- one integration engine
- business modules that call those shared services

Social Commerce and AI Business are modules on that core. They are not separate products with separate runtimes.

The operating loop stays **Think → Verify → Decide → Learn**:

| Step | Meaning for NARNA | Where it lives today |
| --- | --- | --- |
| Think | Understand the request, plan, assign work | Ask: `NarnaAgent`. Shop: conversation engine and commerce command keywords. |
| Verify | Check data, evidence, permission, and risk | Ask: ADQA. Shop: `guardrails.py` and commerce approval classes. |
| Decide | Propose or execute within authority | Commerce refuses consequential writes until an approval row exists. Meta ads drafts stay paused. |
| Learn | Record the outcome | Decision Memory on the Ask path. Commerce writes a local audit row. |

ADQA, Decision Memory, UGS, and VAP are core layers. Today they run on the Decision OS path and are not called from `web/backend/app/shop`.

## 2. Seven layers — target and current code

| Layer | Target responsibility | Current code | Gap |
| --- | --- | --- | --- |
| Experience | Chat, business dashboard, social studio, commerce, mobile | `web/frontend` routes in `App.tsx`; Shop UI; iOS ShopCore; Android bot; desktop app | Separate shells. No shared workspace. |
| Intelligence | LLM gateway, planner, supervisor, multi-agent, skills, MCP | `ModelRouter`, `NarnaAgent`, shop `llm/`, commerce agents, two skill systems | Shop and commerce do not use the Ask runtime. |
| Business | Business OS, Social OS, Commerce OS, marketing, CRM, finance | Shop modules: channels, CRM, orders, ads, shipping; commerce workspace | No shared business services outside Shop. Finance is partial analytics. |
| Integration | Connector SDK, OAuth, adapters, webhooks, sync | Shop channel adapters, marketplace framework, TikTok Shop package, commerce registry, agent social gateways in `src/uap` | Several interfaces. Commerce wraps Shop adapters. Agent gateways are a separate Facebook path. |
| Data | Business data, knowledge, memory, analytics, events | SQL Shop tables; knowledge JSON; `.uap` files for agent memory | No canonical commerce model. Agent memory and shop data are separate stores. |
| Governance | ADQA, UGS, Decision Memory, VAP, permissions, audit | Core SDK and cloud ADQA routes; shop guardrails; commerce approvals | Not one governance path. |
| Infrastructure | Database, queue, workers, storage, browser, compute, observability | FastAPI, SQLite or Postgres, optional Redis rate limit, in-process threads | No durable job queue. No Alembic. |

## 3. Five business divisions

| Division | Customer job | Current surface | Shared core required |
| --- | --- | --- | --- |
| NARNA Intelligence | Ask, research, documents, coding, memory | `/ask`, desktop, console | Already the strongest core. Shop must call it later, not copy it. |
| NARNA Social | Accounts, content, calendar, inbox, listening, social analytics | Shop channel tabs and commerce social tabs | Same org, same connectors, same approvals. |
| NARNA Commerce | Stores, catalog, orders, inventory, fulfillment | Shop orders, marketplace sync, commerce catalog and orders | Canonical orders and products. |
| NARNA Workforce | Agent builder, workflows, schedules, automation | Ask delegation, agent jobs, shop skills, commerce agent names | One runtime with persisted tasks. |
| NARNA Business Intelligence | Revenue, profit, marketing performance, decisions | Shop dashboard, commerce analytics, Decision console | One metric definition. Missing inputs stay null. |

A customer can buy one division. The codebase still has one organization, one connector registry, and one data model.

## 4. Control plane and data plane

**Control plane** — organization, users, billing, connector configuration, policies, agent configuration, permissions.

Exists in pieces: `Organization`, API keys, shop plan, cloud plan, connector env vars, commerce approval rows. Missing: users, roles, and one policy record that both Ask and Shop read.

**Data plane** — sync, events, orders, products, messages, content, agent execution, analytics.

Exists in pieces: shop SQL tables, marketplace order links, TikTok tables, webhook idempotency ledgers, commerce sync state. Missing: canonical records and retained raw payloads.

Control-plane writes stay centralized. Data-plane sync can later move to isolated workers without changing the business modules.

## 5. Runtime shape

The target remains a **modular monolith** with event-driven integration and isolated workers.

| Piece | Target | Now |
| --- | --- | --- |
| Frontend | Component web app | Vite React SPA, several route trees |
| API | Modular backend | One FastAPI app. `main.py` is large. Shop is mounted from `shop/router.py`. |
| AI gateway | Multi-provider facade | `ModelRouter` and shop providers, separate |
| Agent runtime | Persistent orchestration | Ask sessions and jobs; commerce run rows |
| Connector engine | Adapter SDK | Commerce SDK wrapping older adapters |
| Database | PostgreSQL-compatible | SQLAlchemy. Local default SQLite. Compose can use Postgres. |
| Cache | Redis-compatible | Optional rate limit |
| Queue | Durable queue | Not present |
| Files | Object storage | Not the shop data path today |
| Search | Full-text plus vector | Agent FTS memory. Shop search is module-local. |
| Monitoring | Logs, metrics, traces | `web/backend/app/observability.py`, `metrics.py` |

Cloudflare-style stateless API hosting can stay for the web API. Long agent runs, browser work, and media rendering need a worker when the request thread cannot finish the job. Commerce sync retry currently sleeps inside the request (`commerce/sync.py`, `BASE_DELAY = 0.01`).

## 6. Logical module map

This is the target map. It is not a rename of the current tree.

| Target module | Keep and extend |
| --- | --- |
| `core/identity`, `organizations`, `billing` | `web/backend/app/models.py`, `auth.py`, `account.py`, `billing.py`, `shop/billing.py` until plans are unified |
| `core/ai-gateway` | `src/uap/model_router.py` and `web/backend/app/shop/llm/` behind one facade |
| `core/agent-runtime`, `memory` | `src/uap/narna_agent.py`, sessions, jobs, memory |
| `core/governance` | `src/uap/adqa.py`, `decision_memory.py`, `vap/`, `governance_runtime.py` |
| `social/*` | `shop/channels/` and commerce content, calendar, inbox |
| `commerce/*` | `shop/orders.py`, `knowledge.py`, marketplace, TikTok Shop, commerce catalog |
| `marketing/*` | `shop/services/facebook/ads.py`, commerce campaigns |
| `integrations/*` | `commerce/sdk.py`, `registry.py`, `sync.py`, existing adapters |
| `data/*` | New canonical models. Existing tables remain the source until migrated. |
| `workers/*` | New. Current tickers stay until a worker replaces one job at a time. |

## 7. Rules that constrain the next implementation

- Business modules call the integration engine. They do not open a Shopee, Meta, or TikTok client directly.
- A new platform adds an adapter and a registry entry. It does not add a branch inside catalog, inbox, or analytics.
- Canonical mapping keeps the raw platform payload.
- Consequential actions stay behind approval until governance is wired and tested.
- Mock mode and pending connectors stay honest. A successful HTTP response is not evidence of a live connection.
- Existing Shop customers keep their shops, orders, and channel tokens.

## 8. North star

The first proof that the architecture is real is one workflow on connected accounts:

Facebook Ads insight → content draft → TikTok Shop or Shopee catalog and orders → revenue analytics → AI business report → approval center for any proposed change.

That workflow is the acceptance test for the shared core. Separate screens that each work in mock mode do not satisfy it.
