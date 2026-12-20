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
| Ask workforce | `POST /v1/agent/workforce` | Tasks and a saved report artifact | Yes, separate Ask turns | Through the Ask path |
| Governance orchestrator | `src/uap/orchestrator.py` | CLI and tests | Separate from Ask | Governance runtime |
| Scheduled jobs | `src/uap/agent_jobs.py`, cloud ticker | File index | Job runs Ask | Ask path |
| Shop conversation engine | `shop/engine.py` | Shop messages | Shop provider, mock by default | No |
| Shop skills | `shop/skills/runner.py` | Shop skill runs | Deterministic helpers | No |
| Owner assistant | `shop/owner_assistant.py` | Request | Vietnamese command rules | No |
| Commerce agents | `shop/commerce/agents.py` | `CommerceAgentRun` and task JSON | No | No |
| Commerce command | `shop/commerce/command.py` | `CommerceCommand` | No. Keyword intents. | Local verification flag only |

Ask now has one agent with tools, skills, memory, jobs, and nested `delegate_task`. Delegate depth is capped. Child sessions are stored separately from the parent conversation list. Role templates install editable skills, and the business workspace adds those roles to the visible AI team. Agent Builder drafts name, instructions, tools, permission scope, and success metrics from a description. Saving writes the same SkillStore record Ask already uses. Duplicate creates a second skill.

Templates in this slice:

Business: CEO Assistant, Executive Assistant, Business Strategist, Business Analyst, Operations Manager, Project Manager, Research Analyst.  
Marketing: Marketing Manager, CMO Agent, SEO Specialist, Content Strategist, Social Media Manager, Performance Marketing Analyst, Competitor Intelligence Agent, Brand Strategist.  
Sales: Sales Development, Lead Research Agent, CRM Assistant, Sales Analyst, Customer Success Agent.  
Finance: Financial Analyst, Budget Analyst, Financial Planning Assistant, Invoice Processing Agent, Business Performance Analyst.  
Other: HR Assistant, Legal Research Assistant, Procurement Agent, Customer Support, Data Analyst, Software Engineering Agent.

Each template states objectives, preferred tools, success metrics, and limits. The disclaimer is part of the catalog response: these are configurable roles, not licensed professionals.

Control center:

- Named agents remain SkillStore records. Control state stores pause and permission scope beside that skill.
- `GET /v1/agent/control` returns those agents with task counts, token use, estimated cost, success rate, and the current workforce run.
- `GET /v1/agent/builder/{id}/export` returns a portable agent spec without provider keys.
- A paused agent cannot be loaded with `skill_get`.
- Ask holds level 3–4 tools, including shell, code execution, and mutating HTTP or browser actions, until a person approves.

Commerce agent names already exist: Social Media Manager, Content Creator, Creative Director, Social Listening, Community Manager, Customer Support, E-commerce Manager, Marketplace Optimization, Performance Marketing, SEO and Listing, Competitor Intelligence, Business Intelligence, Chief Growth Officer, Governance.

Each runner calls a local helper: calendar count, template content draft, inbox counts, order exceptions, ads read, listing title drafts. Competitor intelligence stays blocked unless authorized data exists. The chief growth runner sequences the other helpers. These runs are useful status checks. They are not the shared workforce.

## 3. Gaps

- The Ask workforce run covers planning, research, strategy, finance, marketing, verification, and reporting. It does not yet supervise Shop skills and commerce helpers as one task.
- Commerce agents do not call connectors or the model gateway.
- No checkpoint if a commerce task stops halfway.
- No retry policy for a failed commerce agent task. Commerce sync retry is a different mechanism.
- No cost recorded per completed commerce task.
- Governance for commerce runs is the local approval table, not ADQA or Decision Memory.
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

## 7. What the current Ask workforce is not

- Installing a template does not start a background worker.
- `POST /v1/agent/workforce` creates tasks and runs separate Ask turns for planning, research, strategy, finance, marketing, verification, and reporting. The report is saved as an artifact. A background start returns immediately so the run can be polled and cancelled.
- Agent Builder can edit objectives, knowledge sources, memory, permission scope, execution limits, and governance notes. Ask can run with a selected agent, and that agent's tool list is enforced.
- The cost ledger records estimated spend per Ask. Actual provider cost is stored only when a provider reports it.
- Permission scope is stored on the agent. Organization roles decide who can pause agents, approve tools, and change members.
