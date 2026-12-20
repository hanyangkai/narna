# NARNA Universal Connect release acceptance

**Date:** 2026-12-20  
**Decision:** Not accepted for production. The foundation and the Google action path are implemented and tested against a stand-in. A user cannot yet complete the live Connect → Use chain.

## Acceptance chain

| Step | Result |
| --- | --- |
| Connect Gmail with OAuth | Code path exists. Blocked here because Google client credentials are unset. The UI and API refuse to start and do not mark the account connected. |
| Authorize selected permissions | Read and read-write scope sets are implemented. |
| Discover tools | `/v1/connect/tools` and the Ask toolbelt list the Google tools. |
| Use: chat reads mail | Tool and API can read mail when a token exists. A live chat read was not run. |
| Execute: send mail | Requires write scope and approval. Unapproved send does not call Gmail. |
| Audit | Connection and action events are listed on `/app/connections`. |

## `/app`

Connections is in the workspace sidebar. Chat, Agent, and AI Company modes were already present. This release does not re-score visual quality and does not claim Claude or Grok parity.

## Deploy

This branch is not on `main` and is not on narna.org. Deploy only after the stacked pull requests merge and the operator sets Google OAuth credentials, `NARNA_APP_ORIGIN`, `UAP_WORKSPACE_KEY`, and a live model key.

## Remaining work

**P0**

- Provide Google OAuth credentials and complete one live Gmail connection.
- Provide a live model key and confirm chat calls `gmail_search` with the connected account.
- Merge the existing stacked branches before any production deploy.

**P1**

- Per-agent connector grants.
- Docs and Sheets.
- Show connector tool results and the connect prompt inside the chat transcript.

**P2**

- Microsoft 365, Slack, Notion.
- MCP client on the existing MCP module.

**P3**

- HubSpot, Salesforce, Shopify, and the remaining catalog.
