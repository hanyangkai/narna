import { spawnSync } from "node:child_process";
import { expect, test } from "@playwright/test";
import { newShop } from "./shop";

// Bombadil in a new shop with sample products. The rules it checks are in bombadil/shop.ts.
const SECONDS = Number(process.env.E2E_FUZZ_SECONDS || 60);

test("random clicks and typing break nothing", async ({ request, baseURL }) => {
  test.setTimeout((SECONDS + 60) * 1000);
  const shop = await newShop(request);
  const run = spawnSync("npx", [
    "bombadil", "browser", "test", "--headless", "--no-sandbox", "--exit-on-violation",
    "--time-limit", `${SECONDS}s`, "--cookie", `narna_fuzz=${shop.key}.${shop.id}`,
    "--output-path", ".out-fuzz.bin", "--output-path-overwrite",
    `${baseURL}/social-business`, "bombadil/shop.ts",
  ], { encoding: "utf8", maxBuffer: 64 * 1024 * 1024 });
  const log = `${run.stdout}${run.stderr}`.split("\n").filter((line) => !line.includes(" WARN "));
  expect(run.status, log.slice(-60).join("\n")).toBe(0);
  expect(log.length, "Bombadil did almost nothing, so this run proves nothing").toBeGreaterThan(SECONDS * 2);
});
