# NARNA Connector SDK

**Status:** Current contract documented. Target contract defined for the next implementation phase.  
**Date:** 2026-12-20  
**Code:** `web/backend/app/shop/commerce/sdk.py`, `platforms.py`, `registry.py`, `sync.py`

## 1. Purpose

A new platform is added by implementing one adapter and registering it. Catalog, inbox, analytics, and agents read canonical capabilities and records. They do not call the platform API.

Today the commerce SDK is that registry for Shop. Three older families still do the network work:

| Family | Interface | Platforms |
| --- | --- | --- |
| Social channels | `ChannelAdapter` in `shop/channels/base.py` | Facebook, Instagram, Zalo OA, Threads |
| Marketplaces | `MarketplaceAdapter` in `shop/channels/marketplace/base.py` | Shopee, Lazada |
| TikTok Shop | Separate package `shop/channels/tiktok_shop/` | TikTok Shop |

Agent social gateways in `src/uap/` (`facebook_gateway.py` and others) are a fourth stack used by the desktop/cloud bot. They are not the Shop connectors.

## 2. Current interface

`Connector` requires `health` and `capabilities`. Optional operations default to `ConnectorUnavailable` with HTTP 409:

- `authenticate`
- `discover_accounts`
- `sync`
- `read`
- `write`

Capability status values already rendered to the UI:

| Status | Meaning |
| --- | --- |
| `available` | Wired to an existing adapter or official API path |
| `flagged` | Implemented, enabled only by a flag |
| `permission_dependent` | Platform allows it only with extra review or scope |
| `deferred` | Official API exists, this release does not call it |
| `pending` | Interface exists, credentials or partner access are missing |
| `not_possible` | The platform does not allow the action |
| `unsupported` | No such API |

Action class: `read`, `prepare`, `approval_required`, `restricted`.

`PendingConnector` never returns a successful write. Missing live credentials are reported on health. Default Shop mode is mock, and mock health does not demand live secrets.

## 3. Connectors registered now

Live wrappers, each delegating to an existing module:

| Key | Category | What the wrapper can do |
| --- | --- | --- |
| `facebook` | social | Messenger, comments, publish, schedule, through the Shop Facebook adapter |
| `instagram` | social | DMs, comments, image and Reels publish. Schedule is unsupported on the adapter. |
| `zalo` | social | Zalo OA messages. Personal Zalo is outside this adapter. |
| `threads` | social | Publish and replies. No DMs. |
| `shopee` | commerce | Order and product sync. Buyer chat is not possible. |
| `lazada` | commerce | Order and product sync. Chat stays flagged unless `NANA_LAZADA_IM_ENABLED`. |
| `tiktok_shop` | commerce | Order and product sync. Chat depends on permission. Shoppable video needs a creator token. |
| Meta Ads | ads | Read and draft. Drafts stay paused. |
| `ghn`, `ghtk` | shipping | Existing carrier adapters |
| Google Sheets addon | data | Export when the shop addon is enabled. Read-back is deferred. |

Pending, and unavailable until official access exists: Facebook Groups, TikTok organic, YouTube, LinkedIn, X, Pinterest, Amazon, Shopify, WooCommerce, BigCommerce, TikTok Ads, Google Ads, LinkedIn Ads, Amazon Ads, Google Drive, Gmail, GA4, generic CRM, generic ERP, external payments, accounting.

## 4. Current gaps against the target SDK

| Target operation | Current behavior |
| --- | --- |
| Auth | Live wrappers rely on the existing Shop connect flows. Pending connectors refuse authenticate. |
| Account discovery | `health` returns the accounts the Shop status call already knows. |
| Read | Not a uniform read API. Commerce modules query Shop tables. |
| Write | Pending and most live writes refuse or go through existing Shop routes and approvals. |
| Sync | Marketplace and TikTok wrappers call real sync functions. Social `ChannelConnector.sync` returns success without fetching. |
| Webhook | Still implemented inside each Shop channel package. The commerce SDK does not receive webhooks. |
| Health | Implemented, including missing credentials in live mode. |
| Capability names | Shop adapter keys such as `inbound_messages` and `publish_post`. The target vocabulary (`read_accounts`, `publish_content`, `read_orders`, …) is not the stored key yet. |
| Raw payload | Order links store external id, raw status, and fingerprint. The original platform body is not kept as a canonical payload. |
| Idempotency | Marketplace order links and webhook event ledgers exist per family. Commerce sync has an event key helper and a dead-letter table. |
| Retry | `commerce/sync.py` retries in the request with a very small delay. There is no worker and no rate-limit budget per platform. |
| Reconciliation | Polling exists for marketplace order sync. Social reconciliation is not a pull. |

## 5. Target contract

Every adapter implements the same operations:

1. **Auth** — start and complete official OAuth or partner auth. Store tokens through the existing secret handling. Never log the token.
2. **Account** — list accounts the token can actually see.
3. **Read** — fetch one resource type the capability list marks available.
4. **Write** — perform a write only after the governance class allows it.
5. **Sync** — pull a resource and return counts plus the raw payloads for canonical storage. A sync that fetched nothing because the platform uses webhooks must say so. It must not report a pull that did not happen.
6. **Webhook** — verify the signature, persist the raw body, and enqueue processing with an idempotency key.
7. **Health** — connected, needs reauth, missing credentials, last success, last error, and capability status.

Capability names for the registry, mapped inside the adapter to the platform API:

- `read_accounts`
- `read_analytics`
- `publish_content`
- `read_comments`
- `read_messages`
- `reply_messages`
- `read_products`
- `write_products`
- `read_orders`
- `manage_inventory`
- `read_ads`
- `manage_ads`

The UI shows, for each capability, whether it is supported, needs another permission, needs platform review, or has no API.

## 6. Two rules

**No coupling.** Commerce, social, and analytics call the registry. They do not import `shop/channels/shopee` or a Meta client.

**No silent data loss.** Webhook, polling, and reconciliation work together. Processing is idempotent. Failures retry, then land in the dead-letter table. A conflict is recorded. The owner catalog is not overwritten by a stale marketplace snapshot. That last rule already exists in commerce catalog policy; the listing snapshot helper is not yet called from sync.

## 7. How to add a platform later

1. Confirm the official API and the capability list.
2. Implement the adapter. Map platform fields to canonical records and keep the raw payload.
3. Register the adapter. Do not edit catalog or inbox for that platform.
4. Add mock fixtures for tests. Keep live calls behind credentials.
5. If partner access is missing, register a pending connector that returns unavailable.
6. Show the capability status in Integrations.

Do not mark the connector live because the registry entry exists.

## 8. Universal Connect workspace connectors

`/app` uses a second registry in `src/uap/universal_connect/manifests.py`. It does not replace the shop commerce SDK.

A workspace manifest declares provider id, name, category, auth type, implemented flag, scopes, and actions. `execute_action` in `runtime.py` calls the provider only after the workspace has a stored account and the required scope. Write actions also require approval.

Implemented workspace connectors in this release include Gmail, Drive, Calendar, Docs, Sheets, Outlook, OneDrive, Microsoft Calendar, Teams, Excel, SharePoint, Slack, Notion, Linear, Asana, HubSpot, Salesforce, Trello, Shopify, and WooCommerce. Meta reports shop-page status and is connected in the shop workspace. Missing OAuth client credentials return HTTP 409. The account is stored only after the provider verifies the token or credential.

Tokens are encrypted in the org workspace and are omitted from API responses. See `docs/NARNA-UNIVERSAL-CONNECT-ARCHITECTURE.md` and `docs/NARNA-OAUTH-AND-CREDENTIAL-SECURITY.md`.
