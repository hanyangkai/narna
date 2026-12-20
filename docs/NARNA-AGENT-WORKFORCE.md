# NARNA agent workforce

**Updated:** 2026-12-20

## What exists

- One Ask agent with tools, skills, memory, jobs, and nested `delegate_task`.
- Delegate depth is capped. Child sessions are stored separately from the parent conversation list.
- Role templates install editable skills. The business workspace adds those roles to the visible AI team.
- Agent Builder drafts name, instructions, tools, permission scope, and success metrics from a description. Saving writes the same SkillStore record Ask already uses. Duplicate creates a second skill.

## Templates in this slice

Business: CEO Assistant, Executive Assistant, Business Strategist, Business Analyst, Operations Manager, Project Manager, Research Analyst.  
Marketing: Marketing Manager, CMO Agent, SEO Specialist, Content Strategist, Social Media Manager, Performance Marketing Analyst, Competitor Intelligence Agent, Brand Strategist.  
Sales: Sales Development, Lead Research Agent, CRM Assistant, Sales Analyst, Customer Success Agent.  
Finance: Financial Analyst, Budget Analyst, Financial Planning Assistant, Invoice Processing Agent, Business Performance Analyst.  
Other: HR Assistant, Legal Research Assistant, Procurement Agent, Customer Support, Data Analyst, Software Engineering Agent.

Each template states objectives, preferred tools, success metrics, and limits. The disclaimer is part of the catalog response: these are configurable roles, not licensed professionals.

## Control center

- Named agents remain SkillStore records. Control state stores pause and permission scope beside that skill.
- `GET /v1/agent/control` returns those agents with task counts, token use, estimated cost, success rate, and the current workforce run.
- `GET /v1/agent/builder/{id}/export` returns a portable agent spec without provider keys.
- A paused agent cannot be loaded with `skill_get`.
- Ask holds level 3–4 tools, including shell, code execution, and mutating HTTP or browser actions, until a person approves.

## What this is not

- Installing a template does not start a background worker.
- `POST /v1/agent/workforce` creates tasks and runs separate Ask turns for planning, research, strategy, finance, marketing, verification, and reporting. The report is saved as an artifact. A background start returns immediately so the run can be polled and cancelled.
- Agent Builder can edit objectives, knowledge sources, memory, permission scope, execution limits, and governance notes. Ask can run with a selected agent, and that agent's tool list is enforced.
- The cost ledger records estimated spend per Ask. Actual provider cost is stored only when a provider reports it.
- Permission scope is stored on the agent. Organization roles decide who can pause agents, approve tools, and change members.
