# Service finder

A person asks NARNA for a service ("tìm người trông bé ban đêm ở Hà Nội, giá bao nhiêu"). NARNA answers with
providers, the price each one publishes, and how to contact them.

## Where the data comes from
- **Public web pages.** Two searches, then the provider's own page is read for its price and phone number.
  Newspapers and social networks are left out. Facebook does not allow programs to collect from its groups.
- **Listings on NARNA.** Providers enter their service, area, price, and contact under Đội AI > Mạng.
  Answers mark them as not verified.

## Prices
Prices are copied, never estimated. After the model answers, `price_problems` compares every amount with what the
provider's page shows. A wrong one is corrected once. If that fails, code writes the table from the findings.

## Turning listings on
`NARNA_SERVICE_LISTINGS_ENABLED=1`. Off by default: under the e-commerce law in force since 2026-07-01, a platform
where others offer services may have to register with the Ministry of Industry and Trade and verify its sellers.
Get that confirmed first. Finding providers on the web works without it.

## Asking for quotes
Under an answer that names providers, the person can ask up to five of them for a price (`quote_api.py`, `QuoteCard.tsx`).
NARNA writes a message for each one. Nothing leaves until the person acts on that message:
- **Email** goes out through the person's own Gmail when they tap send. The server sends exactly the address and text
  they saw, and once only: if Gmail does not confirm, the message stays "not confirmed" until the person checks Sent.
- **Zalo, SMS, and calls** open on the person's own phone. Zalo has no way for a program to message a stranger, and
  automating a personal account breaks its terms, so the text is copied and the person sends it.

Answers come from the same Gmail conversations when the person asks NARNA to check, or are pasted in. The comparison shows
the amounts found in each answer and does not rank them, because one may be per hour and another per job.

## Not done yet
Booking a provider, verifying providers, reviews, and fees.
