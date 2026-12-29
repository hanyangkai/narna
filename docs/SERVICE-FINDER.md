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

## Booking and contact forms
The person sends a link with words such as "điền form" or "đặt lịch", or picks a provider whose page has a form
(`form_fill.py`, `form_api.py`, `FormCard.tsx`).
1. NARNA opens the page in a separate browser, lists the fields, and suggests values from the person's own words.
   A phone number or email that the person did not give is dropped, and consent boxes are never ticked for them.
2. The person edits the values and presses send. NARNA opens the page again, checks that the form is the same, types
   exactly those values, and presses the form's button once. It never goes on to a further page.
3. The card shows what the page answered. "Sent" means that the site accepted the request, not that a booking is
   confirmed. If the site gave no clear answer, the card says so and the form cannot be sent again by accident.

NARNA does not send forms that take payment, passwords, codes, or identity papers, need a file, or check for robots.
The person gets a link to the page instead. When testing, use a form on your own machine, never a real business's.

On the hosted service, pages open through `public_proxy.py`, which refuses addresses inside the server's network,
also after a redirect or a DNS change. NARNA's other browser and web tools use it there too.

## Not done yet
Forms with several pages, following up on a booking, verifying providers, reviews, and fees.
