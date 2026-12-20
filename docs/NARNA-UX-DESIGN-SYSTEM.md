# NARNA UX Design System

**Status:** Current surfaces documented. Target experience defined. Visual redesign has not started.  
**Date:** 2026-12-20

## 1. Product standard

A shop owner, a founder, a CEO, and an agency operator should be able to open NARNA and use it without knowing the connector or the agent name.

Two ways to work, both first-class:

- **Command-first.** Assign work in natural language.
- **Workspace-first.** Open a module, inspect records, and act.

The interface must not force every user through chat.

## 2. Current experience

| Surface | Route or app | Language | What the user can do |
| --- | --- | --- | --- |
| Marketing site | `/` | English product story plus Vietnamese shop pricing | Learn and enter |
| Ask | `/ask` | English | Chat with the NARNA agent |
| Console | `/console`, decision, guardian | English | Inspect runs, decisions, guardian state |
| Nana Shop | `/shop` or `shop.*` | Vietnamese | Assistant, skills, overview, customers, channels, content, orders, shipping, ads, knowledge, addons, billing |
| Social & Commerce | Tabs inside Shop | Vietnamese | Overview, command, accounts, studio, calendar, inbox, listening, campaigns, stores, products, orders, inventory, customers, analytics, agents, integrations |
| Business pages | `/business`, `/en/business` | Vietnamese and English | Marketing pages |
| Facebook Shop pages | `/facebook-shop`, `/en/facebook-shop` | Vietnamese and English | Marketing pages |
| Desktop | `narna desktop` | App UI | Local agent |
| iOS | NARNA app with ShopCore | App UI | Companion and shop screens |
| Android | Companion app | App UI | Bot companion |

There is no shared workspace home. Shop navigation is a Vietnamese tab list in `ShopApp.tsx`. Commerce capabilities are labeled in Vietnamese in `CommerceWorkspace.tsx`. Money in Shop UI is formatted as VND.

## 3. Target information architecture

| Area | Purpose |
| --- | --- |
| Home | Greeting, ask box, stores, agents, content, analytics, current agent activity |
| AI Chat | NARNA Intelligence |
| Business | Operations, tasks, CRM entry, finance summary |
| Social | Accounts, studio, calendar, inbox, listening |
| Commerce | Stores, catalog, orders, inventory, fulfillment |
| Agents | Workforce status and task history |
| Workflows | Scheduled and multi-step work |
| Knowledge | Business knowledge and files |
| Analytics | Unified performance |
| Integrations | Connector health and capability status |

Home concept, illustrative only:

- Ask NARNA or assign a task
- Stores and connected channels
- Active agents
- Publishing schedule
- Business analytics
- Recent agent activity

Empty, disconnected, and permission-limited states must say what is missing. A pending connector shows unavailable. It does not show sample metrics as if they were live.

## 4. Design principles for the redesign

- One navigation model across Intelligence, Social, Commerce, and Business.
- Vietnamese and English from the first workspace release. Other locales follow the same string catalog.
- Dates, numbers, and money follow the organization locale.
- Capability status is visible before the user tries an action.
- Consequential actions show that approval is required.
- Keyboard access, readable contrast, and responsive layout are required, including a narrow mobile width.
- Existing Shop URLs and login continue to work while the shell is introduced.

## 5. What not to do in the first UX change

- Do not remove the current Shop tabs before the new routes render the same data.
- Do not replace real empty states with demonstration numbers.
- Do not hide connector limitations behind a single Connected badge.
- Do not make chat the only way to publish, sync, or approve.

## 6. Acceptance for the workspace shell

- A signed-in shop owner can reach orders, inbox, and integrations from Home without learning a second login.
- Ask remains available as command-first entry.
- A disconnected Shopee shop shows not connected, and sync does not report success.
- Switching language changes navigation and status text. Stored business data stays unchanged.
- Desktop and mobile widths both keep the primary action reachable.
