# Marketplace channels: how they plug in (and how others plug into them)

Shopee and Lazada live in self-contained packages so they do not collide with the concurrent work on the channel-adapter
abstraction (Instagram / Zalo OA / Threads), TikTok Shop, shipping (GHN / GHTK) and the CRM dashboard.

```
web/backend/app/shop/channels/            (namespace package: intentionally NO __init__.py, so it cannot conflict with one added elsewhere)
  marketplace/   shared, channel-agnostic: base.py (interface) registry.py models.py service.py reviews.py chat.py push.py router.py
  shopee/        adapter.py client.py mock.py config.py
  lazada/        adapter.py client.py mock.py config.py
docs/channels/   SHOPEE.md LAZADA.md PLUGGING-IN.md
web/backend/tests/test_shop_mp_*.py mp_support.py
web/frontend/src/pages/shop/ChannelsTab.tsx
```

## Shared files touched (merge-conflict map)

| File | Change |
|---|---|
| `web/backend/app/shop/router.py` | +3 lines at the end of `install_shop`: `install_marketplaces(app)` |
| `web/frontend/src/pages/shop/ShopApp.tsx` | +1 import, +1 tab entry, +1 render line |
| `docs/SHOP-ASSISTANT.md` | +1 pointer line |

No change to `models.py`, `engine.py`, `knowledge.py`, `orders.py`, `database.py`, `conftest.py` or any existing test. Tables are new and prefixed
`shop_mp_*` (created by `Base.metadata.create_all` as soon as `channels/marketplace/models.py` is imported by `install_shop`). Marketplace orders
reuse `shop_orders` (`source='shopee'|'lazada'`, `conversation_id=NULL`) and the knowledge base reuses `normalize_knowledge`'s product shape.

### Order channel column

The brief asks for `channel='shopee'`. `shop_orders` has no `channel` column; the existing `source` (String(16), already `messenger`/`playground`)
is that column and is what adapters write. If the channel-adapter refactor adds or renames it, change the single `source=acc.channel` in
`marketplace/service.upsert_order`.

## The adapter interface (`marketplace/base.py`)

A stateless `MarketplaceAdapter` receives a `TokenSet` per call. Required: `is_configured`, `authorize_url`, `exchange_callback`, `refresh`,
`iter_orders`, `get_orders`, `iter_products`, `verify_webhook`, `parse_webhook`. Optional (default raises `NotSupported`): `iter_reviews`,
`reply_review`, `iter_chat_sessions`, `iter_chat_messages`, `send_chat_message`, `describe_shop`. `capabilities()` returns
`available | flagged | not_possible | deferred | unverified` per feature with a human reason — the UI and `GET …/marketplaces` render it, which is how
"Shopee has no chat" is surfaced rather than hidden.

Everything channel-agnostic is in `service.py` (accounts, encrypted tokens, refresh-under-lock with rotation, order upsert, product merge),
`reviews.py` (sync → draft → approve), `chat.py` (history, draft, owner-approved send), `push.py` (verify → dedupe → ack → background
processing) and `router.py` (HTTP). A channel never touches the database.

### Adding another marketplace (e.g. TikTok Shop)

1. `channels/tiktok_shop/` with `adapter.py` (subclass `MarketplaceAdapter`), a live client, a mock client returning real response shapes, `config.py`.
2. `__init__.py`: `register_marketplace("tiktok_shop", build_adapter)` and add `tiktok_shop` to the `from .. import lazada, shopee` line in
   `marketplace/router.py::install_marketplaces` (or import it from your own `install` hook).
3. Tests: copy the pattern in `test_shop_mp_lazada.py` (signing vectors, request shape via a fake transport, mock end-to-end, push signature).

`test_new_marketplace_plugs_in_without_touching_core` proves steps 1–2 are sufficient for authorization, listing and product sync.

## Channel-adapter abstraction (Instagram / Zalo OA / Threads)

Those are *conversation* channels (inbound message → reply). Marketplaces are *commerce* connectors (orders, catalogue, reviews) with an optional
chat. Two integration options, neither requires editing this code:

* **Parallel** (what exists): keep both abstractions; the unified inbox/CRM reads `shop_orders` (all channels) and, for chat, `shop_mp_chat_*`.
* **Bridge**: wrap a `MarketplaceAdapter` that reports `chat.enabled` in a thin conversation-channel adapter — `iter_chat_sessions` /
  `iter_chat_messages` ↔ inbound events, `send_chat_message` ↔ reply, `verify_webhook`/`parse_webhook` (`chat_message`, `chat_session` events) ↔
  webhook ingress. Keep the approval-only rule: for Lazada the abstraction's reply path must stay behind the owner's explicit send.
  Shopee must never be bridged (`chat.status = not_possible`).

## Shipping (GHN / GHTK), CRM, TikTok Shop order fan-in

* `shop_mp_order_links(account_id, external_order_id → order_id)` gives the marketplace id for any synced `ShopOrder` (e.g. to print Shopee/Lazada
  tracking or push a fulfilment status back later).
* `service.add_order_listener(fn)` — `fn(db, account, order, "created"|"updated")` runs inside the sync for every created/updated order (also from
  push and manual sync). Use it to create a GHN/GHTK shipment, update CRM customer records or emit events. Listener exceptions are logged and
  swallowed; keep listeners fast and idempotent (orders are re-announced as `updated` when their status/items/address fingerprint changes).
* Shipping is *not* done for Shopee/Lazada orders by Nana: both marketplaces run their own logistics (Shopee `v2.logistics.*`, Lazada
  fulfilment APIs are out of scope here).
* For a CRM dashboard, `GET /v1/shop/shops/{id}/orders` already returns marketplace orders with `source`, and `GET …/marketplaces` returns
  connection health (`warnings`: `reauth_required`, `authorization_expiring`, `revoked`).

## Safety invariants (tested)

* Mock mode never constructs a live client; live mode refuses to start a flow without credentials (`503 not_configured`).
* Tokens are encrypted at rest (`security.encrypt`) and never returned by any API; webhook secrets live only in env.
* Push requests without a valid platform signature are rejected (401/403) and unconfigured keys fail closed (503).
* AI never posts: review replies and Lazada chat need an explicit owner call; guardrails (links, unknown prices, commitments) run on AI and
  owner text.
* Shopee buyer chat does not exist in code and is declared `not_possible` in the API/UI/docs.
