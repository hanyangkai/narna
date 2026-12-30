---
name: verify-payments
description: Check a change to Nana Shop payments, plans or AI credits against its TLA+ model and against real PostgreSQL. Use when touching app/shop/billing.py or app/shop/usage.py, or any code that changes a balance, a plan end date or an invoice.
---

# Verify payments

A customer who paid must get what they bought, once, even when the server stops halfway or two things happen
together. Ordinary tests run one request at a time on SQLite and cannot see this.

```bash
specs/formal/check.sh       # every order of events in a small model; needs Java 11+, takes seconds
cd web/backend && NARNA_TEST_PG_URL=postgresql+psycopg2://USER@HOST/EMPTY_DB python -m pytest tests/test_shop_payment_races.py -q
```

The second command drops every table in that database, so give it an empty one of its own.

## What the model says

`specs/formal/ShopPayments.tla` models three transfers, two of them for the same invoice, and two AI replies
spending credits, with up to two server stops. It holds two rules:

- `NoPaymentIsLost`: once the bank has its answer, the transfer bought something or is in the review list.
- `BalanceIsRight`: every settled invoice and every reply changed the balance exactly once.

`before-one-commit` and `before-balance-lock` are the code as it was before 2026-12-30. They must keep failing.
That shows that the model still sees these bugs.

Not covered: a manual confirm by an admin, one payment racing across two accounts, and the weekly reset. A pass
covers this model, not the whole billing system.

## When you change the code

| Model step | Code |
|---|---|
| `Receive` | `billing._process`, up to the flush of `ShopPaymentEvent` |
| `Flip` | the `UPDATE` in `billing._settle` |
| `ReadBalance` | `usage.locked_billing` |
| `CommitPayment` | the one `db.commit()` in `billing._process` |
| `CommitReply` | the caller's commit after `usage.consume` |

If you move a commit or a lock, change the model first and run it. When a rule breaks, TLC prints the steps in
order: replay them against the code. If the code can do that, it is a real bug, so fix the code. If it cannot, the
model is wrong, so fix the step that differs. Never weaken a rule to make it pass.
