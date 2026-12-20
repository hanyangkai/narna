# NARNA OAuth and credential security

**Date:** 2026-12-20  
**Scope:** Universal Connect OAuth, credential connectors, MCP tokens, and webhook secrets. Older Ask OAuth and shop channel OAuth are separate.

## Google flow

1. The signed-in org requests `/v1/connect/{id}/authorize` with `read` or `read_write`.
2. If `NARNA_GOOGLE_CLIENT_ID` and `NARNA_GOOGLE_CLIENT_SECRET` are missing, the API returns HTTP 409 and does not create a connection. `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` and the older `GMAIL_CLIENT_ID` pair are accepted fallbacks.
3. The server stores a single-use state for 10 minutes, including an encrypted PKCE verifier, workspace path, requested scopes, and redirect URI.
4. Google is asked for offline access with `prompt=consent` and `code_challenge_method=S256`.
5. The callback exchanges the code with the verifier, then calls Google userinfo. The account is stored only after that identity call succeeds.
6. Access token, refresh token, expiry, and scopes are encrypted before they are written to `{workspace}/.uap/connect/accounts.json`.

## Encryption

Universal Connect always encrypts tokens with Fernet. The key is `UAP_WORKSPACE_KEY`, or `NARNA_CONNECT_KEY`, or a generated key in `{UAP_TENANT_ROOT}/.connect-key` with mode `0600`. Production should set `UAP_WORKSPACE_KEY` so the key is not only on local disk.

Catalog, account, test, and activity responses omit tokens. Audit rows omit token fields and message bodies.

## Isolation

Each org API key maps to `tenant_workspace(org.id)`. A second org cannot read the first org's catalog accounts. Connect routes require a valid org API key. The OAuth callback is unauthenticated by design and accepts only an unused, unexpired state.

## Refresh and revoke

Before a provider call, an access token within 60 seconds of expiry is refreshed. A failed refresh marks the account `error` and asks the user to reconnect.

Disconnect posts the refresh or access token to Google revoke, then deletes the local record. If Google revoke fails, the local record is still deleted and the response includes `revokeError`.

## Remaining risks

- Ask prototype OAuth in `src/uap/oauth_connectors.py` is unchanged: no PKCE, optional plaintext storage, and no refresh.
- BYOK model keys remain plaintext JSON on the organization row.
- The browser still stores the org API key in `localStorage`.
- `NARNA_CONNECT_GOOGLE_ORIGIN` redirects Google HTTP calls to another origin. `NARNA_CONNECT_HTTP_ORIGIN` does the same for the other providers and for MCP tests. Do not set either variable in production.
- Trello, Shopify, and WooCommerce credentials are verified with a live provider call before storage. WooCommerce store URLs must be public HTTPS hosts.
- MCP bearer tokens are encrypted in `mcp-servers.json`. The catalog returns server name, URL, and tool names only.
- Webhook secrets are stored as a SHA-256 hash. The plaintext secret is returned only when it is created or rotated.
- Slack and Salesforce revoke is attempted on disconnect. Other providers remove the local credential and report that no revoke call was made.
