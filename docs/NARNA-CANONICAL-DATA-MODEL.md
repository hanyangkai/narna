# NARNA Canonical Data Model

**Status:** Target model. Current stores are listed so the migration can be additive.  
**Date:** 2026-12-20

## 1. Why this model exists

Facebook, TikTok Shop, Shopee, and Shopify can be analyzed together only if NARNA stores one business language. Each connector may keep its own tables during migration. Analytics and agents must read the canonical record.

Normalization must not discard the platform payload. A later API change is replayed from the stored raw body.

## 2. What exists today

| Business fact | Current store | Limit |
| --- | --- | --- |
| Organization | `organizations` | Tenant is the API key org. No member rows. |
| Shop | `shops` | One shop belongs to one org. |
| Brand | `shop_ci_brands` | Language defaults to `vi`. |
| Channel account | `shop_channel_accounts` and marketplace / TikTok account tables | Several account tables. |
| Product | `ShopKnowledge.data_json` products | JSON catalog, not a product table. Owner price is the source of truth. |
| Marketplace product merge | `merge_products_into_knowledge` | Does not overwrite owner prices. |
| Commerce listing | `shop_ci_listings` | Filled from the knowledge catalog. Marketplace snapshot helper is unused. |
| Order | `shop_orders` | Marketplace `NormalizedOrder` is mapped into this table. Amounts are integers. Currency defaults to `VND`. |
| Marketplace order link | `shop_mp_order_links` | External order id, raw status, fingerprint. |
| Customer | Shop CRM tables | Merge on phone or same-channel handle. |
| Campaign / ads | Shop ads tables | Currency default `VND`. |
| Content | Shop content drafts and `shop_ci` content rows | Not a cross-platform content record with provenance fields. |
| Interaction | Conversations, messages, comments | Read by the unified inbox. |
| Inventory history | `shop_ci_inventory_events` | Append-only. Catalog stock stays in knowledge JSON. |
| Sync | `shop_ci_sync_state`, dead-letter rows, webhook ledgers | Per connector checkpoint, not per canonical record. |

`NormalizedOrder` already carries a shared shape for marketplaces: external id, status, buyer, items, total, currency, timestamps. That shape is the closest current precursor. It is not stored as its own canonical row, and the raw order JSON is not retained on the link.

## 3. Target entities

| Canonical entity | Sources |
| --- | --- |
| Organization | NARNA |
| Brand | NARNA |
| Channel account | Facebook, TikTok, Zalo, and later platforms |
| Product | Shopee, Shopify, owner catalog |
| SKU / variant | Each store listing |
| Order | Marketplace and website |
| Customer | CRM and shop conversations |
| Campaign | Meta Ads, TikTok Ads, Google Ads |
| Content | Social platforms and the content studio |
| Interaction | Comments and messages |
| Transaction | Commerce and payment |
| Inventory | Stores and warehouses |

## 4. Required fields on every synced record

| Field | Purpose |
| --- | --- |
| Internal id | NARNA primary key |
| External platform id | Id from the source platform |
| Organization id | Tenant boundary |
| Store or channel id | Which connected account produced the row |
| Source platform | `shopee`, `facebook`, `tiktok_shop`, … |
| Source timestamp | Time the platform assigned |
| Last sync timestamp | Time NARNA last accepted a sync |
| Data provenance | Connector key, sync or webhook, adapter version |
| Permission scope | Which authorization allowed the read |
| Version or revision | Detect stale writes and conflicts |
| Sync status | `synced`, `stale`, `conflict`, `error`, `pending` |

Money is stored as integer minor units plus an ISO currency code. Floating point is not used for totals.

## 5. Raw payload

Each accepted sync or webhook stores:

- payload hash
- received time
- connector key
- external id
- raw body, access-controlled
- mapping version used to produce the canonical row

The raw body is for replay and support. Business screens read the canonical fields. A mapping change can rebuild canonical rows from retained payloads.

## 6. Ownership rules already in the Shop code

These rules stay:

- Owner-edited catalog price and stock are not overwritten by a marketplace merge.
- CRM identity merges only on phone or the same channel handle.
- Playground orders are excluded from commerce revenue.
- Missing cost, ads spend, or fees stay null. Profit is not invented.
- A stale listing snapshot does not overwrite catalog stock.

## 7. Migration sequence

1. Add canonical tables and the raw payload table. Do not drop Shop tables.
2. On the next successful marketplace and TikTok sync, write the canonical row and the listing snapshot, and keep writing `shop_orders`.
3. Point commerce catalog and analytics at canonical rows, with a fallback read of `shop_orders` until backfill finishes.
4. Backfill existing orders from current tables. Mark provenance as `legacy_shop` where the raw payload was never stored.
5. Only after agents and the dashboard read canonical rows, stop adding new platform-specific fields to business modules.

Existing shops keep working during steps 1–3 because the current order and knowledge paths remain readable.
