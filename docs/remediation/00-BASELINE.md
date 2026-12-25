# Remediation baseline

Recorded before any product fix. This file is the pre-fix record for Phase 0.

## Source

| Item | Value |
| --- | --- |
| Remediation branch | `cursor/narna-post-audit-remediation-c97e` |
| Branch base | `origin/main` |
| Main commit | `d2a373aeb8e85cb7df9b211bcd9ab18332067171` |
| Main subject | Connect the workspace to the remaining platforms without faking success. |
| Audit branch | `cursor/narna-functional-audit-c97e` |
| Audit commit | `e7fbd8c77f31831f432041c25b979a1d4341fbce` |
| Audit PR | https://github.com/hanyangkai/narna/pull/83 |
| Audit PR base | `cursor/narna-ai-os-modules-c97e` |
| Production API | https://api.narna.org |
| Production web | https://narna.org |

`main` is an ancestor of the audit branch. The audit branch is not identical to `main`: the comparison `origin/main...cursor/narna-functional-audit-c97e` is 86 files, 7779 insertions, and 217 deletions. The anonymous workspace fallback exists on both `main` and the audit branch. Production deploys from `main`, and the same unauthenticated responses were reproduced on production.

The requested branch name `fix/narna-post-audit-remediation` was not used. This run requires `cursor/<descriptive-name>-c97e`.

PR #83 was not modified, closed, or merged.

## Audit baseline kept unchanged

From `docs/audit/results.json` on the audit branch:

- Total features: 138
- VERIFIED: 27
- IMPLEMENTED: 37
- PARTIAL: 36
- BROKEN: 1 (`SEC-002`)
- UI_ONLY: 0
- BLOCKED: 26
- NOT_IMPLEMENTED: 11

Those counts stay the acceptance baseline. This remediation branch starts from `main`, so it does not copy or overwrite the audit reports.

## Reproduction

Local API for this baseline: `http://127.0.0.1:8051`, started from commit `d2a373a`, SQLite database `/tmp/narna-remediation-run/base.db`.

| Request | Local `main` | Production |
| --- | --- | --- |
| `GET /v1/agent/sessions` with no credential | 200, empty session list | 200 |
| `GET /v1/agent/workspace/export` with no credential | 200, `application/zip`, 492 bytes, members `org-members.json` and `export-manifest.json` | 200 |
| `GET /v1/agent/sessions` with only `X-Narna-Device` | 200 | not repeated |
| `GET /v1/agent/sessions` with an invalid Bearer key | 200, treated as anonymous | not repeated |
| `GET /v1/agent/sessions` with forged `X-Workspace-Id`, `X-Org-Id`, `X-User-Id` | 200 | not repeated |
| `GET /v1/companies` with no credential | 200 | not repeated |
| `GET /v1/agent/knowledge/documents` with no credential | 200 | not repeated |
| `GET /v1/auth/me` with no credential | 401 | 401 |
| Signed-in session read by id with no credential | 404 | previously 404 in the audit |
| Owner reads own session with the signup key | 200 | not repeated |
| `GET /v1/quality/summary` | 404, route absent on `main` | 404 |
| `GET /v1/health` | 200 | previously healthy |

Anonymous callers did not receive a signed-in user's session by id. The defect is that a missing or invalid credential still opens an anonymous workspace and can export that workspace. The server derives that workspace from the client IP and the client-controlled `X-Narna-Device` header. If that device header matches a stored member binding, `_resolve_ask_org` can also open the bound organization without an API key.

## Current behavior

- User sign-in is email/password or signup. The server returns a `uap_live_` API key. The web app stores that key and sends `Authorization: Bearer`.
- There is no JWT and no server session cookie for workspace APIs. The login credential in this product is the API key issued after account authentication.
- `get_org_optional` returns no organization when the key is missing or invalid. Workspace handlers then call `_resolve_ask_org`, which creates or reuses `anon_<hash(ip:device)>`.
- Permission checks treat a present organization API key as an organization credential. A member key is not checked against the member role on those workspace routes.
- `POST /v1/agent/sessions` already requires a valid key. `GET /v1/agent/sessions` and `GET /v1/agent/workspace/export` do not.
- Quality Center exists on the audit branch at `/admin/quality` and `GET /v1/quality/summary`. The summary returns 404 unless `NARNA_QUALITY_TOKEN` matches `X-Narna-Quality-Token`. That code is not on `main`.

## Expected behavior

- User-facing workspace APIs reject missing, malformed, and invalid credentials with 401.
- IP address and `X-Narna-Device` are not identity.
- The workspace comes from the authenticated credential and a server-side membership check.
- Export requires authentication and export authorization on the server.
- A user cannot read or export another user's workspace.
- Signed-in access to the caller's own workspace continues to work.
- Quality diagnostics stay unavailable to ordinary users.

## Risks

- Existing tests and the older Ask/Studio pages call workspace APIs with only a device header. Those calls must start sending the login credential.
- Invited members currently join with a device header and no account key. After the fix, join and organization switch must use the authenticated account.
- Member API keys must not receive owner permissions.
- `POST /v1/agent/jobs/tick` currently runs for an anonymous workspace. After the fix it requires the workspace credential. The separate ops route `POST /v1/agent/jobs/tick-all` already requires `UAP_JOBS_TICK_SECRET`.
- This branch is based on `main`. The later unmerged product branches still contain the same anonymous fallback until this fix is merged forward.
- No production deploy is part of this phase.

## Secrets and external dependencies

No new secret is required to close the anonymous workspace hole. Workspace access continues to use the existing account API key.

Still missing for later phases, and not invented here:

- Google OAuth client credentials for Gmail and Drive
- Other connector operator credentials previously recorded as `needs_operator_credentials`
- `NARNA_QUALITY_TOKEN` if Quality Center is later deployed
- `UAP_JOBS_TICK_SECRET` for the all-tenant job tick

## Test status before the fix

- Local reproduction above was executed on `main` at `d2a373a`.
- Production probes above were executed against `https://api.narna.org`.
- The independent audit backend suite on the audit branch previously recorded 661 passed. That suite was not rerun as a claim about this `main` commit.
