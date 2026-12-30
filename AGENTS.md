# Working on NARNA

NARNA gives one-person companies, shops and small businesses AI staff. `web/backend` (FastAPI, Nana Shop in
`app/shop`), `web/frontend` (React, Vite), `src/uap` (agent core, CLI, desktop), `apps/` (iOS, Android).
A merge to `main` deploys to production once the checks pass, and real shops use it.

## Before you write code

1. Find how the thing works today: the code, its tests, and `git log -p` on the lines you will change.
2. For a bug, reproduce it first, as a failing test where that is cheap. No reproduction, no fix.
3. Prefer removing code to adding it, and extending what exists to a second way of doing it.

## Before you call it done

Run what your change touches, then use the change the way a person would (skill `verify-narna`).
In the pull request say what you ran and what you saw. "Should work" is not a result.

| Changed | Run |
|---|---|
| Any Python | `ruff check` |
| `web/backend` | `cd web/backend && python -m pytest tests -q -n auto --dist loadfile` |
| `src/` | `python -m unittest discover -s tests` |
| `web/frontend` | `npm run lint && npm test && npm run build` there, then `npm test` in `web/e2e` |
| Payments, credits, plans | skill `verify-payments` |

## Rules, and what enforces them

When the same mistake comes back, add a check for it in the same pull request, make that check fail once on the
bad code, and add a row here. A rule that only lives in prose gets forgotten.

| Rule | Enforced by |
|---|---|
| Every name exists; no blocking call in an async handler; every request has a timeout | `ruff check` |
| New React code follows the Rules of React as React Compiler checks them | `npm run lint` |
| A new column on an existing table is also added in `database._migrate_schema` | `web/backend/tests/test_schema_upgrade.py` |
| The server never waits for the database on the event loop, and has a connection for every request thread | `tests/test_repo_rules.py`, `web/backend/tests/test_many_requests.py` |
| No new `except Exception: pass` | `tests/test_repo_rules.py` |
| A chat or file is private to the person who made it: pass `owner=`, and ask `ChatAccess` before reading a file | `tests/test_repo_rules.py`, `web/backend/tests/test_private_chats.py` |
| Shop owners never see AI model or provider names, or server setting names | `web/frontend/src/rules.test.ts`, `web/e2e/screens.spec.ts` |
| One place to sign in; a signed-in person is never asked again | same two files |
| Every screen opens in Vietnamese, English and on a phone with no error, blank page or sideways scroll | `web/e2e/screens.spec.ts` |
| A payment and what it buys share one commit; balances change only under `usage.locked_billing` | `specs/formal`, `web/backend/tests/test_shop_payment_races.py` |
| An app NARNA writes in chat is never handed over with script that cannot run | `web/backend/tests/test_page_check.py` |
| Nothing reaches production before the checks pass | `.github/workflows/deploy-vps.yml` |

These still need your judgment:

- Raw errors from Facebook, TikTok and others go to the server log. The shop gets a plain sentence that says what to do.
- Never let Nana state a price, stock level or promise that is not in the shop's own data.
- Messages to customers, orders and payments must be safe to run twice.
- Never skip, loosen or delete a check to get a green run.

## Several agents at once

One agent whose work can be trusted beats ten that fix each other's bugs. Split work only when the parts touch
different files, give each its own branch and pull request, and let each verify its own result.
