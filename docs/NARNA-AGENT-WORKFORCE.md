# NARNA Agent Workforce

**Status:** Current runtimes documented. Target workforce defined.  
**Date:** 2026-12-20

## 1. Target

One supervisor receives the request, plans the work, and assigns specialized agents. Agents share organization data, connectors, and governance. The user does not need to know which API or agent ran.

```
NARNA Supervisor
  Business agents: CEO, Finance, Operations, Strategy
  Social agents: Content, SEO, Social, Community
  Commerce agents: Products, Orders, Inventory, Customer
  Growth agents: Ads, Analytics, Research, Growth
Verification and governance
  ADQA, permissions, approval, Decision Memory
Execution and reporting
  Tasks, integrations, results, deliverables
```

A finished task has status, checkpoint, retry history, result, cost, and the governance decision.

## 2. What runs today

| Runtime | Path | Persistence | Uses LLM | Uses ADQA |
| --- | --- | --- | --- | --- |
| NARNA Ask | `src/uap/narna_agent.py` | Sessions and traces on disk | Yes, through `ModelRouter` | Yes, on the Ask path |
| Ask delegation | `delegate_task`, nested Ask | In process, depth limited | Yes | Through the parent Ask path |
| Governance orchestrator | `src/uap/orchestrator.py` | CLI and tests | Separate from Ask | Governance runtime |
| Scheduled jobs | `src/uap/agent_jobs.py`, cloud ticker | File index | Job runs Ask | Ask path |
| Shop conversation engine | `shop/engine.py` | Shop messages | Shop provider, mock by default | No |
| Shop skills | `shop/skills/runner.py` | Shop skill runs | Deterministic helpers | No |
| Owner assistant | `shop/owner_assistant.py` | Request | Vietnamese command rules | No |
| Commerce agents | `shop/commerce/agents.py` | `CommerceAgentRun` and task JSON | No | No |
| Commerce command | `shop/commerce/command.py` | `CommerceCommand` | No. Keyword intents. | Local verification flag only |

Commerce agent names already exist: Social Media Manager, Content Creator, Creative Director, Social Listening, Community Manager, Customer Support, E-commerce Manager, Marketplace Optimization, Performance Marketing, SEO and Listing, Competitor Intelligence, Business Intelligence, Chief Growth Officer, Governance.

Each runner calls a local helper: calendar count, template content draft, inbox counts, order exceptions, ads read, listing title drafts. Competitor intelligence stays blocked unless authorized data exists. The chief growth runner sequences the other helpers. These runs are useful status checks. They are not the shared workforce.

## 3. Gaps

- No supervisor process spans Ask, Shop, and commerce.
- Commerce agents do not call connectors or the model gateway.
- No checkpoint if a task stops halfway.
- No retry policy for a failed agent task. Commerce sync retry is a different mechanism.
- No cost recorded per completed commerce task.
- Governance for these runs is the local approval table, not ADQA or Decision Memory.
- Shop skills and core agent skills are separate systems.

## 4. Target task record

| Field | Meaning |
| --- | --- |
| Task id | Stable id |
| Organization id | Tenant |
| Request | User text or schedule |
| Plan | Steps the supervisor accepted |
| Agent | Specialized role |
| Status | queued, running, waiting_approval, succeeded, failed, cancelled |
| Checkpoint | Last completed step and inputs needed to resume |
| Attempts | Retry count and last error |
| Result | Deliverable reference |
| Evidence | Canonical record ids used |
| Governance | ADQA outcome, approval id, decision memory id |
| Cost | Model and connector usage |

## 5. Example the workforce must eventually run

User request: analyze the last 30 days and propose next month's growth plan.

1. List connected stores and social accounts.
2. Read revenue, orders, ads, content, and interactions from canonical data.
3. Compare channels on the same definitions.
4. Identify strong and weak products, channels, and campaigns.
5. Compute profit only when cost data exists.
6. Propose marketing and commerce actions.
7. Write the report.
8. Send required changes to the approval center.

Today, pieces of steps 1–5 can be read from Shop tables in mock or previously synced data. The run is not one supervised task, and a live 30-day review has not been verified in this audit.

## 6. Implementation order

1. Keep Ask, Shop skills, and commerce helpers working.
2. Add the task record and supervisor beside them.
3. Move one read-only workflow onto the task record: the 30-day report.
4. Require governance before any step that publishes, messages a customer, changes price or stock, or touches ad budget.
5. Record the outcome in Decision Memory.
6. Only then retire a duplicate helper, and only when the new task produces the same result.

Do not add twenty new agent names before the task record exists.
