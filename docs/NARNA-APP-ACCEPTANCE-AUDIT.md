# NARNA app acceptance audit

Date: 2026-12-20

This audit records the repository state on `cursor/narna-spec-completion-c97e` before the `/app` workspace was added. A component or endpoint is not treated as working unless the handler or UI path does the claimed work.

The locked cross-platform spec is not fully accepted. This document is the baseline for the `/app` implementation that follows.

## Current architecture

- Web: Vite, React 18, TypeScript, `react-router-dom`. Routes live in `web/frontend/src/App.tsx`.
- API: one FastAPI app in `web/backend/app/main.py`, plus shop, company, and MCP routers.
- Auth: org API keys (`uap_live_…`) and shop member keys (`nana_m_…`). Signup and password login issue an org key.
- Ask conversations, companies, skills, workforce runs, and scoped memory are JSON files under the tenant workspace. Shop records are SQL.
- Model calls go through `src/uap/model_router.py`. With no user key, Ask uses hosted Gemini or OpenRouter when those server keys exist, otherwise the mock router.
- Desktop stays on the existing pywebview shell and is not the `/app` web entry.

## Existing routes

Public and product routes include `/`, `/shop`, `/ask`, `/work`, `/studio`, `/govern`, `/settings/models`, `/companies`, `/company`, and the marketing pages. Shop screens are query tabs on `/shop?tab=…`. The default shop tab is chat.

`/app` and `/app/*` did not exist. Unknown URLs rendered an empty main area because `App.tsx` had no catch-all route.

`/companies`, `/company`, and related shortcuts redirect into `/shop` tabs. Those redirects stay in place.

## Feature classification

| Feature | Status | Evidence |
| --- | --- | --- |
| `/app` AI workspace | Not implemented | No route or page |
| Ask chat at `/ask` | Implemented, with gaps | Streams via `/v1/agent/ask/stream`, persists sessions, supports stop, regenerate, rename, delete, search |
| Shop workspace chat | Implemented but incomplete | Streams and persists, but has no stop button, regenerate, rename, or delete |
| Shop assistant overlay | Implemented but incomplete | Waits for a full reply and renders plain text |
| Conversation persistence | Implemented | `GET/PATCH/DELETE /v1/agent/sessions` and file store `src/uap/agent_session.py` |
| Streaming | Implemented | SSE `status`, `token`, `result`, `done`. No WebSocket chat |
| Stop generation | Implemented but incomplete | Cancel flag works for streamed turns. Sync Ask does not receive a turn id. The shop chat UI has no Stop control |
| Regenerate | Implemented but incomplete | Backend truncates history and returns the prompt. The caller must Ask again. Only `/ask` does that |
| Markdown, code, tables | Implemented | `AskMarkdown.tsx` on `/ask` and shop chat |
| Attachments | Implemented but incomplete | Ask accepts text already read in the browser. There is no multipart upload. Images are labeled, not sent as vision input |
| Model selector | UI exists, backend selection incomplete | Ask and shop chat show a free-text model field and send it only with a browser BYOK key. Hosted routing ignored a model choice when no user key was present |
| Live model catalog | Not implemented | `GET /v1/agent/models` returns the saved BYOK config, not the models that can actually run |
| Agent execution | Implemented | Ask with `skillId`, templates, and workforce runs. Shop agents run shop skills, not the Ask runtime |
| AI Company | Implemented but incomplete | Deploy, list, objectives, and delegation are real file-backed APIs. Delegation can start a workforce run and returns before the run finishes |
| Knowledge | Implemented | Document list, ingest, and text/base64 upload |
| Workflows | Implemented | List, create, and run under `/v1/agent/workflows` |
| MCP | Implemented but incomplete | `POST /mcp` requires a key. Some REST MCP routes allow anonymous tenants |
| Billing and usage | Implemented but incomplete | Plan caps exist. Free Ask turns have no hard cap. Default billing mode is mock |
| Light and dark themes | Not implemented | The web app is light only |
| Desktop tray and updater | Implemented but incomplete | Tray and unsigned update install exist on the stacked spec branch. Signing needs release credentials |

## API and database dependencies

`/app` can reuse:

- `POST /v1/auth/signup`, `POST /v1/auth/login`
- `POST /v1/agent/ask` and `POST /v1/agent/ask/stream`
- session list, read, rename, delete, regenerate
- `POST /v1/agent/ask/turns/{turn_id}/cancel`
- skills, companies, workflows, knowledge documents
- `GET /v1/agent/models` for BYOK status

Ask sessions are not SQL rows. Isolation depends on the resolved org and tenant directory.

## Security issues

- `/ask` and company APIs accept a device header and can create an anonymous org when no API key is sent.
- A joined member device id can resolve the org without the member key.
- An org API key can promote an unknown device id to owner.
- BYOK keys are stored in `organizations.llm_config_json` and in browser `localStorage`.
- CORS defaults to `*`.
- Shop handlers checked in this audit scope shop and conversation access to the caller org.

`/app` requires a stored account key before it loads workspace data. That does not remove the anonymous Ask path used by `/ask`.

## UX problems

- The product workspace is split across `/ask` and `/shop`.
- Shop navigation is an operations dashboard, not a conversation workspace.
- `/ask` keeps marketing chrome and optional guest access.
- Model choice is a text box, and hosted calls did not follow that choice.
- There is no application 404 page.
- There is no dark theme.

## Technical debt

- Two chat surfaces duplicate session and streaming code.
- Shop company pages are coupled to `/shop?tab=` query parameters.
- Ask regenerate is a two-step client flow.
- Session restore in shop chat drops assistant metadata.
- Free hosted usage is uncapped.

## Missing functionality for the requested `/app`

- `/app` routes, nested conversation URLs, and refresh-safe navigation
- A signed-in chat shell with history search, rename, and delete
- A model list limited to providers that can execute
- Honest unavailable states when no live model is configured
- Agent and AI Company execution that shows only backend-confirmed states
- A hideable context panel
- Light and dark themes
- A 404 route

## Recommended sequence

1. Add an honest model catalog and make hosted Ask honor a selected available model.
2. Add the signed-in `/app` shell on the existing Ask runtime, session store, skills, and company APIs.
3. Keep `/shop`, `/ask`, and company redirects working.
4. Verify routing, persistence, model selection, and agent or company execution against the running API.
5. Leave live partner connections, desktop signing, and missing provider keys marked blocked.

## Implementation on this branch

`/app` now opens a signed-in AI Workspace. Nested routes cover chat, agents, companies, workflows, knowledge, integrations, and settings. `/shop`, `/ask`, and the existing company redirects remain. Unknown routes show a 404 page.

`GET /v1/agent/models/catalog` lists only hosted or BYOK models that can be called. With no provider key, the catalog is empty and chat send stays disabled. A hosted model choice is applied only when that provider key is configured.

## Verification

- Model catalog and hosted selection tests passed.
- Frontend `npm run build` passed.
- Browser check on the local app: signed-out `/app` shows sign-in; a stored conversation reloads after refresh; rename works; company, agent, workflow, knowledge, and settings pages load; dark theme applies; `/app/companies` survives refresh; unknown routes show Page not found; a 390px layout opens the sidebar drawer.
- Company delegation created a workforce run that reached `done`. The workspace shows the run id, the terminal status, and the specialist outputs returned by the runtime. In this environment those outputs are trial replies, because no Gemini or OpenRouter key was configured. The conversation is stored and reloads after refresh.
- Session create and append require an API key. A second workspace cannot read or append to the first workspace's conversation.
- Live chat, live model switching, and a live agent answer were not verified here. Chat and agent send stay blocked until a live model is configured. An earlier stored conversation still shows the trial reply recorded when that turn ran.
- Dark theme applies on the workspace shell. A 390px layout opens the drawer and does not overflow horizontally.

## Evidence note

This baseline was taken from source inspection. The implementation section records what this branch added and what still depends on a live provider key.
