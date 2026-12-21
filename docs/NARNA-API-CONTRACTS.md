# NARNA API contracts used by `/app`

**Date:** 2026-12-20

All module calls send the account bearer key. Workspace calls also send `X-Narna-Device`.

| Action | Method and path |
| --- | --- |
| Model catalog | `GET /v1/agent/models/catalog` |
| Chat | `POST /v1/agent/ask/stream`, then `POST /v1/agent/ask` |
| List agents | `GET /v1/agent/skills` |
| Create agent | `POST /v1/agent/skills` with `name` and `body` |
| Agent instructions | `GET /v1/agent/skills/{skillId}/markdown` |
| Delete agent | `DELETE /v1/agent/skills/{skillId}` |
| Agent templates | `GET /v1/agent/templates` and `POST /v1/agent/templates/{templateId}/install` |
| List companies | `GET /v1/companies` |
| Create company | `POST /v1/companies` with `templateId` or `name`, `about`, and `departments` |
| Company snapshot | `GET /v1/companies/{companyId}` |
| Add objective | `POST /v1/companies/{companyId}/objectives` |
| Delegate | `POST /v1/companies/{companyId}/delegate` |
| List workflows | `GET /v1/agent/workflows` |
| Create workflow | `POST /v1/agent/workflows` with `name` and `steps` |
| Run workflow | `POST /v1/agent/workflows/{workflowId}/run` |
| List or search knowledge | `GET /v1/agent/knowledge/documents` |
| Save knowledge text | `POST /v1/agent/knowledge/documents` |
| Upload knowledge file | `POST /v1/agent/knowledge/upload` |
| Delete knowledge | `DELETE /v1/agent/knowledge/documents/{docId}` |
| Connections | Existing `/v1/connect/*` routes |
| Account | `GET /v1/auth/me` |
| Usage | `GET /v1/billing/status` |

Delete knowledge returns 404 when the document is missing or the caller cannot read it.
