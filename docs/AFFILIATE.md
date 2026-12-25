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

## Not verified yet

The Accesstrade client and the Shopee column names have not been checked against a real account or the official docs.
Do that before announcing the feature.
