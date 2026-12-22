# Connections test report

**Date:** 2026-12-21  
**Environment:** local remediation checkout. No live Google, Meta, Shopify, or Microsoft account was available.

## Backend

`PYTHONPATH=src python3 -m pytest tests/test_universal_connect.py tests/test_universal_connect_providers.py -q`

Result: 10 passed.

Covered:

- Catalog requires an API key and does not mark Gmail connected without credentials.
- Google stand-in OAuth, tenant isolation, missing-connection tool result, and approval gate.
- Provider credential tests already in `test_universal_connect_providers.py`.
- New catalog test: requested apps are listed, WhatsApp stays `not_available`, unimplemented authorize returns 409, unimplemented credential connect returns 400, Instagram cannot be tested through Universal Connect, and tools are not registered for WhatsApp.

These tests use local stand-ins or rejection paths. They are not proof of a live provider.

## Frontend

`npx tsc -b` passed.

Browser checks against the local Connections page:

- Discover listed 54 applications, including Gmail, Instagram, WhatsApp, Shopify, GHN, Stripe, LinkedIn, and Shopee.
- No card showed a connected pill for the dash workspace.
- Search for Instagram returned one card. The detail page said the account is managed in Social business and that no account is stored.
- Gmail Connect opened the wizard and stopped at missing `NARNA_GOOGLE_CLIENT_ID` and `NARNA_GOOGLE_CLIENT_SECRET`. Authorization did not start.
- Status filter `not_available` showed 24 applications. WhatsApp had no Connect button.
- My Connections said no external account is connected.
- Setup showed the callback URL and missing Google client variable names.
- An invalid Shopify token was rejected with “Shopify shop could not be verified”, and the row stayed not connected. The rejected attempt was written to activity as `credentials.rejected`.
- At 390px width the page did not overflow horizontally.

## Not verified

- Live OAuth for any provider.
- A real read or write action against a customer account.
- Agent use of a live connection.
- Production deploy.
