# NARNA Connections UX

**Date:** 2026-12-20  
**Route:** `/app/connections`  
**Also opens from:** `/app/integrations`

## What the page shows

- Search and category filter over the connector catalog.
- Status for each provider: connected, not connected, waiting for operator credentials, managed in the shop workspace, or connection error.
- OAuth connectors: connect with read access, and where the manifest allows it, connect with read and write.
- Trello, Shopify, and WooCommerce: credential fields and Verify and connect. The account appears only after the provider accepts the credential.
- For a stored account: account label, granted scopes, last use, test, reconnect or replace, and disconnect.
- MCP servers: name, public HTTPS URL, optional bearer token, discovered tool names, test, and disconnect.
- Webhook inbox: hook path and a secret shown once when it is created or rotated.
- Agent grants: an installed agent can be limited to selected connectors, including MCP servers.
- Recent activity from the workspace audit log.

The page does not show a connected account unless the API returns one. If operator client credentials are missing, Connect returns the missing variable names and the redirect URI. The account stays disconnected.

## Chat

When a live model calls a connector tool:

- A missing connection returns `not_connected` and `connectPath` `/app/connections`. The transcript shows a Connect link.
- A missing scope returns `insufficient_scope`.
- Send, post, calendar create, and contact update stop at the approval gate.

There is no live model key in the current local `/app` environment, so a chat turn cannot yet demonstrate a provider read in the browser. The tool path is covered by backend tests against local stand-ins.

## Shop channels

Facebook, Instagram, Zalo, Shopee, and the other shop channels stay in `/shop`. Connections reports Meta from connected shop pages and links there. It does not duplicate those connect forms.
