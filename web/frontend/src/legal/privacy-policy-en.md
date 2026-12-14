# Privacy Policy

**Operator / controller:** AVA Investment Group JSC, doing business as Nana AI. Vietnam enterprise no. 0110137092.

**Contact for privacy requests:** ed@narna.org

**Effective date:** 7 December 2026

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
- Public blockchains, for payments you make.
- Authorities or advisers when the law requires it.

## 5. Where it is stored

Production API and web hosting run on a VPS operated by Hetzner (European data centres). *[Exact data-centre location for server 46.62.163.209 — confirm country with the host before publish if required for your jurisdiction.]*

## 6. How long we keep it

Account and billing records are kept while your account is active and as long as the law requires afterwards. Rate-limit counters roll over within about one minute. Hosted decision/trace retention follows your plan (7 or 365 days as above). We do not publish a fixed retention period for all web server access logs; they are kept only as long as needed for security and debugging on the VPS.

## 7. Your choices and rights

You can ask us to access, correct or delete your data, or to stop processing it, by emailing ed@narna.org. Depending on where you live (for example the EU/UK or Vietnam), you may have additional legal rights, and we will respect them. You can clear your browser storage at any time, which removes the API key we keep there.

**NaNa Shop (Facebook Pages).** When you message or comment on a Facebook Page whose owner uses NaNa Shop, we process your Page-scoped ID, your messages/comments and any order details you give (name, phone, address) on behalf of that Page owner, only to reply to you, handle your order and report to the owner. You can ask for deletion at any time — see [Data deletion instructions](/data-deletion) — or by removing the NaNa app in Facebook (Settings → Apps and Websites), which triggers our automatic data-deletion callback.

## 8. Security

We use reasonable technical and organisational measures, such as encrypted connections (HTTPS). No system is perfectly secure. Keep your API key and wallet safe, and tell us at ed@narna.org if you suspect misuse.

## 9. Children

The service is not meant for children under 16 and we do not knowingly collect their data.

## 10. Changes

We will post any update here with a new effective date.

## 11. Contact

AVA Investment Group JSC (dba Nana AI), Vietnam, enterprise no. 0110137092 · ed@narna.org