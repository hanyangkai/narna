# NARNA app UX spec

**Date:** 2026-12-20

## Shell

- `/app` opens chat.
- The sidebar keeps New chat, conversation search, AI Companies, Agents, Workflows, Knowledge, Connections, Social business, and Settings.
- Desktop uses the sidebar. Narrow screens use the navigation drawer.
- The context panel stays optional.

## Module pages

Each module page must show real records or an empty state, and every primary action must call the existing API.

| Page | Required actions |
| --- | --- |
| Agents | List skills, create an agent, install a template, open the agent, read instructions, delete the agent, assign a task in chat |
| AI Companies | List companies, create from a template or from a name and departments, open the company, show departments and objectives, add an objective, delegate from the company chat |
| Workflows | Create a named workflow from step lines, list saved workflows, run one, show the returned step outputs or the server error |
| Knowledge | Save a text document, upload a supported file, search, delete, and keep an empty state when nothing is stored |
| Connections | Existing catalog, connect, test, grants, and activity |
| Social business | Embedded commerce workspace with the shared sign-in |
| Settings | Account name, email, plan, usage, theme, links to model settings, billing, and account data |

## States

- Loading and error text stay visible.
- A failed workflow or upload shows the server error.
- Secret values are not rendered.
- Unsupported connector actions stay unavailable instead of showing a fake success.
