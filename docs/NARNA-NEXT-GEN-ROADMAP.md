# NARNA next-generation roadmap

**Updated:** 2026-12-20  
**Baseline:** `origin/main` at `8081b80`  
**This slice:** remaining next-gen workspace capabilities with API, persistence, authorization, and tests

This document is the living implementation record. It separates what the repository already does from what this change ships, and from what is still missing.

## Phase 0 — Audit

Verified against source, not only older docs.

### What already works

- Ask agent runtime in `src/uap/narna_agent.py`: sessions, tools, skills, jobs, FTS memory, Decision Memory, ADQA.
- Toolbelt includes web, browser, shell, workspace, memory, skills, jobs, `delegate_task`, plus task, project, knowledge, and artifact tools.
- Desktop local server and redesigned desktop UI.
- Cloud Ask, device-scoped anonymous orgs, BYOK model config, plan quotas, billing.
- Shop product with its own login, channels, and hosted assistant path.
- MCP HTTP surface, Decision OS evaluate, policy evaluate, Guardian/UGS modules.
- Social gateways and scheduled jobs.

### Shipped in the next-gen pass

- Pre-action tool policy with action levels. Consequential tools are held in an approval inbox until a person approves, denies, or edits the request.
- Tamper-evident audit chain. Ask turns, task writes, knowledge ingest, workflow saves, member changes, and approvals append events.
- Tenant isolation for the cloud workspace routes that previously used the process working directory.
- Durable background Ask jobs, token events, and conversation edit, regenerate, and branch.
- Tasks with status, assignee, priority, and due date. Natural-language `tạo việc` and `tạo dự án`.
- Departments and permissioned knowledge documents, including upload of txt, md, csv, html, json, pdf, docx, xlsx, and pptx when text can be extracted.
- Visual workflow board: drag to reorder trigger, action, condition, approval, and task nodes. The graph is stored and executed.
- Agent Builder drafts a spec from a description. The user can edit name and instructions, save, pause, and duplicate the agent.
- Supervisor workforce run that creates real tasks and executes separate Ask turns for research, strategy, finance, marketing, and verification, then saves a report artifact.
- Organization members with owner, admin, member, and viewer roles. Invites bind a second device to the same organization. Viewers can read and cannot write.
- Cost ledger with token estimates. Actual provider cost stays empty until a provider reports it.
- Business command center alerts from stored approvals, blocked tasks, and failed workflows.
- Artifact export as Markdown, HTML, CSV, text PDF, DOCX, XLSX, and PPTX.
- Knowledge hybrid search, document versions, duplicate detection, public URL ingest, and image OCR when Tesseract is installed.
- Scoped memory for user, organization, project, agent, conversation, decision, and procedural notes.
- DeepSeek and Qwen adapters on the existing OpenAI-compatible router path.
- Integration marketplace that marks a connector ready only when credentials or the local MCP surface exist.
- Gemini and Anthropic model-router providers.
- Entitlement prices can be overridden with `UAP_PLAN_<PLAN>_USD`.

### Shipped after the remaining-spec pass

- Ask shows sources, token counts, model and mode controls, voice input when the browser supports it, and a context panel. Stop requests a server cancel for that turn.
- Ask retrieves permissioned scoped memory and marks retrieved files as untrusted data.
- Agent Builder saves tools, model, and success metrics with the draft.
- Workforce runs research first, then strategy, finance, and marketing together, with timeout, turn budget, loop detection, and cancel.
- Command center layout, goals, and KPI are editable. Tasks accept dependencies and document attachments.
- A workflow trigger with a weekly or daily schedule creates a recurring job. Failed Ask steps retry once. Workflow results write notifications.
- Artifact preview, multi-section PPTX, and SVG charts are available.
- Optional workspace encryption applies when `UAP_WORKSPACE_KEY` is set. Backup and retention are available to members who can manage the organization.
- Navigation keeps the four experience levels and adds section links, pins, and persona onboarding.

### Still not claimed

- This VM has no live Gemini, OpenRouter, or Anthropic key, so hosted model answers were not proven here.
- Knowledge search combines permissioned keyword overlap with a local hashed vector, phrase match, and freshness. Image text uses Tesseract when that program is installed. This is not a hosted neural embedding service.
- OAuth connect returns a provider authorize URL only when the client id, secret, and redirect are configured. The connector stays unready until a refresh token is stored. This VM has none of those credentials.
- PPTX export splits the artifact into slides of text. It is not a designed slide deck.
- Decision Memory remains the outcome record. Helpful and not-helpful feedback is also stored as decision memory.

## Capability matrix

| Area | Status |
|------|--------|
| Ask conversation, streaming, edit, branch | Shipped |
| Tasks, departments, command center | Shipped |
| Knowledge upload, hybrid search, versions, URL ingest | Shipped |
| Scoped memory categories | Shipped |
| DOCX, XLSX, PPTX artifact export | Shipped |
| DeepSeek and Qwen model adapters | Shipped |
| Visual workflow board and executable graph | Shipped |
| Agent Builder draft, edit, duplicate | Shipped |
| Supervisor workforce with real Ask turns | Shipped |
| Organization roles and invites | Shipped |
| Approval inbox, audit chain, cost ledger | Shipped |
| Live hosted model proof on this VM | Not available |

## Honesty rule

A screen, template, or status label is not a completed capability unless the API, persistence, authorization, and tests exist.
