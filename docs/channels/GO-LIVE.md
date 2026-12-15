# Taking Nana Shop channels live

Status on 2026-12-15: **only Facebook Page is live.** The code for every other channel is merged and tested against
recorded fixtures (`NANA_SHOP_MODE=mock`). What blocks each one is a platform account, an app approval or a credential,
not code. This file lists, per channel, what the **operator** (AVA Investment Group JSC dba Nana AI) must do, what is
already prepared, and text to paste into each review form.

Shared prerequisites (once, used by several channels):

- Legal: privacy policy section 7A and terms section 6A cover every channel (narna.org/privacy, /terms, /data-deletion).
- Company documents ready as PDF: enterprise registration certificate (Giấy chứng nhận đăng ký doanh nghiệp, no. 0110137092),
  business scope, a one-page company introduction, a utility bill or bank letter with the registered address (Meta asks for one).
- One real pilot shop that agrees to be named (needed by TikTok CS review and useful for every demo). Huyền Cơ is the in-house pilot.
- `NANA_SHOP_MODE=live` and `NANA_SHOP_SECRET_KEY` on the VPS (`/opt/narna/web/deploy/selfhost/.env`), then redeploy.
- AI provider: Shop replies send buyer messages to the configured LLM. Before submitting reviews, use a **paid** model key
  (Gemini API paid tier or a paid OpenRouter model). Free tiers may use prompts to improve their models, which reviewers
  and the privacy policy do not allow for buyer data.

| Channel | Who approves | Operator must | Time (typical) |
|---|---|---|---|
| Instagram | Meta App Review + Business Verification | Verify the business in Meta Business Manager, add IG use case to the existing Meta app, submit review | 1–3 weeks |
| Threads | Meta App Review (Threads use case) | Add Threads use case + testers, submit review; until approved, add shops as testers | 1–3 weeks |
| Zalo OA | Zalo for Developers | Create Zalo app, link the Nana OA, verify webhook domain, set 3 secrets | days |
| TikTok Shop (VN) | TikTok Shop Partner Center | ISV registration (company docs), create app, request Customer Service scope with pilot plan + demo | 2–4 weeks |
| Shopee | Shopee Open Platform | Fastest: pilot shop's own *Seller In House System* app. ISV route needs live product + pentest for unmasked PII | days (in-house) / weeks (ISV) |
| Lazada | Lazada Open Platform | Register Software Developer (and, deliberately, Service Provider — irreversible), apply ERP System category | 1–2 weeks |
| GHN / GHTK | nobody (shop's own account) | Nothing platform-side. Each shop pastes its own token. Test on GHN staging first | same day |

## Instagram (Meta)

Operator:
1. Meta Business Manager → Security Center → **Business Verification** for AVA Investment Group JSC (upload registration certificate, domain narna.org verified by DNS TXT or meta tag).
2. Existing Meta app (the one Facebook uses) → Add use case *Instagram API with Facebook login*; Webhooks → Instagram: callback `https://api.narna.org/v1/shop/channels/instagram/webhook`, verify token = `NANA_FB_VERIFY_TOKEN`; subscribe `messages`, `messaging_postbacks`, `comments`.
3. App Review → request **Advanced Access** for the permissions below, each with its text and a screencast (script below).
4. Optional later: *Human Agent* feature, then set `NANA_HUMAN_AGENT_ENABLED=1`.

Permission justifications (paste per permission):

- `instagram_basic`: "Nana Shop shows the shop owner which Instagram professional account is connected (username and ID) so they can confirm the right account before Nana replies on it."
- `instagram_manage_messages`: "Shop owners connect their Instagram professional account so Nana can answer customer DMs about products, prices and delivery using the product information the owner entered. Nana only replies to people who messaged the shop first and within the 24-hour window. Conversations Nana cannot answer, complaints and requests for a person are handed to the owner, who replies from the Nana inbox."
- `instagram_manage_comments`: "When a customer comments on the shop's post asking about price or availability, Nana replies to the comment and can send one private reply with the product details. Spam comments are ignored and auto-replies are limited per customer per hour."
- `instagram_content_publish`: "Shop owners write or schedule image posts and Reels in Nana and publish them to their own Instagram account. Nothing is published without the owner pressing Publish or setting a schedule."
- `pages_show_list`, `pages_read_engagement`, `pages_manage_metadata`: "Needed to list the Facebook Pages the owner manages, find the Instagram account linked to the selected Page and subscribe that Page to webhooks."

Screencast script (one recording, 2–3 minutes, English UI captions):
1. Log in to narna.org/shop as the test shop owner. 2. Channels → Instagram → Connect; complete Facebook Login and pick the Page; show the connected username. 3. From a second Instagram account, DM the shop "Do you have the basic tee in M?"; show Nana's reply arriving in Instagram and in the Nana inbox. 4. Comment "price?" on a shop post; show the public reply and the private reply. 5. Send "I want to talk to a person"; show the handoff badge and the owner replying from Nana. 6. Publish an image post from Nana; show it on Instagram. 7. Disconnect Instagram in Nana.

## Threads (Meta)

Operator:
1. Same Meta app → Add use case *Access the Threads API*; redirect `https://api.narna.org/v1/shop/channels/threads/oauth/callback`; set `NANA_THREADS_APP_ID`, `NANA_THREADS_APP_SECRET`, `NANA_THREADS_VERIFY_TOKEN`.
2. Until review passes, add each pilot shop's Threads account under *Roles → Threads Testers* (they must accept in Threads settings).
3. Request review for `threads_basic`, `threads_content_publish`, `threads_read_replies`, `threads_manage_replies`, `threads_manage_insights`. Webhooks (`replies`) need Advanced Access; until then Nana polls ("Đồng bộ bình luận").

Justification (paste, adapt per permission): "Shop owners publish their own posts to Threads from Nana, see replies to those posts in one list and answer them publicly; Nana drafts answers from the shop's product information. Insights show the owner how each post performed. Threads has no private messages and Nana sends none."

## Zalo Official Account

Operator:
1. developers.zalo.me → create app (company account), activate, register *Official Account API*. The OA must be verified (xác thực) for messaging APIs.
2. OAuth callback `https://api.narna.org/v1/shop/channels/zalo/oauth/callback`; webhook `https://api.narna.org/v1/shop/channels/zalo/webhook`; verify the domain narna.org in the dashboard; tick message + follow events.
3. Put `NANA_ZALO_APP_ID`, `NANA_ZALO_APP_SECRET`, `NANA_ZALO_OA_SECRET_KEY` in the VPS `.env`; add a cron every 6 h: `POST /v1/shop/admin/channels/refresh-tokens` with `X-Admin-Token`.
4. ZNS is optional and paid per message by Zalo; leave it off for launch.

## TikTok Shop (Vietnam)

Operator (Partner Center, partner.tiktokshop.com):
1. Register as **ISV / App developer**, region Vietnam, upload company documents.
2. Create the app. Pick a category on TikTok's unmasked-data list (multi-channel / OMS / CRM) so order recipient data is usable; the category cannot be changed later.
3. Redirect `https://api.narna.org/v1/shop/tiktok-shop/oauth/callback`, webhook `https://api.narna.org/v1/shop/tiktok-shop/webhook`; set `NANA_TIKTOK_APP_KEY`, `NANA_TIKTOK_APP_SECRET`, `NANA_TIKTOK_SERVICE_ID`; cron hourly `POST /v1/shop/tiktok-shop/admin/sync`.
4. Request the **Customer Service** scope with: demo video (≥ 10 s, MP4) of the Nana inbox, screenshots, test account + reviewer steps, and a pilot plan.

Pilot plan text (fill the shop names):
"Nana Shop is a multichannel customer-service and order assistant for Vietnamese online sellers. It already runs on Facebook Messenger for [N] shops. Pilot on TikTok Shop VN, [month]: [Shop A], [Shop B]. Each pilot shop uses Nana to read buyer conversations, get AI-drafted answers based on its own product catalogue, and take over any conversation at any time. Nana never sends marketing messages and only replies inside conversations the buyer started."

## Shopee

Recommended launch path: the pilot shop (e.g. Huyền Cơ if it sells on Shopee) creates a **Seller In House System** app on open.shopee.com with its own seller account; Nana uses that app's partner ID/key for that shop only. No ISV registration or pentest needed.
ISV path (many shops): Third-party Partner Platform account, live product URL + trial login, app category *ERP System*, and a black-box penetration-test report for unmasked buyer PII in Vietnam. Without the report Nana still works but recipient fields stay masked.
Console for either path: redirect domain `api.narna.org`, declare the VPS IP `46.62.163.209`, push URL and push key; env `NANA_SHOPEE_PARTNER_ID`, `NANA_SHOPEE_PARTNER_KEY`, `NANA_SHOPEE_PUSH_KEY`.
Nana never reads or answers Shopee buyer chat (closed to third parties, chatbots banned).

## Lazada

Operator: open.lazada.com → register role *Software Developer*; apply for category *ERP System* (orders/products); later *ERP IM Chat* for chat. Registering as *Service Provider* (to list on the Service Marketplace) is **permanent and cannot be changed**: do it only with the company account, after the pilot works. For a single pilot shop, *Seller In-house APP* (≤ 30 whitelisted sellers) is enough. Then set the app key/secret from `docs/channels/LAZADA.md` and keep `NANA_LAZADA_IM_ENABLED=0` until IM approval.

## GHN / GHTK

No platform approval. Each shop connects its own account in Nana → Vận chuyển (GHN: token from developer.ghn.vn + ShopId; GHTK: API token + partner code). First live test on GHN staging (tick *Môi trường thử nghiệm*). Can be marked **Live** on /business once one real waybill has been created and tracked.

## After each approval

1. Put the credentials in the VPS `.env`, redeploy.
2. Connect the pilot shop, run the live smoke test in that channel's doc.
3. Change the channel's `status` to `live` in `web/frontend/src/pages/business/content.ts` (only then).
