# NARNA Hybrid AI Company Architecture

NARNA is evolving from an agent-first workspace into a Hybrid AI Company Platform: hire a ready-made company, or build a custom one, then operate it under existing permissions.

This is an evolution. Ask, Work, Studio, Govern, Shop, Agent Runtime, ADQA, and UGS stay in place.

## Layers

1. **Platform foundation** — identity, tenant workspace, `NarnaAgent`, model routing, BYOK, skills, memory, ADQA, UGS, connectors, billing, audit.
2. **AI Company engine** — template registry, company instances, departments, role assignments, AI CEO delegation.
3. **AI Company products** — first deployable product is **AI Growth Company**. Other catalog cards are inspect-only until they have a real runtime.
4. **Business operations** — Social, Commerce, CRM stay in Nana Shop and are linked from the command center. They are not duplicated.

## Reuse rule

Company deploy writes into existing stores:

- `DepartmentStore`
- `SkillStore` via role template install
- `GoalStore`
- `OrgProfileStore` when the workspace profile is empty
- `TaskStore` and `WorkforceStore` when the AI CEO delegates

Company templates are code-defined and versioned. Instances live under `.uap/companies/` in the tenant workspace.

## Honesty

- AI is not a legal entity.
- Catalog cards that are not deployable say so.
- Command center metrics come from persisted tasks, approvals, and the cost ledger.
- Cost figures are estimates unless a provider reports actuals.
