# Provider status

**Date:** 2026-12-21  
**Rule:** `Verified` is not used. No provider in this environment completed a live authorization and a real action.

Local catalog for the dash workspace returned 54 applications:

- 17 `needs_operator_credentials`
- 3 `disconnected` (Trello, Shopify, WooCommerce)
- 10 `managed_in_shop`
- 24 `not_available`
- 0 `connected`

| Provider | Catalog status locally | Can connect from Connections | Notes |
| --- | --- | --- | --- |
| Gmail, Drive, Calendar, Docs, Sheets | Requires setup | Only after Google client env is set | Implemented |
| Outlook, OneDrive, Microsoft Calendar, Teams, Excel, SharePoint | Requires setup | Only after Microsoft client env is set | Implemented |
| Slack, Notion, Linear, Asana, HubSpot, Salesforce | Requires setup | Only after that provider client env is set | Implemented |
| Trello, Shopify, WooCommerce | Not connected | Yes, after the provider accepts the credential | Implemented |
| Facebook Pages, Messenger, Instagram, Threads, Zalo, Shopee, Lazada, TikTok Shop | Managed in Social business | Connect in Social business | Reported only |
| GHN, GHTK | Managed in Social business | Connect in Social business shipping | Reported only |
| Google Contacts, Google Forms, Microsoft Word | Not available | No | No handler |
| WhatsApp, TikTok, LinkedIn, X | Not available | No | No handler |
| Amazon, Pipedrive, Zoho | Not available | No | No handler |
| Discord, Telegram, ClickUp | Not available | No | No handler |
| GA4, Search Console, Google Ads, Meta Ads, TikTok Ads, LinkedIn Ads, Stripe | Not available | No | No handler |
| DHL, FedEx, Viettel Post, J&T | Not available | No | Viettel Post and J&T are shipping stubs |

## External approval still required later

These are not implemented, and a future adapter would still need provider review: Meta products, TikTok, LinkedIn, Amazon SP-API, Google Ads, and WhatsApp Business.
