import { describe, expect, it } from "vitest";
import { chunks, timeLeft } from "./crmApi";

describe("follow-up queue helpers", () => {
  const now = Date.parse("2027-03-10T05:00:00Z");
  it("says how long the window stays open", () => {
    expect(timeLeft("2027-03-10T08:20:00Z", now, "vi")).toBe("còn 3 giờ 20 phút");
    expect(timeLeft("2027-03-10T07:00:00Z", now, "vi")).toBe("còn 2 giờ");
    expect(timeLeft("2027-03-10T05:09:30Z", now, "en")).toBe("9m left");
    expect(timeLeft("2027-03-10T05:00:20Z", now, "vi")).toBe("đã hết hạn");
  });
  it("splits a long selection without losing anyone", () => {
    expect(chunks([1, 2, 3, 4, 5], 2)).toEqual([[1, 2], [3, 4], [5]]);
    expect(chunks([], 2)).toEqual([]);
  });
});
