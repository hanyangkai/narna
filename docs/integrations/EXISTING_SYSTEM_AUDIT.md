# Existing system audit

**Date:** 2026-12-21  
**Branch basis:** `main` at `5dc0b7d`  
**Scope:** Connection, OAuth, shop channel, shipping, MCP, and `/connections` surfaces before the marketplace catalog change.

## Architecture already in the repository

| Area | What is there |
| --- | --- |
| Frontend | React 18 + Vite SPA in `web/frontend`. App routes include `/connections`. `/app/*` redirects by stripping `/app`. |
| Backend | FastAPI in `web/backend`. Workspace APIs authenticate with an org API key. |
| Database | SQLAlchemy. Shop channels, marketplace accounts, TikTok Shop, and shipping connections are SQL tables. Universal Connect accounts are per-workspace files. |
| Auth | Org API key. OAuth for Universal Connect uses authorization code, state, and PKCE for Google, Microsoft, Slack, and Linear. |
| Agent runtime | `AgentToolbelt` registers Universal Connect tools from manifests that have actions. |
| MCP | NARNA is an MCP server. A workspace can also add an external MCP server after `initialize` and `tools/list`. |
| Existing connectors | `src/uap/universal_connect/` and `/v1/connect`. Shop channels stay in `web/backend/app/shop/channels/`. Shipping stays in `web/backend/app/shop/shipping/`. |

## What was already working as product surfaces

- `/connections` listed 21 Universal Connect rows with search, category filter, OAuth connect, API-key verify, test, disconnect, MCP servers, webhook secret, agent grants, and activity.
- An account was marked connected only after provider verification. Missing Google, Microsoft, Slack, and similar operator clients left those rows at `needs_operator_credentials`.
- Meta was reported from connected `shop_pages`. The page did not copy the Page token.
- Shop channels already implement Facebook Pages, Messenger via the Page, Instagram, Zalo OA, Threads, Shopee, Lazada, and TikTok Shop.
- Shipping already implements GHN and GHTK. Viettel Post and J&T are registered stubs whose operations raise unavailable.

## Provider classification

Classification is from code and local catalog responses. No live provider call was made in this environment, because operator OAuth clients were not configured. A UI row is not a live connection.

| Provider | Classification | Evidence |
| --- | --- | --- |
| Gmail | Requires credentials | Adapter, OAuth, and tools exist. Local catalog status is `needs_operator_credentials`. |
| Google Drive | Requires credentials | Same Google client as Gmail. |
| Google Calendar | Requires credentials | Same Google client. |
| Google Docs | Requires credentials | Same Google client. |
| Google Sheets | Requires credentials | Same Google client. |
| Google Contacts | Not implemented | No adapter or tool. |
| Google Forms | Not implemented | No adapter or tool. |
| Outlook | Requires credentials | Microsoft adapter exists. Microsoft client env was unset locally. |
| OneDrive | Requires credentials | Same Microsoft client. |
| Microsoft Calendar | Requires credentials | Same Microsoft client. |
| Microsoft Teams | Requires credentials | Same Microsoft client. Admin consent may also be required. |
| Excel | Requires credentials | Same Microsoft client. |
| SharePoint | Requires credentials | Same Microsoft client. Admin consent may also be required. |
| Microsoft Word | Not implemented | No Word adapter. |
| Facebook Pages | Implemented but unverified | Shop Page flow exists. Connections reports Page status and does not run a Universal Connect OAuth. |
| Facebook Messenger | Implemented but unverified | Messenger uses the connected Page in Social business. |
| Instagram Business | Implemented but unverified | Shop channel account flow exists. |
| Threads | Implemented but unverified | Shop OAuth flow exists. |
| Zalo OA | Implemented but unverified | Shop OAuth flow exists. Not in the original request list, already present in Social business. |
| WhatsApp Business | Not implemented | No Universal Connect adapter. |
| TikTok | Not implemented | Creator publishing is separate from TikTok Shop. |
| LinkedIn | Not implemented | No adapter. Provider approval would also be required later. |
| X | Not implemented | No adapter. |
| Shopify | Implemented but unverified | Credential connect verifies the Admin API before storing. No store token was used in this audit. |
| WooCommerce | Implemented but unverified | REST key verification exists. |
| Shopee | Implemented but unverified | Marketplace adapter exists in Social business. Buyer chat is not claimed. |
| Lazada | Implemented but unverified | Marketplace adapter exists in Social business. |
| TikTok Shop | Implemented but unverified | Seller connection exists in Social business. |
| Amazon Seller Central | Not implemented | No adapter. SP-API approval would also be required later. |
| HubSpot | Requires credentials | OAuth adapter and contact tools exist. |
| Salesforce | Requires credentials | OAuth adapter and contact query exist. |
| Pipedrive | Not implemented | No adapter. |
| Zoho CRM | Not implemented | No adapter. |
| Slack | Requires credentials | OAuth adapter and channel tools exist. |
| Notion | Requires credentials | OAuth adapter exists. |
| Linear | Requires credentials | OAuth adapter exists. |
| Asana | Requires credentials | OAuth adapter exists. |
| Trello | Implemented but unverified | Token connect verifies the provider. Operator API key is optional. |
| Discord | Not implemented | No Universal Connect adapter. |
| Telegram | Not implemented | No Universal Connect adapter. |
| ClickUp | Not implemented | No adapter. |
| Google Analytics 4 | Not implemented | No adapter. |
| Google Search Console | Not implemented | No adapter. |
| Google Ads | Not implemented | No adapter. A developer token would also be required later. |
| Meta Ads | Not implemented | No adapter. App review would also be required later. |
| TikTok Ads | Not implemented | No adapter. |
| LinkedIn Ads | Not implemented | No adapter. |
| Stripe | Not implemented | No Universal Connect adapter. |
| GHN | Implemented but unverified | Shipping connection exists in Social business. |
| GHTK | Implemented but unverified | Shipping connection exists in Social business. |
| DHL | Not implemented | No shipping adapter. |
| FedEx | Not implemented | No shipping adapter. |
| Viettel Post | Not implemented | Shipping stub. Every operation is unavailable. |
| J&T Express | Not implemented | Shipping stub. Every operation is unavailable. |

## Gaps against a full connections marketplace

1. The catalog stopped at 21 rows, so most requested external apps were invisible.
2. Instagram, Messenger, Shopee, and shipping were managed in Social business and were not listed as their own rows.
3. `/connections` was a single list. It had no Discover / My Connections / Categories / detail route.
4. There is no `/admin` role in the app. Operator secrets belong in environment variables.
5. Universal Connect stores one account per connector in a workspace. Shop channels can hold more than one Page or seller account, and the catalog reports those labels.
6. Provider webhooks, scheduled sync, and a separate permission engine for company and department were not part of the existing Universal Connect release.

## Reuse decision

Keep `src/uap/universal_connect/`, `/v1/connect`, the encrypted vault, and the shop channel stacks. Do not add a second connector runtime. List shop-owned apps as status rows that link back to Social business.
