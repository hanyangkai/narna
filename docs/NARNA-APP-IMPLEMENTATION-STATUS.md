# NARNA `/app` and Universal Connect implementation status

**Date:** 2026-12-20  
**Branch:** `cursor/narna-universal-connect-c97e`

## Working now

| Item | Status | Evidence |
| --- | --- | --- |
| `/app` chat shell | Implemented on this branch line | Existing Ask stream, sessions, three modes |
| Connections center | Implemented | `/app/connections` lists Google, Microsoft, Slack, Notion, Linear, Asana, HubSpot, Salesforce, Trello, Shopify, WooCommerce, and Meta shop status |
| Connector vault | Implemented | Encrypted `accounts.json`, tokens omitted from API |
| OAuth start | Implemented, blocked without operator credentials | HTTP 409 with the missing env names for that provider |
| Provider actions | Implemented in code | Gmail, Drive, Calendar, Docs, Sheets, Outlook, OneDrive, Microsoft Calendar, Teams, Excel, SharePoint, Slack, Notion, Linear, Asana, HubSpot, Salesforce, Trello, Shopify, WooCommerce |
| Credential connectors | Implemented | Trello, Shopify, and WooCommerce store a credential only after a live provider call succeeds |
| MCP servers | Implemented | A server is stored only after `initialize` and `tools/list` succeed |
| Webhook inbox | Implemented | A posted event is recorded only when `X-Narna-Hook-Secret` matches. Creating a secret does not subscribe a provider |
| Per-agent grants | Implemented | `/v1/connect/grants` and the Connections page. No saved grant means every connector is allowed |
| Chat tool results | Implemented | Assistant turns show tool name, account, failure text, and a Connect link for `not_connected` |
| Write approval | Implemented | HTTP actions never approve writes. Ask level 3 holds send, calendar create, Slack post, and HubSpot update |
| Live provider account | Not verified | No Google, Microsoft, Slack, or other operator client credentials in the environment |
| Live model reply in `/app` | Not verified | No Gemini or OpenRouter key in the local `/app` environment |

## Not done

- Automatic provider webhook subscriptions, such as Google Drive watch channels
- Background sync of connected accounts
- Production deploy of this branch
- A live Connect → Use run against a real provider and a live model

## Operator requirements

1. Set the client id and secret for each OAuth provider the workspace should offer. Google uses `NARNA_GOOGLE_CLIENT_ID` and `NARNA_GOOGLE_CLIENT_SECRET`. Microsoft uses `NARNA_MICROSOFT_CLIENT_ID` and `NARNA_MICROSOFT_CLIENT_SECRET`. The other OAuth providers use the `NARNA_<PROVIDER>_CLIENT_ID` and `NARNA_<PROVIDER>_CLIENT_SECRET` names shown on the connector card.
2. Enable the provider APIs and scopes listed in the connector manifest.
3. Google connectors reuse `https://<api-host>/v1/auth/oauth/google/callback`. Register `https://<api-host>/v1/connect/oauth/callback` for Microsoft, Slack, Notion, and the other non-Google OAuth apps.
4. Set `NARNA_APP_ORIGIN` to the web origin so the callback returns to `/app/connections`.
5. Set `UAP_WORKSPACE_KEY` in production.
6. Configure a live model key before expecting chat to call the tools.
7. Trello can use `NARNA_TRELLO_API_KEY`, or the user can paste the API key with the token.
