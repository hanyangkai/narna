# NARNA agent workforce

**Updated:** 2026-12-20

## What exists

- One Ask agent with tools, skills, memory, jobs, and nested `delegate_task`.
- Delegate depth is capped. Child sessions are stored separately from the parent conversation list.
- Role templates install editable skills. The business workspace adds those roles to the visible AI team.
- Agent Builder saves a named skill with the user's instructions. That skill is the same SkillStore record Ask already uses.

## Templates in this slice

Business: CEO Assistant, Executive Assistant, Business Strategist, Research Analyst, Operations Manager.  
Marketing: Marketing Manager, Content Strategist.  
Sales: Sales Development.  
Finance: Financial Analyst.  
Support: Customer Support.  
Data: Data Analyst.  
Engineering: Software Engineering Agent.

Each template states objectives, preferred tools, success metrics, and limits. The disclaimer is part of the catalog response: these are configurable roles, not licensed professionals.

## What this is not

- Installing a template does not start a background worker.
- There is no supervisor dashboard, cost ledger, or pause/resume control for named agents.
- Multi-agent collaboration is still the existing nested ask path, not a separate planner/verifier workforce.

## Next workforce work

1. Persist named agents with instructions, skill ids, and permission scope.
2. Show real job and session status for those agents.
3. Gate consequential tools before execution.
4. Keep human approval for external sends, payments, deletes, and shell changes.
