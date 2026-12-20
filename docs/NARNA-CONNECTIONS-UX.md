# NARNA Connections UX

**Date:** 2026-12-20  
**Route:** `/app/connections`  
**Also opens from:** `/app/integrations`

## What the page shows

- Search and category filter over the connector catalog.
- Status for each provider: connected, not connected, waiting for Google OAuth setup, not available yet, or connection error.
- For Gmail, Drive, and Calendar: connect with read access, and where the manifest allows it, connect with read and write.
- For a stored account: account label, granted scopes, last use, test, reconnect, and disconnect.
- Recent activity from the workspace audit log.

The page does not show a connected account unless the API returns one. If Google client credentials are missing, Connect returns the missing variable names and the redirect URI the operator must register. The account stays disconnected.

## Chat

The composer does not add a separate app runner. When a live model calls a connector tool:

- A missing connection returns `not_connected` and `connectPath` `/app/connections`.
- A missing scope returns `insufficient_scope`.
- Send and calendar create stop at the approval gate.

There is no live model key in the current local `/app` environment, so a chat turn cannot yet demonstrate a Gmail read in the browser. The tool path is covered by backend tests against a local Google stand-in.

## Shop channels

Facebook, Instagram, Zalo, Shopee, and the other shop channels stay in `/shop`. Connections links there and does not duplicate those connect forms.
