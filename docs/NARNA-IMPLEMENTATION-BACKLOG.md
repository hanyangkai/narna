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
| 4 | Desktop window loads the shared workspace after cloud login | Shell and shared auth | `--business` opens the workspace launcher. Local agent mode stays available. The same shop API key is stored in the desktop secrets folder when the window bridge is present. |
| 5 | Connector contract used by every business module | Existing registry | Marketplace and TikTok Shop operator sync now call the connector registry. Catalog and inbox still read stored shop data. |
| 6 | Live north-star workflow on official APIs | Partner credentials | The review now also syncs connected social channels. A live partner run is still blocked until credentials exist. Mock mode does not count. |
| 7 | Server-side worker for sync and agent tasks | Queue choice | Jobs are stored in `shop_ci_jobs` and claimed by a server worker. Tests disable the background thread and call the worker directly. |
| 8 | Member roles and audit | Organization model | Owner can add admin, operator, or viewer. Viewer writes return 403. A disabled member key stops working. Settings lists approvals, audit, jobs, and data export. |
| 9 | Desktop signing, notarization, and updater | Release credentials | Build scripts sign only when release credentials are present. The updater can download a release package and does not replace the running app or claim a signed install. |

## Not started by renaming folders

The target folders `apps/`, `packages/`, `modules/`, and `core/` are a logical map. Moving the repository into those names is deferred until the shell and shared API are stable.

## Blocked

- Pending platforms stay blocked until official API access exists.
- Desktop code signing needs the project's signing credentials.
- Profit stays blank until cost data exists.
- A live north-star run needs partner credentials. Mock mode does not count.
- The desktop updater can download a release package. Installing that package, and a desktop tray, are not implemented.

## Landed after the shell

- Durable jobs, member roles, approval center, audit, and data export.
- Commerce ADQA against the default decision package, official social history pull, and the live Shop path onto the shared model router.
- Shop locale on dashboard dates and money, canonical catalog read, honest workforce cost, and Vietnamese/English shop pages.
