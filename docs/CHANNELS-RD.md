# Nana — channel R&D (Instagram, Zalo OA, Threads)

Research date: **2026-12-14**. Every endpoint, field, limit and permission below was checked against the
official documentation listed under *Sources*, unless marked **UNVERIFIED**. Where official pages did not
state something, the item is listed in [Flagged: unverified or inferred](#flagged-unverified-or-inferred)
and the code treats it defensively. Nothing in this repo calls a live Meta / Zalo API unless
`NANA_SHOP_MODE=live`; no account or secret was used for this research (public docs only).

Product name: **Nana** (narna.org). Code keeps the `NANA_*` env namespace.

## Decisions

| Topic | Decision | Why |
|---|---|---|
| Instagram API setup | **Instagram API with Facebook Login** (Instagram professional account linked to the Facebook Page; host `graph.facebook.com`; the Page access token Nana already stores) | The brief asks for an account linked to the Page. Reuses the existing Page token + `X-Hub-Signature-256` check. |
| Instagram alternatives | Not built: *Instagram API with Instagram Login* (host `graph.instagram.com`, Instagram User token, `instagram_business_*` permissions) and *Instagram API with Unified Login* (Meta's **recommended setup for new integrations** in 2026, Business Integration System User tokens, no Page required) | Unified Login is the natural v2 once Nana wants IG accounts without a Page. Parsers already accept both comment payload shapes. |
| Zalo | Official Account only, Zalo OA Open API **v3.0** for messaging, **OAuth v4 + PKCE** for tokens | Docs split: OA endpoints are `/v3.0/oa/...`, token endpoint is `oauth.zaloapp.com/v4`. |
| Zalo personal accounts | **Not supported, not automated** | Zalo's official API only exposes OA; unofficial personal-account automation violates terms and is out of scope by policy. |
| Threads | Posting, replies (webhook or polling), insights; **no DMs** (API has none) | Capability flags say so; owner replies on `threads` are refused with a clear message. |

## Per-channel capability matrix (implemented vs not possible)

Served live by `GET /v1/shop/channels` (public) and `GET /v1/shop/shops/{id}/channels` (with status).

| Capability | Facebook | Instagram | Zalo OA | Threads |
|---|---|---|---|---|
| Receive DMs | yes | yes | yes | **not possible** (no DM API) |
| Reply to DMs (bot + owner inbox) | yes, 24h | yes, 24h (+7d `HUMAN_AGENT` for humans, needs approval) | yes, free 48h; 48h–7d billable (off by default) | **not possible** |
| Receive comments / replies | yes (`feed`) | yes (`comments`; Advanced Access) | not available via API | yes (`replies` webhook, or polling fallback) |
| Public comment reply | yes | yes (`POST /{comment}/replies`) | n/a | yes (reply container) |
| Private reply to a comment | yes (7d, 1 msg) | yes (7d, 1 msg; ≤750/h) | n/a | **not possible** (no DMs) |
| Publish | text posts, schedule (existing Pages service) | JPEG image posts, **Reels** | not built (Zalo article API exists, unverified) | text / image / video posts |
| Schedule publish | yes (10 min–30 d) | **not possible** (no API) | – | **not possible** (no API) |
| Insights | planned (existing registry) | not built (API exists) | not built | yes (views, likes, replies, reposts, quotes, followers) |
| Paid add-on | – | – | **ZNS order notification** (flagged, dev mode default) | – |
| Order extraction, quota, handoff | shared engine | shared engine | shared engine | comments only (public answers) |

"Not built" = the platform supports it, Nana does not use it yet. "Not possible" = the platform has no such API.

## Instagram (Facebook Login, Page-linked)

### Verified facts

* **Versions / hosts.** Docs show Graph `v27.0`. Messaging and Graph calls go to `graph.facebook.com` with a Page access token.
* **Send DM.** Page-linked accounts use the Messenger Send API: `POST /{PAGE_ID}/messages`, `recipient.id = IGSID`, `message.text`. IG-Login sample bodies for the same edge: `recipient:{id}` + `message:{text}`. ([send-messages][mp-send], [IG send][ig-send])
* **Text limit.** 1000 bytes UTF-8 per text message (documented for the IG-Login messaging edge). Nana splits longer bot replies on line/word boundaries into ≤1000-byte messages (Vietnamese letters are 2–3 bytes, so this matters). Private replies are never split (only one message is allowed).
* **Standard window.** 24h after the user's message (up to 7 days only for Click-to-Direct ad first messages). User actions that open it include sending a DM or commenting. ([send-messages][mp-send])
* **HUMAN_AGENT.** Tag lets a *human* reply within **7 days** of the user's message for issues that cannot be solved inside 24h; requires App Review + Business Verification ("Human Agent" feature in App Review → Permissions and Features); not available in standard access/dev mode; bots must not use it. Nana only uses it for owner replies, only when `NANA_HUMAN_AGENT_ENABLED=1`. ([human-agent][human-agent], [overview][ig-overview])
* **Private reply.** `POST /{IG_USER_ID}/messages`, `recipient.comment_id`, `message.text`. One message per comment, within 7 days of the comment; for Live only during the broadcast; follow-ups only if the user answers (24h). Requires `instagram_manage_comments` + `instagram_manage_messages`. ([private replies][ig-pr])
* **Rate limits (messaging).** Private replies to post/reel comments: 750 calls/hour/account; Send API text 100/s; audio/video 10/s; Conversations API 2/s. ([overview][ig-overview])
* **Reply to a comment.** `POST /{IG_COMMENT_ID}/replies` with `message`. Webhook `comments` (also `live_comments`, not automated by Nana). Requires `instagram_basic`, `instagram_manage_comments`, `pages_read_engagement`. ([comment moderation][ig-cm])
* **Webhooks.** `object: "instagram"`, `entry[].id` = IG professional account id, messages in `entry[].messaging[]`, comments in `entry[].changes[]` (`field: "comments"`, `value.comment_id`/`id`, `from.id`, `from.username`, `text`, `media.id`, `parent_id` for replies). Same `X-Hub-Signature-256` HMAC (app secret) as Messenger; GET handshake with `hub.verify_token`. Retries for up to 36h → dedupe on `mid`/comment id (done). App must be Live; Advanced Access is required for `comments`/`live_comments`; account must be public. ([webhooks setup][ig-wh], [fields][ig-whf], [examples][ig-whe])
* **Page-linked field permissions** for `messages`/`messaging_postbacks`: `instagram_basic`, `instagram_manage_messages`, `pages_manage_metadata`, `pages_read_engagement`, `pages_show_list`. `comments`: `instagram_basic`, `instagram_manage_comments`, `pages_manage_metadata`, `pages_read_engagement`, `pages_show_list`. ([fields][ig-whf])
* **Publishing.** Two steps: `POST /{IG_ID}/media` (container) → `POST /{IG_ID}/media_publish` (`creation_id`). Image: `image_url` (public, **JPEG only**, ≤8 MB, aspect 4:5–1.91:1). Reels: `media_type=REELS`, `video_url`, `share_to_feed`, `cover_url`/`thumb_offset`; ≤15 min, ≥3 s, ≤300 MB, 9:16 recommended. Caption ≤2200 chars, ≤30 hashtags, ≤20 @tags. Poll `GET /{container}?fields=status_code` (`FINISHED`, `IN_PROGRESS`, `ERROR`, `EXPIRED`, `PUBLISHED`; Meta suggests once a minute for ≤5 min). Requires `instagram_content_publish`; Page Publishing Authorization (PPA) must be completed if the Page requires it. ([content publishing][ig-pub], [media edge][ig-media])
* **No scheduling** in the publishing API (Nana publishes immediately and says so).
* **Not available on Instagram Messaging:** One-Time Notifications, Sponsored Messages, News Messaging, group chats. ([send-messages][mp-send], [IG send][ig-send])
* **2026 change that affects Facebook too:** from 2026-04-27 Message Tags `CONFIRMED_EVENT_UPDATE`, `ACCOUNT_UPDATE`, `POST_PURCHASE_UPDATE` return error 100. Nana never used them. ([send-messages][mp-send])

### Nana behaviour

* Connect: `POST /shops/{id}/channels/instagram/connect` finds the IG account of a connected Page, merges webhook fields into the Page subscription (never drops `feed`), stores `{page_pk, username}`. Token = the Page token (encrypted at rest in `shop_pages`).
* DM → shared engine (guardrails, price guard, quota, order extraction, handoff). Conversations/orders carry `channel="instagram"`; comment ids are stored as `ig:{id}`.
* Comment → price/answer rules identical to Facebook; private reply (first chunk ≤1000 bytes) + short public reply.
* A conversation created only from a private reply allows exactly that one message until the customer answers (owner reply returns 409 explaining why).
* Owner replies: ≤24h normal; 24h–7d `HUMAN_AGENT` only if enabled; otherwise 409.

### Permissions to request in App Review (Instagram)

`instagram_basic`, `instagram_manage_messages`, `instagram_manage_comments`, `instagram_content_publish`, `pages_show_list`, `pages_read_engagement`, `pages_manage_metadata`; feature **Human Agent** (optional). Business Verification is required for Advanced Access.

## Zalo Official Account

### Verified facts

* **OAuth v4 + PKCE.** `code_verifier`: 43 chars with upper, lower and digits, new per request; `code_challenge = Base64(SHA-256(verifier))` without padding. OA admin opens the permission URL, authorizes, Zalo redirects to the callback with `?code=…&oa_id=…` (code single-use, valid **10 minutes**). Exchange: `POST https://oauth.zaloapp.com/v4/oa/access_token`, `Content-Type: application/x-www-form-urlencoded`, header `secret_key: <app secret>`, body `code`, `app_id`, `grant_type=authorization_code`, `code_verifier`. ([auth][zalo-auth])
* **Tokens.** Access token valid **25 h** (`expires_in: 90000`); refresh token valid **3 months**, **single use** (a new refresh token is returned on each refresh and the old access token dies immediately). Refresh: same endpoint with `refresh_token`, `app_id`, `grant_type=refresh_token`, header `secret_key`. Nana rotates lazily (≤1h before expiry or on error `-216/-220/-124`) and via an admin cron endpoint, persisting the new pair immediately. ([auth][zalo-auth], [errors][zalo-err])
* **Permission groups** the app can request: send messages/notifications via OA, manage user messages, manage OA info, ads, articles, shop/orders, calling, plus receive-event groups for messages and users. ([auth][zalo-auth])
* **Webhook signature.** Header `X-ZEvent-Signature: mac=<hex>`, where `mac = sha256(appId + data + timestamp + OAsecretKey)`, `data` = the raw JSON body string; `timestamp` is the body's `timestamp` (ms). Not an HMAC. Nana hashes the raw request bytes (never a re-serialized object) and compares in constant time. ([user-send-message event][zalo-wh], [follow event][zalo-follow])
* **Inbound events.** `user_send_text|image|link|audio|video|sticker|location|business_card|file` with `sender.id`, `recipient.id` (OA id), `message.text`, `message.msg_id`; `follow` / `unfollow` carry `oa_id`, `follower.id`. ([zalo-wh][zalo-wh], [zalo-follow][zalo-follow])
* **Reply (consulting / "tin Tư vấn").** `POST https://openapi.zalo.me/v3.0/oa/message/cs`, header `access_token`, body `{recipient:{user_id}, message:{text}}`, text ≤ **2000 chars**. Responses are **HTTP 200 with `error != 0`** for business errors (Nana raises on it). From **2026-01-01** consulting messages inside the **48h** window are free and unlimited (`quota.remain` stays 8 until 2026-03-01, then the field disappears). ([send text][zalo-cs], [quota][zalo-quota])
* **Window.** The user must have interacted within **7 days** (`-230`: "User has not interacted with the OA in the past 7 days"; `-232` expired/no interaction). Policy page: free first 8 messages within 48h; beyond 48h each consulting message is billed (**55đ/message in the 2024 policy page**). Nana: bot replies are immediate; owner replies ≤48h free; 48h–7d only with `NANA_ZALO_PAID_CS_ENABLED=1`; >7d never. ([policy][zalo-policy], [errors][zalo-err])
* **User profile.** `GET https://openapi.zalo.me/v3.0/oa/user/detail?data={"user_id":"…"}` → `display_name`, `user_is_follower`, `shared_info`… used once per new conversation for the customer name. ([user detail][zalo-user])
* **ZNS (template notification by phone).** `POST https://business.openapi.zalo.me/message/template`, header `access_token`, body `phone` (`84…`), `template_id` (issued by Zalo after template approval), `template_data` (per template), `tracking_id` (≤48 chars, no special characters); `mode: "development"` sends only to app/OA admin phones; permission "send message via phone number". ([ZNS send][zalo-zns], [dev mode][zalo-zns-dev])
* **Error codes used:** `-216` access token invalid, `-220` expired/removed, `-124` (ZNS) invalid token, `-213` user has not followed OA, `-230`/`-232` interaction window, `-218` out of quota receive, `-221` OA must be verified, `-224` OA tier package required. ([errors][zalo-err], [ZBS errors][zalo-zbs-err])

### Nana behaviour

* Connect: `POST /shops/{id}/channels/zalo/oauth/connect-url` → returns Zalo permission URL (new verifier per attempt, stored encrypted with a 10-minute state). Callback `GET /v1/shop/channels/zalo/oauth/callback` (public, state-bound, single use) stores encrypted access+refresh tokens and redirects to `/shop?tab=channels&oauth=ok|error`. One OA per shop; an OA can't be shared between shops.
* Webhook `POST /v1/shop/channels/zalo/webhook` → signature check → shared engine. Conversations carry `channel="zalo"`, message ids `zalo:{msg_id}`.
* **ZNS add-on** (`PUT /shops/{id}/channels/zalo/zns`): off unless `NANA_ZALO_ZNS_ENABLED=1`, plan allows add-ons (Pro+), OA connected, owner supplied an approved `template_id`; param mapping restricted to `customer_name, order_id, total_amount, phone, address, items_text, shop_name`. Sent once per new order (never on order updates), `development` mode until `NANA_ZALO_ZNS_MODE=production`; failures never affect the order.
* **No personal-Zalo automation:** the adapter has no user-login, cookie, QR or unofficial-API code path; the capability catalogue states it.

## Threads

### Verified facts

* **Hosts.** `graph.threads.com` (also `graph.threads.net`), version path `v1.0`.
* **OAuth.** Authorization window `https://threads.com/oauth/authorize?client_id&redirect_uri&scope&response_type=code&state`; scopes `threads_basic` (required), `threads_content_publish`, `threads_read_replies`, `threads_manage_replies`, `threads_manage_insights`. Code valid 1 h, single use; the redirect appends `#_` (stripped). Exchange `POST https://graph.threads.com/oauth/access_token` (`client_id`, `client_secret`, `grant_type=authorization_code`, `redirect_uri`, `code`) → short-lived (1h) token + `user_id` (a JSON **number**; Nana keeps it exact as a string). Long-lived: `GET /access_token?grant_type=th_exchange_token&client_secret&access_token` (60 days). Refresh: `GET /refresh_access_token?grant_type=th_refresh_token&access_token` (token must be ≥24h old and unexpired; each refresh restarts 60 days). Permission grants last 90 days; refreshing extends them only for public profiles. ([tokens][th-tok], [long-lived][th-long])
* **Publishing.** `POST /{user}/threads` (`media_type` TEXT|IMAGE|VIDEO, `text`, `image_url`/`video_url` public) → `POST /{user}/threads_publish` (`creation_id`); Meta recommends ~30 s before publishing (Nana polls container status instead of sleeping). Text ≤ **500 chars** (emoji counted as UTF-8 bytes). Limits per profile per rolling 24h: **250 posts**, **1000 replies**. Before App Review only Threads testers can authorize. ([posts][th-posts], [overview][th-ov])
* **Replies.** Create with `reply_to_id` on `/{user}/threads` then `threads_publish`; needs `threads_manage_replies`, and the caller must own the root post (or hold `threads_keyword_search`/`threads_manage_mentions`). Read: `GET /{media}/replies` (top-level) or `/conversation` (all depths); needs `threads_read_replies`. Hide/approve via `/manage_reply`, `/manage_pending_reply`. ([create replies][th-reply], [replies & conversations][th-replies], [reply management][th-rm])
* **Webhooks.** Topics: `replies` (moderate), `delete`, `mentions`, `publish`. Reply payload: `values.field="replies"`, `values.value` = `{id, username, text, replied_to.id, root_post.{id,owner_id,username}, permalink, …}`. Requirements: Threads webhooks sub-use case, Live app (non-tech providers) or **Advanced Access** (tech providers), **business verification**, public account; no webhooks for private accounts. Hence the polling fallback. ([webhooks][th-wh])
* **Insights.** `GET /{user}/threads_insights?metric=views,likes,replies,reposts,quotes,followers_count[,clicks,follower_demographics]`; `views` is a time series, others `total_value`; `threads_manage_insights`. `follower_demographics` needs ≥100 followers. ([insights][th-ins])
* **No DM / inbox endpoints exist** in the Threads API reference index. ([llms index][th-index])

### Nana behaviour

* Connect via OAuth (`POST …/channels/threads/oauth/connect-url`, public callback). Token stored encrypted, auto-refreshed within 10 days of expiry (lazy + admin job).
* Reply handling reuses the Facebook comment rules (spam, intent, rate-limit, handoff when knowledge is missing, price guard, quota) but delivery is **one public reply** (≤500 chars cut on line boundaries) because Threads has no private channel. Replies by the shop itself and nested replies are ignored.
* `POST /shops/{id}/channels/threads/sync` polls the latest posts' replies when the webhook is not yet approved.

## Flagged: unverified or inferred

| # | Item | Status / mitigation |
|---|---|---|
| 1 | Page access token can call `GET /{page}?fields=instagram_business_account{id,username}` | The reference page lists a *Facebook User* token with `instagram_basic` + `pages_show_list`. Nana tries the Page token and falls back to a manually entered Instagram ID. The `username` subfield is assumed. |
| 2 | Merging IG webhook fields through the Page `/subscribed_apps` edge | Doc says to subscribe the Page with the fields selected in the dashboard; whether the call **replaces** the field list is Graph behaviour not confirmed here. Nana always sends the union (existing Page fields + `comments`). Failure is non-fatal and surfaced in account metadata; owners can also enable the fields in App Dashboard. Re-running Facebook "connect page" resets the Page's fields to the Facebook set — reconnect Instagram afterwards. |
| 3 | `messaging_type: RESPONSE` on Instagram sends | Required by Messenger Send API; the IG-Login samples omit it. Used for the Page-linked path (documented as "same API and message format"). |
| 4 | 1000-byte text limit on the Page-linked path | Documented for the IG-Login messaging edge; applied conservatively to Page-linked. |
| 5 | Exact Page-linked IG DM webhook payload | Docs show the messaging example under the Instagram-Login heading and state "payload structure can vary by authorization setup". Parser follows the documented shape and accepts both comment shapes (`comment_id` / `id`). Verify with a real test message. |
| 6 | Instagram publishing daily cap | Docs say 100 API posts/24h in one place and 50 for carousels in another. Nana's per-account cap is configurable (`NANA_CHANNEL_POSTS_PER_DAY_CAP`, default 25). |
| 7 | IG comment-reply length limit | Not stated; Nana truncates at 2000 chars. |
| 8 | Zalo permission-URL parameter names | The official page says to build the URL in Zalo for Developers; parameters (`app_id`, `redirect_uri`, `code_challenge`, `state`) come from the Zalo PHP SDK / community write-ups. |
| 9 | Zalo `code_challenge` alphabet | Docs: "Base64 without padding". Nana uses URL-safe Base64 (RFC 7636). If Zalo expects standard Base64, switch in `zalo.code_challenge`. |
| 10 | Zalo consulting-message price after 48h | Only the 2024 policy page (55đ) was found; 2026 pricing unverified. Feature is off by default. |
| 11 | Zalo webhook domain verification and replay window | Zalo requires verifying the webhook domain in the dashboard (steps not fetched). No timestamp tolerance is enforced; duplicates are dropped by `msg_id`. |
| 12 | ZNS price, template approval flow and OA requirements | Not researched; owner must follow Zalo's ZNS onboarding. Template parameter names are per template. |
| 13 | Threads webhook signature | Docs fetched do not state the header; Nana assumes the standard Meta `X-Hub-Signature-256` with the **Threads app secret**. Confirm at first live delivery. |
| 14 | Threads container status field name | Docs refer to the "media container status endpoint" and list values (`FINISHED`, `IN_PROGRESS`, `ERROR`, `EXPIRED`, `PUBLISHED`); `fields=status,error_message` is assumed. |
| 15 | Threads emoji counting | Doc says emoji count as UTF-8 bytes; Nana treats emoji/symbol ranges that way and Vietnamese letters as 1. |
| 16 | `NANA_FB_GRAPH_VERSION` default `v21.0` (existing Facebook code) | Instagram docs now show `v27.0`. Meta supports a version for ~2 years, so `v21.0` (Oct 2024) may already be retired. **Not changed in this PR** (would alter Facebook behaviour); set `NANA_FB_GRAPH_VERSION=v27.0` for live and re-test. IG uses `NANA_IG_GRAPH_VERSION` (default `v27.0`). |
| 17 | Zalo OA name | Not fetched after OAuth (only `Zalo OA {id}`); a `getoa`-style endpoint was not verified. |
| 18 | Instagram profile name for DM senders | Not fetched (User Profile API only verified for Instagram Login); comments carry `username`. |

## Sources

[mp-send]: https://developers.facebook.com/documentation/business-messaging/messenger-platform/send-messages
[ig-send]: https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/messaging-api
[ig-overview]: https://developers.facebook.com/documentation/instagram-platform/overview
[ig-pr]: https://developers.facebook.com/documentation/instagram-platform/private-replies
[ig-cm]: https://developers.facebook.com/documentation/instagram-platform/comment-moderation
[ig-pub]: https://developers.facebook.com/documentation/instagram-platform/content-publishing
[ig-media]: https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/media
[ig-wh]: https://developers.facebook.com/documentation/instagram-platform/webhooks/setup
[ig-whf]: https://developers.facebook.com/documentation/instagram-platform/webhooks/fields
[ig-whe]: https://developers.facebook.com/documentation/instagram-platform/webhooks/examples
[human-agent]: https://developers.facebook.com/docs/features-reference/human-agent/
[zalo-auth]: https://docs.zaloplatforms.com/docs/OA/bat-dau/xac-thuc-va-uy-quyen-cho-ung-dung-new
[zalo-wh]: https://docs.zaloplatforms.com/docs/OA/webhook/tin-nhan/su-kien-nguoi-dung-gui-tin-nhan
[zalo-follow]: https://docs.zaloplatforms.com/docs/OA/webhook/quan-ly/su-kien-nguoi-dung-quan-tam-hay-bo-quan-tam-oa
[zalo-cs]: https://docs.zaloplatforms.com/docs/OA/tin-nhan/tin-tu-van/gui-tin-tu-van-dang-van-ban
[zalo-quota]: https://docs.zaloplatforms.com/docs/OA/tin-nhan/quan-ly-tin-nhan/kiem-tra-han-muc-gui-tin-nhan
[zalo-policy]: https://oa.zalo.me/home/resources/news/thong-bao-chinh-sach-gui-tin-va-quy-dinh-phi-gui-tin_1433049880779375099
[zalo-user]: https://docs.zaloplatforms.com/docs/OA/quan-ly/quan-ly-thong-tin-nguoi-dung/truy-xuat-chi-tiet-nguoi-dung
[zalo-err]: https://docs.zaloplatforms.com/docs/OA/phu-luc/ma-loi
[zalo-zbs-err]: https://docs.zaloplatforms.com/docs/ZBS/bang-ma-loi
[zalo-zns]: https://docs.zaloplatforms.com/docs/ZBS/gui-tin-template-qua-sdt/api-gui-tin-qua-sdt/api-gui-tin
[zalo-zns-dev]: https://docs.zaloplatforms.com/docs/ZBS/gui-tin-template-qua-sdt/api-gui-tin-qua-sdt/api-gui-tin-su-dung-development-mode
[th-index]: https://developers.facebook.com/documentation/threads/llms.txt
[th-ov]: https://developers.facebook.com/documentation/threads/overview
[th-posts]: https://developers.facebook.com/documentation/threads/posts
[th-tok]: https://developers.facebook.com/documentation/threads/get-started/get-access-tokens-and-permissions
[th-long]: https://developers.facebook.com/documentation/threads/get-started/long-lived-tokens
[th-reply]: https://developers.facebook.com/documentation/threads/retrieve-and-manage-replies/create-replies
[th-replies]: https://developers.facebook.com/documentation/threads/retrieve-and-manage-replies/replies-and-conversations
[th-rm]: https://developers.facebook.com/documentation/threads/reply-management
[th-wh]: https://developers.facebook.com/documentation/threads/webhooks
[th-ins]: https://developers.facebook.com/documentation/threads/insights

All Meta pages were read via their `.md` mirrors or the live page on 2026-12-14; Zalo pages under
`docs.zaloplatforms.com` (the former `developers.zalo.me/docs` content moved there). Secondary write-ups
were used only to cross-check Zalo's webhook `mac` raw-body rule and the PKCE permission URL.
