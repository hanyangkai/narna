# NARNA /app UI refinement report

Date: 2026-12-20

This report covers the signed-in workspace at `http://127.0.0.1:5180/app`. Scores are judgments from screenshots that were opened and inspected. They are not automated measurements. Horizontal overflow was measured separately and was `0` on every viewport listed in the final capture.

The 8.5 target is met on the empty workspace, navigation pages, sign-in, and the empty mobile layouts that were inspected. It is not met on active company conversations. Those transcripts still show runtime trial replies that end mid-word. The UI presents that text; it does not invent the missing sentences.

## 1. Initial visual audit

Baseline screenshots: `/opt/cursor/artifacts/ui-baseline/`.

The pre-redesign audit is in `docs/NARNA-UI-VISUAL-AUDIT.md`. No baseline major screen met 8.5.

| Screen | Baseline score | Baseline evidence |
| --- | --- | --- |
| Empty chat | 6.4 | `/opt/cursor/artifacts/ui-baseline/before_empty_1440.png` — repeated “AI Workspace” / “Chat” headings, flat composer |
| Active chat | 5.6 | `/opt/cursor/artifacts/ui-baseline/before_active_1440.png` — long reply fills the viewport and the composer is gone |
| Collapsed sidebar | 3.8 | `/opt/cursor/artifacts/ui-baseline/before_collapsed_1440.png` — labels clipped to “AI Cor”, “Workf”, “Sign out” wrapped |
| Agents | 6.1 | `/opt/cursor/artifacts/ui-baseline/before_agents_1440.png` |
| Settings | 5.8 | `/opt/cursor/artifacts/ui-baseline/before_settings_1440.png` |
| Mobile | 5.2 | `/opt/cursor/artifacts/ui-baseline/before_empty_390.png` |

## 2. Main design problems discovered

Critical, from the baseline screenshots:

1. Collapsed navigation clipped every label.
2. A long conversation pushed the composer out of the first viewport.
3. API failures rendered raw JSON, including rate-limit payloads.

Major:

1. Header repeated the page title above an empty state that already named the task.
2. Conversation menus overlapped the next history row.
3. Rename and delete used browser `prompt` and `confirm`.
4. Sidebar links had no active state.
5. Model selector text clipped on 390px and 375px.
6. Mobile drawers had no backdrop.
7. Agent detail dumped raw skill markdown.
8. Settings stretched a select across the page and repeated the title.

Later QA passes found and fixed additional defects: a two-column mobile composer clipped “No live model configured”; collapsed navigation briefly used abbreviations; dark primary buttons used white text on `#3ec6c0` at a measured contrast of 2.09:1; the mobile company composer occupied about 323px and ellipsized its helper line; the 375px drawer covered the Context button.

## 3. Design system implemented

Tokens live in `web/frontend/src/pages/app/app.css`. No second component library was added.

Typography

- Family: Sora, with IBM Plex Mono for code.
- Page title: 1.15rem, 1.05rem on small screens.
- Empty-state heading: 2rem, 1.6rem below 900px.
- Body: 15px, line-height 1.5.
- Captions and history previews: 12px.
- Weights: 600–700 for titles and history titles.

Layout

- Sidebar: 272px expanded, 72px collapsed.
- Chat and composer width: 760px.
- List pages: 760px.
- Shell height: `100dvh`.
- Breakpoints: 900px for the drawer, 520px for the compact composer, 400px for a narrower drawer.

Spacing: 4, 8, 12, 16, 24, 32.

Semantic colors, light and dark:

- Background `#f4f1ea` / `#0d1417`
- Surface `#fffdf9` / `#152024`
- Elevated `#ffffff` / `#1b2a2e`
- Text `#142026` / `#edf3f4`
- Secondary text `#5c6b70` / `#9aadaf`
- Border `#e3dbcf` / `#2a3c41`
- Accent `#0f6f78` / `#3ec6c0`
- Hover `#0c5c64` / `#67d4cf`
- Error `#8a1c1c` on `#fdecec`

Dark primary buttons use `#102226` text on the accent. Measured contrast is 7.85:1. Light primary buttons use white on `#0f6f78` at 5.89:1.

Components standardized in the same stylesheet: buttons, inputs, selects, textareas, cards, menus, dialogs, navigation, badges, chat messages, composer, model selector, and agent/company selectors. Native selects remain.

## 4. Screens redesigned

- Sign-in
- Empty chat
- Active conversation
- Collapsed sidebar
- Agent list and agent detail
- AI Company list and company workspace
- Knowledge, workflows, integrations, settings
- Context panel
- Rename dialog
- Dark theme
- Tablet and mobile drawers

## 5. Components changed

Changed files:

- `web/frontend/src/pages/app/AppWorkspace.tsx`
- `web/frontend/src/pages/app/app.css`

Behavior kept on the existing APIs:

- Chat, agent, and company sends still call the existing session, Ask, and workforce endpoints.
- Attach still uploads through the existing knowledge upload API.
- Send stays disabled for chat and agent work when no live model is configured.
- Company send stays enabled because the company runtime can return a recorded workforce result without a live model.

Presentation changes:

- Composer stays in the viewport. The textarea starts at one line and grows up to 160px.
- Collapsed navigation uses icons and accessible names. The workflows icon is a two-step flow mark.
- Company replies are split into role sections. Trial disclaimers stay visible and are set in muted text.
- History previews that are only workforce run lines are shown as “Company run done” or “Company accepted the objective”.
- On viewports up to 520px, mode, model, and company controls collapse behind a summary row. Change reveals the same selects.
- Knowledge and workflow load failures show the error instead of an empty list.

## 6. Screenshots before and after

Before:

- `/opt/cursor/artifacts/ui-baseline/before_empty_1440.png`
- `/opt/cursor/artifacts/ui-baseline/before_active_1440.png`
- `/opt/cursor/artifacts/ui-baseline/before_collapsed_1440.png`
- `/opt/cursor/artifacts/ui-baseline/before_empty_390.png`
- `/opt/cursor/artifacts/ui-baseline/before_agents_1440.png`
- `/opt/cursor/artifacts/ui-baseline/before_settings_1440.png`
- `/opt/cursor/artifacts/ui-baseline/before_signin_1440.png`

After, inspected from the final capture:

- `/opt/cursor/artifacts/ui-qa5/empty_1440.png`
- `/opt/cursor/artifacts/ui-qa5/empty_1920.png`
- `/opt/cursor/artifacts/ui-qa5/empty_1366.png`
- `/opt/cursor/artifacts/ui-qa5/empty_768.png`
- `/opt/cursor/artifacts/ui-qa5/empty_390.png`
- `/opt/cursor/artifacts/ui-qa5/empty_375.png`
- `/opt/cursor/artifacts/ui-qa5/active_1440.png`
- `/opt/cursor/artifacts/ui-qa5/active_top_1440.png`
- `/opt/cursor/artifacts/ui-qa5/active_390.png`
- `/opt/cursor/artifacts/ui-qa5/active_375.png`
- `/opt/cursor/artifacts/ui-qa5/active_768.png`
- `/opt/cursor/artifacts/ui-qa5/collapsed_1440.png`
- `/opt/cursor/artifacts/ui-qa5/dark_1440.png`
- `/opt/cursor/artifacts/ui-qa5/agents_1440.png`
- `/opt/cursor/artifacts/ui-qa5/agent_detail_1440.png`
- `/opt/cursor/artifacts/ui-qa5/agent_selector_1440.png`
- `/opt/cursor/artifacts/ui-qa5/companies_1440.png`
- `/opt/cursor/artifacts/ui-qa5/companies_390.png`
- `/opt/cursor/artifacts/ui-qa5/company_1440.png`
- `/opt/cursor/artifacts/ui-qa5/company_390.png`
- `/opt/cursor/artifacts/ui-qa5/company_tools_390.png`
- `/opt/cursor/artifacts/ui-qa5/company_send_1440.png`
- `/opt/cursor/artifacts/ui-qa5/settings_1440.png`
- `/opt/cursor/artifacts/ui-qa5/knowledge_1440.png`
- `/opt/cursor/artifacts/ui-qa5/workflows_1440.png`
- `/opt/cursor/artifacts/ui-qa5/integrations_1440.png`
- `/opt/cursor/artifacts/ui-qa5/context_1440.png`
- `/opt/cursor/artifacts/ui-qa5/menu_1440.png`
- `/opt/cursor/artifacts/ui-qa5/rename_1440.png`
- `/opt/cursor/artifacts/ui-qa5/attach_1440.png`
- `/opt/cursor/artifacts/ui-qa5/drawer_390.png`
- `/opt/cursor/artifacts/ui-qa5/drawer_768.png`
- `/opt/cursor/artifacts/ui-qa5/drawer_375.png`
- `/opt/cursor/artifacts/ui-qa5/signin_1440.png`

Earlier captures in `/opt/cursor/artifacts/ui-final/` are the previous QA pass. The scores below use the later `ui-qa5` screenshots.

## 7. Viewport testing results

Measured horizontal overflow was 0 for the captured empty, active, drawer, and company screens at 1440×900, 1920×1080, 1366×768, 768×1024, 390×844, and 375×812.

What the inspected screenshots show:

| Viewport | Result |
| --- | --- |
| 1440×900 | Empty chat, agents, companies, settings, and dark theme fit. Composer stays pinned on the active company chat. |
| 1920×1080 | Same structure. Composer stays at the 760px measure. |
| 1366×768 | Empty chat fits. History scrolls; the last row is clipped at the scroll edge and does not cover the nav. |
| 768×1024 | Drawer has a backdrop. Empty composer shows the full model label. Active company chat keeps Copy and Regenerate above the composer. |
| 390×844 | Empty and company composers are compact. Model choice is available from Change. Context stays visible beside the drawer. |
| 375×812 | Same pattern. After narrowing the drawer, Context is fully visible. A tap on the dimmed strip closes the drawer. |

No critical overflow, off-screen dialog, or composer covering the last message actions was found on the inspected final screens. A long transcript still scrolls, so the first visible line can be cut at the top of the log. That is the scroll edge, and the header does not overlap the log.

Mobile company composer height fell from 323px to 169px while the controls stayed closed. With Change open, the helper text wraps in full and the composer is 415px. That expanded state is temporary.

## 8. Functional regression results

Verified in the browser against the running app:

- Signed-out `/app` shows the sign-in gate.
- Access-key sign-in opens the workspace.
- Sign out returns to the gate.
- Chat and agent Send stay disabled when the catalog reports no live model.
- The model selector is disabled in that state.
- Opening an agent route sets Agent mode and the selected agent.
- Opening a company route sets AI Company mode and selects AI Growth Company.
- A company send created session `sess_122fe2e20283465a83040324074c1f95`. The chat showed `ended with status` and labeled trial replies. Evidence: `/opt/cursor/artifacts/ui-qa5/company_send_1440.png`.
- Reloading `sess_1724ae6c107b4ed79a59d83a2eebdf62` kept the earlier company check.
- Attach showed `qa-regress.txt` and Remove cleared it.
- The same browser session listed `qa-regress.txt` on Knowledge. Evidence: `/opt/cursor/artifacts/ui-qa5/knowledge_1440.png`.
- Workflows, Knowledge, Integrations, Companies, and Settings navigation worked.
- Theme control switched the workspace to dark.
- Rename opened an in-app dialog and Cancel closed it without renaming.
- Mobile drawer opened, and a tap on the dimmed area closed it.
- Frontend `npm test` passed, 10 tests. `npm run build` passed.

One company-send attempt failed because the company list had not loaded yet and the page asked to select a company. A later attempt, after the company select showed AI Growth Company, completed. The failed attempt is recorded here so it is not treated as a successful send.

Not verified:

- A live model reply. The catalog reported no live model, and Send stayed disabled.
- Switching to a live provider. No live model was available to select.
- Agent execution. Agent Send stayed disabled for the same reason.
- Code-block and table rendering in a live assistant reply. No live reply was available. The stylesheet includes rules for `pre`, `code`, and tables, but those rules were not exercised by a screenshot of a live answer.
- Streaming and Stop. Those states need a live turn.

## 9. Remaining visual issues

1. Active company replies still end mid-word because the runtime trial text is truncated. Examples in `/opt/cursor/artifacts/ui-qa5/company_send_1440.png`: “Objective: UI refin” and “You are the Research Agent. Object”. The UI does not complete those sentences.
2. Trial replies repeat the same disclaimer under every role. The disclaimer is quieter now, but the transcript is still dense.
3. Native selects remain, including the open agent menu.
4. On 1366×768, the last history row is cut by the scroll edge. The list scrolls and the nav stays clear.
5. Empty chat has a large unused canvas. The welcome block and composer stay aligned.
6. Knowledge files are private to the browser device. A fresh browser shows “No files yet” until that device uploads a file.

## 10. Final quality scores

Weights: layout 20%, typography 15%, spacing 15%, visual consistency 15%, component quality 15%, responsiveness 10%, interaction clarity 10%.

| Screen | Score | Evidence |
| --- | --- | --- |
| Empty chat, 1440 | 8.7 | `/opt/cursor/artifacts/ui-qa5/empty_1440.png` — one title, centered welcome, compact composer, readable history previews |
| Empty chat, 1920 and 1366 | 8.6 | `/opt/cursor/artifacts/ui-qa5/empty_1920.png`, `/opt/cursor/artifacts/ui-qa5/empty_1366.png` — same hierarchy, no overflow |
| Empty chat, 390 and 375 | 8.6 | `/opt/cursor/artifacts/ui-qa5/empty_390.png`, `/opt/cursor/artifacts/ui-qa5/empty_375.png` — compact composer, no clipped model label |
| Empty chat, 768 | 8.6 | `/opt/cursor/artifacts/ui-qa5/empty_768.png` — full model label, aligned composer |
| Dark empty chat | 8.6 | `/opt/cursor/artifacts/ui-qa5/dark_1440.png` — dark primary labels are readable |
| Agents | 8.6 | `/opt/cursor/artifacts/ui-qa5/agents_1440.png` — constrained rows, category badges, active nav item |
| Companies | 8.5 | `/opt/cursor/artifacts/ui-qa5/companies_1440.png` — owned company and catalog are separated; industry reads “Growth” |
| Company workspace | 8.6 | `/opt/cursor/artifacts/ui-qa5/company_1440.png` — delegation copy and company selectors match the chat shell |
| Agent detail | 8.5 | `/opt/cursor/artifacts/ui-qa5/agent_detail_1440.png` — agent summary sits in the composer |
| Settings | 8.5 | `/opt/cursor/artifacts/ui-qa5/settings_1440.png` — one card, no repeated title inside the card |
| Knowledge, workflows, integrations | 8.5 | `/opt/cursor/artifacts/ui-qa5/knowledge_1440.png`, `/opt/cursor/artifacts/ui-qa5/workflows_1440.png`, `/opt/cursor/artifacts/ui-qa5/integrations_1440.png` |
| Sign in | 8.6 | `/opt/cursor/artifacts/ui-qa5/signin_1440.png` — primary action is distinct from the secondary actions |
| Collapsed sidebar | 8.6 | `/opt/cursor/artifacts/ui-qa5/collapsed_1440.png` — icons are fully visible and the workflow mark is distinct |
| Mobile company composer | 8.6 | `/opt/cursor/artifacts/ui-qa5/company_390.png` — summary row, full company name, Send visible |
| Active company chat, 1440 | 8.4 | `/opt/cursor/artifacts/ui-qa5/active_1440.png` and `/opt/cursor/artifacts/ui-qa5/company_send_1440.png` — composer stays visible and roles are separated, but runtime replies are truncated |
| Active company chat, 390 and 375 | 8.4 | `/opt/cursor/artifacts/ui-qa5/active_390.png`, `/opt/cursor/artifacts/ui-qa5/active_375.png` — actions stay above the compact composer; the same truncated replies remain |

The workspace is usable and visually consistent. It is not yet at 8.5 on every major screen. The remaining gap is the active company transcript, where the runtime returns truncated trial text. Live chat, live model switching, and live agent execution could not be scored from a real model response in this environment.
