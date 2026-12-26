# NARNA Agent-first audit

**Date:** 2026-12-20  
**Audited tree:** `cursor/narna-next-gen-os-0bba` at `d135ae0`, then the scoped fixes on `cursor/agent-first-audit-0bba`.  
**Method:** source inspection, live HTTP calls against a fresh API on port 8030, Playwright journeys against the web app on port 5195, and the desktop UI on port 8790. A page existing was not treated as proof.

**Later merge note (2026-12-20):** this branch was merged with `main` at `d2a373a`. That main adds `/app`, `/app/agents`, and shop agent pages. Those surfaces were not in the original acceptance run, so the matrix below still describes the audited workspace. Signup still continues to `/ask`, and API-key sign-in still navigates to `/billing`. Unknown routes now use main's `Page not found` screen instead of the Vietnamese catch-all added during the audit.

**Later merge note (2026-12-21):** this branch was merged again with `main` at `bd591ff`, which includes the Windows MotW desktop fix. Current `main` opens the workspace at `/`, sends `/billing` to `/settings`, and redirects unknown paths to `/`. `/work`, `/studio`, `/ask`, and `/govern` are no longer routed. The scoped page fixes remain in those source files, and the rate-limit message remains in `api.ts`. This merge did not re-run the browser acceptance journeys, so the matrix below still describes the earlier audited tree.

**Later merge note (2026-12-25):** this branch was merged with `main` at `c345a41`. Main already deleted `Studio.tsx` and `Work.tsx`, so the execution-limit parser and the task assignee picker from those pages are not carried forward. The readable rate-limit message and the narrow-screen nav width remain. This merge did not re-run the browser acceptance journeys.

This audit asks whether NARNA has become an Agent-first application. The current product is a chat-first workspace with business pages still available. It is not an Agent Home product.

## A. Executive summary

**Overall status: Partially Implemented.**

NARNA has a real agent runtime. `POST /v1/agent/ask` constructs `NarnaAgent`, scores the turn with ADQA, writes decision memory, and records `ask.completed`. Saved agents are SkillStore records. Pause and disable are enforced when Ask is sent with that agent's `skillId`. Tasks, approvals, members, and audit events persist under the tenant workspace.

That runtime is not presented as Agent Home. There is no Agent Home route. Public `/` is the shop marketing page. Signup continues to `/ask`. API-key sign-in goes to `/billing`. The workspace navigation is Giao việc, Kinh doanh, Chuyên nghiệp, and Doanh nghiệp.

The board called Tasks is a persisted kanban. Creating a task does not queue or run an agent. A safe Ask from the UI returned a mock answer because this environment has no live model key. The mock provider does not emit tool calls, so the UI journey did not produce a tool result or an approval request. A policy hold created through `evaluate_tool_action` could be approved and denied over HTTP, and approval executed `shell_exec` with `echo audit-safe`.

Web and desktop both call `NarnaAgent`, but they are not the same application. Desktop is a local FastAPI UI with no organization login. Desktop agent creation does not save the builder spec.

**Readiness:** not production-ready as an Agent-first application. The existing Ask and business surfaces work in the paths tested here. The Agent-first journeys in section D do not.

Completion against the Agent-first checklist in this audit, counting only executed evidence:

| Layer | Estimate | Why |
|---|---|---|
| UI | 48% | Ask, Work, Studio, and Govern render live data. Agent Home, agent detail, and agent edit are missing. |
| Backend | 62% | Runtime, skills, tasks, approvals, roles, and audit exist. Board tasks have no execution lifecycle. Several spec fields are stored and unused. |
| Integration | 38% | Ask is wired to the runtime. Mock mode did not run tools. Task assignment does not start execution. Live providers were not available. |
| Tests | 55% | Unit, backend, and build checks passed. There are no frontend tests, no lint script, and no browser end-to-end suite in CI. |

These percentages are checklist coverage, not a claim that the product is halfway to production.

## B. Feature verification matrix

Status values: PASS, PARTIAL, FAIL, NOT IMPLEMENTED, BLOCKED, NOT VERIFIED.

| Feature | UI | Backend | Integration | Tests | Status | Evidence |
|---|---|---|---|---|---|---|
| Post-login Agent Home | No Agent Home route | No home API | Signup continued to `/ask`; key sign-in went to `/billing` | None | FAIL | `App.tsx`, `Signup.tsx`, `Account.tsx`; Playwright |
| First-login Agent-first path | Persona prompt, then chat | Device or API-key workspace | Lands on Giao việc | None | PARTIAL | Playwright after signup |
| Business workspace still reachable | `/work`, `/shop`, `/business` | Work and shop APIs | Pages loaded | Shop pytest | PASS | Playwright route check |
| Existing business features preserved | Work, Studio, Govern, Shop load | Shop and Agent OS are separate stacks | Live shop channels not exercised | Shop pytest passed | PARTIAL | `/shop` showed shop setup; live mode not run |
| Duplicated navigation | Site nav and workspace nav both say Giao việc | n/a | Both open `/ask` | None | PARTIAL | `Nav.tsx`, `ExperienceNav.tsx` |
| Unknown routes | Was a blank main; now a not-found page | n/a | `/home` and `/agents` were blank before the fix | Build | PARTIAL | Playwright; catch-all added in this audit |
| Desktop uses same runtime | Desktop chat UI | `NarnaAgent` | Desktop Ask returned the same mock answer and NGS-0029 | None | PARTIAL | Port 8790; desktop has no org auth |
| Agent Home greeting | Missing | Organization name exists | No home greeting | None | NOT IMPLEMENTED | No route |
| Agent Home overview | Missing | `GET /v1/agent/skills` and control dashboard exist | Data is on Studio and Govern | Backend tests | NOT IMPLEMENTED | Closest lists are not a home |
| Agent Home status | Missing | Control store has paused/disabled | Govern shows the labels | Backend tests | NOT IMPLEMENTED | `Govern.tsx` |
| Agent Home running tasks | Missing | Command center returns open tasks | Work shows open tasks, not an Agent Home | Backend tests | NOT IMPLEMENTED | `command_center` |
| Agent Home pending approvals | Missing | Command center returns pending approvals | Govern inbox lists them; Work does not render `pendingApprovals` | Approval API exercised | NOT IMPLEMENTED | `Work.tsx` |
| Agent Home recent activity | Missing | Audit chain exists | Govern lists event kinds | Backend tests | NOT IMPLEMENTED | `GET /v1/agent/audit` |
| Create agent | Studio builder | `POST /v1/agent/builder` | Browser saved `Audit Browser Agent`; Ask selector listed it | Builder tests | PASS | Playwright and HTTP |
| Assign task | Work select added in this audit | `POST/PATCH` accept `assignee` | Browser stored the skill id and showed the agent name | No dedicated UI test | PARTIAL | Assignment persists; it does not start execution |
| Agent detail | No detail page | `GET /v1/agent/builder/{id}` | UI never opens it | Backend get exists | FAIL | Studio list has pin, duplicate, export |
| Agent list | Studio, Work, Govern, Ask | `GET /v1/agent/skills` | Live names, empty until created | Backend tests | PASS | No mock agent array |
| Agent edit | No edit control | `PATCH /v1/agent/builder/{id}` | UI does not call it | Backend update exists | FAIL | `updateBuiltAgent` unused by pages |
| Agent configuration | Create form | Spec JSON | Draft filled tools, model, limits | Builder tests | PARTIAL | Saved spec is not fully applied at runtime |
| Activate / pause / disable | Govern buttons | Control store | Disabled Ask returned 400 `agent is disabled` | `test_agent_os_finish_rest.py` | PASS | HTTP; only when `skillId` is sent |
| Roles and descriptions | Lists show names | Skill body and member roles persist | Lists omit description | Member tests | PARTIAL | `SkillStore.list_skills` |
| Per-agent model | Studio model field | Spec stores `model` | `NarnaAgent.ask` does not read `spec.model` | None for runtime use | PARTIAL | `narna_agent.py` |
| Skills and tools | Studio tool list; Ask `/tools` is a hardcoded string | Tool allow-list enforced when `skillId` is set | Mock Ask used no tools | Tool policy tests | PARTIAL | Live Ask `toolsUsed: []` |
| Integration access per agent | Workspace marketplace only | No per-agent connector ACL | Not agent-scoped | Marketplace tests | NOT IMPLEMENTED | `integration_marketplace.py` |
| Memory access | Studio memory text; Work scoped memory | Memory API accepts `agentId` | Ask loads caller memory, not spec memory | Memory tests | PARTIAL | UI does not send `agentId` |
| Permissions | Studio scope field; Govern probe | Scope enforced when set and `skillId` present | Empty scope allows tools | Role tests | PARTIAL | Template install writes no spec |
| Execution history | No per-agent history page | Sessions, traces, audit persist | Govern shows recent event kinds | Audit tests | PARTIAL | Control `recentActivity` unused in UI |
| Usage and performance | Govern control row | Dashboard counts tasks, tokens, cost | Assigned count stayed 0 until assignee was set | Backend tests | PARTIAL | HTTP control dashboard |
| Create task | Work form | `POST /v1/agent/tasks` | Browser create survived reload | Tenant isolation test | PASS | Playwright |
| Assign task to agent | Added select | Assignee field | Persisted; no execution | None | PARTIAL | See assign row |
| Queue task | None | No queue status | Board statuses are open/active/done/blocked | None | NOT IMPLEMENTED | `agent_tasks.py` |
| Start execution | None for board tasks | Ask and workforce call `NarnaAgent` | Board task did not start a run | Ask tests | NOT IMPLEMENTED | Task row stayed `open` |
| Track progress | None for board tasks | Workforce run can be polled | Work keeps run id in React state only | Workforce tests | NOT IMPLEMENTED | Refresh drops the poll |
| Execution result | Ask shows the answer | Ask result persisted in the session | Mock answer only | Ask tests | PARTIAL | UI journey used mock mode |
| Handle errors | Pages show an error string | Ask maps exceptions to 400/502 | Bad BYOK key returned 502 | Some API tests | PARTIAL | Rate-limit text fixed in this audit |
| Retry | Ask retry button | No task retry API | Model router retries once | Router code | PARTIAL | Board tasks have no retry |
| Request approval | Ask can show approve/deny | Policy creates a hold | Mock Ask created no hold | Policy code | PARTIAL | HTTP hold created by `evaluate_tool_action` |
| Approve or reject | Govern and Ask buttons | Approve executes the held tool | HTTP approve ran `echo audit-safe`; deny stayed denied; member got 403 | Member deny test | PASS | Live HTTP on port 8030 |
| Complete and archive task | Work marks done | No task archive route | Done status persists | Task tests | PARTIAL | `TaskStore.delete` unused by HTTP |
| Refresh keeps task state | Work reloads tasks | Task JSON files | Browser reload kept the task | Isolation test | PASS | Playwright |
| Execution independent of browser | Workforce UI uses a daemon thread | Thread dies with the API process | Not re-run live in this audit | Background job test | PARTIAL | `workforce_start` |
| Execution logs | Govern activity; Ask trace id | Audit chain | `ask.completed` included session and agent id | Audit verify | PARTIAL | No `ask.failed` or `agent.started` |
| Duplicate submit control | None on task create | Idempotency only on workforce when header sent | Two identical task posts created two tasks | None | FAIL | Live HTTP |
| Unauthorized task access | Role checks | Viewer write 403; other device cannot list owner tasks | Verified | `test_approval_marketplace_audit_and_session_branch` | PASS | Live HTTP |
| Runtime is existing NARNA runtime | Ask UI | `NarnaAgent` | Response included ADQA, DQS, NGS-0029 | Unit and API tests | PASS | Live Ask |
| MCP | Studio shows MCP URL | NARNA exposes MCP server | Ask has no MCP client tool | `examples/e2e_mcp.py` passed | PARTIAL | MCP is a server surface |
| BYOK and gateway | Models settings | Org LLM config | Saved key was redacted on read; bad key made Ask 502 | Existing model tests | PARTIAL | Live provider answer not verified |
| ADQA, Decision Memory, UGS | Ask shows DQS and trace | Runtime writes them | Mock turn returned DQS 61 and `reject` | Unit tests | PASS | Live Ask response |
| Business data through authorized tools | Agents have tools | Tool policy and roles | Mock Ask did not call a business tool | Tool tests | NOT VERIFIED | No live tool call from UI |
| Responsive 1440 / 1280 / 768 | Workspace pages | n/a | No document overflow at those widths | None | PASS | Playwright measurements |
| Responsive 390 | Ask overflowed before the fix | n/a | After the fix, Ask scroll width was 390 | None | PARTIAL | Section chips still scroll horizontally |
| Desktop secrets | Settings masks the key | Config file is local | `GET /v1/desktop/config` did not return `apiKey` | None | PARTIAL | Local API has no auth; key file is plaintext |
| Invalid API key rejected | Sign-in checks the key | Agent OS uses optional auth | Invalid bearer returned 200 and an empty workspace | None for this case | FAIL | Live HTTP |
| Organization isolation | Org switcher | Tenant directories | Other device did not see the owner task | Isolation test | PASS | Live HTTP |
| Audit log integrity | Govern activity | Hash chain | Events included task, agent, ask, approval | `verify.ok` in tests | PARTIAL | Some lifecycle events are missing |

**Counts for the 55 rows above:** PASS 12, PARTIAL 27, FAIL 5, NOT IMPLEMENTED 10, BLOCKED 0, NOT VERIFIED 1.

## C. Critical findings

### P0

None confirmed as cross-tenant data exposure between two unrelated devices. The invalid-key behavior below is a P1 authentication failure, not a confirmed read of another organization's records.

### P1

1. **Agent Home is not the landing page.**  
   Files: `web/frontend/src/App.tsx`, `web/frontend/src/pages/Signup.tsx`, `web/frontend/src/pages/Account.tsx`.  
   Problem: there is no Agent Home. Signup continues to `/ask`. Key sign-in calls `navigate("/billing")`.  
   Reproduction: create an account, click Continue free, observe `/ask`. Sign in on `/account` with that key, observe `/billing`.  
   Risk: the Agent-first journey in this audit does not start.  
   Proposed fix: add Agent Home only after the runtime journeys below work, and route successful sign-in there. Do not add a decorative home that shows placeholder counts.

2. **A board task is not an agent execution.**  
   Files: `web/frontend/src/pages/Work.tsx`, `web/backend/app/agent_os_api.py` `task_create`, `src/uap/agent_tasks.py`.  
   Problem: create, assign, and done only update a JSON task. There is no queue, start, progress, result, retry, or archive.  
   Reproduction: create a task on `/work`, assign it, reload. The task stays `open`. No run id or result appears.  
   Risk: Assign Task → Execute → Result fails.  
   Proposed fix: define one task runner that calls `NarnaAgent` and stores status, result, and error on the task. Do not add a second mock runner.

3. **An invalid API key is treated as signed out, not rejected.**  
   Files: `web/backend/app/auth.py` `get_org_optional`, `web/backend/app/main.py` `_resolve_ask_org`.  
   Problem: `Authorization: Bearer uap_live_invalid` returned 200 and an empty task list.  
   Reproduction: `GET /v1/agent/tasks` with that header.  
   Risk: a mistyped or revoked key silently opens a different anonymous workspace.  
   Proposed fix: if an Authorization header is present and the key does not resolve, return 401. This is an auth change and was not applied in this audit.

4. **UI Ask did not complete a tool-using agent task.**  
   Files: `src/uap/model_router.py` `_mock_complete`, `web/frontend/src/pages/Ask.tsx`.  
   Problem: the live Ask returned mock mode, DQS 61, and `toolsUsed: []`. The answer said the model was not connected.  
   Reproduction: open `/ask`, send `Xin chào, đây là kiểm tra audit`.  
   Risk: Agent execution to a real result is unverified.  
   Proposed fix: retest with a configured provider key. Keep the mock path labeled as a trial answer.

### P2

5. **Saved agents cannot be opened or edited in the UI.**  
   Files: `web/frontend/src/pages/Studio.tsx`, `web/frontend/src/api.ts` `updateBuiltAgent`.  
   Problem: the builder only creates. The list has pin, duplicate, and export.  
   Reproduction: save an agent, look for an edit control.  
   Fix: load `GET /v1/agent/builder/{id}` into the existing form and save with PATCH.

6. **Draft execution limits were stored as a note.**  
   File: `web/frontend/src/pages/Studio.tsx` `saveAgent`.  
   Problem: the draft filled `executionLimits` JSON, then save wrapped that text as `{note: "..."}`. Runtime reads `maxToolRounds`.  
   Reproduction: create a draft, save, `GET /v1/agent/builder/{id}`. Before the fix, limits were `{"note": "{...}"}`.  
   Fix applied: parse the draft JSON or a plain number before save. After the fix, stored limits were `maxDelegationDepth`, `requireApprovalFrom`, and `maxToolRounds`.

7. **Per-agent model, memory, and knowledge fields are not applied.**  
   File: `src/uap/narna_agent.py` `ask`.  
   Problem: the spec stores `model`, `memory`, and `knowledgeSources`. Ask uses the request mode, workspace model policy, and caller memory.  
   Reproduction: save a spec model, run Ask with that `skillId`, inspect the router inputs.  
   Fix: apply those fields in `ask`, or stop presenting them as runtime configuration.

8. **Pause and disable apply only when Ask selects the agent.**  
   File: `src/uap/narna_agent.py`.  
   Problem: the default agent option sends no `skillId`, so a disabled named agent does not block the default chat.  
   Reproduction: disable an agent, send Ask with Agent mặc định.  
   Fix: document this, or require an explicit agent selection when any agent is disabled. Product decision needed.

9. **Workforce refresh loses the visible run.**  
   File: `web/frontend/src/pages/Work.tsx` `workforceRunId`.  
   Problem: the run id is React state. The run file remains, and resume API exists, but the page does not restore it.  
   Fix: list recent runs from `GET /v1/agent/command-center` and resume polling.

10. **Background workforce errors are swallowed.**  
    File: `web/backend/app/agent_os_api.py` `workforce_start`.  
    Problem: the daemon thread catches every exception and returns.  
    Fix: persist `error` on the run and write `workforce.failed`.

11. **Joined member device id is a bearer credential.**  
    Files: `web/frontend/src/api.ts` `deviceId`, `src/uap/member_bindings.py`.  
    Problem: after invite join, `X-Narna-Device` without an API key listed the owner's tasks. The device id is `Math.random` plus time, stored in localStorage.  
    Reproduction: join as member, call `GET /v1/agent/tasks` with only that device header.  
    Fix: use a cryptographic device id and require the member session to be bound to a signed credential. Auth change, not applied here.

12. **Audit trail misses failure and start events.**  
    Files: `web/backend/app/main.py`, `src/uap/ask_audit.py`.  
    Problem: successful Ask writes `ask.completed`. There is no `ask.started`, `ask.failed`, `agent.started`, or `workforce.failed`. Workflow completion is a notification, not an audit event.  
    Fix: append those events with task, session, and agent ids.

13. **Desktop and web agent creation differ.**  
    Files: `src/uap/desktop_static/index.html`, `src/uap/desktop_os.py`.  
    Problem: desktop save uses the skills API. It does not write the builder spec, tool allow-list, or permission scope. Desktop Govern has no pause/disable control.  
    Fix: call the same builder API the web Studio uses.

### P3

14. **Rate-limit errors were shown as raw JSON.**  
    Files: `web/frontend/src/api.ts` `listAgentSkills`, `listAgentTemplates`.  
    Problem: Work and Govern displayed `{"ok":false,"error":"rate_limited"}`.  
    Fix applied: shared `apiErrorMessage` returns a Vietnamese retry sentence.

15. **Narrow screens overflowed the workspace nav.**  
    File: `web/frontend/src/index.css`.  
    Problem: at 390px, Ask document width was 992px.  
    Fix applied: constrain the workspace nav. After the fix, width was 390. The section chip row still scrolls horizontally.

16. **Unknown routes rendered an empty main area.**  
    File: `web/frontend/src/App.tsx`.  
    Fix applied: a catch-all page. After the later merge with main, unknown routes use main's `Page not found` screen.

17. **Command center approval widget is not rendered.**  
    File: `web/frontend/src/pages/Work.tsx`.  
    Problem: the API returns `pendingApprovals` and agents. The page type ignores those fields.  
    Fix: render the returned rows.

18. **Task create accepts duplicates.**  
    Reproduction: POST the same title twice. Two task ids were created.  
    Fix: optional idempotency key, same pattern as workforce.

## D. User journey verification

| Journey | Result | Evidence |
|---|---|---|
| Login → Agent Home | FAIL | No Agent Home. Signup → `/ask`. Key sign-in → `/billing`. |
| Agent Home → My Agents | FAIL | No Agent Home. Agents are on `/studio#agents` and `/govern`. |
| Create Agent → Save → Agent Detail | PARTIAL | Create and save worked. There is no detail page. |
| Assign Task → Execute → Result | FAIL | Assignment can be stored. The task is not executed. Ask returned a mock answer and called no tool. |
| Task → Approval → Approve/Reject | PARTIAL | Mock Ask created no approval. A policy hold was listed, approved, executed, and denied over HTTP. Member approve returned 403. |
| Agent Activity → Execution Logs | PARTIAL | Govern showed `ask.completed`, `task.created`, and `agent.created`. Start and failure events are missing. |
| Agent Home → Business Workspace | PARTIAL | `/work`, `/shop`, and `/business` loaded. The start page is not Agent Home. |
| Business data → Authorized Agent operation | NOT VERIFIED | No UI run called a business tool. Viewer write was denied. |

## E. Architecture review

**Implemented correctly**

- Ask, workforce, jobs, and desktop Ask call `NarnaAgent`, not a separate mock agent service. Mock mode is the model fallback inside that runtime.
- Tenant files live under the organization workspace. A different device did not list the owner's task.
- Roles gate write, approval, and agent control. Viewer could not create a task. Member could not approve.
- Model settings return a preview, not the raw key.
- ADQA, decision traces, and NGS-0029 are on the Ask response.

**Duplicated**

- Site navigation and workspace navigation both lead to `/ask`.
- Tasks, Ask jobs, scheduled jobs, and workforce runs are four different execution records.
- Shop assistant is a separate stack from `NarnaAgent`.
- Web and desktop both implement workspace pages, with desktop missing builder and control parity.

**Should be refactored**

- `_resolve_ask_org` should not turn a bad API key into an anonymous workspace.
- Agent spec fields that the runtime ignores should either be enforced or removed from the builder.
- One task record should own execution status if tasks are meant to be agent work.

**Should remain unchanged**

- `NarnaAgent`, SkillStore, ApprovalStore, ADQA, and the audit chain. The UI should keep calling these.
- Shop routes and business marketing pages. They still load.
- Approval execution path. HTTP approve ran the held tool inside the tenant agent workspace.

**Missing**

- Agent Home, agent detail, and agent edit.
- Board-task execution lifecycle.
- Frontend tests, lint, and CI browser tests.
- Live provider, OAuth, and connector proof on this VM.

## F. Remediation plan

Calendar estimates are omitted. Effort is relative: S, M, L.

| Task | Priority | Dependencies | Effort | Acceptance criteria |
|---|---|---|---|---|
| Reject a present but invalid API key with 401 | P1 | Auth review | S | `GET /v1/agent/tasks` with a bad bearer returns 401 and does not create an anonymous org |
| Make board tasks run through `NarnaAgent` and store result or error | P1 | Task status design | L | Assign, reload, and see queued/running/done or a visible error; refresh keeps the result |
| Retest Ask tool use with a real provider key | P1 | Provider key | S | UI Ask records a tool call or a held approval, not only a mock echo |
| Add Agent Home from live command-center and control data | P1 | Task execution | M | After login, home shows real agents, tasks, approvals, and activity, including empty states |
| Route successful sign-in to that home | P1 | Agent Home | S | `/account` sign-in and signup continue to Agent Home |
| Add agent detail and edit using the existing builder GET/PATCH | P2 | None | M | Open a saved agent, change instructions, reload, and see the change |
| Apply spec model, memory, and knowledge in `ask` | P2 | None | M | A selected agent uses its saved model and memory settings |
| Restore workforce polling after refresh and persist run errors | P2 | None | S | Reload `/work` and reopen the latest run; a failed run shows the error |
| Add missing audit events | P2 | None | S | Failed Ask and failed workforce appear in Govern activity with ids |
| Bring desktop builder and pause/disable to the web APIs | P2 | None | M | A desktop-created agent has a spec and can be disabled |
| Harden member device credentials | P1 | Auth review | M | A copied device id alone cannot read workspace tasks |
| Render command-center approvals and agents | P3 | None | S | Work shows the approvals already returned by the API |
| Add frontend tests for signup landing, task reload, and agent save | P2 | None | M | CI runs those tests |

## Fixes completed in this audit

These are P2/P3 only. No auth change and no Agent Home rewrite.

- Studio now saves drafted execution limits as structured limits. Verified by browser save and `GET /v1/agent/builder/{id}`.
- Work can assign a task to a saved agent and shows the agent name after create. The task still does not execute.
- API errors that previously surfaced raw `rate_limited` JSON now show `Quá nhiều yêu cầu. Thử lại sau một phút.`
- Workspace navigation is width-constrained. At 390px, Ask document width changed from 992 to 390.
- Unknown routes show a not-found page instead of a blank main area.

## Tests executed

| Command | Result |
|---|---|
| `python3 -m unittest discover -s tests` | Ran 331 tests, OK |
| `python3 -m pytest web/backend/tests -q` | 579 passed |
| `cd web/frontend && npm run build` | `tsc -b` and Vite build succeeded, including after the fixes |
| `python3 examples/e2e_openai.py` | PASS |
| `python3 examples/e2e_mcp.py` | PASS |
| `python3 examples/e2e_otel.py` | PASS |
| Frontend unit tests | Not present. `package.json` has no test script. |
| Lint | Not present. No lint script in CI or `package.json`. Typecheck ran through `npm run build`. |
| Browser end-to-end suite | Not present in CI. This audit used Playwright against the local app. |

Live provider answers, live OAuth, and live connector sync were not executed. This environment had no provider key.
