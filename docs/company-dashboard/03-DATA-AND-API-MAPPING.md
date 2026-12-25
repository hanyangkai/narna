# Data and API mapping

| UI action | API |
| --- | --- |
| List companies | `GET /v1/companies` |
| Open company | `GET /v1/companies/{companyId}` |
| Create company | `POST /v1/companies` |
| Edit company | `PATCH /v1/companies/{companyId}` |
| Delete company | `DELETE /v1/companies/{companyId}` |
| Add department | `POST /v1/companies/{companyId}/departments` |
| Rename department, set lead, assign agents | `PATCH /v1/companies/{companyId}/departments/{departmentId}` |
| Remove department | `DELETE /v1/companies/{companyId}/departments/{departmentId}` |
| CEO chat | `POST /v1/companies/{companyId}/objectives` then `POST /v1/companies/{companyId}/delegate` |
| Move task | `PATCH /v1/agent/tasks/{taskId}` with `open`, `active`, `blocked`, or `done` |
| Create workspace task | `POST /v1/agent/tasks` |
| Approve or deny | `POST /v1/agent/approvals/{id}/approve` or `/deny` |
| Activity | `GET /v1/agent/audit` |
| Run workflow | `POST /v1/agent/workflows/{id}/run` |
| Connections | `GET /v1/connect/catalog` |
| Knowledge search | `GET /v1/agent/knowledge/documents` |
| Usage | `GET /v1/agent/costs` |

Company task boards only include tasks linked to that company's delegations. A manually created workspace task is stored, and the UI says so when it is not yet linked to the company.
