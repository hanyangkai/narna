# NARNA UX system

**Updated:** 2026-12-20

## Direction

Four levels of the same product:

- Người mới: `/ask` is one chat box and a **Giao việc** button. History stays closed until asked for.
- Người kinh doanh: `/work` adds an AI team from role templates, projects, and reports from decision traces.
- Người chuyên nghiệp: `/studio` saves an agent skill, creates a job workflow, and points to MCP and API docs. A repeating cloud schedule stays a Pro feature; on the free plan Studio saves the same work as a one-time job and says so.
- Doanh nghiệp: `/govern` lists saved agents, deletes an agent, evaluates a permission with the real policy engine, and links to the existing decision and guardian consoles.

Desktop uses the same four labels. Existing Jobs, Tools, Memory, and Settings stay available.

## Ask web

- Conversation list with search, rename, delete, and resume. The list is hidden until Lịch sử is opened.
- Last open conversation restores from `localStorage`.
- Role templates moved to the business workspace. Choosing one installs a skill.
- Assistant answers render headings, lists, code, and safe links.
- Copy, retry, and stop sit next to the existing ADQA score, tools, and helpful/not helpful actions.
- Status text uses the real stream phases `start` and `reason`. It does not invent later phases.
- Enter sends. Shift+Enter keeps a newline. IME composition does not send.
- On narrow screens the history panel stays closed until History is opened.

## Desktop

- Ask keeps the redesigned light/dark shell. The default tab is Giao việc: one composer and a Giao việc button.
- A conversation rail lists, searches, renames, deletes, and reopens local sessions. It stays closed until Lịch sử.
- Kinh doanh, Chuyên nghiệp, and Doanh nghiệp tabs call the local project, skill, trace, job, and policy APIs.
- The last desktop session restores after reload.
- First run can skip the key and open Giao việc. Studio can create a local workflow from the same schedule box.

## Accessibility notes

- History search and the composer have labels.
- Status uses `aria-live`.
- Reduced-motion preference disables smooth Ask scrolling.
- Focus styles continue to come from the existing button and input styles.

## Not yet redesigned

Projects exist as named goals with open, active, and done status. There is still no task board, visual workflow editor, artifact workspace, approval center, or org-wide role editor. Enterprise permissions here are policy checks and the existing consoles, not a new identity system.
