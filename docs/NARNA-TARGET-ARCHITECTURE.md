# NARNA Target Architecture

**Date:** 2026-12-20  
**Decision:** one product, application-first, shared backend. Web and Desktop are two shells over the same business API.

## Mapping to current code

| Target | Keep | Change later |
| --- | --- | --- |
| Web app | `web/frontend` | Application shell and shared navigation |
| Desktop shell | `src/uap/desktop_app.py` pywebview | Point the window at the shared workspace when the desktop session can authenticate to the same API. Do not copy shop logic into Python. |
| Shared UI | Shop components and CSS | Extract only after the shell is stable. No Tailwind rewrite required to meet the product behavior. |
| API | `web/backend` | Keep FastAPI. Add roles before calling permissions complete. |
| Core | `src/uap` ADQA, memory, agent runtime | Shop workforce should call this runtime. Do not add a second runtime. |
| Connectors | Shop adapters + commerce registry | Business modules call the registry. |
| Workers | Not present | Move long sync and agent runs off the request thread. |
| Database | SQLite locally, Postgres in compose | Production target remains PostgreSQL-compatible. No destructive migration in this phase. |

## Why the stack is not replaced

- The web app already builds and serves the business UI.
- Desktop already has a Windows and macOS window through pywebview and WebView2.
- Tauri would be a new packaging path. It is not required to share UI, as long as the desktop window loads the same frontend and calls the same API.
- Next.js and Tailwind are not required for the navigation, responsive layout, or shared backend.

## Desktop boundary

The desktop shell may add tray, native notifications, local files, and secure credential storage. Order sync, publishing, and long agent tasks stay on the server so closing the window does not drop the work. The current desktop agent stores local sessions. That local mode can remain for offline Ask. It is not the system of record for shop orders.

## Navigation target

Overview, Business, Social and Content, Commerce, AI Workforce, Automations, Analytics, Knowledge and Memory, Integrations, Settings.

Chat stays available as a panel beside the current module.
