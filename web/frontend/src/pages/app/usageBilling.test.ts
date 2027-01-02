import { describe, expect, it } from "vitest";
import { nextUsageReset, planPriceUsd, usagePercent } from "./usageBilling";

describe("usage billing", () => {
  it("turns a used amount into a percent and caps it at 100", () => {
    expect(usagePercent(0, 100)).toBe(0);
    expect(usagePercent(25, 100)).toBe(25);
    expect(usagePercent(140, 100)).toBe(100);
    expect(usagePercent(3, null)).toBeNull();
    expect(usagePercent(3, 0)).toBeNull();
  });

  it("resets usage on the first day of the next UTC month", () => {
    expect(nextUsageReset(new Date("2027-01-02T15:00:00Z")).toISOString()).toBe("2027-02-01T00:00:00.000Z");
    expect(nextUsageReset(new Date("2026-12-31T23:00:00Z")).toISOString()).toBe("2027-01-01T00:00:00.000Z");
  });

  it("prices Team by seat and leaves the other plans unchanged", () => {
    const prices = { free: 0, cloud: 20, team: 99, business: 299 };
    expect(planPriceUsd("pro", 1, prices)).toBe(20);
    expect(planPriceUsd("team", 3, prices)).toBe(297);
    expect(planPriceUsd("free", 1, prices)).toBe(0);
  });
});
