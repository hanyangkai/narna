# Affiliate section (Tiếp thị liên kết)

Tab inside `/social-business`: Today, Create posts, Commission, Connections.
Backend: `web/backend/app/shop/affiliate/`. Frontend: `web/frontend/src/pages/shop/AffiliatePane.tsx`.

## Flow

1. The user pastes a product link and types the price, rate and what they know. NARNA does not scrape marketplaces.
2. One draft per channel (Facebook, Threads, TikTok), each with its own code and tracking link.
3. An owner or admin approves. Facebook posts now or on schedule when a Page is connected. Other channels wait
   under Today for the user to copy, post, and mark as posted.
4. Commission is matched to a post by its code. Sales without a code stay in a separate row, so rows always add up.

## Rules

- A post without a tracking link cannot be approved.
- Every post carries a line saying it has an affiliate link. The server adds it when it is missing.
- The Accesstrade key is encrypted and only its last four characters are returned.
- Rejected commission is shown but never added to the total. Rows that cannot be read are reported, not counted as 0.

## Sources

- Accesstrade: approved campaigns, link creation, transactions (last 90 days, on demand).
- Shopee Affiliate: CSV report upload. Uploading a file again updates its rows.

With `NANA_SHOP_MODE=mock`, links use the `accesstrade.invalid` domain and nothing is sent.

## Checked, and not checked

- Request and response fields match the official docs at https://developers.accesstrade.vn (read 2026-12-25), and the
  live API refuses a wrong key the way the client expects.
- No real Accesstrade account has been used yet: link creation and commission still need one real run.
- The docs do not give a time zone for transaction times. They are read as UTC, so sales near midnight on the first
  or last day of a month could land in the wrong month if that is wrong.
- Shopee's report column names come from community sources. A file with other columns is refused, not misread.
