import { describe, expect, it } from "vitest";
import { canApprove, copyText, defaultSlot, isDue, recentMonths, type AfPost } from "./affiliate";

const post = (over: Partial<AfPost> = {}): AfPost => ({
  id: 1, channel: "threads", code: "nr1", body: "Bài", generation: "template", tracking_url: "https://s.vn/a", link_error: "",
  status: "draft", error: "", scheduled_at: null, published_at: null, ...over,
});

describe("affiliate rules", () => {
  it("offers tonight at 19:30, or tomorrow when that is too close", () => {
    expect(defaultSlot(new Date(2026, 11, 25, 9, 0))).toBe("2026-12-25T19:30");
    expect(defaultSlot(new Date(2026, 11, 31, 19, 20))).toBe("2027-01-01T19:30");
  });

  it("lists months across a year boundary", () => {
    expect(recentMonths("2027-01", 3)).toEqual(["2027-01", "2026-12", "2026-11"]);
  });

  it("approves only drafts that have a link", () => {
    expect(canApprove(post())).toBe(true);
    expect(canApprove(post({ tracking_url: "" }))).toBe(false);
    expect(canApprove(post({ status: "published" }))).toBe(false);
  });

  it("knows when a post the user makes by hand is due", () => {
    const now = new Date("2026-12-25T12:00:00Z");
    expect(isDue(post({ status: "waiting", scheduled_at: "2026-12-25T11:00:00Z" }), now)).toBe(true);
    expect(isDue(post({ status: "waiting", scheduled_at: "2026-12-25T13:00:00Z" }), now)).toBe(false);
    expect(isDue(post({ status: "scheduled", scheduled_at: "2026-12-25T11:00:00Z" }), now)).toBe(false);
  });

  it("copies the link once, and leaves it out for TikTok", () => {
    expect(copyText(post())).toBe("Bài\n\nhttps://s.vn/a");
    expect(copyText(post({ body: "Xem https://s.vn/a" }))).toBe("Xem https://s.vn/a");
    expect(copyText(post({ channel: "tiktok" }))).toBe("Bài");
  });
});
