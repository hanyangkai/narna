# Connections and Social business test report

## Connections

Catalog load was verified locally and on production. A new account had no connected provider.

Every OAuth connector on both catalogs was `needs_operator_credentials`. Production Gmail and Drive cards named the missing variables `NARNA_GOOGLE_CLIENT_ID` and `NARNA_GOOGLE_CLIENT_SECRET`.

`POST /v1/connect/gmail/authorize` returned 409 locally and on production. The response said Google OAuth client credentials are not configured and the connection was not started. The production redirect URI in that error was `http://api.narna.org/v1/connect/oauth/callback`.

Gmail test without a connection returned `not_connected`. An invalid Shopify token was rejected. Unknown OAuth state did not complete a connection.

Trello, Shopify, and WooCommerce need real store credentials. Those live connections were not authorized for this audit. Meta remains managed inside Social business and was not connected.

No connector is verified as a working account connection. Token refresh, revoke of a live grant, webhook delivery, and provider API calls were blocked by the missing connections.

## Social business

On the audited branch, `/app/social-business` opened and the sidebar said Social business. The page said a channel must be connected to activate, showed test mode, and marked Facebook and Instagram as not connected. A second shop sidebar remained inside the app. Screenshot: `ui_social_recheck.png`.

On production, the same area was still labeled Shop workspace.

Shop create API returned success for the local audit account. That record is not a connected sales channel.

Inbox, comments, publishing, scheduling, products, orders, fulfillment, shipping, and analytics were not completed as business workflows. Live channel credentials were not available, and the UI stayed on the connection gate.

## Settings

Account, plan, and usage rendered for the signed-in user. Members, roles, sessions, and account deletion are not on the settings page. Export and deletion APIs exist and were not fully exercised from the UI. Account deletion was not run.
