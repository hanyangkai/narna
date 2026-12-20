import { expect, test } from "@playwright/test";

test("marketing home stays marketing", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveTitle(/Nana AI/);
  await expect(page.getByText("What can we build today?")).toHaveCount(0);
});

test("signed-out shop opens login", async ({ page }) => {
  await page.goto("/shop");
  await expect(page.getByRole("button", { name: "Tạo tài khoản và bắt đầu" })).toBeVisible();
});

test("shop login stays usable on a phone viewport", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/shop");
  await expect(page.getByRole("button", { name: "Tạo tài khoản và bắt đầu" })).toBeVisible();
});
