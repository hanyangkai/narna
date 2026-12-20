# NARNA architecture

**Updated:** 2026-12-20  
**Scope:** current runtime plus the conversation and template slice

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

## Known architectural limits

- Ask is still one request/response loop. Stream status is not token streaming.
- Stop in the web UI aborts the browser fetch. The server turn can still finish.
- ADQA remains post-answer scoring.
- Many cloud governance routes still use the process working directory.
- Model router on main has no Gemini or Anthropic adapter.
