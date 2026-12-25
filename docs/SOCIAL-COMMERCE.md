# Social Commerce Intelligence

P0 architecture status and the later foundation work are in [`NARNA-IMPLEMENTATION-STATUS.md`](./NARNA-IMPLEMENTATION-STATUS.md). The cross-platform target map is in [`NARNA-TARGET-ARCHITECTURE.md`](./NARNA-TARGET-ARCHITECTURE.md). This file remains the description of the Shop commerce layer. Canonical records live in `shop_ci_canonical` and `shop_ci_payloads`. The shop shell now opens these pages from Business, Social and Content, Commerce, AI Workforce, Analytics, Knowledge, and Integrations.

NARNA / Nana Shop is extended into one workspace for social accounts, content, inbox, stores, orders, inventory and profit. The new layer **wraps** the existing channel adapters, marketplace connectors, CRM, ads drafts and shipping modules. It does not create a second shop system.

## Layout

```
web/backend/app/shop/commerce/
  sdk.py          Connector interface, capability vocabulary, honest errors
  platforms.py    Wrappers for live adapters + pending connectors
  registry.py     Central Connector Registry
  sync.py         Checkpoints, backoff, dead-letter queue, health dashboard
  catalog.py      Unified SKU catalog, inventory SoT, pricing (approval for changes)
  content.py      Brand voice, per-platform drafts, calendar
  inbox.py        Unified inbox, listening, CRM identity policy
  orders_intel.py Order list + exceptions; refunds are approval-only
  campaigns.py    Campaign plans + ads intelligence (no invented ROAS)
  analytics.py    Executive KPIs; missing cost/ads stay null
  agents.py       Specialized agents with persisted runs
  command.py      Natural-language command center
  governance.py   READ / PREPARE / APPROVAL REQUIRED / RESTRICTED
  tenants.py      Org-scoped workspaces
  router.py       /v1/shop/commerce and /v1/shop/shops/{id}/commerce/*
web/frontend/src/pages/shop/CommerceWorkspace.tsx
```

## Audit of what already existed

| Area | What was already real | What this layer adds |
|---|---|---|
| Social channels | Facebook, Instagram, Zalo OA, Threads adapters | Unified registry + health |
| Marketplaces | Shopee, Lazada, TikTok Shop | Same registry; Shopee chat stays `not_possible` |
| Ads | Meta ads reporting + PAUSED drafts | Intelligence that never activates spend |
| CRM | Identity by phone / same-channel handle | Profiles in the commerce workspace |
| Catalog | Knowledge products; marketplace merge that does not clobber owner prices | SKU map, conflict flags, no stale overwrite |
| UI | `/shop` Vietnamese workspace | Social & Commerce navigation |

## Connector honesty

Every connector declares capabilities with one of:

`available` · `flagged` · `permission_dependent` · `deferred` · `pending` · `not_possible` · `unsupported`

Pending platforms (Shopify, YouTube, Google Ads, …) expose configuration requirements and return HTTP 409 `unavailable` for operate/sync. They never return a fake successful connection.

Shopee buyer chat remains **not possible** (Shopee closed third-party Chat API). Threads has no DMs. TikTok Shop content posting needs a creator token and stays deferred.

## Capability matrix (summary)

| Connector | Implementation | Notes |
|---|---|---|
| Facebook | live adapter | Messenger, comments, publish, schedule |
| Instagram | live adapter | DMs, comments, image/Reels |
| Zalo OA | live adapter | OA messages only; no personal Zalo |
| Threads | live adapter | Replies + publish; no DMs |
| Shopee | live adapter | Orders, products, reviews; chat not possible |
| Lazada | live adapter | Orders, products; IM flagged |
| TikTok Shop | live adapter | Orders, products; chat permission-dependent |
| Meta Ads | live adapter | Insights + PAUSED drafts; cannot activate |
| GHN / GHTK | live adapter | Waybills |
| Google Sheets | add-on | Existing webhook-sheets slot |
| YouTube, LinkedIn, X, Pinterest, TikTok organic, Facebook Groups | pending | Official APIs exist; partner access not wired |
| Shopify, WooCommerce, BigCommerce, Amazon | pending | Interface + credentials documented |
| TikTok Ads, Google Ads, LinkedIn Ads, Amazon Ads | pending | No fake spend or ROAS |
| Drive, Gmail, GA4, CRM/ERP/payments/accounting | pending | Config experience only |

## Governance

- **READ** — authorized shop data
- **PREPARE** — drafts, plans, listing copy
- **APPROVAL REQUIRED** — publish, send, price, inventory, ads launch, refund, cancel
- **RESTRICTED** — credential export, unofficial automation

Price and stock changes create an approval. Inventory apply happens only after the owner approves. Ads launch never flips campaigns to ACTIVE from this module.

## Analytics rules

Revenue is the sum of non-canceled `shop_orders` (playground excluded), Vietnam local dates. Gross profit is computed only when every sold line has a catalog `cost`. ROAS, CAC and contribution margin stay `null` when ad spend or fees are missing. The API returns `methodology`, `sources`, `freshness` and `missing_fields`.

## API (owner key)

- `GET /v1/shop/commerce/connectors` — public capability catalogue
- `GET /v1/shop/shops/{id}/commerce/overview`
- `GET …/commerce/connectors` · `GET …/commerce/health` · `POST …/commerce/connectors/{key}/sync`
- `POST …/commerce/content` · `GET …/commerce/calendar`
- `GET …/commerce/inbox` · `GET …/commerce/listening` · `GET …/commerce/customers`
- `GET …/commerce/products` · `inventory` · `pricing` · `orders` · `analytics`
- `POST …/commerce/command` · `POST …/commerce/agents/{key}/run`
- `GET …/commerce/approvals` · `POST …/commerce/approvals/{id}`
- `GET /v1/shop/commerce/workspaces`

## UI

`/shop?tab=sc-overview` (and the other `sc-*` tabs) is the Social & Commerce section. Existing tabs stay in place so current shop workflows keep working.

## Tests

`web/backend/tests/test_shop_commerce.py` covers connector honesty, pending 409s, content adaptation, analytics that refuse to invent profit, approval-only refunds, and tenant isolation.

## Acceptance (this release)

1. Existing Facebook / marketplace flows still pass their tests.
2. Capability matrix lists real vs pending vs not possible.
3. Pending operate/sync never returns success.
4. Content variants differ by platform.
5. Profit/ROAS stay empty without source data.
6. Another org cannot read a shop's commerce overview.
