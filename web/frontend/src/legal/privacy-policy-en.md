# Privacy Policy

**Operator / controller:** AVA Investment Group JSC, doing business as Nana AI. Vietnam enterprise no. 0110137092.

**Contact for privacy requests:** ed@narna.org

**Effective date:** 25 December 2026

## 1. What this covers

narna.org, api.narna.org, the web console, and the hosted API of Nana AI (formerly NARNA). Software you run entirely on your own machine (for example the open-source agent or desktop app in local mode) keeps its data on your device; this policy covers only data that reaches our servers.

## 2. What we collect

- **Account data:** email address and optional display name you provide at signup; we create an organisation name from your name or email local-part; your plan; and API keys we issue (stored as a hash on our servers — the full key is shown once at signup).
- **Billing data:** plan, payment network, token (USDC/USDT), expected amount, invoice status, transaction hash when confirmed, and the treasury wallet address you pay to. Blockchain transactions are public by nature.
- **Content you send to hosted features:** decision runs, events, evidence, prompts and scores ingested via the API, and related traces. **Retention:** hosted trace history is kept up to **7 days** on the free plan and up to **365 days** on Pro and paid cloud plans (see pricing page “History”).
- **Technical data:** IP address, browser user-agent, request metadata used for rate limiting and abuse prevention (in-memory per-minute counters when Redis is not configured; Redis-backed counters when configured).
- **Browser storage:** your Nana AI API key (`uap_api_key` in local storage) so you stay signed in. BYOK model settings you save in the web console are stored on our servers in your organisation’s `llm_config_json` field when you use **PUT /v1/agent/models** (provider, API key, optional base URL, and model names). Prompts you send through Ask with a key only in the browser are not stored on free tier unless you persist settings server-side.
- **Fonts:** we load typography from self-hosted font files on narna.org. We do not load third-party advertising or analytics scripts on the marketing site.

We do not use advertising trackers.

## 3. How we use it

To provide and secure the service, apply plan limits, process and confirm payments, answer support requests, fix problems, and meet legal duties. We do not sell personal data.

## 4. Who we share it with

- Infrastructure providers that host and run the service for us (servers, networking, email).
- The AI provider you choose when you use your own key: your prompt goes to that provider under its own terms.
- Hosted Ask and agent replies when you have not added your own key: the prompt goes to the free model configured for Nana (currently Google Gemini, with OpenRouter as a fallback).
- Public blockchains, for payments you make.
- Authorities or advisers when the law requires it.

## 5. Where it is stored

NARNA's servers are hosted by Hetzner Online GmbH (Germany) in a data centre in Helsinki, Finland (EU). AI replies are generated via Google's Gemini API (Google LLC, United States); message content sent to it is processed under Google's Gemini API terms.

## 6. How long we keep it

Account and billing records are kept while your account is active and as long as the law requires afterwards. Rate-limit counters roll over within about one minute. Hosted decision/trace retention follows your plan (7 or 365 days as above). We do not publish a fixed retention period for all web server access logs; they are kept only as long as needed for security and debugging on the VPS.

## 7. Your choices and rights

You can ask us to access, correct or delete your data, or to stop processing it, by emailing ed@narna.org. Depending on where you live (for example the EU/UK or Vietnam), you may have additional legal rights, and we will respect them. You can clear your browser storage at any time, which removes the API key we keep there.

Nana Shop customers (people who message or buy from a shop that uses Nana): see section 7A.

## 7A. Nana Shop: sales channels, marketplaces and carriers

Nana Shop is an assistant that shop owners connect to the channels where they sell. For the data below, **the shop owner is the controller and we process it on the shop owner's behalf**, only to reply to customers, handle orders and report to that owner. We never use it for advertising, never sell it, and never use it to contact customers for our own purposes.

**What a shop owner connects, and what we receive from each platform (only through the platform's official API and only after the owner authorises it):**

| Channel | Data we receive | Why |
|---|---|---|
| Facebook Page (Meta) | Page-scoped ID, messages, comments, Page posts you publish through Nana, ad performance summaries for the owner's ad account | Reply in Messenger and comments, capture orders, publish posts, prepare paused ad drafts |
| Instagram (Meta) | Instagram-scoped ID, username, direct messages, comments on the shop's posts | Reply to DMs and comments, publish the shop's images and Reels |
| Threads (Meta) | Replies to the shop's threads (username, text), post insights | Answer public replies, publish posts, show the owner post statistics |
| Zalo Official Account | Zalo user ID of people who message the shop's OA, their messages, follow/unfollow events | Reply to OA messages; optional order notifications via ZNS that the shop sends |
| TikTok Shop | Orders (items, amounts, status, and recipient details as TikTok provides them, often masked), products, buyer chat messages if the shop enables chat | Show orders in one list, keep product info current, reply to buyers with owner takeover |
| Shopee | Orders (recipient details as Shopee provides them, usually masked), products, product reviews | Show orders, keep product info current, draft review replies for the owner to approve. Nana does not read or answer Shopee buyer chat |
| Lazada | Orders, products, and IM chat messages if the shop enables chat | Show orders, keep product info current, draft chat replies the owner sends |
| GHN / GHTK (carriers) | Waybill number, fees and delivery status | Create and track shipments for the shop's orders |

**Order details you give in a chat** (name, phone number, delivery address, items) are stored as a draft order for the shop owner.

**Who else receives it:**

- **The platform you used.** Our replies go back through that platform (Meta, Zalo, TikTok, Shopee, Lazada) under its own privacy policy.
- **The carrier the shop chooses (GHN or GHTK).** When the owner creates a waybill, we send the recipient name, phone number, address, COD amount and parcel details to that carrier.
- **AI model providers.** To draft a reply, the customer's message, recent conversation turns (up to 10) and the shop's product information are sent to the AI model provider configured for Nana Shop (currently Google Gemini, with OpenRouter as a fallback, and Anthropic Claude for harder questions such as orders and comparisons). We send only what is needed to answer the message.

**Retention.** Conversations, orders and customer profiles are kept while the shop owner keeps their Nana Shop workspace. When an owner disconnects a channel, we stop receiving data from it and delete the stored access tokens; when an owner deletes their workspace, its customer data is deleted within 30 days. Access tokens are encrypted at rest and never shown back in the browser.

**Your choices as a customer.** Ask the shop, or us at ed@narna.org, to access or delete your data. See [Data deletion instructions](/data-deletion). On Facebook and Instagram you can also remove the Nana app in your Meta settings (Settings → Apps and Websites), which triggers our automatic data-deletion callback. On deletion, conversations and messages are erased and personal fields in orders (name, phone, address, notes) are anonymised.

## 8. Security

We use reasonable technical and organisational measures, such as encrypted connections (HTTPS). No system is perfectly secure. Keep your API key and wallet safe, and tell us at ed@narna.org if you suspect misuse.

## 9. Children

The service is not meant for children under 16 and we do not knowingly collect their data.

## 10. Changes

We will post any update here with a new effective date.

## 11. Contact

AVA Investment Group JSC (dba Nana AI), Vietnam, enterprise no. 0110137092 · ed@narna.org