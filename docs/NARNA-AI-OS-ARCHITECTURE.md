# NARNA AI OS architecture

**Date:** 2026-12-20  
**Branch:** `cursor/narna-ai-os-modules-c97e`

NARNA stays one signed-in workspace. Chat is the default surface. AI Companies, Agents, Workflows, Knowledge, Connections, Social business, and Settings are modules on the same account, the same Ask runtime, and the same tenant workspace.

## Layers

| Layer | What already exists | Rule |
| --- | --- | --- |
| Experience | `/app` shell, conversation sidebar, module routes | One shell. Do not add a second login for commerce. |
| Domain | Sessions, skills, companies, workflows, knowledge documents, connectors, shop | Reuse the current stores. Do not add a parallel model. |
| Intelligence | Ask, model catalog, skills, memory, knowledge search, approvals | Chat, agents, workflows, and company delegation call this runtime. |
| Infrastructure | SQLite org database, tenant files under the workspace, encrypted connector accounts | Tenant data stays scoped to the organization. |
| Providers | Hosted Gemini and OpenRouter when server keys exist; connector OAuth when operator credentials exist | A missing credential stays an honest blocked state. |

## Module boundaries

- **Chat** stores conversations and calls `/v1/agent/ask` and `/v1/agent/ask/stream`.
- **Agents** are workspace skills. Creating, installing a template, reading instructions, assigning a task, and deleting a skill use `/v1/agent/skills` and `/v1/agent/templates`.
- **AI Companies** are organizations with departments, a CEO skill, objectives, and tasks. Create, objective, and delegation use `/v1/companies`. Delegation runs through the existing company runtime, not a second agent engine.
- **Workflows** persist steps and run them on the server with Ask. The page creates and runs workflows; it is not a drawing-only canvas.
- **Knowledge** stores source documents separately from scoped memory. Upload, search, and delete use `/v1/agent/knowledge`.
- **Connections** is the existing universal connector catalog, grants, MCP, and activity log.
- **Social business** is the commerce workspace inside `/app/social-business`. It activates when a channel is connected. It uses the same sign-in.
- **Settings** shows the signed-in account, plan, usage, theme, and links to model settings, billing, and account data.

## What this change does not do

It does not add microservices, a visual workflow canvas, live OAuth without operator credentials, or a claim that every provider is live.
