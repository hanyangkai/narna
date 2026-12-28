import { describe, expect, it } from "vitest";
import { CONTENT } from "./content";
import { featuresForTopupState, pricingForTopupState } from "./topupCopy";

describe("facebook-shop topup copy", () => {
  it("keeps VietQR promise when top-up is open", () => {
    const pricing = pricingForTopupState(CONTENT.vi, true);
    expect(pricing.title).toContain("VietQR");
    expect(pricing.plans.find((p) => p.id === "topup")?.name).toBe("Nạp trước");
  });

  it("does not promise active in-app VietQR when top-up is closed", () => {
    const pricing = pricingForTopupState(CONTENT.vi, false);
    expect(pricing.lede).toMatch(/chưa nhận nạp|tạm/i);
    expect(pricing.plans.find((p) => p.id === "topup")?.name).toMatch(/sắp mở/i);
    const features = featuresForTopupState(CONTENT.vi, false);
    const vietqr = features.items.find((i) => i.title.includes("VietQR"));
    expect(vietqr?.tag).toMatch(/Tạm dừng/i);
  });
});
