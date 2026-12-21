# Connections security

**Date:** 2026-12-21

## What stays true

- `/v1/connect/catalog` requires an org API key. An anonymous request returns 401.
- Catalog and account payloads do not include access tokens, refresh tokens, or client secrets.
- Shop overlay reads Page names, channel names, seller names, and shipping shop refs. It does not read token columns into the response.
- Unimplemented connectors cannot be authorized, credential-connected, or tested.
- Shop-managed connectors cannot be disconnected through Universal Connect. Disconnect stays in Social business.
- OAuth state, PKCE where already implemented, vault encryption, and workspace isolation are unchanged.
- The Setup view shows missing environment variable names and the callback URL. It does not accept a client secret.
- Write actions still stop at the approval gate.

## Checks run

- Backend tests cover catalog auth, tenant isolation, unimplemented authorize rejection, and credential rejection for an unimplemented connector.
- A browser check submitted an invalid Shopify token. The provider rejected it and the row stayed not connected.

## Remaining limits

- Universal Connect still stores one account per connector per workspace.
- There is no separate admin authentication. `/admin/integrations` opens the same signed-in Setup view.
- Anonymous exposure findings from earlier audits were not re-tested beyond the catalog 401 check.
- No live token refresh or revoke was exercised against Google or Microsoft in this environment.
