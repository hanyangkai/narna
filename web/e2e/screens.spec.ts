import { expect, test, type Page } from "@playwright/test";
import { SOCIAL_GROUPS } from "../frontend/src/pages/shop/socialNav";
import { demoShop, signIn } from "./shop";

// Every screen a shop owner can open. A new tab in socialNav.ts is covered without touching this file.
const SCREENS = [
  "/", "/settings", "/companies", "/agents", "/runs", "/desk", "/connections", "/learn", "/projects", "/workflows",
  "/documents", "/spaces", "/boards", "/knowledge", "/memory", "/notifications", "/network", "/money", "/money?tab=book",
  ...SOCIAL_GROUPS.flatMap((group) => group.views.map((view) => `/social-business?tab=${view.tab}`)),
];

const VIEWS = [
  { name: "desktop vi", lang: "vi", viewport: { width: 1280, height: 800 } },
  { name: "desktop en", lang: "en", viewport: { width: 1280, height: 800 } },
  { name: "phone vi", lang: "vi", viewport: { width: 390, height: 844 } },
] as const;

/** Text that means something leaked or broke. */
const BROKEN = /\bundefined\b|\bNaN\b|\[object Object\]|Traceback|\b(?:NANA|UAP|NARNA)_[A-Z_]{3,}|(?<![\w./@-])(?:social|nav|auth|company|settings|agents|runs)\.[a-z][A-Za-z]+\b/;
/** Shop owners never see which AI model or provider runs Nana (rule of 2026-12-29). */
const PROVIDER = /\b(?:gemini|openrouter|openai|gpt-\d|llama|LLM)\b/i;

async function problems(page: Page, path: string): Promise<string[]> {
  const found: string[] = [];
  const onError = (error: Error) => found.push(`script error: ${error.message}`);
  const onResponse = (res: { status(): number; url(): string }) => {
    if (res.status() >= 400) found.push(`HTTP ${res.status()} ${new URL(res.url()).pathname}`);
  };
  const calls: string[] = [];
  const onRequest = (req: { url(): string }) => calls.push(new URL(req.url()).pathname);
  page.on("request", onRequest);
  page.on("pageerror", onError);
  page.on("response", onResponse);
  // The way a tap in the menu moves, so each screen costs only its own requests.
  await page.evaluate((to) => {
    history.pushState({}, "", to);
    dispatchEvent(new PopStateEvent("popstate"));
  }, path);
  await page.waitForTimeout(150); // let the screen start its requests before waiting for them to end
  await page.waitForLoadState("networkidle", { timeout: 6_000 }).catch(() => {
    const counts = new Map<string, number>();
    for (const url of calls) counts.set(url, (counts.get(url) || 0) + 1);
    const [url, times] = [...counts].sort((a, b) => b[1] - a[1])[0] || ["nothing", 0];
    found.push(`still loading after 6 s; asked for ${url} ${times} times`);
  });
  const text = await page.locator("body").innerText();
  if (text.trim().length < 40) found.push("blank screen");
  const broken = text.match(BROKEN) || (path.startsWith("/social-business") && text.match(PROVIDER));
  if (broken) found.push(`shows "${broken[0]}"`);
  const extra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  if (extra > 1) found.push(`${extra}px wider than the screen`);
  if (await page.locator('.app-login-card input[type="password"]').count()) found.push("asks a signed-in person to sign in");
  page.off("request", onRequest);
  page.off("pageerror", onError);
  page.off("response", onResponse);
  return found.map((what) => `${path}: ${what}`);
}

const PARTS = 2; // so that the walk runs in parallel

for (const view of VIEWS) {
  test.describe(view.name, () => {
    test.use({ viewport: view.viewport });
    for (let part = 0; part < PARTS; part++) {
      test(`every screen opens clean, part ${part + 1}`, async ({ page }) => {
        await signIn(page, demoShop(), view.lang);
        await page.goto("/");
        await page.waitForLoadState("networkidle");
        const all: string[] = [];
        for (const path of SCREENS.filter((_, i) => i % PARTS === part)) all.push(...(await problems(page, path)));
        expect(all).toEqual([]);
      });
    }
  });
}
