# NARNA `/app` and Universal Connect implementation status

**Date:** 2026-12-20  
**Branch:** `cursor/narna-universal-connect-c97e`

## Working now

| Item | Status | Evidence |
| --- | --- | --- |
| `/app` chat shell | Implemented on this branch line | Existing Ask stream, sessions, three modes |
| Connections center | Implemented | `/app/connections`, catalog API |
| Connector vault | Implemented | Encrypted `accounts.json`, tokens omitted from API |
| Google OAuth start | Implemented, blocked without operator credentials | HTTP 409 with missing env names |
| Gmail, Drive, Calendar actions | Implemented in code | `tests/test_universal_connect.py` against a local Google stand-in |
| Chat and agent tool registration | Implemented | `gmail_search` and related tools on `AgentToolbelt` |
| Write approval | Implemented | HTTP action endpoint returns `approval_required`; Ask level 3 gate holds `gmail_send` and `calendar_create` |
| Live Google account | Not verified | No Google OAuth client credentials in the environment |
| Live model reply in `/app` | Not verified | No Gemini or OpenRouter key in the local `/app` environment |

## Not implemented

- Google Docs and Sheets actions
- Microsoft 365, Slack, Notion, Trello, Linear, HubSpot, Salesforce, Shopify
- MCP client or user-managed MCP servers
- Per-agent connector grants beyond the existing skill tool list and approval gate
- Background sync and webhooks for Google
- Production deploy of this branch

## Operator requirements for a live Gmail connection

1. Create a Google Cloud OAuth client.
2. Enable Gmail API, Drive API, Calendar API, and the userinfo scope.
3. Set `NARNA_GOOGLE_CLIENT_ID` and `NARNA_GOOGLE_CLIENT_SECRET`.
4. Register the callback `https://<api-host>/v1/connect/oauth/callback`, or set `NARNA_CONNECT_REDIRECT` to that exact URI.
5. Set `NARNA_APP_ORIGIN` to the web origin so the callback returns to `/app/connections`.
6. Set `UAP_WORKSPACE_KEY` in production.
7. Configure a live model key before expecting chat to call the tools.
