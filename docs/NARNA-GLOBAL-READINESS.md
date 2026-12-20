# NARNA Global Readiness

**Status:** Gap list from code. No locale layer has been added.  
**Date:** 2026-12-20  
**Direction:** Global core, regional extensions. Build the data rules now. Connect and verify Vietnam channels and a small set of international channels before adding a long marketplace list.

## 1. Global core requirements

| Requirement | Current state |
| --- | --- |
| Vietnamese and English | Shop UI and Shop rules are Vietnamese. Ask and Console are English. Business marketing pages have both. No shared string catalog. |
| Multi-currency | Shop orders, plans, CRM, and ads default to `VND`. Lazada mapping writes `currency="VND"`. TikTok mapping notes when currency is not VND. Amounts in Shop are integers, which is the right storage shape for VND. Other currencies need minor units and an explicit code. |
| Multi-timezone | Commerce analytics uses `timezone(timedelta(hours=7))` and reports `Asia/Ho_Chi_Minh`. CRM, owner assistant, and GHTK also pin UTC+7. Core agent timestamps use UTC. |
| Locale-aware dates and numbers | Shop UI uses `vi-VN` formatting. |
| Tax by country | Not a configuration model. |
| Regional shipping | GHN and GHTK. Other carriers are stubs. Address data is Vietnam provinces and wards. |
| Regional payments | Shop billing uses VietQR, SePay, and Casso. Cloud billing is a separate USD path. |
| Country-specific connector availability | Not modeled. Registry is global to the shop. |
| Data residency | Not modeled. |

## 2. Hardcoded assumptions to remove from business logic

These may remain as defaults for an existing Vietnam shop. They must not be the only behavior in shared modules.

| Assumption | Where |
| --- | --- |
| Default currency `VND` | `shop/models.py`, marketplace `NormalizedOrder`, Lazada `map_order`, ads account fallback |
| UTC+7 day boundaries | `commerce/analytics.py`, `crm/records.py`, `owner_assistant.py`, `shipping/ghtk.py` |
| Vietnamese command and sentiment phrases | `owner_assistant.py`, `guardrails.py`, `commerce/inbox.py`, `commerce/command.py` |
| Brand language default `vi` | `CommerceBrand.language` |
| Vietnam carriers and VietQR | Shipping and shop billing |
| `toLocaleString("vi-VN")` | Shop frontend |
| Ads daily budget default on a VND scale | Shop ads configuration |

Vietnam text parsing in `shop/textutil.py` can stay as a Vietnamese locale helper. It should be selected by locale, not imported as the only money parser.

## 3. Regional extensions

**Vietnam connectors already in the Shop stack:** Facebook, Zalo OA, Shopee, Lazada, TikTok Shop, GHN, GHTK, VietQR.

**International connectors named as pending:** Instagram is already a live Shop adapter. Shopify, WooCommerce, Amazon, YouTube, Google Ads, TikTok organic, and the other pending keys are registered and unavailable.

**Also already live for social:** Threads. Meta Ads drafts exist and do not activate spend.

## 4. Rules for the locale change

- Add `language`, `currency`, and `timezone` on the organization, with Vietnam defaults for existing shops.
- Analytics day boundaries use the organization timezone.
- Store money as integer minor units plus currency code. Do not convert historical VND integers in place without a recorded currency.
- Connector availability can hide a platform that is not offered in the organization's country. The adapter still reports real capability status.
- Do not hardcode a second country the way Vietnam is hardcoded now.

## 5. Verification bar

Global readiness is not a translated label. A second locale is ready when:

- a shop with timezone `UTC` and currency `USD` gets day totals and money formatting for that shop
- a Vietnam shop keeps current VND behavior
- a pending international connector still returns unavailable
- no business module assumes Vietnamese input in order to sync an order
