# NARNA Repository Audit

**Date:** 2026-12-20  
**Scope:** Cross-platform application spec. Findings come from code, not from product copy.  
**Rule:** No directory was renamed in this audit.

## Current stack

| Area | What the repository actually uses |
| --- | --- |
| Web frontend | Vite, React 18, TypeScript. `web/frontend`. Not Next.js. No Tailwind. |
| Shop UI | `web/frontend/src/pages/shop/`. Custom CSS in `shop.css`. |
| Cloud API | FastAPI in `web/backend/app/main.py`. Shop mounted at `/v1/shop`. |
| Desktop | Python package. Local FastAPI in `src/uap/desktop_server.py`. Window via pywebview in `src/uap/desktop_app.py`. Packaged with PyInstaller (`desktop/narna-desktop.spec`). Not Tauri. |
| Database | SQLAlchemy. Default SQLite. Compose can use PostgreSQL. Schema updates are `create_all` plus hand ALTER. |
| Queue | No durable job queue. Redis is optional rate limiting. |
| Desktop UI | `src/uap/desktop_static/`, a local agent chat. It does not load the shop web app. |
| Mobile | iOS ShopCore talks to `/v1/shop`. Android is the companion bot. |

The spec prefers Tauri 2, Next.js, and Tailwind. Those are not the current stack. Replacing them is not justified by a missing capability that the current stack cannot host. The desktop already opens a native window. The gap is that the window shows the local agent, not the business workspace.

## Feature inventory

| Surface | Status | Notes |
| --- | --- | --- |
| Marketing site, Ask, Console | Implemented | Separate routes in `web/frontend/src/App.tsx`. |
| Nana Shop | Implemented | Login, assistant, channels, orders, shipping, ads, knowledge, billing. |
| Social commerce workspace | Partial | Wraps existing adapters. Pending platforms return unavailable. |
| Canonical records and shop home | Partial | Added on the platform branch. Marketplace payload is the normalized snapshot. |
| Desktop agent | Implemented locally | BYOK, tools, ADQA. Data stays in `~/.narna`. Not the same workspace as the web shop. |
| Shared web/desktop business UI | Missing | Desktop does not render the shop application. |
| Role and permission model | Missing | Organization is an API key. No member roles. |
| Durable workers | Missing | Sync retry runs in the request. Agent jobs use an in-process ticker. |

## Reusable pieces

- Shop auth, API key, and `/v1/shop` contracts, including the iOS fixtures.
- Channel adapters for Facebook, Instagram, Zalo OA, Threads, Shopee, Lazada, TikTok Shop.
- Commerce connector registry and honest pending connectors.
- Ask runtime, ModelRouter, ADQA, Decision Memory in `src/uap`.
- Existing desktop window, installer scripts, and update check.

## Critical debt

- Three product shells: marketing/console, shop workspace, desktop agent.
- Shop and Ask use different model providers.
- ADQA is not on the shop approval path except for a score recorded beside the approval.
- Desktop business logic for the local agent is separate from the cloud shop API.
- Windows build is unsigned. macOS build is ad-hoc signed and not notarized.
- Cloud CI job `test` fails on `main` because billing tests and `billing.py` disagree, and the unittest job does not install pytest.

## Mock and honesty

`NANA_SHOP_MODE` defaults to mock. Pending connectors must stay unavailable. A connected badge is not evidence of a live partner API.
