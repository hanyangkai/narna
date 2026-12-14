"""Built-in CRM + business dashboard for the shop assistant (additive module).

Reads shop conversations/orders generically: `channel`, payment and shipping fields are taken from
native `ShopOrder` columns when other modules add them, otherwise from the CRM side table.
"""
