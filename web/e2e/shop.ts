import { readFileSync } from "node:fs";
import { expect, type APIRequestContext, type Page } from "@playwright/test";

export type Shop = { key: string; id: number; email: string };

let made = 0;

/** A new account with the sample shop and its products. */
export async function newShop(request: APIRequestContext): Promise<Shop> {
  const email = `e2e-${process.pid}-${Date.now()}-${made++}@example.com`;
  const signup = await request.post("/v1/auth/signup", { data: { email, password: "matkhau-e2e-1", product: "shop" } });
  expect(signup.ok(), await signup.text()).toBe(true);
  const key = (await signup.json()).apiKey as string;
  const headers = { Authorization: `Bearer ${key}` };
  const created = await request.post("/v1/shop/shops", { headers, data: { name: "BEBE", preset: "bebe" } });
  expect(created.ok(), await created.text()).toBe(true);
  const id = (await created.json()).shop.id as number;
  return { key, id, email };
}

export async function signIn(page: Page, shop: Shop, lang: "vi" | "en" = "vi"): Promise<void> {
  await page.route((url) => url.hostname !== "127.0.0.1", (route) => route.abort()); // no fonts, QR images or logos from outside
  await page.addInitScript(([key, id, language]) => {
    localStorage.setItem("uap_api_key", key);
    localStorage.setItem("nana_shop_id", id);
    localStorage.setItem("narna_lang", language);
  }, [shop.key, String(shop.id), lang] as const);
}

export const DEMO_FILE = ".out-demo.json";

/** The account demo.setup.ts filled with fake customers, chats and orders. Read it, do not change it. */
export const demoShop = (): Shop => JSON.parse(readFileSync(DEMO_FILE, "utf8")) as Shop;
