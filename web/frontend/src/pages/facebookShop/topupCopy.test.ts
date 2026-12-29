import { describe, expect, it } from "vitest";
import { CONTENT } from "./content";
import { featuresForPaymentsState, pricingForPaymentsState, pricingWithLivePlans } from "./topupCopy";

describe("facebook-shop subscription copy", () => {
  it("keeps USD plan cards and VietQR promise when payments are open", () => {
    const pricing = pricingForPaymentsState(CONTENT.vi, true);
    expect(pricing.title).toContain("VietQR");
    expect(pricing.plans.map((p) => p.id)).toEqual(["free", "pro", "business"]);
    expect(pricing.plans.find((p) => p.id === "pro")?.price).toBe("$20");
    expect(pricing.plans.find((p) => p.id === "business")?.price).toBe("$40");
    expect(pricing.lede).toMatch(/7 ngày/);
  });

  it("does not promise active in-app VietQR when payments are closed, but still shows USD plans", () => {
    const pricing = pricingForPaymentsState(CONTENT.vi, false);
    expect(pricing.lede).toMatch(/tạm dừng|đừng chuyển/i);
    expect(pricing.plans.find((p) => p.id === "pro")?.price).toBe("$20");
    expect(pricing.plans.find((p) => p.id === "business")?.price).toBe("$40");
    const features = featuresForPaymentsState(CONTENT.vi, false);
    const vietqr = features.items.find((i) => i.title.includes("VietQR"));
    expect(vietqr?.tag).toMatch(/Tạm dừng/i);
  });

  it("overlays live USD prices from the plans catalogue", () => {
    const pricing = pricingWithLivePlans(CONTENT.en.pricing, [
      { key: "free", price_usd_month: 0, price_usd_year: 0 },
      { key: "pro", price_usd_month: 20, price_usd_year: 200 },
      { key: "business", price_usd_month: 40, price_usd_year: 400 },
    ], false);
    expect(pricing.plans.find((p) => p.id === "pro")?.replies).toContain("$200");
  });
});
