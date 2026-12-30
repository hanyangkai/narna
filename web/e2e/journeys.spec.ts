import { expect, test } from "@playwright/test";
import { CASSO_TOKEN } from "./playwright.config";
import { newShop, signIn } from "./shop";

test("a new owner signs up once and lands in the shop, already signed in", async ({ page }) => {
  await page.goto("/shop");
  await page.locator('input[type="email"]').fill(`e2e-ui-${Date.now()}@example.com`);
  await page.locator('input[type="password"]').fill("matkhau-e2e-1");
  await page.getByRole("button", { name: "Tạo tài khoản miễn phí" }).click();
  await expect(page).toHaveURL(/\/social-business/);
  await expect(page.getByText("Ba bước trước khi Nana trả lời khách.")).toBeVisible();
  await page.reload();
  await expect(page.getByText("Ba bước trước khi Nana trả lời khách.")).toBeVisible();
  await expect(page.locator('input[type="password"]')).toHaveCount(0);
});

test("the owner tries the bot and gets one answer per message", async ({ page, request }) => {
  await signIn(page, await newShop(request));
  await page.goto("/social-business?tab=playground");
  await page.getByLabel("Tin nhắn thử").fill("giá bao nhiêu vậy?");
  await page.getByRole("button", { name: "Gửi", exact: true }).dblclick();
  const answer = page.locator(".shop-bubble-nana");
  await expect(answer.first()).toBeVisible();
  await expect(page.locator(".shop-bubble-owner")).toHaveCount(1);
  await expect(answer.first()).not.toContainText("(bot không trả lời)");
});

test("a bank transfer turns the plan on, and the bank repeating itself changes nothing", async ({ page, request }) => {
  const shop = await newShop(request);
  await signIn(page, shop);
  await page.goto("/social-business?tab=billing");
  const [made] = await Promise.all([
    page.waitForResponse((res) => res.request().method() === "POST" && res.url().endsWith("/billing/invoices")),
    page.getByRole("button", { name: /Pro/ }).first().click(),
  ]);
  const invoice = (await made.json()).invoice as { ref_code: string; amount: number };
  await expect(page.getByText(invoice.ref_code).first()).toBeVisible();

  const pay = () => request.post("/v1/shop/billing/webhooks/casso", {
    headers: { "secure-token": CASSO_TOKEN },
    data: { error: 0, data: [{ id: `e2e-${invoice.ref_code}`, amount: invoice.amount, description: `CK ${invoice.ref_code}` }] },
  });
  const plan = async () => {
    const res = await request.get(`/v1/shop/shops/${shop.id}/billing/invoices/${invoice.ref_code}`, { headers: { Authorization: `Bearer ${shop.key}` } });
    const shops = await request.get("/v1/shop/shops", { headers: { Authorization: `Bearer ${shop.key}` } });
    const mine = (await shops.json()).shops.find((item: { id: number }) => item.id === shop.id);
    return { status: (await res.json()).invoice.status, plan: mine.plan, until: mine.plan_expires_at };
  };
  expect((await (await pay()).json()).results[0].result).toBe("confirmed");
  const first = await plan();
  expect(first).toMatchObject({ status: "paid", plan: "pro" });
  expect((await (await pay()).json()).results[0].result).toBe("duplicate");
  expect(await plan()).toEqual(first);
  await page.reload();
  await expect(page.getByText("Pro").first()).toBeVisible();
});

test("a file from the computer opens as a sheet that is saved, and an old Word file says what to do", async ({ page, request }) => {
  await signIn(page, await newShop(request));
  await page.goto("/documents");
  const picker = page.locator('input[type="file"][accept*=".docx"]');
  const send = async (name: string, text: string) => {
    await expect(page.getByRole("button", { name: "Tải file lên" })).toBeEnabled();
    await picker.setInputFiles({ name, mimeType: "application/octet-stream", buffer: Buffer.from(text) });
  };
  await send("hợp đồng cũ.doc", "x");
  await expect(page.getByRole("alert")).toContainText("lưu thành .docx");
  await send("Giá sỉ.csv", "Tên;Giá\nÁo thun;1.234,50\n");
  await expect(page).toHaveURL(/\/documents\/.+/);
  await page.reload();
  await expect(page.getByLabel("Tên tài liệu")).toHaveValue("Giá sỉ");
  await expect(page.getByRole("gridcell", { name: "Áo thun" })).toBeVisible();
});
