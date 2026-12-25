# NARNA Universal Connect audit

**Date:** 2026-12-20  
**Branch basis:** `cursor/narna-app-ui-refinement-c97e`  
**Scope:** Existing connection, OAuth, MCP, credential, and `/app` surfaces before the Universal Connect foundation.

## What already existed

NARNA did not have one connection system. Several stacks stored credentials and reported readiness differently.

| Stack | Location | What it does |
| --- | --- | --- |
| MCP server | `web/backend/app/mcp_http.py`, `src/narna/mcp_tools.py` | Exposes NARNA tools to outside MCP clients. It does not call other MCP servers. |
| Ask OAuth prototype | `src/uap/oauth_connectors.py` | Starts Google and other OAuth flows and stores one token string. No PKCE, no refresh, optional plaintext storage. |
| Ask connector sync | `src/uap/connector_sync.py` | One snapshot request after a token exists. Not a tool the chat runtime can call. |
| Decision OS Connect | `src/uap/connect.py` | File registry. Probe succeeds when config is present. |
| Shop channels | `web/backend/app/shop/channels/` | Facebook, Instagram, Zalo OA, Threads. |
| Marketplaces and TikTok Shop | `shop/channels/marketplace/`, `shop/channels/tiktok_shop/` | Shopee, Lazada, TikTok Shop. |
| Commerce connector SDK | `web/backend/app/shop/commerce/` | Catalog over shop adapters. Gmail and Drive were pending and unavailable. |
| `/app` Integrations | `AppWorkspace.tsx` | A link to the shop workspace. No account manager. |

## Reused

- Org API key auth and per-org tenant directories.
- Ask runtime `NarnaAgent` and `AgentToolbelt`, including the approval gate for level 3 tools.
- Shop channel adapters stay the source of shop connections. Universal Connect does not replace them.
- Existing MCP server stays the MCP implementation. This change does not add a second MCP runtime.

## Gaps that blocked the acceptance chain

1. Chat tools could not read Gmail, Drive, or Calendar.
2. Ask OAuth callback was unauthenticated and trusted `state` without expiry or PKCE.
3. Tokens could be stored in plaintext when `UAP_WORKSPACE_KEY` was unset.
4. Disconnect deleted a local file and did not revoke the provider token.
5. `/app` had no Connections center and no honest disconnected state for workspace apps.

## What this release adds

`src/uap/universal_connect/` and `/v1/connect` implement one vault, one Google OAuth flow, and real Gmail, Drive, and Calendar actions. Pending providers stay listed as not available. A live Google connection still requires operator OAuth credentials, which were not present in the implementation environment.
