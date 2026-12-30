import { describe, expect, it } from "vitest";
import { CONTENT } from "./content";
import { applyLiveCatalogue, featuresForPaymentsState, pricingForPaymentsState, pricingWithLivePlans } from "./topupCopy";

const LIVE = {
  trial_days: 7,
  session_hours: 5,
  yearly_months_charged: 10,
  payments_open: true,
  plans: [
    { key: "free", name: "Free", price_usd_month: 0, price_usd_year: 0, usage_mult: 1, session_hours: 5 },
    { key: "pro", name: "Pro", price_usd_month: 20, price_usd_year: 200, usage_mult: 10, session_hours: 5 },
    { key: "business", name: "Business", price_usd_month: 40, price_usd_year: 400, usage_mult: 35, session_hours: 5 },
  ],
};

describe("facebook-shop subscription copy", () => {
  it("fills prices, multipliers and trial text from the plans catalogue", () => {
    const live = applyLiveCatalogue(CONTENT.vi, LIVE);
    expect(live.hero.meta).toMatch(/7 ngày/);
    expect(live.hero.meta).toContain("$20");
    expect(live.pricing.plans.find((p) => p.id === "pro")?.price).toBe("$20");
    expect(live.pricing.plans.find((p) => p.id === "business")?.price).toBe("$40");
    expect(live.pricing.plans.find((p) => p.id === "pro")?.replies).toContain("10×");
    expect(live.pricing.plans.find((p) => p.id === "business")?.replies).toContain("35×");
    expect(live.pricing.lede).toMatch(/10 lần/);
  });

  it("keeps USD plan cards and VietQR promise when payments are open", () => {
    const live = applyLiveCatalogue(CONTENT.vi, LIVE);
    const pricing = pricingForPaymentsState(live, true, LIVE);
    expect(pricing.title).toContain("VietQR");
    expect(pricing.plans.map((p) => p.id)).toEqual(["free", "pro", "business"]);
    expect(pricing.plans.find((p) => p.id === "pro")?.price).toBe("$20");
    expect(pricing.lede).toMatch(/7 ngày/);
  });

  it("does not promise active in-app VietQR when payments are closed, but still shows USD plans from catalogue", () => {
    const live = applyLiveCatalogue(CONTENT.vi, { ...LIVE, payments_open: false });
    const pricing = pricingForPaymentsState(live, false, { ...LIVE, payments_open: false });
    expect(pricing.lede).toMatch(/tạm dừng|đừng chuyển/i);
    expect(pricing.lede).toContain("$20");
    expect(pricing.plans.find((p) => p.id === "pro")?.price).toBe("$20");
    const features = featuresForPaymentsState(live, false);
    const vietqr = features.items.find((i) => i.title.includes("VietQR"));
    expect(vietqr?.tag).toMatch(/Tạm dừng/i);
  });

  it("overlays live USD prices from the plans catalogue (compat helper)", () => {
    const pricing = pricingWithLivePlans(CONTENT.en.pricing, LIVE.plans, false);
    expect(pricing.plans.find((p) => p.id === "pro")?.replies).toContain("$200");
    expect(pricing.plans.find((p) => p.id === "pro")?.replies).toContain("10×");
  });

  it("shows list prices, and no technical wording, when the catalogue is unavailable", () => {
    expect(CONTENT.vi.pricing.plans.find((p) => p.id === "pro")?.price).toBe("$20");
    expect(CONTENT.en.pricing.plans.find((p) => p.id === "business")?.price).toBe("$40");
    expect(JSON.stringify(CONTENT)).not.toMatch(/GET \/|NANA_/);
  });
});
