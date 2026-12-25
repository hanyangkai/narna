# Security fix report

Phase 1 result for the workspace authorization defect reproduced in `docs/remediation/00-BASELINE.md`.

This report covers the local remediation branch only. Production was not deployed.

## Scope

- Branch: `cursor/narna-post-audit-remediation-c97e`
- Base: `main` at `d2a373aeb8e85cb7df9b211bcd9ab18332067171`
- Audit record left unchanged: PR #83, branch `cursor/narna-functional-audit-c97e` at `e7fbd8c77f31831f432041c25b979a1d4341fbce`

## What was wrong

Workspace handlers used `get_org_optional`. A missing or invalid API key became an anonymous organization named from the client IP and `X-Narna-Device`. A device header could also select a bound organization. `GET /v1/agent/workspace/export` returned a zip in that state.

Before the fix, both local `main` and `https://api.narna.org` returned 200 for anonymous session listing and anonymous export.

## What changed

- Workspace resolution now requires the account credential issued at signup or login. That credential is validated on the server. Missing, malformed, invalid, and inactive member credentials return 401.
- IP address, `X-Narna-Device`, `X-Workspace-Id`, `X-Org-Id`, and `X-User-Id` are not used as identity or workspace ownership.
- The active workspace comes from the authenticated account and a server-side membership record. A joined member can switch only to an organization where that account is an active member.
- Role checks use the authenticated account role. A viewer can read and cannot write or export. Export still requires `member.manage` and writes a `workspace.exported` audit event.
- Studio artifact downloads send the signed-in credential. They no longer rely on the device header.
- Existing workspace tests now sign in instead of calling the API with only a device header. No test was removed or relaxed to hide the defect.

The product has no JWT or session cookie. The user-facing login credential remains the API key issued after account authentication. This phase did not replace that login model. A client-supplied key is accepted only after the server matches its hash to an active account.

## Security regression

Command: `python3 -m pytest tests/test_workspace_auth.py -q`

Included in the full backend run below. The dedicated cases cover:

1. Anonymous requests to workspace session, task, knowledge, company, member, organization, audit, and export APIs return 401.
2. Anonymous workspace export returns 401 and no zip.
3. Invalid and malformed credentials return 401.
4. Forged workspace headers return 401.
5. Forged user and device headers return 401.
6. A disabled member credential returns 401. Account API keys do not have an expiry field.
7. User B cannot read User A's session. The response is 404.
8. User B's export does not contain User A's session title or id.
9. `GET /v1/quality/summary` returns 404 and no audit payload. Quality Center is not on `main`. On the audit branch, the same route stays hidden unless `NARNA_QUALITY_TOKEN` matches.
10. A signed-in owner can list and export their own workspace, and the export is audited.
11. A viewer member key can read sessions and receives 403 for export and task creation.

## Local verification after the fix

Local API: `http://127.0.0.1:8051`, patched branch.

| Request | Result |
| --- | --- |
| Anonymous `GET /v1/agent/sessions` | 401 |
| Anonymous `GET /v1/agent/workspace/export` | 401 |
| Invalid Bearer key | 401 |
| Forged device and org headers on export | 401 |
| Anonymous companies and knowledge documents | 401 |
| Anonymous `GET /v1/auth/me` | 401 |
| `GET /v1/health` | 200 |
| Public `GET /v1/agent/templates` | 200 |
| Owner lists own sessions | 200 |
| Owner exports own workspace | 200 |
| Other user reads owner session | 404 |
| Owner reads own session | 200 |
| `GET /v1/quality/summary` | 404 |

Backend pytest on this branch: 669 passed, 0 failed.

Frontend: 10 tests passed, production build succeeded.

## Production

Production was not changed.

| Request | Result |
| --- | --- |
| `https://api.narna.org/v1/agent/sessions` with no credential | 200 |
| `https://api.narna.org/v1/agent/workspace/export` with no credential | 200 |

The production defect remains until the owner reviews this branch and approves a deploy.

## Remaining findings

- Production still serves the unauthenticated workspace behavior.
- Later unmerged branches, including the audit branch, still contain the old anonymous fallback until this fix is merged forward.
- There is no separate service-to-service credential for user workspace APIs. `POST /v1/agent/jobs/tick` now requires the workspace credential. `POST /v1/agent/jobs/tick-all` still requires `UAP_JOBS_TICK_SECRET`.
- Login still returns a long-lived API key. Key rotation, session expiry, and JWT were not added in this phase.
- AI execution can still report success from a fallback answer. That is Phase 2 and was not changed here.
- OAuth providers still need operator credentials. No credential was invented.

## Deploy

Not deployed. Not merged. Owner review is required before any production rollout.
