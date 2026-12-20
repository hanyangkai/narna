# UI and interaction report

Environment: local app `http://127.0.0.1:5200` on the audited branch, plus production `https://narna.org`.

Browser automation: Playwright Chromium. Screenshots are in `docs/audit/evidence/screenshots/`.

## Local signed-in workspace

The login screen rendered email, password, Create account, and access-key sign-in. Password sign-in opened the workspace.

Observed and exercised:

| Check | Result | Evidence |
| --- | --- | --- |
| Chat shell, search, rename | Passed | `ui_chat_1440.png`, UI audit |
| Send on local branch | Send disabled. Picker said No live model configured. | `ui_chat_1440.png` |
| Archive control | Missing. Menu offered Rename and Delete. | UI audit |
| Agents, companies, workflows, knowledge, connections, social business, settings routes | Each route opened | route screenshots |
| Create and delete agent | Passed | `ui_agent_created.png`, `ui_agent_profile.png` |
| Edit agent | No edit form | `ui_agent_profile.png` |
| Create company and add objective | Passed after a rate-limit retry | `ui_company_objective.png` |
| Company edit and delete | Missing | company overview |
| Create and run workflow | Run completed visually as done | `ui_workflow_run.png` |
| Knowledge save, search, delete | Passed | `ui_knowledge.png` |
| Connections catalog | Gmail showed Waiting for operator credentials | `ui_connections.png` |
| Gmail connect click | Did not fabricate a connected account. Authorize returned 409. | UI network log |
| Settings | Name, email, plan, usage, theme, and links | `ui_settings.png` |
| Social business | Opened. Channel activation required. Nested shop UI. Test mode. | `ui_social_recheck.png` |
| Agents at 390px | No horizontal overflow recorded | `ui_agents_390.png` |

## Local defects seen in the browser

- Workflow run displayed `done` and the answer `Chưa kết nối mô hình trực tiếp...`.
- Custom company departments Marketing, Sales, and Operations each showed Operations Manager.
- Company overview has Add objective. Delegation is offered through the chat composer, and that send was not executed.
- Social business still presents a second sidebar and Vietnamese shop screens inside the English app shell.
- The local API returned 429 during the UI run. Company creation succeeded on retry.
- Console 403s were font requests for `/tmp/narna-pr53/.../sora-....woff2`, outside the Vite allow list of this worktree. That is a local environment fault. It was not rechecked on production.

## Production UI

Production login rendered. A new audit account opened the workspace.

- Chat model picker showed Gemini · gemini-3.5-flash-lite.
- Send was enabled. The prompt `Reply with exactly the word pong.` returned `pong`.
- The sidebar label was Shop workspace, not Social business.
- Agents, AI Companies, and Connections opened.
- Connections showed Gmail and Google Drive waiting for `NARNA_GOOGLE_CLIENT_ID` and `NARNA_GOOGLE_CLIENT_SECRET`.

Evidence: `prod_app_shell.png`, `prod_chat_send.png`, `prod_app_connections.png`.

## Not fully clicked

Attachment upload, Stop, Regenerate, theme switch, template install, shop inbox, publish, orders, and shipping were not exercised as completed user actions. Those remain unverified.
