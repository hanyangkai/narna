# NARNA /app visual audit

Date: 2026-12-20

Baseline captured from the running app at `http://127.0.0.1:5180/app` before redesign. Screenshots are in `/opt/cursor/artifacts/ui-baseline/`.

## Screens inspected

| Screen | Screenshot | Notes |
| --- | --- | --- |
| Sign in | `before_signin_1440.png` | Three equal primary buttons. Large empty field. |
| Empty chat, 1440 | `before_empty_1440.png` | Sidebar and composer work, but hierarchy is flat. |
| Empty chat, 1920 / 1366 | `before_empty_1920.png`, `before_empty_1366.png` | Same structure. Wide empty canvas. |
| Active conversation | `before_active_1440.png` | Long reply fills the viewport. Composer is not visible. |
| Conversation menu | `before_conversation_menu_1440.png` | Menu overlaps the next conversation. |
| Collapsed sidebar | `before_collapsed_1440.png` | Labels are clipped: "AI Cor", "My Ag", "Workf". |
| Agent selector | `before_agent_selector_1440.png` | Native selects sit above a plain textarea. |
| Company workspace | `before_company_1440.png` | Same chat shell. Helper text is cramped against the composer. |
| Agents and companies | `before_agents_1440.png`, `before_companies_1440.png` | Repeated full-width cards. Raw tags. |
| Agent detail | `before_agent_detail_1440.png` | Raw skill markdown is dumped above the composer. |
| Settings, knowledge | `before_settings_1440.png`, `before_knowledge_1440.png` | Controls stretch across the page. Duplicate headings. |
| Dark theme | `before_empty_dark_1440.png`, `before_settings_dark_1440.png` | Search field stays a bright pill. |
| Context panel | `before_context_1440.png` | Opens, but the conversation menu remains open underneath. |
| Tablet 768 | `before_empty_768.png`, `before_drawer_768.png` | Drawer covers content with no backdrop. Rate-limit error is raw JSON. |
| Mobile 390 / 375 | `before_empty_390.png`, `before_empty_375.png`, `before_drawer_390.png` | Model label clips. Composer controls wrap poorly. |

## Defects

### Critical

1. Collapsed sidebar clips navigation text. Evidence: `before_collapsed_1440.png`.
2. A long conversation pushes the composer out of the first viewport. Evidence: `before_active_1440.png` ends inside the assistant reply, with no composer.
3. API failures render as raw JSON, including `{"ok":false,"error":"rate_limited"}`. Evidence: `before_empty_390.png`, `before_empty_768.png`.

### Major

1. Header repeats "AI Workspace" and "Chat" above an empty state that already brands the page.
2. History action buttons are large circles and the menu overlaps the next row.
3. Rename and delete use browser `prompt` and `confirm`, which do not match the workspace.
4. Sidebar links have no active state.
5. Model selector text clips on 390px and 375px.
6. Mobile and tablet drawers have no dimmed backdrop, and page text is cut at the drawer edge.
7. Agent detail shows unformatted skill markdown.
8. Settings and knowledge pages use a full-bleed select and a duplicated title.

### Minor

1. User and assistant messages use similar cards, so roles are hard to scan.
2. Attach is unstyled text beside a pill button.
3. Sign-in gives Sign in, Create account, and Use access key the same visual weight.
4. Dark search input does not follow the dark surface.
5. Company and agent lists read as admin inventories rather than workspace pages.

## Scores before redesign

Scores use the requested weights. These are judgments from the baseline screenshots, not automated measurements.

| Screen | Score | Why |
| --- | --- | --- |
| Empty chat | 6.4 | Usable, but sparse hierarchy and a plain composer. |
| Active chat | 5.6 | Composer leaves the viewport on a long reply. |
| Collapsed sidebar | 3.8 | Navigation labels are clipped. |
| Agents / companies | 6.1 | Readable lists, weak hierarchy and raw tags. |
| Settings | 5.8 | Full-width control and duplicated heading. |
| Mobile | 5.2 | Clipped model label, raw error JSON, drawer without backdrop. |
| Sign in | 6.0 | Clear form, equal-weight actions. |

No baseline screen meets the 8.5 target.
