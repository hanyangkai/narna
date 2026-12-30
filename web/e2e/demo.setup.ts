import { writeFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { DEMO_FILE, newShop } from "./shop";

// One per database: the sample Facebook Page has a fixed id.
test("fill the demo shop", async ({ request }) => {
  const shop = await newShop(request);
  const demo = await request.post(`/v1/shop/shops/${shop.id}/crm/demo-data`, { headers: { Authorization: `Bearer ${shop.key}` } });
  expect(demo.ok(), await demo.text()).toBe(true);
  writeFileSync(DEMO_FILE, JSON.stringify(shop));
});
