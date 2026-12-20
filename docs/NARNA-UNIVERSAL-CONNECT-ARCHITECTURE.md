# NARNA Universal Connect architecture

**Date:** 2026-12-20  
**Code:** `src/uap/universal_connect/`, `web/backend/app/connect_api.py`

## Flow

Provider manifest → OAuth or credential check → encrypted vault → action runtime → Ask toolbelt → audit log.

Shop adapters remain a separate stack for seller channels. `/app/connections` reports Meta from connected shop pages and links to that workspace. It does not copy shop tokens.

## Components

| Component | File | Responsibility |
| --- | --- | --- |
| Manifests | `manifests.py` | Versioned provider id, scopes, actions, and credential fields. |
| Vault | `vault.py` | Per-workspace encrypted tokens and non-secret account meta such as shop domain or Salesforce instance URL. |
| OAuth | `oauth.py` | Authorization code flow, PKCE where the provider supports it, 10-minute single-use state, refresh, and revoke. |
| Providers | `providers.py`, `provider_api.py`, `google_api.py` | Real HTTP identity and action calls. |
| Credentials | `credentials.py` | Trello, Shopify, and WooCommerce verification before storage. |
| MCP | `mcp_servers.py` | User-managed MCP servers. Storage happens only after `tools/list`. |
| Webhooks | `hooks.py` | Per-workspace hook secret and inbound event recording. |
| Grants | `grants.py` | Optional per-agent connector allow lists. |
| Runtime | `runtime.py` | Connection, scope, and approval checks before a provider call. |
| Audit | `audit.py` | Append-only activity without tokens or message bodies. |
| HTTP API | `connect_api.py` | Catalog, authorize, callback, credentials, MCP, webhook, grants, test, disconnect, and read actions. |

## Runtime use

`AgentToolbelt` registers every connector tool from the manifests, plus tools discovered on connected MCP servers. Chat, Agent mode, and AI Company workforce share this toolbelt.

Read tools are action level 2. Send, post, calendar create, and contact update are level 3. An MCP tool is level 2 only when the server marked it read-only; otherwise it is level 3. The HTTP action endpoint never sets `approved`, so it cannot run a write.

A missing connection returns `not_connected` and `connectPath` `/app/connections`. The chat transcript shows that result and a Connect link.

## MCP

NARNA remains an MCP server at `/mcp`. The workspace can also add an external MCP server. The client requires a public HTTPS URL, calls `initialize` and `tools/list`, and stores the bearer token encrypted. A failed discovery stores nothing.

## Webhooks

The Connections page can create a hook path and a one-time secret. `POST /v1/connect/hooks/{hookId}` records an event only when the secret matches. This release does not register Google watch channels or other provider subscriptions.

## Honesty

A catalog row is not a live connection. Missing operator credentials leave the connector disconnected. An account is marked connected only after the provider verifies the token or credential.
