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

const WORK_PAGE = `<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Sổ việc</title>
<meta name="narna-space" content="🗒️"><meta name="narna-data" content="viec:team"></head><body><h1>Sổ việc</h1>
<form id="f"><input id="ten" aria-label="Tên việc"><button>Thêm</button></form><ul id="ds"></ul><button id="nho">Nhờ NARNA</button>
<script>
const ds = document.getElementById('ds'), ten = document.getElementById('ten');
async function load() {
  const rows = await narna.data.list('viec');
  ds.textContent = '';
  for (const row of rows) {
    const li = document.createElement('li'), xong = document.createElement('button');
    li.textContent = row.data['Tên'] + (row.data['Xong'] ? ' (xong)' : ' ');
    xong.textContent = 'Xong';
    xong.onclick = async () => { await narna.data.update('viec', row.id, { 'Xong': true }); load(); };
    li.append(xong); ds.append(li);
  }
}
document.getElementById('f').onsubmit = async (e) => { e.preventDefault(); await narna.data.add('viec', { 'Tên': ten.value }); ten.value = ''; load(); };
document.getElementById('nho').onclick = () => narna.tell('Nhắc mình việc hôm nay');
narna.onchange = load; load();
</script></body></html>`;

test("a page made in a chat opens inside NARNA, keeps its data and is managed from its menu", async ({ page, request }) => {
  const shop = await newShop(request);
  const headers = { Authorization: `Bearer ${shop.key}` };
  const file = await request.post("/v1/agent/artifacts", { headers, data: { title: "Sổ việc", text: WORK_PAGE, kind: "html" } });
  const made = await request.post("/v1/spaces", { headers, data: { artifactId: (await file.json()).artifact.artifactId } });
  expect(made.ok(), await made.text()).toBe(true);
  const id = (await made.json()).space.id as string;
  await signIn(page, shop);
  await page.goto("/spaces");
  await page.getByRole("listitem").getByRole("link", { name: /Sổ việc/ }).click();
  await expect(page).toHaveURL(new RegExp(`/spaces/${id}$`));

  const inside = page.frameLocator("iframe.sp-frame");
  await inside.getByLabel("Tên việc").fill("Gọi chị Hoa");
  await inside.getByRole("button", { name: "Thêm" }).click();
  await inside.getByRole("button", { name: "Xong" }).click();
  await expect(inside.getByText("Gọi chị Hoa (xong)")).toBeVisible();
  await page.reload();
  await expect(inside.getByText("Gọi chị Hoa (xong)")).toBeVisible();
  await inside.getByRole("button", { name: "Nhờ NARNA" }).click();
  await expect(page.locator(".sp-chat textarea")).toHaveValue("Nhắc mình việc hôm nay");

  const menu = page.getByRole("button", { name: "Quản lý trang" });
  await menu.click();
  await page.getByRole("menuitem", { name: "Đổi tên và biểu tượng" }).click();
  await page.getByLabel("Tên trang").fill("Việc của tôi");
  await page.getByRole("button", { name: "Lưu" }).click();
  await expect(page.locator(".app-spaces").getByText("Việc của tôi")).toBeVisible();
  await menu.click();
  await page.getByRole("menuitem", { name: "Dữ liệu" }).click();
  await expect(page.getByRole("dialog").getByText("Gọi chị Hoa")).toBeVisible();
  await page.getByRole("button", { name: "Đóng" }).click();

  // Nobody else opens it: not another account, not a visitor.
  const other = await newShop(request);
  expect((await request.get(`/v1/spaces/${id}`, { headers: { Authorization: `Bearer ${other.key}` } })).status()).toBe(404);
  expect((await request.get(`/a/${id}`)).status()).toBe(404);

  await menu.click();
  await page.getByRole("menuitem", { name: "Xóa trang" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Xóa trang" }).click();
  await expect(page.getByText("Chưa có trang nào.")).toBeVisible();
  expect((await request.get(`/v1/spaces/${id}`, { headers })).status()).toBe(404);
});

test("the owner sends a file in chat, a broken one is refused in plain words, and the first screen shows the day's money", async ({ page, request }) => {
  const shop = await newShop(request);
  const headers = { Authorization: `Bearer ${shop.key}` };
  expect((await request.post("/v1/cash-book", { data: { kind: "in", amount: 4_500_000, category: "sales" }, headers })).ok()).toBe(true);
  await signIn(page, shop);
  await page.goto("/");
  await expect(page.getByRole("link", { name: /Thu hôm nay/ })).toContainText("4.500.000đ");

  await page.locator(".app-composer input[type=file]").setInputFiles([
    { name: "doanh-thu.csv", mimeType: "text/csv", buffer: Buffer.from("Món,Doanh thu\nÁo thun,1500000\nQuần jean,2500000\n") },
    { name: "hong.pdf", mimeType: "application/pdf", buffer: Buffer.from("x") },
  ]);
  await expect(page.getByRole("alert")).toContainText("hong.pdf: tệp bị hỏng");
  await expect(page.locator(".app-composer .app-files li")).toHaveText([/doanh-thu\.csv/]);
  await page.getByPlaceholder(/Giao việc/).fill("Món nào bán tốt nhất?");
  await page.getByRole("button", { name: "Gửi", exact: true }).click();
  await expect(page).toHaveURL(/\/chat\//);
  await page.reload();
  await expect(page.locator(".app-msg.user")).toContainText("doanh-thu.csv");
});

test("a sign-in that no longer works asks for a new one, without the server's own words", async ({ page }) => {
  await signIn(page, { key: "uap_live_gone", id: 1, email: "x@example.com" });
  await page.goto("/");
  await expect(page.locator('input[type="password"]')).toBeVisible();
  await expect(page.locator("body")).not.toContainText(/invalid API key|authentication required/);
});
