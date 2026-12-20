# NARNA architecture

**Updated:** 2026-12-20  
**Scope:** Ask runtime plus the next-gen workspace stores

## Current shape

```text
Web Ask / Desktop / channels
        |
        v
Cloud FastAPI  or  Desktop FastAPI
        |
        v
NarnaAgent
  - AgentSessionStore   (.uap/agent-sessions)
  - SkillStore          (.uap/skills)
  - AgentToolbelt       (web, browser, shell, memory, jobs, delegate)
  - FTS + markdown memory
  - Decision Memory + Decision Trace
  - ADQAEngine          (scores the answer)
        |
        v
ModelRouter  (mock | openrouter | openai | ollama)
```

Cloud tenant data lives under `tenant_workspace(org.id)`. Desktop uses the local NARNA home.

A second runtime, `uap.Agent` / local governance runtime, still exists for SDK and Decision OS flows. Ask uses `NarnaAgent`.

## What this slice adds

```text
Ask / Desktop UI
  -> GET/PATCH/DELETE /v1/agent/sessions
  -> GET /v1/agent/templates
  -> POST /v1/agent/templates/{id}/install
  -> GET/POST/PATCH /v1/agent/projects
  -> POST /v1/agent/skills
        |
        v
AgentSessionStore.list/search/rename/delete
agent_templates.install_template -> SkillStore
ProjectStore (.uap/projects)
```

Web routes `/ask`, `/work`, `/studio`, and `/govern` are views over those APIs plus existing jobs, traces, and policy evaluate.

Policy and decision evaluate now resolve the caller the same way Ask does, then open `PolicyEngine` / `DecisionEngine` on that tenant workspace.

## Session rules

- Session ids must match `^[A-Za-z0-9_-]{1,80}$`.
- Titles default to the first user message.
- Delegate child sessions stay stored and are hidden from the conversation list.
- Delete removes the session file. It does not rewrite Decision Memory or traces.

## Template rules

Templates are catalog entries. Install writes a normal skill with tags `agent-template` and `template:<id>`. Reinstall returns the existing skill. Templates do not grant tools or bypass approval.

## Workspace stores

Cloud and Desktop keep tenant files under the workspace:

- tasks, departments, knowledge documents, workflows, artifacts
- approvals and the hash-chained audit log
- organization members, agent specs, workforce runs, and the cost ledger

`POST /v1/agent/ask/stream` emits token events. Background Ask jobs persist outside the original HTTP request. Consequential tools are gated before they run.

## Known architectural limits

- Stop asks the server to cancel that Ask turn, and the browser also aborts the fetch.
- ADQA scores the finished answer and also scores consequential tools before they run.
- Knowledge retrieval combines permissioned keyword overlap, a local hashed vector, phrase match, freshness, and source or visibility filters. This is not a hosted neural embedding index.
- Workflows store nodes and edges. A condition can follow a true edge or a false edge. An event trigger runs when that event is posted.
- Workforce runs can start in the background, report progress, and accept cancel while they run.
- Organization profile, timezone schedules, connector snapshots, and portable agent export live in the tenant workspace.
- The model router can fall back to another configured provider after the primary provider fails.
- A joined device reaches the inviting organization through the member binding index.
