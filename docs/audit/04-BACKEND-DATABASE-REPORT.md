# Backend and database report

Local API: `http://127.0.0.1:8040`. Database: SQLite. Production API checks are identified separately.

Raw runner output: `docs/audit/evidence/api-results.json`. Corrections: `docs/audit/evidence/corrections.json`.

Backend pytest on this branch: 661 passed, 0 failed. Command: `PYTHONPATH=/tmp/narna-os/src python3 -m pytest tests -q` from `web/backend`. Pytest uses its own temporary database and mock shop mode. It is code-level evidence, not a substitute for the live UI checks.

## Verified live behaviors

- Health returned ok and database ok, locally and on production.
- Signup, login, and `GET /v1/auth/me` worked.
- Invalid API keys returned 401.
- Conversation create, append, search, rename, archive, and delete persisted. A deleted session then returned 404.
- Agent create rejected an empty body, then created, listed, and read instructions.
- Company create, rename, objective, reread, and missing-id 404 worked.
- Workflow create rejected empty input, then saved.
- Knowledge ingest, search, and delete worked. Empty ingest returned 400.
- Uploading `audit.txt` through the knowledge upload API succeeded.
- Billing status and members list returned 200 for a signed-in account.
- Owner audit log contained company, workflow, and knowledge events.
- A second signed-in account received 404 for the first account's session, company, document delete, agent delete, and workflow run.

## Partial or misleading backend results

- Company delegation returned 200 and created one open task per department. Department assignees were the Operations Manager skills.
- Local workflow run returned 200 and status `done` with a no-model fallback answer.
- Local Ask returned 200 with the same fallback.
- Company delete returned 405.
- Knowledge search used `local-hash` embeddings.

## Authentication gap

`GET /v1/agent/sessions` with no API key returned 200 locally and on production.

The same unauthenticated pattern locally allowed company create and list, and skill create and list. Production unauthenticated reads returned 200 for sessions, companies, skills, knowledge documents, workflows, and workspace export. Connect catalog, billing status, and `/v1/auth/me` correctly returned 401 without a key.

Anonymous workspace selection uses client IP and optional `X-Narna-Device`. A request with a different device header did not see the company created with no device header. An anonymous caller could not read a signed-in session by id.

## Not verified

Concurrent writes, forced database failure, webhook signatures against live providers, and production migrations against a live schema dump were not executed. No migration directory was found to compare.
