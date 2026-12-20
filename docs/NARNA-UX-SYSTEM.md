# NARNA UX system

**Updated:** 2026-12-20

## Direction

The NARNA web app is one workspace at `/shop`. A signed-in visit with no tab opens the chat workspace. AI Company, the social platform, and specialist helper agents stay in that same app. The public marketing website does not carry product copy for these modules. Old `/companies` and `/company` links open the same app. Desktop uses the same three modules: Công ty AI, Agent phụ, and Mạng xã hội. iOS shop lists those modules from the same company, agent, and shop routes. Existing Ask, Work, Studio, and Govern stay available.

Four levels of the same product:

- Người mới: `/shop` opens the chat workspace. Recent chats stay visible. A work request can be answered in chat, delegated to one agent, or delegated to the AI Company. `/ask` remains the standalone chat. Agent Home stays at `/shop?tab=home`.
- Người kinh doanh: `/work` adds an organization profile, a command center, a workforce run, an AI team from role templates, projects, tasks, a task report, departments, knowledge documents, and reports from decision traces.
- Người chuyên nghiệp: `/studio` drafts an agent from a description, edits the draft, saves a job or a draggable workflow board, stores artifacts, exports PDF, shows connectors that already have credentials, and points to MCP and API docs. A repeating cloud schedule stays a Pro feature; on the free plan Studio saves the same work as a one-time job and says so.
- Doanh nghiệp: `/govern` lists saved agents, pauses or duplicates them, manages members and invites, shows the approval inbox, cost estimates, evaluation summary, hash-chained audit, evaluates a permission with the real policy engine, and links to the existing decision and guardian consoles.

Desktop uses the same four labels. Existing Jobs, Tools, Memory, and Settings stay available.

## Ask web

- Conversation list with search, rename, delete, and resume. The list is hidden until Lịch sử is opened.
- Last open conversation restores from `localStorage`.
- Role templates moved to the business workspace. Choosing one installs a skill.
- Assistant answers render headings, lists, code, and safe links.
- Copy, retry, and stop sit next to the existing ADQA score, tools, and helpful/not helpful actions.
- Status text uses the real stream phases `start` and `reason`. Token events append to the pending answer.
- A user message can be edited. An assistant turn can be regenerated or branched into a new conversation.
- If Ask holds a tool, the answer shows approve and deny for that approval id.
- Enter sends. Shift+Enter keeps a newline. IME composition does not send.
- On narrow screens the history panel stays closed until History is opened.

## Desktop

- Ask keeps the redesigned light/dark shell. The default tab is AI Workspace: recent chats stay visible, and the composer accepts Ask NARNA anything.
- A conversation rail lists, searches, renames, deletes, and reopens local sessions. On a narrow window it stays closed until Lịch sử.
- Công ty AI hires or builds a company, then opens the command center and AI CEO on the local company APIs.
- Agent phụ installs a role template as a skill and assigns work with that skill id.
- Mạng xã hội shows local chat channels, and Page, posts, inbox, and comments when Desktop is linked to Cloud.
- Kinh doanh, Chuyên nghiệp, and Doanh nghiệp tabs call the local project, skill, trace, job, and policy APIs.
- The last desktop session restores after reload.
- First run can skip the key and open Giao việc. Studio can create a local workflow from the same schedule box.

## Accessibility notes

- History search and the composer have labels.
- Status uses `aria-live`.
- Reduced-motion preference disables smooth Ask scrolling.
- Focus styles continue to come from the existing button and input styles.

## Not yet redesigned

The workflow board stores nodes and the edges between them. On narrow screens the section links stay available as a horizontal list. Organization roles are stored and enforced. Live hosted model answers still depend on a configured provider key.
