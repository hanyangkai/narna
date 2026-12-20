# NARNA Agent-first implementation audit

**Audit date:** 20 December 2026, Asia/Saigon  
**Auditor role:** independent source, API, browser, and test review  
**Subject:** seller workspace on branch `cursor/agent-first-home-0dac` at commit `c0d07e6`  
**Production baseline:** `origin/main` at `8081b80`, and the live page `https://narna.org/shop`

This audit checks whether NARNA has moved from a business-dashboard-first experience to an Agent-first application. Pages were not treated as proof. The review covered routes, APIs, persisted records, a local running server, Chrome navigation, authorization checks, and the existing test commands.

## A. Executive Summary

**Overall status: Partially Implemented.**

The Agent-first seller workspace exists on the unmerged branch `cursor/agent-first-home-0dac`. On that branch, a shop owner who signs in at `/shop` lands on Agent Home. Agent Home reads the current shop, registered agents, open tasks, post approvals, and recent skill runs from the shop API. Creating a custom agent, assigning a task, running the attached shop skill, and seeing the reply all work for a safe first run. Business pages remain reachable, and the shop backend test suite still passes.

The same experience is absent from production. `origin/main` has no Agent Home route, and `https://narna.org/shop` still serves the previous Nana Shop sign-in. Desktop uses the local bot window in `src/uap/desktop_static`, and the platform account page still sends a successful login to `/billing`.

On the implementation branch, the new UI is an Agent-first shell over the existing Nana Shop skill runner. Custom agents are records in `shop_custom_agents`. Running a task calls `run_agent_task`, which invokes one catalog skill and appends the reply to the task detail. That path uses shop knowledge and the skill tool allow-list. It does not call `NarnaAgent`, the job queue, MCP, BYOK routing, ADQA, Decision Memory, or UGS governance. Task state is only `open` or `done`. There is no queue, progress stream, retry record, or agent-action approval. A second run of the same task feeds the previous reply back in as the skill input.

The branch is a usable shop workforce screen with real persisted data. It is a partial transition for the seller app, and it is not ready as a production Agent runtime.

## B. Feature Verification Matrix

Status values: PASS, PARTIAL, FAIL, NOT IMPLEMENTED, BLOCKED, NOT VERIFIED.

| Feature | UI | Backend | Integration | Tests | Status | Evidence |
|---|---|---|---|---|---|---|
| Production `/shop` lands on Agent Home | Absent on `main` | Absent on `main` | Live site still shows previous shop sign-in | Not applicable | FAIL | `web/frontend/src/App.tsx` on `main`; fetch of `https://narna.org/shop` |
| Branch `/shop` login lands on Agent Home | Yes | Session and shop list | Browser login as owner | `nav.test.ts` | PASS | Chrome: after password login, URL `/shop`, heading `Trang chủ agent`, shop `Shop A` |
| First signup with shop name | Yes | Signup plus shop create | Browser signup | Manual browser | PASS | New account `Shop Mới Audit` opened Agent Home with 2 built-in agents |
| Platform `/account` login | Existing account page | Existing auth | Redirects to `/billing` | None for Agent Home | FAIL | `web/frontend/src/pages/Account.tsx` navigates to `/billing` |
| Workspace greeting | Shop name from API | `/v1/shop/shops` | Browser | Shell tests | PASS | Agent Home showed `SHOP A` and `SHOP MỚI AUDIT` |
| Agent overview | Built-in plus custom cards | `/agents` and `/workforce` | Browser | `test_shop_workspace.py` | PASS | Home showed Bán hàng, Chăm sóc khách hàng, and custom agents with live counts |
| Agent status | Ready, busy, or off | Derived from `enabled` and open tasks | Browser | None | PARTIAL | Status is inferred in `AgentWorkspace.tsx`. Built-in cards pass `openTasks` as `0` |
| Running tasks | Open task list | `/tasks` | Browser and API | Workspace tests | PARTIAL | Records persist. Stored status is only `open` or `done` |
| Pending approvals | Post approval count | `/approvals` | Browser and API | `test_shop_spec_gaps.py` | PARTIAL | Counts real post approvals. Agent tasks have no approval record |
| Recent activity | Home activity and run list | `/activity` and `/workforce` | Browser | Workspace tests | PARTIAL | Activity returned only open tasks in the live run. Skill runs appear on the log page |
| Create Agent | Templates and agents form | `POST /agents` | Browser and API | Spec-gap test | PASS | `Audit Agent` was created in the browser. API created `Tư vấn giá` |
| Assign Task | Tasks and command pages | `POST /tasks` | Browser and API | Spec-gap test | PASS | Task `Hỏi giá audit` stayed visible after refresh |
| Agent detail | Detail page | Agents, tasks, workforce | Browser | None dedicated | PARTIAL | Detail showed skill, knowledge counts, and run history. No edit form |
| Agent list | Roster plus older workforce cards plus create panel | `/agents`, `/workforce` | Browser | None | PARTIAL | `/shop?tab=agents` stacks three panels |
| Agent editing | Enable or disable only | `PATCH /agents/{id}` | API patch works | None | PARTIAL | Detail page toggles `enabled`. Name, skill, and instructions have no editor |
| Agent configuration | Skill picker at create time | Skill key stored | Browser | Spec-gap test | PARTIAL | One shop skill per custom agent |
| Activation and deactivation | Toggle on detail | Patch `enabled` | API | Live API | PASS | Disabled agent run returned 422 |
| Roles and descriptions | Purpose and instructions displayed | Stored on the agent | Browser | None | PARTIAL | Instructions are stored and shown. Skill runner ignores them |
| Model configuration | Detail states there is no per-agent model | Shop skill runner | Source | None | NOT IMPLEMENTED | `AgentDetailPage` copy and `skills/runner.py` |
| Skills and tools | Skill list and skills page | Catalog plus `ShopSkillSetting` | Browser | Existing skill tests | PARTIAL | Skills run. Custom agent uses one skill. Tools stay on the skill allow-list |
| Integration access | Health list on agent detail | `/integrations/health` | Browser | Workspace test | PARTIAL | Detail lists channel status. Agent has no separate integration grant |
| Memory access | Link to workspace decisions | `/memory` | API 200 | Spec-gap test | PARTIAL | Memory page reads documents, assistant chats, skill runs, and approvals. This is shop memory |
| Permissions | Role-filtered nav | `access.py` | Staff browser and API | Member login test | PARTIAL | Staff cannot open approvals or billing. Staff still see the create-task form |
| Execution history | Agent detail and log page | `shop_skill_runs` | Browser and API | `test_skill_run_is_recorded` | PARTIAL | Runs are real. Rows store skill key, and custom agent id is absent |
| Usage and performance | No agent usage view | No agent usage API | None | None | NOT IMPLEMENTED | No quota or latency fields on agent records |
| Task queue and background execution | Manual `Chạy agent` | Synchronous `run-agent` | API and browser | Spec-gap test | FAIL | Request returns the skill result in the same call. No worker |
| Task progress | Open or done badge | `open` or `done` | Browser | Task state tests | FAIL | No running, failed, or waiting state |
| Task result display | Reply appended to detail | `run_agent_task` | Browser | Spec-gap test | PASS | Browser showed `Dạ Áo thun bên em còn hàng, giá 120.000đ` |
| Task error handling | Error notice | 422 for missing or disabled agent | API | None | PARTIAL | Disabled agent returned `agent not found`. UI shows the error text |
| Task retry | Run button stays available | Second run allowed | Browser log and API | None | FAIL | Second run used the previous reply as input. Log rows show the polluted text |
| Human approval of agent actions | Not present on tasks | No task approval API | Source | None | NOT IMPLEMENTED | Tasks page says internal tasks have no separate approval step |
| Post approval | Approve and reject buttons | Approvals API | API | Spec-gap test | PASS | Publish blocked with 409 until approved. After approval, publish failed only because no Page was connected |
| Archive task | Mark done and reopen | Patch status | API | Workspace test | PARTIAL | Done persists. There is no archive state |
| Duplicate task control | Add button has no idempotency key | Each POST inserts a row | API | None | FAIL | Two posts with the same title created tasks 2 and 3 |
| Refresh persistence | Reload keeps tasks | SQLite/SQL rows | Browser | Implicit in API tests | PASS | `Hỏi giá audit` remained after reload |
| Execution independent of browser | None | Synchronous request | Source | None | NOT IMPLEMENTED | Closing the browser ends the request. Nothing continues in a worker |
| Execution logs | Log page | `shop_skill_runs` | Browser | Skill-run test | PARTIAL | Log showed `consult_close` and the reply. Copy still says the owner ran a trial |
| Cross-shop isolation | Not exposed in UI | 404 for foreign shop | Live API | `test_workspace_reads_are_shop_scoped` | PASS | Other owner received 404 for tasks, agents, and run-agent |
| Unauthenticated access | Login screen | 401 | Live API | Existing auth | PASS | `GET /tasks` without a key returned 401 |
| Business workspace pages | Overview, orders, customers, inbox, knowledge, channels | Existing shop APIs | Browser and API | 577 shop tests | PASS | Those pages loaded in Chrome. Listed APIs returned 200 |
| Agent access to business data | Skill reply used product knowledge | Skill tools on local shop data | Live API | Skill tests | PARTIAL | Price answer came from shop knowledge. Access follows the signed-in user and the skill allow-list |
| Responsive 1440 and 1280 | Sidebar and cards | Same API | Chrome | None | PASS | No document overflow. Agent Home and tasks usable |
| Responsive 768 and 390 | Module bar scrolls horizontally | Same API | Chrome | None | PARTIAL | Pages remain usable. At 390 the module bar overflows its own width and the top bar wraps |
| Desktop Agent Home | Desktop window unchanged | Local bot server | Source review | Desktop tests not rerun here | FAIL | `desktop_app.py` opens the local bot URL. `desktop_static/index.html` has no Agent Home |
| Desktop and web share shop API | Desktop UI is separate | Shop API is the web backend | Source | None | FAIL | Web `/shop` and Desktop bot do not share this shell |
| Tauri | None | None | Source search | None | NOT IMPLEMENTED | Desktop uses pywebview. Tauri appears only in roadmap docs |
| NARNA Agent runtime wiring | Shop skill UI | `skills.runner.run` | Source and live run | Spec-gap test | FAIL | `run_agent_task` imports the shop skill runner. `narna_agent.py` is unused by this UI |
| MCP, BYOK, ADQA, Decision Memory, UGS | Absent from shop agent pages | Present elsewhere in `src/uap` and cloud routes | Source search | Existing package tests | NOT IMPLEMENTED | No references from `web/backend/app/shop/skills` or the workspace agent routes |
| iOS Agent Home | Later branch only | Same shop API on that later branch | Source of `shop-app-sync` | Not run | NOT VERIFIED | `cursor/agent-first-home-0dac` does not contain the later iOS workspace commit |

## C. Critical Findings

No P0 issue was confirmed in the local mock environment. Cross-organization reads returned 404, missing credentials returned 401, and the agent list response did not contain API keys. Production was not exercised with credentials.

### P1

#### P1-1. Production does not ship Agent Home

- **File:** `web/frontend/src/App.tsx` on `origin/main`; live `https://narna.org/shop`
- **Function:** shop route and default page
- **Problem:** The Agent-first shell is only on `cursor/agent-first-home-0dac`. Production `main` is `8081b80`. The live shop page still presents the previous Nana Shop sign-in.
- **Reproduction:** Open `https://narna.org/shop`. Compare `origin/main` with `cursor/agent-first-home-0dac`.
- **Recommended fix:** Review and merge the Agent-first branch only after the P1 runtime and task-state gaps below are accepted or fixed. Deploy the web frontend and shop API together.

#### P1-2. Agent Home runs shop skills, and the NARNA Agent runtime is unused

- **File:** `web/backend/app/shop/workspace/spec_ops.py`, function `run_agent_task`; `web/backend/app/shop/skills/runner.py`, function `run`; `src/uap/narna_agent.py`, class `NarnaAgent`
- **Problem:** `POST /v1/shop/shops/{id}/tasks/{id}/run-agent` calls the shop skill runner. The live run of `giá bao nhiêu áo thun` returned the catalog reply `Dạ Áo thun bên em còn hàng, giá 120.000đ. Mình lấy mấy sản phẩm ạ?`. `NarnaAgent`, job queues, MCP, BYOK, ADQA, Decision Memory, and UGS are not on this path.
- **Reproduction:** Create a custom agent with skill `consult_close`, assign a task, call `run-agent`, and inspect imports in `spec_ops.py`.
- **Recommended fix:** Decide the product boundary in writing. If seller agents must use the NARNA runtime, add an explicit adapter with tenant isolation, tool permissions, and persisted run ids. If seller agents stay on shop skills, stop describing them as the general NARNA Agent runtime.

#### P1-3. Re-running a task uses the previous answer as the new input

- **File:** `web/backend/app/shop/workspace/spec_ops.py`, `run_agent_task`; `web/frontend/src/pages/shop/WorkspacePages.tsx`, `TasksPage`
- **Problem:** The runner reads `task.detail`, then appends the reply to that same field. The next run sends the combined text to the skill. The log page showed later `consult_close` inputs containing the earlier price reply. The task stays `open`, so the button remains available.
- **Reproduction:** Assign `giá bao nhiêu áo thun` to a consult agent. Click `Chạy agent` twice. Open `Nhật ký` and compare the two inputs.
- **Recommended fix:** Store the original instruction separately from run results. Retry should reuse the original instruction and write a new run row.

#### P1-4. The task lifecycle stops at open or done

- **File:** `web/backend/app/shop/workspace/models.py`, class `ShopTask`; `web/frontend/src/pages/shop/taskState.ts`
- **Problem:** There is no queued, running, failed, waiting-for-approval, or archived state. Execution is a synchronous HTTP call. Refresh keeps the row, and nothing continues after the browser request ends. Agent tasks never enter the approval queue.
- **Reproduction:** Create and run a task. The badge stays `Đang mở`. `ShopTask.status` accepts only `open` and `done`.
- **Recommended fix:** Persist run records with their own status, keep the task instruction immutable, and add approval only for actions that change orders, posts, or customer messages.

### P2

#### P2-1. Custom agent instructions do not affect execution

- **File:** `web/backend/app/shop/workspace/spec_ops.py`, `run_agent_task`; `web/frontend/src/pages/shop/RemainingPages.tsx`, `CustomAgentsPanel`
- **Problem:** The create form stores instructions. The live agent stored `Luôn trả lời bằng tiếng Việt lịch sự`. The skill reply did not use that text. The detail page displays the instructions, which can look like an active configuration.
- **Reproduction:** Create an agent with a distinctive instruction, run a price question, and compare the reply with the instruction.
- **Recommended fix:** Either pass instructions into the runner under a documented contract, or label the field as a note that the skill runner does not execute.

#### P2-2. Staff can run agents, and the task form is shown even though create is forbidden

- **File:** `web/backend/app/shop/access.py`, `allowed`; `web/frontend/src/pages/shop/WorkspacePages.tsx`, `TasksPage`
- **Problem:** Staff `POST /tasks` returns 403. The tasks page still shows `Thêm việc`. The browser displayed `không đủ quyền` after submit. Staff `POST .../run-agent` returned 200 because the staff write prefix includes `tasks/`.
- **Reproduction:** Sign in as staff `lan-audit@example.com` on the local server, open Công việc, and submit a task.
- **Recommended fix:** Hide create controls for staff, or grant staff task creation deliberately. Decide whether staff may start agent runs, and enforce that decision in `allowed`.

#### P2-3. Activity feed does not record agent execution events

- **File:** `web/backend/app/shop/workspace/service.py`, function `activity`
- **Problem:** The live activity response contained only kind `task`. Skill runs, approvals, and failures are stored on other endpoints. The home feed therefore cannot show agent started, completed, failed, approved, or rejected.
- **Reproduction:** Run an agent, then `GET /v1/shop/shops/{id}/activity`.
- **Recommended fix:** Append activity items from `shop_skill_runs`, approval decisions, and automation runs, including task id, agent id, status, and timestamp.

#### P2-4. Agent history is matched by skill key

- **File:** `web/frontend/src/pages/shop/AgentWorkspace.tsx`, `AgentDetailPage`; `web/backend/app/shop/workspace/models.py`, `ShopSkillRun`
- **Problem:** `ShopSkillRun` stores `skill_key` and builtin `agent`, and it does not store `custom_agent_id` or `task_id`. Two custom agents with the same skill share one history.
- **Reproduction:** Create two agents with `consult_close`, run one task, and open the other agent's detail.
- **Recommended fix:** Persist `custom_agent_id` and `task_id` on each run and filter the detail page by those ids.

#### P2-5. Agent editing, model choice, and per-agent permissions are incomplete

- **File:** `web/frontend/src/pages/shop/AgentWorkspace.tsx`, `AgentDetailPage`; `web/backend/app/shop/workspace/spec_router.py`, `patch_agent`
- **Problem:** The API can patch name, purpose, instructions, skill, and enabled. The UI only toggles enabled. There is no per-agent model, tool grant, or memory grant.
- **Reproduction:** Open a custom agent. The only mutation control is `Tắt agent`.
- **Recommended fix:** Add an edit form for the fields the API already accepts. Keep model and tool grants out of the UI until the runtime enforces them.

#### P2-6. Duplicate task submission creates a second row

- **File:** `web/backend/app/shop/workspace/router.py`, `create_task`
- **Problem:** Repeating the same title and detail inserts another task. The live API created a second `Hỏi giá 2`.
- **Reproduction:** Submit the same task form twice.
- **Recommended fix:** Disable the button while the request is in flight, and reject an identical open task for the same agent within a short window if the product wants that guard.

#### P2-7. Desktop does not open the seller Agent Home

- **File:** `src/uap/desktop_app.py`, `_run_in_window`; `src/uap/desktop_static/index.html`
- **Problem:** Desktop starts a local server and opens that local URL in pywebview. The static UI is the bot window. It does not load `/shop`.
- **Reproduction:** Read the desktop entrypoint and search `desktop_static/index.html` for `Trang chủ agent`.
- **Recommended fix:** Keep Desktop as the local bot unless product scope explicitly adds the shop shell. Document that boundary next to the Agent-first shop release.

#### P2-8. Platform account login still opens billing

- **File:** `web/frontend/src/pages/Account.tsx`, `onSignIn`
- **Problem:** A successful `/account` sign-in navigates to `/billing`. Shop owners who use `/shop` do land on Agent Home on the branch.
- **Reproduction:** Sign in on `/account` with a valid key.
- **Recommended fix:** If Agent Home is the application home, send shop accounts from `/account` to `/shop`.

### P3

#### P3-1. Task rows say “Chưa giao” when only an agent is assigned

- **File:** `web/frontend/src/pages/shop/WorkspacePages.tsx`, `TasksPage`
- **Problem:** The subtitle uses `assignee_name || "Chưa giao"` and then adds `đã giao agent`. A task assigned only to an agent reads `Chưa giao · đã giao agent`.
- **Reproduction:** Open Công việc for a task whose `assignee_id` is empty and `assignee_agent_id` is set.
- **Recommended fix:** Show the agent name when a person is not assigned.

#### P3-2. Agents page repeats the same roster

- **File:** `web/frontend/src/pages/shop/ShopApp.tsx`, `ShopPage` branch for `agents`
- **Problem:** The page renders `AgentsRoster`, `AgentsPage`, and `CustomAgentsPanel`. Built-in agents appear more than once.
- **Reproduction:** Open `Agent của tôi`.
- **Recommended fix:** Keep one roster and one create panel.

#### P3-3. Team and members are two nav entries for one page

- **File:** `web/frontend/src/pages/shop/nav.ts`; `ShopApp.tsx`
- **Problem:** `team` and `members` both render `TeamPage`.
- **Reproduction:** Open Đội ngũ and Thành viên.
- **Recommended fix:** Keep one nav item and redirect the other alias.

#### P3-4. Log page copy understates task runs

- **File:** `web/frontend/src/pages/shop/WorkspacePages.tsx`, `RunsPage`
- **Problem:** The log says each trial run by the shop owner is recorded. Task runs write the same `shop_skill_runs` rows.
- **Reproduction:** Run a task, then open Nhật ký.
- **Recommended fix:** Describe the list as skill runs from trials and assigned tasks.

#### P3-5. Mobile module bar scrolls sideways

- **File:** `web/frontend/src/pages/shop/shop.css`, `@media (max-width: 900px)`
- **Problem:** At 390px the document width matched the viewport, and the module bar was wider than its container. The top bar wrapped onto extra rows. Primary actions remained reachable.
- **Reproduction:** Open `/shop` at 390px and swipe the module bar.
- **Recommended fix:** Keep the horizontal module scroller, and make the current module label obvious without covering page actions.

#### P3-6. Built-in agent cards ignore open work

- **File:** `web/frontend/src/pages/shop/AgentWorkspace.tsx`, `AgentHome`
- **Problem:** Built-in status calls `statusLabel(enabled, 0)`, so those cards stay `Sẵn sàng` even when related skill runs exist.
- **Reproduction:** Run a sales skill and return to Agent Home.
- **Recommended fix:** Base built-in status on recent runs or on tasks assigned to that builtin agent, once such assignment exists.

## D. User Journey Verification

Results below are for the local branch server unless marked production.

| Journey | Result | What was verified |
|---|---|---|
| 1. Login → Agent Home | PASS on the branch. FAIL on production and on `/account` | Chrome password login for `audit-a@example.com` opened `Trang chủ agent`. A new signup with shop name also opened Agent Home. Production `https://narna.org/shop` still shows the previous sign-in. `/account` still goes to `/billing`. |
| 2. Agent Home → My Agents | PASS | `Agent của tôi` opened the roster with built-in and custom agents. |
| 3. Create Agent → Save → Agent Detail | PARTIAL | Templates created `Audit Agent` and confirmed `Đã tạo agent Audit Agent`. Detail opened from the roster. Save does not navigate to detail by itself. There is no edit screen. |
| 4. Assign Task → Execute → Result | PARTIAL | Task `Hỏi giá audit` survived refresh. `Chạy agent` showed the price reply in the task detail and a `consult_close` row in Nhật ký. The run is manual and synchronous. A second run reuses the appended reply. |
| 5. Task → Approval → Approve/Reject | FAIL for agent tasks. PASS for post approval | Internal tasks have no approval step. Post approval blocked publish until `approved`. Reject and approve controls exist on Duyệt. Staff receive 403 on approvals. |
| 6. Agent Activity → Execution Logs | PARTIAL | Nhật ký listed real `consult_close` runs with input, reply, and time. Home activity listed open tasks and did not list the skill run as an execution event. |
| 7. Agent Home → Business Workspace | PASS | `Không gian kinh doanh`, Đơn hàng, Khách hàng, Hộp thư, Kiến thức shop, and Kênh loaded in the browser. Matching APIs returned 200. |
| 8. Business data → Authorized Agent operation | PARTIAL | The consult skill answered from the shop catalog price. Skill code limits tools to the skill allow-list and local shop data. The custom agent has no permission set of its own. The signed-in user authorizes the call. |

## E. Architecture Review

### What was implemented correctly

- `/shop` on the branch defaults to `home`, and legacy `?tab=` links still resolve.
- Shop login, member login, and shop selection stay on the existing API key model.
- Workspace tables are additive. Existing shop routes remain mounted.
- Custom agents, tasks, approvals, notifications, and skill runs are stored in the database.
- Shop routes use `get_shop_org`, including member keys, and shop id checks return 404 across organizations.
- Business screens still call the existing shop, CRM, channel, and shipping APIs.
- The command page states that Nana does not split one request into a multi-agent plan.

### What is duplicated

- Built-in agents are defined in the skill catalog and shown again on Agent Home, the roster, and the older workforce cards.
- `Đội ngũ` and `Thành viên` open the same team page.
- Activity, the run log, and the memory page each assemble overlapping history from different tables.
- Desktop `NarnaAgent` and shop skills are separate agent systems with separate skill catalogs.

### What should be refactored

- Split task instruction, task status, and run results into separate records.
- Record `task_id` and `custom_agent_id` on every skill run.
- Build the activity feed from those run records and approval decisions.
- Make staff capabilities in the UI match `access.py`.

### What should remain unchanged

- Existing shop, order, inbox, CRM, channel, and billing APIs.
- Skill tool allow-lists and the rule that a skill cannot call an undeclared tool.
- Organization checks that hide another shop behind 404.
- Desktop local-bot runtime, until a deliberate decision connects it to the seller workspace.
- Legacy shop tab aliases.

### What is missing

- Production merge and deploy of the Agent-first shell.
- A real execution lifecycle: queue, running state, failure, retry, and logs keyed by task and agent.
- Agent-action approval for side effects.
- Use of custom instructions, or an honest label that they are notes.
- Per-agent model, tool, integration, and memory grants enforced by the server.
- Connection from this UI to `NarnaAgent`, MCP, BYOK, ADQA, Decision Memory, and UGS, if those are in scope for seller agents.
- Desktop and iOS parity on the audited commit. A later branch, `cursor/shop-app-sync-0dac`, starts iOS shop on an agent workspace and was outside the commit under test.
- An end-to-end browser suite in the repository.
- A frontend lint command. `package.json` has `test` and `build` only.

## F. Recommended Remediation Plan

Effort is relative size: S, M, or L.

| Task | Priority | Dependencies | Estimated effort | Acceptance criteria |
|---|---|---|---|---|
| Keep original task text separate from run results, and make retry reuse that text | P1 | None | S | Two runs of the same task send the same original input. Each run has its own log row. |
| Add persisted run status and show failure on the task | P1 | Previous task | M | A run can be running, succeeded, or failed. Refresh shows the same status. |
| Document and enforce the seller-agent runtime boundary | P1 | Product decision | M | Either shop skills remain the seller executor with matching UI copy, or task runs go through a tenant-scoped NARNA runtime adapter. |
| Merge and deploy Agent Home only after the task-run fixes | P1 | P1 task fixes | S | `https://narna.org/shop` after owner login shows `Trang chủ agent`, and production API serves `/agents` and `/tasks`. |
| Include skill runs and approval decisions in activity | P2 | Run records | S | After a run, Agent Home activity shows the skill, task id, status, and time. |
| Store custom agent id and task id on skill runs | P2 | Run records | S | Two agents with the same skill show separate histories. |
| Align staff UI with staff API permissions | P2 | None | S | Staff do not see `Thêm việc` unless the API allows create. Agent-run permission matches the written role policy. |
| Apply or clearly label custom instructions | P2 | Runtime decision | S | Either the reply follows the instruction, or the form says the skill runner does not use it. |
| Add agent edit form for existing patch fields | P2 | None | S | Owner can change name, skill, instructions, and enabled state, and detail reloads the saved values. |
| Guard duplicate task submits | P2 | None | S | Double click creates one task. |
| Send shop account login to `/shop` when Agent Home is the home page | P2 | Production deploy | S | `/account` sign-in for a shop account opens Agent Home. |
| Fix agent-only assignee label, collapse duplicate agent panels, and update log copy | P3 | None | S | Task subtitle shows the agent name. Agents page lists each agent once. Log copy mentions task runs. |
| Add repository browser tests for login, create agent, run task, and staff denial | P2 | Local shop server | M | CI runs the journeys and fails if Agent Home or the first skill run breaks. |

## Test record

Commands were executed on 20 December 2026 against `c0d07e6` in a worktree. Results are the actual command outcomes.

| Command | Result |
|---|---|
| `cd web/backend && python -m pytest tests/test_shop_workspace.py tests/test_shop_spec_gaps.py tests/test_shop_application_shell.py -q` | 14 passed |
| `cd web/backend && python -m pytest tests -q` | 577 passed |
| `cd web/frontend && npm test` | 2 files, 10 tests passed (`nav.test.ts`, `taskState.test.ts`) |
| `cd web/frontend && npm run build` | `tsc -b` and `vite build` succeeded |
| `python -m unittest discover -s tests -q` with the project virtualenv on `PATH` | 269 tests, 1 failure, 1 error, 1 skipped. `test_cloud_alias_and_caps` expected free ADQA cap 5000 and received 50. `test_free_soft_warn_no_402` raised HTTP 402. These failures are outside the shop Agent Home change. |
| Frontend lint | Not run. `web/frontend/package.json` has no lint script. |
| Repository end-to-end suite | Not run. The repository has no browser e2e command. |
| Local API server `uvicorn app.main:app` with `NANA_SHOP_MODE=mock` | Used for signup, login, agent create, task run, isolation, staff denial, and post approval. |
| Chrome against `http://127.0.0.1:5173/shop` at widths 1440, 1280, 768, and 390 | Login, navigation, agent create, task run, business pages, logout, and layout checks described above. |

Live API checks that passed: owner login key can list the shop; task remains `open` after create; first `run-agent` returns skill `consult_close`; disabled agent returns 422; other organization receives 404; missing key receives 401; staff create task, approvals, decide, billing, and create agent return 403; staff run-agent returns 200; post publish returns 409 before approval.

Live API checks that failed the intended product behavior: custom instruction text was absent from the skill reply; a second create of the same task inserted a new id; running a done task was still accepted by the API.

No production data was modified. The local database was a disposable SQLite file in mock shop mode.
