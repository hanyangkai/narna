# NARNA domain model

**Date:** 2026-12-20

The current system is a modular monolith. Organization rows live in the API database. Workspace records for chat, agents, companies, workflows, knowledge, and connectors live in the tenant workspace for that organization.

| Domain | Current records | Owner check |
| --- | --- | --- |
| Identity | Organization, API key, email, plan | Bearer API key |
| Chat | Agent session, message | Tenant workspace plus session id |
| Agent | Skill, skill markdown, template install | `workspace.read` / `workspace.write` / `agent.control` |
| Company | Company snapshot, department, objective, task, workforce run | Company id inside the tenant workspace |
| Workflow | Workflow, nodes, runs, outputs | Workflow id inside the tenant workspace |
| Knowledge | Document, chunks, visibility | `knowledge.write` and document visibility |
| Memory | Scoped memory rows | Separate from knowledge documents |
| Connection | Connector manifest, connected account, grant, activity | Encrypted account store; tokens omitted from responses |
| Commerce | Shop, channels, inbox, catalog, orders where the shop APIs exist | Same account key; Social business stays inactive until a channel is connected |
| Governance | Approval, audit event | Server-side permission check |
| Billing | Plan, period usage | `/v1/billing/status` |

Knowledge deletion removes a document only when the caller can read it. Another tenant or device cannot delete it.

This map describes the stores the app uses now. It is not a new schema.
