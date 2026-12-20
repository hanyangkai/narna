# Company Data Model

Stored in the tenant workspace, not a new SQL schema.

## CompanyTemplate

Code-defined in `uap.company_templates`. Versioned. Immutable at runtime.

## CompanyInstance

`.uap/companies/{companyId}.json`

Fields: identity, template id/version, CEO, departments, assignments, reporting lines, KPIs, objectives, delegations, approval policies.

## Related existing stores

- Department
- Skill / agent assignment
- Goal / KPI text
- Task
- Workforce run
- Approval
- Cost ledger
- Org profile

Tenant isolation follows the existing device/org workspace mapping. Company ids from tenant A are not readable from tenant B.
