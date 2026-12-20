# NARNA next-generation roadmap

**Updated:** 2026-12-20  
**Baseline:** `origin/main` at `8081b80`  
**This slice:** conversation workspace, role templates, tenant-scoped evaluate, and four experience levels

This document is the living implementation record. It separates what the repository already does from what this change ships, and from what is still missing.

## Phase 0 — Audit

Verified against source, not only older docs.

### What already works

- Ask agent runtime in `src/uap/narna_agent.py`: sessions, tools, skills, jobs, FTS memory, Decision Memory, ADQA scoring after the answer.
- Toolbelt includes web, browser, shell, workspace, memory, skills, jobs, and `delegate_task` with a depth limit.
- Desktop local server and redesigned desktop UI.
- Cloud Ask, device-scoped anonymous orgs, BYOK model config, plan quotas, billing.
- Shop product with its own login, channels, and hosted assistant path.
- MCP HTTP surface, Decision OS evaluate, policy evaluate, Guardian/UGS modules.
- Social gateways and scheduled jobs.

### Partial

- Sessions persist on disk, and `GET /v1/agent/sessions/{id}` existed, but there was no list, search, rename, or delete API. Web Ask kept the thread only in React state.
- `/v1/agent/ask/stream` emits `start` / `reason` status, then one final result. It does not stream tokens.
- Skills exist. There was no role-template catalog that installs a skill.
- ADQA scores the finished answer. It does not gate Ask tools before they run.
- Approvals exist for some shell and citizen-gateway paths. There is no unified approval center in Ask.
- `delegate_task` runs nested asks. It is not a supervisor workforce with a control center.
- Model router on main supports mock, OpenRouter, OpenAI, and Ollama. Gemini is not in `model_router.py` on main.
- Cloud Ask stays in mock mode unless the caller brings a key. There is no hosted LLM fallback on main.

### Broken or risky

- `POST /v1/policy/evaluate` and `POST /v1/decision/evaluate` used `Path.cwd()`, so cloud tenants shared the process working directory. This slice moves those two routes onto the request tenant workspace.
- Many other cloud routes still use `Path.cwd()`. That remains tenant-isolation debt.
- Docs such as `STRATEGY.md`, `PARITY-ROADMAP.md`, and `MVP-CHECKLIST.md` are older than the current desktop and shop work. Treat them as historical unless rechecked.

### Missing relative to the next-gen brief

- Projects, tasks, departments, workflow builder, artifact workspace, integration marketplace.
- Token streaming, conversation branching, message edit/regenerate.
- Visual agent builder, agent control center, evaluation dashboard.
- Hybrid knowledge retrieval with document permissions.
- Pre-action ADQA and configurable action levels 0–4 on every Ask tool.
- Unified approval inbox and tamper-evident audit UI.
- Gemini / Anthropic adapters on main.

## Capability matrix

| Area | Status on main before this slice | This slice |
|------|----------------------------------|------------|
| Ask conversation + ADQA | Working | Unchanged runtime, better UI |
| Conversation list / search / resume | Missing | Shipped for web and desktop |
| Markdown answers on web Ask | Missing | Shipped, no new dependency |
| Copy / retry / stop on web Ask | Missing | Shipped. Stop aborts the browser request only |
| Role templates | Missing | Shipped as installable skills |
| Tenant policy/decision evaluate | Broken isolation | Fixed for those two routes |
| Agent workforce dashboard | Missing | Not shipped |
| Business OS | Missing | Projects, AI team from templates, and trace reports. No task board |
| Knowledge OS beyond current memory | Partial | Not shipped |
| Token streaming | Missing | Not shipped |

## Implementation order

1. **Done in this slice:** audit docs, conversation APIs and UI, templates, tenant evaluate fix, tests, and the four experience levels: simple Ask, business projects, agent builder plus jobs, and governance checks.
2. **Next:** pre-action tool policy for Ask, approval inbox for `needsApproval` results, remaining `Path.cwd()` tenant routes.
3. **Then:** durable background Ask jobs, token streaming in the model router, conversation branch/edit.
4. **Then:** project and task objects that Ask can create from natural language.
5. **Then:** knowledge ingestion with permission-aware retrieval, keeping Decision Memory as the outcome record.
6. **Then:** integration marketplace that shows a connector only when credentials exist.
7. **Last:** production hardening, recovery drills, and entitlement configuration without hardcoded prices.

## Honesty rule

A screen, template, or status label is not a completed capability unless the API, persistence, authorization, and tests exist. This slice follows that rule for conversations and templates. It does not claim the six-layer OS is finished.
