import { describe, expect, it } from "vitest";
import { fbOAuthErrorMessage, normalizeFbOAuthReason } from "./fbOAuthMessages";

describe("fbOAuthErrorMessage", () => {
  it("maps known reasons to Vietnamese copy", () => {
    expect(fbOAuthErrorMessage("no_pages", "vi")).toContain("Page");
    expect(fbOAuthErrorMessage("token_exchange_failed", "vi")).toContain("Redirect URI");
    expect(fbOAuthErrorMessage("denied", "vi")).toContain("hủy");
  });

  it("falls back safely for unknown reasons", () => {
    expect(normalizeFbOAuthReason("wat")).toBe("oauth_failed");
    expect(fbOAuthErrorMessage(null, "vi")).toContain("Kết nối bằng Facebook");
    expect(fbOAuthErrorMessage("oauth_failed", "en")).toContain("Connect with Facebook");
  });
});
