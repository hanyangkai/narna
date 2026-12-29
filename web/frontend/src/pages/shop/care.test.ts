import { describe, expect, it } from "vitest";
import { fillReply, minutesLabel, quickMatches, targetsFor } from "./care";
import { canonicalSocialTab, socialGroupFor } from "./socialNav";

const list = [
  { id: 1, shortcut: "gia", text: "a" },
  { id: 2, shortcut: "giaohang", text: "b" },
  { id: 3, shortcut: "stk", text: "c" },
];

describe("care helpers", () => {
  it("offers only message replies that work on the same Page as button targets", () => {
    const r = (id: number, scope: string, page_pk: number | null) => ({ id, name: "", scope, page_pk, enabled: true });
    const rules = [r(1, "message", null), r(2, "comment", null), r(3, "message", 7), r(4, "message", 8)];
    expect(targetsFor(rules, 7).map((x) => x.id)).toEqual([1, 3]);
    expect(targetsFor(rules, null).map((x) => x.id)).toEqual([1]);
  });

  it("has a menu tab in customer care", () => {
    expect(socialGroupFor("care-menu").id).toBe("care");
  });

  it("offers saved replies only after a slash", () => {
    expect(quickMatches(list, "gia")).toEqual([]);
    expect(quickMatches(list, "/GIA").map((r) => r.id)).toEqual([1, 2]);
    expect(quickMatches(list, "/")).toHaveLength(3);
  });

  it("fills the customer name and never reads a name as a choice", () => {
    expect(fillReply("[Chào|Dạ] {ten}, {shop} đây", "", "Bebe", () => 0)).toBe("Chào bạn, Bebe đây");
    expect(fillReply("[Chào|Dạ] {ten}", "[a|b]", "x", () => 0.99)).toBe("Dạ [a|b]");
  });

  it("writes waiting times in words", () => {
    expect([30, 120, 1440].map((m) => minutesLabel(m, false))).toEqual(["30 phút", "2 giờ", "1 ngày"]);
  });

  it("has its own place in the menu", () => {
    expect(canonicalSocialTab("care-campaigns")).toBe("care-campaigns");
    expect(socialGroupFor("care-rules").id).toBe("care");
    expect(socialGroupFor("care-vouchers").id).toBe("care");
  });
});
