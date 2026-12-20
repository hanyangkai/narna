# NARNA Universal Connect integration test report

**Date:** 2026-12-20  
**Command:** `PYTHONPATH=src python3 -m pytest web/backend/tests/test_universal_connect.py web/backend/tests/test_universal_connect_providers.py -q`  
**Result:** 9 passed

## What the tests proved

| Case | Result |
| --- | --- |
| Catalog without an API key | 401 |
| Catalog without operator credentials | Gmail, Docs, Slack, and Outlook stay `needs_operator_credentials`. Slack is implemented. Authorize returns 409 |
| Google OAuth | PKCE `S256`, offline access, forged or reused state rejected |
| Google stand-in | Userinfo stores `owner@example.com`. Gmail search, Drive read, Calendar list, Docs search, and Docs read return stand-in data |
| Token storage | Raw access and refresh tokens absent from the vault file and catalog JSON |
| Tenant isolation | Second org sees no Google accounts and no MCP servers |
| Slack OAuth stand-in | Token exchange and `auth.test` store the account. Channel list returns `sales` |
| Shopify credential | A rejected token stores nothing. A verified shop stores `Huyen Co` and lists products |
| WooCommerce private URL | Rejected with HTTP 400. No account stored |
| MCP stand-in | Loopback URL rejected. `initialize` and `tools/list` store the server. The bearer token is absent from the API and the store file. A discovered read-only tool can be called |
| Webhook | Wrong secret returns 401. Matching secret records `webhook.received`. The secret is absent from activity |
| Write levels | `slack_send`, `outlook_send`, and `hubspot_update` are action level 3 |
| Gmail send from the HTTP action endpoint | Not sent |
| Approved runtime send | Stand-in accepted the message |
| Disconnect | Local account removed and stand-in revoke returned success |
| Agent tool without a connection | `not_connected` |
| Agent grant | A saved grant can allow Slack and deny Gmail |

The stand-ins are test servers. They are not live provider accounts and they are not used by the running app.

## Not tested live

- Real consent screens and token exchange
- Real provider data
- Chat turn that calls a connector tool, because the local `/app` API has no live model key
- Provider revoke against the live providers
- Provider webhook delivery from Google, Slack, or another platform

## Frontend

`npm test`: 10 passed. `tsc -b`: passed.
