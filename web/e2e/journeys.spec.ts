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

test("the owner writes and approves a quote, and the customer opens it without signing in", async ({ page, request, browser }) => {
  await signIn(page, await newShop(request));
  await page.goto("/money");
  await page.getByRole("button", { name: "Lập báo giá" }).click();
  await page.getByLabel("Tên khách").fill("Chị Hoa");
  await page.getByLabel("Tên hàng").fill("Áo thun");
  await page.getByLabel("Số lượng").fill("3");
  await page.getByLabel("Đơn giá").fill("150.000");
  await page.getByRole("button", { name: "Lưu nháp" }).dblclick();
  const row = page.locator("article.money-row");
  await expect(row).toHaveCount(1);
  await expect(row).toContainText("450.000đ");
  await row.getByRole("button", { name: "Duyệt" }).click();
  const link = await row.getByRole("link", { name: "Xem như khách" }).getAttribute("href");

  const customer = await (await browser.newContext()).newPage();
  await customer.goto(link!);
  await expect(customer.getByText("Áo thun")).toBeVisible();
  await expect(customer.getByText("450.000đ").first()).toBeVisible();
  const pdf = await request.get(`${await customer.getByRole("link", { name: "Tải PDF" }).evaluate((a: HTMLAnchorElement) => a.href)}`);
  expect((await pdf.body()).subarray(0, 5).toString()).toBe("%PDF-");
  await page.reload();
  await expect(row).toHaveCount(1);
});

test("money that came in and went out is written once, added up, and can be taken out again", async ({ page, request }) => {
  await signIn(page, await newShop(request));
  await page.goto("/money");
  await page.getByRole("link", { name: "Sổ thu chi" }).click();
  await page.getByRole("button", { name: "Ghi khoản chi" }).click();
  await page.getByLabel("Số tiền").fill("500.000");
  await page.getByLabel("Nhóm").selectOption({ label: "Điện, nước, internet" });
  await page.getByLabel("Nội dung").fill("Tiền điện");
  await page.getByRole("button", { name: "Ghi vào sổ" }).dblclick();
  const rows = page.locator(".money-entries li");
  await expect(rows).toHaveCount(1);
  await page.getByRole("button", { name: "Ghi khoản thu" }).click();
  await page.getByLabel("Số tiền").fill("2000000");
  await page.getByRole("button", { name: "Ghi vào sổ" }).click();
  await expect(rows).toHaveCount(2);
  await expect(page.locator(".money-sums")).toContainText("1.500.000đ");
  const file = page.waitForEvent("download");
  await page.getByRole("button", { name: "Tải Excel" }).click();
  expect((await file).suggestedFilename()).toMatch(/^thu-chi-\d{4}-\d{2}\.xlsx$/);
  await page.reload();
  await expect(rows).toHaveCount(2);
  page.once("dialog", (dialog) => void dialog.accept());
  await page.getByRole("button", { name: "Xóa khoản 500.000đ" }).click();
  await expect(rows).toHaveCount(1);
});

test("the owner brings products in from a spreadsheet, and the same file twice adds nothing", async ({ page, request }) => {
  await signIn(page, await newShop(request));
  await page.goto("/social-business?tab=sc-products");
  const file = { name: "hang.csv", mimeType: "text/csv", buffer: Buffer.from("Tên hàng,Giá bán,Tồn kho\nNón len xanh,89.000,12\nKhăn choàng đỏ,120.000,5\n") };
  await page.locator('input[type="file"][accept=".xlsx,.csv"]').setInputFiles(file);
  await expect(page.getByText("Sẽ thêm 2 mới")).toBeVisible();
  await page.getByRole("button", { name: "Nhập", exact: true }).click();
  await expect(page.getByText("Đã nhập: 2 mới")).toBeVisible();
  await page.reload();
  await expect(page.getByText("Nón len xanh").first()).toBeVisible();
  await page.locator('input[type="file"][accept=".xlsx,.csv"]').setInputFiles(file);
  await expect(page.getByText("giữ nguyên 2")).toBeVisible();
  await expect(page.getByRole("button", { name: "Nhập", exact: true })).toBeDisabled();
});
