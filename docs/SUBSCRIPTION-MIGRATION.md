# Shop subscription cutover

Pay-per-message (`reply_credits`) → USD plans (Free / Pro / Business) + Claude-style usage.

## Do not auto-run on deploy

`init_db()` does **not** apply this migration. Operators run it once after deploy:

```bash
cd web/backend
PYTHONPATH=../../src:. python -m app.shop.migrate_subscriptions --dry-run
# Review the JSON report, then:
PYTHONPATH=../../src:. python -m app.shop.migrate_subscriptions --apply
```

`--apply` is idempotent via `schema_revisions.revision = 2026-12-29-subscription-billing-v2`.
Use `--force` only if you intentionally re-run after clearing that revision.

## What it does

1. Writes a row per shop into `shop_subscription_migration_snapshots` (plan, expiry, credits).
2. Converts wallet `reply_credits` → `shop_org_billing.prepaid_credit_micros` (non-expiring).
3. Preserves active paid plans until expiry; a plan without an end date keeps running (`pro` → Pro, `pro_plus` → Business).
4. Reviewer/demo shop id 2 (its org) stays Business for one year if it had no active paid plan.
5. Other shops without an active paid plan become Free.
6. Flags historical unmatched Casso events for admin review.

Weekly reset clears purchased `extra_usage_micros` only — prepaid credit is never wiped.

## FX rate (required for checkout)

There is **no** hardcoded 25 000 default. Set either:

* `NANA_USD_VND_RATE` in the environment, or
* `PUT /v1/shop/admin/fx-rate` with `{ "usd_vnd": <rate> }`

If unset, `GET /v1/shop/plans` reports `fx_required: true` / `payments_open: false`, and invoice creation returns `503 fx_unset`.

## Rollback

1. Stop issuing new subscription invoices if needed.
2. For each row in `shop_subscription_migration_snapshots` for this migration id, restore `shops.plan`, `plan_expires_at`, `is_trial`, `reply_credits`, `replies_bought` from the snapshot columns (or `payload_json`).
3. Clear `shop_org_billing.prepaid_credit_micros` that this run granted (`payload_json.converted_micros` on the wallet shop).
4. `DELETE FROM schema_revisions WHERE revision = '2026-12-29-subscription-billing-v2'`.
5. Redeploy the previous app build if the API must match the restored data.
