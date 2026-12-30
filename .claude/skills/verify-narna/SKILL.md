---
name: verify-narna
description: Prove that a NARNA web or API change works by using the real app in a browser. Use after changing web/frontend or web/backend, before opening or updating a pull request, and to reproduce a bug a user reports.
---

# Verify NARNA in the real app

`web/e2e` starts the real API with an empty database and the production web build, and drives them with Playwright.
Nothing leaves the machine: channels, carriers and AI replies are mocks (`NANA_SHOP_MODE=mock`), and no provider
key is passed on. Two runs at once need their own `E2E_API_PORT`, `E2E_WEB_PORT` and `E2E_DATA`.

## Set up once

```bash
pip install -e ".[cloud]" -r web/backend/requirements.txt
npm ci --prefix web/frontend && npm ci --prefix web/e2e
cd web/e2e && npx playwright install chromium
```

Set `E2E_PYTHON` if `python` is not the one you installed into, and `E2E_CHROMIUM=/path/to/chromium` to use a
browser already on the machine instead of installing one.

## Run

```bash
cd web/e2e
npm test                          # builds the web app, then every journey and screen; about 40 seconds
npm run web && npx playwright test --project=web -g "bank transfer"   # one of them
npm run fuzz                      # Bombadil clicks and types at random for a minute (E2E_FUZZ_SECONDS)
```

`npm test` drives the built app, so after a change in `web/frontend` build again (`npm run web`), or you test old code.
If the servers do not start, run with `E2E_LOG=1` to see the API's output.

## Prove your own change

Write the path a person takes as a test in `web/e2e/journeys.spec.ts`, starting from `newShop` and `signIn` in
`shop.ts`. Keep it if the path matters to a customer; delete it if it was only a probe. A proof has three parts:

1. The action, done through the screen: `getByRole`, `getByLabel` and the words a person reads.
2. What the person sees next.
3. What was stored: reload the page, or ask the API with the shop's key.

Also try the way it fails: empty input, a double click, the wrong account. Save a picture for the pull request with
`page.screenshot({ path: ".out/name.png" })`.

## What is covered

| Part | Where | Watch out |
|---|---|---|
| Sign up and stay signed in | `journeys.spec.ts` | `/shop` sends a signed-out person to `/signup` |
| Trying the bot | `journeys.spec.ts` | The mock provider answers from the sample shop, so it says nothing about how good real replies are |
| Paying for a plan | `journeys.spec.ts` | The bank is a webhook call with `CASSO_TOKEN` |
| Every tab and page, vi, en, phone | `screens.spec.ts` | New sales tabs come from `socialNav.ts`; add other new pages to `SCREENS` |
| Random use | `fuzz.ts`, `bombadil/shop.ts` | Runs every night for ten minutes, not on pull requests |

Not covered: real Facebook, Zalo, TikTok and carrier traffic, the desktop app, and the mobile apps.
