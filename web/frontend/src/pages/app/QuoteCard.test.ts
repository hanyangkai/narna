import { describe, expect, it } from "vitest";
import { mailLink, quoteErrorKey, smsLink, zaloLink } from "./QuoteCard";

describe("quote links", () => {
  it("carry the message the person sees", () => {
    expect(zaloLink("0901234567")).toBe("https://zalo.me/0901234567");
    expect(smsLink("0901234567", "Giá & lịch?")).toBe(`sms:0901234567?&body=${encodeURIComponent("Giá & lịch?")}`);
    expect(mailLink({ email: "a@b.vn", message: "Giá & lịch?" }, "Sửa máy")).toContain("body=Gi%C3%A1%20%26%20l%E1%BB%8Bch%3F");
  });

  it("say when Gmail is the reason", () => {
    expect(quoteErrorKey(new Error('{"detail":"connect gmail"}'))).toBe("quote.errorGmail");
    expect(quoteErrorKey(new Error("x"))).toBe("quote.error");
  });
});
