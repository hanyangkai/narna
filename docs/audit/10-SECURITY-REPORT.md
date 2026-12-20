# Security report

No customer data was used. Audit accounts were throwaway addresses. Secrets are not recorded in these reports.

## Findings

### P1 — Unauthenticated workspace access and export

Requests without an API key can reach workspace routes. Locally and on production, `GET /v1/agent/sessions` returned 200. Production also returned 200 without a key for companies, skills, knowledge documents, workflows, and `GET /v1/agent/workspace/export`. The export body was a zip.

The anonymous organization is derived from client IP and optional `X-Narna-Device`. That header is chosen by the client. This is not account authentication.

Signed-in isolation held for the checked records: another account and an anonymous caller could not read a signed-in session id.

### P1 — Production OAuth operator credentials missing

Production Connections cannot start Google or the other OAuth providers. The catalog reports missing client id and secret. This blocks Gmail, Drive, and the other OAuth business scenarios.

### P2 — OAuth redirect URI scheme

The production Gmail authorize error reported redirect URI `http://api.narna.org/v1/connect/oauth/callback`.

### Controls that held in this audit

- Invalid API key: 401
- Connect catalog, billing status, and `/v1/auth/me`: 401 without a key
- Unknown OAuth state: rejected
- Invalid Shopify credential: rejected
- Cross-account session, company, knowledge, agent, and workflow access: 404
- Settings page did not display secret values

## Not verified

Role changes inside one workspace, live webhook signatures, credential encryption at rest, production rate-limit thresholds, and account deletion were not fully tested. Local rate limiting did return 429 during the UI audit.
