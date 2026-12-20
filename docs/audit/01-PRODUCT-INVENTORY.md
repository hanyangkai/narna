# NARNA product inventory

Audit date: 2026-12-20. Times in evidence files are UTC.

This inventory comes from the repository on `cursor/narna-functional-audit-c97e`, based on `8502a60`, and from the running applications. Documentation was not treated as proof.

## Environments

| Environment | App | API | What was running |
| --- | --- | --- | --- |
| Latest branch, local | `http://127.0.0.1:5200` | `http://127.0.0.1:8040` | Branch code. SQLite. No hosted model key. Job worker disabled. |
| Production | `https://narna.org` | `https://api.narna.org` | Deployed from `main`. App bundle still serves `AppWorkspace-BFsxVZzE.js`. Hosted Gemini catalog was live. |

Production is the customer-facing build. The local branch is the newer unmerged workspace. Findings are labeled by environment.

## Frontend

Entry: `web/frontend/src/App.tsx`.

Signed-in app routes on the audited branch:

- `/app`
- `/app/chat/:conversationId`
- `/app/agents`
- `/app/agents/:agentId`
- `/app/companies`
- `/app/companies/:companyId`
- `/app/workflows`
- `/app/knowledge`
- `/app/connections`
- `/app/integrations`
- `/app/social-business`
- `/app/settings`

`/shop` and `/shop/*` redirect to `/app/social-business`.

App navigation on the audited branch: New chat, conversation search, AI Companies, Agents, Workflows, Knowledge, Connections, Social business, Settings.

Production signed-in navigation observed in the browser: AI Companies, Agents, Workflows, Knowledge, Connections, Settings, Shop workspace. The production label is still Shop workspace.

Other public routes exist for marketing, docs, billing, account, console, registry, and legal pages. Those pages were inventoried from `App.tsx`. This audit concentrated functional testing on the signed-in product.

Social business embeds the shop workspace. `web/frontend/src/pages/shop/nav.ts` lists shop modules for home, AI company, helpers, social, operations, commerce, analytics, knowledge, integrations, and settings. The browser showed a nested shop sidebar, Vietnamese labels, test mode, and channel cards marked not connected.

## Backend

FastAPI app: `web/backend/app/main.py`. OpenAPI on the local server listed 478 paths.

Mounted product routers include:

- Agent OS: `web/backend/app/agent_os_api.py`
- AI companies: `web/backend/app/company_api.py`
- Universal Connect: `web/backend/app/connect_api.py`
- Shop, commerce, CRM, shipping, workspace, and TikTok routers under `web/backend/app/shop/`

Auth is an API key in `Authorization: Bearer`. Signup and password login return that key. Several workspace routes use optional auth and fall back to an anonymous organization named from client IP and `X-Narna-Device`.

## Data

Local audit database: SQLite at `/tmp/narna-os.db`. Tenant files: `/tmp/narna-os-tenants`.

Workspace data for sessions, skills, companies, workflows, knowledge, members, and audit events is stored per organization workspace. No Alembic migration tree was found in this checkout. Schema is created by the application database layer.

## AI

- Model catalog: `GET /v1/agent/models/catalog`
- Ask: `POST /v1/agent/ask`
- Stream: `POST /v1/agent/ask/stream`
- Runtime: `uap.narna_agent.NarnaAgent`
- Company delegation starts a workforce run
- Workflows call the same Ask runtime

Local catalog for a new account: `liveAvailable=false`. Production catalog for a new account: live, two hosted models, including Gemini.

## Connections

`src/uap/universal_connect/manifests.py` defines 21 connectors: Gmail, Drive, Calendar, Docs, Sheets, Outlook, OneDrive, Microsoft Calendar, Teams, Excel, SharePoint, Slack, Notion, Linear, Asana, HubSpot, Salesforce, Trello, Shopify, WooCommerce, Meta.

On both local and production catalogs for a new audit account:

- 17 OAuth connectors: `needs_operator_credentials`
- Trello, Shopify, WooCommerce: `disconnected`
- Meta: `managed_in_shop`

## Workers, storage, deployment

- Job tick routes exist. The local audit API had `NARNA_DISABLE_JOB_WORKER` set.
- Production health reported Redis ok. Local health reported Redis not configured.
- Production deploy source remains `main`. This audit branch is not deployed.

## What this inventory does not claim

A route, button, or API path in this list is not evidence that the business action works. Status for each tested function is in `02-FEATURE-REGISTRY.md`.
