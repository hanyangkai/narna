# Connections architecture

**Date:** 2026-12-21  
**UI:** `/connections`, `/connections/:providerId`, `/connections/setup`, `/admin/integrations`  
**API:** existing `/v1/connect` routes

## Flow

Catalog row → honest status → OAuth or credential check, or a Social business link → encrypted vault or shop table → action runtime → agent toolbelt → audit log.

Shop adapters remain the source of Facebook, Instagram, Threads, Zalo, Shopee, Lazada, TikTok Shop, GHN, and GHTK connections. Connections reports those accounts and never returns their tokens.

## Catalog

`src/uap/universal_connect/manifests.py` holds two kinds of rows:

- Implemented connectors with real actions. These can be authorized or verified.
- Directory rows for requested apps that have no handler. These have `implemented: false`, no actions, and status `not_available`.

`GET /v1/connect/catalog` overlays shop account labels for the current org. A shop row is `connected` only when a shop table has a connected account. Otherwise it stays `managed_in_shop`.

## What this change does not add

- A second OAuth stack.
- Live adapters for apps that still have no handler.
- Multiple Universal Connect accounts for the same connector. The vault still stores one account per connector. Shop rows can show more than one connected Page or seller.
- Provider webhook subscriptions. The existing workspace hook secret remains.
- A department permission engine. Agent grants remain the existing per-agent allow list.

## UI

The Connections page reads the catalog and shows Discover, My Connections, Categories, Activity, Permissions, and Setup. Connect opens a short wizard. If operator credentials are missing, the wizard stops and the account stays disconnected.
