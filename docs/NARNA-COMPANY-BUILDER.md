# Company Builder

## Hire

1. Open `/companies`.
2. Inspect a template at `/companies/:templateId`.
3. Deploy a deployable template. The instance is isolated to the current tenant workspace.
4. Continue in `/company`.

`POST /v1/companies` with `templateId` provisions departments, installs role skills, assigns agents, and creates KPI goals.

## Build

`/companies/build` creates a custom company with a name, industry, purpose, and department list. Custom companies use the same `CompanyStore` runtime as template companies.

## Customize

`PATCH /v1/companies/{id}` updates name, about, and industry on the instance. The published template is not modified.
