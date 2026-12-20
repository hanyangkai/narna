# NARNA Implementation Backlog

**Date:** 2026-12-20  
**Order:** foundations and the application shell before a stack migration.

Effort below is scope, not a calendar estimate.

## Done before this backlog

- Repository audit of shop, commerce, and the decision OS.
- Canonical records, honest social sync, locale fields, workforce checkpoints, shop home.

## Next

| Order | Work | Depends on | Done when |
| --- | --- | --- | --- |
| 1 | Application shell with the ten business sections, section sub-navigation, and old `tab` links still opening the same pages | Current shop UI | Implemented in the shop shell. Orders, inbox, and integrations stay on their existing pages. |
| 2 | Responsive shell: sidebar on desktop, compact navigation on tablet, bottom navigation on mobile | Shell | Implemented for the shop shell. |
| 3 | Contextual assistant panel that keeps the current module open | Shell | Implemented. `tab=assistant` opens the panel over Overview. |
| 4 | Desktop window loads the shared workspace after cloud login | Shell and shared auth | The same shop data is visible. Local agent mode stays available for offline Ask. |
| 5 | Connector contract used by every business module | Existing registry | A new platform does not add calls inside catalog or inbox. |
| 6 | Live north-star workflow on official APIs | Partner credentials | Facebook or Instagram, content, TikTok or Shopee, orders, analytics. Mock mode does not count. |
| 7 | Server-side worker for sync and agent tasks | Queue choice | Closing the browser does not cancel a started sync. |
| 8 | Member roles and audit | Organization model | A second user can be limited without sharing the owner key. |
| 9 | Desktop signing, notarization, and updater | Release credentials | A signed Windows and macOS build can update. Current builds are unsigned or ad-hoc signed. |

## Not started by renaming folders

The target folders `apps/`, `packages/`, `modules/`, and `core/` are a logical map. Moving the repository into those names is deferred until the shell and shared API are stable.

## Blocked

- Pending platforms stay blocked until official API access exists.
- Desktop code signing needs the project's signing credentials.
- Profit stays blank until cost data exists.
