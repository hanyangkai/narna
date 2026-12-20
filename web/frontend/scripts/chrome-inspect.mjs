import { chromium } from "@playwright/test";

const url = process.argv[2] || "http://127.0.0.1:5173/shop";
const browser = await chromium.launch({
  channel: "chrome",
  headless: true,
  args: ["--no-sandbox"],
});
const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
const consoleErrors = [];
const failed = [];

page.on("console", (message) => {
  if (message.type() === "error") consoleErrors.push(message.text());
});
page.on("pageerror", (error) => consoleErrors.push(error.message));
page.on("requestfailed", (request) => {
  failed.push({ url: request.url(), error: request.failure()?.errorText || "failed" });
});
page.on("response", (response) => {
  if (response.status() >= 400) failed.push({ url: response.url(), status: response.status() });
});

await page.goto(url, { waitUntil: "networkidle" });
const performance = await page.evaluate(() => {
  const entry = window.performance.getEntriesByType("navigation")[0];
  if (!entry) return null;
  return {
    domContentLoadedMs: Math.round(entry.domContentLoadedEventEnd),
    loadMs: Math.round(entry.loadEventEnd),
  };
});

console.log(JSON.stringify({ url, consoleErrors, failed, performance }, null, 2));
await browser.close();
if (consoleErrors.length || failed.length) process.exitCode = 1;
