# Connections setup

**Date:** 2026-12-21

## Where to look

- User UI: `https://narna.org/connections`
- Local UI used for this change: the signed-in `/connections` page
- Setup checklist: `/connections/setup` and `/admin/integrations`
- Callback path for Microsoft, Slack, Notion, Linear, Asana, HubSpot, and Salesforce: `/v1/connect/oauth/callback`
- Google connectors reuse the sign-in callback already registered on the Google client: `/v1/auth/oauth/google/callback`. Set `NARNA_CONNECT_REDIRECT` only when the Google client also lists that exact connect callback.

## Operator variables

Set these on the server only. Do not put client secrets in the frontend.

- `NARNA_GOOGLE_CLIENT_ID` and `NARNA_GOOGLE_CLIENT_SECRET`
- `NARNA_MICROSOFT_CLIENT_ID` and `NARNA_MICROSOFT_CLIENT_SECRET`
- `NARNA_SLACK_CLIENT_ID` and `NARNA_SLACK_CLIENT_SECRET`
- `NARNA_NOTION_CLIENT_ID` and `NARNA_NOTION_CLIENT_SECRET`
- `NARNA_LINEAR_CLIENT_ID` and `NARNA_LINEAR_CLIENT_SECRET`
- `NARNA_ASANA_CLIENT_ID` and `NARNA_ASANA_CLIENT_SECRET`
- `NARNA_HUBSPOT_CLIENT_ID` and `NARNA_HUBSPOT_CLIENT_SECRET`
- `NARNA_SALESFORCE_CLIENT_ID` and `NARNA_SALESFORCE_CLIENT_SECRET`
- Optional `NARNA_TRELLO_API_KEY`
- `NARNA_CONNECT_REDIRECT` when the public callback must be pinned
- `NARNA_APP_ORIGIN` so the OAuth callback returns to the app
- `UAP_WORKSPACE_KEY` for vault encryption

Names are also listed in `web/backend/.env.example` and `web/deploy/selfhost/.env.production.example`.

## User connection

1. Open Connections.
2. Choose an implemented application.
3. If the row says Requires setup, stop. An operator must add the provider client.
4. OAuth applications open the provider page. API-key applications are stored only after the provider accepts the credential.
5. Facebook, Instagram, Shopee, GHN, and the other shop rows open Social business.

## Deploy

This change is not deployed by itself. After review, a normal main deploy picks up `src/uap` and `web`. Do not treat a catalog row as live until a real account has been authorized and tested.
