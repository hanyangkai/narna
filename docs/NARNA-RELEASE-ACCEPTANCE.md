# NARNA Universal Connect release acceptance

**Date:** 2026-12-20  
**Decision:** Not accepted for production. The multi-platform connect path is implemented and tested against local stand-ins. A user cannot yet complete a live Connect → Use chain because operator credentials and a live model key are unset, and this branch is not deployed.

## Acceptance chain

| Step | Result |
| --- | --- |
| Connect | OAuth and credential code paths exist for the catalog providers. Without operator credentials the UI and API refuse to start OAuth and do not mark the account connected. |
| Authorize selected permissions | Read and read-write scope sets are implemented where the provider has write actions. |
| Discover tools | `/v1/connect/tools` and the Ask toolbelt list connector tools. Connected MCP servers add their discovered tools. |
| Use | Read actions call the provider when a verified account exists. A live chat read was not run. |
| Execute | Write actions require write scope and approval. The HTTP action endpoint does not send, post, or update. |
| Audit | Connection, action, MCP, and webhook events are listed on `/app/connections`. |

## `/app`

Connections is in the workspace sidebar. Chat can show connector tool results and a Connect link. This release does not claim Claude or Grok parity.

## Deploy

This branch is not on `main` and is not on narna.org. Deploy only after the stacked pull requests merge and the operator sets provider credentials, `NARNA_APP_ORIGIN`, `UAP_WORKSPACE_KEY`, and a live model key.

## Remaining work

- Provide operator OAuth credentials and complete one live connection.
- Provide a live model key and confirm chat calls a connector tool with the connected account.
- Register provider webhooks if automatic sync is required. The inbox accepts signed events now; it does not create provider subscriptions.
- Merge the existing stacked branches before any production deploy.
