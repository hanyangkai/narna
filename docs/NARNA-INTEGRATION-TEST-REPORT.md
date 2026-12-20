# NARNA Universal Connect integration test report

**Date:** 2026-12-20  
**Command:** `PYTHONPATH=src python3 -m pytest web/backend/tests/test_universal_connect.py -q`  
**Result:** 4 passed

## What the tests proved

| Case | Result |
| --- | --- |
| Catalog without an API key | 401 |
| Catalog without Google client credentials | Gmail `needs_operator_credentials`, Slack `not_available`, authorize 409 |
| OAuth start | Authorize URL includes PKCE `S256` and `access_type=offline` |
| Forged or reused state | Callback rejected |
| Token exchange and userinfo against a local stand-in | Account label `owner@example.com`, status `connected` |
| Token storage | Raw access and refresh tokens absent from the vault file and catalog JSON |
| Tenant isolation | Second org sees no accounts |
| Gmail search, Drive read, Calendar list | Returned stand-in data through `/v1/connect/actions/...` |
| Gmail send from the HTTP action endpoint | Not sent |
| Approved runtime send | Stand-in accepted the message |
| Disconnect | Local account removed and stand-in revoke returned success |
| Agent tool without a connection | `not_connected` |

The stand-in is a test server. It is not a Google account and it is not used by the running app.

## Not tested live

- Google consent screen and real token exchange
- Real Gmail, Drive, or Calendar data
- Chat turn that calls a connector tool, because the local `/app` API has no live model key
- Provider revoke against Google

## Frontend

`npm test`: 10 passed. `tsc -b`: passed.
