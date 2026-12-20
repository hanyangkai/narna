# NARNA Product Roadmap 2027

**Status:** Adjusted after the P0 repository audit.  
**Date:** 2026-12-20  
**Markets:** Vietnam and international.  
**Rule:** each phase must leave a usable result. Phase order follows dependency, not a calendar promise.

## 1. Starting point

The repository already has:

- NARNA Ask, ADQA, Decision Memory, desktop, and cloud console
- Nana Shop with conversation, orders, CRM, shipping, and channel adapters
- A Social Commerce layer that wraps those adapters and refuses pending platforms

It does not yet have one intelligence core, one canonical data model, or one workspace. The roadmap therefore starts with foundations. It does not start by adding more named agents.

## 2. Four stages

### Stage A — Foundation and experience

Deliverables:

- P0 audit and architecture map (done in this document set)
- Canonical data model and honest connector contract
- Organization locale: language, currency, timezone
- Workspace shell that can open existing Ask and Shop surfaces

Commercial result: a business can see one workspace and the true status of each connection.

### Stage B — Social and commerce

Deliverables:

- Content studio and calendar on canonical content records
- Multi-channel publish with approval
- Unified inbox on stored conversations the platform actually authorized
- Catalog, orders, and inventory reading canonical records
- Commerce dashboard that shows missing cost as missing

Commercial result: a seller can run social and store operations in one shop without a second codebase.

### Stage C — Agent workforce and intelligence

Deliverables:

- Persistent agent tasks with checkpoint and retry
- Specialized business, social, commerce, and growth agents on the shared runtime
- Campaign intelligence from stored ads data
- Unified analytics
- Approval center tied to core governance

Commercial result: a request such as a 30-day business review produces a report from connected data and sends proposed changes to approval.

### Stage D — Global scale and enterprise

Deliverables:

- Additional international connectors after the SDK contract is stable
- Agency workspace with real membership, beyond the current shop list
- Tenant isolation tests for the new records
- Enterprise permissions
- Billing that can price usage, channels, and automation on one plan model
- Reliability: durable queue, reconciliation, and audit retention

Commercial result: an agency or multi-country operator can run more than one client workspace.

## 3. Phase order after P0

| Phase | Outcome | Depends on | Current readiness |
| --- | --- | --- | --- |
| P0 Audit | Capability matrix and backlog | — | Done in docs |
| P1 Data and connectors | Canonical model, raw payloads, listings filled by existing sync, honest social sync | P0 | Not started. Helpers and sync functions already exist. |
| P2 Workspace UX | Shared shell, command-first and workspace-first, Vietnamese and English | P0. Can overlap P1 for layout only. | Shop and Ask UIs exist separately. |
| P3 Social OS | Content, calendar, inbox on canonical data | P1 | Partial UI and storage exist. |
| P4 Commerce OS | Catalog, orders, inventory on canonical data | P1 | Partial. Knowledge JSON remains source until migrated. |
| P5 Governance bridge | Commerce approvals recorded through ADQA and Decision Memory | P1 | Core governance exists. Shop path is separate. |
| P6 Agent workforce | Shared runtime, checkpoints, specialized agents | P5 | Ask runtime exists. Commerce agents are local helpers. |
| P7 Business intelligence | One analytics definition across channels | P1 and P4 | Commerce analytics exists and hardcodes Vietnam time. |
| P8 Global connectors | Shopify, TikTok organic, then other pending platforms with official API access | P1 connector contract | Pending stubs already refuse fake success. |
| P9 Enterprise and hardening | Membership, migrations, queue, security review, live north-star run | P5–P8 | Shop isolation by org exists. Staff roles and migrations do not. |

P2 layout work may proceed beside P1. P3 and P4 should not invent a second catalog while P1 is unfinished.

## 4. North star for the first development stage

Acceptance workflow:

1. Read a connected Meta ads account. Do not activate spend.
2. Draft content for the connected social accounts.
3. Sync products and orders from TikTok Shop or Shopee.
4. Show revenue from stored orders.
5. Produce a business report that cites those records.
6. Put any publish, price, inventory, or budget change into the approval center.

The workflow counts only when the connections are live official APIs. Mock fixtures can test the software path. They cannot be reported as production readiness.

## 5. Commercial packages

Packages share the platform. They are not separate applications.

| Package | Primary customer |
| --- | --- |
| NARNA AI | Individual, founder, specialist |
| NARNA Social | Creator, marketer, agency |
| NARNA Commerce | Shop, seller, D2C brand |
| NARNA Business | SME and operating company |
| NARNA Enterprise | Multi-department organization |

Revenue can combine subscription, AI and agent usage, premium connectors, seats, automation usage, and agency workspaces. Pricing by agent count alone does not match the work the platform does.

## 6. KPIs to instrument once the workspace exists

| Group | Measure |
| --- | --- |
| Activation | Time to first connected channel |
| Adoption | Active workspaces |
| Engagement | Weekly active workspaces |
| Automation | Share of tasks completed |
| Integration | Connector success rate |
| Social | Content published successfully |
| Commerce | Orders synced successfully |
| Intelligence | Analytics accuracy against stored orders |
| Agent | Cost per completed task |
| Retention | Workspace return after 7 and 30 days |
| Business | Revenue per workspace |

Also track workspaces that connect at least two channels, workspaces that create a first workflow, tasks completed per workspace, AI cost per workspace, and sync error rate.

## 7. Out of scope until the foundation is in place

- Integrating a long list of marketplaces before one canonical sync path works
- A second agent runtime for Shop
- Rewriting the repository into the target folder names
- Marking a feature complete from a mock-mode screenshot
