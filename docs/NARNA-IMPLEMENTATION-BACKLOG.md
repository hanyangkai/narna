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
| 9 | Desktop signing, notarization, and updater | Release credentials | Build scripts sign only when release credentials are present. The updater downloads a package and can replace files in a packaged install root. A source checkout keeps the package. The install does not claim the package was signed. |

## Not started by renaming folders

The target folders `apps/`, `packages/`, `modules/`, and `core/` are a logical map. Moving the repository into those names is deferred until the shell and shared API are stable.

## Blocked

- Pending platforms stay blocked until official API access exists.
- Desktop code signing needs the project's signing credentials.
- Profit stays blank until cost data exists.
- A live north-star run needs partner credentials. Mock mode does not count.
- A signed or notarized desktop build still needs release credentials. The updater install path is tested against a temporary install root, not against a signed release.

## Landed after the shell

- Durable jobs, member roles, approval center, audit, and data export.
- Commerce ADQA against the default decision package, official social history pull, and the live Shop path onto the shared model router.
- Shop locale on dashboard dates and money, canonical catalog read, honest workforce cost, and Vietnamese/English shop pages.
- Commerce analytics and the channel order list read canonical order fields, with `shop_orders` as the fallback. Legacy shop orders are backfilled as `legacy_shop`. Owner knowledge price and stock stay authoritative. Profit stays null when cost is missing.
- Closing the desktop window hides it when a tray backend is available. The local server keeps running until Quit. A missing tray backend is reported and closing the window still quits.
- A downloaded desktop package can be installed into a packaged install root, with zip-slip rejected. This does not claim a signed install.
- Content drafts and the shared inbox read canonical rows, with the shop tables as fallback. Commerce agent runs record canonical evidence ids.
- Schema revision `2026-12-20-canonical-content-inbox` is recorded at startup. Existing `create_all` and additive alters stay.
