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

### Shipped after the finish-spec pass

- Agent Builder edits objectives, knowledge sources, memory, permission scope, execution limits, and governance. Ask can select an agent, and tools outside that agent's list are refused.
- Workforce can start in the background, show real progress, cancel, and finish with a reporting turn after verification.
- Workflows store edges. A false condition can follow the false edge. Event triggers run when the event is posted.
- Command center insights come from stored overdue tasks, blocked work, stale tasks, goals without KPI, missing documents, and failed workflows.
- OAuth callback exchanges the provider code and stores the token in the tenant workspace when client credentials and redirect are configured. Disconnect removes that token.
- Artifacts can be edited. XLSX export keeps comma or tab columns. Conversation text can be ingested as a knowledge document.
- Workspace model policy, idempotency keys, a provider circuit breaker, and a confirmed workspace deletion are available.
- The agent control list shows assigned, completed, and failed tasks. Evaluation notes can be written onto agent specs without changing permission scope.

### Shipped after the close-spec pass

- Organization profile stores name, industry, about, timezone, and a budget threshold.
- A request that asks the marketing agent and the finance agent creates two linked tasks. A task report is saved as an artifact.
- Scheduled workflows use the workspace timezone. Monday and daily schedules run at 09:00 in that zone.
- A connected connector can sync a provider snapshot. Sync stays refused until a token is stored.
- The model router retries a configured fallback provider when the primary provider fails and that fallback has credentials.
- Agent control shows tokens, estimated cost, success rate, and the current workforce run. Approvals show action level and ADQA. Evaluation includes task completion, human intervention, and cost per task.
- Agents export as a portable spec. Artifacts can be saved as code. Ask previews an attached image locally.

### Shipped after the remaining-debt pass

- Knowledge search scores each stored chunk, returns the matching passage, and rebuilds chunks after decryption.
- Ask mode `auto` uses the task recommendation. The composer can request JSON, and the answer is parsed and marked valid or invalid. Token use, latency, and a context trim are returned when the prompt is shortened.
- Approval records store the intended outcome, requesting agent, evidence, risk, expected impact, and reversibility. Audit payloads redact secret-looking keys before the hash is written.
- The command center lists open tasks, overdue work, and upcoming deadlines.
- Workspace export downloads a zip and leaves OAuth tokens and model config out. An inbound webhook fires a workflow event only when the stored secret matches.
- Connector sync retries once after HTTP 429. Ask code blocks highlight keywords, strings, and comments without a new dependency. Section navigation can collapse. Artifacts show conversation and project links when those ids were saved.

### Shipped after the owed-spec pass

- Ask renders markdown tables. Code highlighting also marks numbers and a wider keyword set.
- Ask can request provider thinking. The router sends Anthropic thinking or `reasoning_effort` only when the selected model supports it. Mock mode records the request and reports that provider reasoning did not run.
- Auto recommendation also considers tool use, recent cost, recent latency, and the workspace default mode.
- Model capabilities set the context budget. A provider that does not support tools does not receive tool schemas.
- Workforce runs write a checkpoint file. Resume continues from a saved plan even when no specialist output exists yet.
- A selected agent enforces `permissionScope` and `executionLimits` during Ask.
- `ask.completed` audit records the agent, models, tools, sources, approvals, and success.
- Evaluations include average latency, feedback counts, and verified outcome counts.
- Conversations can be filed in a folder and archived. Agents and projects can be pinned in the workspace.
- Limited autonomy can pre-authorize listed tools under a budget and sensitivity cap. Level 4 tools still wait for approval.
- Connector snapshots become tenant knowledge documents. Campaign alerts appear only when a snapshot contains ROAS or conversion metrics below the threshold.
- Artifacts can be saved as dashboards, workflow diagrams, or code zips, and those formats can be previewed or exported.
- Govern shows whether workspace encryption at rest is enabled. Encryption still requires `UAP_WORKSPACE_KEY`.

### Shipped after the finish-rest pass

- A device can list the organizations it belongs to and switch the active organization. Joining another organization keeps the home organization available.
- An agent can be disabled separately from pause. A disabled agent cannot run until it is enabled again.
- Knowledge ingest and search call a provider embedding endpoint when `UAP_EMBEDDING_URL` or an OpenAI or Gemini key is configured. Without that, search stays on the local hashed vector and reports `local-hash`.
- Connector snapshot sync covers Teams, HubSpot, Sheets, Docs, and Salesforce. Sheets and Docs need a stored spreadsheet or document id. Salesforce needs an instance URL.
- PPTX export writes a cover slide, positioned title and body boxes, an accent bar, and bullet paragraphs from the artifact text.

### Still not claimed

- This VM has no live Gemini, OpenRouter, or Anthropic key, so hosted model answers were not proven here.
- Provider embeddings run only when an embedding endpoint or provider key is configured. This VM did not prove a live OpenAI or Gemini embedding call. The local hashed vector remains the fallback.
- OAuth connect and callback work only when the client id, secret, and redirect are configured. This VM has none of those credentials, so a live provider login was not completed here.
- PPTX export lays out the artifact text on slides. It is not a template designed by a person.
- Connected business systems do not produce campaign insights until those connectors have stored credentials and synced data. A workspace budget alert uses the saved budget threshold and the local cost ledger.
- Connector sync reads a small provider snapshot only after a token is stored. This VM has no provider tokens, so a live sync was not completed here.
- Image attachments are previewed in Ask. The model receives the file name. This is not a hosted vision analysis unless a configured vision tool runs.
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
| Chunk search, auto mode, JSON Ask, latency | Shipped |
| Approval detail, audit redaction, workspace export | Shipped |
| Inbound workflow webhook with a secret | Shipped |
| Markdown tables, thinking request, agent scope, checkpoints | Shipped |
| Live hosted model proof on this VM | Not available |

## Honesty rule

A screen, template, or status label is not a completed capability unless the API, persistence, authorization, and tests exist.
