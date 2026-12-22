# Company Templates

`GET /v1/company-templates` returns the official catalog.

| Template | Deployable | Notes |
|---|---|---|
| `ai-growth-company` | yes | Research, Marketing, Content, Sales, Analytics |
| `ai-marketing-company` | no | Inspect only |
| `ai-sales-company` | no | Inspect only |

A template includes identity, departments, role template ids, KPIs, connectors, and approval notes. Role ids must exist in `uap.agent_templates`.

Deploy copies structure into a company instance. Later instance edits do not rewrite the template.
