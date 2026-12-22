# NARNA Existing Architecture

**Date:** 2026-12-20

## Runtime map

```text
Browser
  Landing / Ask / Console     -> cloud API /v1/agent, /v1/adqa
  /shop                       -> cloud API /v1/shop

Desktop process
  pywebview window
  local FastAPI desktop_server
  NarnaAgent, tools, local memory
  ~/.narna

iOS ShopCore
  /v1/shop
```

## Identity

Cloud organizations authenticate with an API key or email/password. A shop belongs to one organization. Desktop local mode can run without a cloud account. These are not yet one login that opens the same business workspace on web and desktop.

## Data

Shop operations live in SQL tables prefixed for shop, marketplace, TikTok, and commerce. Agent memory for Ask and Desktop lives in files. Canonical commerce rows were added beside shop orders. They do not replace those tables.

## Integrations

Shop adapters perform the network calls. The commerce registry describes capabilities and refuses pending platforms. Desktop social gateways in `src/uap` are a separate path used by the agent bot.

## What can stay

Vite React, FastAPI, SQLAlchemy, existing adapters, pywebview desktop packaging, and the shop API can stay. The application shell can be built on the current shop frontend without a framework migration.
