# NARNA Universal Connect architecture

**Date:** 2026-12-20  
**Code:** `src/uap/universal_connect/`, `web/backend/app/connect_api.py`

## Flow

Provider manifest → OAuth manager → encrypted vault → action runtime → Ask toolbelt → audit log.

Shop adapters remain a separate stack for seller channels. `/app/connections` links to that workspace and does not copy shop tokens.

## Components

| Component | File | Responsibility |
| --- | --- | --- |
| Manifests | `manifests.py` | Versioned provider id, scopes, actions, and whether the connector is implemented. |
| Vault | `vault.py` | Per-workspace encrypted access and refresh tokens. Public APIs return account label and status only. |
| OAuth | `oauth.py` | Google authorization code with PKCE, 10-minute single-use state, refresh, and revoke. |
| Google API | `google_api.py` | Gmail, Drive, Calendar, and userinfo calls. |
| Runtime | `runtime.py` | Connection, scope, and approval checks before a provider call. |
| Audit | `audit.py` | Append-only activity without tokens or message bodies. |
| HTTP API | `connect_api.py` | Catalog, authorize, callback, test, disconnect, activity, and read actions. |

## Runtime use

`AgentToolbelt` registers `gmail_search`, `gmail_read`, `gmail_send`, `drive_search`, `drive_read`, `calendar_list`, and `calendar_create`. Chat, Agent mode, and AI Company workforce all construct `NarnaAgent`, so they share this toolbelt.

Read tools are action level 2. Send and calendar create are level 3 and pass the existing approval gate. The HTTP action endpoint never sets `approved`, so it cannot send mail or create events.

## MCP

NARNA remains an MCP server. There is still no MCP client and no user-managed MCP server gateway. Adding one is a later phase and must extend the existing MCP module rather than create a parallel runtime.

## Not in this release

Microsoft 365, Slack, Notion, HubSpot, Salesforce, Shopify, Docs, and Sheets are catalog rows with status `not_available`. They do not start OAuth and do not report a connection.
